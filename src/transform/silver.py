"""Read Bronze, validate typed data, HMAC, verify all artifacts, then publish Silver."""
import json
import hashlib
import hmac
import os
import platform
import re
import time
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import boto3
import duckdb
from botocore.config import Config
from botocore.exceptions import ClientError

from scripts.profile_oulad import SCHEMA, checksum
from src.extract.bronze import get_json, local_writer_lock, publish_pointer, put_file_once
from src.extract.oulad import canonical, fingerprint
from src.load.storage import ROOT, create_client
from src.quality.silver import lexical_checks, typed_checks, metric, assert_gate, gx_gate, verify_quality_commit
from src.quality.metric_registry import QualityError, CURRENT_CONTRACT
from src.transform.normalize import typed_views, make_identity, silver_view
from src.transform.pseudonymize import key_binding, validate_secret, validate_key_version
from src.transform.versioning import (
    CONTRACT, VersionError, build_processing, git_provenance, make_lineage, validate_lineage,
)
from src.quality.schema_contract import (
    SchemaError, load_contract, validate_table_schema, validate_silver, validate_commit,
)
from src.transform.key_registry import KeyRegistry,KeyRegistryError,default_registry_path
from src.transform.performance import Performance, phase, measured_verify, timed


class SnapshotIntegrityError(ValueError):
    """Reject untrusted snapshot metadata; never repair it during reuse."""


def registry_for(config,registry=None):
    try:
        if registry is None:
            path=Path(getattr(config,'key_registry_path',None) or default_registry_path()).resolve()
            if path.is_relative_to(ROOT.resolve()):raise KeyRegistryError('Registry must be outside the repository')
            registry=KeyRegistry(path)
        registry.assert_unchanged()
        return registry
    except KeyRegistryError:
        raise SnapshotIntegrityError('Key registry is unavailable, changed or inconsistent; explicit recovery is required') from None


def registered_reference(registry,version,binding,active=False):
    try:return registry.reference(version,binding,active=active)
    except KeyRegistryError:raise SnapshotIntegrityError('HMAC version or binding is not permitted by historical key registry') from None


def _digest(value):
    return isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value) is not None


def _required(value, names):
    if not isinstance(value, dict) or not set(names).issubset(value):
        raise SnapshotIntegrityError('Snapshot metadata is missing required fields')


