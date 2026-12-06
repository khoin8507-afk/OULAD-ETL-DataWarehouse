from src.transform.performance import timed
"""DuckDB aggregate rules, validated by GX without exposing record values."""
import json

from scripts.profile_oulad import SCHEMA, RELATIONS, count, duplicate_excess, orphan_rows
from src.transform.normalize import TYPES, NULLABLE
from src.transform.pseudonymize import APPROVED_MODULES, APPROVED_PRESENTATIONS
from src.quality.metric_registry import (
    QualityError, CURRENT_CONTRACT, LEGACY_CONTRACT, REGISTRY_PATH, registry,
    identify, validate_metrics, status, digest, contract_for_manifest,
)


def metric(rules, rule, table, value, severity='ERROR'):
    metric_id = identify(rule, table, severity)
    row = {'metric_id':metric_id, 'contract_version':CURRENT_CONTRACT,
           'rule':rule, 'table':table, 'severity':severity, 'count':value,
           'status':status(value,severity)}
    validate_metrics([row], complete=False)
    if any(r.get('metric_id') == metric_id for r in rules):
        raise QualityError('Duplicate Metric ID')
    rules.append(row)


def assert_gate(rules):
    # Early stages have a partial set; the final GX gate requires the full registry.
    checked = validate_metrics(rules, complete=False)
    if any(r['severity'] == 'ERROR' and r['count'] for r in checked):
        raise QualityError('Silver quality gate failed; inspect aggregate rules')


def lexical_checks(db, rules):
    for name, (columns, _) in SCHEMA.items():
        for col in columns.split():
            if col not in NULLABLE[name]:
                metric(rules, 'COL-required', name+'.'+col, count(db, f'b_{name}', f'"{col}" IS NULL'))
            typ = TYPES.get(col)
            if col == 'disability':
                predicate = "disability NOT IN ('Y','N')"
            elif typ:
                target = 'BIGINT' if col == 'is_banked' else typ
                pattern = '[+-]?[0-9]+(\\.[0-9]{1,6})?' if col == 'weight' else '[+-]?[0-9]+'
                predicate = f'"{col}" IS NOT NULL AND (NOT regexp_full_match("{col}",\'{pattern}\') OR try_cast("{col}" AS {target}) IS NULL)'
                if col in ('weight', 'score'):
                    predicate += f' OR (try_cast("{col}" AS DECIMAL(38,6)) IS DISTINCT FROM try_cast(try_cast("{col}" AS {target}) AS DECIMAL(38,6)) AND "{col}" IS NOT NULL)'
            else:
                predicate = f'"{col}" IS NOT NULL AND trim("{col}")=\'\''
            metric(rules, 'TYP-01', name+'.'+col, count(db, f'b_{name}', predicate))
            if typ is None:
                severity = 'ERROR' if col in ('code_module','code_presentation') else 'WARNING'
                metric(rules, 'TXT-01', name+'.'+col, count(db, f'b_{name}', f'"{col}"<>trim("{col}")'), severity)
            if col in ('code_module','code_presentation'):
                allowed = APPROVED_MODULES if col == 'code_module' else APPROVED_PRESENTATIONS
                labels = ','.join("'"+value+"'" for value in sorted(allowed))
                metric(rules, 'DOM-approved-code', name+'.'+col,
                       count(db, f'b_{name}', f'"{col}" IS NULL OR "{col}" NOT IN ({labels})'))
        metric(rules, 'SRC-lineage', name, count(db, f'b_{name}', 'source_row_number IS NULL OR source_sha256 IS NULL'))
        metric(rules, 'SRC-ordinal', name, duplicate_excess(db, f'b_{name}', ['source_row_number']))
    metric(rules, 'DOM-01', 'studentAssessment.is_banked', count(db, 'b_studentAssessment', 'try_cast(is_banked AS BIGINT) NOT IN (0,1)'))
    for name in ('studentAssessment','studentInfo','studentRegistration','studentVle'):
        metric(rules, 'SEC-id-range', name, count(db, f'b_{name}', 'try_cast(id_student AS BIGINT)<0'))
    assert_gate(rules)


