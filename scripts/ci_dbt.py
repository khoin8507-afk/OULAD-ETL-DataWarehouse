"""Run the real Gold dbt project against existing synthetic test fixtures only."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def prepare(work):
    import duckdb
    sys.path.insert(0, str(ROOT / 'tests/gold'))
    from test_facts import FactTests

    work.mkdir(parents=True, exist_ok=False)
    silver = work / 'silver'
    silver.mkdir()
    fixture = FactTests('test_sum_and_count_preserve_exact_duplicates')
    try:
        fixture.setUp()
        db = fixture.db
        # Reuse the accepted small fixture; add pass-through Silver metadata only.
        for table in ('stg_courses', 'stg_student_registration', 'stg_student_vle', 'stg_vle'):
            db.execute(f'ALTER TABLE {table} ADD COLUMN source_row_number BIGINT DEFAULT 1')
            db.execute(f"ALTER TABLE {table} ADD COLUMN source_sha256 VARCHAR DEFAULT '{'0' * 64}'")
        for col in ('registration_window_reversed', 'registration_before_course',
                    'unregistration_after_course', 'outcome_registration_inconsistent'):
            db.execute(f'ALTER TABLE stg_student_registration ADD COLUMN {col} BOOLEAN DEFAULT false')
        for col in ('pre_course_activity', 'post_course_activity'):
            db.execute(f'ALTER TABLE stg_student_vle ADD COLUMN {col} BOOLEAN DEFAULT false')
        db.execute('ALTER TABLE stg_student_vle ADD COLUMN week_index INTEGER')
        db.execute('UPDATE stg_student_vle SET week_index=floor(date/7.0)::INTEGER, pre_course_activity=(date<0)')
        db.execute('ALTER TABLE stg_student_vle ADD COLUMN registration_date_unknown BOOLEAN DEFAULT false')
        db.execute("ALTER TABLE stg_student_vle ADD COLUMN activity_scope VARCHAR DEFAULT 'synthetic-ci'")
        for col in ('planned_window_unknown', 'planned_window_incomplete'):
            db.execute(f'ALTER TABLE stg_vle ADD COLUMN {col} BOOLEAN DEFAULT false')
        sources = {'courses': 'stg_courses', 'studentRegistration': 'stg_student_registration',
                   'studentVle': 'stg_student_vle', 'vle': 'stg_vle'}
        counts = {}
        for name, table in sources.items():
            path = (silver / (name + '.parquet')).as_posix().replace("'", "''")
            db.execute(f"COPY {table} TO '{path}' (FORMAT PARQUET)")
            counts[name] = db.execute(f'SELECT count(*) FROM {table}').fetchone()[0]
    finally:
        fixture.doCleanups()
    profiles = work / 'profiles'
    profiles.mkdir()
    shutil.copyfile(ROOT / 'dbt/profiles.yml.example', profiles / 'profiles.yml')
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work', type=Path, required=True, help='New synthetic directory, outside production')
    args = parser.parse_args()
    work = args.work.resolve()
    counts = prepare(work)
    # Never inherit production endpoints, profiles, raw paths, or runtime secrets.
    env = {k: v for k, v in os.environ.items() if k != 'PYTHONPATH' and not
           k.startswith(('S3_', 'AWS_', 'MINIO_', 'HMAC_', 'OULAD_', 'DBT_', 'PREFECT_'))}
    env.update(PYTHONDONTWRITEBYTECODE='1', DBT_SEND_ANONYMOUS_USAGE_STATS='false',
               DO_NOT_TRACK='1', OULAD_GOLD_DUCKDB_PATH=(work / 'fixture.duckdb').as_posix(),
               OULAD_GOLD_SILVER_DIR=(work / 'silver').as_posix(),
               DBT_TARGET_PATH=(work / 'target').as_posix())
    dbt = Path(sys.executable).with_name('dbt.exe' if os.name == 'nt' else 'dbt')
    common = ['--project-dir', str(ROOT / 'dbt'), '--profiles-dir', str(work / 'profiles'),
              '--vars', json.dumps({'gold_hmac_key_version': 'synthetic-ci-not-a-key'})]
    for command in ('run', 'test'):
        subprocess.run([str(dbt), '--no-use-colors', '--log-path', str(work / 'logs'),
                        command, *common], env=env, cwd=work, check=True, timeout=300)
        shutil.copyfile(work / 'target/run_results.json', work / (command + '-results.json'))
    builds = json.loads((work / 'run-results.json').read_bytes())['results']
    if len(builds) != 14 or any(x['status'] != 'success' for x in builds):
        raise RuntimeError('Expected all 14 real dbt models to succeed')
    from src.gold.test_contract import validate_required_tests
    evidence = validate_required_tests(json.loads((work / 'test-results.json').read_bytes()),
                                       json.loads((work / 'target/manifest.json').read_bytes()),
                                       'warehouse', ROOT)
    if len(evidence['test_ids']) != 110:
        raise RuntimeError('Expected the exact 110-test contract')
    result = dict(status='CI_SYNTHETIC_DBT_PASS', models=14, dbt_tests=110,
                  source_rows=counts, raw_oulad=False, cloud=False, production_secrets=False,
                  scope='Synthetic regression; does not re-certify real OULAD data or Linux publication')
    (work / 'ci-summary.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
