"""Explicit administrative bootstrap, separate from every runtime credential path."""
import json
import os
import secrets
import subprocess
import hashlib
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import dotenv_values
from src.load.storage import ROOT,StorageConfig
from src.load.iam import parent_policy,CONTRACT


def canonical(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')
def fingerprint(value):return hashlib.sha256(canonical(value)).hexdigest()


def admin_error_code(error):
    """Decode SDK 7.2.20 errors without logging response bodies or accepting auth failures as absence."""
    code=getattr(error,'code',None)
    if isinstance(code,str):return code
    if type(error).__module__!='minio.error' or type(error).__name__!='MinioAdminException':return None
    status=getattr(error,'_code',None);body=getattr(error,'_body',None)
    if status not in ('404',404) or not isinstance(body,str) or len(body)>65536:return None
    try:value=json.loads(body)
    except (ValueError,TypeError):return None
    if not isinstance(value,dict):return None
    code=value.get('Code')
    if code in ('XMinioAdminNoSuchUser','NoSuchUser','XMinioAdminNoSuchPolicy','NoSuchPolicy'):return code
    return None


def administrator_required():
    if os.name!='nt':raise ValueError('Windows administrative bootstrap requires a reviewed platform adapter')
    import ctypes
    if not ctypes.windll.shell32.IsUserAnAdmin():raise PermissionError('Administrator approval/session required')


def reserve(directory,name,kind):
    administrator_required();directory=Path(directory).resolve()
    if directory.is_relative_to(ROOT.resolve()):raise ValueError('Private configuration must be outside repository')
    helper=ROOT/'scripts/New-PrivateMinioConfig.ps1'
    result=subprocess.run(['powershell.exe','-NoProfile','-File',str(helper),'-Kind',kind,'-Directory',str(directory),'-File',name],capture_output=True)
    if result.returncode:raise PermissionError('New private file reservation/ACL verification failed')
    return directory/name


def write_new_private(directory,name,content,kind):
    path=reserve(directory,name,kind)
    with path.open('r+b') as f:
        if f.read(1):raise ValueError('Reserved file is not empty')
        f.write(content);f.flush();os.fsync(f.fileno())
    return path


def admin_config(path):
    administrator_required();path=Path(path).resolve()
    if path.is_relative_to(ROOT.resolve()) or not path.is_file():raise ValueError('Explicit administrator configuration outside repository required')
    script=("$ErrorActionPreference='Stop';$a=[IO.File]::GetAccessControl('"+str(path).replace("'","''")+"');"
        "$r=@($a.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier]));"
        "if(!$a.AreAccessRulesProtected -or $a.GetOwner([Security.Principal.SecurityIdentifier]).Value -ne 'S-1-5-32-544' -or $r.Count -ne 2 -or @($r|Where-Object {$_.IdentityReference.Value -notin @('S-1-5-32-544','S-1-5-18') -or $_.AccessControlType -ne 'Allow'}).Count){exit 1}")
    result=subprocess.run(['powershell.exe','-NoProfile','-Command',script],capture_output=True)
    if result.returncode:raise PermissionError('Administrative configuration must be Administrators/SYSTEM only')
    values=dotenv_values(path,interpolate=False)
    user,password=values.get('MINIO_ROOT_USER'),values.get('MINIO_ROOT_PASSWORD')
    if not user or not password:raise ValueError('Explicit administrator credentials missing')
    endpoint=(values.get('S3_ENDPOINT') or '').rstrip('/');url=urlsplit(endpoint)
    if url.scheme not in ('http','https') or not url.hostname or url.username or url.password or url.path or url.query or url.fragment:raise ValueError('Invalid administrative endpoint')
    prefixes={n:values.get('S3_'+n.upper()+'_PREFIX',n) for n in ('bronze','silver','gold')}
    return StorageConfig(endpoint,values.get('S3_REGION') or 'us-east-1',values.get('S3_BUCKET') or 'oulad',prefixes,user,password)


def admin_client(config):
    # Optional admin environment only. Never install this SDK into Silver's environment.
    from minio.minioadmin import MinioAdmin
    from minio.credentials import StaticProvider
    from urllib3 import PoolManager,Retry,Timeout
    url=urlsplit(config.endpoint)
    return MinioAdmin(endpoint=url.netloc,credentials=StaticProvider(config.access_key,config.secret_key),region=config.region,
        secure=url.scheme=='https',http_client=PoolManager(timeout=Timeout(connect=5,read=20),retries=Retry(total=0)))


def prepare(config,admin_directory,runtime_directory):
    """Persist secrets privately before any IAM request; no identities created here."""
    identities={}
    for role in ('build','publish','verify'):
        access='ou'+secrets.token_hex(9);secret=secrets.token_urlsafe(30)
        policy=parent_policy(config,role);policy_name='oulad-'+role+'-'+fingerprint(policy)[:12]
        content=('S3_IDENTITY_ROLE='+role+'\nS3_ACCESS_KEY='+access+'\nS3_SECRET_KEY='+secret+'\n').encode()
        path=write_new_private(runtime_directory,role+'.env',content,'Runtime')
        identities[role]={'access_key':access,'policy_name':policy_name,'policy':policy,'credential_file':str(path),'credential_sha256':hashlib.sha256(content).hexdigest(),'state':'PLANNED'}
    plan={'contract':CONTRACT,'endpoint':config.endpoint,'bucket':config.bucket,'prefixes':config.prefixes,'identities':identities,
          'root_credentials_rotated':False,'production_transition_authorized':False}
    write_new_private(admin_directory,'iam-plan.private.json',canonical(plan),'Admin')
    return plan


def apply(config,admin,plan):
    """Create new dedicated users only. Unknown/existing users are never overwritten."""
    if plan.get('contract')!=CONTRACT or plan.get('endpoint')!=config.endpoint or plan.get('bucket')!=config.bucket or plan.get('prefixes')!=config.prefixes:raise ValueError('IAM plan/config mismatch')
    if set(plan.get('identities',{}))!={'build','publish','verify'}:raise ValueError('IAM plan must contain exactly three runtime roles')
    for role,item in plan['identities'].items():
        expected=parent_policy(config,role)
        if item['policy']!=expected or item['policy_name']!='oulad-'+role+'-'+fingerprint(expected)[:12]:raise ValueError('IAM policy differs from reviewed contract')
        # Any existing principal is a stop, including an ambiguous previous attempt.
        try:admin.user_info(item['access_key'])
        except Exception as error:
            if admin_error_code(error) not in ('XMinioAdminNoSuchUser','NoSuchUser'):raise
        else:raise ValueError('Identity already exists; explicit reconciliation required, no rotation')
        try:existing=json.loads(admin.policy_info(item['policy_name']))
        except Exception as error:
            if admin_error_code(error) not in ('XMinioAdminNoSuchPolicy','NoSuchPolicy'):raise
            admin.policy_add(item['policy_name'],policy=expected)
        else:
            # SDK returns the JSON document itself; never overwrite a policy.
            if existing!=expected:raise ValueError('Named policy already differs; no overwrite')
        values=dotenv_values(item['credential_file'],interpolate=False)
        if hashlib.sha256(Path(item['credential_file']).read_bytes()).hexdigest()!=item['credential_sha256']:raise ValueError('Private identity file changed')
        if values.get('S3_ACCESS_KEY')!=item['access_key'] or values.get('S3_IDENTITY_ROLE')!=role:raise ValueError('Private identity binding mismatch')
        admin.user_add(item['access_key'],values['S3_SECRET_KEY'])
        admin.policy_set(item['policy_name'],user=item['access_key'])
        info=json.loads(admin.user_info(item['access_key']))
        if info.get('policyName')!=item['policy_name'] or info.get('status')!='enabled' or info.get('memberOf'):raise ValueError('Created identity policy/status/groups differ')
    return {'status':'IDENTITIES_CREATED_PENDING_LIVE_VERIFICATION','roles':sorted(plan['identities']),
            'root_credentials_rotated':False,'production_object_writes':False}


def disable_created_identities(config,admin,plan):
    """Explicit IAM rollback only; never rollback data or re-enable root fallback."""
    if plan.get('contract')!=CONTRACT or plan.get('endpoint')!=config.endpoint or plan.get('bucket')!=config.bucket:raise ValueError('Rollback IAM plan mismatch')
    owned=[]
    for item in plan['identities'].values():
        try:info=json.loads(admin.user_info(item['access_key']))
        except Exception as error:
            if admin_error_code(error) in ('XMinioAdminNoSuchUser','NoSuchUser'):continue
            raise
        if info.get('policyName') not in (None,'',item['policy_name']) or info.get('memberOf'):raise ValueError('Identity changed since plan; no automatic rollback')
        owned.append(item['access_key'])
    for access in owned:admin.user_disable(access)
    return {'status':'PLANNED_IDENTITIES_DISABLED','production_pointer_changed':False,'root_fallback_enabled':False}


def runtime_configuration(config,plan,public_values):
    """No administrative credential is copied into the runtime configuration."""
    if plan.get('contract')!=CONTRACT or set(plan.get('identities',{}))!={'build','publish','verify'}:raise ValueError('Invalid IAM plan')
    values={k:public_values[k] for k in ('OULAD_RAW_DIR','HMAC_KEY_FILE','HMAC_KEY_VERSION','HMAC_KEY_REGISTRY_FILE') if public_values.get(k)}
    values.update(S3_ENDPOINT=config.endpoint,S3_REGION=config.region,S3_BUCKET=config.bucket)
    values.update({'S3_'+k.upper()+'_PREFIX':v for k,v in config.prefixes.items()})
    for role,item in plan['identities'].items():
        values['S3_'+role.upper()+'_CREDENTIALS_FILE']=Path(item['credential_file']).as_posix()
        values['S3_'+role.upper()+'_ACCESS_KEY_SHA256']=hashlib.sha256(item['access_key'].encode('utf-8')).hexdigest()
    values['S3_FORBIDDEN_ADMIN_ACCESS_KEY_SHA256']=hashlib.sha256(config.access_key.encode('utf-8')).hexdigest()
    content='\n'.join(k+'='+json.dumps(v,ensure_ascii=False) for k,v in sorted(values.items()))+'\n'
    if config.secret_key in content:raise ValueError('Administrative secret rejected from public configuration')
    return content.encode('utf-8')
