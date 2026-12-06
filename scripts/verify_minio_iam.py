"""Live IAM smoke checks; only this command's isolated test objects may be changed."""
import argparse
import json
from pathlib import Path
from src.load.credentials import runtime_env_path,runtime_values
from src.load.storage import load_config,create_client,ROOT
from src.load.iam_validation import check_live,begin_expiry_probe,finish_expiry_probe


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--env',type=Path,default=runtime_env_path());p.add_argument('--output',type=Path,required=True)
    p.add_argument('--check-sts-expiry',action='store_true',help='Real non-root STS expiry check; minimum 15 minutes, no forced clock changes')
    args=p.parse_args()
    if args.output.exists():raise ValueError('Output must be a new evidence file')
    configs={r:load_config(args.env,role=r) for r in ('build','publish','verify')}
    probe=begin_expiry_probe(configs['verify']) if args.check_sts_expiry else None
    try:
        result=check_live(configs)
        from src.transform.silver import verify_published_silver
        from src.transform.pseudonymize import load_key
        values=runtime_values(args.env);key=load_key(values['HMAC_KEY_FILE'],values['HMAC_KEY_VERSION'],ROOT)
        client=create_client(configs['verify'],max_attempts=1)
        try:result['production_verification']=verify_published_silver(configs['verify'],client,key,values['HMAC_KEY_VERSION'])
        finally:client.close()
        if probe:
            result['expiry']=finish_expiry_probe(configs['verify'],*probe,progress=lambda:print('Waiting for real read-only STS expiry; no production writes...',flush=True))
            probe=None
        else:result['expiry']={'status':'NOT_TESTED','local_expiry_unit_tests_are_not_server_expiry_evidence':True}
        with args.output.open('x',encoding='utf-8') as f:json.dump(result,f,indent=2)
        print(json.dumps({'status':result['status'],'real_iam_checks':len(result['checks']),'expiry':result['expiry']['status'],'production_publication':False}))
    finally:
        if probe:probe[0].close()


if __name__=='__main__':
    try:main()
    except Exception as error:
        print(json.dumps({'status':'STOPPED','error_type':type(error).__name__,'root_fallback':False}))
        raise SystemExit(1) from None
