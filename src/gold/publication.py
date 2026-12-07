"""Gold immutable publication and CAS. Separate from unchanged seven-table Silver gates."""
import hashlib,json,re,zipfile
from pathlib import Path
from botocore.exceptions import ClientError,HTTPClientError,EndpointConnectionError,ConnectTimeoutError,ParamValidationError,BotoCoreError
from src.load.publication import (get_json,PublicationConflict,PublicationRetryable,PublicationIndeterminate,PublicationUnsupported,PublicationIntegrityError)
from src.gold.storage import canonical,fingerprint
from src.gold.acceptance import verify_acceptance
from src.gold.sources import GoldSourceError,decode
from scripts.profile_oulad import checksum

CONTRACT='oulad-gold-publication-v1';POINTER='published/gold.json'
TABLES={'stg_courses','stg_student_registration','stg_student_vle','stg_vle','dim_course','dim_student','dim_resource','dim_relative_day','fact_enrollment','fact_activity_daily','mart_weekly_engagement','mart_weekly_resource','kpi_weekly_engagement','kpi_weekly_resource'}

def operation_version():
    root=Path(__file__).resolve().parents[2]
    names=('src/gold/publication.py','src/gold/storage.py','scripts/operate_gold.py',
           'src/gold/acceptance.py','src/gold/sources.py','src/gold/kpi_contract.py','src/gold/test_contract.py',
           'src/load/publication.py','src/load/storage.py','src/load/credentials.py','src/load/private_config.py',
           'src/extract/oulad.py','scripts/profile_oulad.py','config/gold_test_registry.json','dbt/requirements.lock')
    return fingerprint({n:checksum(root/n) for n in names})
def require(ok,message):
    if not ok:raise PublicationIntegrityError(message)
def body(client,bucket,key,limit=8*1024*1024):
    r=client.get_object(Bucket=bucket,Key=key)
    try:data=r['Body'].read(limit+1)
    finally:r['Body'].close()
    require(len(data)<=limit,'Gold metadata exceeds limit');return data
def object_sha(client,bucket,key):
    r=client.get_object(Bucket=bucket,Key=key);h=hashlib.sha256();size=0
    try:
        while block:=r['Body'].read(1048576):h.update(block);size+=len(block)
    finally:r['Body'].close()
    return h.hexdigest(),size
def put_once(client,bucket,key,path):
    path=Path(path);h=checksum(path)
    require(path.stat().st_size<5*1024**3,'Gold single PUT limit exceeded')
    try:
        with path.open('rb') as f:client.put_object(Bucket=bucket,Key=key,Body=f,ContentLength=path.stat().st_size,IfNoneMatch='*',Metadata={'sha256':h})
    except ClientError as e:
        if e.response.get('ResponseMetadata',{}).get('HTTPStatusCode')!=412:raise
    require(object_sha(client,bucket,key)==(h,path.stat().st_size),'Immutable Gold object checksum differs')
