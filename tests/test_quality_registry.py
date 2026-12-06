"""M3 registry/gate regressions use synthetic metrics and an in-memory object store."""
import copy
import json
import unittest
from unittest.mock import Mock, patch

import test_silver as fixtures
from src.extract.oulad import canonical, fingerprint
from src.quality.metric_registry import (
    QualityError, CURRENT_CONTRACT, LEGACY_CONTRACT, registry, validate_metrics,
    contract_for_manifest, status,
)
from src.quality.silver import gx_gate, metric, verify_quality_commit
from src.transform.silver import SnapshotIntegrityError, verify_published_silver


def valid_rows(version=CURRENT_CONTRACT):
    return [{k:e[k] for k in ('metric_id','contract_version','rule','table','severity')}
            | {'count':0,'status':'PASS'} for e in registry(version).values()]


class MetricRegistryTest(unittest.TestCase):
    def setUp(self):
        self.rows = valid_rows()

    def test_versioned_contracts_preserve_historical232_and_m2changes(self):
        old,new=registry(LEGACY_CONTRACT),registry()
        self.assertEqual((len(old),len(new)),(232,244))
        added=set(new)-set(old)
        self.assertEqual(len(added),12)
        self.assertTrue(all(new[k]['rule']=='DOM-approved-code' for k in added))
        changed=[k for k in old if old[k]['severity']!=new[k]['severity']]
        self.assertEqual(len(changed),12)
        self.assertTrue(all(old[k]['rule']=='TXT-01' and old[k]['severity']=='WARNING'
                            and new[k]['severity']=='ERROR' for k in changed))
        with self.assertRaises(TypeError):new[next(iter(new))]['severity']='INFO'

    def test_full_valid_contract_accepted(self):
        self.assertEqual(len(validate_metrics(self.rows)),244)

    def test_empty_or_nonlist_rejected(self):
        for value in ([],None,{},tuple(self.rows)):
            with self.subTest(kind=type(value).__name__),self.assertRaises(QualityError):gx_gate(value)

    def test_each_mandatory_metric_is_required(self):
        for index,row in enumerate(self.rows):
            with self.subTest(metric=row['metric_id']),self.assertRaises(QualityError):
                validate_metrics(self.rows[:index]+self.rows[index+1:])

    def test_duplicate_metric_id_rejected(self):
        with self.assertRaises(QualityError):gx_gate(self.rows+[copy.deepcopy(self.rows[0])])

    def test_unknown_metric_rejected(self):
        self.rows[0]['metric_id']='unapproved'
        with self.assertRaises(QualityError):gx_gate(self.rows)

    def test_each_metadata_field_is_checked(self):
        for field,value in (('rule','unknown'),('table','wrong'),('severity','INFO'),
                            ('contract_version','unknown'),('rule',None),('metric_id',123)):
            rows=copy.deepcopy(self.rows);rows[0][field]=value
            with self.subTest(field=field),self.assertRaises(QualityError):gx_gate(rows)

    def test_missing_and_extra_fields_rejected(self):
        for field in self.rows[0]:
            rows=copy.deepcopy(self.rows);rows[0].pop(field)
            with self.subTest(field=field),self.assertRaises(QualityError):gx_gate(rows)
        self.rows[0]['unexpected']='value'
        with self.assertRaises(QualityError):gx_gate(self.rows)

    def test_count_must_be_nonnegative_exact_integer(self):
        for value in (-1,True,False,0.0,'0',None,float('nan'),float('inf')):
            rows=copy.deepcopy(self.rows);rows[0]['count']=value
            with self.subTest(kind=type(value).__name__),self.assertRaises(QualityError):gx_gate(rows)

    def test_forged_status_is_rejected(self):
        self.rows[0].update(count=1,status='PASS')
        with self.assertRaises(QualityError):gx_gate(self.rows)

    def test_error_nonzero_runs_gx_and_fails(self):
        self.rows[0].update(count=1,status='FAIL')
        with self.assertRaises(QualityError):gx_gate(self.rows)

    def test_warning_info_nonzero_remain_nonblocking(self):
        for row in self.rows:
            if row['severity'] in ('WARNING','INFO'):
                row.update(count=7,status=status(7,row['severity']))
        result=gx_gate(self.rows)
        self.assertTrue(result['success'])
        self.assertEqual(result['expectation_count'],1)
        self.assertEqual(result['validation']['element_count'],1)

    def test_producer_rejects_duplicate_unknown_and_noninteger(self):
        first=self.rows[0];rules=[]
        metric(rules,first['rule'],first['table'],0,first['severity'])
        with self.assertRaises(QualityError):metric(rules,first['rule'],first['table'],0,first['severity'])
        with self.assertRaises(QualityError):metric([],first['rule'],first['table'],0.5,first['severity'])
        with self.assertRaises(QualityError):metric([],'unknown','courses',0)

    def test_gx_runtime_failure_propagates(self):
        with patch('great_expectations.get_context',side_effect=RuntimeError('synthetic GX failure')):
            with self.assertRaises(RuntimeError):gx_gate(self.rows)

    def test_gx_success_flag_alone_is_insufficient(self):
        context=Mock();batch=Mock()
        context.data_sources.add_pandas.return_value.add_dataframe_asset.return_value.add_batch_definition_whole_dataframe.return_value.get_batch.return_value=batch
        good={'success':True,'expectation_config':{'type':'expect_column_values_to_be_between',
              'kwargs':{'column':'error_count','min_value':0,'max_value':0}},
              'result':{'element_count':1,'unexpected_count':0},'exception_info':{'raised_exception':False}}
        mutations=[lambda p:p.pop('result'),lambda p:p.update(success=False),
                   lambda p:p['result'].update(element_count=0),lambda p:p['result'].update(unexpected_count=1),
                   lambda p:p['exception_info'].update(raised_exception=True),
                   lambda p:p['expectation_config']['kwargs'].update(max_value=1)]
        for mutate in mutations:
            payload=copy.deepcopy(good);mutate(payload)
            batch.validate.return_value=Mock(success=True,to_json_dict=lambda:payload)
            with patch('great_expectations.get_context',return_value=context),self.assertRaises(QualityError):gx_gate(self.rows)

    def test_new_producer_cannot_fallback_to_legacy(self):
        for processing in ({},{'code_sha256':{}},{'quality_contract_version':LEGACY_CONTRACT}):
            with self.assertRaises(QualityError):contract_for_manifest(processing)

    def test_summary_and_rules_digest_must_match(self):
        summary=gx_gate(self.rows)
        for field,value in (('checked_rule_metrics',0),('registry_sha256','0'*64),('rules_sha256','0'*64),('success',False),('error_count',False),('checked_rule_metrics',244.0)):
            altered={**summary,field:value}
            with self.subTest(field=field),self.assertRaises(QualityError):
                verify_quality_commit({'rules':self.rows,'gx':altered},{'quality_contract_version':CURRENT_CONTRACT})

    def test_legacy_metrics_require_complete_metadata_too(self):
        rows=[{k:v for k,v in row.items() if k not in ('metric_id','contract_version')} for row in valid_rows(LEGACY_CONTRACT)]
        self.assertEqual(len(validate_metrics(rows,LEGACY_CONTRACT,legacy=True)),232)
        for changed in (rows[:-1],rows+[rows[0]],[]):
            with self.assertRaises(QualityError):validate_metrics(changed,LEGACY_CONTRACT,legacy=True)


