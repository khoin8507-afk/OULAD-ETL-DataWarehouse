"""Local, explicitly approved Gold artifacts. No S3 writes or secret material."""
import ast
from contextlib import contextmanager
import importlib.metadata as metadata
import json
from pathlib import Path,PurePosixPath
import platform
import re
import shutil

import duckdb
from scripts.profile_oulad import checksum
from src.extract.oulad import canonical,fingerprint
from src.gold.sources import decode,GoldSourceError
from src.load.storage import ROOT
from src.gold.test_contract import validate_required_tests

CONTRACT='oulad-gold-acceptance-v1'
COUNTS={'staging':{38},'dimensions':{59},'facts':{20,79},'marts':{15},'kpis':{16},'warehouse':{110}}
COMPLETE_PARENTS=['--indirect-selection','cautious']

def digest(value):
    if not isinstance(value,str) or not re.fullmatch('[0-9a-f]{64}',value):raise GoldSourceError('Invalid acceptance identity')
    return value

def processing_files(root,version=4):
    root=Path(root);found=set();pending=['scripts/run_gold_staging.py','scripts/run_gold_dimensions.py','scripts/run_gold_facts.py','scripts/verify_gold_acceptance.py']
    if version>=2:pending.append('scripts/run_gold_marts.py')
    if version>=3:pending.append('scripts/run_gold_kpis.py')
    if version>=4:pending+=['scripts/run_gold_warehouse.py','scripts/benchmark_gold.py']
    # Same local-import closure approach as Silver versioning, without importing GX.
    while pending:
        relative=pending.pop()
        if relative in found:continue
        p=root/relative
        if not p.is_file() or p.is_symlink():raise GoldSourceError('Missing or linked Gold processing dependency')
        found.add(relative)
        for node in ast.walk(ast.parse(p.read_text(encoding='utf-8-sig'))):
            if isinstance(node,ast.Import):modules=[a.name for a in node.names]
            elif isinstance(node,ast.ImportFrom):
                if node.level:raise GoldSourceError('Relative processing imports require resolution')
                modules=[node.module or '']+[(node.module or '')+'.'+a.name for a in node.names]
            else:continue
            for module in modules:
                if module.split('.')[0] not in ('src','scripts'):continue
                file=module.replace('.','/')+'.py';package=module.replace('.','/')+'/__init__.py'
                if (root/file).is_file():pending.append(file)
                elif (root/package).is_file():pending.append(package)
                elif (isinstance(node,ast.Import) or module==node.module) and not (root/module.replace('.','/')).is_dir():raise GoldSourceError('Unresolved processing import')
                parts=module.split('.')
                for i in range(1,len(parts)):
                    init='/'.join(parts[:i])+'/__init__.py'
                    if (root/init).is_file():pending.append(init)
    for folder in ('dbt/models','dbt/macros','dbt/tests','tests/gold'):
        found.update(p.relative_to(root).as_posix() for p in (root/folder).rglob('*') if p.is_file() and p.suffix in ('.sql','.yml','.yaml','.py'))
    found.update(('dbt/dbt_project.yml','dbt/profiles.yml.example','dbt/requirements.in','dbt/requirements.lock','config/silver_schema_contract.json'))
    if version>=4:found.add('config/gold_test_registry.json')
    if any(not (root/n).is_file() or (root/n).is_symlink() for n in found):raise GoldSourceError('Gold processing assets missing or linked')
    return sorted(found)

def processing_identity(root=ROOT,legacy=False,version=None):
    processing_version=(1 if legacy else 4) if version is None else version
    if processing_version not in (1,2,3,4):raise GoldSourceError('Unknown Gold processing version')
    root=Path(root);locked={}
    for line in (root/'dbt/requirements.lock').read_text(encoding='utf-8').splitlines():
        if not line or line.startswith('#'):continue
        if not re.fullmatch(r'[A-Za-z0-9_.-]+==[A-Za-z0-9_.+!-]+',line):raise GoldSourceError('Gold lock requires exact public versions')
        name,version=line.split('==');name=re.sub('[-_.]+','-',name).lower()
        if name in locked:raise GoldSourceError('Duplicate Gold dependency')
        try:actual=metadata.version(name)
        except metadata.PackageNotFoundError:raise GoldSourceError('Gold dependency missing') from None
        if actual!=version:raise GoldSourceError('Gold dependency does not match lock')
        locked[name]=version
    if not locked or not {'dbt-core','dbt-duckdb','duckdb','boto3','python-dotenv'}<=locked.keys():raise GoldSourceError('Gold lock incomplete')
    for line in (root/'dbt/requirements.in').read_text(encoding='utf-8').splitlines():
        if not line or line.startswith('#'):continue
        if not re.fullmatch(r'[A-Za-z0-9_.-]+==[A-Za-z0-9_.+!-]+',line):raise GoldSourceError('Direct Gold dependencies must be pinned')
        name,version=line.split('==')
        if locked.get(re.sub('[-_.]+','-',name).lower())!=version:raise GoldSourceError('Gold direct dependencies disagree with lock')
    spec={'contract':'oulad-gold-processing-v'+str(processing_version),'files':{n:checksum(root/n) for n in processing_files(root,processing_version)},
          'dependency_lock_sha256':checksum(root/'dbt/requirements.lock'),'dependencies':dict(sorted(locked.items())),
          'runtime':{'python':platform.python_version(),'implementation':platform.python_implementation(),'system':platform.system(),'machine':platform.machine()}}
    spec['fingerprint']=fingerprint(spec)
    return spec