def validate_silver_manifest(manifest, manifest_key, config, key_version, binding, pointer=None,registry=None,check_quality=True):
    registry=registry_for(config,registry)
    reference=registered_reference(registry,key_version,binding)
    _required(manifest, ('status','source_version','dataset_version','processing','input',
                         'key_version','key_binding','created_utc','tables','quality'))
    spec = manifest['processing']
    _required(spec, ('contract','duckdb','key_version','key_binding','input_manifest_sha256',
                     'silver_prefix','code_sha256','domain_sha256','imd_mapping','multiplicity'))
    if (manifest['status'] != 'complete' or spec['contract'] not in ('oulad-silver-v1','oulad-silver-v2','oulad-silver-v3',CONTRACT)
            or not _digest(manifest['source_version']) or not _digest(manifest['dataset_version'])
            or not isinstance(manifest['created_utc'], str) or not manifest['created_utc']):
        raise SnapshotIntegrityError('Invalid Silver snapshot identity or status')
    version = manifest['dataset_version']
    if (manifest_key != f'manifests/dataset_version={version}/silver.json'
            or version != fingerprint({'source_version': manifest['source_version'], 'processing': spec})
            or spec['silver_prefix'] != config.prefixes['silver']):
        raise SnapshotIntegrityError('Silver dataset version or object path mismatch')
    quality = manifest['quality']
    _required(quality, ('hmac','gx','rules','activity_scope','quarantined_rows'))
    _required(quality['hmac'], ('key_version',))
    _required(quality['gx'], ('success',))
    if (quality['gx']['success'] is not True or not isinstance(quality['rules'], list)
            or not isinstance(quality['activity_scope'], list)):
        raise SnapshotIntegrityError('Silver manifest does not contain a successful validation commit')
    if check_quality:
        try:
            verify_quality_commit(quality, spec)
        except QualityError:
            raise SnapshotIntegrityError('Silver metric contract or GX validation commit is invalid') from None
    if (not key_version or manifest['key_version'] != key_version
            or spec['key_version'] != key_version or quality['hmac']['key_version'] != key_version
            or not _digest(manifest['key_binding']) or not _digest(spec['key_binding'])
            or not hmac.compare_digest(manifest['key_binding'], binding)
            or not hmac.compare_digest(spec['key_binding'], binding)):
        raise SnapshotIntegrityError('Silver HMAC key metadata does not match the configured key')
    source = manifest['input']
    _required(source, ('source_version','dataset_version','manifest_key','manifest_sha256'))
    if (source['source_version'] != manifest['source_version'] or not _digest(source['manifest_sha256'])
            or spec['input_manifest_sha256'] != source['manifest_sha256']):
        raise SnapshotIntegrityError('Silver input lineage metadata mismatch')
    try:
        validate_lineage(manifest)
    except VersionError:
        raise SnapshotIntegrityError('Silver processing version or lineage is invalid') from None
    if spec['contract']==CONTRACT and spec.get('key_registry_reference')!=reference:
        raise SnapshotIntegrityError('Silver key registry lineage does not match immutable registration history')
    if not isinstance(manifest['tables'], dict) or set(manifest['tables']) != set(SCHEMA):
        raise SnapshotIntegrityError('Silver manifest must contain exactly seven tables')
    for name, table in manifest['tables'].items():
        _required(table, ('status','rows','input_rows','schema','null_counts','flags','mismatched_rows',
                          'source_sha256','parquet_key','parquet_sha256','parquet_bytes','processing_seconds'))
        if (table['status'] != 'verified' or not _digest(table['source_sha256'])
                or not _digest(table['parquet_sha256'])
                or table['parquet_key'] != f'{config.prefixes["silver"]}/dataset_version={version}/table={name}/part-00000.parquet'
                or type(table['rows']) is not int or table['rows'] < 0
                or table['input_rows'] != table['rows'] or table['mismatched_rows'] != 0
                or type(table['parquet_bytes']) is not int or table['parquet_bytes'] <= 0
                or not isinstance(table['schema'], list) or not table['schema']
                or not isinstance(table['null_counts'], dict) or not isinstance(table['flags'], dict)):
            raise SnapshotIntegrityError('Invalid Silver table metadata')
        for column in table['schema']:
            _required(column, ('name','type'))
            if not all(isinstance(column[field], str) and column[field] for field in ('name','type')):
                raise SnapshotIntegrityError('Invalid Silver schema metadata')
    if check_quality and spec['contract'] in ('oulad-silver-v3',CONTRACT):
        _required(quality, ('schema_validation',))
        try:
            validate_commit(quality['schema_validation'],manifest)
        except SchemaError:
            raise SnapshotIntegrityError('Independent Silver schema validation commit is invalid') from None
    if pointer is not None:
        _required(pointer, ('source_version','dataset_version','manifest_key','manifest_sha256'))
        if (pointer['source_version'] != manifest['source_version'] or pointer['dataset_version'] != version
                or pointer['manifest_key'] != manifest_key or pointer['manifest_sha256'] != fingerprint(manifest)):
            raise SnapshotIntegrityError('Published pointer and Silver manifest disagree')


