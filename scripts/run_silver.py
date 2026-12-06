"""Run only the seven-table Silver pipeline from published Bronze."""
import json
import argparse
import os
import sys

from dotenv import dotenv_values

from src.extract.bronze import local_writer_lock
from src.load.storage import ROOT, load_config, create_client
from src.load.credentials import runtime_env_path, runtime_values
from src.transform.pseudonymize import load_key, HmacInputError
from src.transform.silver import run_silver, scoped_client, verify_published_silver,verify_historical_snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env',default=runtime_env_path())
    parser.add_argument('--workspace',help='Private workspace required for candidate build')
    parser.add_argument('--namespace',help='Existing candidate namespace for rerun')
    parser.add_argument('--output',help='New candidate acceptance filename')
    parser.add_argument('--verify-published', action='store_true',
                        help='Read-only verify/reuse of the existing snapshot; never build or upload')
    parser.add_argument('--verify-snapshot',help='Explicit historical manifest object key; read-only')
    parser.add_argument('--manifest-sha256',help='Trusted checksum for the explicit historical manifest')
    parser.add_argument('--checksum-only',action='store_true',help='Do not read an HMAC key or claim HMAC verification')
    parser.add_argument('--historical-key-file',help='Optional historical key file, outside Git; never pass a key value')
    parser.add_argument('--historical-key-version')
    parser.add_argument('--threads',type=int,default=1,help='DuckDB worker threads; default 1')
    parser.add_argument('--sample-interval',type=float,default=0.1,help='Resource sampling seconds')
    args = parser.parse_args()
    values = runtime_values(args.env)
    if args.verify_snapshot:
        if args.verify_published or not args.manifest_sha256:
            parser.error('Historical verification requires manifest SHA-256 and cannot combine with --verify-published')
        if args.checksum_only and (args.historical_key_file or args.historical_key_version):
            parser.error('Checksum-only mode cannot claim a historical key')
        version=secret=None
        if not args.checksum_only:
            version=args.historical_key_version or values.get('HMAC_KEY_VERSION') or ''
            secret=load_key(args.historical_key_file or values.get('HMAC_KEY_FILE') or '',version,ROOT)
        config=load_config(args.env,role='verify');client=create_client(config,max_attempts=1)
        try:report=verify_historical_snapshot(config,client,args.verify_snapshot,args.manifest_sha256,secret=secret,key_version=version)
        finally:client.close()
        print(json.dumps(report,indent=2));return
    if args.checksum_only or args.manifest_sha256 or args.historical_key_file or args.historical_key_version:
        parser.error('Historical verification options require --verify-snapshot')
    version = values.get('HMAC_KEY_VERSION') or ''
    secret = load_key(values.get('HMAC_KEY_FILE') or '', version, ROOT)
    config = load_config(args.env,role='verify' if args.verify_published else 'build')
    if args.verify_published:
        client = create_client(config,max_attempts=1)
        try:
            report = verify_published_silver(config, client, secret, version)
        finally:
            client.close()
        print(json.dumps(report, indent=2))
        return
    if not args.workspace or not args.output:parser.error('Build requires --workspace and --output; production publication is a separate approved action')
    from scripts.operate_silver import main as operate
    arguments=['operate_silver','build','--env',str(args.env),'--workspace',args.workspace,'--output',args.output,'--threads',str(args.threads),'--sample-interval',str(args.sample_interval)]
    if args.namespace:arguments+=['--namespace',args.namespace]
    sys.argv=arguments
    operate()


if __name__ == '__main__':
    try:
        main()
    except HmacInputError as error:
        # These validation errors contain fixed text, never key bytes or source IDs.
        print('Silver input rejected: '+str(error), file=sys.stderr)
        sys.exit(1)
    except Exception as error:
        print('Silver run failed ('+type(error).__name__+'); inspect reports/silver_validation.', file=sys.stderr)
        sys.exit(1)
