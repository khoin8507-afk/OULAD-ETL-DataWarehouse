"""Versioned HMAC identity; keys and raw mappings never enter a manifest."""
import hashlib
import hmac
import re
from pathlib import Path


HMAC_DOMAIN = 'oulad:student:'
APPROVED_MODULES = frozenset(('AAA','BBB','CCC','DDD','EEE','FFF','GGG'))
APPROVED_PRESENTATIONS = frozenset(('2013B','2013J','2014B','2014J'))
MAX_STUDENT_ID = 2**63 - 1


class HmacInputError(ValueError):
    """Fixed messages only: never include key bytes or source identifier values."""


def validate_secret(secret):
    # Raw random binary keys have no text encoding: all 256 byte values are valid.
    if type(secret) is not bytes or len(secret) < 32:
        raise HmacInputError('HMAC key must be immutable binary bytes, at least 32 bytes')
    return secret


def validate_key_version(version):
    if type(version) is not str or re.fullmatch(r'[A-Za-z0-9_.-]+', version) is None:
        raise HmacInputError('HMAC key version must be a nonempty ASCII label without whitespace')
    return version


def validate_module(module):
    if type(module) is not str or module not in APPROVED_MODULES:
        raise HmacInputError('Module is outside the approved OULAD domain')
    return module


def validate_domain(domain):
    if type(domain) is not str or domain != 'oulad:student:':
        raise HmacInputError('HMAC domain must be the fixed approved student namespace')
    return domain


def canonical_id(value):
    if type(value) is int:
        if not 0 <= value <= MAX_STUDENT_ID:
            raise HmacInputError('Student identifier is outside the nonnegative BIGINT range')
        return str(value)
    if type(value) is not str or re.fullmatch(r'[+-]?[0-9]+', value) is None:
        raise HmacInputError('Student identifier must be an integer or an ASCII decimal string')
    digits = value.lstrip('+-').lstrip('0') or '0'
    if ((value.startswith('-') and digits != '0') or len(digits) > 19
            or (len(digits) == 19 and digits > str(MAX_STUDENT_ID))):
        raise HmacInputError('Student identifier is outside the nonnegative BIGINT range')
    return digits


def student_key(secret, value):
    validate_secret(secret)
    validate_domain(HMAC_DOMAIN)
    return hmac.new(secret, (HMAC_DOMAIN + canonical_id(value)).encode('utf-8'), hashlib.sha256).hexdigest()


def load_key(path, version, repository):
    validate_key_version(version)
    path = Path(path).resolve(strict=True)
    if path.is_relative_to(Path(repository).resolve()):
        raise ValueError('HMAC key must be outside the repository')
    secret = path.read_bytes()
    return validate_secret(secret)


def key_binding(secret):
    validate_secret(secret)
    return hmac.new(secret, b'oulad:key-verification:v1', hashlib.sha256).hexdigest()