def typed_checks(db, rules, domains):
    approved_domains = json.loads(REGISTRY_PATH.read_text(encoding='utf-8'))['source_domains']
    if domains != approved_domains:
        raise QualityError('Source domain definitions differ from the quality contract')
    for name, (_, keys) in SCHEMA.items():
        if name != 'studentVle':
            metric(rules, 'KEY-01', name, duplicate_excess(db, f't_{name}', keys))
    for child, parent, keys in RELATIONS:
        result = orphan_rows(db, 't_'+child, 't_'+parent, keys)
        metric(rules, 'FK-01', child+'->'+parent, result['orphan_rows']+result['uncheckable_key_rows'])
    metric(rules, 'FK-01-derived', 'studentAssessment->studentInfo', db.execute('''SELECT count(*) FROM t_studentAssessment s
        JOIN t_assessments a USING(id_assessment) WHERE NOT EXISTS (SELECT 1 FROM t_studentInfo i
        WHERE i.id_student=s.id_student AND i.code_module=a.code_module AND i.code_presentation=a.code_presentation)''').fetchone()[0])
    for table, predicate, severity, rule in [
        ('courses','module_presentation_length<=0','ERROR','NUM-01'),
        ('studentInfo','num_of_prev_attempts<0 OR studied_credits<0','ERROR','NUM-01'),
        ('assessments','weight NOT BETWEEN 0 AND 100','ERROR','NUM-01'),
        ('studentAssessment','score NOT BETWEEN 0 AND 100','ERROR','NUM-01'),
        ('studentVle','sum_click<=0','ERROR','CLK-01'),
        ('vle','week_from>week_to','ERROR','COL-05'),
        ('vle','(week_from IS NULL)<>(week_to IS NULL)','WARNING','COL-05'),
        ('studentRegistration','date_unregistration<date_registration','WARNING','TIM-03'),
        ('assessments',"date IS NULL AND assessment_type<>'Exam'",'WARNING','COL-03'),
        ('assessments',"date IS NULL AND assessment_type='Exam'",'INFO','COL-03'),
        ('studentRegistration','date_registration IS NULL','WARNING','COL-01'),
        ('studentRegistration','date_unregistration IS NULL','INFO','COL-04'),
        ('studentAssessment','score IS NULL','WARNING','COL-02'),
        ('studentInfo','imd_band IS NULL','WARNING','COL-02'),
        ('vle','week_from IS NULL AND week_to IS NULL','INFO','COL-05'),
        ('vle','week_from<0 OR week_to<0','WARNING','TIM-planned-week'),
    ]:
        metric(rules, rule, table, count(db, 't_'+table, predicate), severity)
    sets = {**domains, 'assessments.assessment_type': ['TMA','CMA','Exam'],
            'studentInfo.final_result': ['Distinction','Pass','Fail','Withdrawn']}
    for label, values in sets.items():
        table, col = label.split('.')
        # Source domains include Y/N before BOOLEAN conversion.
        values_sql = ','.join("'"+v.replace("'", "''")+"'" for v in values)
        metric(rules, 'DOM-01' if col in ('assessment_type','final_result') else 'DOM-02', label,
               count(db, 'b_'+table, f'"{col}" NOT IN ({values_sql})'),
               'ERROR' if col in ('assessment_type','final_result','disability') else 'WARNING')
    lexical = ' UNION '.join(f'SELECT id_student FROM b_{n}' for n in ('studentAssessment','studentInfo','studentRegistration','studentVle'))
    collisions = db.execute(f'SELECT count(*)-count(DISTINCT CAST(id_student AS BIGINT)) FROM ({lexical})').fetchone()[0]
    metric(rules, 'SEC-canonical-collision', 'all_students', collisions)
    assert_gate(rules)


@timed('great_expectations')
def gx_gate(rules, version=CURRENT_CONTRACT, *, legacy=False):
    checked = validate_metrics(rules, version, legacy=legacy)
    import great_expectations as gx
    import pandas as pd
    from great_expectations.data_context.types.base import DataContextConfig, InMemoryStoreBackendDefaults
    context = gx.get_context(mode='ephemeral', project_config=DataContextConfig(
        analytics_enabled=False, store_backend_defaults=InMemoryStoreBackendDefaults()))
    batch = context.data_sources.add_pandas(name='silver_metrics').add_dataframe_asset(name='counts').add_batch_definition_whole_dataframe('all').get_batch(
        batch_parameters={'dataframe': pd.DataFrame({'error_count': [sum(r['count'] for r in checked if r['severity']=='ERROR')]})})
    result = batch.validate(gx.expectations.ExpectColumnValuesToBeBetween(column='error_count', min_value=0, max_value=0))
    payload = result.to_json_dict()
    config = payload.get('expectation_config', {})
    values = payload.get('result', {})
    exceptions = payload.get('exception_info') or {}
    if (payload.get('success') is not True or result.success is not True
            or config.get('type') != 'expect_column_values_to_be_between'
            or any(config.get('kwargs', {}).get(k) != v for k,v in
                   {'column':'error_count','min_value':0,'max_value':0}.items())
            or type(values.get('element_count')) is not int or values['element_count'] != 1
            or type(values.get('unexpected_count')) is not int or values['unexpected_count'] != 0
            or exceptions.get('raised_exception', False) is not False
            or any(r['count'] for r in checked if r['severity']=='ERROR')):
        raise QualityError('GX aggregate quality gate failed')
    return {'engine': 'Great Expectations', 'version': gx.__version__, 'success': True,
            'checked_rule_metrics': len(checked), 'error_count': 0,
            'contract_version':version,
            'registry_sha256':digest([dict(e) for e in registry(version).values()]),
            'rules_sha256':digest(sorted(checked,key=lambda r:r['metric_id'])),
            'expectation_count':1,
            'validation':{'expectation':'expect_column_values_to_be_between',
                          'element_count':1,'unexpected_count':0,'raised_exception':False}}


def verify_quality_commit(quality, processing):
    version = contract_for_manifest(processing)
    legacy = version == LEGACY_CONTRACT
    actual = gx_gate(quality['rules'], version, legacy=legacy)
    committed = quality['gx']
    if legacy:
        if (type(committed) is not dict or set(committed) !=
                {'engine','version','success','checked_rule_metrics','error_count'}
                or committed['engine'] != actual['engine'] or committed['success'] is not True
                or type(committed['checked_rule_metrics']) is not int or committed['checked_rule_metrics'] != 232
                or type(committed['error_count']) is not int or committed['error_count'] != 0
                or type(committed['version']) is not str or not committed['version']):
            raise QualityError('Historical GX commit metadata is inconsistent')
    elif type(committed) is not dict or digest(committed) != digest(actual):
        raise QualityError('GX commit differs from the registry and metric results')
    return actual