@timed('manifest_integrity_readback')
def read_silver_manifest(client, config, manifest_key, key_version, binding, expected_sha256=None,registry=None,allow_historical=False,check_quality=True):
    registry=registry_for(config,registry)
    """Verify object bytes before parsing. Retry commits without a pointer require stored SHA-256."""
    try:
        response = client.get_object(Bucket=config.bucket, Key=manifest_key)
    except ClientError as error:
        if error.response.get('ResponseMetadata', {}).get('HTTPStatusCode') == 404:
            if expected_sha256 is not None:
                raise SnapshotIntegrityError('Published Silver manifest does not exist') from None
            return None
        raise
    try:
        content = response['Body'].read()
    finally:
        response['Body'].close()
    if expected_sha256 is None:
        expected_sha256 = client.head_object(Bucket=config.bucket, Key=manifest_key).get('Metadata', {}).get('sha256')
    if not _digest(expected_sha256) or hashlib.sha256(content).hexdigest() != expected_sha256:
        raise SnapshotIntegrityError('Silver manifest checksum mismatch')
    try:
        manifest = json.loads(content)
    except (ValueError, UnicodeDecodeError):
        raise SnapshotIntegrityError('Invalid Silver manifest JSON') from None
    if fingerprint(manifest) != expected_sha256:
        raise SnapshotIntegrityError('Silver manifest is not canonical JSON')
    if allow_historical:
        try:reference=registry.snapshot_reference(manifest['key_version'])
        except (KeyRegistryError,KeyError,TypeError):raise SnapshotIntegrityError('Snapshot key version is absent from registry') from None
        key_version,binding=reference['key_version'],reference['key_binding']
    validate_silver_manifest(manifest, manifest_key, config, key_version, binding,registry=registry,check_quality=check_quality)
    source = manifest['input']
    if source['manifest_key'] != f'manifests/dataset_version={source["dataset_version"]}/bronze.json':
        raise SnapshotIntegrityError('Bronze input manifest path mismatch')
    try:
        response = client.get_object(Bucket=config.bucket, Key=source['manifest_key'])
    except ClientError:
        raise SnapshotIntegrityError('Recorded Bronze input manifest is unavailable') from None
    try:
        content = response['Body'].read()
    finally:
        response['Body'].close()
    if hashlib.sha256(content).hexdigest() != source['manifest_sha256']:
        raise SnapshotIntegrityError('Recorded Bronze input manifest checksum mismatch')
    try:
        bronze = json.loads(content)
    except (ValueError,UnicodeDecodeError):
        raise SnapshotIntegrityError('Recorded Bronze input manifest is invalid') from None
    if (not isinstance(bronze,dict) or bronze.get('status') != 'complete'
            or bronze.get('source_version') != source['source_version']
            or bronze.get('dataset_version') != source['dataset_version']):
        raise SnapshotIntegrityError('Recorded Bronze input identity mismatch')
    return manifest


def read_published_silver(client, config, key_version, binding,registry=None,allow_historical=False):
    registry=registry_for(config,registry)
    pointer, etag = get_json(client, config.bucket, 'published/silver.json')
    if pointer is None and etag is None:
        return None, None, None
    _required(pointer, ('source_version','dataset_version','manifest_key','manifest_sha256'))
    if (not all(_digest(pointer[field]) for field in ('source_version','dataset_version','manifest_sha256'))
            or pointer['manifest_key'] != f'manifests/dataset_version={pointer["dataset_version"]}/silver.json'):
        raise SnapshotIntegrityError('Invalid published Silver pointer')
    manifest = read_silver_manifest(client, config, pointer['manifest_key'], key_version, binding, pointer['manifest_sha256'],registry,allow_historical)
    if allow_historical:
        reference=registry.snapshot_reference(manifest['key_version']);key_version,binding=reference['key_version'],reference['key_binding']
    validate_silver_manifest(manifest, pointer['manifest_key'], config, key_version, binding, pointer,registry)
    return pointer, etag, manifest


@measured_verify
def verify_published_silver(config, client, secret, key_version):
    """Read-only reuse check of the frozen published version; no build, local cache or S3 writes."""
    validate_secret(secret)
    validate_key_version(key_version)
    binding = key_binding(secret)
    registry=registry_for(config)
    registered_reference(registry,key_version,binding)
    pointer, etag, manifest = read_published_silver(client, config, key_version, binding,registry)
    if pointer is None:
        raise SnapshotIntegrityError('No published Silver snapshot exists')
    for table in manifest['tables'].values():
        response = client.get_object(Bucket=config.bucket, Key=table['parquet_key'])
        digest, size = hashlib.sha256(), 0
        try:
            while chunk := response['Body'].read(1024**2):
                digest.update(chunk)
                size += len(chunk)
        finally:
            response['Body'].close()
        if digest.hexdigest() != table['parquet_sha256'] or size != table['parquet_bytes']:
            raise SnapshotIntegrityError('Published Silver Parquet checksum or size mismatch')
    read_silver_manifest(client, config, pointer['manifest_key'], key_version, binding, pointer['manifest_sha256'],registry)
    if get_json(client, config.bucket, 'published/silver.json') != (pointer, etag):
        raise SnapshotIntegrityError('Published Silver pointer changed while verifying')
    return {'status': 'reused', 'verification_only': True, 'dataset_version': manifest['dataset_version'],
            'manifest_sha256': pointer['manifest_sha256'], 'key_version': key_version,
            'parquet_checksums_verified': len(manifest['tables']),
            'total_rows': sum(t['rows'] for t in manifest['tables'].values()),
            'total_parquet_bytes': sum(t['parquet_bytes'] for t in manifest['tables'].values()),
            'pointer_updated': False,'registry_verified':True,
            'hmac_verification':'KEY_BINDING_VERIFIED_ONLY','row_hmac_recomputed':False}


