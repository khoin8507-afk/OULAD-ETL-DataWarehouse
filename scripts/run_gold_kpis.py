"""G4.6: two grain-preserving weekly KPI views on a verified copy of G4.5."""
import argparse,json,os,shutil,subprocess,sys
from pathlib import Path
from collections import Counter
from scripts.profile_oulad import checksum
from scripts.run_gold_staging import check_workspace
from scripts.run_gold_facts import local_fact_profile,connection
from src.gold.acceptance import processing_identity,recorded_run,verify_acceptance,copy_verified_artifact,seal_acceptance
from src.gold.kpi_contract import validate_kpis
from src.gold.sources import GoldSourceError
from src.load.storage import ROOT

KPIS=('kpi_weekly_engagement','kpi_weekly_resource')
def content(db):return {n:db.execute('select * from gold.'+n+' order by all').fetchall() for n in KPIS}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ('source-workspace','source-processing-root','cache-workspace','workspace'):p.add_argument('--'+n,type=Path,required=True)
    for n in ('expected-dataset','expected-manifest-sha256','expected-gold-manifest-sha256','expected-artifact-sha256','expected-source-processing-fingerprint'):p.add_argument('--'+n,required=True)
    a=p.parse_args()
    with recorded_run(a.workspace,check_workspace) as (work,report):
        if sys.prefix==sys.base_prefix or Path(sys.prefix).resolve()==(ROOT/'.venv').resolve():raise GoldSourceError('Use dedicated Gold venv')
        processing=processing_identity();source=a.source_workspace.resolve();history=a.source_processing_root.resolve()
        if source.is_relative_to(ROOT.resolve()) or history.is_relative_to(ROOT.resolve()) or shutil.disk_usage(work).free<10*1024**3:raise GoldSourceError('Use external approved source/code and at least 10 GiB free')
        report['phase']='verify_parent'
        m=verify_acceptance(source,a.expected_gold_manifest_sha256,a.expected_dataset,a.expected_manifest_sha256,'marts',root=history)
        if m['processing']['fingerprint']!=a.expected_source_processing_fingerprint or m['artifact']['sha256']!=a.expected_artifact_sha256:raise GoldSourceError('Approved parent fingerprint/artifact differs')
        report.update(source_dataset=a.expected_dataset,source_manifest_sha256=a.expected_manifest_sha256,key_version=m['silver']['key_version'],source_gold_acceptance_sha256=a.expected_gold_manifest_sha256,source_artifact_sha256=a.expected_artifact_sha256,source_processing_fingerprint=a.expected_source_processing_fingerprint)
        dbpath=work/'dimensions.duckdb';copy_verified_artifact(source,dbpath,a.expected_gold_manifest_sha256,a.expected_dataset,a.expected_manifest_sha256,'marts',root=history)
        spill=work/'spill';spill.mkdir();profiles=work/'profiles';profiles.mkdir();profile=local_fact_profile(json.loads((ROOT/'dbt/profiles.yml.example').read_text(encoding='utf-8')),spill)
        (profiles/'profiles.yml').write_text(json.dumps(profile),encoding='utf-8')
        env={k:v for k,v in os.environ.items() if k!='PYTHONPATH' and not k.startswith(('S3_','AWS_','MINIO_','HMAC_','OULAD_','DBT_'))}
        env.update(PYTHONDONTWRITEBYTECODE='1',DBT_SEND_ANONYMOUS_USAGE_STATS='false',OULAD_GOLD_DUCKDB_PATH=dbpath.as_posix(),OULAD_GOLD_SILVER_DIR=(a.cache_workspace/'silver').as_posix())
        exe=Path(sys.executable).with_name('dbt.exe' if os.name=='nt' else 'dbt');before=None;runs=[]
        with connection(dbpath,spill) as db:
            inputs={n:db.execute('select * from gold.'+n+' order by all').fetchall() for n in ('mart_weekly_engagement','mart_weekly_resource')}
        for label,action in (('build','build'),('rerun','run')):
            report['phase']='dbt_'+label;target=work/('target-'+label);env['DBT_TARGET_PATH']=target.as_posix()
            args=[str(exe),'--log-path',str(work/('logs-'+label)),action,'--project-dir',str(ROOT/'dbt'),'--profiles-dir',str(profiles),'--select','tag:gold_kpi','--vars',json.dumps({'gold_hmac_key_version':m['silver']['key_version']})]
            with (work/('dbt-'+label+'.log')).open('xb') as log:r=subprocess.run(args,cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
            if r.returncode:raise GoldSourceError('KPI dbt phase failed; inspect private log')
            results=json.loads((target/'run_results.json').read_text(encoding='utf-8'))['results'];models={x['unique_id'].rsplit('.',1)[-1] for x in results if x['unique_id'].startswith('model.')};tests=sum(x['unique_id'].startswith('test.') for x in results)
            if models!=set(KPIS) or any(x['status'] not in ('pass','success') for x in results):raise GoldSourceError('KPI model/test selection differs')
            if label=='build' and (tests!=16 or any(not any(x['unique_id'].startswith('test.oulad_gold.'+name) for x in results) for name in ('kpi_weekly_grain','kpi_weekly_contract','kpi_weekly_mapping'))):raise GoldSourceError('Required KPI tests missing')
            with connection(dbpath,spill) as db:
                if any(db.execute('select * from gold.'+n+' order by all').fetchall()!=data for n,data in inputs.items()):raise GoldSourceError('KPI build changed accepted base marts')
                stats=validate_kpis(db);after=content(db)
            if before is not None:
                delta={n:sum((Counter(before[n])-Counter(after[n])).values())+sum((Counter(after[n])-Counter(before[n])).values()) for n in KPIS}
                if any(delta.values()):raise GoldSourceError('KPI rerun differs')
            before=after;runs.append({'phase':label,'models':len(models),'tests_passed':tests})
        verify_acceptance(source,a.expected_gold_manifest_sha256,a.expected_dataset,a.expected_manifest_sha256,'marts',root=history)
        report.update(status='PASS',kpis=stats,dbt_runs=runs,rerun_row_differences=delta,base_marts_unchanged=True,source_preserved=True,superset_deployed=False)
        h=seal_acceptance(work,'dimensions.duckdb','kpis',report,processing,m['silver'],'target-build/run_results.json','target-build/manifest.json',parent=a.expected_gold_manifest_sha256)
        print(json.dumps({'status':'PASS','kpis':stats,'rerun_row_differences':delta,'acceptance_sha256':h,'processing_fingerprint':processing['fingerprint'],'minio_writes':0},indent=2))

if __name__=='__main__':
    try:main()
    except Exception as e:print(json.dumps({'status':'FAIL','error_type':type(e).__name__,'secret_values_printed':False}));raise SystemExit(1) from None
