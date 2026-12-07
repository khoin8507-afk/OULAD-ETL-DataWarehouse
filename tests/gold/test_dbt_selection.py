"""Real project DAG probes, no SQL execution or source data reads."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from src.gold.acceptance import COMPLETE_PARENTS

ROOT=Path(__file__).resolve().parents[2]

class GoldDbtSelectionTests(unittest.TestCase):
    def selected(self,selector,flags=None):
        with tempfile.TemporaryDirectory() as t:
            work=Path(t);profiles=work/'profiles';profiles.mkdir()
            (profiles/'profiles.yml').write_bytes((ROOT/'dbt/profiles.yml.example').read_bytes())
            env={k:v for k,v in os.environ.items() if k!='PYTHONPATH' and not k.startswith(('S3_','AWS_','HMAC_','MINIO_','OULAD_','DBT_'))}
            env.update(PYTHONDONTWRITEBYTECODE='1',DBT_SEND_ANONYMOUS_USAGE_STATS='false',OULAD_GOLD_DUCKDB_PATH=(work/'synthetic.duckdb').as_posix(),OULAD_GOLD_SILVER_DIR=(work/'unread-synthetic-input').as_posix(),DBT_TARGET_PATH=(work/'target').as_posix())
            args=[str(Path(sys.executable).with_name('dbt.exe' if os.name=='nt' else 'dbt')),'--quiet','--no-use-colors','--log-path',str(work/'logs'),'ls','--project-dir',str(ROOT/'dbt'),'--profiles-dir',str(profiles),'--select',selector,*(flags or COMPLETE_PARENTS),'--output','json','--vars',json.dumps({'gold_hmac_key_version':'v1'})]
            result=subprocess.run(args,cwd=work,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            self.assertEqual(result.returncode,0,'dbt ls fixture failed; no SQL executed')
            nodes=[json.loads(line) for line in result.stdout.decode('utf-8').splitlines() if line.startswith('{')]
            return {n['resource_type']:{x['unique_id'].rsplit('.',1)[-1] if n['resource_type']=='model' else x['unique_id'] for x in nodes if x['resource_type']==n['resource_type']} for n in nodes}
    def test_staging_selection_excludes_future_dimensions_and_facts(self):
        s=self.selected('+tag:gold_staging')
        self.assertEqual(s['model'],{'stg_courses','stg_student_registration','stg_student_vle','stg_vle'})
        self.assertEqual(len(s['test']),38)
        self.assertFalse(any('.dimension_' in n or '.fact_' in n for n in s['test']))
    def test_dimensions_selection_excludes_future_facts(self):
        s=self.selected('+tag:gold_dimension')
        self.assertEqual(s['model'],{'stg_courses','stg_student_registration','stg_student_vle','stg_vle','dim_student','dim_course','dim_resource','dim_relative_day'})
        self.assertEqual(len(s['test']),59)
        self.assertFalse(any('.fact_' in n for n in s['test']))
    def test_mart_selection_runs_only_two_marts_and_fifteen_tests(self):
        s=self.selected('tag:gold_mart',['--indirect-selection','eager','--exclude','tag:gold_kpi'])
        self.assertEqual(s['model'],{'mart_weekly_engagement','mart_weekly_resource'});self.assertEqual(len(s['test']),15)
    def test_fact_selection_still_has_twenty_tests(self):
        s=self.selected('tag:gold_fact',['--indirect-selection','eager','--exclude','tag:gold_mart'])
        self.assertEqual(s['model'],{'fact_enrollment','fact_activity_daily'});self.assertEqual(len(s['test']),20)
    def test_kpi_selection_only_builds_two_views_and_sixteen_tests(self):
        s=self.selected('tag:gold_kpi',['--indirect-selection','eager'])
        self.assertEqual(s['model'],{'kpi_weekly_engagement','kpi_weekly_resource'});self.assertEqual(len(s['test']),16)

if __name__=='__main__':unittest.main()
