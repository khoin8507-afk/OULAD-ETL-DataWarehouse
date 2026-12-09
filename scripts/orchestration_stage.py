"""Private child adapter for existing ETL APIs. No production publication action."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode()


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1024**2), b''): h.update(chunk)
    return h.hexdigest()


def read_pinned(path, expected):
    raw = Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError('Pinned orchestration evidence differs')
    from src.orchestration.candidate_source import decode
    return decode(raw)


def write_new(path, value):
    with Path(path).open('xb') as f: f.write(canonical(value))
    return digest(path)


def clients(config, role='verify'):
    from src.load.storage import load_config, create_client
    cfg = load_config(config['runtime_env'], role=role)
    return cfg, create_client(cfg, max_attempts=1)


def observe(config):
    from src.gold.storage import load_gold
    from src.orchestration.candidate_source import decode
    def read(client, cfg, layer):
        response = client.get_object(Bucket=cfg.bucket, Key='published/' + layer + '.json')
        try: raw = response['Body'].read(8 * 1024**2 + 1)
        finally: response['Body'].close()
        if len(raw) > 8 * 1024**2 or not response.get('ETag'):
            raise ValueError('Published pointer metadata invalid')
        return [decode(raw), response['ETag'], hashlib.sha256(raw).hexdigest()]
    cfg, client = clients(config)
    try:
        observations = {layer: read(client, cfg, layer)
                        for layer in ('bronze', 'silver')}
    finally: client.close()
    cfg, client = load_gold(config['gold_runtime'], 'verify')
    try: observations['gold'] = read(client, cfg, 'gold')
    finally: client.close()
    return json.loads(json.dumps(observations))


def pinned_manifest(client, cfg, pointer, namespace=''):
    from src.orchestration.candidate_source import decode
    r = client.get_object(Bucket=cfg.bucket, Key=namespace + pointer['manifest_key'])
    try: raw = r['Body'].read(8 * 1024**2 + 1)
    finally: r['Body'].close()
    if len(raw) > 8 * 1024**2 or hashlib.sha256(raw).hexdigest() != pointer['manifest_sha256']:
        raise ValueError('Source manifest checksum differs')
    m = decode(raw)
    if m['status'] != 'complete' or m['dataset_version'] != pointer['dataset_version']:
        raise ValueError('Source manifest identity differs')
    return raw, m


def verify_objects(client, cfg, manifest, namespace=''):
    for t in manifest['tables'].values():
        r = client.get_object(Bucket=cfg.bucket, Key=namespace + t['parquet_key'])
        h = hashlib.sha256(); n = 0
        try:
            for chunk in iter(lambda: r['Body'].read(1024**2), b''):
                h.update(chunk); n += len(chunk)
        finally: r['Body'].close()
        if h.hexdigest() != t['parquet_sha256'] or n != t['parquet_bytes']:
            raise ValueError('Source object checksum differs')


def build_bronze_csv(config, cfg, client, key, work, historical):
    from src.extract.bronze import run_bronze, local_writer_lock
    from src.extract.oulad import source_identity
    from src.load.storage import ROOT
    from src.load.iam import BronzeCandidateStore
    from src.load.publication import get_json
    raw = Path(config['raw_dir'])
    expected = json.loads((ROOT / 'reports/data_profiling/data_profile.json').read_text())['tables']
    _, source_version = source_identity(raw, expected)
    if source_version != historical['source_version']:
        raise ValueError('Bronze CSV source identity differs from approved input')
    namespace = 'candidates/bronze/' + key + '/'
    virtual = BronzeCandidateStore(client, cfg, namespace)
    cache = work / 'bronze-cache'
    with local_writer_lock(cache / 'bronze.lock'):
        report = run_bronze(raw, expected, cfg, virtual, cache, work / 'bronze-reports')
    pointer, _ = get_json(virtual, cfg.bucket, 'published/bronze.json')
    _, manifest = pinned_manifest(client, cfg, pointer, namespace)
    if (manifest['source_version'] != source_version or len(manifest['tables']) != 7
            or sum(t['rows'] for t in manifest['tables'].values()) != 10900970):
        raise ValueError('Fresh Bronze reconciliation differs')
    verify_objects(client, cfg, manifest, namespace)
    return {'pointer': pointer, 'namespace': namespace,
            'build_mode': 'isolated_csv_reused' if report['status'] == 'reused' else 'isolated_full_csv_bronze',
            'source_version': source_version, 'production_pointer_updated': False}


def execute(config, stage, mode, key, work, prior):
    from src.load.publication import get_json
    from src.load.storage import ROOT
    if stage == 'bronze':
        cfg, client = clients(config, 'build' if mode == 'isolated-build' else 'verify')
        try:
            pointer = config['production_baseline']['bronze'][0]
            raw, m = pinned_manifest(client, cfg, pointer)
            namespace = ''
            if mode == 'isolated-build':
                return build_bronze_csv(config, cfg, client, key, work, m)
            verify_objects(client, cfg, m, namespace)
            return {'pointer': pointer, 'namespace': namespace,
                    'historical_processing': m['processing'],
                    'build_mode': 'verify_reuse'}
        finally: client.close()
    if stage == 'silver':
        from src.load.credentials import runtime_values
        from src.transform.pseudonymize import load_key
        from src.transform.silver import verify_published_silver
        values = runtime_values(config['runtime_env']); version = values['HMAC_KEY_VERSION']
        secret = load_key(values['HMAC_KEY_FILE'], version, ROOT)
        if mode == 'verify-reuse':
            cfg, client = clients(config)
            try:
                result = verify_published_silver(cfg, client, secret, version)
                pointer = config['production_baseline']['silver'][0]
                _, m = pinned_manifest(client, cfg, pointer)
                if m['input']['manifest_sha256'] != prior['pointer']['manifest_sha256']:
                    raise ValueError('Silver parent lineage differs')
                return {'pointer': pointer, 'namespace': '', 'build_mode': 'verify_reuse', 'verification': result}
            finally: client.close()
        from scripts.operate_silver import operation_client
        from src.load.storage import load_config
        from src.load.silver_operations import build_candidate, CandidateStore
        from src.orchestration.candidate_source import CandidateSource
        namespace = 'candidates/silver/' + key + '/'
        cfg = load_config(config['runtime_env'], role='build')
        client = operation_client(cfg, 'build', namespace)
        try:
            from src.orchestration.historical_source import routed_source
            routed = routed_source(client, cfg, config, prior, namespace)
            acceptance = build_candidate(cfg, routed, secret, version, work, namespace, threads=1)
            virtual = CandidateStore(client, cfg, namespace)
            pointer, _ = get_json(virtual, cfg.bucket, 'published/silver.json')
            _, m = pinned_manifest(client, cfg, pointer, namespace)
            if m['input'] != prior['pointer']:
                raise ValueError('Silver candidate did not consume pinned Bronze')
            return {'pointer': pointer, 'namespace': namespace, 'build_mode': acceptance['build_mode'],
                    'acceptance': acceptance}
        finally: client.close()
    if stage == 'gold':
        from src.gold.acceptance import verify_acceptance
        source = prior['pointer']
        if mode == 'verify-reuse':
            old = config['accepted_gold']
            m = verify_acceptance(old['workspace'], old['manifest_sha256'], source['dataset_version'],
                                  source['manifest_sha256'], 'warehouse', root=old['producer'])
            return {'build_mode': 'verify_reuse', 'workspace': old['workspace'],
                    'manifest_sha256': old['manifest_sha256'], 'artifact_sha256': m['artifact']['sha256'],
                    'producer_fingerprint': m['processing']['fingerprint']}
        record = {'contract': 'oulad-g5-candidate-source-v1', 'layer': 'silver',
                  'namespace': prior['namespace'], 'pointer': source}
        record_path = work / 'silver-source.json'; record_hash = write_new(record_path, record)
        target = work / 'warehouse'
        command = [sys.executable, '-B', '-m', 'scripts.run_gold_warehouse', '--env', config['runtime_env'],
                   '--workspace', str(target), '--producer-code', config['gold_producer'],
                   '--expected-dataset', source['dataset_version'], '--expected-manifest-sha256', source['manifest_sha256'],
                   '--candidate-source', str(record_path), '--candidate-source-sha256', record_hash]
        with (work / 'warehouse.log').open('xb') as log:
            result = subprocess.run(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
        if result.returncode: raise ValueError('Gold candidate failed; private stage log retained')
        accepted = target / 'serving'; mh = digest(accepted / 'gold-acceptance.json')
        m = verify_acceptance(accepted, mh, source['dataset_version'], source['manifest_sha256'],
                              'warehouse', root=config['gold_producer'])
        return {'build_mode': 'isolated_full_gold', 'workspace': str(accepted), 'manifest_sha256': mh,
                'artifact_sha256': m['artifact']['sha256'], 'producer_fingerprint': m['processing']['fingerprint']}
    raise ValueError('Unsupported orchestration stage')


def verify_receipt(config, receipt, work):
    stage = receipt['stage']
    if stage == 'bronze' and receipt['mode'] == 'verify-reuse' and receipt['pointer'] != config['production_baseline']['bronze'][0]:
        raise ValueError('Bronze reuse source changed')
    if stage in ('bronze', 'silver'):
        expected_namespace = 'candidates/' + stage + '/' + receipt['run_key'] + '/' if receipt['mode'] == 'isolated-build' else ''
        if receipt['namespace'] != expected_namespace:
            raise ValueError('Stage namespace changed')
    if stage in ('bronze', 'silver'):
        cfg, client = clients(config)
        try:
            _, m = pinned_manifest(client, cfg, receipt['pointer'], receipt['namespace'])
            verify_objects(client, cfg, m, receipt['namespace'])
            if stage == 'bronze' and receipt['mode'] == 'isolated-build':
                from src.extract.oulad import source_identity
                from src.load.storage import ROOT
                expected = json.loads((ROOT/'reports/data_profiling/data_profile.json').read_text())['tables']
                _, identity = source_identity(Path(config['raw_dir']), expected)
                if m['source_version'] != identity or receipt.get('source_version') != identity:
                    raise ValueError('Fresh Bronze receipt/source identity changed')
            if stage == 'silver':
                from src.load.credentials import runtime_values
                from src.load.storage import ROOT
                from src.transform.pseudonymize import load_key
                from src.transform.silver import verify_published_silver
                v = runtime_values(config['runtime_env'])
                secret = load_key(v['HMAC_KEY_FILE'], v['HMAC_KEY_VERSION'], ROOT)
                if receipt['mode'] == 'isolated-build':
                    from src.load.silver_operations import verify_candidate
                    verify_candidate(cfg, client, secret, v['HMAC_KEY_VERSION'], receipt['acceptance'], work)
                else:
                    verify_published_silver(cfg, client, secret, v['HMAC_KEY_VERSION'])
        finally: client.close()
    else:
        from src.gold.acceptance import verify_acceptance
        if receipt['mode'] == 'verify-reuse': producer = config['accepted_gold']['producer']
        else: producer = config['gold_producer']
        # The source is pinned by the previous immutable Silver receipt.
        parent = read_pinned(work.parent / 'silver-complete.json', receipt['parent_receipt_sha256'])
        source = parent['pointer']
        m = verify_acceptance(receipt['workspace'], receipt['manifest_sha256'], source['dataset_version'],
                              source['manifest_sha256'], 'warehouse', root=producer)
        if m['artifact']['sha256'] != receipt['artifact_sha256']:
            raise ValueError('Gold artifact receipt differs')


def verify_gold_parquet(result):
    root = Path(result['workspace'])
    report = json.loads((root / 'acceptance.json').read_text())
    tables = report.get('parquet', {})
    if len(tables) != 14: raise ValueError('Gold Parquet inventory incomplete')
    for name, t in tables.items():
        if t['file'] != 'parquet/' + name + '.parquet': raise ValueError('Invalid Gold Parquet path')
        p = root / t['file']
        if p.is_symlink() or p.stat().st_size != t['bytes'] or digest(p) != t['sha256']:
            raise ValueError('Gold Parquet checksum differs')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--config', required=True); p.add_argument('--config-sha256', required=True)
    p.add_argument('--stage', required=True, choices=('baseline', 'bronze', 'silver', 'gold'))
    p.add_argument('--mode', choices=('verify-reuse', 'isolated-build'), default='verify-reuse')
    p.add_argument('--run-key', required=True); p.add_argument('--workspace', required=True, type=Path)
    p.add_argument('--prior'); p.add_argument('--prior-sha256'); p.add_argument('--output', required=True, type=Path)
    p.add_argument('--verify-receipt'); p.add_argument('--verify-receipt-sha256')
    a = p.parse_args()
    import re
    from src.load.private_config import assert_private_file
    from src.load.silver_operations import private_workspace
    assert_private_file(a.config); config = read_pinned(a.config, a.config_sha256)
    if not re.fullmatch('[0-9a-f]{32}', a.run_key): raise ValueError('Invalid run key')
    work = private_workspace(a.workspace)
    if a.output.parent.resolve() != work or a.output.exists(): raise ValueError('Use a new own receipt')
    if a.stage == 'baseline':
        write_new(a.output, {'status': 'PASS', 'observations': observe(config)})
        return
    if observe(config) != config['production_baseline']: raise ValueError('Production pointer baseline changed')
    prior = read_pinned(a.prior, a.prior_sha256) if a.prior else None
    expected_prior = {'silver': 'bronze', 'gold': 'silver'}.get(a.stage)
    if expected_prior and (not prior or prior['stage'] != expected_prior or prior['run_key'] != a.run_key
                           or prior['config_sha256'] != a.config_sha256 or prior['mode'] != a.mode):
        raise ValueError('Pinned parent receipt differs')
    if a.mode == 'verify-reuse' and prior and prior['stage'] == 'bronze' and prior['pointer'] != config['production_baseline']['bronze'][0]:
        raise ValueError('Bronze parent source changed')
    if a.verify_receipt:
        result = read_pinned(a.verify_receipt, a.verify_receipt_sha256)
        if any(result.get(k) != v for k, v in {'stage': a.stage, 'mode': a.mode, 'run_key': a.run_key,
                   'config_sha256': a.config_sha256, 'parent_receipt_sha256': a.prior_sha256}.items()):
            raise ValueError('Resume receipt binding differs')
        verify_receipt(config, result, work)
    else:
        result = execute(config, a.stage, a.mode, a.run_key, work, prior)
    if a.stage == 'gold': verify_gold_parquet(result)
    if observe(config) != config['production_baseline']: raise ValueError('Production pointer changed during stage')
    result.update(contract='oulad-g5-stage-v1', status='PASS', stage=a.stage, mode=a.mode,
                  run_key=a.run_key, config_sha256=a.config_sha256, parent_receipt_sha256=a.prior_sha256)
    write_new(a.output, result)


if __name__ == '__main__':
    try: main()
    except Exception as error:
        # Fixed classification only; no exception text, parameters or key material.
        transient = type(error).__name__ in ('EndpointConnectionError', 'ConnectTimeoutError', 'ReadTimeoutError')
        print(json.dumps({'status': 'FAIL_CLOSED', 'retryable_transport': transient,
                          'error_type': type(error).__name__, 'secret_values_printed': False}))
        raise SystemExit(75 if transient else 1) from None
