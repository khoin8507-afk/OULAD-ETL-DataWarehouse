"""Approval-controlled operations around the unchanged Silver transformation."""
import hashlib
import json
import re
from pathlib import Path
from uuid import uuid4

import duckdb
from botocore.exceptions import ClientError

from scripts.profile_oulad import SCHEMA, checksum
from src.extract.oulad import canonical, fingerprint
from src.load.publication import get_json, publish_pointer
from src.load.storage import ROOT
from src.quality.schema_contract import load_contract, validate_silver
from src.transform.key_registry import KeyRegistry, default_registry_path
from src.transform.pseudonymize import key_binding, validate_secret, validate_key_version
from src.transform.silver import run_silver, read_silver_manifest, verify_historical_snapshot
from src.transform.versioning import build_processing

CONTRACT='oulad-silver-operations-v1'
POINTER='published/silver.json'


class OperationError(ValueError):
    """Fixed operator messages; no source identifiers or credentials."""


def require(condition, message):
    if not condition:raise OperationError(message)


def operation_version():
    return fingerprint({n:checksum(ROOT/n) for n in ('src/load/silver_operations.py','scripts/operate_silver.py')})


def storage(config):
    return {'endpoint':config.endpoint,'bucket':config.bucket,'prefixes':config.prefixes}


def body(client, config, key):
    response=client.get_object(Bucket=config.bucket,Key=key)
    try:return response['Body'].read()
    finally:response['Body'].close()


def private_workspace(path):
    """Require a pre-existing private parent; never relax or set Windows ACLs."""
    import os,subprocess,base64
    path=Path(path).resolve()
    require(path.is_dir() and not path.is_symlink(),'Workspace must be an existing private directory')
    require(not path.is_relative_to(ROOT.resolve()),'Workspace must be outside the repository')
    if os.name=='nt':
        script=("$ErrorActionPreference='Stop';$p='"+str(path).replace("'","''")+"';"
          "$sid=[Security.Principal.WindowsIdentity]::GetCurrent().User;"
          "if((Get-Item -Force -LiteralPath $p).Attributes -band [IO.FileAttributes]::ReparsePoint){exit 1};"
          "$a=[IO.Directory]::GetAccessControl($p);$r=@($a.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier]));"
          "if($a.GetOwner([Security.Principal.SecurityIdentifier]) -ne $sid){exit 1};"
          "if(!$r.Count -or @($r|Where-Object {$_.IdentityReference -ne $sid -or $_.AccessControlType -ne 'Allow'}).Count){exit 1}")
        result=subprocess.run(['powershell.exe','-NoProfile','-EncodedCommand',base64.b64encode(script.encode('utf-16le')).decode()],capture_output=True)
        require(result.returncode==0,'Workspace must allow only the pipeline account; ACL was not changed')
    else:
        require(path.stat().st_uid==os.getuid() and path.stat().st_mode&0o077==0,'Workspace must be owner-only')
    return path


def preflight(config, client, secret, key_version):
    validate_secret(secret);validate_key_version(key_version)
    keys=KeyRegistry(config.key_registry_path or default_registry_path())
    ref=keys.reference(key_version,key_binding(secret),active=True)
    bronze,etag=get_json(client,config.bucket,'published/bronze.json')
    require(isinstance(bronze,dict) and etag is not None,'Published Bronze required')
    raw=body(client,config,bronze['manifest_key'])
    require(hashlib.sha256(raw).hexdigest()==bronze['manifest_sha256'],'Bronze manifest checksum mismatch')
    source=json.loads(raw)
    require(source['status']=='complete' and set(source['tables'])==set(SCHEMA) and source['dataset_version']==bronze['dataset_version'] and source['source_version']==bronze['source_version'],'Bronze identity/schema mismatch')
    spec,_=build_processing(ROOT,bronze,config,key_version,ref['key_binding'],ref)
    previous,previous_etag=get_json(client,config.bucket,POINTER)
    if previous is not None:
        read_silver_manifest(client,config,previous['manifest_key'],key_version,ref['key_binding'],previous['manifest_sha256'],keys,allow_historical=True,check_quality=False)
    return {'bronze':bronze,'bronze_etag':etag,'source':source,'processing':spec,'version':fingerprint({'source_version':source['source_version'],'processing':spec}),
            'previous':previous,'previous_etag':previous_etag},keys


