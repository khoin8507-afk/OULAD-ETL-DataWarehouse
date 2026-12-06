"""Sequential Silver benchmark. All writes require an isolated namespace and PC-only workspace."""
import argparse
import hashlib
import json
import os
import re
import statistics
import subprocess
import sys
import time
import threading
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import boto3
from botocore.config import Config
from dotenv import dotenv_values

from src.extract.bronze import get_json
from src.extract.oulad import canonical
from src.load.storage import load_config, create_client, ROOT
from src.load.credentials import runtime_values
from src.transform.pseudonymize import load_key
from src.transform.versioning import git_provenance
from src.transform.silver import verify_published_silver
import src.transform.silver as silver


class BenchmarkS3:
    """Virtualize Silver commit metadata; Bronze reads still target the real immutable source."""
    def __init__(self, client, namespace):
        self.client,self.namespace=client,namespace

    def key(self,key):
        if key=='published/silver.json' or (key.startswith('manifests/') and key.endswith('/silver.json')) or key.startswith('quality/'):
            return self.namespace+key
        return key

    def __getattr__(self,name):return getattr(self.client,name)

    def get_object(self,**kwargs):
        return self.client.get_object(**{**kwargs,'Key':self.key(kwargs['Key'])})

    def put_object(self,**kwargs):
        key=self.key(kwargs['Key'])
        if not key.startswith(self.namespace):raise ValueError('Benchmark write outside its namespace')
        return self.client.put_object(**{**kwargs,'Key':key})

    def head_object(self,**kwargs):
        return self.client.head_object(**{**kwargs,'Key':self.key(kwargs['Key'])})

    def download_file(self,bucket,key,target):return self.client.download_file(bucket,self.key(key),target)


def _scoped(config,namespace,bronze_manifest):
    sts=boto3.client('sts',endpoint_url=config.endpoint,region_name=config.region,
        aws_access_key_id=config.access_key,aws_secret_access_key=config.secret_key,
        aws_session_token=config.session_token,config=Config(signature_version='v4',retries={'total_max_attempts':1}))
    prefix=f'arn:aws:s3:::{config.bucket}/'
    policy={'Version':'2012-10-17','Statement':[
        {'Effect':'Allow','Action':['s3:GetObject'],'Resource':[prefix+config.prefixes['bronze']+'/*',prefix+'published/bronze.json',prefix+bronze_manifest]},
        {'Effect':'Allow','Action':['s3:GetObject','s3:PutObject','s3:DeleteObject'],'Resource':[prefix+namespace+'*']}]}
    try:
        credentials=sts.assume_role(RoleArn='arn:aws:iam::000000000000:role/oulad-l2-benchmark',
            RoleSessionName='oulad-l2-benchmark',Policy=json.dumps(policy),DurationSeconds=3600)['Credentials']
    finally:sts.close()
    return create_client(replace(config,access_key=credentials['AccessKeyId'],secret_key=credentials['SecretAccessKey'],
                                 session_token=credentials['SessionToken']),max_attempts=1)


def _assert_private(path):
    # Only inspect ACL; this script never changes an accepted security descriptor.
    path=path.resolve()
    base=(Path.home()/'OULAD-L2-Benchmark').resolve()
    if not path.is_relative_to(base) or path==base:
        raise ValueError('Use a dedicated child of the approved external benchmark directory')
    # Path is encoded as an escaped literal; credentials never appear in command arguments.
    encoded=__import__('base64').b64encode(("$p="+"'"+str(path).replace("'","''")+"'; $a=Get-Acl -LiteralPath $p; @($a.Access | ForEach-Object {[pscustomobject]@{sid=$_.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value;type=$_.AccessControlType.ToString()}}) | ConvertTo-Json -Compress").encode('utf-16le')).decode()
    result=subprocess.run(['powershell.exe','-NoProfile','-EncodedCommand',encoded],capture_output=True)
    if result.returncode:raise ValueError('Private benchmark ACL cannot be verified')
    rules=json.loads(result.stdout.decode('utf-8-sig'))
    if isinstance(rules,dict):rules=[rules]
    if not rules or any(r['sid']!='S-1-5-21-31731209-3324223555-2290636890-1001' or r['type']!='Allow' for r in rules):
        raise ValueError('Benchmark workspace must allow only the approved PC account')