def relative_file(work,name):
    if not isinstance(name,str) or '\\' in name:raise GoldSourceError('Invalid acceptance path')
    parts=PurePosixPath(name)
    if parts.is_absolute() or ':' in name or any(x in ('..','.') for x in parts.parts):raise GoldSourceError('Acceptance path escapes workspace')
    p=Path(work)/name
    if not p.is_file() or any(x.is_symlink() for x in (p,*p.parents)) or not p.resolve().is_relative_to(Path(work).resolve()):raise GoldSourceError('Acceptance artifact missing or linked')
    return p

def test_evidence(work,results,dbt_manifest,stage,root=ROOT,strict=True):
    rp=relative_file(work,results);mp=relative_file(work,dbt_manifest)
    r=decode(rp.read_bytes());m=decode(mp.read_bytes());rows=r.get('results',[])
    if (not rows or r.get('metadata',{}).get('invocation_id')!=m.get('metadata',{}).get('invocation_id')
        or r.get('metadata',{}).get('dbt_version')!=m.get('metadata',{}).get('dbt_version')
        or not r.get('metadata',{}).get('invocation_id')):raise GoldSourceError('dbt invocation evidence differs')
    ids=[x.get('unique_id') for x in rows]
    if any(not isinstance(x,str) for x in ids) or len(set(ids))!=len(ids) or any(x.get('status') not in ('pass','success') for x in rows):raise GoldSourceError('dbt results incomplete or failed')
    tests=[x for x in rows if x['unique_id'].startswith('test.')]
    if len(tests) not in COUNTS[stage] or any(x['status']!='pass' or x['unique_id'] not in m.get('nodes',{}) for x in tests):raise GoldSourceError('Required Gold tests not passed')
    contract=validate_required_tests(r,m,stage,root) if strict else None
    result={'results_file':results,'results_sha256':checksum(rp),'manifest_file':dbt_manifest,'manifest_sha256':checksum(mp),
            'dbt_version':r['metadata'].get('dbt_version'),'test_ids':sorted(x['unique_id'] for x in tests),'tests_passed':len(tests)}
    if strict:result['required_test_contract']=contract
    return result

def write_report(work,report):
    (Path(work)/'acceptance.json').write_text(json.dumps(report,indent=2),encoding='utf-8')

@contextmanager
def recorded_run(workspace,factory):
    work=factory(workspace);report={'status':'RUNNING','phase':'preflight','minio_writes':0}
    try:yield work,report
    except Exception as e:
        report.update(status='FAIL',error_type=type(e).__name__,secret_values_printed=False)
        raise
    finally:write_report(work,report)

def seal_acceptance(work,filename,stage,report,processing,silver,results,dbt_manifest,parent=None,root=ROOT):
    work=Path(work)
    if (work/'gold-acceptance.json').exists():raise GoldSourceError('Accepted Gold workspace is immutable; use a new copy')
    if stage not in COUNTS or report.get('status')!='PASS':raise GoldSourceError('Only successful Gold runs can be accepted')
    if processing!=processing_identity(root):raise GoldSourceError('Gold processing changed during build')
    for name in ('dataset_version','manifest_sha256','processing_code_version'):digest(silver.get(name))
    if not isinstance(silver.get('key_version'),str) or not re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,63}',silver['key_version']):raise GoldSourceError('Silver key version missing')
    if stage!='staging':digest(parent)
    db=relative_file(work,filename)
    if db.parent!=work.resolve() or db.name not in ('staging.duckdb','dimensions.duckdb'):raise GoldSourceError('Only own local database can be sealed')
    # Called only after subprocesses and all Python connections to this new DB closed.
    with duckdb.connect(str(db)) as conn:conn.execute('checkpoint')
    if Path(str(db)+'.wal').exists():raise GoldSourceError('Gold database not checkpointed')
    evidence=test_evidence(work,results,dbt_manifest,stage,root=root)
    if evidence['dbt_version']!=processing['dependencies']['dbt-core']:raise GoldSourceError('dbt evidence/runtime version differs')
    report['phase']='complete';write_report(work,report)
    manifest={'contract':CONTRACT,'status':'complete','stage':stage,'silver':silver,'parent_acceptance_sha256':parent,
              'artifact':{'file':filename,'sha256':checksum(db),'bytes':db.stat().st_size},'processing':processing,
              'validation':evidence,'report':{'file':'acceptance.json','sha256':checksum(work/'acceptance.json')}}
    raw=canonical(manifest);path=work/'gold-acceptance.json'
    with path.open('xb') as out:out.write(raw);out.flush()
    h=fingerprint(manifest)
    verify_acceptance(work,h,silver['dataset_version'],silver['manifest_sha256'],stage,root=root)
    return h

