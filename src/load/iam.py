"""MinIO parent policy caps; approved-version CAS remains an application gate."""
from src.load.credentials import ROLES
import re

CONTRACT='oulad-minio-iam-v1'


def parent_policy(config,role):
    if role not in ROLES:raise ValueError('Unknown IAM role')
    if not re.fullmatch(r'[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]',config.bucket):raise ValueError('Invalid IAM bucket')
    if set(config.prefixes)!={'bronze','silver','gold'} or any(not isinstance(v,str) or not re.fullmatch(r'[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*',v) or any(p in ('.','..') for p in v.split('/')) for v in config.prefixes.values()):raise ValueError('IAM prefixes must be literal paths, not policy wildcards')
    bucket=f'arn:aws:s3:::{config.bucket}';prefix=bucket+'/'
    reads=[config.prefixes['bronze']+'/*',config.prefixes['silver']+'/*',
        'manifests/dataset_version=*/bronze.json','manifests/dataset_version=*/silver.json',
        'published/bronze.json','published/silver.json','quality/*',
        'candidates/bronze/*','candidates/silver/*','candidates/final-silver/*','_checks/fa-m2/*','_checks/l2/*']
    list_prefixes=[p for name in (config.prefixes['bronze'],config.prefixes['silver'],'manifests','published','quality','candidates/bronze','candidates/silver','candidates/final-silver','_checks/fa-m2','_checks/l2') for p in (name+'/',name+'/*')]
    rules=[{'Effect':'Deny','Action':['admin:*'],'Resource':['*']},
        {'Effect':'Allow','Action':['s3:GetObject'],'Resource':[prefix+p for p in reads]},
        {'Effect':'Allow','Action':['s3:ListBucket'],'Resource':[bucket],'Condition':{'StringLike':{'s3:prefix':list_prefixes}}},
        {'Effect':'Allow','Action':['s3:GetBucketVersioning'],'Resource':[bucket]}]
    if role=='build':
        writes=['candidates/bronze/*','candidates/silver/*','_checks/fa-m2/*','_checks/l2/*']
        forbidden=[config.prefixes['bronze']+'/*',config.prefixes['silver']+'/*',config.prefixes['gold']+'/*','manifests/*','published/*','quality/*']
        rules += [{'Effect':'Deny','Action':['s3:PutObject','s3:DeleteObject'],'Resource':[prefix+p for p in forbidden]}]
    elif role=='publish':
        writes=[config.prefixes['silver']+'/*','manifests/dataset_version=*/silver.json','published/silver.json','_checks/fa-m2/*']
        rules += [{'Effect':'Deny','Action':['s3:PutObject','s3:DeleteObject'],'Resource':[prefix+p for p in (config.prefixes['bronze']+'/*',config.prefixes['gold']+'/*','manifests/dataset_version=*/bronze.json','published/bronze.json')]}]
    else:
        writes=[]
        rules += [{'Effect':'Deny','Action':['s3:PutObject','s3:DeleteObject'],'Resource':[prefix+'*']}]
    if writes:rules.append({'Effect':'Allow','Action':['s3:PutObject'],'Resource':[prefix+p for p in writes]})
    if role in ('build','publish'):
        cleanup=['_checks/fa-m2/*']+(['_checks/l2/*'] if role=='build' else [])
        rules.append({'Effect':'Allow','Action':['s3:DeleteObject'],'Resource':[prefix+p for p in cleanup]})
    return {'Version':'2012-10-17','Statement':rules}


class BronzeCandidateStore:
    """Bronze CLI can build only staging artifacts, never its production pointer."""
    def __init__(self,client,config,namespace):
        import re
        if not re.fullmatch(r'candidates/bronze/[0-9a-f]{32}/',namespace):raise ValueError('Invalid Bronze candidate namespace')
        self.client,self.config,self.namespace=client,config,namespace
    def key(self,key):
        if key=='published/bronze.json' or key.startswith(self.config.prefixes['bronze']+'/') or key.startswith('quality/') or (key.startswith('manifests/') and key.endswith('/bronze.json')):return self.namespace+key
        return key
    @property
    def meta(self):return getattr(self.client,'meta',None)
    def get_object(self,**kw):return self.client.get_object(**{**kw,'Key':self.key(kw['Key'])})
    def head_object(self,**kw):return self.client.head_object(**{**kw,'Key':self.key(kw['Key'])})
    def download_file(self,bucket,key,target):return self.client.download_file(bucket,self.key(key),target)
    def put_object(self,**kw):
        key=self.key(kw['Key'])
        if kw['Bucket']!=self.config.bucket or not key.startswith(self.namespace):raise ValueError('Bronze candidate cannot write outside its namespace')
        if kw['Key']!='published/bronze.json' and not kw['Key'].startswith('quality/') and kw.get('IfNoneMatch')!='*':raise ValueError('Bronze artifacts require immutable write')
        return self.client.put_object(**{**kw,'Key':key})