def worker(args):
    _assert_private(args.private_root)
    values=runtime_values(args.env);config=load_config(args.env,role='verify' if args.mode=='verify' else 'build')
    secret=load_key(values['HMAC_KEY_FILE'],values['HMAC_KEY_VERSION'],ROOT)
    if args.mode=='verify':
        client=create_client(config)
        started=time.perf_counter()
        try:report=verify_published_silver(config,client,secret,values['HMAC_KEY_VERSION'])
        finally:client.close()
    else:
        reader=create_client(config)
        try:bp,_=get_json(reader,config.bucket,'published/bronze.json')
        finally:reader.close()
        config=replace(config,prefixes={**config.prefixes,'silver':args.namespace+'silver'})
        client=_scoped(config,args.namespace,bp['manifest_key'])
        virtual=BenchmarkS3(client,args.namespace)
        # A staged payload has no .git. Record the actual project's provenance, with exact payload hashes in processing.
        actual=ROOT
        provenance=git_provenance(actual)
        silver.git_provenance=lambda _:provenance
        started=time.perf_counter()
        try:
            report=silver.run_silver(config,virtual,secret,values['HMAC_KEY_VERSION'],args.private_root/'cache'/args.trial,
                                     args.private_root/'reports'/args.trial,threads=args.threads)
        finally:client.close()
        assert sum(t['rows'] for t in report['tables'].values())==10900970
        assert report['tables']['studentVle']['rows']==10655280 and report['tables']['studentVle']['sum_click']==39605099
        assert len(report['schema_validation']['tables'])==7
        assert sum(v['rows_verified'] for v in report['schema_validation']['hmac'].values())==10894378
        assert all(v['mismatches']==0 for v in report['schema_validation']['hmac'].values())
        if args.mode=='full':assert report['status']=='published' and report['pointer_updated'] is True
        else:assert report['status']=='reused' and report['pointer_updated'] is False
    assert report['performance']['resource_monitor_status']=='AVAILABLE'
    assert report['performance']['memory']['root_rss_bytes']>0
    report['benchmark']={'mode':args.mode,'threads':args.threads,'trial':args.trial,
        'worker_wall_seconds':round(time.perf_counter()-started,6),
        'code_scope':'installed repository' if ROOT.resolve()==ROOT.resolve() else 'isolated staged L2 payload',
        'namespace':args.namespace,'cache_classification':'OS cache uncontrolled; new interpreter each measurement; no cold-cache claim',
        'physical_manifest_location':'namespace + logical Silver manifest key; production Bronze keys are not remapped'}
    args.result.write_bytes(canonical(report))


def _objects(client,bucket,prefix=''):
    return {o['Key']:{'etag':o['ETag'],'bytes':o['Size']} for pg in client.get_paginator('list_objects_v2').paginate(Bucket=bucket,Prefix=prefix) for o in pg.get('Contents',[])}