def etag_ok(e):return isinstance(e,str) and len(e)>2 and e[0]==e[-1]=='"' and all(32<ord(c)<127 and c!='"' for c in e[1:-1])
def cas(client,bucket,key,desired,previous,etag):
    require(isinstance(desired,dict) and (previous is None and etag is None or isinstance(previous,dict) and etag_ok(etag)),'Gold CAS observation malformed')
    if get_json(client,bucket,key)!=(previous,etag):raise PublicationConflict('Gold pointer observation is stale')
    if previous==desired:return {'status':'reused','updated':False,'pointer':desired,'etag':etag}
    meta=getattr(client,'meta',None)
    if meta is not None:
        members=meta.service_model.operation_model('PutObject').input_shape.members
        if not {'IfMatch','IfNoneMatch'}<=set(members) or meta.config.retries.get('total_max_attempts')!=1:raise PublicationUnsupported('Gold CAS requires supported conditional PUT and single attempt')
    try:client.put_object(Bucket=bucket,Key=key,Body=canonical(desired),ContentType='application/json',**({'IfMatch':etag} if previous is not None else {'IfNoneMatch':'*'}))
    except ParamValidationError:raise PublicationUnsupported('Gold CAS unavailable; no unconditional fallback') from None
    except (ClientError,HTTPClientError,EndpointConnectionError,ConnectTimeoutError) as e:
        conflict=False
        if isinstance(e,ClientError):
            status=e.response.get('ResponseMetadata',{}).get('HTTPStatusCode');code=e.response.get('Error',{}).get('Code')
            if status==501 or code in ('NotImplemented','InvalidRequest','InvalidArgument'):raise PublicationUnsupported('Gold server rejected CAS') from None
            if status not in (409,412) and not (isinstance(status,int) and status>=500):raise
            conflict=status in (409,412)
        try:current,current_etag=get_json(client,bucket,key)
        except (BotoCoreError,ClientError):raise PublicationIndeterminate('Gold write outcome unknown; no automatic retry') from None
        if current==desired:return {'status':'published_readback','updated':True,'pointer':current,'etag':current_etag}
        if conflict or (current,current_etag)!=(previous,etag):raise PublicationConflict('Gold concurrent pointer conflict') from None
        raise PublicationRetryable('Gold write not observed; fresh verification required before retry') from None
    current,current_etag=get_json(client,bucket,key);require(current==desired and etag_ok(current_etag),'Gold CAS post-write readback differs')
    return {'status':'published','updated':True,'pointer':current,'etag':current_etag}

