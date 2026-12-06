"""Explicit key-registry administration. No command silently initializes lost history."""
import argparse
import json
from pathlib import Path

from src.load.storage import ROOT
from src.transform.pseudonymize import load_key,key_binding
from src.transform.key_registry import (
    KeyRegistry,KeyRegistryError,default_registry_path,backup_evidence,
    rotate_registry,backup_registry,restore_registry,read_json,
)


def external(path):
    path=Path(path).resolve()
    if path.is_relative_to(ROOT.resolve()):raise KeyRegistryError('Registry management paths must be outside repository')
    return path


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--registry-file',default=str(default_registry_path()))
    sub=p.add_subparsers(dest='command',required=True)
    sub.add_parser('audit')
    b=sub.add_parser('backup');b.add_argument('--destination',required=True)
    r=sub.add_parser('restore');r.add_argument('--backup',required=True);r.add_argument('--destination',required=True)
    r.add_argument('--trusted-checkpoint',required=True,help='Independently retained accepted semantic checkpoint; not taken from the backup being restored')
    t=sub.add_parser('rotate');t.add_argument('--from-version',required=True);t.add_argument('--to-version',required=True)
    t.add_argument('--new-key-file',required=True);t.add_argument('--backup',required=True);t.add_argument('--receipt',required=True)
    t.add_argument('--verification',required=True);t.add_argument('--verified-report-sha256',required=True)
    t.add_argument('--operator',required=True);t.add_argument('--approve-rotation',action='store_true')
    args=p.parse_args();path=external(args.registry_file)
    if args.command=='restore':
        registry=restore_registry(external(args.backup),external(args.destination),read_json(external(args.trusted_checkpoint)))
    elif args.command=='backup':
        receipt=backup_registry(path,external(args.destination));registry=KeyRegistry(path)
        print(json.dumps({'backup_receipt':str(receipt),'status':'PASS'}))
    elif args.command=='rotate':
        if not args.approve_rotation:raise KeyRegistryError('Explicit operator approval is required before rotation')
        secret=load_key(args.new_key_file,args.to_version,ROOT)
        proof=backup_evidence(external(args.backup),external(args.receipt),external(args.verification),
                              args.verified_report_sha256,args.to_version,key_binding(secret))
        registry=rotate_registry(path,args.from_version,args.to_version,secret,proof,operator=args.operator)
    else:registry=KeyRegistry(path)
    print(json.dumps({'status':'PASS','registry_id':registry.registry_id,'sequence':registry.sequence,
                      'versions':{k:v['status'] for k,v in registry.keys.items()},
                      'checkpoint':registry.trusted_checkpoint()}))


if __name__=='__main__':
    try:main()
    except Exception as error:
        print('Key registry operation failed ('+type(error).__name__+'); no secret values printed.')
        raise SystemExit(1)
