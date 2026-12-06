"""Run the seven-table Bronze snapshot from the repository root."""
import json
import os
import sys
import argparse
from pathlib import Path
from uuid import uuid4

from dotenv import dotenv_values

from src.extract.bronze import local_writer_lock, run_bronze, scoped_client
from src.load.storage import ROOT, load_config
from src.load.credentials import runtime_env_path, runtime_values
from src.load.iam import BronzeCandidateStore
from src.load.silver_operations import private_workspace
from src.load.storage import create_client


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env',default=runtime_env_path());parser.add_argument('--workspace',required=True)
    parser.add_argument('--namespace');args=parser.parse_args()
    work=private_workspace(args.workspace)
    values = runtime_values(args.env)
    raw = ROOT / (values.get("OULAD_RAW_DIR") or "data/raw")
    cache = work/'bronze-cache'
    if cache.resolve().is_relative_to(raw.resolve()):
        raise ValueError("Bronze cache must be outside the raw source directory")
    expected = json.loads((ROOT / "reports/data_profiling/data_profile.json").read_text(
        encoding="utf-8"))["tables"]
    config = load_config(args.env,role='build')
    with local_writer_lock(cache / "bronze.lock"):
        raw_client=create_client(config,max_attempts=1)
        namespace=args.namespace or 'candidates/bronze/'+uuid4().hex+'/'
        client=BronzeCandidateStore(raw_client,config,namespace)
        try:
            report = run_bronze(raw, expected, config, client, cache, work / "bronze-reports")
        finally:
            raw_client.close()
    print(json.dumps({**{key:report[key] for key in ('source_version','dataset_version','total_rows','total_parquet_bytes','processing_seconds')},
        'status':'candidate_ready','namespace':namespace,'candidate_pointer_updated':report['pointer_updated'],'production_pointer_updated':False},indent=2))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # Do not expose parser row contents or credentials in an exception traceback.
        print(f"Bronze run failed ({type(error).__name__}); inspect reports/bronze_extraction.",
              file=sys.stderr)
        sys.exit(1)
