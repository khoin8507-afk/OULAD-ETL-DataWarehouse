"""Live MinIO probes restricted to a newly owned FA-M2 object namespace."""
import hashlib
import json
import time
from dataclasses import replace
from datetime import datetime,timezone
from uuid import uuid4
from urllib.request import Request,build_opener,ProxyHandler
from urllib.error import HTTPError

import boto3
from botocore.config import Config
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
from botocore.credentials import Credentials
from botocore.exceptions import ClientError
from src.load.storage import create_client


def get_bytes(client,config,key):
    response=client.get_object(Bucket=config.bucket,Key=key)
    try:return response['Body'].read()
    finally:response['Body'].close()


def denied(call,codes=('AccessDenied',)):
    try:result=call()
    except ClientError as error:
        if error.response.get('ResponseMetadata',{}).get('HTTPStatusCode')!=403 or error.response.get('Error',{}).get('Code') not in codes:raise
        return True
    if isinstance(result,dict) and 'Body' in result:result['Body'].close()
    raise ValueError('A negative IAM probe unexpectedly succeeded')


def admin_denied(config):
    url=config.endpoint+'/minio/admin/v3/list-users'
    req=AWSRequest(method='GET',url=url,headers={'x-amz-content-sha256':hashlib.sha256(b'').hexdigest()})
    SigV4Auth(Credentials(config.access_key,config.secret_key,config.session_token),'s3',config.region).add_auth(req)
    opener=build_opener(ProxyHandler({}))
    try:
        response=opener.open(Request(url,headers=dict(req.headers)),timeout=20);response.close()
    except HTTPError as error:
        try:payload=json.loads(error.read())
        finally:error.close()
        if error.code!=403 or payload.get('Code',payload.get('code')) not in ('AccessDenied','XMinioAdminAccessDenied'):raise ValueError('Administrative denial could not be attributed to policy') from None
        return True
    raise ValueError('Runtime identity unexpectedly has administrative access')


def check_live(configs):
    if set(configs)!={'build','publish','verify'}:raise ValueError('Exactly three runtime roles required')
    base=configs['verify'];clients={r:create_client(c,max_attempts=1) for r,c in configs.items()}
    namespace='_checks/fa-m2/'+uuid4().hex+'/'
    owned=set();checks={};original=None
    try:
        original=get_bytes(clients['verify'],base,'published/silver.json')
        if clients['verify'].get_bucket_versioning(Bucket=base.bucket).get('Status') in ('Enabled','Suspended'):
            raise ValueError('Versioned test-object cleanup requires a separate reviewed verifier')
        listing=clients['build'].list_objects_v2(Bucket=base.bucket,Prefix=namespace,MaxKeys=1)
        if listing.get('Contents'):raise ValueError('Test namespace not empty')
        for role,client in clients.items():
            if get_bytes(client,base,'published/silver.json')!=original:raise ValueError('Role cannot read current production snapshot pointer')
            checks[role+'_production_read']=True
            checks[role+'_admin_denied']=admin_denied(configs[role])
            checks[role+'_gold_denied']=denied(lambda:client.get_object(Bucket=base.bucket,Key=base.prefixes['gold']+'/fa-m2-nonexistent'))
            checks[role+'_list_all_buckets_denied']=denied(lambda:client.list_buckets())
        obj=namespace+'probe.bin';owned.add(obj)
        payload=b'FA-M2 IAM test fixture; not OULAD records'
        clients['build'].put_object(Bucket=base.bucket,Key=obj,Body=payload,IfNoneMatch='*')
        if get_bytes(clients['verify'],base,obj)!=payload:raise ValueError('Runtime upload/readback mismatch')
        checks['build_put_get']=True
        forbidden=namespace+'readonly-denied.bin';owned.add(forbidden)
        checks['verify_write_denied']=denied(lambda:clients['verify'].put_object(Bucket=base.bucket,Key=forbidden,Body=b'test',IfNoneMatch='*'))
        checks['verify_delete_denied']=denied(lambda:clients['verify'].delete_object(Bucket=base.bucket,Key=obj))
        # Even a wrongly granted policy cannot change production: the ETag is deliberately impossible.
        checks['build_production_pointer_denied']=denied(lambda:clients['build'].put_object(Bucket=base.bucket,Key='published/silver.json',Body=original,IfMatch='"fa-m2-never-match-'+uuid4().hex+'"'))
        key=namespace+'cas-pointer.json';owned.add(key)
        first=clients['publish'].put_object(Bucket=base.bucket,Key=key,Body=b'first',IfNoneMatch='*')['ETag']
        clients['publish'].put_object(Bucket=base.bucket,Key=key,Body=b'second',IfMatch=first)
        try:clients['publish'].put_object(Bucket=base.bucket,Key=key,Body=b'rejected',IfMatch=first)
        except ClientError as error:
            if error.response.get('ResponseMetadata',{}).get('HTTPStatusCode')!=412:raise
        else:raise ValueError('Stale ETag was not rejected')
        if get_bytes(clients['verify'],base,key)!=b'second':raise ValueError('CAS contents differ')
        checks['publisher_conditional_write']=checks['stale_etag_denied']=True
        bad=create_client(replace(base,secret_key='deliberately-invalid-'+uuid4().hex),max_attempts=1)
        try:checks['invalid_credentials_denied']=denied(lambda:bad.get_object(Bucket=base.bucket,Key='published/silver.json'),('SignatureDoesNotMatch','AccessDenied','InvalidAccessKeyId'))
        finally:bad.close()
        opener=build_opener(ProxyHandler({}))
        try:
            response=opener.open(base.endpoint+'/'+base.bucket+'/published/silver.json',timeout=10);response.close()
        except HTTPError as error:
            if error.code!=403:raise
            error.close();checks['anonymous_denied']=True
        else:raise ValueError('Anonymous read succeeded')
        return {'status':'PASS','checks':checks,'namespace':namespace,'cas_enforcement':'application, not an IAM If-Match requirement',
            'scope':'Real S3 authentication/authorization and CAS; synthetic probe bytes only; no real publication/rollback'}
    finally:
        try:
            for key in owned:
                if not key.startswith(namespace):raise ValueError('Cleanup outside owned test namespace refused')
                clients['build'].delete_object(Bucket=base.bucket,Key=key)
            if owned and clients['build'].list_objects_v2(Bucket=base.bucket,Prefix=namespace,MaxKeys=1).get('Contents'):
                raise ValueError('Owned IAM test namespace was not completely cleaned')
            if original is not None and get_bytes(clients['verify'],base,'published/silver.json')!=original:raise ValueError('Production pointer changed during IAM tests')
        finally:
            for client in clients.values():client.close()


