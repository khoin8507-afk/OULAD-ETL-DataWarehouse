"""Private orchestration setup: metadata/config/frozen code only; no ETL or object writes."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1024**2), b''): h.update(chunk)
    return h.hexdigest()


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__); p.add_argument('--work', type=Path, required=True)
    for name in ('gold-capacity-profile', 'runtime-env', 'raw-dir', 'gold-runtime', 'silver-venv', 'gold-venv'):
        p.add_argument('--' + name, type=Path, required=True)
    for n in ('accepted-gold-workspace','accepted-gold-producer','accepted-gold-sha256'): p.add_argument('--'+n)
    p.add_argument('--mode',choices=('verify-reuse','isolated-build'),default='verify-reuse')
    p.add_argument('--bronze-directory-cap-gib',type=int,default=4); p.add_argument('--gold-directory-cap-gib',type=int,default=16)
    p.add_argument('--expected-silver', required=True)
    p.add_argument('--workspace-suffix', required=True)
    for n in ('expected-silver-manifest-sha256','expected-gold','expected-gold-manifest-sha256'): p.add_argument('--'+n,required=True)
    p.add_argument('--silver-directory-cap-gib',type=int,help='Explicit target stop budget, at least 4 GiB; not a measured peak or permission to provision resources')
    a = p.parse_args(); root = a.work
    from src.load.storage import ROOT, load_config
    from src.load.silver_operations import private_workspace
    root = private_workspace(root)
    from src.load.credentials import runtime_values
    from src.gold.acceptance import processing_files, processing_identity
    from scripts.orchestration_stage import observe
    from src.orchestration.pipeline_control import pipeline_capacity
    profile = json.loads(a.gold_capacity_profile.read_text())
    if profile.get('contract') != 'oulad-g5-disk-profile-v1': raise ValueError('Unknown disk profile')
    sizes = profile['retained_bytes']
    historic = {'workspace': str(a.accepted_gold_workspace), 'manifest_sha256': a.accepted_gold_sha256}
    silver_cap = a.silver_directory_cap_gib*1024**3 if a.silver_directory_cap_gib is not None else None
    plan = pipeline_capacity(shutil.disk_usage(root).free, sizes,silver_cap_bytes=silver_cap,bronze_cap_bytes=a.bronze_directory_cap_gib*1024**3,gold_cap_bytes=a.gold_directory_cap_gib*1024**3)
    mode = a.mode
    if mode=='isolated-build' and not plan['full_build_allowed']: raise ValueError('Whole pipeline disk admission failed')
    if mode=='verify-reuse' and not all((a.accepted_gold_workspace,a.accepted_gold_producer,a.accepted_gold_sha256)): raise ValueError('Reuse requires explicit accepted Gold artifacts')
    v = runtime_values(a.runtime_env)
    config = {'contract': 'oulad-g5-runtime-v1', 'repository': str(ROOT),
              'runtime_env': str(a.runtime_env), 'raw_dir': str(a.raw_dir),
              'silver_venv': str(a.silver_venv),
              'gold_venv': str(a.gold_venv),
              'gold_runtime': str(a.gold_runtime),
              'work_root': str(root / 'runs'), 'gold_producer': str(root / 'producer-code'),
              'gold_retained_bytes': sizes,
              'approved_workspace_suffix': a.workspace_suffix,
              'accepted_gold': {'workspace': historic['workspace'], 'manifest_sha256': historic['manifest_sha256'],
                                'producer': str(a.accepted_gold_producer)}}
    config['bronze_directory_cap_bytes']=a.bronze_directory_cap_gib*1024**3
    config['gold_directory_cap_bytes']=a.gold_directory_cap_gib*1024**3
    config['silver_directory_cap_bytes'] = silver_cap
    if mode=='isolated-build': config['accepted_gold']=None
    config['production_baseline'] = observe(config)
    if config['production_baseline']['silver'][0]['dataset_version'] != a.expected_silver:
        raise ValueError('Approved Silver pointer changed')
    if config['production_baseline']['silver'][0]['manifest_sha256'] != a.expected_silver_manifest_sha256:
        raise ValueError('Approved Silver manifest identity changed')
    if (config['production_baseline']['gold'][0]['dataset_version'] != a.expected_gold
            or config['production_baseline']['gold'][0]['manifest_sha256'] != a.expected_gold_manifest_sha256):
        raise ValueError('Approved Gold pointer changed')
    from scripts.orchestration_stage import clients, pinned_manifest
    cfg, reader = clients(config)
    try:
        _, source_manifest = pinned_manifest(reader, cfg, config['production_baseline']['silver'][0])
        if source_manifest['input'] != config['production_baseline']['bronze'][0]:
            raise ValueError('Bronze is not the approved Silver parent')
    finally: reader.close()
    config['source_hashes'] = {}
    producer = Path(config['gold_producer'])
    for name in processing_files(ROOT):
        target = producer / name; target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('xb') as f: f.write((ROOT / name).read_bytes())
        config['source_hashes'][name] = sha(ROOT / name)
    if processing_identity(ROOT) != processing_identity(producer): raise ValueError('Frozen producer differs')
    for folder in ('src', 'scripts', 'config', 'tests', 'orchestration', 'reports'):
        for path in (ROOT / folder).rglob('*'):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix in ('.py','.json','.sql','.yml','.yaml','.lock','.in','.txt'):
                config['source_hashes'][path.relative_to(ROOT).as_posix()] = sha(path)
    for name in ('scripts/orchestration_stage.py', 'scripts/serve_orchestration.py','scripts/prepare_orchestration.py','requirements.txt'):
        config['source_hashes'][name] = sha(ROOT / name)
    protected = [a.runtime_env, Path(v['HMAC_KEY_FILE'])]
    if (ROOT/'.git/index').is_file(): protected.append(ROOT/'.git/index')
    cfg = load_config(a.runtime_env, role='verify')
    from src.transform.key_registry import default_registry_path
    protected.append(Path(cfg.key_registry_path or default_registry_path()))
    registry=Path(cfg.key_registry_path or default_registry_path())
    protected.append(registry.with_suffix('.checkpoint.json'))
    protected.append(a.gold_runtime)
    gold_credentials=json.loads(a.gold_runtime.read_text())['credentials']
    protected += [Path(item['file']) for item in gold_credentials.values()]
    protected += [Path(value) for key, value in v.items() if key.startswith('S3_') and key.endswith('_CREDENTIALS_FILE') and value]
    for path in (ROOT / 'data/raw').rglob('*.csv'): protected.append(path)
    # Also capture the configured raw directory when outside the default path.
    for path in Path(config['raw_dir']).glob('*.csv'): protected.append(path)
    config['protected_file_hashes'] = {str(path): sha(path) for path in set(protected)}
    with (root / 'runtime.private.json').open('x', encoding='utf-8') as f: json.dump(config, f, indent=2)
    with (root / 'disk-plan.json').open('x', encoding='utf-8') as f: json.dump(plan, f, indent=2)
    with (root / 'checkpoint.json').open('x', encoding='utf-8') as f:
        json.dump({'phase': 'LOCAL_E2E_PENDING', 'mode_selected': mode, 'disk_plan': plan,
                   'production_mutation': False}, f, indent=2)
    print(json.dumps({'status': 'PRIVATE_CONFIG_PREPARED', 'free_gib': plan['free_bytes']/1024**3,
                      'required_planned_gib': plan['required_start_bytes']/1024**3,
                      'mode_selected': mode, 'config_sha256': sha(root / 'runtime.private.json')}))


if __name__ == '__main__':
    try: main()
    except Exception as e:
        print(json.dumps({'status': 'FAIL_CLOSED', 'error_type': type(e).__name__, 'secrets_printed': False}))
        raise SystemExit(1) from None
