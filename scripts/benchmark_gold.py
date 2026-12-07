"""Three isolated full Gold builds; no production or IAM writes. Monotonic resource reports."""
import argparse,json,os,shutil,statistics,subprocess,sys,time
from pathlib import Path
from scripts.run_gold_staging import check_workspace
from src.gold.acceptance import processing_identity,verify_acceptance
from src.load.storage import ROOT
from src.gold.sources import GoldSourceError
from scripts.profile_oulad import checksum

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for n in ('env','workspace','producer-code'):p.add_argument('--'+n,type=Path,required=True)
    for n in ('expected-dataset','expected-manifest-sha256'):p.add_argument('--'+n,required=True)
    p.add_argument('--runs',type=int,default=3);a=p.parse_args()
    if a.runs!=3:raise GoldSourceError('Standard benchmark requires three full builds')
    work=check_workspace(a.workspace);records=[]
    for ix in range(1,4):
        target=work/('full-'+str(ix));logfile=work/('full-'+str(ix)+'.log');start=time.perf_counter()
        args=[sys.executable,'-B','-m','scripts.run_gold_warehouse','--env',str(a.env),'--workspace',str(target),'--producer-code',str(a.producer_code),'--expected-dataset',a.expected_dataset,'--expected-manifest-sha256',a.expected_manifest_sha256]
        print('Gold full build '+str(ix)+'/3 starting; all transforms and gates, fresh workspace...',flush=True)
        with logfile.open('xb') as log:r=subprocess.run(args,cwd=ROOT,env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'},stdout=log,stderr=subprocess.STDOUT)
        if r.returncode:raise GoldSourceError('Benchmark phase failed; retain checkpoint and logs')
        report=json.loads((target/'acceptance.json').read_text(encoding='utf-8'));artifact=report['warehouse'];perf=report['performance']
        start_verify=time.perf_counter();verify_acceptance(artifact['workspace'],artifact['manifest_sha256'],a.expected_dataset,a.expected_manifest_sha256,'warehouse');reuse_elapsed=time.perf_counter()-start_verify
        # Reruns inside each phase compare full rows. This final reuse is verify-only, no transform.
        record={'run':ix,'mode':'full_build_warm_OS_cache_uncontrolled','elapsed_process_seconds':time.perf_counter()-start,'performance':perf,'verify_only_reuse_seconds':reuse_elapsed,'warehouse':artifact,'phase_reruns':'dimensions/facts/marts/kpis full-row equality checked by each runner'};records.append(record)
        (work/'checkpoint.json').write_text(json.dumps({'completed_full_runs':ix,'records':records,'status':'RUNNING' if ix<3 else 'PASS'},indent=2),encoding='utf-8')
        if ix<3:
            # These two runs are explicitly disposable benchmark sandboxes, not release snapshots.
            # Keep manifests/logs/performance/Parquet metadata; delete only owned binary/temp files.
            fence=work.resolve();removed=0
            for f in target.rglob('*'):
                if f.is_file() and (f.suffix in ('.duckdb','.parquet','.wal','.tmp') or 'spill' in f.parts or 'portable-spill' in f.parts):
                    resolved=f.resolve()
                    if f.is_symlink() or not resolved.is_relative_to(target.resolve()) or not target.resolve().is_relative_to(fence):raise GoldSourceError('Unsafe benchmark cleanup path')
                    removed+=f.stat().st_size;f.unlink()
            record['disposable_binary_cleanup_bytes']=removed;record['artifact_retained']=False
        else:record['artifact_retained']=True
        (work/'checkpoint.json').write_text(json.dumps({'completed_full_runs':ix,'records':records,'status':'RUNNING' if ix<3 else 'PASS'},indent=2),encoding='utf-8')
    values=[x['performance']['elapsed_seconds'] for x in records]
    output={'status':'PASS','runs':records,'summary_seconds':{'min':min(values),'median':statistics.median(values),'max':max(values)},'configuration':{'threads':1,'duckdb_memory_limit':'1GB','spill_limit':'8GiB','resource_interval_seconds':0.1,'spill_interval_seconds':0.25},'limits':['OS cache uncontrolled; not cold builds','RSS/CPU observed Python tree; short-lived processes may be missed','Docker/MinIO/WSL2 resource totals not measured','spill sample is a lower bound','First two benchmark binary artifacts deliberately disposed; logs/contracts/reports retained','Phase-level rerun transforms differ from verify-only reuse'],'retained_candidate':records[-1]['warehouse']}
    (work/'benchmark.json').write_text(json.dumps(output,indent=2),encoding='utf-8');print(json.dumps(output,indent=2))

if __name__=='__main__':
    try:main()
    except Exception as e:print(json.dumps({'status':'FAIL_STOP','error_type':type(e).__name__,'automatic_retry':False}));raise SystemExit(1) from None
