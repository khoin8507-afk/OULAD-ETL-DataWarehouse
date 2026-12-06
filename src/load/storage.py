"""S3-compatible MinIO connection and private bucket bootstrap."""
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from dotenv import dotenv_values
from src.load.credentials import credentials, runtime_env_path


ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class StorageConfig:
    endpoint: str
    region: str
    bucket: str
    prefixes: dict[str, str]
    access_key: str = field(repr=False)
    secret_key: str = field(repr=False)
    session_token: str | None = field(default=None, repr=False)
    key_registry_path: str | None = field(default=None, repr=False)


def load_config(env_file=None, *, role='build'):
    values = {**dotenv_values(env_file or runtime_env_path(), interpolate=False), **os.environ}
    if any(values.get(k) for k in ('MINIO_ROOT_USER','MINIO_ROOT_PASSWORD')):
        raise ValueError('Root credentials are forbidden in runtime configuration/environment')
    endpoint = (values.get("S3_ENDPOINT") or "").rstrip("/")
    parsed = urlsplit(endpoint)
    if (parsed.scheme not in ("http", "https") or not parsed.hostname
            or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment):
        raise ValueError("S3_ENDPOINT must be an HTTP(S) origin without embedded credentials")
    bucket = values.get("S3_BUCKET") or ""
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", bucket):
        raise ValueError("S3_BUCKET must be a valid lower-case S3 bucket name")
    prefixes = {}
    for layer in ("bronze", "silver", "gold"):
        prefix = (values.get(f"S3_{layer.upper()}_PREFIX") or "").strip("/")
        if not prefix or not re.fullmatch(r'[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*',prefix) or any(part in ("", ".", "..") for part in prefix.split("/")):
            raise ValueError(f"Set a valid S3_{layer.upper()}_PREFIX")
        prefixes[layer] = prefix
    paths = list(prefixes.values())
    if any(a == b or a.startswith(b + "/") or b.startswith(a + "/")
           for i, a in enumerate(paths) for b in paths[i + 1:]):
        raise ValueError("Storage layer prefixes must be distinct and non-overlapping")
    access,secret,token=credentials(values,role)
    return StorageConfig(endpoint, values.get("S3_REGION") or "us-east-1",
                         bucket, prefixes, access, secret, token,
                         values.get("HMAC_KEY_REGISTRY_FILE") or None)


def create_client(config, *, max_attempts=3):
    if not config.access_key or not config.secret_key:
        raise ValueError('Explicit credentials required; default credential providers are forbidden')
    return boto3.client(
        "s3", endpoint_url=config.endpoint, region_name=config.region,
        aws_access_key_id=config.access_key, aws_secret_access_key=config.secret_key,
        aws_session_token=config.session_token,
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"},
                      connect_timeout=5, read_timeout=20,
                      retries={"mode": "standard", "total_max_attempts": max_attempts}),
    )


def ensure_private_bucket(client, bucket, region="us-east-1"):
    """Create only if absent; reject existing access policies without altering them."""
    created = False
    try:
        client.head_bucket(Bucket=bucket)
    except ClientError as error:
        if error.response.get("ResponseMetadata", {}).get("HTTPStatusCode") != 404:
            raise
        options = {"Bucket": bucket}
        if region != "us-east-1":
            options["CreateBucketConfiguration"] = {"LocationConstraint": region}
        try:
            client.create_bucket(**options)
            created = True
        except ClientError as race:
            if race.response["Error"]["Code"] != "BucketAlreadyOwnedByYou":
                raise
            client.head_bucket(Bucket=bucket)

    try:
        client.get_bucket_policy(Bucket=bucket)
    except ClientError as error:
        if error.response["Error"]["Code"] != "NoSuchBucketPolicy":
            raise
    else:
        raise RuntimeError("Bucket has an access policy; review it before private bootstrap")

    acl = client.get_bucket_acl(Bucket=bucket)
    for grant in acl.get("Grants", []):
        if grant.get("Grantee", {}).get("Type") == "Group":
            raise RuntimeError("Bucket ACL grants group access; private bootstrap stopped")
    return created
