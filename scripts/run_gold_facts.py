"""G4.4: two full-scope facts in a private copy of accepted local Gold. No publication."""
from src.gold.orchestration_input import source_client
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import duckdb
from src.gold.acceptance import processing_identity,recorded_run,seal_acceptance,verify_acceptance,copy_verified_artifact
from src.load.storage import ROOT,load_config,create_client
from src.gold.sources import TABLES,get_bytes,verify_manifest,GoldSourceError
from scripts.run_gold_staging import check_workspace
from scripts.run_gold_dimensions import DIMENSIONS,content_hash

FACTS={
 'fact_enrollment':[('student_key','VARCHAR'),('course_key','VARCHAR'),('date_registration','INTEGER'),('date_unregistration','INTEGER'),('registration_date_unknown','BOOLEAN')],
 'fact_activity_daily':[('student_key','VARCHAR'),('course_key','VARCHAR'),('resource_key','VARCHAR'),('relative_day','INTEGER'),('clicks','BIGINT'),('source_row_count','BIGINT'),('eligible_day','BOOLEAN')],
}

def local_fact_profile(template,spill):
    profile=copy.deepcopy(template)
    target=profile['oulad_gold']['outputs']['local'];target['schema']='gold'
    # Adapter settings are SET on every cursor. Configure spill once at connect.
    target.setdefault('config_options',{}).update(temp_directory=Path(spill).as_posix(),max_temp_directory_size='8GiB')
    settings=target.setdefault('settings',{})
    for name in ('temp_directory','max_temp_directory_size'):settings.pop(name,None)
    return profile

def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as stream:
        while block:=stream.read(1024*1024):h.update(block)
    return h.hexdigest()

def connection(path,spill):return duckdb.connect(str(path),read_only=True,config={'threads':1,'memory_limit':'1GB','temp_directory':str(spill),'max_temp_directory_size':'8GiB'})

