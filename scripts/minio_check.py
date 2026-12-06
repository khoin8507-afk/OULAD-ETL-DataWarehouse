"""Initialize local credentials or verify this project's MinIO and restart persistence."""
import argparse
import hashlib
import hmac
import json
import secrets
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from src.load.minio_admin import admin_config,administrator_required,write_new_private

ROOT = Path(__file__).resolve().parents[1]
HOST = "127.0.0.1:9000"
ENDPOINT = f"http://{HOST}"


def credentials(admin_env):
    config=admin_config(admin_env)
    return config.access_key,config.secret_key


def compose(admin_env, *args):
    return subprocess.run(
        ["docker", "compose", "--env-file", str(admin_env), "--project-directory", str(ROOT), "-f", str(ROOT / "compose.yaml"), *args],
        check=True, capture_output=True, text=True,
    ).stdout.strip()


def signed_request(method, path, user, password, body=b""):
    now = datetime.now(timezone.utc)
    stamp, day = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
    digest = hashlib.sha256(body).hexdigest()
    names = "host;x-amz-content-sha256;x-amz-date"
    headers = f"host:{HOST}\nx-amz-content-sha256:{digest}\nx-amz-date:{stamp}\n"
    canonical = "\n".join((method, path, "", headers, names, digest))
    scope = f"{day}/us-east-1/s3/aws4_request"
    to_sign = "\n".join(("AWS4-HMAC-SHA256", stamp, scope,
                         hashlib.sha256(canonical.encode()).hexdigest()))
    key = ("AWS4" + password).encode()
    for value in (day, "us-east-1", "s3", "aws4_request"):
        key = hmac.new(key, value.encode(), hashlib.sha256).digest()
    signature = hmac.new(key, to_sign.encode(), hashlib.sha256).hexdigest()
    request = Request(ENDPOINT + path, data=body if method == "PUT" else None,
                      method=method, headers={
                          "x-amz-date": stamp, "x-amz-content-sha256": digest,
                          "Authorization": f"AWS4-HMAC-SHA256 Credential={user}/{scope}, "
                                           f"SignedHeaders={names}, Signature={signature}",
                      })
    with urlopen(request, timeout=15) as response:
        return response.read()


def wait_ready():
    for _ in range(60):
        try:
            with urlopen(ENDPOINT + "/minio/health/ready", timeout=2) as response:
                if response.status == 200:
                    return
        except (OSError, HTTPError):
            pass
        time.sleep(1)
    raise RuntimeError("MinIO did not become ready within the bounded health wait")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--init-env", action="store_true")
    parser.add_argument("--admin-env", required=True, type=Path)
    parser.add_argument("--allow-restart", action="store_true")
    args = parser.parse_args()
    if args.init_env:
        if args.admin_env.exists():
            credentials(args.admin_env)
            print("External administrative environment exists; left intact.")
            return
        administrator_required()
        content=("S3_ENDPOINT=http://127.0.0.1:9000\nS3_REGION=us-east-1\nS3_BUCKET=oulad\n"
                 "MINIO_ROOT_USER=oulad_admin\nMINIO_ROOT_PASSWORD="+secrets.token_urlsafe(32)+"\n").encode()
        write_new_private(args.admin_env.parent,args.admin_env.name,content,'Admin')
        credentials(args.admin_env)
        print("Generated external private administrative configuration; no credential values printed.")
        return

    if not args.allow_restart:parser.error("Explicit --allow-restart required for this administrative smoke check")
    user, password = credentials(args.admin_env)
    container_id = compose(args.admin_env, "ps", "-q", "minio")
    if not container_id:
        raise RuntimeError("Start the project's minio service first")
    wait_ready()
    signed_request("GET", "/", user, password)
    bucket = "oulad-smoke-" + secrets.token_hex(8)
    object_path = f"/{bucket}/persistence.txt"
    payload = secrets.token_bytes(64)
    signed_request("PUT", f"/{bucket}", user, password)
    signed_request("PUT", object_path, user, password, payload)
    if signed_request("GET", object_path, user, password) != payload:
        raise RuntimeError("S3 content differs before restart")
    compose(args.admin_env, "restart", "minio")
    wait_ready()
    if compose(args.admin_env, "ps", "-q", "minio") != container_id:
        raise RuntimeError("Unexpected container identity after restart")
    if signed_request("GET", object_path, user, password) != payload:
        raise RuntimeError("S3 object did not persist across restart")
    with urlopen("http://127.0.0.1:9001", timeout=10) as response:
        if response.status != 200:
            raise RuntimeError("Console did not return HTTP 200")
    # Remove only the unique smoke object and bucket created by this invocation.
    signed_request("DELETE", object_path, user, password)
    signed_request("DELETE", f"/{bucket}", user, password)
    print(json.dumps({"s3_authenticated": "PASS", "put_get": "PASS",
                      "restart_persistence": "PASS", "console_http": "PASS",
                      "container_id": container_id, "test_bucket_cleaned": bucket}))


if __name__ == "__main__":
    main()