class QualityPublicationTest(unittest.TestCase):
    def setUp(self):
        self.fixture=fixtures.SilverTest();self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)

    def test_incomplete_final_metrics_leave_existing_pointer_unchanged(self):
        client=self.fixture.bronze();self.fixture.run_snapshot(client)
        before=copy.deepcopy(client.objects)
        from src.quality.silver import gx_gate as real_gate
        def missing(rows):return real_gate(rows[:-1])
        with patch('src.transform.silver.gx_gate',side_effect=missing):
            with self.assertRaises(QualityError):self.fixture.run_snapshot(client)
        self.assertTrue(all(client.objects[k]==v for k,v in before.items()))

    def test_gx_failure_keeps_pointer_and_publishes_no_snapshot(self):
        for published in (False,True):
            client=self.fixture.bronze()
            if published:self.fixture.run_snapshot(client)
            before=copy.deepcopy(client.objects)
            with patch('great_expectations.get_context',side_effect=RuntimeError('GX unavailable')):
                with self.assertRaises(RuntimeError):self.fixture.run_snapshot(client)
            self.assertTrue(all(client.objects[k]==v for k,v in before.items()))
            if not published:
                self.assertNotIn('published/silver.json',client.objects)
                self.assertFalse(any(k.startswith('silver/') for k in client.objects))

    def test_tampered_metric_list_rejected_on_readonly_reuse(self):
        client=self.fixture.bronze();self.fixture.run_snapshot(client)
        pointer=json.loads(client.objects['published/silver.json'])
        original=copy.deepcopy(client.objects)
        for change in (lambda q:q.update(rules=[]),lambda q:q['rules'].pop(),
                       lambda q:q['rules'].append(q['rules'][0]),lambda q:q['gx'].update(checked_rule_metrics=0)):
            client.objects=copy.deepcopy(original)
            manifest=json.loads(client.objects[pointer['manifest_key']]);change(manifest['quality'])
            client.objects[pointer['manifest_key']]=canonical(manifest)
            altered={**pointer,'manifest_sha256':fingerprint(manifest)}
            client.objects['published/silver.json']=canonical(altered)
            before=copy.deepcopy(client.objects)
            with self.assertRaises(SnapshotIntegrityError):
                verify_published_silver(self.fixture.config,client,self.fixture.secret,'test-v1')
            self.assertEqual(client.objects,before)