def begin_expiry_probe(config):
    """A narrow read-only STS token, issued by the non-root verifier; MinIO minimum 900 s."""
    sts=boto3.client('sts',endpoint_url=config.endpoint,region_name=config.region,aws_access_key_id=config.access_key,
        aws_secret_access_key=config.secret_key,aws_session_token=config.session_token,
        config=Config(signature_version='v4',connect_timeout=5,read_timeout=20,retries={'total_max_attempts':1}))
    policy={'Version':'2012-10-17','Statement':[{'Effect':'Allow','Action':['s3:GetObject'],'Resource':[f'arn:aws:s3:::{config.bucket}/published/silver.json']}]}
    try:
        c=sts.assume_role(RoleArn='arn:aws:iam::000000000000:role/oulad-verification-expiry-probe',RoleSessionName='fa-m2-expiry',
            Policy=json.dumps(policy),DurationSeconds=900)['Credentials']
    finally:sts.close()
    client=create_client(replace(config,access_key=c['AccessKeyId'],secret_key=c['SecretAccessKey'],session_token=c['SessionToken']),max_attempts=1)
    try:
        remaining=(c['Expiration']-datetime.now(timezone.utc)).total_seconds()
        if not 5<remaining<=910:raise ValueError('Server did not issue the requested bounded 900-second STS probe')
        get_bytes(client,config,'published/silver.json')
    except Exception:client.close();raise
    return client,c['Expiration']


def finish_expiry_probe(config,client,expiration,progress=lambda:None):
    try:
        if expiration.tzinfo is None:raise ValueError('STS expiration must be timezone aware')
        while (expiration-datetime.now(timezone.utc)).total_seconds()>=-2:
            progress();time.sleep(min(30,max(1,(expiration-datetime.now(timezone.utc)).total_seconds()+3)))
        denied(lambda:client.get_object(Bucket=config.bucket,Key='published/silver.json'),('ExpiredToken','InvalidToken','InvalidAccessKeyId','AccessDenied'))
        permanent=create_client(config,max_attempts=1)
        try:get_bytes(permanent,config,'published/silver.json')
        finally:permanent.close()
        return {'status':'PASS','expired_sts_denied':True,'permanent_verifier_still_valid':True,'root_fallback':False,'minimum_ttl_seconds':900}
    finally:client.close()
