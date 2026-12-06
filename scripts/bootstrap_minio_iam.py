"""Explicit MinIO IAM bootstrap; no runtime credential fallback or data publication."""
import argparse
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from src.load.minio_admin import (administrator_required,admin_config,admin_client,prepare,apply,
                                 disable_created_identities,write_new_private,runtime_configuration)
from src.load.iam import parent_policy,CONTRACT


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['export-policies','prepare','apply','runtime-config','rollback'])
    p.add_argument('--admin-env',type=Path);p.add_argument('--admin-directory',type=Path)
    p.add_argument('--runtime-directory',type=Path)
    p.add_argument('--public-env',type=Path,help='Read only whitelisted HMAC/raw-path settings; never copy root values to runtime')
    p.add_argument('--plan',type=Path);p.add_argument('--plan-sha256')
    p.add_argument('--approve',action='store_true');p.add_argument('--bucket',default='oulad')
    p.add_argument('--output',type=Path)
    args=p.parse_args()
    if args.action=='export-policies':
        import re
        if not re.fullmatch('[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]',args.bucket):p.error('Invalid policy example bucket')
        if not args.output:p.error('--output required')
        config=SimpleNamespace(bucket=args.bucket,prefixes={'bronze':'bronze','silver':'silver','gold':'gold'})
        example={'contract':CONTRACT,'example_only':True,'cas_enforcement':'application, not IAM','policies':{r:parent_policy(config,r) for r in ('build','publish','verify')}}
        with args.output.open('x',encoding='utf-8') as stream:json.dump(example,stream,indent=2)
        print('Non-secret policy example exported; no IAM request');return
    administrator_required()
    if not args.approve:p.error('Explicit --approve required before privileged prepare/apply/rollback')
    if not args.admin_env or not args.admin_directory:p.error('Explicit external --admin-env and --admin-directory required')
    config=admin_config(args.admin_env)
    if args.action=='prepare':
        if not args.runtime_directory:p.error('--runtime-directory required')
        prepare(config,args.admin_directory,args.runtime_directory)
        print('Private identity plan prepared; no IAM principal or data changed');return
    if not args.plan or not args.plan_sha256:p.error('Hash-pinned private plan required')
    content=args.plan.read_bytes()
    if hashlib.sha256(content).hexdigest()!=args.plan_sha256:raise ValueError('Private IAM plan hash mismatch')
    plan=json.loads(content)
    if args.action=='runtime-config':
        if not args.runtime_directory or not args.public_env:p.error('--runtime-directory and --public-env required')
        from dotenv import dotenv_values
        values=dotenv_values(args.public_env,interpolate=False)
        write_new_private(args.runtime_directory,'runtime.env',runtime_configuration(config,plan,values),'Runtime')
        print('External runtime configuration created; no root credentials or IAM/data change');return
    admin=admin_client(config)
    result=apply(config,admin,plan) if args.action=='apply' else disable_created_identities(config,admin,plan)
    write_new_private(args.admin_directory,args.action+'-result.json',json.dumps(result,sort_keys=True).encode(),'Admin')
    print(json.dumps(result))


if __name__=='__main__':
    try:main()
    except Exception as error:
        print(json.dumps({'status':'STOPPED','error_type':type(error).__name__,'automatic_fallback_or_retry':False}))
        raise SystemExit(1) from None
