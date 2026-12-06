"""Single-attempt compare-and-swap publication; never downgrade to an ordinary PUT."""
import hashlib
import json

from botocore.exceptions import (
    BotoCoreError, ClientError, HTTPClientError, ParamValidationError,
    EndpointConnectionError, ConnectTimeoutError,
)

from scripts.profile_oulad import SCHEMA
from src.extract.oulad import canonical, fingerprint


class PublicationConflict(RuntimeError):
    """A different writer won; reread and revalidate before a new publication decision."""


class PublicationRetryable(RuntimeError):
    """An uncertain PUT left the observed pointer unchanged; no automatic retry was made."""


class PublicationIndeterminate(RuntimeError):
    """The PUT outcome cannot be established because readback also failed."""


class PublicationUnsupported(RuntimeError):
    """The client/server does not support the required conditional write."""


class PublicationIntegrityError(ValueError):
    """Invalid publication input or committed manifest; do not write any pointer."""


def get_json(client, bucket, key):
    try:
        response = client.get_object(Bucket=bucket, Key=key)
    except ClientError as error:
        if error.response.get('ResponseMetadata', {}).get('HTTPStatusCode') == 404:
            return None, None
        raise
    try:
        return json.loads(response['Body'].read()), response['ETag']
    finally:
        response['Body'].close()


def _read_pointer(client, bucket, pointer):
    try:
        value, etag = get_json(client, bucket, pointer)
        if value is not None and (not isinstance(value, dict) or not _etag(etag)):
            raise PublicationIntegrityError('Published pointer has invalid metadata')
        return value, etag
    except (ValueError, KeyError, TypeError):
        raise PublicationIntegrityError('Published pointer is not valid JSON/ETag metadata') from None


def _etag(value):
    # ETags are opaque quoted tokens, not a content-integrity checksum.
    return (isinstance(value, str) and len(value) > 2 and value[0] == value[-1] == '"'
            and all(32 < ord(c) < 127 and c != '"' for c in value[1:-1]))


def publish_pointer(client, bucket, pointer, manifest, manifest_key, previous, etag,
                    *, validate_manifest=None):
    """CAS once. A retry always requires a fresh read and the caller's validation again."""
    if (not isinstance(manifest, dict) or manifest.get('status') != 'complete'
            or not isinstance(manifest.get('tables'), dict) or set(manifest['tables']) != set(SCHEMA)
            or any(not isinstance(t, dict) or t.get('status') != 'verified' for t in manifest['tables'].values())
            or not all(isinstance(manifest.get(k), str) and manifest[k] for k in ('source_version','dataset_version'))
            or not isinstance(manifest_key, str) or not manifest_key or pointer == manifest_key):
        raise PublicationIntegrityError('Only a complete verified manifest may be published')
    if (previous is None and etag is not None) or (previous is not None and
            (not isinstance(previous, dict) or not _etag(etag))):
        raise PublicationIntegrityError('Pointer observation and ETag must be supplied together')
    if pointer == 'published/silver.json' and validate_manifest is None:
        raise PublicationIntegrityError('Silver publication requires its full validation gate')
    if validate_manifest is not None:
        validate_manifest(manifest)
    try:
        response = client.get_object(Bucket=bucket, Key=manifest_key)
        try:
            content = response['Body'].read()
        finally:
            response['Body'].close()
        if hashlib.sha256(content).hexdigest() != fingerprint(manifest):
            raise PublicationIntegrityError('Committed manifest differs from validated content')
    except ClientError as error:
        if error.response.get('ResponseMetadata', {}).get('HTTPStatusCode') == 404:
            raise PublicationIntegrityError('Committed manifest is missing') from None
        raise
    value = {k: manifest[k] for k in ('source_version','dataset_version')}
    value.update(manifest_key=manifest_key, manifest_sha256=fingerprint(manifest))
    if previous == value:
        if _read_pointer(client, bucket, pointer) != (previous, etag):
            raise PublicationConflict('Published pointer changed since the reuse observation')
        return False
    meta = getattr(client, 'meta', None)
    if meta is not None:
        members = meta.service_model.operation_model('PutObject').input_shape.members
        if not {'IfMatch', 'IfNoneMatch'} <= set(members):
            raise PublicationUnsupported('SDK lacks conditional PutObject parameters')
        if meta.config.retries.get('total_max_attempts') != 1:
            raise PublicationUnsupported('Publication requires a client with automatic retries disabled')
    options = {'IfMatch': etag} if previous is not None else {'IfNoneMatch': '*'}
    try:
        client.put_object(Bucket=bucket, Key=pointer, Body=canonical(value),
                          ContentType='application/json', **options)
    except ParamValidationError:
        raise PublicationUnsupported('SDK rejected conditional PutObject; no fallback is permitted') from None
    except (ClientError, HTTPClientError, EndpointConnectionError, ConnectTimeoutError) as error:
        if isinstance(error, ClientError):
            status = error.response.get('ResponseMetadata', {}).get('HTTPStatusCode')
            code = error.response.get('Error', {}).get('Code')
            if status == 501 or code in ('NotImplemented','InvalidRequest','InvalidArgument'):
                raise PublicationUnsupported('Server rejected conditional PutObject; no fallback is permitted') from None
            if status not in (409, 412) and not (isinstance(status, int) and status >= 500):
                # Preserve permission/authentication and other service failures distinctly.
                raise
            conflict = status in (409, 412)
        else:
            conflict = False
        try:
            current, current_etag = _read_pointer(client, bucket, pointer)
        except PublicationIntegrityError:
            raise
        except (BotoCoreError, ClientError):
            raise PublicationIndeterminate('Publication outcome unknown; readback unavailable; do not retry blindly') from None
        if current == value:
            return True
        if conflict or (current, current_etag) != (previous, etag):
            raise PublicationConflict('Another writer changed the pointer; reread and revalidate before retry') from None
        raise PublicationRetryable('Readback found the prior pointer; no automatic write retry was made') from None
    return True
