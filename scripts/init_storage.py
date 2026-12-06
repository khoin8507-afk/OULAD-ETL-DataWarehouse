"""Initialize the designed bucket and check a disposable object across container restart."""
import argparse
import hashlib
import json
import re
from pathlib import Path
from uuid import uuid4

from botocore import UNSIGNED
from botocore.config import Config
from botocore.exceptions import ClientError
import boto3

from src.load.storage import ROOT, create_client, ensure_private_bucket, load_config
from src.load.minio_admin import admin_config


STATE = ROOT / ".cache" / "storage-probe.json"


def get_bytes(client, bucket, key):
    response = client.get_object(Bucket=bucket, Key=key)
    try:
        return response["Body"].read()
    finally:
        response["Body"].close()


def verify_anonymous_denied(config, key):
    client = boto3.client("s3", endpoint_url=config.endpoint, region_name=config.region,
                          config=Config(signature_version=UNSIGNED,
                                        s3={"addressing_style": "path"},
                                        connect_timeout=5, read_timeout=10))
    try:
        for operation, options in (
            (client.list_objects_v2, {"Bucket": config.bucket, "MaxKeys": 1}),
            (client.get_object, {"Bucket": config.bucket, "Key": key}),
        ):
            try:
                result = operation(**options)
            except ClientError as error:
                if error.response.get("ResponseMetadata", {}).get("HTTPStatusCode") != 403:
                    raise
            else:
                if "Body" in result:
                    result["Body"].close()
                raise RuntimeError("Anonymous S3 access unexpectedly succeeded")
    finally:
        client.close()


def prepare_probe(client, config):
    if STATE.exists():
        raise RuntimeError("Pending probe exists; verify it before creating another")
    probe = uuid4().hex
    key = f"_checks/step-3-4/{probe}.bin"
    payload = b"OULAD object storage check\n" + probe.encode()
    state = {"endpoint": config.endpoint, "bucket": config.bucket, "key": key,
             "sha256": hashlib.sha256(payload).hexdigest()}
    STATE.parent.mkdir(parents=True, exist_ok=True)
    # Reserve local state exclusively to prevent concurrent checks overwriting one another.
    with STATE.open("x", encoding="utf-8") as stream:
        json.dump(state, stream)
    client.put_object(Bucket=config.bucket, Key=key, Body=payload,
                      Metadata={"oulad-probe": probe}, IfNoneMatch="*")
    if get_bytes(client, config.bucket, key) != payload:
        raise RuntimeError("Object differs after upload")
    verify_anonymous_denied(config, key)
    print(json.dumps({"upload_download": "PASS", "anonymous_list_get": "DENIED",
                      "probe": key, "next": "Restart only minio, then run --verify-probe"}))


def verify_probe(client, config):
    state = json.loads(STATE.read_text(encoding="utf-8"))
    if state["endpoint"] != config.endpoint or state["bucket"] != config.bucket:
        raise RuntimeError("Probe belongs to another storage configuration")
    if not re.fullmatch(r"_checks/step-3-4/[0-9a-f]{32}\.bin", state["key"]):
        raise RuntimeError("Unexpected probe key; refusing cleanup")
    content = get_bytes(client, config.bucket, state["key"])
    if hashlib.sha256(content).hexdigest() != state["sha256"]:
        raise RuntimeError("Stored object content does not match the probe checksum")
    response = client.head_object(Bucket=config.bucket, Key=state["key"])
    if response.get("Metadata", {}).get("oulad-probe") != Path(state["key"]).stem:
        raise RuntimeError("Probe ownership metadata differs; refusing cleanup")
    verify_anonymous_denied(config, state["key"])
    client.delete_object(Bucket=config.bucket, Key=state["key"])
    try:
        client.head_object(Bucket=config.bucket, Key=state["key"])
    except ClientError as error:
        if error.response.get("ResponseMetadata", {}).get("HTTPStatusCode") != 404:
            raise
    else:
        raise RuntimeError("Probe was not removed")
    STATE.unlink()
    print(json.dumps({"object_content": "PASS", "anonymous_list_get": "DENIED",
                      "probe_deleted": state["key"],
                      "restart_persistence": "PASS only if minio was restarted between probe phases"}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--admin-env',required=True,type=Path,help='Explicit external administrator configuration; never runtime credentials')
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--prepare-probe", action="store_true")
    options.add_argument("--verify-probe", action="store_true")
    args = parser.parse_args()
    config = admin_config(args.admin_env)
    client = create_client(config)
    try:
        created = ensure_private_bucket(client, config.bucket, config.region)
        print(json.dumps({"bucket": config.bucket, "created": created,
                          "private_policy_acl": "PASS", "prefixes": config.prefixes}))
        if args.prepare_probe:
            prepare_probe(client, config)
        elif args.verify_probe:
            verify_probe(client, config)
    finally:
        client.close()


if __name__ == "__main__":
    main()