def make_bundle(workspace,acceptance_sha,producer_root,output):
    source=Path(workspace).resolve();code=Path(producer_root).resolve();out=Path(output);out.mkdir(exist_ok=False)
    raw=(source/'gold-acceptance.json').read_bytes();require(hashlib.sha256(raw).hexdigest()==acceptance_sha,'Approved Gold acceptance bytes differ');a=decode(raw);s=a['silver']
    verify_acceptance(source,acceptance_sha,s['dataset_version'],s['manifest_sha256'],'warehouse',root=code)
    r=decode((source/'acceptance.json').read_bytes());require(set(r['parquet'])==TABLES and r['fact_clicks']==39605099 and r['eligible_clicks']==37342849,'Gold warehouse scope differs')
    for n,t in r['parquet'].items():
        f=source/t['file'];require(f.resolve().is_relative_to(source) and not f.is_symlink() and checksum(f)==t['sha256'] and f.stat().st_size==t['bytes'],'Gold candidate Parquet changed')
    operation=operation_version()
    version=fingerprint({'silver':s,'processing':a['processing']['fingerprint'],'acceptance':acceptance_sha,'operation':operation,'artifact':a['artifact']['sha256'],'parquet':{n:t['sha256'] for n,t in sorted(r['parquet'].items())}})
    prefix=f'gold/dataset_version={version}/';files={};tables={}
    for n,t in sorted(r['parquet'].items()):
        key=prefix+'table='+n+'/part-00000.parquet';files[key]=source/t['file'];tables[n]={**t,'key':key,'status':'verified'}
    dbkey=prefix+'serving/dimensions.duckdb';files[dbkey]=source/a['artifact']['file']
    for name in ('gold-acceptance.json','acceptance.json',a['validation']['results_file'],a['validation']['manifest_file']):files[prefix+'metadata/'+name]=source/name
    archive=out/'producer-code.zip'
    with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED) as z:
        for name,h in sorted(a['processing']['files'].items()):
            p=code/name;require(p.resolve().is_relative_to(code) and not p.is_symlink() and checksum(p)==h,'Gold frozen producer changed');info=zipfile.ZipInfo(name,date_time=(2000,1,1,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED;z.writestr(info,p.read_bytes())
    codekey=prefix+'metadata/producer-code.zip';files[codekey]=archive
    manifest={'contract':CONTRACT,'status':'complete','dataset_version':version,'silver':s,'processing_fingerprint':a['processing']['fingerprint'],'gold_acceptance_sha256':acceptance_sha,'tables':tables,'artifact':{'key':dbkey,'sha256':a['artifact']['sha256'],'bytes':a['artifact']['bytes']},'producer':{'key':codekey,'sha256':checksum(archive),'files':a['processing']['files']},'files':{k:{'sha256':checksum(p),'bytes':p.stat().st_size} for k,p in sorted(files.items())},'validation':{'required_test_contract':a['validation']['required_test_contract'],'test_count':110,'models':14,'fact_clicks':39605099,'eligible_clicks':37342849,'engagement_rows':817,'resource_rows':8613}}
    manifest['operation_version']=operation
    key=f'manifests/gold/dataset_version={version}/gold.json';f=out/'gold.json';f.write_bytes(canonical(manifest));files[key]=f
    pointer={'contract':CONTRACT,'dataset_version':version,'manifest_key':key,'manifest_sha256':checksum(f)}
    return {'manifest':manifest,'manifest_key':key,'pointer':pointer,'files':files}

def validate_manifest(m):
    require(isinstance(m,dict) and m.get('contract')==CONTRACT and m.get('status')=='complete' and re.fullmatch('[0-9a-f]{64}',str(m.get('dataset_version',''))),'Gold manifest invalid')
    v=m['dataset_version'];prefix=f'gold/dataset_version={v}/';require(set(m.get('tables',{}))==TABLES and isinstance(m.get('files'),dict),'Gold tables/files incomplete')
    require(re.fullmatch('[0-9a-f]{64}',str(m.get('operation_version',''))) and re.fullmatch('[0-9a-f]{64}',str(m.get('gold_acceptance_sha256',''))),'Gold operation/acceptance identity missing')
    require(v==fingerprint({'silver':m['silver'],'processing':m['processing_fingerprint'],'acceptance':m['gold_acceptance_sha256'],'operation':m['operation_version'],'artifact':m['artifact']['sha256'],'parquet':{n:t['sha256'] for n,t in sorted(m['tables'].items())}}),'Gold dataset identity differs')
    for n,t in m['tables'].items():require(t.get('key')==prefix+'table='+n+'/part-00000.parquet' and t.get('status')=='verified' and type(t.get('rows')) is int and t['rows']>=0,'Gold table contract invalid')
    for k,x in m['files'].items():require(k.startswith(prefix) and '..' not in k.split('/') and '\\' not in k and re.fullmatch('[0-9a-f]{64}',str(x.get('sha256',''))) and type(x.get('bytes')) is int and x['bytes']>0,'Gold file scope/identity invalid')
    require(m['artifact']['key']==prefix+'serving/dimensions.duckdb' and m['producer']['key']==prefix+'metadata/producer-code.zip','Gold artifact scope differs')
    metadata=('gold-acceptance.json','acceptance.json','target/run_results.json','target/manifest.json','producer-code.zip')
    expected={prefix+'table='+n+'/part-00000.parquet' for n in TABLES}|{prefix+'serving/dimensions.duckdb'}|{prefix+'metadata/'+n for n in metadata}
    require(set(m['files'])==expected,'Gold immutable file inventory differs')
    require(m['files'][m['artifact']['key']]=={'sha256':m['artifact']['sha256'],'bytes':m['artifact']['bytes']} and m['files'][m['producer']['key']]['sha256']==m['producer']['sha256'],'Gold artifact/producer file binding differs')
    require(m['files'][prefix+'metadata/gold-acceptance.json']['sha256']==m['gold_acceptance_sha256'],'Gold acceptance file binding differs')
    val=m.get('validation',{});require(val.get('models')==14 and val.get('test_count')==110 and val.get('fact_clicks')==39605099 and val.get('eligible_clicks')==37342849 and val.get('engagement_rows')==817 and val.get('resource_rows')==8613,'Gold reconciliation metadata invalid')
    require(all(t['key'] in m['files'] and m['files'][t['key']]['sha256']==t['sha256'] for t in m['tables'].values()),'Gold table/file identity differs')

def verify_parquet(con,path,name,entry):
    require(name in TABLES,'Unknown Gold table')
    # Object-key folders describe storage routing, not additional columns in this file.
    require(con.execute('select count(*) from read_parquet(?, hive_partitioning=false)',[str(path)]).fetchone()[0]==entry['rows'],'Gold Parquet rows differ')
    require([{'name':x[0],'type':x[1]} for x in con.execute('describe select * from read_parquet(?, hive_partitioning=false)',[str(path)]).fetchall()]==entry['schema'],'Gold Parquet schema differs')
    require(con.execute('select count(*) from ((select * from gold.'+name+' except all select * from read_parquet(?, hive_partitioning=false)) union all (select * from read_parquet(?, hive_partitioning=false) except all select * from gold.'+name+'))',[str(path),str(path)]).fetchone()[0]==0,'Gold Parquet/database data differs')

def verify_remote(client,bucket,pointer,workspace,namespace=''):
    require(isinstance(pointer,dict) and pointer.get('contract')==CONTRACT,'Gold pointer contract invalid');v=pointer.get('dataset_version');require(isinstance(v,str) and re.fullmatch('[0-9a-f]{64}',v) and pointer.get('manifest_key')==f'manifests/gold/dataset_version={v}/gold.json','Gold pointer target invalid')
    raw=body(client,bucket,namespace+pointer['manifest_key']);require(hashlib.sha256(raw).hexdigest()==pointer['manifest_sha256'],'Gold manifest checksum differs');m=decode(raw);validate_manifest(m);require(m['dataset_version']==v,'Gold manifest version differs')
    w=Path(workspace);w.mkdir(exist_ok=False);prefix=f'gold/dataset_version={v}/';download={}
    for key,entry in m['files'].items():
        local=w/key[len(prefix):];local.parent.mkdir(parents=True,exist_ok=True);r=client.get_object(Bucket=bucket,Key=namespace+key);h=hashlib.sha256();size=0
        try:
            with local.open('xb') as out:
                while data:=r['Body'].read(1048576):
                    size+=len(data);require(size<=entry['bytes'],'Gold object exceeds manifest size');out.write(data);h.update(data)
        finally:r['Body'].close()
        require((h.hexdigest(),size)==(entry['sha256'],entry['bytes']),'Gold object checksum differs');download[key]=local
    # Reconstruct the exact producer tree to verify historical strict acceptance; no runtime credentials needed.
    source=w/'producer';source.mkdir()
    with zipfile.ZipFile(download[m['producer']['key']]) as z:
        require(set(z.namelist())==set(m['producer']['files']) and len(z.namelist())==len(set(z.namelist())),'Gold producer archive inventory differs')
        for n in z.namelist():
            p=source/n;require(p.resolve().is_relative_to(source.resolve()) and '\\' not in n and not Path(n).is_absolute(),'Gold archive path escape');data=z.read(n);require(hashlib.sha256(data).hexdigest()==m['producer']['files'][n],'Gold producer checksum differs');p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
    accepted=w/'accepted';accepted.mkdir();db=accepted/'dimensions.duckdb';download[m['artifact']['key']].rename(db)
    for key,p in download.items():
        mark=prefix+'metadata/'
        if key.startswith(mark) and not key.endswith('producer-code.zip'):
            target=accepted/key[len(mark):];target.parent.mkdir(parents=True,exist_ok=True);__import__('shutil').copyfile(p,target)
    a=verify_acceptance(accepted,m['gold_acceptance_sha256'],m['silver']['dataset_version'],m['silver']['manifest_sha256'],'warehouse',root=source)
    require(a['processing']['fingerprint']==m['processing_fingerprint'] and a['artifact']['sha256']==m['artifact']['sha256'],'Gold lineage differs')
    import duckdb
    with duckdb.connect(str(db),read_only=True,config={'threads':1,'memory_limit':'1GB','temp_directory':str(w/'spill'),'max_temp_directory_size':'8GiB'}) as con:
        from src.gold.kpi_contract import validate_kpis
        stats=validate_kpis(con)
        require(stats['engagement_rows']==817 and stats['resource_rows']==8613 and stats['total_clicks']==37342849,'Gold KPI readback differs')
        require(con.execute('select sum(clicks),sum(source_row_count) from gold.fact_activity_daily').fetchone()==(39605099,10655280),'Gold Fact readback differs')
        for name,t in m['tables'].items():
            verify_parquet(con,download[t['key']],name,t)
    return {'status':'PASS','dataset_version':v,'objects_verified':len(m['files']),'tables':14,'kpis':stats,'local_workspace':str(w)}

def publish(bundle,config,publisher,verifier,workspace,approved=False,expected_previous=None,expected_etag=None):
    require(approved is True,'Gold publication requires explicit approval');m=bundle['manifest'];validate_manifest(m)
    require(m['operation_version']==operation_version(),'Gold publication operation version differs')
    desired=bundle['pointer'];require(get_json(publisher,config.bucket,POINTER)==(expected_previous,expected_etag),'Gold observation changed before publication')
    if expected_previous==desired:
        verified=verify_remote(verifier,config.bucket,desired,Path(workspace)/'verify-reuse')
        result=cas(publisher,config.bucket,POINTER,desired,expected_previous,expected_etag)
        return {'contract':CONTRACT,'status':'REUSED_VERIFIED','desired':desired,'new_etag':result['etag'],'cas':result,'verification':verified}
    # Only verified candidate bytes are promoted. No deletes, no unconditional overwrites.
    for key,path in bundle['files'].items():put_once(publisher,config.bucket,key,path)
    before=verify_remote(verifier,config.bucket,desired,Path(workspace)/'verify-before')
    result=cas(publisher,config.bucket,POINTER,desired,expected_previous,expected_etag)
    after=verify_remote(verifier,config.bucket,desired,Path(workspace)/'verify-after')
    require(get_json(verifier,config.bucket,POINTER)[0]==desired,'Gold pointer differs after verification')
    return {'contract':CONTRACT,'status':'PUBLISHED_VERIFIED','previous':expected_previous,'previous_etag':expected_etag,'desired':desired,'new_etag':result['etag'],'cas':result,'verification':after,'rollback':'Separate approved CAS to verified previous Gold pointer; if initial publication, no previous pointer is available; no automatic pointer removal'}

def rollback(config,publisher,verifier,workspace,approval,approved=False):
    require(approved is True and isinstance(approval,dict) and approval.get('contract')==CONTRACT and approval.get('action')=='rollback' and approval.get('operation_version')==operation_version(),'Separate Gold rollback approval required')
    desired=approval.get('desired');previous=approval.get('previous');etag=approval.get('expected_etag')
    require(isinstance(desired,dict) and isinstance(previous,dict) and etag_ok(etag),'Rollback requires verified historical target and current observation; pointer deletion is not supported')
    require(get_json(publisher,config.bucket,POINTER)==(previous,etag),'Gold rollback observation changed')
    verify_remote(verifier,config.bucket,desired,Path(workspace)/'rollback-target')
    result=cas(publisher,config.bucket,POINTER,desired,previous,etag)
    verified=verify_remote(verifier,config.bucket,desired,Path(workspace)/'rollback-after')
    return {'contract':CONTRACT,'status':'ROLLBACK_VERIFIED','previous':previous,'previous_etag':etag,'desired':desired,'new_etag':result['etag'],'verification':verified}