class DockerMonitor:
    """Docker CLI telemetry stays outside the measured Python worker's process tree."""
    def __init__(self):
        self.rows=[];self.label='setup';self.process=None;self.thread=None

    def start(self):
        try:
            self.process=subprocess.Popen(['docker','stats','--format','{{json .}}','oulad-etl-datawarehouse-minio-1'],
                stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            def read():
                for line in self.process.stdout:
                    try:
                        row=json.loads(line);memory=row['MemUsage'].split('/')[0].strip()
                        number,unit=re.fullmatch(r'([0-9.]+)\s*([A-Za-z]+)',memory).groups()
                        multiplier={'B':1,'KiB':1024,'MiB':1024**2,'GiB':1024**3,'kB':1000,'MB':1000**2,'GB':1000**3}[unit]
                        self.rows.append({'run':self.label,'cpu_percent':float(row['CPUPerc'].rstrip('%')),
                                          'memory_bytes':round(float(number)*multiplier)})
                    except (ValueError,KeyError,AttributeError):pass
            self.thread=threading.Thread(target=read,name='minio-stats',daemon=True);self.thread.start()
        except OSError:pass
        return self

    def finish(self):
        if self.process:
            if self.process.poll() is None:self.process.terminate()
            try:self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:self.process.kill();self.process.wait(timeout=10)
            if self.thread:self.thread.join(timeout=5)
            self.process.stdout.close();self.process.stderr.close()
        return {'status':'AVAILABLE' if self.rows else 'UNAVAILABLE','samples':len(self.rows),
                'peak_memory_bytes':max((r['memory_bytes'] for r in self.rows),default=None),
                'peak_cpu_percent':max((r['cpu_percent'] for r in self.rows),default=None),
                'rows':self.rows,'scope':'Docker stats for project MinIO container only; CLI stream cadence (~1s), includes worker startup; not WSL2 VM or Windows total RAM'}


def run(args):
    _assert_private(args.private_root)
    config=load_config(args.env);reader=create_client(config)
    if reader.get_bucket_versioning(Bucket=config.bucket).get('Status') in ('Enabled','Suspended'):
        raise ValueError('Benchmark requires version-aware cleanup; this runner supports non-versioned buckets only')
    scopes=[config.prefixes['bronze']+'/',config.prefixes['silver']+'/', 'manifests/','published/','quality/','candidates/bronze/','candidates/silver/','candidates/final-silver/']
    def production_inventory():return {k:v for scope in scopes for k,v in _objects(reader,config.bucket,scope).items()}
    before=production_inventory()
    namespace='_checks/l2/'+uuid4().hex+'/'
    assert not _objects(reader,config.bucket,namespace)
    results=[];owned={};complete=False;docker=DockerMonitor().start()
    receipt=args.private_root/'l2-owned-scope.json'
    receipt.write_bytes(canonical({'namespace':namespace,'bucket':config.bucket,'owned_keys':[]}))
    try:
        for threads,repetitions in ((1,3),(2,1)):
            if threads>(os.cpu_count() or 1):continue
            for repetition in range(1,repetitions+1):
                trial=f't{threads}-r{repetition}';trial_namespace=namespace+trial+'/'
                for mode in ('full','reuse'):
                    docker.label=trial+'-'+mode
                    target=args.private_root/(trial+'-'+mode+'.json')
                    command=[sys.executable,'-B',str(Path(__file__).resolve()),'--worker','--env',str(args.env),
                             '--private-root',str(args.private_root),'--namespace',trial_namespace,'--trial',trial,
                             '--mode',mode,'--threads',str(threads),'--result',str(target)]
                    print('L2 '+trial+' '+mode+' starting...',flush=True)
                    with (args.private_root/(trial+'-'+mode+'.log')).open('wb') as log:
                        result=subprocess.run(command,stdout=log,stderr=subprocess.STDOUT,timeout=1800)
                    current=_objects(reader,config.bucket,trial_namespace)
                    # Keep an exact recovery inventory even when a worker fails after a partial upload.
                    if result.returncode:
                        owned.update(current)
                    receipt.write_bytes(canonical({'namespace':namespace,'bucket':config.bucket,
                        'owned_keys':sorted(set(owned)|set(current))}))
                    if result.returncode:raise RuntimeError('Benchmark worker failed; private diagnostic log retained')
                    report=json.loads(target.read_text(encoding='utf-8'));results.append(report)
                    if mode=='full':owned.update(current)
                    else:
                        stable=lambda d:{k:v for k,v in d.items() if '/quality/' not in k}
                        assert stable(current)==stable({k:v for k,v in owned.items() if k.startswith(trial_namespace)})
                        owned.update(current)
                    print('L2 '+trial+' '+mode+' PASS: '+str(report['performance']['elapsed_seconds'])+' s',flush=True)
        for index in range(1,4):
            docker.label='verify-'+str(index)
            target=args.private_root/f'verify-{index}.json'
            command=[sys.executable,'-B',str(Path(__file__).resolve()),'--worker','--env',str(args.env),
                     '--private-root',str(args.private_root),'--mode','verify','--result',str(target)]
            with (args.private_root/f'verify-{index}.log').open('wb') as log:
                result=subprocess.run(command,stdout=log,stderr=subprocess.STDOUT,timeout=600)
            if result.returncode:raise RuntimeError('Production read-only verification failed')
            results.append(json.loads(target.read_text(encoding='utf-8')))
        assert _objects(reader,config.bucket,namespace)==owned
        aggregate=[]
        for mode,threads in (('full',1),('reuse',1),('full',2),('reuse',2),('verify',1)):
            group=[r for r in results if r['benchmark']['mode']==mode and r['benchmark']['threads']==threads]
            if not group:continue
            times=[r['performance']['elapsed_seconds'] for r in group]
            aggregate.append({'mode':mode,'threads':threads,'runs':len(group),'min_seconds':min(times),
                              'median_seconds':statistics.median(times),'max_seconds':max(times)})
        result={'status':'PASS','namespace':namespace,'runs':results,'aggregate':aggregate,
                'production_untouched':True,'os_cache':'uncontrolled; sequential warm OS cache; no cold-cache claim',
                'benchmark_keys_created':sorted(owned),'cleanup':'pending',
                'benchmark_runner_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
        # Save evidence before cleanup; no raw records or secret configuration are included.
        args.result.write_bytes(canonical(result));complete=True
    finally:
        infrastructure=docker.finish()
        if complete:
            assert _objects(reader,config.bucket,namespace)==owned
            for key in owned:
                assert key.startswith(namespace)
                reader.delete_object(Bucket=config.bucket,Key=key)
            assert production_inventory()==before
            result.update(cleanup='PASS',production_inventory_unchanged=True,docker_minio=infrastructure)
            args.result.write_bytes(canonical(result))
        else:
            args.result.write_bytes(canonical({'status':'FAILED','namespace':namespace,'completed_runs':len(results),
                'owned_keys_recorded':sorted(owned),'cleanup':'RETAINED_FOR_REVIEW','docker_minio':infrastructure,
                'private_scope_receipt':str(receipt),'production_write_permissions_granted':False}))
        reader.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env',required=True,type=Path)
    parser.add_argument('--private-root',required=True,type=Path)
    parser.add_argument('--result',required=True,type=Path)
    parser.add_argument('--worker',action='store_true')
    parser.add_argument('--mode',choices=['full','reuse','verify'],default='verify')
    parser.add_argument('--threads',type=int,default=1)
    parser.add_argument('--trial',default='verify')
    parser.add_argument('--namespace',default='')
    args=parser.parse_args()
    if args.worker and args.mode!='verify' and not re.fullmatch(r'_checks/l2/[0-9a-f]{32}/t[12]-r[1-3]/',args.namespace):
        raise ValueError('Invalid isolated benchmark namespace')
    try:
        worker(args) if args.worker else run(args)
    except Exception as error:
        print('L2 failed ('+type(error).__name__+'); no secret values printed',flush=True)
        raise SystemExit(1) from None


if __name__=='__main__':main()