class CandidateStore:
    """Redirect every Silver artifact, metadata and pointer to an isolated namespace."""
    def __init__(self, client, config, namespace):
        require(isinstance(namespace,str) and re.fullmatch(r'candidates/silver/[0-9a-f]{32}/',namespace) is not None,'Invalid candidate namespace')
        self.client,self.config,self.namespace=client,config,namespace
    @property
    def meta(self):return getattr(self.client,'meta',None)
    def key(self,key):
        if key==POINTER or key.startswith(self.config.prefixes['silver']+'/') or key.startswith('quality/') or re.fullmatch(r'manifests/dataset_version=[0-9a-f]{64}/silver.json',key):return self.namespace+key
        return key
    def get_object(self,**args):return self.client.get_object(**{**args,'Key':self.key(args['Key'])})
    def head_object(self,**args):return self.client.head_object(**{**args,'Key':self.key(args['Key'])})
    def download_file(self,bucket,key,target):return self.client.download_file(bucket,self.key(key),target)
    def put_object(self,**args):
        original=args['Key'];mapped=self.key(original)
        if original.startswith('quality/'):
            args.setdefault('IfNoneMatch','*')
        require(args['Bucket']==self.config.bucket and mapped.startswith(self.namespace),'Candidate write outside its namespace')
        if original!=POINTER and not original.startswith('quality/'):
            require(args.get('IfNoneMatch')=='*' and 'IfMatch' not in args,'Candidate artifacts must be immutable')
        return self.client.put_object(**{**args,'Key':mapped})


def immutable_bytes(client,config,key,content):
    digest=hashlib.sha256(content).hexdigest()
    try:client.put_object(Bucket=config.bucket,Key=key,Body=content,IfNoneMatch='*',Metadata={'sha256':digest})
    except ClientError as error:
        if error.response.get('ResponseMetadata',{}).get('HTTPStatusCode')!=412:raise
    require(hashlib.sha256(body(client,config,key)).hexdigest()==digest,'Immutable object differs from approved bytes')


def verify_candidate(config,client,secret,key_version,acceptance,workspace):
    require(isinstance(acceptance,dict) and acceptance.get('contract')==CONTRACT and acceptance.get('status')=='VERIFIED_CANDIDATE','Invalid candidate acceptance')
    require(acceptance.get('storage')==storage(config) and acceptance.get('operation_version')==operation_version(),'Candidate storage/operation version mismatch')
    context,keys=preflight(config,client,secret,key_version)
    pointer=acceptance['pointer'];virtual=CandidateStore(client,config,acceptance['namespace'])
    require(get_json(virtual,config.bucket,POINTER)==(pointer,acceptance['candidate_etag']),'Candidate pointer changed')
    require(pointer['dataset_version']==context['version'] and acceptance['processing_code_version']==context['processing']['code_version'],'Candidate processing fingerprint mismatch')
    manifest=read_silver_manifest(virtual,config,pointer['manifest_key'],key_version,key_binding(secret),pointer['manifest_sha256'],keys)
    require(manifest['processing']==context['processing'] and manifest['input']==context['bronze'],'Candidate lineage mismatch')
    target=private_workspace(workspace)/('verify-'+uuid4().hex);target.mkdir()
    with duckdb.connect(config={'threads':1,'memory_limit':'768MB','temp_directory':str(target/'spill')}) as db:
        for prefix,m,reader in [('b_',context['source'],client),('s_',manifest,virtual)]:
            for name,table in m['tables'].items():
                content=body(reader,config,table['parquet_key'])
                require(hashlib.sha256(content).hexdigest()==table['parquet_sha256'] and len(content)==table['parquet_bytes'],'Parquet checksum/size mismatch')
                path=target/(prefix+name+'.parquet');path.write_bytes(content)
                db.read_parquet(str(path)).create_view(prefix+name)
                require(db.execute('SELECT count(*) FROM '+prefix+name).fetchone()[0]==context['source']['tables'][name]['rows'],'Row reconciliation mismatch')
        schema=validate_silver(db,load_contract(ROOT/'config/silver_schema_contract.json'),sources=context['source']['tables'],secret=secret)
        require(db.execute('SELECT sum(sum_click) FROM s_studentVle').fetchone()[0]==context['source']['tables']['studentVle']['sum_click'],'Click reconciliation mismatch')
    keys.assert_unchanged()
    require(get_json(client,config.bucket,'published/bronze.json')==(context['bronze'],context['bronze_etag']),'Bronze changed during verification')
    return manifest,{'rows':sum(t['rows'] for t in manifest['tables'].values()),'schema':schema,'metric_count':len(manifest['quality']['rules']),
                     'verification_scope':'fresh Parquet checksum/readback/schema/row-HMAC; full metric computation at build, registry/GX commit verified on read'}