def stats(path,spill):
    with connection(path,spill) as db:
        for name,expected in FACTS.items():
            actual=[(r[0],r[1]) for r in db.execute('describe gold.'+name).fetchall()]
            if actual!=expected or any(n.lower()=='id_student' for n,t in actual):raise GoldSourceError('Fact schema or privacy violation')
        e=db.execute('select count(*),count(*) filter(where date_registration is null),count(*) filter(where date_registration<0),count(*) filter(where date_unregistration is null) from gold.fact_enrollment').fetchone()
        a=db.execute('select count(*),sum(source_row_count),sum(clicks),count(*) filter(where relative_day<0),coalesce(sum(source_row_count) filter(where relative_day<0),0),count(*) filter(where not eligible_day) from gold.fact_activity_daily').fetchone()
        return {'fact_enrollment':{'rows':e[0],'null_registration_dates':e[1],'negative_registration_dates':e[2],'null_unregistration_dates':e[3]},'fact_activity_daily':{'rows':a[0],'source_rows':int(a[1]),'clicks':int(a[2]),'negative_day_groups':a[3],'negative_day_source_rows':int(a[4]),'ineligible_groups_retained':a[5]}}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--env',type=Path,required=True);p.add_argument('--source-workspace',type=Path,required=True);p.add_argument('--cache-workspace',type=Path,required=True);p.add_argument('--workspace',type=Path,required=True);p.add_argument('--expected-dataset',required=True);p.add_argument('--expected-manifest-sha256',required=True);p.add_argument('--expected-gold-manifest-sha256',required=True);p.add_argument('--candidate-source',type=Path);p.add_argument('--candidate-source-sha256');a=p.parse_args()
    with recorded_run(a.workspace,check_workspace) as (work,report):
        client=None
        try:
            processing=processing_identity()
            report['phase']='configuration'
            if sys.prefix==sys.base_prefix or Path(sys.prefix).resolve()==(ROOT/'.venv').resolve():raise GoldSourceError('Use the existing Gold venv')
            source=a.source_workspace.resolve();verify_acceptance(source,a.expected_gold_manifest_sha256,a.expected_dataset,a.expected_manifest_sha256,'dimensions');cache_root=a.cache_workspace.resolve();accepted=json.loads((source/'acceptance.json').read_text(encoding='utf-8'))
            if source.is_relative_to(ROOT.resolve()) or accepted.get('status')!='PASS' or accepted.get('source_dataset')!=a.expected_dataset or accepted.get('source_manifest_sha256')!=a.expected_manifest_sha256 or accepted.get('rerun_content_differences')!=0:raise GoldSourceError('G4.3 acceptance/input identity differs')
            source_db=source/'dimensions.duckdb'
            if source_db.is_symlink() or Path(str(source_db)+'.wal').exists():raise GoldSourceError('Accepted source DB must be closed/checkpointed and not linked')
            if shutil.disk_usage(work).free<10*1024**3:raise GoldSourceError('Need at least 10 GiB free for bounded Gold build/spill/snapshot comparison')
            spill=work/'spill';spill.mkdir();start=time.monotonic();cfg=load_config(a.env,role='verify');client=source_client(cfg,a.candidate_source,a.candidate_source_sha256)
            report.update({'status':'RUNNING','source_dataset':a.expected_dataset,'source_manifest_sha256':a.expected_manifest_sha256,'minio_writes':0,'kpi_filters_applied':False,'memory_limit':'1GB','spill_limit':'8GiB','free_bytes_before':shutil.disk_usage(work).free})
            report['phase']='source_verification';pointer,etag=get_bytes(client,cfg.bucket,'published/silver.json');q=json.loads(pointer)
            if q.get('dataset_version')!=a.expected_dataset or q.get('manifest_sha256')!=a.expected_manifest_sha256 or q.get('manifest_key')!=f'manifests/dataset_version={a.expected_dataset}/silver.json':raise GoldSourceError('Published Silver input differs')
            manifest_bytes,_=get_bytes(client,cfg.bucket,q['manifest_key']);manifest=verify_manifest(pointer,manifest_bytes,a.expected_dataset,a.expected_manifest_sha256,cfg.prefixes['silver'])
            version=manifest['processing']['key_version']
            if version!=accepted['key_version'] or version!=manifest['lineage']['hmac_key_version']:raise GoldSourceError('Gold/Silver key version differs')
            def cache_check():
                for name in TABLES:
                    path=cache_root/'silver'/(name+'.parquet')
                    if path.is_symlink() or sha(path)!=manifest['tables'][name]['parquet_sha256']:raise GoldSourceError('Accepted cache checksum differs')
            cache_check();source_hash=sha(source_db);dbpath=work/'dimensions.duckdb';copy_verified_artifact(source,dbpath,a.expected_gold_manifest_sha256,a.expected_dataset,a.expected_manifest_sha256,'dimensions')
            if sha(dbpath)!=source_hash or sha(source_db)!=source_hash:raise GoldSourceError('Accepted Gold copy differs or source changed')
            with connection(dbpath,spill) as db:
                for name in DIMENSIONS:
                    if content_hash(db,name)!=accepted['dimensions'][name]['sha256_canonical_rows']:raise GoldSourceError('Accepted dimension content differs')
            profiles=work/'profiles';profiles.mkdir();profile=local_fact_profile(json.loads((ROOT/'dbt/profiles.yml.example').read_text(encoding='utf-8')),spill);(profiles/'profiles.yml').write_text(json.dumps(profile),encoding='utf-8')
            env={k:v for k,v in os.environ.items() if k!='PYTHONPATH' and not k.startswith(('S3_','AWS_','HMAC_','MINIO_','OULAD_','DBT_'))}
            env.update(PYTHONDONTWRITEBYTECODE='1',DBT_SEND_ANONYMOUS_USAGE_STATS='false',OULAD_GOLD_SILVER_DIR=(cache_root/'silver').as_posix(),OULAD_GOLD_DUCKDB_PATH=dbpath.as_posix())
            exe=Path(sys.executable).with_name('dbt.exe' if os.name=='nt' else 'dbt');runs=[];before=None;snapshot=work/'before-rerun.duckdb'
            # Rebind only the four pass-through views to the verified cache; do not rebuild dimensions.
            refresh_target=work/'target-staging-refresh';env['DBT_TARGET_PATH']=refresh_target.as_posix()
            args=[str(exe),'--log-path',str(work/'logs-staging-refresh'),'run','--project-dir',str(ROOT/'dbt'),'--profiles-dir',str(profiles),'--select','tag:gold_staging','--vars',json.dumps({'gold_hmac_key_version':version})]
            with (work/'dbt-staging-refresh.log').open('xb') as log:refreshed=subprocess.run(args,cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
            if refreshed.returncode:raise GoldSourceError('Local staging view refresh failed')
            refreshed_results=json.loads((refresh_target/'run_results.json').read_text(encoding='utf-8'))['results']
            if {r['unique_id'].rsplit('.',1)[-1] for r in refreshed_results}!=set(TABLES.values()) or any(r['status']!='success' for r in refreshed_results):raise GoldSourceError('Staging-only refresh selection differs')
            runs.append({'action':'refresh_staging_views','models':4,'tests_passed':0})
            for index,action in enumerate(('build','run'),1):
                artifact=work/('target-'+str(index));env['DBT_TARGET_PATH']=artifact.as_posix()
                args=[str(exe),'--log-path',str(work/('logs-'+str(index))),action,'--project-dir',str(ROOT/'dbt'),'--profiles-dir',str(profiles),'--select','tag:gold_fact','--vars',json.dumps({'gold_hmac_key_version':version})]
                if action=='build':args+=['--indirect-selection','eager','--exclude','tag:gold_mart']
                phase_start=time.monotonic()
                with (work/('dbt-'+str(index)+'.log')).open('xb') as log:result=subprocess.run(args,cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
                if result.returncode:raise GoldSourceError('Fact dbt phase failed; inspect private log')
                data=json.loads((artifact/'run_results.json').read_text(encoding='utf-8'))['results'];models={r['unique_id'].rsplit('.',1)[-1] for r in data if r['unique_id'].startswith('model.')}
                if models!=set(FACTS) or any(r['status'] not in ('pass','success') for r in data):raise GoldSourceError('Fact-only model/test selection incomplete')
                if action=='build':
                    tests=[r for r in data if r['unique_id'].startswith('test.')]
                    if len(tests)!=20 or any(not any(('.'+name) in r['unique_id'] for r in tests) for name in ('fact_grain','fact_mapping','fact_reconciliation','fact_invariants')):raise GoldSourceError('Required fact tests missing')
                actual=stats(dbpath,spill);expected=actual['fact_activity_daily']
                if actual['fact_enrollment']['rows']!=manifest['tables']['studentRegistration']['rows'] or actual['fact_enrollment']['null_registration_dates']!=manifest['tables']['studentRegistration']['null_counts']['date_registration'] or expected['source_rows']!=manifest['tables']['studentVle']['rows'] or expected['clicks']!=manifest['tables']['studentVle']['sum_click']:raise GoldSourceError('Fact/source reconciliation differs')
                if before is not None and actual!=before:raise GoldSourceError('Fact statistics changed on rerun')
                before=actual;runs.append({'action':action,'models':len(models),'tests_passed':sum(r['unique_id'].startswith('test.') for r in data),'seconds':round(time.monotonic()-phase_start,3)})
                if index==1:
                    if Path(str(dbpath)+'.wal').exists():raise GoldSourceError('Close/checkpoint own build before snapshot comparison')
                    shutil.copyfile(dbpath,snapshot)
                    if sha(snapshot)!=sha(dbpath):raise GoldSourceError('Own pre-rerun snapshot copy differs')
            differences={}
            with connection(dbpath,spill) as db:
                escaped=str(snapshot).replace("'","''");db.execute("attach '"+escaped+"' as before_run_1 (read_only)")
                for name in FACTS:
                    query='select count(*) from ((select * from gold.'+name+' except all select * from before_run_1.gold.'+name+') union all (select * from before_run_1.gold.'+name+' except all select * from gold.'+name+'))'
                    differences[name]=db.execute(query).fetchone()[0]
                for name in DIMENSIONS:
                    if content_hash(db,name)!=accepted['dimensions'][name]['sha256_canonical_rows']:raise GoldSourceError('Fact job altered a dimension')
            if any(differences.values()):raise GoldSourceError('Exact fact row differences on rerun')
            cache_check();now,now_etag=get_bytes(client,cfg.bucket,'published/silver.json');m,_=get_bytes(client,cfg.bucket,q['manifest_key'])
            if now!=pointer or now_etag!=etag or m!=manifest_bytes or sha(source_db)!=source_hash:raise GoldSourceError('Accepted source/pointer changed during fact build')
            report.update(status='PASS',facts=before,dbt_runs=runs,key_version=version,rerun_row_differences=differences,source_pointer_unchanged=True,source_gold_database_unchanged=True,source_gold_sha256=source_hash,elapsed_seconds=round(time.monotonic()-start,3))
            report['phase']='acceptance'
            accepted_sha256=seal_acceptance(work,'dimensions.duckdb','facts',report,processing,{'dataset_version':a.expected_dataset,'manifest_sha256':a.expected_manifest_sha256,'key_version':version,'processing_code_version':manifest['processing']['code_version']},'target-1/run_results.json','target-1/manifest.json',parent=a.expected_gold_manifest_sha256)
            print(json.dumps({'gold_acceptance_sha256':accepted_sha256,'processing_fingerprint':processing['fingerprint']}))
            print(json.dumps({'status':'PASS','facts':before,'dbt_runs':runs,'rerun_row_differences':differences,'source_gold_database_unchanged':True,'minio_writes':0},indent=2))
        finally:
            if client is not None:client.close()

if __name__=='__main__':
    try:main()
    except Exception as e:print(json.dumps({'status':'FAIL','error_type':type(e).__name__,'secret_values_printed':False}));raise SystemExit(1) from None
