"""Purpose-bound runtime credentials; never consult bootstrap/root credentials."""
import os
import hashlib
from pathlib import Path
from dotenv import dotenv_values

ROLES=('build','publish','verify')
ROOT=Path(__file__).resolve().parents[2]


def runtime_env_path():
    return Path(os.environ.get('OULAD_RUNTIME_ENV_FILE') or ROOT/'.runtime.env')


def runtime_values(path=None):
    values={**dotenv_values(path or runtime_env_path(),interpolate=False),**os.environ}
    if any(values.get(k) for k in ('MINIO_ROOT_USER','MINIO_ROOT_PASSWORD')):
        raise ValueError('Root credentials are forbidden in runtime configuration/environment')
    return values


def credentials(values,role):
    if role not in ROLES:raise ValueError('Invalid runtime identity role')
    path=values.get('S3_'+role.upper()+'_CREDENTIALS_FILE')
    if path:
        path=Path(path)
        if not path.is_file() or path.is_symlink() or path.resolve().is_relative_to(ROOT.resolve()):
            raise ValueError('Runtime credential file must exist outside the repository')
        from src.load.private_config import assert_private_file
        assert_private_file(path)
        identity=dotenv_values(path,interpolate=False)
    else:
        identity=values
    if any(identity.get(k) for k in ('MINIO_ROOT_USER','MINIO_ROOT_PASSWORD')):
        raise ValueError('Administrator credentials cannot be used as runtime credentials')
    if identity.get('S3_IDENTITY_ROLE')!=role:
        raise ValueError('Runtime identity role does not match the requested operation')
    access,secret=identity.get('S3_ACCESS_KEY'),identity.get('S3_SECRET_KEY')
    if not isinstance(access,str) or not isinstance(secret,str) or not access or not secret or access!=access.strip() or secret!=secret.strip():
        raise ValueError('Explicit runtime credentials are missing or malformed; no root fallback')
    access_sha=hashlib.sha256(access.encode('utf-8')).hexdigest()
    if path and values.get('S3_'+role.upper()+'_ACCESS_KEY_SHA256')!=access_sha:
        raise ValueError('Runtime identity does not match its administrator-approved role binding')
    if values.get('S3_FORBIDDEN_ADMIN_ACCESS_KEY_SHA256')==access_sha:
        raise ValueError('Administrator identity is forbidden for runtime operations')
    expiry=identity.get('S3_CREDENTIALS_EXPIRES_UTC')
    if expiry:
        from datetime import datetime,timezone
        try:expired=datetime.fromisoformat(expiry.replace('Z','+00:00'))<=datetime.now(timezone.utc)
        except (ValueError,TypeError):raise ValueError('Invalid runtime credential expiry') from None
        if expired:raise ValueError('Runtime credentials have expired; no fallback or renewal')
    return access,secret,identity.get('S3_SESSION_TOKEN') or None
