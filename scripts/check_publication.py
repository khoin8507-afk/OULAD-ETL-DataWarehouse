"""Opt-in real S3 CAS smoke test; writes only synthetic objects in a unique L1 namespace."""
import argparse
import json
import subprocess
import sys
from dataclasses import replace, asdict
from pathlib import Path
from uuid import uuid4

import boto3
import botocore
from botocore.config import Config
from botocore.exceptions import ClientError, ReadTimeoutError, EndpointConnectionError

from scripts.profile_oulad import SCHEMA
from src.extract.oulad import canonical
from src.load.storage import StorageConfig, load_config, create_client
from src.load.publication import (
    get_json, publish_pointer, PublicationConflict, PublicationRetryable,
)


def inventory(client, bucket):
    return {o['Key']: {'etag': o['ETag'], 'bytes': o['Size']}
            for page in client.get_paginator('list_objects_v2').paginate(Bucket=bucket)
            for o in page.get('Contents', [])}


def _worker():
    # Private anonymous pipes carry temporary STS credentials; never argv, files or logs.
    data=json.loads(sys.stdin.readline())
    config=StorageConfig(**data['config'])
    client=create_client(config,max_attempts=1)
    try:
        observed,etag=get_json(client,config.bucket,data['pointer'])
        print(json.dumps({'ready':True,'observed_etag':etag}),flush=True)
        if sys.stdin.readline().strip()!='GO':
            raise RuntimeError('Missing race coordinator signal')
        try:
            publish_pointer(client,config.bucket,data['pointer'],data['manifest'],data['key'],observed,etag)
            result='won'
        except PublicationConflict:
            result='conflict'
        print(json.dumps({'result':result,'observed_etag':etag}),flush=True)
    except Exception as error:
        print(json.dumps({'result':'error','error_type':type(error).__name__}),flush=True)
    finally:
        client.close()


