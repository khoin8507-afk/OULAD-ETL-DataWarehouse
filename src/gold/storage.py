"""Gold-only credentials/policies. Existing Bronze/Silver identities are never modified."""
import hashlib,json,re
from pathlib import Path
from dotenv import dotenv_values
from src.load.storage import StorageConfig,create_client,ROOT
from src.load.private_config import assert_private_file

ROLES=('build','publish','verify')
CONTRACT='oulad-gold-iam-v1'
def canonical(v):return json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')
def fingerprint(v):return hashlib.sha256(canonical(v)).hexdigest()

def decode(raw):
    def pairs(items):
        d={}
        for k,v in items:
            if k in d:raise ValueError('Duplicate Gold runtime configuration field')
            d[k]=v
        return d
    return json.loads(raw,object_pairs_hook=pairs)

def policy(bucket,role,silver):
    if role not in ROLES or not re.fullmatch('[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]',bucket) or not re.fullmatch('[0-9a-f]{64}',silver):raise ValueError('Invalid Gold IAM input')
    base='arn:aws:s3:::'+bucket;obj=base+'/'
    common=['gold/dataset_version=*/*','manifests/gold/*','published/gold.json','candidates/gold/*','_checks/gold/*']
    if role=='build':
        reads=['published/silver.json',f'manifests/dataset_version={silver}/silver.json','candidates/gold/*','_checks/gold/*']+[f'silver/dataset_version={silver}/table={n}/part-00000.parquet' for n in ('courses','studentRegistration','studentVle','vle')]
        lists=[f'silver/dataset_version={silver}/','candidates/gold/','_checks/gold/'];writes=['candidates/gold/*','_checks/gold/*']
    elif role=='publish':reads=common;lists=['gold/dataset_version=','manifests/gold/','candidates/gold/','_checks/gold/'];writes=['gold/dataset_version=*/*','manifests/gold/*','published/gold.json','_checks/gold/*']
    else:reads=common;lists=['gold/dataset_version=','manifests/gold/','candidates/gold/','_checks/gold/'];writes=[]
    rules=[{'Effect':'Deny','Action':['admin:*'],'Resource':['*']},
           {'Effect':'Deny','Action':['s3:PutObject','s3:DeleteObject'],'Resource':[obj+x for x in ('bronze/*','silver/*','published/bronze.json','published/silver.json','manifests/dataset_version=*/*','quality/*')]},
           {'Effect':'Allow','Action':['s3:GetObject'],'Resource':[obj+x for x in reads]},
           {'Effect':'Allow','Action':['s3:ListBucket'],'Resource':[base],'Condition':{'StringLike':{'s3:prefix':[x for p in lists for x in (p,p+'*')]}}}]
    if writes:rules.append({'Effect':'Allow','Action':['s3:PutObject'],'Resource':[obj+x for x in writes]})
    if role in ('build','publish'):rules.append({'Effect':'Allow','Action':['s3:DeleteObject'],'Resource':[obj+'_checks/gold/*']})
    else:rules.append({'Effect':'Deny','Action':['s3:PutObject','s3:DeleteObject'],'Resource':[obj+'*']})
    return {'Version':'2012-10-17','Statement':rules}

def load_gold(path,role):
    if role not in ROLES:raise ValueError('Unknown Gold runtime role')
    p=Path(path).resolve()
    if p.is_relative_to(ROOT.resolve()):raise ValueError('Gold runtime config must be external')
    assert_private_file(p);v=decode(p.read_text(encoding='utf-8'))
    if v.get('contract')!=CONTRACT or set(v.get('credentials',{}))!=set(ROLES):raise ValueError('Gold runtime contract invalid')
    if not re.fullmatch('[0-9a-f]{64}',str(v.get('forbidden_admin_sha256',''))) or not re.fullmatch('[0-9a-f]{64}',str(v.get('silver_version',''))):raise ValueError('Gold root/source binding missing')
    if len({x.get('file') for x in v['credentials'].values()})!=3 or len({x.get('access_key_sha256') for x in v['credentials'].values()})!=3:raise ValueError('Gold identities must be distinct')
    if not re.fullmatch('[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]',str(v.get('bucket',''))) or not isinstance(v.get('region'),str) or not v['region']:raise ValueError('Gold bucket/region invalid')
    item=v['credentials'][role];f=Path(item['file']).resolve()
    if f.is_relative_to(ROOT.resolve()):raise ValueError('Gold credentials must be external')
    assert_private_file(f);raw=f.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=item['sha256']:raise ValueError('Gold credential file binding differs')
    identity=dotenv_values(f,interpolate=False)
    if set(identity)!=set(('GOLD_IDENTITY_ROLE','S3_ACCESS_KEY','S3_SECRET_KEY')) or identity['GOLD_IDENTITY_ROLE']!='gold-'+role:raise ValueError('Gold credential purpose differs')
    access,secret=identity['S3_ACCESS_KEY'],identity['S3_SECRET_KEY']
    if not all(isinstance(x,str) and x and x==x.strip() for x in (access,secret)):raise ValueError('Gold explicit credentials missing')
    h=hashlib.sha256(access.encode()).hexdigest()
    if h!=item['access_key_sha256'] or h==v.get('forbidden_admin_sha256'):raise ValueError('Gold identity/root binding rejected')
    from urllib.parse import urlsplit
    u=urlsplit(v['endpoint'])
    if u.scheme not in ('http','https') or not u.hostname or u.username or u.password or u.path or u.query or u.fragment:raise ValueError('Invalid Gold endpoint')
    c=StorageConfig(v['endpoint'],v['region'],v['bucket'],{'bronze':'bronze','silver':'silver','gold':'gold'},access,secret)
    return c,create_client(c,max_attempts=1)
