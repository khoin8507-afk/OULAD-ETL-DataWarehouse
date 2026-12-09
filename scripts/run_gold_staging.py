"""G4.2: local four-table staging only; no MinIO writes or publication."""
from src.gold.orchestration_input import source_client
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import duckdb
from src.gold.acceptance import processing_identity,recorded_run,seal_acceptance,COMPLETE_PARENTS
from src.load.storage import load_config,create_client,ROOT
from src.gold.sources import TABLES,GoldSourceError,verify_manifest,get_bytes,download_verified,table_stats

def check_workspace(path):
    path=Path(path).resolve()
    if path.is_relative_to(ROOT.resolve()) or path.exists():raise GoldSourceError('Use a new private workspace outside repository')
    # Only inspect ACLs; never grant privileges from application code.
    if os.name=='nt':
        import base64
        script=("$ErrorActionPreference='Stop';$p='"+str(path.parent).replace("'","''")+"';$target='"+str(path).replace("'","''")+"';"
          "$sid=[Security.Principal.WindowsIdentity]::GetCurrent().User;$a=[IO.Directory]::GetAccessControl($p);"
          "$r=@($a.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier]));"
          "if((Get-Item -Force -LiteralPath $p).Attributes -band [IO.FileAttributes]::ReparsePoint){exit 1};"
          "if($a.GetOwner([Security.Principal.SecurityIdentifier]) -ne $sid -or !$r.Count -or @($r|Where-Object {$_.IdentityReference -ne $sid -or $_.AccessControlType -ne 'Allow'}).Count){exit 1};"
          "if(Test-Path -LiteralPath $target){exit 1};"
          "$fresh=[Security.AccessControl.DirectorySecurity]::new();$fresh.SetOwner($sid);$fresh.SetGroup($a.GetGroup([Security.Principal.SecurityIdentifier]));$fresh.SetAccessRuleProtection($true,$false);"
          "$fresh.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new($sid,[Security.AccessControl.FileSystemRights]::FullControl,[Security.AccessControl.InheritanceFlags]'ContainerInherit,ObjectInherit',[Security.AccessControl.PropagationFlags]::None,[Security.AccessControl.AccessControlType]::Allow));"
          "[IO.Directory]::CreateDirectory($target,$fresh)>$null;"
          "$actual=[IO.Directory]::GetAccessControl($target);$rules=@($actual.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier]));"
          "if(!$actual.AreAccessRulesProtected -or $actual.GetOwner([Security.Principal.SecurityIdentifier]) -ne $sid -or $rules.Count -ne 1 -or $rules[0].IdentityReference -ne $sid -or $rules[0].AccessControlType -ne 'Allow' -or $rules[0].FileSystemRights -ne [Security.AccessControl.FileSystemRights]::FullControl){exit 1}")
        p=subprocess.run(['powershell.exe','-NoProfile','-EncodedCommand',base64.b64encode(script.encode('utf-16le')).decode()],capture_output=True)
        if p.returncode:raise GoldSourceError('Workspace requires private parent and newly created PC-only directory; existing ACL unchanged')
        if not path.is_dir() or path.is_symlink():raise GoldSourceError('New private workspace was not created')
    elif path.parent.stat().st_uid!=os.getuid() or path.parent.stat().st_mode&0o077:raise GoldSourceError('Workspace parent must be private')
    if os.name!='nt':path.mkdir()
    return path

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--env',type=Path,required=True);p.add_argument('--workspace',type=Path,required=True);p.add_argument('--expected-dataset',required=True);p.add_argument('--expected-manifest-sha256',required=True);p.add_argument('--candidate-source',type=Path);p.add_argument('--candidate-source-sha256');a=p.parse_args()
    with recorded_run(a.workspace,check_workspace) as (work,report):
        client=None
        try:
            processing=processing_identity()
            report['phase']='configuration'
            if sys.prefix==sys.base_prefix or Path(sys.prefix).resolve()==(ROOT/'.venv').resolve():raise GoldSourceError('Run using dedicated Gold venv, never Silver venv')
            start=time.monotonic();cache=work/'silver';cache.mkdir();profiles=work/'profiles';profiles.mkdir()
            contract=json.loads((ROOT/'config/silver_schema_contract.json').read_text(encoding='utf-8'))
            if contract.get('contract_version')!='oulad-silver-schema-v2':raise GoldSourceError('Unsupported independent source schema version')
            config=load_config(a.env,role='verify');client=source_client(config,a.candidate_source,a.candidate_source_sha256);report.update({'status':'RUNNING','source_dataset':a.expected_dataset,'source_manifest_sha256':a.expected_manifest_sha256,'identity_role':'verify','minio_writes':0,'tables':{}})
            report['phase']='source_verification';pointer_bytes,etag=get_bytes(client,config.bucket,'published/silver.json')
            # Validate the approved pointer before following its manifest reference.
            pointer=json.loads(pointer_bytes)
            if pointer.get('dataset_version')!=a.expected_dataset or pointer.get('manifest_sha256')!=a.expected_manifest_sha256 or pointer.get('manifest_key')!=f'manifests/dataset_version={a.expected_dataset}/silver.json':raise GoldSourceError('Published input differs from explicitly approved snapshot')
            manifest_bytes,_=get_bytes(client,config.bucket,pointer['manifest_key'])
            manifest=verify_manifest(pointer_bytes,manifest_bytes,a.expected_dataset,a.expected_manifest_sha256,config.prefixes['silver'])
            for name in TABLES:
                entry=manifest['tables'][name];download=download_verified(client,config.bucket,entry,cache/(name+'.parquet'))
                with duckdb.connect(config={'threads':1,'memory_limit':'1GB'}) as db:
                    path=str(cache/(name+'.parquet')).replace("'","''");stats=table_stats(db,"read_parquet('"+path+"')",contract['tables'][name]['columns'])
                if stats['rows']!=entry['rows'] or stats['null_counts']!=entry['null_counts']:raise GoldSourceError('Source count/NULL differs from published manifest')
                report['tables'][name]={'download':download,'input':stats}
            env={k:v for k,v in os.environ.items() if k!='PYTHONPATH' and not k.startswith(('S3_','MINIO_','AWS_','HMAC_','OULAD_','DBT_'))}
            env.update(PYTHONDONTWRITEBYTECODE='1',DBT_SEND_ANONYMOUS_USAGE_STATS='false',OULAD_GOLD_SILVER_DIR=cache.as_posix(),OULAD_GOLD_DUCKDB_PATH=(work/'staging.duckdb').as_posix(),DBT_TARGET_PATH=(work/'target').as_posix())
            (profiles/'profiles.yml').write_bytes((ROOT/'dbt/profiles.yml.example').read_bytes())
            executable=Path(sys.executable).with_name('dbt.exe' if os.name=='nt' else 'dbt')
            for action in ('debug','build'):
                report['phase']='dbt_'+action
                args=[str(executable),'--log-path',str(work/'logs'),action,'--project-dir',str(ROOT/'dbt'),'--profiles-dir',str(profiles)]
                if action=='build':args+=['--select','+tag:gold_staging',*COMPLETE_PARENTS]
                with (work/('dbt-'+action+'.log')).open('xb') as log:
                    run=subprocess.run(args,cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
                if run.returncode:raise GoldSourceError('dbt '+action+' failed; inspect private workspace log')
                report['dbt_'+action]='PASS'
            results=json.loads((work/'target/run_results.json').read_text(encoding='utf-8'))['results']
            models=[v for v in results if v['unique_id'].startswith('model.')]
            if len(models)!=4 or any(v['status'] not in ('pass','success') for v in results):raise GoldSourceError('dbt staging/tests incomplete')
            with duckdb.connect(str(work/'staging.duckdb'),read_only=True,config={'threads':1}) as db:
                for name,model in TABLES.items():
                    stats=table_stats(db,'gold_staging."'+model+'"',contract['tables'][name]['columns'])
                    if stats!=report['tables'][name]['input']:raise GoldSourceError('Staging count/schema/NULL differs from source')
                    report['tables'][name]['output']=stats
                clicks=db.execute('select sum(sum_click) from gold_staging.stg_student_vle').fetchone()[0]
                if clicks!=manifest['tables']['studentVle'].get('sum_click'):raise GoldSourceError('Click sum differs from source manifest')
                report['sum_click']=int(clicks)
            for name in TABLES:
                if hashlib.sha256((cache/(name+'.parquet')).read_bytes()).hexdigest()!=manifest['tables'][name]['parquet_sha256']:raise GoldSourceError('Cached source changed during dbt run')
            current,current_etag=get_bytes(client,config.bucket,'published/silver.json')
            current_manifest,_=get_bytes(client,config.bucket,pointer['manifest_key'])
            if current!=pointer_bytes or current_etag!=etag or current_manifest!=manifest_bytes:raise GoldSourceError('Published source changed during run')
            report.update(status='PASS',model_count=4,dbt_tests_passed=sum(v['unique_id'].startswith('test.') for v in results),source_pointer_unchanged=True,elapsed_seconds=round(time.monotonic()-start,3))
            report['phase']='acceptance'
            accepted_sha256=seal_acceptance(work,'staging.duckdb','staging',report,processing,{'dataset_version':a.expected_dataset,'manifest_sha256':a.expected_manifest_sha256,'key_version':manifest['processing']['key_version'],'processing_code_version':manifest['processing']['code_version']},'target/run_results.json','target/manifest.json',parent=None)
            print(json.dumps({'gold_acceptance_sha256':accepted_sha256,'processing_fingerprint':processing['fingerprint']}))
            print(json.dumps({'status':report['status'],'rows':{n:t['output']['rows'] for n,t in report['tables'].items()},'sum_click':report['sum_click'],'models':4,'dbt_tests_passed':report['dbt_tests_passed'],'source_pointer_unchanged':True,'minio_writes':0},indent=2))
        finally:
            if client is not None:client.close()

if __name__=='__main__':
    try:main()
    except Exception as e:
        print(json.dumps({'status':'FAIL','error_type':type(e).__name__,'secret_values_printed':False}));raise SystemExit(1) from None