def _race(config,pointer,candidates):
    processes=[]
    try:
        for manifest,key in candidates:
            process=subprocess.Popen([sys.executable,'-B',str(Path(__file__).resolve()),'--worker'],
                stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            processes.append(process)
            process.stdin.write(json.dumps({'config':asdict(config),'pointer':pointer,'manifest':manifest,'key':key})+'\n')
            process.stdin.flush()
        ready=[json.loads(process.stdout.readline()) for process in processes]
        assert all(r.get('ready') is True for r in ready)
        assert ready[0]['observed_etag']==ready[1]['observed_etag']
        for process in processes:
            process.stdin.write('GO\n');process.stdin.flush()
        results=[]
        for process in processes:
            stdout,_=process.communicate(timeout=40)
            assert process.returncode==0
            results.append(json.loads(stdout))
        assert sorted(r['result'] for r in results)==['conflict','won']
        assert results[0]['observed_etag']==results[1]['observed_etag']
        return results
    finally:
        for process in processes:
            if process.poll() is None:
                process.kill();process.communicate(timeout=10)
            for stream in (process.stdin,process.stdout,process.stderr):
                if stream and not stream.closed:stream.close()


class _NetworkFault:
    """Inject only the lost-response boundary; other calls still reach the real server."""
    def __init__(self, client, after_write):
        self.client, self.after_write, self.attempts = client, after_write, 0

    def __getattr__(self, name):
        return getattr(self.client, name)

    def put_object(self, **kwargs):
        self.attempts += 1
        if self.after_write:
            self.client.put_object(**kwargs)
            raise ReadTimeoutError(endpoint_url='l1-test')
        raise EndpointConnectionError(endpoint_url='l1-test')


def check(config):
    reader = create_client(config)
    before = inventory(reader, config.bucket)
    namespace = '_checks/l1/'+uuid4().hex+'/'
    # Versioned buckets need version-aware cleanup, never silently leave hidden test versions.
    if reader.get_bucket_versioning(Bucket=config.bucket).get('Status') in ('Enabled','Suspended'):
        reader.close()
        raise RuntimeError('Use an isolated non-versioned test bucket for this smoke test')
    if any(k.startswith(namespace) for k in before):
        reader.close()
        raise RuntimeError('Test namespace is not empty')
    sts = boto3.client('sts',endpoint_url=config.endpoint,region_name=config.region,
        aws_access_key_id=config.access_key,aws_secret_access_key=config.secret_key,
        aws_session_token=config.session_token,config=Config(signature_version='v4',retries={'total_max_attempts':1}))
    policy = {'Version':'2012-10-17','Statement':[{
        'Effect':'Allow','Action':['s3:GetObject','s3:PutObject','s3:DeleteObject'],
        'Resource':[f'arn:aws:s3:::{config.bucket}/{namespace}*']}]}
    try:
        response=sts.assume_role(RoleArn='arn:aws:iam::000000000000:role/oulad-l1-check',
            RoleSessionName='oulad-l1-check',Policy=json.dumps(policy),DurationSeconds=900)
    finally:
        sts.close()
    credentials=response['Credentials']
    scoped=replace(config,access_key=credentials['AccessKeyId'],secret_key=credentials['SecretAccessKey'],
                   session_token=credentials['SessionToken'])
    client=create_client(scoped,max_attempts=1)
    owned=set()
    result={'namespace':namespace,'synthetic_test_only':True,'sdk':{'boto3':boto3.__version__,'botocore':botocore.__version__},
            'production_write_permissions_granted':False,'sdk_total_max_attempts':1}
    def candidate(identity):
        manifest={'status':'complete','source_version':'l1-test','dataset_version':identity,
                  'tables':{n:{'status':'verified'} for n in SCHEMA}}
        key=namespace+'manifest-'+identity+'.json'
        owned.add(key)
        client.put_object(Bucket=config.bucket,Key=key,Body=canonical(manifest),IfNoneMatch='*')
        return manifest,key
    try:
        a,b,c=[candidate(x) for x in ('a','b','c')]
        pointer=namespace+'pointer.json';owned.add(pointer)
        publish_pointer(client,config.bucket,pointer,*a,None,None)
        observed,etag=get_json(client,config.bucket,pointer)
        publish_pointer(client,config.bucket,pointer,*b,observed,etag)
        changed=get_json(client,config.bucket,pointer)
        assert changed[1]!=etag
        try:
            client.put_object(Bucket=config.bucket,Key=pointer,Body=b'forbidden stale overwrite',IfMatch=etag)
        except ClientError as error:
            assert error.response['ResponseMetadata']['HTTPStatusCode']==412
            result['stale_if_match_http_status']=412
        else:
            raise AssertionError('Server accepted stale If-Match')
        assert get_json(client,config.bucket,pointer)==changed
        try:
            client.put_object(Bucket=config.bucket,Key=pointer,Body=b'forbidden create overwrite',IfNoneMatch='*')
        except ClientError as error:
            assert error.response['ResponseMetadata']['HTTPStatusCode']==412
            result['existing_if_none_match_http_status']=412
        else:
            raise AssertionError('Server ignored If-None-Match')
        result['concurrent_update_processes']=_race(scoped,pointer,[a,c])
        new_pointer=namespace+'first.json';owned.add(new_pointer)
        result['concurrent_first_publication_processes']=_race(scoped,new_pointer,[a,b])
        before_retry=get_json(client,config.bucket,new_pointer)
        winner=before_retry[0]['dataset_version']
        loser=b if winner=='a' else a
        assert publish_pointer(client,config.bucket,new_pointer,*loser,*before_retry)
        result['fresh_observation_retry']='PASS'
        network=namespace+'network.json';owned.add(network)
        fault=_NetworkFault(client,False)
        try:
            publish_pointer(fault,config.bucket,network,*a,None,None)
        except PublicationRetryable:
            assert fault.attempts==1 and get_json(client,config.bucket,network)==(None,None)
        else:
            raise AssertionError('Network failure before write was not reported')
        result['network_before_write_no_blind_retry']='PASS'
        fault=_NetworkFault(client,True)
        assert publish_pointer(fault,config.bucket,network,*a,None,None) and fault.attempts==1
        result['network_after_write_real_readback']='PASS'
        result['real_network_fault_scope']='Injected transport errors around real MinIO PUT/GET; no actual network outage'
        result['status']='PASS'
    finally:
        cleanup_errors=[]
        for key in sorted(owned):
            try:
                client.delete_object(Bucket=config.bucket,Key=key)
            except Exception as error:
                cleanup_errors.append({'key':key,'error_type':type(error).__name__})
        after=inventory(reader,config.bucket)
        client.close();reader.close()
        result.update(test_keys=sorted(owned),cleanup_errors=cleanup_errors,inventory_unchanged=before==after)
        if cleanup_errors or before!=after:
            raise RuntimeError('L1 test cleanup/inventory mismatch; inspect only the owned test namespace')
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env',required=True,type=Path)
    parser.add_argument('--report',required=True,type=Path)
    args=parser.parse_args()
    try:
        result=check(load_config(args.env))
        args.report.write_text(json.dumps(result,indent=2),encoding='utf-8')
        print('L1 real MinIO PASS: stale HTTP 412, two-process CAS races, fault reconciliation, owned-key cleanup')
    except Exception as error:
        print('L1 real MinIO FAILED ('+type(error).__name__+'); no secret values printed')
        raise SystemExit(1) from None


if __name__=='__main__':
    if sys.argv[1:]==['--worker']:
        _worker()
    else:
        main()