def build_candidate(config,client,secret,key_version,workspace,namespace=None,threads=1,sample_interval=0.1):
    workspace=private_workspace(workspace);context,keys=preflight(config,client,secret,key_version)
    namespace=namespace or 'candidates/silver/'+uuid4().hex+'/'
    virtual=CandidateStore(client,config,namespace)
    manifest_key=f'manifests/dataset_version={context["version"]}/silver.json'
    # Reuse an immutable canonical snapshot of this processing identity, if one exists.
    stored,_=get_json(client,config.bucket,manifest_key)
    if stored is not None:
        require(stored['processing']==context['processing'],'Canonical snapshot processing differs')
        read_silver_manifest(client,config,manifest_key,key_version,key_binding(secret),fingerprint(stored),keys)
        for t in stored['tables'].values():
            content=body(client,config,t['parquet_key'])
            require(hashlib.sha256(content).hexdigest()==t['parquet_sha256'],'Canonical Parquet checksum mismatch')
            immutable_bytes(virtual,config,t['parquet_key'],content)
        immutable_bytes(virtual,config,manifest_key,body(client,config,manifest_key))
    run=workspace/('candidate-'+uuid4().hex);run.mkdir()
    report=run_silver(config,virtual,secret,key_version,run/'cache',run/'reports',threads=threads,sample_interval=sample_interval)
    pointer,etag=get_json(virtual,config.bucket,POINTER)
    acceptance={'contract':CONTRACT,'status':'VERIFIED_CANDIDATE','namespace':namespace,'storage':storage(config),
        'pointer':pointer,'candidate_etag':etag,'expected_previous':context['previous'],'expected_etag':context['previous_etag'],
        'processing_code_version':context['processing']['code_version'],'operation_version':operation_version(),
        'build_mode':'reused_verified_canonical' if stored else report['status'],'performance':report['performance']}
    _,verified=verify_candidate(config,client,secret,key_version,acceptance,workspace)
    acceptance['verification']=verified
    require(get_json(client,config.bucket,POINTER)==(context['previous'],context['previous_etag']),'Production pointer changed; candidate not approved')
    return acceptance


def propose_publication(config,client,secret,key_version,acceptance,workspace):
    verify_candidate(config,client,secret,key_version,acceptance,workspace)
    require(get_json(client,config.bucket,POINTER)==(acceptance['expected_previous'],acceptance['expected_etag']),'Production observation is stale; no approval proposed')
    return {'contract':CONTRACT,'action':'publish','status':'PROPOSED_NOT_AUTHORIZED','storage':storage(config),
        'acceptance_sha256':fingerprint(acceptance),'desired':acceptance['pointer'],
        'previous':acceptance['expected_previous'],'expected_etag':acceptance['expected_etag'],'operation_version':operation_version()}


def check_approval(config,approval,action,approved):
    require(approved is True,'Explicit operator approval is required')
    require(isinstance(approval,dict) and approval.get('contract')==CONTRACT and approval.get('status')=='PROPOSED_NOT_AUTHORIZED' and approval.get('action')==action,'Wrong approval action/contract/status')
    require(approval.get('storage')==storage(config) and approval.get('operation_version')==operation_version(),'Approval storage/operation version mismatch')


def publish(config,client,secret,key_version,acceptance,approval,workspace,*,approved=False,journal=lambda r:None):
    check_approval(config,approval,'publish',approved)
    require(approval.get('acceptance_sha256')==fingerprint(acceptance) and approval.get('desired')==acceptance.get('pointer'),'Acceptance/approval mismatch')
    require((approval.get('previous'),approval.get('expected_etag'))==(acceptance.get('expected_previous'),acceptance.get('expected_etag')),'Approval changed the accepted production observation')
    manifest,verified=verify_candidate(config,client,secret,key_version,acceptance,workspace)
    return transition(config,client,secret,key_version,manifest,approval,acceptance['namespace'],verified,journal)