def verify_historical_snapshot(config,client,manifest_key,manifest_sha256,*,secret=None,key_version=None):
    """Explicit immutable manifest target; never claim full row HMAC from checksum verification."""
    if not _digest(manifest_sha256):raise SnapshotIntegrityError('Historical verification requires a trusted manifest SHA-256')
    registry=registry_for(config)
    if secret is None:
        if key_version is not None:raise SnapshotIntegrityError('Checksum-only verification must not claim an available key')
        version=binding=None
    else:
        validate_secret(secret);validate_key_version(key_version)
        version=key_version;binding=key_binding(secret);registered_reference(registry,version,binding)
    manifest=read_silver_manifest(client,config,manifest_key,version,binding,manifest_sha256,registry,allow_historical=secret is None,check_quality=False)
    for table in manifest['tables'].values():
        response=client.get_object(Bucket=config.bucket,Key=table['parquet_key']);digest=hashlib.sha256();size=0
        try:
            while chunk:=response['Body'].read(1024**2):digest.update(chunk);size+=len(chunk)
        finally:response['Body'].close()
        if digest.hexdigest()!=table['parquet_sha256'] or size!=table['parquet_bytes']:raise SnapshotIntegrityError('Historical Parquet checksum or size mismatch')
    registry_for(config,registry)
    return {'verification_only':True,'dataset_version':manifest['dataset_version'],'key_version':manifest['key_version'],
            'parquet_checksums_verified':7,'registry_verified':True,'pointer_updated':False,
            'hmac_verification':'KEY_BINDING_VERIFIED_ONLY' if secret is not None else 'NOT_PERFORMED_NO_KEY',
            'row_hmac_recomputed':False,'quality_gate_reexecuted':False,'schema_validation_reexecuted':False,
            'verification_scope':'historical-integrity-and-registered-binding-only',
            'eligible_for_current_processing_reuse':False}


def scoped_client(config):
    read = [f'{config.prefixes["bronze"]}/*', 'published/bronze.json',
            'manifests/dataset_version=*/bronze.json']
    write = [f'{config.prefixes["silver"]}/*', 'published/silver.json',
             'manifests/dataset_version=*/silver.json', 'quality/run_id=*/validation.json']
    policy = {'Version': '2012-10-17', 'Statement': [
        {'Effect': 'Allow', 'Action': ['s3:GetObject'],
         'Resource': [f'arn:aws:s3:::{config.bucket}/{p}' for p in read]},
        {'Effect': 'Allow', 'Action': ['s3:GetObject', 's3:PutObject'],
         'Resource': [f'arn:aws:s3:::{config.bucket}/{p}' for p in write]},
    ]}
    sts = boto3.client('sts', endpoint_url=config.endpoint, region_name=config.region,
                       aws_access_key_id=config.access_key, aws_secret_access_key=config.secret_key,
                       aws_session_token=config.session_token,
                       config=Config(signature_version='v4', connect_timeout=5, read_timeout=20))
    try:
        c = sts.assume_role(RoleArn='arn:aws:iam::000000000000:role/oulad-silver',
                            RoleSessionName='oulad-silver', Policy=json.dumps(policy), DurationSeconds=3600)['Credentials']
    finally:
        sts.close()
    return create_client(replace(config, access_key=c['AccessKeyId'], secret_key=c['SecretAccessKey'], session_token=c['SessionToken']), max_attempts=1)


@timed('download_checksum_readback')
def download_verified(client, bucket, key, path, digest, size):
    client.download_file(bucket, key, str(path))
    if checksum(path) != digest or path.stat().st_size != size:
        raise ValueError('Object checksum or size mismatch')


