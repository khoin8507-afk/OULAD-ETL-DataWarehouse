"""Silver candidate, approval, CAS publication and separately approved rollback."""
import argparse
import hashlib
import json
import os
import re
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import boto3
from botocore.config import Config
from dotenv import dotenv_values

from src.extract.oulad import canonical
from src.load.storage import ROOT, load_config, create_client
from src.load.credentials import runtime_env_path, runtime_values
from src.load.iam import parent_policy
from src.load import silver_operations as ops
from src.transform.pseudonymize import load_key


def load_approved(path,digest):
    content=Path(path).read_bytes()
    ops.require(re.fullmatch('[0-9a-f]{64}',digest or '') is not None and hashlib.sha256(content).hexdigest()==digest,'Input evidence SHA-256 mismatch')
    return json.loads(content)


def receipt_journal(output):
    previous=None
    def write(result):
        nonlocal previous
        content=canonical(result)
        if previous is None:
            with output.open('xb') as f:f.write(content);f.flush();os.fsync(f.fileno())
        else:
            ops.require(output.read_bytes()==previous,'Receipt changed externally; stop without overwriting it')
            temporary=output.with_name(output.name+'.'+uuid4().hex+'.tmp')
            with temporary.open('xb') as f:f.write(content);f.flush();os.fsync(f.fileno())
            os.replace(temporary,output)
        previous=content
    return write


def operation_client(config,action,namespace=None,desired=None):
    prefix=f'arn:aws:s3:::{config.bucket}/'
    role='build' if action=='build' else 'publish' if action in ('publish','rollback') else 'verify'
    read_caps=[s for s in parent_policy(config,role)['Statement'] if s['Effect']=='Allow' and s['Action'] in (['s3:GetObject'],['s3:ListBucket'])]
    statements=[{'Effect':'Deny','Action':['s3:DeleteObject'],'Resource':[prefix+'*']},*read_caps]
    if action=='build':
        ops.CandidateStore(None,config,namespace)
        statements.append({'Effect':'Allow','Action':['s3:PutObject'],'Resource':[prefix+namespace+'*']})
    elif action in ('publish','rollback'):
        resources=[prefix+ops.POINTER]
        if action=='publish':
            version=desired['dataset_version'];ops.require(re.fullmatch('[0-9a-f]{64}',version) is not None,'Invalid approved dataset version')
            resources += [prefix+config.prefixes['silver']+'/dataset_version='+version+'/*',prefix+f'manifests/dataset_version={version}/silver.json']
        statements.append({'Effect':'Allow','Action':['s3:PutObject'],'Resource':resources})
    sts=boto3.client('sts',endpoint_url=config.endpoint,region_name=config.region,aws_access_key_id=config.access_key,
        aws_secret_access_key=config.secret_key,aws_session_token=config.session_token,
        config=Config(signature_version='v4',connect_timeout=5,read_timeout=20,retries={'total_max_attempts':1}))
    try:
        c=sts.assume_role(RoleArn='arn:aws:iam::000000000000:role/oulad-silver-operations',RoleSessionName='silver-'+action,
            Policy=json.dumps({'Version':'2012-10-17','Statement':statements}),DurationSeconds=3600)['Credentials']
    finally:sts.close()
    return create_client(replace(config,access_key=c['AccessKeyId'],secret_key=c['SecretAccessKey'],session_token=c['SessionToken']),max_attempts=1)


def parser():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['preflight','build','verify','propose-publication','publish','propose-rollback','rollback'])
    p.add_argument('--env',type=Path,default=runtime_env_path())
    p.add_argument('--workspace',type=Path,required=True,help='Existing private directory outside repository; ACL never changed')
    p.add_argument('--output',type=Path,required=True,help='NEW JSON filename inside workspace')
    p.add_argument('--namespace',help='Retain the same candidates/silver/<uuid>/ to rerun')
    p.add_argument('--acceptance',type=Path);p.add_argument('--acceptance-sha256')
    p.add_argument('--approval',type=Path);p.add_argument('--approval-sha256')
    p.add_argument('--receipt',type=Path);p.add_argument('--receipt-sha256')
    p.add_argument('--approve',action='store_true',help='Explicit approval of this action and exact hash-pinned evidence')
    p.add_argument('--threads',type=int,default=1)
    p.add_argument('--sample-interval',type=float,default=0.1)
    return p


def main():
    args=parser().parse_args()
    workspace=ops.private_workspace(args.workspace)
    output=args.output.resolve()
    ops.require(output.parent==workspace and not output.exists() and not output.is_symlink(),'Output must be a NEW file directly inside private workspace')
    ops.require(not args.approve or args.action in ('publish','rollback'),'Approval flag is only for explicit transitions')
    acceptance=load_approved(args.acceptance,args.acceptance_sha256) if args.acceptance else None
    approval=load_approved(args.approval,args.approval_sha256) if args.approval else None
    receipt=load_approved(args.receipt,args.receipt_sha256) if args.receipt else None
    ops.require(args.action not in ('verify','propose-publication','publish') or acceptance is not None,'Hash-pinned acceptance required')
    ops.require(args.action not in ('publish','rollback') or (approval is not None and args.approve),'Hash-pinned approval and --approve required')
    ops.require(args.action not in ('propose-rollback','rollback') or receipt is not None,'Hash-pinned publication receipt required')
    role='build' if args.action=='build' else 'publish' if args.action in ('publish','rollback') else 'verify'
    config=load_config(args.env,role=role);values=runtime_values(args.env)
    version=values.get('HMAC_KEY_VERSION') or '';secret=load_key(values.get('HMAC_KEY_FILE') or '',version,ROOT)
    namespace=args.namespace or 'candidates/silver/'+uuid4().hex+'/'
    mode=args.action if args.action in ('build','publish','rollback') else 'read'
    client=operation_client(config,mode,namespace,approval['desired'] if approval else None)
    journal=receipt_journal(output)
    try:
        if args.action=='preflight':
            context,_=ops.preflight(config,client,secret,version)
            result={'status':'PREFLIGHT_PASS','contract':ops.CONTRACT,'storage':ops.storage(config),'dataset_version':context['version'],
                'processing_code_version':context['processing']['code_version'],'operation_version':ops.operation_version(),
                'previous':context['previous'],'previous_etag':context['previous_etag']}
        elif args.action=='build':result=ops.build_candidate(config,client,secret,version,workspace,namespace,args.threads,args.sample_interval)
        elif args.action=='verify':
            _,result=ops.verify_candidate(config,client,secret,version,acceptance,workspace)
            result={**result,'status':'VERIFIED_CANDIDATE','pointer':acceptance['pointer']}
        elif args.action=='propose-publication':result=ops.propose_publication(config,client,secret,version,acceptance,workspace)
        elif args.action=='publish':result=ops.publish(config,client,secret,version,acceptance,approval,workspace,approved=args.approve,journal=journal)
        elif args.action=='propose-rollback':result=ops.propose_rollback(config,client,receipt)
        else:result=ops.rollback(config,client,secret,version,receipt,approval,approved=args.approve,journal=journal)
        if not output.exists():
            with output.open('xb') as stream:stream.write(canonical(result))
        print(json.dumps({'status':result['status'],'action':args.action,'evidence_sha256':hashlib.sha256(output.read_bytes()).hexdigest(),
                          'production_transition_requested':args.action in ('publish','rollback')}))
    finally:client.close()


if __name__=='__main__':
    try:main()
    except Exception as error:
        print(json.dumps({'status':'STOPPED','error_type':type(error).__name__,'automatic_retry_or_rollback':False}))
        raise SystemExit(1) from None
