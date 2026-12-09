"""G4.3: four local Gold dimensions from accepted G4.2 cache. GET-only source pin."""
from src.gold.orchestration_input import source_client
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import duckdb
from src.gold.acceptance import processing_identity,recorded_run,seal_acceptance,verify_acceptance,COMPLETE_PARENTS
from src.load.storage import ROOT,load_config,create_client
from src.gold.sources import TABLES,get_bytes,verify_manifest,GoldSourceError
from scripts.run_gold_staging import check_workspace

DIMENSIONS={
 'dim_student': [('student_key','VARCHAR'),('key_version','VARCHAR')],
 'dim_course': [('course_key','VARCHAR'),('code_module','VARCHAR'),('code_presentation','VARCHAR'),('module_presentation_length','INTEGER')],
 'dim_resource': [('resource_key','VARCHAR'),('course_key','VARCHAR'),('id_site','BIGINT'),('activity_type','VARCHAR'),('week_from','INTEGER'),('week_to','INTEGER')],
 'dim_relative_day': [('relative_day','INTEGER'),('week_index','INTEGER'),('week_number','INTEGER')],
}
PRIMARY_KEYS={'dim_student':'student_key','dim_course':'course_key','dim_resource':'resource_key','dim_relative_day':'relative_day'}

def stable_key(values):return hashlib.sha256(json.dumps(values,ensure_ascii=False,separators=(',',':')).encode('utf-8')).hexdigest()