def output_stats(db, name, path, source_table):
    db.read_parquet(str(path)).create_view('s_'+name, replace=True)
    contract = load_contract(ROOT/'config/silver_schema_contract.json')
    validate_table_schema(db,name,'s_'+name,contract)
    expected = [(c['name'],c['type']) for c in contract['tables'][name]['columns']]
    actual = [(r[0], r[1]) for r in db.execute('DESCRIBE s_'+name).fetchall()]
    if actual != expected or 'id_student' in dict(actual):
        raise ValueError('Silver schema or identifier privacy mismatch')
    rows = db.execute('SELECT count(*) FROM s_'+name).fetchone()[0]
    if rows != source_table['rows']:
        raise ValueError('Silver row reconciliation failed')
    identity = db.execute(f'SELECT count(DISTINCT source_row_number),min(source_row_number),max(source_row_number) FROM s_{name}').fetchone()
    if identity != (rows, 1, rows):
        raise ValueError('Silver row lineage is not one-to-one')
    conditions = ' OR '.join(f'e."{c}" IS DISTINCT FROM s."{c}"' for c, _ in expected)
    differences = db.execute(f'''SELECT count(*) FROM expected_{name} e FULL OUTER JOIN s_{name} s
        USING(source_row_number) WHERE e.source_row_number IS NULL OR s.source_row_number IS NULL OR {conditions}''').fetchone()[0]
    if differences:
        raise ValueError('Silver read-back values differ from the approved transformation')
    nulls = db.execute('SELECT '+','.join(f'count(*) FILTER(WHERE "{c}" IS NULL)' for c, _ in actual)+' FROM s_'+name).fetchone()
    flags = {c: db.execute(f'SELECT count(*) FROM s_{name} WHERE "{c}"').fetchone()[0]
             for c, typ in actual if typ == 'BOOLEAN' and c not in ('disability','is_banked')}
    result = {'rows': rows, 'schema': [{'name': c, 'type': t} for c, t in actual],
              'null_counts': dict(zip((c for c, _ in actual), nulls)), 'flags': flags,
              'mismatched_rows': differences, 'status': 'verified'}
    if name == 'studentVle':
        result['sum_click'] = db.execute('SELECT sum(sum_click) FROM s_studentVle').fetchone()[0]
        if result['sum_click'] != source_table['sum_click']:
            raise ValueError('Silver click reconciliation failed')
    return result


def silver_relations(db, rules):
    from scripts.profile_oulad import RELATIONS, orphan_rows
    for child, parent, keys in RELATIONS:
        keys = tuple('student_key' if k == 'id_student' else k for k in keys)
        result = orphan_rows(db, 's_'+child, 's_'+parent, keys)
        metric(rules, 'FK-Silver', child+'->'+parent, result['orphan_rows']+result['uncheckable_key_rows'])
    metric(rules, 'FK-Silver-derived', 'studentAssessment->studentInfo', db.execute('''SELECT count(*) FROM s_studentAssessment s
        JOIN s_assessments a USING(id_assessment) WHERE NOT EXISTS (SELECT 1 FROM s_studentInfo i
        WHERE i.student_key=s.student_key AND i.code_module=a.code_module AND i.code_presentation=a.code_presentation)''').fetchone()[0])