def verify_acceptance(work,expected_sha256,dataset,source_manifest,stage,root=ROOT):
    work=Path(work).resolve();digest(expected_sha256);digest(dataset);digest(source_manifest)
    p=relative_file(work,'gold-acceptance.json')
    if p.stat().st_size>2*1024*1024 or checksum(p)!=expected_sha256:raise GoldSourceError('Gold acceptance checksum differs')
    m=decode(p.read_bytes())
    if set(m)!=set(('contract','status','stage','silver','parent_acceptance_sha256','artifact','processing','validation','report')) or m['contract']!=CONTRACT or m['status']!='complete' or m['stage']!=stage or stage not in COUNTS:raise GoldSourceError('Gold acceptance contract invalid')
    s=m['silver']
    if set(s)!=set(('dataset_version','manifest_sha256','processing_code_version','key_version')) or s['dataset_version']!=dataset or s['manifest_sha256']!=source_manifest:raise GoldSourceError('Gold Silver lineage differs')
    digest(s['processing_code_version'])
    if not isinstance(s['key_version'],str) or not re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,63}',s['key_version']):raise GoldSourceError('Gold key version invalid')
    if stage=='staging':
        if m['parent_acceptance_sha256'] is not None:raise GoldSourceError('Unexpected Gold parent')
    else:digest(m['parent_acceptance_sha256'])
    contract=m['processing'].get('contract')
    versions={'oulad-gold-processing-v1':1,'oulad-gold-processing-v2':2,'oulad-gold-processing-v3':3,'oulad-gold-processing-v4':4}
    if contract not in versions:raise GoldSourceError('Unknown Gold processing contract')
    if m['processing']!=processing_identity(root,version=versions[contract]):raise GoldSourceError('Gold processing fingerprint or dependency differs')
    artifact=m['artifact'];db=relative_file(work,artifact.get('file'))
    if (set(artifact)!=set(('file','sha256','bytes')) or db.parent!=work or db.name!=('staging.duckdb' if stage=='staging' else 'dimensions.duckdb')
        or type(artifact['bytes']) is not int or artifact['bytes']<=0 or Path(str(db)+'.wal').exists()
        or db.stat().st_size!=artifact['bytes'] or checksum(db)!=artifact['sha256']):raise GoldSourceError('Gold artifact checksum/checkpoint differs')
    receipt=m['report'];rp=relative_file(work,receipt.get('file'))
    report=decode(rp.read_bytes())
    if (receipt.get('file')!='acceptance.json' or checksum(rp)!=receipt.get('sha256') or report.get('status')!='PASS'
        or report.get('source_dataset')!=dataset or report.get('source_manifest_sha256')!=source_manifest
        or report.get('key_version',s['key_version'])!=s['key_version']):raise GoldSourceError('Gold run report differs')
    v=m['validation']
    if test_evidence(work,v.get('results_file'),v.get('manifest_file'),stage,root=root,strict=(versions[contract]>=4))!=v or v['dbt_version']!=m['processing']['dependencies']['dbt-core']:raise GoldSourceError('Gold validation evidence differs')
    return m

def copy_verified_artifact(source,destination,expected_sha256,dataset,source_manifest,stage,root=ROOT):
    source=Path(source).resolve();destination=Path(destination).resolve()
    m=verify_acceptance(source,expected_sha256,dataset,source_manifest,stage,root=root)
    original=relative_file(source,m['artifact']['file'])
    if destination.is_relative_to(source) or destination.name!=original.name or destination.exists() or destination.is_symlink() or (destination.parent/'gold-acceptance.json').exists():raise GoldSourceError('Use a new separate Gold database copy')
    with original.open('rb') as inp,destination.open('xb') as out:shutil.copyfileobj(inp,out,1024*1024)
    if checksum(destination)!=m['artifact']['sha256']:raise GoldSourceError('Gold database copy checksum differs')
    verify_acceptance(source,expected_sha256,dataset,source_manifest,stage,root=root)
    return m