def transition(config,client,secret,key_version,manifest,approval,namespace,verified,journal):
    previous,etag=get_json(client,config.bucket,POINTER)
    require((previous,etag)==(approval['previous'],approval['expected_etag']),'Stale approved production ETag/pointer')
    require(approval['desired']=={**{n:manifest[n] for n in ('source_version','dataset_version')},'manifest_key':f'manifests/dataset_version={manifest["dataset_version"]}/silver.json','manifest_sha256':fingerprint(manifest)},'Approved manifest identity mismatch')
    keys=KeyRegistry(config.key_registry_path or default_registry_path())
    if previous:
        verify_historical_snapshot(config,client,previous['manifest_key'],previous['manifest_sha256'],secret=secret,key_version=key_version)
    if namespace:
        virtual=CandidateStore(client,config,namespace)
        for t in manifest['tables'].values():
            content=body(virtual,config,t['parquet_key'])
            require(hashlib.sha256(content).hexdigest()==t['parquet_sha256'],'Candidate changed before promotion')
            immutable_bytes(client,config,t['parquet_key'],content)
        content=body(virtual,config,approval['desired']['manifest_key'])
        require(hashlib.sha256(content).hexdigest()==approval['desired']['manifest_sha256'],'Candidate manifest changed before promotion')
        immutable_bytes(client,config,approval['desired']['manifest_key'],content)
    canonical_manifest=read_silver_manifest(client,config,approval['desired']['manifest_key'],key_version,key_binding(secret),approval['desired']['manifest_sha256'],keys,check_quality=namespace is not None)
    require(canonical_manifest==manifest,'Promoted manifest differs')
    receipt={'contract':CONTRACT,'action':approval['action'],'status':'INTENT_VERIFIED_NOT_YET_WRITTEN','storage':storage(config),
        'previous':previous,'previous_etag':etag,'desired':approval['desired'],'new_etag':None,'operation_version':operation_version()}
    journal(receipt)
    require(operation_version()==approval['operation_version'],'Operation code changed during verification')
    reference=keys.reference(key_version,key_binding(secret),active=namespace is not None)
    if namespace is not None:
        require(get_json(client,config.bucket,'published/bronze.json')[0]==manifest['input'],'Bronze pointer changed before publication')
        require(build_processing(ROOT,manifest['input'],config,key_version,key_binding(secret),reference)[0]==manifest['processing'],'Processing changed before publication')
    keys.assert_unchanged()
    # The shared CAS handles stale ETag, unsupported servers and ambiguous network outcomes.
    publish_pointer(client,config.bucket,POINTER,manifest,approval['desired']['manifest_key'],previous,etag,
        validate_manifest=lambda m:read_silver_manifest(client,config,approval['desired']['manifest_key'],key_version,key_binding(secret),fingerprint(m),keys,check_quality=namespace is not None))
    observed,new_etag=get_json(client,config.bucket,POINTER)
    require(observed==approval['desired'],'Post-CAS pointer mismatch; no automatic rollback')
    receipt.update(status='CAS_CONFIRMED_POSTCHECK_PENDING',new_etag=new_etag);journal(receipt)
    verify_historical_snapshot(config,client,approval['desired']['manifest_key'],approval['desired']['manifest_sha256'],secret=secret,key_version=key_version)
    keys.assert_unchanged()
    require(get_json(client,config.bucket,POINTER)==(observed,new_etag),'Pointer changed during post-check; stop')
    receipt.update(status='VERIFIED',verification=verified,rollback_approved=False);journal(receipt)
    return receipt


def propose_rollback(config,client,receipt):
    require(receipt.get('contract')==CONTRACT and receipt.get('action')=='publish' and receipt.get('status')=='VERIFIED' and receipt.get('storage')==storage(config),'Invalid publication receipt')
    require(receipt.get('previous') is not None,'No previous snapshot; deleting the first pointer is outside this rollback contract')
    require(get_json(client,config.bucket,POINTER)==(receipt['desired'],receipt['new_etag']),'Publication receipt no longer matches production')
    return {'contract':CONTRACT,'action':'rollback','status':'PROPOSED_NOT_AUTHORIZED','storage':storage(config),
        'publication_receipt_sha256':fingerprint(receipt),'desired':receipt['previous'],'previous':receipt['desired'],
        'expected_etag':receipt['new_etag'],'operation_version':operation_version()}


def rollback(config,client,secret,key_version,receipt,approval,*,approved=False,journal=lambda r:None):
    check_approval(config,approval,'rollback',approved)
    require(approval.get('publication_receipt_sha256')==fingerprint(receipt) and approval.get('desired')==receipt.get('previous') and approval.get('previous')==receipt.get('desired') and approval.get('expected_etag')==receipt.get('new_etag'),'Rollback receipt/approval mismatch')
    require(receipt.get('status')=='VERIFIED' and receipt.get('action')=='publish','Rollback requires a verified publication receipt')
    target=approval['desired'];require(isinstance(target,dict),'Rollback target missing')
    verified=verify_historical_snapshot(config,client,target['manifest_key'],target['manifest_sha256'],secret=secret,key_version=key_version)
    keys=KeyRegistry(config.key_registry_path or default_registry_path())
    manifest=read_silver_manifest(client,config,target['manifest_key'],key_version,key_binding(secret),target['manifest_sha256'],keys,check_quality=False)
    return transition(config,client,secret,key_version,manifest,approval,None,verified,journal)
