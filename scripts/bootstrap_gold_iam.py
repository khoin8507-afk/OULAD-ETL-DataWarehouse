"""Administrator control-plane only: create three NEW Gold users/policies, never modify Silver IAM."""
import argparse,hashlib,json,secrets
from pathlib import Path
from src.load.minio_admin import administrator_required,admin_config,admin_client,admin_error_code,write_new_private
from src.gold.storage import policy,CONTRACT,ROLES,canonical,fingerprint

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--admin-env',type=Path,required=True);p.add_argument('--admin-directory',type=Path,required=True);p.add_argument('--runtime-directory',type=Path,required=True);p.add_argument('--silver-version',required=True);p.add_argument('--approve',action='store_true');a=p.parse_args()
    administrator_required()
    if not a.approve:raise ValueError('Explicit approval required')
    cfg=admin_config(a.admin_env);admin=admin_client(cfg)
    identities={};public={'contract':CONTRACT,'endpoint':cfg.endpoint,'region':cfg.region,'bucket':cfg.bucket,'silver_version':a.silver_version,'credentials':{},'forbidden_admin_sha256':hashlib.sha256(cfg.access_key.encode()).hexdigest()}
    # Create all private files/plan before the first IAM mutation. Existing paths stop.
    for role in ROLES:
        access='og'+secrets.token_hex(12);secret=secrets.token_urlsafe(40);doc=policy(cfg.bucket,role,a.silver_version);name='oulad-gold-'+role+'-'+fingerprint(doc)[:16]
        raw=('GOLD_IDENTITY_ROLE=gold-'+role+'\nS3_ACCESS_KEY='+access+'\nS3_SECRET_KEY='+secret+'\n').encode()
        f=write_new_private(a.runtime_directory,'gold-'+role+'.env',raw,'Runtime')
        item={'access':access,'policy':doc,'policy_name':name,'credential_file':str(f),'credential_sha256':hashlib.sha256(raw).hexdigest()};identities[role]=item
        public['credentials'][role]={'file':str(f),'sha256':item['credential_sha256'],'access_key_sha256':hashlib.sha256(access.encode()).hexdigest()}
    private={'contract':CONTRACT,'endpoint':cfg.endpoint,'bucket':cfg.bucket,'silver_version':a.silver_version,'identities':identities,'root_rotation':False}
    write_new_private(a.admin_directory,'gold-iam-plan.private.json',canonical(private),'Admin')
    runtime=write_new_private(a.runtime_directory,'gold-runtime.private.json',canonical(public),'Runtime')
    # Reuse original bootstrap's explicit absent/error distinction; no retries or credential rotation.
    journal=[]
    for role,item in identities.items():
        try:admin.user_info(item['access'])
        except Exception as e:
            if admin_error_code(e) not in ('XMinioAdminNoSuchUser','NoSuchUser'):raise
        else:raise ValueError('Gold identity exists; reconcile partial state, no retry')
        try:existing=json.loads(admin.policy_info(item['policy_name']))
        except Exception as e:
            if admin_error_code(e) not in ('XMinioAdminNoSuchPolicy','NoSuchPolicy'):raise
            admin.policy_add(item['policy_name'],policy=item['policy'])
        else:
            if existing!=item['policy']:raise ValueError('Gold named policy differs; no overwrite')
        from dotenv import dotenv_values
        values=dotenv_values(item['credential_file'],interpolate=False)
        if hashlib.sha256(Path(item['credential_file']).read_bytes()).hexdigest()!=item['credential_sha256']:raise ValueError('Gold credential changed')
        admin.user_add(item['access'],values['S3_SECRET_KEY']);journal.append({'role':role,'event':'USER_CREATED'})
        write_new_private(a.admin_directory,'journal-'+role+'-created.private.json',canonical(journal),'Admin')
        admin.policy_set(item['policy_name'],user=item['access']);info=json.loads(admin.user_info(item['access']))
        if info.get('status')!='enabled' or info.get('policyName')!=item['policy_name'] or info.get('memberOf'):raise ValueError('Gold identity policy/status differs')
        write_new_private(a.admin_directory,'journal-'+role+'-bound.private.json',canonical({'role':role,'status':'BOUND','policy_sha256':fingerprint(item['policy'])}),'Admin')
    result={'status':'CREATED_PENDING_LIVE_IAM','roles':['gold-'+x for x in ROLES],'existing_identities_changed':False,'root_rotated':False,'runtime_config':str(runtime)}
    write_new_private(a.admin_directory,'gold-iam-result.private.json',canonical(result),'Admin');print(json.dumps(result))
if __name__=='__main__':
    try:main()
    except Exception as e:print(json.dumps({'status':'FAIL_STOP','error_type':type(e).__name__,'action':'Retain private IAM plan/journals; do not repeat bootstrap or rotate credentials'}));raise SystemExit(1) from None
