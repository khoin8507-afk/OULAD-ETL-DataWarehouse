"""Versioned Bronze publication. Only a complete, verified manifest is publishable."""
import json
import os
import time
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import boto3
import duckdb
from botocore.config import Config
from botocore.exceptions import ClientError

from scripts.profile_oulad import SCHEMA, checksum, snapshot
from src.extract.oulad import (
    canonical, convert_table, fingerprint, processing_spec, source_identity, verify_table,
)
from src.load.storage import ROOT, create_client
from src.load.publication import get_json, publish_pointer


def scoped_client(config):
    resources = [
        f"arn:aws:s3:::{config.bucket}/{config.prefixes['bronze']}/*",
        f"arn:aws:s3:::{config.bucket}/manifests/dataset_version=*/bronze.json",
        f"arn:aws:s3:::{config.bucket}/quality/run_id=*/bronze.json",
        f"arn:aws:s3:::{config.bucket}/published/bronze.json",
    ]
    policy = {"Version": "2012-10-17", "Statement": [
        {"Effect": "Allow", "Action": ["s3:GetObject", "s3:PutObject"], "Resource": resources}
    ]}
    sts = boto3.client(
        "sts", endpoint_url=config.endpoint, region_name=config.region,
        aws_access_key_id=config.access_key, aws_secret_access_key=config.secret_key,
        aws_session_token=config.session_token,
        config=Config(signature_version="v4", connect_timeout=5, read_timeout=20),
    )
    try:
        response = sts.assume_role(
            RoleArn="arn:aws:iam::000000000000:role/oulad-bronze-extract",
            RoleSessionName="oulad-bronze", Policy=json.dumps(policy), DurationSeconds=3600)
    finally:
        sts.close()
    credentials = response["Credentials"]
    return create_client(replace(config, access_key=credentials["AccessKeyId"],
                                 secret_key=credentials["SecretAccessKey"],
                                 session_token=credentials["SessionToken"]), max_attempts=1)