def content_hash(db,name):
    cursor=db.execute('select * from gold.'+name+' order by '+PRIMARY_KEYS[name]);h=hashlib.sha256()
    while rows:=cursor.fetchmany(4096):
        for row in rows:
            data=json.dumps(row,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode('utf-8');h.update(len(data).to_bytes(8,'big'));h.update(data)
    return h.hexdigest()

def validate_dimensions(path,key_version):
    report={}
    with duckdb.connect(str(path),read_only=True,config={'threads':1}) as db:
        for name,expected in DIMENSIONS.items():
            actual=[(r[0],r[1]) for r in db.execute('describe gold.'+name).fetchall()]
            if actual!=expected or any(n.lower()=='id_student' for n,t in actual):raise GoldSourceError('Dimension schema/raw identifier violation')
            pk=PRIMARY_KEYS[name];count,distinct,nulls=db.execute('select count(*),count(distinct '+pk+'),count(*) filter(where '+pk+' is null) from gold.'+name).fetchone()
            if count!=distinct or nulls:raise GoldSourceError('Dimension grain/PK violation')
            report[name]={'rows':count,'sha256_canonical_rows':content_hash(db,name)}
        expected_students={(r[0],key_version) for r in db.execute('select distinct student_key from gold.stg_student_registration').fetchall()}
        actual_students=set(db.execute('select * from gold.dim_student').fetchall())
        if actual_students!=expected_students or any(not re.fullmatch('[0-9a-f]{64}',s) for s,k in actual_students):raise GoldSourceError('Student HMAC source/version mapping differs')
        expected_courses={(stable_key([m,p]),m,p,length) for m,p,length in db.execute('select code_module,code_presentation,module_presentation_length from gold.stg_courses').fetchall()}
        if set(db.execute('select * from gold.dim_course').fetchall())!=expected_courses:raise GoldSourceError('Independent Python course mapping differs')
        expected_resources={(stable_key([m,p,site]),stable_key([m,p]),site,typ,wf,wt) for m,p,site,typ,wf,wt in db.execute('select code_module,code_presentation,id_site,activity_type,week_from,week_to from gold.stg_vle').fetchall()}
        if set(db.execute('select * from gold.dim_resource').fetchall())!=expected_resources:raise GoldSourceError('Independent Python resource mapping differs')
        source_days={r[0] for r in db.execute('select date from gold.stg_student_vle union select date_registration from gold.stg_student_registration where date_registration is not null union select date_unregistration from gold.stg_student_registration where date_unregistration is not null').fetchall()}
        end=db.execute('select max(module_presentation_length) from gold.stg_courses').fetchone()[0]
        expected_days={(d,d//7,d//7+1) for d in source_days|set(range(end+1))}
        actual_days=set(db.execute('select * from gold.dim_relative_day').fetchall())
        if actual_days!=expected_days:raise GoldSourceError('Independent day domain/week mapping differs')
        report['dim_relative_day'].update(min_day=min(d for d,w,n in actual_days),max_day=max(d for d,w,n in actual_days),negative_days=sum(d<0 for d,w,n in actual_days),inclusive_course_end=end)
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--env',type=Path,required=True);p.add_argument('--source-workspace',type=Path,required=True);p.add_argument('--workspace',type=Path,required=True);p.add_argument('--expected-dataset',required=True);p.add_argument('--expected-manifest-sha256',required=True);p.add_argument('--expected-gold-manifest-sha256',required=True);p.add_argument('--candidate-source',type=Path);p.add_argument('--candidate-source-sha256');a=p.parse_args()
    with recorded_run(a.workspace,check_workspace) as (work,report):
        client=None
        try:
            processing=processing_identity()
            report['phase']='configuration'
            if sys.prefix==sys.base_prefix or Path(sys.prefix).resolve()==(ROOT/'.venv').resolve():raise GoldSourceError('Use the existing dedicated Gold venv')
            source=a.source_workspace.resolve();verify_acceptance(source,a.expected_gold_manifest_sha256,a.expected_dataset,a.expected_manifest_sha256,'staging');accepted=json.loads((source/'acceptance.json').read_text(encoding='utf-8'))
            if source.is_relative_to(ROOT.resolve()) or accepted.get('status')!='PASS' or accepted.get('source_dataset')!=a.expected_dataset or accepted.get('source_manifest_sha256')!=a.expected_manifest_sha256:raise GoldSourceError('G4.2 source acceptance differs')
            start=time.monotonic();cfg=load_config(a.env,role='verify');client=source_client(cfg,a.candidate_source,a.candidate_source_sha256)
            report.update({'status':'RUNNING','source_dataset':a.expected_dataset,'source_manifest_sha256':a.expected_manifest_sha256,'identity_role':'verify','source_cache_reused':True,'minio_writes':0})
            report['phase']='source_verification';pointer,etag=get_bytes(client,cfg.bucket,'published/silver.json');q=json.loads(pointer)
            if q.get('dataset_version')!=a.expected_dataset or q.get('manifest_sha256')!=a.expected_manifest_sha256 or q.get('manifest_key')!=f'manifests/dataset_version={a.expected_dataset}/silver.json':raise GoldSourceError('Published snapshot differs from explicitly approved source')
            manifest_bytes,_=get_bytes(client,cfg.bucket,q['manifest_key']);manifest=verify_manifest(pointer,manifest_bytes,a.expected_dataset,a.expected_manifest_sha256,cfg.prefixes['silver'])
            key_version=manifest['processing']['key_version']
            if not re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,63}',key_version) or key_version!=manifest['lineage']['hmac_key_version']:raise GoldSourceError('Source key version lineage differs')
            def cache_check():
                for name in TABLES:
                    path=source/'silver'/(name+'.parquet')
                    if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest()!=manifest['tables'][name]['parquet_sha256']:raise GoldSourceError('Accepted Silver cache checksum differs')
            cache_check();profiles=work/'profiles';profiles.mkdir();profile=json.loads((ROOT/'dbt/profiles.yml.example').read_text(encoding='utf-8'));profile['oulad_gold']['outputs']['local']['schema']='gold';(profiles/'profiles.yml').write_text(json.dumps(profile),encoding='utf-8')
            exe=Path(sys.executable).with_name('dbt.exe' if os.name=='nt' else 'dbt')
            env={k:v for k,v in os.environ.items() if k!='PYTHONPATH' and not k.startswith(('S3_','AWS_','MINIO_','HMAC_','OULAD_','DBT_'))}
            env.update(PYTHONDONTWRITEBYTECODE='1',DBT_SEND_ANONYMOUS_USAGE_STATS='false',OULAD_GOLD_SILVER_DIR=(source/'silver').as_posix(),OULAD_GOLD_DUCKDB_PATH=(work/'dimensions.duckdb').as_posix())
            results=[];before=None
            for index,(action,select) in enumerate((('build','+tag:gold_dimension'),('run','tag:gold_dimension')),1):
                report['phase']='dbt_'+action
                target=work/('target-'+str(index));env['DBT_TARGET_PATH']=target.as_posix()
                args=[str(exe),'--log-path',str(work/('logs-'+str(index))),action,'--project-dir',str(ROOT/'dbt'),'--profiles-dir',str(profiles),'--select',select,'--vars',json.dumps({'gold_hmac_key_version':key_version})]
                if action=='build':args+=COMPLETE_PARENTS
                with (work/('dbt-'+str(index)+'.log')).open('xb') as log:result=subprocess.run(args,cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
                if result.returncode:raise GoldSourceError('Gold dimension dbt phase failed; inspect private log')
                data=json.loads((target/'run_results.json').read_text(encoding='utf-8'))['results'];model_ids={v['unique_id'].rsplit('.',1)[-1] for v in data if v['unique_id'].startswith('model.')}
                expected=set(DIMENSIONS)|(set(TABLES.values()) if index==1 else set())
                if model_ids!=expected or any(v['status'] not in ('pass','success') for v in data):raise GoldSourceError('Gold model/test selection incomplete')
                actual=validate_dimensions(work/'dimensions.duckdb',key_version)
                if before is not None and actual!=before:raise GoldSourceError('Dimension contents changed on rerun')
                before=actual;results.append({'action':action,'models':len(model_ids),'tests_passed':sum(v['unique_id'].startswith('test.') for v in data)})
            cache_check();now,now_etag=get_bytes(client,cfg.bucket,'published/silver.json');current_manifest,_=get_bytes(client,cfg.bucket,q['manifest_key'])
            if now!=pointer or now_etag!=etag or current_manifest!=manifest_bytes:raise GoldSourceError('Published Silver changed during dimension build')
            report.update(status='PASS',key_version=key_version,dimensions=before,dbt_runs=results,independent_python_mapping='PASS',source_pointer_unchanged=True,rerun_content_differences=0,elapsed_seconds=round(time.monotonic()-start,3))
            report['phase']='acceptance'
            accepted_sha256=seal_acceptance(work,'dimensions.duckdb','dimensions',report,processing,{'dataset_version':a.expected_dataset,'manifest_sha256':a.expected_manifest_sha256,'key_version':key_version,'processing_code_version':manifest['processing']['code_version']},'target-1/run_results.json','target-1/manifest.json',parent=a.expected_gold_manifest_sha256)
            print(json.dumps({'gold_acceptance_sha256':accepted_sha256,'processing_fingerprint':processing['fingerprint']}))
            print(json.dumps({'status':'PASS','dimension_rows':{n:v['rows'] for n,v in before.items()},'relative_day':before['dim_relative_day'],'dbt_runs':results,'rerun_content_differences':0,'key_version':key_version,'minio_writes':0},indent=2))
        finally:
            if client is not None:client.close()

if __name__=='__main__':
    try:main()
    except Exception as e:print(json.dumps({'status':'FAIL','error_type':type(e).__name__,'secret_values_printed':False}));raise SystemExit(1) from None