def run_silver(config, client, secret, key_version, cache, reports, *, threads=1, sample_interval=0.1):
    if type(threads) is not int or not 1<=threads<=max(1,os.cpu_count() or 1):
        raise ValueError("DuckDB threads must be a positive integer within logical CPU count")
    validate_secret(secret)
    validate_key_version(key_version)
    registry=registry_for(config)
    reference=registered_reference(registry,key_version,key_binding(secret),active=True)
    start = time.perf_counter()
    run_id = uuid4().hex
    reports.mkdir(parents=True, exist_ok=True)
    report = {'run_id': run_id, 'started_utc': datetime.now(timezone.utc).isoformat(), 'status': 'running',
              'rules': [], 'tables': {}, 'environment': {'python': platform.python_version(), 'duckdb': duckdb.__version__}}
    rules = report['rules']
    db = None
    stage = 'input_manifest'
    performance = Performance(sample_interval).start()
    try:
        with phase('input_manifest_lineage'):
            bronze_pointer, _ = get_json(client, config.bucket, 'published/bronze.json')
            if not bronze_pointer:
                raise ValueError('Published Bronze is required')
            bronze, _ = get_json(client, config.bucket, bronze_pointer['manifest_key'])
            if (not bronze or bronze['status'] != 'complete' or fingerprint(bronze) != bronze_pointer['manifest_sha256']
                    or set(bronze['tables']) != set(SCHEMA) or bronze['source_version'] != bronze_pointer['source_version']):
                raise ValueError('Invalid Bronze manifest')
            binding = key_binding(secret)
            stage = 'published_silver_integrity'
            prior, etag, published_manifest = read_published_silver(client, config, key_version, binding,registry,allow_historical=True)
            if (bronze.get('dataset_version') != bronze_pointer.get('dataset_version')
                    or not _digest(bronze_pointer.get('dataset_version'))
                    or bronze_pointer['manifest_key'] != f'manifests/dataset_version={bronze_pointer["dataset_version"]}/bronze.json'):
                raise SnapshotIntegrityError('Bronze dataset lineage does not match its pointer')
            spec,domains = build_processing(ROOT, bronze_pointer, config, key_version, binding,reference)
            provenance = git_provenance(ROOT)
            report['git'] = provenance
            report['processing_code_version'] = spec['code_version']
            version = fingerprint({'source_version': bronze['source_version'], 'processing': spec})
            report.update(dataset_version=version, source_version=bronze['source_version'], key_version=key_version)
            work = cache/'silver'/version
            work.mkdir(parents=True, exist_ok=True)
            spill = work/('spill-'+run_id)
            spill.mkdir()
            db = duckdb.connect(config={'memory_limit': '768MB', 'threads': threads, 'preserve_insertion_order': True, 'temp_directory': str(spill)})
            manifest_key = f'manifests/dataset_version={version}/silver.json'
            stored_manifest = (published_manifest if prior and prior['manifest_key'] == manifest_key else
                               read_silver_manifest(client, config, manifest_key, key_version, binding,registry=registry))
            if stored_manifest and (stored_manifest.get('status') != 'complete' or stored_manifest.get('processing') != spec):
                raise ValueError('Stored Silver manifest does not match contract')
        with phase('bronze_read_verify'):
            for name, (columns, _) in SCHEMA.items():
                stage = 'download_bronze:'+name
                t = bronze['tables'][name]
                expected_key = f'{config.prefixes["bronze"]}/source_version={bronze["source_version"]}/table={name}/part-00000.parquet'
                if t['parquet_key'] != expected_key or t['status'] != 'verified':
                    raise ValueError('Bronze table identity mismatch')
                target = work/('input-'+name+'.parquet')
                download_verified(client, config.bucket, t['parquet_key'], target, t['parquet_sha256'], t['parquet_bytes'])
                db.read_parquet(str(target)).create_view('b_'+name)
                expected_schema = [(c, 'VARCHAR') for c in columns.split()]+[('source_row_number','BIGINT'),('source_sha256','VARCHAR')]
                if [(r[0],r[1]) for r in db.execute('DESCRIBE b_'+name).fetchall()] != expected_schema:
                    raise ValueError('Unexpected Bronze schema')
                n = db.execute('SELECT count(*) FROM b_'+name).fetchone()[0]
                if n != t['rows'] or db.execute(f'SELECT count(*) FROM b_{name} WHERE source_sha256 IS DISTINCT FROM ?', [t['source_sha256']]).fetchone()[0]:
                    raise ValueError('Bronze count or lineage mismatch')
        stage = 'quality_before_hmac'
        with phase('quality_lexical'):
            lexical_checks(db, rules)
        with phase('normalize_view_definition'):
            typed_views(db)
        with phase('quality_typed_normalize_execution'):
            typed_checks(db, rules, domains)
        stage = 'hmac'
        with phase('pseudonymization_identity_materialization'):
            make_identity(db, secret)
        distinct, pseudonyms = db.execute('SELECT count(*),count(DISTINCT student_key) FROM student_identity').fetchone()
        metric(rules, 'SEC-01-collision', 'students', distinct-pseudonyms)
        metric(rules, 'SEC-01-format', 'students', db.execute("SELECT count(*) FROM student_identity WHERE NOT regexp_full_match(student_key,'[0-9a-f]{64}')").fetchone()[0])
        assert_gate(rules)
        report['hmac'] = {'key_version': key_version, 'distinct_students': distinct, 'distinct_student_keys': pseudonyms,
                          'consistent_across_tables': True, 'raw_id_columns_removed': True}
        manifest = {'status': 'building', 'source_version': bronze['source_version'], 'dataset_version': version,
                    'input': bronze_pointer, 'processing': spec, 'key_version': key_version, 'key_binding': binding,
                    'created_utc': report['started_utc'], 'tables': {},
                    'lineage':make_lineage(spec,bronze_pointer,provenance)}
        for name in SCHEMA:
            stage = 'transform:'+name
            table_start = time.perf_counter()
            with phase('silver_view_definition'):
                silver_view(db, name)
            key = f'{config.prefixes["silver"]}/dataset_version={version}/table={name}/part-00000.parquet'
            local = work/('output-'+name+'.parquet')
            if stored_manifest:
                old = stored_manifest['tables'][name]
                if old['parquet_key'] != key:
                    raise ValueError('Silver object path mismatch')
                with phase('reuse_output_download'):
                    download_verified(client, config.bucket, key, local, old['parquet_sha256'], old['parquet_bytes'])
                digest = old['parquet_sha256']
            else:
                if local.exists():
                    local.unlink()
                with phase('parquet_materialization_combined_transform'):
                    db.execute('COPY (SELECT * FROM expected_'+name+' ORDER BY source_row_number) TO ? (FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 122880)', [str(local)])
                with phase('parquet_checksum'):
                    digest = checksum(local)
            # Validate all tables locally before uploading any Silver object.
            with phase('output_validation_combined_transform'):
                result = output_stats(db, name, local, bronze['tables'][name])
            result.update(input_rows=bronze['tables'][name]['rows'], parquet_key=key,
                          parquet_sha256=digest, parquet_bytes=local.stat().st_size,
                          source_sha256=bronze['tables'][name]['source_sha256'],
                          processing_seconds=round(time.perf_counter()-table_start,3))
            if stored_manifest and {k:v for k,v in result.items() if k!='processing_seconds'} != {k:v for k,v in stored_manifest['tables'][name].items() if k!='processing_seconds'}:
                raise ValueError('Silver rerun differs from committed statistics')
            report['tables'][name] = result
            manifest['tables'][name] = result
            print(name+': '+str(result['rows'])+' Silver rows verified', flush=True)
        stage = 'quality_after_hmac'
        with phase('quality_post_hmac'):
            silver_relations(db, rules)
            for table, predicate, severity, rule in [
                ('studentVle', 'pre_course_activity', 'INFO', 'TIM-01'),
                ('studentVle', 'post_course_activity', 'INFO', 'TIM-01-after'),
                ('studentRegistration', 'registration_before_course', 'INFO', 'TIM-01'),
                ('studentRegistration', 'unregistration_after_course', 'WARNING', 'TIM-03-after'),
                ('studentAssessment', 'submission_before_course AND is_banked', 'WARNING', 'TIM-02-banked'),
                ('studentAssessment', 'submission_before_course AND NOT is_banked', 'WARNING', 'TIM-02-not-banked'),
                ('studentAssessment', 'submission_after_course', 'WARNING', 'TIM-02-after'),
            ]:
                metric(rules, rule, table, db.execute(f'SELECT count(*) FROM s_{table} WHERE {predicate}').fetchone()[0], severity)
            metric(rules, 'CON-01-missing-unregistration', 'studentRegistration', db.execute('''SELECT count(*)
            FROM s_studentRegistration r JOIN s_studentInfo i USING(code_module,code_presentation,student_key)
            WHERE i.final_result='Withdrawn' AND r.date_unregistration IS NULL''').fetchone()[0], 'WARNING')
            metric(rules, 'CON-01-recorded-unregistration', 'studentRegistration', db.execute('''SELECT count(*)
            FROM s_studentRegistration r JOIN s_studentInfo i USING(code_module,code_presentation,student_key)
            WHERE i.final_result<>'Withdrawn' AND r.date_unregistration IS NOT NULL''').fetchone()[0], 'WARNING')
            metric(rules, 'MAP-01-approved', 'studentInfo.imd_band_normalized', db.execute("SELECT count(*) FROM s_studentInfo WHERE imd_band='10-20'").fetchone()[0], 'INFO')
            for name in SCHEMA:
                for column in SCHEMA[name][0].split():
                    destination = 'student_key' if column == 'id_student' else column
                    source_null = db.execute(f'SELECT count(*) FROM b_{name} WHERE "{column}" IS NULL').fetchone()[0]
                    metric(rules, 'REC-NULL', name+'.'+destination, abs(source_null-report['tables'][name]['null_counts'][destination]))
            # Exact and business multiplicity are measured without removing any source rows.
            db.execute('''CREATE TEMP TABLE multiplicities AS SELECT code_module,code_presentation,id_student,id_site,date,
            sum_click,count(*) n FROM t_studentVle GROUP BY ALL''')
            exact = db.execute('SELECT sum(n-1) FROM multiplicities').fetchone()[0]
            business = db.execute('''SELECT sum(n-1) FROM (SELECT sum(n) n FROM multiplicities
            GROUP BY code_module,code_presentation,id_student,id_site,date)''').fetchone()[0]
            metric(rules, 'DUP-01', 'studentVle', exact, 'WARNING')
            metric(rules, 'KEY-02', 'studentVle', business, 'WARNING')
            report['activity_scope'] = [dict(zip(('scope','rows','clicks'), r)) for r in db.execute('SELECT activity_scope,count(*),sum(sum_click) FROM s_studentVle GROUP BY 1 ORDER BY 1').fetchall()]
            metric(rules, 'REC-01-click-ledger', 'studentVle', abs(sum(r['clicks'] for r in report['activity_scope'])-bronze['tables']['studentVle']['sum_click']))
        stage = 'independent_schema_validation'
        with phase('schema_contract'):
            report['schema_validation'] = validate_silver(db,load_contract(ROOT/'config/silver_schema_contract.json'),
                                                         sources=bronze['tables'],secret=secret)
        report['gx'] = gx_gate(rules)
        assert_gate(rules)
        with phase('pre_commit_integrity'):
            if build_processing(ROOT, bronze_pointer, config, key_version, binding,reference)[0] != spec:
                raise SnapshotIntegrityError('Processing dependencies changed during the Silver run')
            registry_for(config,registry)
            registered_reference(registry,key_version,binding,active=True)
            manifest.update(status='complete', quality={'rules': rules, 'gx': report['gx'],
                'hmac': report['hmac'], 'activity_scope': report['activity_scope'], 'quarantined_rows': 0,
                'schema_validation':report['schema_validation']})
        if stored_manifest:
            if stored_manifest['quality'] != manifest['quality']:
                raise ValueError('Silver rerun quality metrics differ from committed manifest')
            manifest = stored_manifest
        else:
            for name, t in report['tables'].items():
                stage = 'upload_readback:'+name
                local = work/('output-'+name+'.parquet')
                with phase('minio_upload_parquet'):
                    put_file_once(client, config.bucket, t['parquet_key'], local, t['parquet_sha256'])
                readback = work/('readback-'+name+'.parquet')
                with phase('upload_readback_validation'):
                    download_verified(client, config.bucket, t['parquet_key'], readback, t['parquet_sha256'], t['parquet_bytes'])
                    output_stats(db, name, readback, bronze['tables'][name])
            stage = 'manifest_commit'
            with phase('manifest_commit'):
                local_manifest = work/'silver.json'
                local_manifest.write_bytes(canonical(manifest))
                put_file_once(client, config.bucket, manifest_key, local_manifest, fingerprint(manifest))
        stage = 'manifest_readback_integrity'
        with phase('publication_or_reuse_integrity'):
            committed = read_silver_manifest(client, config, manifest_key, key_version, binding, fingerprint(manifest),registry)
            if committed != manifest:
                raise SnapshotIntegrityError('Committed Silver manifest differs from the verified snapshot')
            if get_json(client, config.bucket, 'published/bronze.json')[0] != bronze_pointer:
                raise ValueError('Bronze pointer changed during Silver run')
            stage = 'publish'
            registry_for(config,registry)
            registered_reference(registry,key_version,binding,active=True)
            changed = publish_pointer(client, config.bucket, 'published/silver.json', manifest, manifest_key, prior, etag,
                validate_manifest=lambda m: validate_silver_manifest(
                    m, manifest_key, config, key_version, binding, registry=registry))
        report.update(status='reused' if stored_manifest else 'published', pointer_updated=changed,
                      manifest_key=manifest_key, total_rows=sum(t['rows'] for t in report['tables'].values()),
                      total_parquet_bytes=sum(t['parquet_bytes'] for t in report['tables'].values()))
        return report
    except Exception as error:
        report.update(status='failed', error_type=type(error).__name__, failed_stage=stage)
        # No raw parser rows, exception strings, identifiers, key material or signed requests in logs.
        raise
    finally:
        if db is not None:
            db.close()
        report['performance'] = performance.finish(rows=report.get('total_rows',0),
            input_bytes=sum(t['parquet_bytes'] for t in bronze['tables'].values()) if 'bronze' in locals() and isinstance(bronze,dict) and 'tables' in bronze else 0,
            output_bytes=report.get('total_parquet_bytes',0))
        report['performance']['duckdb_threads'] = threads
        report.update(finished_utc=datetime.now(timezone.utc).isoformat(), processing_seconds=round(time.perf_counter()-start,3))
        report_path = reports/(run_id+'.json')
        report_path.write_bytes(canonical(report))
        try:
            client.put_object(Bucket=config.bucket, Key=f'quality/run_id={run_id}/validation.json', Body=canonical(report), ContentType='application/json')
        except Exception:
            report['quality_upload_failed'] = True
            report_path.write_bytes(canonical(report))
