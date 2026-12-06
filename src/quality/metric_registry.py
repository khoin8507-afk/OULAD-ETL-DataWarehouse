"""Versioned, static metric contract. Never infer completeness from observed results."""
import hashlib
import json
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType

REGISTRY_PATH = Path(__file__).resolve().parents[2]/'config/silver_metric_registry.json'
LEGACY_CONTRACT = 'oulad-quality-v1'
CURRENT_CONTRACT = 'oulad-quality-v2-m2'


class QualityError(ValueError):
    pass


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                                    ensure_ascii=False).encode('utf-8')).hexdigest()


@lru_cache(maxsize=2)
def registry(version=CURRENT_CONTRACT):
    document = json.loads(REGISTRY_PATH.read_text(encoding='utf-8'))
    if version not in (LEGACY_CONTRACT, CURRENT_CONTRACT):
        raise QualityError('Unknown quality contract version')
    entries = document['base_metrics']
    if version == CURRENT_CONTRACT:
        for entry in entries:
            if entry['metric_id'] in document['m2_changes']['severity_overrides']:
                entry.update(severity='ERROR', nonzero_policy='block')
        entries += document['m2_changes']['added_metrics']
    ids = [e['metric_id'] for e in entries]
    keys = [(e['rule'], e['table'], e['severity']) for e in entries]
    if (len(entries) != (232 if version == LEGACY_CONTRACT else 244)
            or len(set(ids)) != len(ids) or len(set(keys)) != len(keys)
            or any(e['required'] is not True or e['threshold'] != 0
                   or e['pass_condition'] != 'count == 0'
                   or e['severity'] not in ('ERROR','WARNING','INFO')
                   or e['nonzero_policy'] != {'ERROR':'block','WARNING':'warn','INFO':'inform'}[e['severity']]
                   or not isinstance(e['definition'], str) or not e['definition'] for e in entries)):
        raise QualityError('Invalid metric registry')
    return MappingProxyType({e['metric_id']: MappingProxyType({**e, 'contract_version': version}) for e in entries})


def status(count, severity):
    return 'PASS' if count == 0 else {'ERROR':'FAIL','WARNING':'WARNING','INFO':'INFO'}[severity]


def identify(rule, table, severity, version=CURRENT_CONTRACT):
    candidates = [e for e in registry(version).values()
                  if (e['rule'],e['table'],e['severity']) == (rule,table,severity)]
    if len(candidates) != 1:
        raise QualityError('Metric does not belong to the quality contract')
    return candidates[0]['metric_id']


def validate_metrics(rules, version=CURRENT_CONTRACT, *, complete=True, legacy=False):
    expected = registry(version)
    if type(rules) is not list or not rules:
        raise QualityError('Quality metrics must be a nonempty list')
    normalized, seen = [], set()
    for row in rules:
        fields = {'rule','table','severity','count','status'}
        if not legacy:
            fields |= {'metric_id','contract_version'}
        if type(row) is not dict or set(row) != fields:
            raise QualityError('Invalid quality metric fields')
        if any(type(row[k]) is not str for k in fields-{'count'}):
            raise QualityError('Invalid quality metric metadata')
        metric_id = identify(row['rule'],row['table'],row['severity'],version) if legacy else row['metric_id']
        spec = expected.get(metric_id)
        if (spec is None or any(row[k] != spec[k] for k in ('rule','table','severity'))
                or (not legacy and row['contract_version'] != version)):
            raise QualityError('Metric metadata contradicts the quality contract')
        if metric_id in seen:
            raise QualityError('Duplicate Metric ID')
        seen.add(metric_id)
        if (type(row['count']) is not int or row['count'] < 0
                or row['status'] != status(row['count'],row['severity'])):
            raise QualityError('Invalid quality metric count or status')
        normalized.append({**row,'metric_id':metric_id,'contract_version':version})
    if complete and seen != {k for k,v in expected.items() if v['required']}:
        raise QualityError('Missing mandatory quality metrics')
    return normalized


def contract_for_manifest(processing):
    version = processing.get('quality_contract_version')
    if version is not None:
        if version != CURRENT_CONTRACT:
            raise QualityError('Unsupported declared quality contract')
        return version
    # Only the audited historical producer may use the legacy metric encoding.
    document = json.loads(REGISTRY_PATH.read_text(encoding='utf-8'))
    if processing.get('code_sha256') != document['legacy_producer_sha256']:
        raise QualityError('Missing quality contract for a nonlegacy producer')
    return LEGACY_CONTRACT
