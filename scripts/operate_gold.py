"""Explicit Gold candidate/publish/verify operations. No Bronze/Silver writes."""
import argparse,json
from pathlib import Path
from src.gold.storage import load_gold
from src.gold.publication import make_bundle,put_once,verify_remote,publish,rollback,operation_version,POINTER,CONTRACT,get_json,validate_manifest

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=('candidate','publish','verify','rollback'));p.add_argument('--runtime-config',required=True,type=Path);p.add_argument('--workspace',required=True,type=Path);p.add_argument('--candidate',type=Path);p.add_argument('--producer-code',type=Path);p.add_argument('--expected-acceptance-sha256');p.add_argument('--namespace');p.add_argument('--approval',type=Path);p.add_argument('--approve',action='store_true');p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    if a.output.exists():raise ValueError('Operation output already exists; use checkpoint reconciliation')
    if a.action=='verify':
        cfg,client=load_gold(a.runtime_config,'verify')
        try:
            pointer,etag=get_json(client,cfg.bucket,POINTER)
            if pointer is None:raise ValueError('Gold is not published')
            result=verify_remote(client,cfg.bucket,pointer,a.workspace/'verify');result.update(pointer=pointer,etag=etag)
        finally:client.close()
    elif a.action=='rollback':
        if not a.approve or not a.approval:raise ValueError('Separate explicit rollback approval required')
        approval=json.loads(a.approval.read_text(encoding='utf-8'));cfg,pub=load_gold(a.runtime_config,'publish');_,v=load_gold(a.runtime_config,'verify')
        try:result=rollback(cfg,pub,v,a.workspace,approval,approved=True)
        finally:pub.close();v.close()
    else:
        if not a.candidate or not a.producer_code or not a.expected_acceptance_sha256:raise ValueError('Explicit candidate/producer/acceptance hash required')
        bundle=make_bundle(a.candidate,a.expected_acceptance_sha256,a.producer_code,a.workspace/'bundle')
        if a.action=='candidate':
            import re
            if not a.namespace or not re.fullmatch('candidates/gold/[0-9a-f]{32}/',a.namespace):raise ValueError('Explicit isolated Gold candidate namespace required')
            cfg,b=load_gold(a.runtime_config,'build');_,v=load_gold(a.runtime_config,'verify')
            try:
                for key,path in bundle['files'].items():put_once(b,cfg.bucket,a.namespace+key,path)
                result=verify_remote(v,cfg.bucket,bundle['pointer'],a.workspace/'verify-candidate',a.namespace);result.update(namespace=a.namespace,pointer=bundle['pointer'])
            finally:b.close();v.close()
        else:
            if not a.approve or not a.approval:raise ValueError('Gold explicit publication approval required')
            approval=json.loads(a.approval.read_text(encoding='utf-8'))
            if approval.get('contract')!=CONTRACT or approval.get('action')!='publish' or approval.get('desired')!=bundle['pointer'] or approval.get('acceptance_sha256')!=a.expected_acceptance_sha256 or approval.get('operation_version')!=operation_version():raise ValueError('Gold approval/candidate differs')
            cfg,pub=load_gold(a.runtime_config,'publish');_,v=load_gold(a.runtime_config,'verify')
            try:result=publish(bundle,cfg,pub,v,a.workspace,approved=True,expected_previous=approval['previous'],expected_etag=approval['expected_etag'])
            finally:pub.close();v.close()
    a.output.write_text(json.dumps(result,indent=2),encoding='utf-8');print(json.dumps(result,indent=2))
if __name__=='__main__':
    try:main()
    except Exception as e:print(json.dumps({'status':'FAIL_STOP','error_type':type(e).__name__,'action':'Preserve journal/ETags; no automatic retry, rollback or credential fallback'}));raise SystemExit(1) from None
