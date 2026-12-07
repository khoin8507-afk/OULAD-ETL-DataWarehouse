"""Verify an explicitly approved local Gold manifest; no build or publication."""
import argparse
import json
from pathlib import Path
from src.gold.acceptance import verify_acceptance
from src.load.storage import ROOT

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--workspace',required=True,type=Path)
    p.add_argument('--expected-gold-manifest-sha256',required=True)
    p.add_argument('--expected-dataset',required=True)
    p.add_argument('--expected-manifest-sha256',required=True)
    p.add_argument('--stage',required=True,choices=('staging','dimensions','facts','marts','kpis','warehouse'))
    p.add_argument('--processing-root',type=Path,default=ROOT,help='Exact approved producer source tree; required for a historical processing version')
    a=p.parse_args()
    m=verify_acceptance(a.workspace,a.expected_gold_manifest_sha256,a.expected_dataset,a.expected_manifest_sha256,a.stage,root=a.processing_root)
    print(json.dumps({'status':'PASS','stage':m['stage'],'database_sha256':m['artifact']['sha256'],'processing_fingerprint':m['processing']['fingerprint'],'tests_passed':m['validation']['tests_passed'],'writes':False}))

if __name__=='__main__':
    try:main()
    except Exception as e:print(json.dumps({'status':'FAIL','error_type':type(e).__name__,'secret_values_printed':False}));raise SystemExit(1) from None
