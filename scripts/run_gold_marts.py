"""G4.5: build two weekly base marts in a verified copy; no KPI ratios or S3 writes."""
from src.gold.orchestration_input import source_client
import argparse
from collections import Counter
import json,os,shutil
from pathlib import Path
import subprocess,sys
import duckdb
from scripts.profile_oulad import checksum
from scripts.run_gold_staging import check_workspace
from scripts.run_gold_facts import local_fact_profile,connection
from src.gold.acceptance import processing_identity,recorded_run,verify_acceptance,copy_verified_artifact,seal_acceptance
from src.gold.sources import TABLES,get_bytes,verify_manifest,GoldSourceError
from src.load.storage import ROOT,load_config,create_client

MARTS=('mart_weekly_engagement','mart_weekly_resource')

def rows(dbpath,spill):
    with connection(dbpath,spill) as db:return {n:db.execute('select * from gold.'+n+' order by all').fetchall() for n in MARTS}

def reconcile(dbpath,spill,baseline_path):
    baseline=json.loads(Path(baseline_path).read_text(encoding='utf-8'))['eligible_weekly_kpis']['keep']
    expected={(r['code_module'],r['code_presentation'],r['week_index']):(r['eligible_students'],r['clicks'],r['active_students'],r['active_student_days']) for r in baseline}
    with connection(dbpath,spill) as db:
        current=db.execute('select c.code_module,c.code_presentation,m.week_index,m.eligible_students,m.total_clicks,m.active_students,m.active_student_days from gold.mart_weekly_engagement m join gold.dim_course c using(course_key)').fetchall()
        actual={tuple(r[:3]):tuple(r[3:]) for r in current}
        if len(actual)!=len(current) or actual!=expected:raise GoldSourceError('Weekly components differ from approved baseline')
        e=db.execute('select count(*),sum(total_clicks),count(*) filter(where active_students=0),count(*) filter(where eligible_students=0) from gold.mart_weekly_engagement').fetchone()
        r=db.execute('select count(*),sum(resource_clicks),count(*) filter(where resource_clicks>0),count(*) filter(where resource_clicks=0) from gold.mart_weekly_resource').fetchone()
        source=db.execute('select sum(clicks) from gold.fact_activity_daily').fetchone()[0]
        if e[1]!=r[1] or e[1]!=sum(x['clicks'] for x in baseline):raise GoldSourceError('Resource/engagement click reconciliation differs')
        ledger=db.execute("""select case when a.relative_day<0 then 'before_course' when a.relative_day>c.module_presentation_length then 'after_course'
          when e.date_registration is null then 'unknown_registration' when a.relative_day<e.date_registration then 'before_registration'
          when e.date_unregistration is not null and a.relative_day>=e.date_unregistration then 'on_or_after_withdrawal'
          else 'eligible' end as scope,sum(a.clicks) from gold.fact_activity_daily a join gold.fact_enrollment e using(student_key,course_key)
          join gold.dim_course c using(course_key) group by scope order by scope""").fetchall()
    return {'engagement':{'rows':e[0],'clicks':int(e[1]),'no_activity_weeks':e[2],'zero_population_weeks':e[3]},
            'resource':{'rows':r[0],'clicks':int(r[1]),'positive_rows':r[2],'zero_rows':r[3]},
            'source_clicks':int(source),'excluded_clicks':int(source-e[1]),'baseline_groups':len(expected),'baseline_differences':0,'scope_ledger':{k:int(v) for k,v in ledger}}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ('env','source-workspace','source-processing-root','cache-workspace','workspace'):p.add_argument('--'+n,type=Path,required=True)
    for n in ('expected-dataset','expected-manifest-sha256','expected-gold-manifest-sha256','expected-artifact-sha256','expected-source-processing-fingerprint'):p.add_argument('--'+n,required=True)
    p.add_argument('--baseline-report',type=Path,default=ROOT/'reports/student_vle_analysis/analysis.json');p.add_argument('--candidate-source',type=Path);p.add_argument('--candidate-source-sha256');a=p.parse_args()
    with recorded_run(a.workspace,check_workspace) as (work,report):
        client=None
        try:
            if sys.prefix==sys.base_prefix or Path(sys.prefix).resolve()==(ROOT/'.venv').resolve():raise GoldSourceError('Use the dedicated Gold venv')
            processing=processing_identity();source=a.source_workspace.resolve();history=a.source_processing_root.resolve()
            if shutil.disk_usage(work).free<10*1024**3:raise GoldSourceError('Need at least 10 GiB free for bounded Gold copy/spill')
            report['phase']='verify_approved_source'
            if source.is_relative_to(ROOT.resolve()) or history.is_relative_to(ROOT.resolve()):raise GoldSourceError('Use approved external artifact and frozen producer source')
            m=verify_acceptance(source,a.expected_gold_manifest_sha256,a.expected_dataset,a.expected_manifest_sha256,'facts',root=history)
            if m['processing']['fingerprint']!=a.expected_source_processing_fingerprint or m['artifact']['sha256']!=a.expected_artifact_sha256:raise GoldSourceError('Approved source fingerprint/artifact differs')
            report.update(source_dataset=a.expected_dataset,source_manifest_sha256=a.expected_manifest_sha256,key_version=m['silver']['key_version'],source_gold_acceptance_sha256=a.expected_gold_manifest_sha256,source_processing_fingerprint=a.expected_source_processing_fingerprint,source_artifact_sha256=a.expected_artifact_sha256)
            baseline_hash=checksum(a.baseline_report);spill=work/'spill';spill.mkdir()
            report['phase']='configuration';cfg=load_config(a.env,role='verify');client=source_client(cfg,a.candidate_source,a.candidate_source_sha256)
            pointer,etag=get_bytes(client,cfg.bucket,'published/silver.json');q=json.loads(pointer)
            if q.get('dataset_version')!=a.expected_dataset or q.get('manifest_sha256')!=a.expected_manifest_sha256 or q.get('manifest_key')!=f'manifests/dataset_version={a.expected_dataset}/silver.json':raise GoldSourceError('Published Silver differs from approved input')
            raw,_=get_bytes(client,cfg.bucket,q['manifest_key'])
            sm=verify_manifest(pointer,raw,a.expected_dataset,a.expected_manifest_sha256,cfg.prefixes['silver'])
            if sm['processing']['code_version']!=m['silver']['processing_code_version'] or sm['processing']['key_version']!=m['silver']['key_version']:raise GoldSourceError('Source Silver processing/key lineage differs')
            def cache_check():
                for name in TABLES:
                    f=a.cache_workspace/'silver'/(name+'.parquet')
                    if f.is_symlink() or checksum(f)!=sm['tables'][name]['parquet_sha256']:raise GoldSourceError('Approved Silver cache differs')
            cache_check();dbpath=work/'dimensions.duckdb'
            copy_verified_artifact(source,dbpath,a.expected_gold_manifest_sha256,a.expected_dataset,a.expected_manifest_sha256,'facts',root=history)
            profiles=work/'profiles';profiles.mkdir();profile=local_fact_profile(json.loads((ROOT/'dbt/profiles.yml.example').read_text(encoding='utf-8')),spill)
            (profiles/'profiles.yml').write_text(json.dumps(profile),encoding='utf-8')
            env={k:v for k,v in os.environ.items() if k!='PYTHONPATH' and not k.startswith(('S3_','AWS_','MINIO_','HMAC_','OULAD_','DBT_'))}
            env.update(PYTHONDONTWRITEBYTECODE='1',DBT_SEND_ANONYMOUS_USAGE_STATS='false',OULAD_GOLD_DUCKDB_PATH=dbpath.as_posix(),OULAD_GOLD_SILVER_DIR=(a.cache_workspace/'silver').as_posix())
            exe=Path(sys.executable).with_name('dbt.exe' if os.name=='nt' else 'dbt');before=None;runs=[]
            for label,action,selector in (('refresh','run','tag:gold_staging'),('build','build','tag:gold_mart'),('rerun','run','tag:gold_mart')):
                report['phase']='dbt_'+label;target=work/('target-'+label);env['DBT_TARGET_PATH']=target.as_posix()
                args=[str(exe),'--log-path',str(work/('logs-'+label)),action,'--project-dir',str(ROOT/'dbt'),'--profiles-dir',str(profiles),'--select',selector,'--vars',json.dumps({'gold_hmac_key_version':m['silver']['key_version']})]
                if action=='build':args+=['--exclude','tag:gold_kpi']
                with (work/('dbt-'+label+'.log')).open('xb') as log:r=subprocess.run(args,cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
                if r.returncode:raise GoldSourceError('Mart dbt phase failed; inspect private phase log')
                result=json.loads((target/'run_results.json').read_text(encoding='utf-8'))['results'];models={x['unique_id'].rsplit('.',1)[-1] for x in result if x['unique_id'].startswith('model.')}
                if models!=(set(TABLES.values()) if label=='refresh' else set(MARTS)) or any(x['status'] not in ('success','pass') for x in result):raise GoldSourceError('Mart model/test selection differs')
                count=sum(x['unique_id'].startswith('test.') for x in result)
                if label=='build' and (count!=15 or any(not any(x['unique_id'].startswith('test.oulad_gold.'+name) for x in result) for name in ('mart_weekly_grain','mart_weekly_contract','mart_weekly_mapping'))):raise GoldSourceError('Required Mart tests missing')
                runs.append({'phase':label,'models':len(models),'tests_passed':count})
                if label=='build':before=rows(dbpath,spill)
            after=rows(dbpath,spill);differences={n:sum((Counter(before[n])-Counter(after[n])).values())+sum((Counter(after[n])-Counter(before[n])).values()) for n in MARTS}
            if any(differences.values()):raise GoldSourceError('Mart contents changed on rerun')
            report['phase']='reconciliation';counts=reconcile(dbpath,spill,a.baseline_report)
            cache_check();now,now_etag=get_bytes(client,cfg.bucket,'published/silver.json');now_raw,_=get_bytes(client,cfg.bucket,q['manifest_key'])
            verify_acceptance(source,a.expected_gold_manifest_sha256,a.expected_dataset,a.expected_manifest_sha256,'facts',root=history)
            if now!=pointer or now_etag!=etag or now_raw!=raw or checksum(a.baseline_report)!=baseline_hash:raise GoldSourceError('Source/pointer/baseline changed')
            report.update(status='PASS',marts=counts,dbt_runs=runs,rerun_row_differences=differences,baseline_report_sha256=baseline_hash,source_preserved=True,source_pointer_unchanged=True,kpi_ratios_created=False)
            h=seal_acceptance(work,'dimensions.duckdb','marts',report,processing,m['silver'],'target-build/run_results.json','target-build/manifest.json',parent=a.expected_gold_manifest_sha256)
            print(json.dumps({'status':'PASS','marts':counts,'rerun_row_differences':differences,'gold_acceptance_sha256':h,'processing_fingerprint':processing['fingerprint'],'minio_writes':0},indent=2))
        finally:
            if client is not None:client.close()

if __name__=='__main__':
    try:main()
    except Exception as e:print(json.dumps({'status':'FAIL','error_type':type(e).__name__,'secret_values_printed':False}));raise SystemExit(1) from None
