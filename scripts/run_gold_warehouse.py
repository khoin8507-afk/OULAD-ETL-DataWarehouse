"""Complete local Gold candidate, all gates; no S3 writes or production pointer changes."""
import argparse,json,os,shutil,subprocess,sys,threading,time
from pathlib import Path
import duckdb
from scripts.profile_oulad import checksum
from scripts.run_gold_staging import check_workspace
from scripts.run_gold_facts import local_fact_profile,connection
from src.gold.acceptance import processing_identity,recorded_run,verify_acceptance,seal_acceptance
from src.gold.kpi_contract import validate_kpis
from src.gold.sources import GoldSourceError
from src.load.storage import ROOT
from src.transform.performance import Performance,phase

def directory_bytes(p):return sum(f.stat().st_size for f in Path(p).rglob('*') if f.is_file()) if Path(p).is_dir() else 0

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for n in ('env','workspace','producer-code'):parser.add_argument('--'+n,type=Path,required=True)
    for n in ('expected-dataset','expected-manifest-sha256'):parser.add_argument('--'+n,required=True)
    parser.add_argument('--candidate-source',type=Path);parser.add_argument('--candidate-source-sha256');a=parser.parse_args()
    if (a.candidate_source is None)!=(a.candidate_source_sha256 is None):raise GoldSourceError('Candidate record/checksum required together')
    with recorded_run(a.workspace,check_workspace) as (work,report):
        identity=processing_identity()
        if identity!=processing_identity(a.producer_code):raise GoldSourceError('Frozen current producer source differs')
        if shutil.disk_usage(work).free<10*1024**3:raise GoldSourceError('Need 10 GiB free')
        env={k:v for k,v in os.environ.items() if k!='PYTHONPATH' and not k.startswith(('S3_','AWS_','MINIO_','HMAC_','OULAD_','DBT_'))};env.update(PYTHONDONTWRITEBYTECODE='1',DBT_SEND_ANONYMOUS_USAGE_STATS='false')
        monitor=Performance(0.1).start();stop=threading.Event();spill_peak=[0]
        def sample_spill():
            while not stop.wait(0.25):
                try:spill_peak[0]=max(spill_peak[0],sum(p.stat().st_size for p in work.rglob('*') if p.is_file() and ('spill' in p.parts or '.tmp' in p.name)))
                except OSError:pass
        thread=threading.Thread(target=sample_spill,daemon=True);thread.start()
        success=False;parent=None;parent_hash=None;stages={};baseline={'source_dataset':a.expected_dataset,'source_manifest_sha256':a.expected_manifest_sha256}
        try:
            for stage,module in [('staging','run_gold_staging'),('dimensions','run_gold_dimensions'),('facts','run_gold_facts'),('marts','run_gold_marts'),('kpis','run_gold_kpis')]:
                report['phase']=stage;target=work/stage
                args=[sys.executable,'-B','-m','scripts.'+module,'--workspace',str(target),'--expected-dataset',a.expected_dataset,'--expected-manifest-sha256',a.expected_manifest_sha256]
                if stage!='kpis':
                    args+=['--env',str(a.env)]
                    if a.candidate_source is not None:args+=['--candidate-source',str(a.candidate_source),'--candidate-source-sha256',a.candidate_source_sha256 or '']
                if parent is not None:args+=['--source-workspace',str(parent),'--expected-gold-manifest-sha256',parent_hash]
                if stage in ('facts','marts','kpis'):args+=['--cache-workspace',str(work/'staging')]
                if stage in ('marts','kpis'):args+=['--source-processing-root',str(a.producer_code),'--expected-source-processing-fingerprint',identity['fingerprint'],'--expected-artifact-sha256',m['artifact']['sha256']]
                with phase(stage), (work/(stage+'.log')).open('xb') as log:r=subprocess.run(args,cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
                if r.returncode:raise GoldSourceError('Gold phase failed; inspect private phase log')
                parent_hash=checksum(target/'gold-acceptance.json');m=verify_acceptance(target,parent_hash,a.expected_dataset,a.expected_manifest_sha256,stage)
                stages[stage]={'workspace':str(target),'manifest_sha256':parent_hash,'artifact_sha256':m['artifact']['sha256']};parent=target
            report['phase']='portable_artifact'
            serve=work/'serving';serve.mkdir();dbpath=serve/'dimensions.duckdb';parquet=serve/'parquet';parquet.mkdir();tables={}
            # Materialize staging views into the serving DB: no external-cache dependency.
            with phase('portable_database'),duckdb.connect(str(dbpath),config={'threads':1,'memory_limit':'1GB','temp_directory':str(work/'portable-spill'),'max_temp_directory_size':'8GiB'}) as source:
                source.execute("attach '"+(parent/'dimensions.duckdb').as_posix().replace("'","''")+"' as producer (read_only)")
                source.execute('create schema gold')
                names=[n for (n,) in source.execute("select table_name from information_schema.tables where table_catalog='producer' and table_schema='gold' order by table_name").fetchall()]
                if len(names)!=14:raise GoldSourceError('Expected 14 Gold relations')
                for name in names:
                    if name.startswith('kpi_'):continue
                    source.execute('create table gold.'+name+' as select * from producer.gold.'+name)
            with phase('portable_views'),duckdb.connect(str(dbpath),config={'threads':1,'memory_limit':'1GB','temp_directory':str(work/'serving-spill'),'max_temp_directory_size':'8GiB'}) as db:
                db.execute("set schema='gold'")
                # The compiled view SQL contains only local model refs and current catalog basename.
                artifact=json.loads((parent/'target-build/manifest.json').read_text(encoding='utf-8'))
                for name in ('kpi_weekly_engagement','kpi_weekly_resource'):
                    node=artifact['nodes']['model.oulad_gold.'+name]
                    sql=node.get('compiled_code')
                    if not isinstance(sql,str):raise GoldSourceError('Compiled KPI SQL required')
                    db.execute('create view gold.'+name+' as '+sql)
                validate_kpis(db)
                with phase('parquet_export'):
                    for name in names:
                        f=parquet/(name+'.parquet');db.execute('copy (select * from gold.'+name+') to ? (format parquet,compression zstd)',[str(f)])
                        schema=[{'name':x[0],'type':x[1]} for x in db.execute('describe gold.'+name).fetchall()]
                        count=db.execute('select count(*) from gold.'+name).fetchone()[0]
                        differences=db.execute('select count(*) from ((select * from gold.'+name+' except all select * from read_parquet(?)) union all (select * from read_parquet(?) except all select * from gold.'+name+'))',[str(f),str(f)]).fetchone()[0]
                        if differences:raise GoldSourceError('Gold Parquet readback differs')
                        tables[name]={'status':'verified','rows':count,'schema':schema,'file':'parquet/'+name+'.parquet','bytes':f.stat().st_size,'sha256':checksum(f)}
                totals=db.execute('select sum(clicks),sum(source_row_count) from gold.fact_activity_daily').fetchone()
                if tuple(map(int,totals))!=(39605099,10655280):raise GoldSourceError('Fact preservation differs')
                db.execute('checkpoint')
            # Full final test contract over the portable artifact; no model build here.
            report['phase']='warehouse_tests';profiles=serve/'profiles';profiles.mkdir();spill=serve/'spill';spill.mkdir()
            profile=local_fact_profile(json.loads((ROOT/'dbt/profiles.yml.example').read_text(encoding='utf-8')),spill);(profiles/'profiles.yml').write_text(json.dumps(profile),encoding='utf-8')
            env.update(OULAD_GOLD_DUCKDB_PATH=dbpath.as_posix(),OULAD_GOLD_SILVER_DIR=(work/'staging/silver').as_posix(),DBT_TARGET_PATH=(serve/'target').as_posix())
            with phase('warehouse_quality'),(work/'warehouse-tests.log').open('xb') as log:r=subprocess.run([str(Path(sys.executable).with_name('dbt.exe' if os.name=='nt' else 'dbt')),'--log-path',str(serve/'logs'),'test','--project-dir',str(ROOT/'dbt'),'--profiles-dir',str(profiles),'--vars',json.dumps({'gold_hmac_key_version':m['silver']['key_version']})],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
            if r.returncode:raise GoldSourceError('Portable Gold tests failed')
            run_report={'status':'PASS',**baseline,'key_version':m['silver']['key_version'],'parquet':tables,'operation':'portable_full_warehouse','all_models':14,'fact_clicks':39605099,'eligible_clicks':37342849}
            with phase('warehouse_acceptance'):h=seal_acceptance(serve,'dimensions.duckdb','warehouse',run_report,identity,m['silver'],'target/run_results.json','target/manifest.json',parent=parent_hash)
            verify_acceptance(serve,h,a.expected_dataset,a.expected_manifest_sha256,'warehouse')
            success=True
        finally:
            stop.set();thread.join();performance=monitor.finish(rows=10694259,input_bytes=directory_bytes(work/'staging/silver'),output_bytes=sum(t['bytes'] for t in tables.values()) if 'tables' in locals() else 0)
            performance.update(source_tables=['courses','studentRegistration','studentVle','vle'],throughput_scope='10,694,259 rows of the four actual Gold input tables; not all seven Silver tables or sum of derived Gold rows',spill_peak_sampled_bytes=spill_peak[0],spill_sampling_interval_seconds=0.25,measurement_scope='Full verified four-table Silver download → all14 Gold models → portable DB/Parquet → readback/tests/acceptance; nested transformations may execute within dbt phases',warm_cache_policy='OS cache uncontrolled; every full run uses new workspace and all transforms; not labelled cold',portable_database_bytes=(serve/'dimensions.duckdb').stat().st_size if 'serve' in locals() and (serve/'dimensions.duckdb').exists() else None)
            (work/'performance.json').write_text(json.dumps(performance,indent=2),encoding='utf-8')
        if not success:raise GoldSourceError('Warehouse did not complete')
        report.update(status='PASS',**baseline,stages=stages,warehouse={'workspace':str(serve),'manifest_sha256':h,'artifact_sha256':checksum(dbpath),'processing_fingerprint':identity['fingerprint']},performance=performance,parquet_tables=14,source_bytes_unchanged=True)
        print(json.dumps({'status':'PASS','warehouse':report['warehouse'],'performance':performance},indent=2))

if __name__=='__main__':
    try:main()
    except Exception as e:print(json.dumps({'status':'FAIL_STOP','error_type':type(e).__name__,'secret_values_printed':False}));raise SystemExit(1) from None