@contextmanager
def local_writer_lock(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as stream:
        if stream.tell() == 0:
            stream.write(b"0")
            stream.flush()
        stream.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            stream.seek(0)
            if os.name == "nt":
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def put_file_once(client, bucket, key, path, digest):
    try:
        # shortcut: fixed OULAD artifacts fit single PUT; add conditional multipart for files >5 GiB.
        if path.stat().st_size > 5 * 1024**3:
            raise ValueError("Artifact exceeds the supported single-PUT limit")
        with path.open("rb") as stream:
            client.put_object(Bucket=bucket, Key=key, Body=stream, IfNoneMatch="*",
                              Metadata={"sha256": digest})
    except ClientError as error:
        if error.response.get("ResponseMetadata", {}).get("HTTPStatusCode") != 412:
            raise
        info = client.head_object(Bucket=bucket, Key=key)
        if info.get("Metadata", {}).get("sha256") != digest or info["ContentLength"] != path.stat().st_size:
            raise ValueError("An immutable Bronze key already has different content")


def run_bronze(raw, expected, config, client, cache, report_dir):
    started = time.perf_counter()
    run_id = uuid4().hex
    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / f"{run_id}.json"
    report = {"run_id": run_id, "started_utc": datetime.now(timezone.utc).isoformat(),
              "status": "running", "tables": {n: {"status": "pending"} for n in SCHEMA}}
    version = None
    db = None
    current_table = None
    try:
        before, source_version = source_identity(raw, expected)
        spec = processing_spec()
        spec["code_sha256"] = {
            name: checksum(ROOT / name)
            for name in ("src/extract/oulad.py", "src/extract/bronze.py", "src/load/storage.py",
                         "src/load/publication.py")
        }
        spec["bronze_prefix"] = config.prefixes["bronze"]
        version = fingerprint({"source_version": source_version, "processing": spec})
        work = cache / "bronze" / version
        work.mkdir(parents=True, exist_ok=True)
        spill = work / f"spill-{run_id}"
        spill.mkdir()
        db = duckdb.connect(config={"memory_limit": "768MB", "threads": 1,
                                    "preserve_insertion_order": True, "temp_directory": str(spill)})
        manifest_key = f"manifests/dataset_version={version}/bronze.json"
        pointer = "published/bronze.json"
        previous, etag = get_json(client, config.bucket, pointer)
        manifest, _ = get_json(client, config.bucket, manifest_key)
        reused = manifest is not None
        if reused:
            if (manifest.get("status") != "complete" or manifest.get("source_version") != source_version
                    or manifest.get("dataset_version") != version or manifest.get("processing") != spec
                    or set(manifest.get("tables", {})) != set(SCHEMA)):
                raise ValueError("Stored Bronze manifest does not match this source/contract")
        else:
            manifest = {"status": "building", "source_version": source_version, "dataset_version": version,
                        "processing": spec, "created_utc": report["started_utc"], "tables": {}}

        for name, (schema, _) in SCHEMA.items():
            current_table = name
            table_started = time.perf_counter()
            columns = schema.split()
            source = raw / f"{name}.csv"
            target = work / f"{name}.parquet"
            downloaded = work / f"readback-{name}.parquet"
            key = f"{config.prefixes['bronze']}/source_version={source_version}/table={name}/part-00000.parquet"
            if not reused:
                # Replace only this run's ignored local artifact, never the CSV or a published object.
                if target.exists():
                    target.unlink()
                convert_table(db, source, target, before[name]["sha256"], columns)
                digest = checksum(target)
                put_file_once(client, config.bucket, key, target, digest)
            else:
                table = manifest["tables"][name]
                key_expected = key
                if (table["parquet_key"] != key_expected
                        or table["source_sha256"] != before[name]["sha256"]):
                    raise ValueError("Manifest object path/source identity mismatch")
                digest = table["parquet_sha256"]
            # Read from S3 rather than trusting the pre-upload local artifact or ETag.
            client.download_file(config.bucket, key, str(downloaded))
            if checksum(downloaded) != digest:
                raise ValueError("Downloaded Parquet checksum differs")
            result = verify_table(db, source, downloaded, before[name]["sha256"], columns,
                                  expected[name]["rows"], clicks=name == "studentVle",
                                  expected_nulls={c: p["nulls"] for c, p in
                                                  expected[name].get("column_profile", {}).items()} or None)
            if name == "studentVle" and result["sum_click"] != 39605099:
                raise ValueError("Bronze click total differs from the verified OULAD baseline")
            table_report = {
                "status": "verified", "source_file": f"{name}.csv", "source_sha256": before[name]["sha256"],
                "source_bytes": before[name]["bytes"], "parquet_key": key,
                "parquet_sha256": digest, "parquet_bytes": downloaded.stat().st_size,
                **result, "processing_seconds": round(time.perf_counter() - table_started, 3),
            }
            if reused:
                stable = {k: v for k, v in table_report.items() if k != "processing_seconds"}
                if stable != {k: v for k, v in manifest["tables"][name].items() if k != "processing_seconds"}:
                    raise ValueError("Read-back statistics differ from the committed manifest")
            else:
                manifest["tables"][name] = table_report
            report["tables"][name] = table_report
            print(f"{name}: {result['rows']:,} rows verified", flush=True)

        current_table = None
        if snapshot(raw) != before:
            raise ValueError("Source changed while extracting")
        total_rows = sum(t["rows"] for t in report["tables"].values())
        if total_rows != sum(t["rows"] for t in expected.values()):
            raise ValueError("Dataset row reconciliation failed")
        manifest["status"] = "complete"
        manifest_file = work / "bronze.json"
        manifest_file.write_bytes(canonical(manifest))
        if not reused:
            put_file_once(client, config.bucket, manifest_key, manifest_file, fingerprint(manifest))
        changed = publish_pointer(client, config.bucket, pointer, manifest, manifest_key, previous, etag)
        report.update(status="reused" if reused else "published", source_version=source_version,
                      dataset_version=version, manifest_key=manifest_key, pointer_updated=changed,
                      total_rows=total_rows,
                      total_parquet_bytes=sum(t["parquet_bytes"] for t in report["tables"].values()))
        return report
    except Exception as error:
        report["status"] = "failed"
        report["error_type"] = type(error).__name__
        if current_table:
            report["tables"][current_table]["status"] = "failed"
        raise
    finally:
        if db is not None:
            db.close()
        report["finished_utc"] = datetime.now(timezone.utc).isoformat()
        report["processing_seconds"] = round(time.perf_counter() - started, 3)
        report_path.write_bytes(canonical(report))
        # Per-run quality metadata is separate from the immutable snapshot commit.
        if version is not None:
            try:
                client.put_object(Bucket=config.bucket, Key=f"quality/run_id={run_id}/bronze.json",
                                  Body=canonical(report), ContentType="application/json")
            except Exception:
                report["quality_upload_failed"] = True
                report_path.write_bytes(canonical(report))
