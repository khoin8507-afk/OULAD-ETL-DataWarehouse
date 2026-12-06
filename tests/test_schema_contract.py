"""M5 independent-contract tests: synthetic Parquet and MemoryS3 only."""
import copy
import json
import unittest
from unittest.mock import patch

import duckdb
import test_silver as fixtures
from src.extract.oulad import canonical,fingerprint
from src.quality.schema_contract import (
    SchemaError,load_contract,validate_contract,validate_silver,validate_table_schema,validate_commit,
    TABLES,CONTRACT_SHA256,
)
from src.transform.silver import SnapshotIntegrityError,verify_published_silver
from src.transform.versioning import code_version,make_lineage,build_processing
from src.load.storage import ROOT


class IndependentSchemaTest(unittest.TestCase):
    def setUp(self):
        self.fixture=fixtures.SilverTest();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        self.client=self.fixture.bronze();self.fixture.run_snapshot(self.client)
        p=json.loads(self.client.objects['published/silver.json'])
        self.manifest=json.loads(self.client.objects[p['manifest_key']])
        b=json.loads(self.client.objects['published/bronze.json'])
        self.bronze=json.loads(self.client.objects[b['manifest_key']])
        self.db=duckdb.connect(config={'threads':1,'memory_limit':'128MB','max_temp_directory_size':'0B'})
        self.addCleanup(self.db.close)
        for layer,m in (('bronze',self.bronze),('silver',self.manifest)):
            for name,t in m['tables'].items():
                path=self.fixture.root/(layer+'-schema-'+name+'.parquet')
                path.write_bytes(self.client.objects[t['parquet_key']])
                self.db.read_parquet(str(path)).create_view(('b_' if layer=='bronze' else 'original_')+name)
                if layer=='silver':self.db.execute('CREATE VIEW s_'+name+' AS SELECT * FROM original_'+name)
        self.contract=load_contract()

    def validate(self,**kwargs):
        return validate_silver(self.db,self.contract,sources=self.bronze['tables'],secret=self.fixture.secret,**kwargs)

    def change(self,table,query):
        self.db.execute('CREATE OR REPLACE VIEW s_'+table+' AS '+query)

    def test_valid_contract_all75_columns_and_data_checks_pass(self):
        report=self.validate()
        self.assertEqual(set(report['tables']),set(TABLES))
        self.assertEqual(sum(len(t['columns']) for t in self.contract['tables'].values()),75)
        self.assertEqual(report['contract_sha256'],CONTRACT_SHA256)
        self.assertEqual(report['hmac_mode'],'full-source-correspondence')

    def test_missing_extra_reordered_or_raw_id_columns_rejected(self):
        queries=('SELECT * EXCLUDE(module_presentation_length) FROM original_courses',
                 'SELECT *, 1 AS extra FROM original_courses',
                 'SELECT source_sha256,* EXCLUDE(source_sha256) FROM original_courses',
                 'SELECT *, 123::BIGINT AS id_student FROM original_courses')
        for query in queries:
            self.change('courses',query)
            with self.assertRaises(SchemaError):self.validate()

    def test_wrong_physical_types_rejected(self):
        for typ in ('BIGINT','VARCHAR','DECIMAL(9,2)'):
            self.change('courses','SELECT * REPLACE(CAST(module_presentation_length AS '+typ+') AS module_presentation_length) FROM original_courses')
            with self.assertRaises(SchemaError):self.validate()

    def test_actual_null_in_required_columns_rejected(self):
        for table,column,typ in (('courses','code_module','VARCHAR'),('courses','module_presentation_length','INTEGER'),
                                 ('studentInfo','student_key','VARCHAR'),('studentVle','sum_click','BIGINT'),
                                 ('assessments','source_sha256','VARCHAR'),('vle','planned_window_unknown','BOOLEAN')):
            self.change(table,'SELECT * REPLACE(NULL::'+typ+' AS '+column+') FROM original_'+table)
            with self.subTest(column=column),self.assertRaises(SchemaError):self.validate()
            self.change(table,'SELECT * FROM original_'+table)

    def test_nullable_metadata_does_not_replace_actual_null_check(self):
        report=self.validate()
        self.assertEqual(report['tables']['courses']['physical_nullable']['code_module'],'YES')
        self.assertEqual(report['tables']['courses']['null_counts']['code_module'],0)
        self.assertFalse(self.contract['tables']['courses']['columns'][0]['nullable'])

    def test_approved_nulls_and_flags_preserved(self):
        self.change('studentInfo','SELECT * REPLACE(NULL::VARCHAR AS imd_band,NULL::VARCHAR AS imd_band_normalized) FROM original_studentInfo')
        report=self.validate()
        self.assertEqual(report['tables']['studentInfo']['null_counts']['imd_band_normalized'],1)
        self.assertEqual(report['tables']['studentRegistration']['null_counts']['date_registration'],1)
        self.assertEqual(report['tables']['assessments']['null_counts']['date'],1)
        self.assertEqual(report['tables']['studentAssessment']['null_counts']['score'],1)

    def test_business_duplicates_in_studentvle_are_allowed(self):
        report=self.validate()
        self.assertEqual(report['tables']['studentVle']['rows'],3)
        self.assertEqual(self.db.execute('SELECT count(*) FROM (SELECT DISTINCT code_module,code_presentation,student_key,id_site,date FROM s_studentVle)').fetchone()[0],2)
        self.assertEqual(report['checks']['studentVle.primary-key']['count'],0)

    def test_primary_key_duplicate_rejected_independently_of_row_counts(self):
        self.change('courses','SELECT * FROM original_courses UNION ALL SELECT * REPLACE(2::BIGINT AS source_row_number) FROM original_courses')
        with self.assertRaisesRegex(SchemaError,'primary-key'):
            validate_silver(self.db,self.contract)

    def test_ordinal_or_source_hash_violation_rejected(self):
        self.change('studentVle','SELECT * REPLACE(1::BIGINT AS source_row_number) FROM original_studentVle')
        with self.assertRaisesRegex(SchemaError,'source-ordinal'):self.validate()
        self.change('studentVle','SELECT * REPLACE(repeat(\'0\',64) AS source_sha256) FROM original_studentVle')
        with self.assertRaisesRegex(SchemaError,'source-hash'):self.validate()

    def test_missing_direct_foreign_key_is_rejected(self):
        self.change('studentVle','SELECT * REPLACE(999::BIGINT AS id_site) FROM original_studentVle')
        with self.assertRaisesRegex(SchemaError,'fk.studentVle->vle'):self.validate()

    def test_hmac_format_and_wrong_consistent_key_are_rejected(self):
        self.change('studentAssessment',"SELECT * REPLACE('ABC' AS student_key) FROM original_studentAssessment")
        with self.assertRaisesRegex(SchemaError,'student-key-format'):self.validate()
        for name in self.contract['hmac']['student_tables']:
            self.change(name,"SELECT * REPLACE(repeat('1',64) AS student_key) FROM original_"+name)
        with self.assertRaisesRegex(SchemaError,'.hmac'):self.validate()

    def test_without_secret_never_claims_full_hmac_validation(self):
        result=validate_silver(self.db,self.contract,sources=self.bronze['tables'])
        self.assertEqual(result['hmac_mode'],'format-and-relations-only')
        with self.assertRaises(SchemaError):validate_commit(result,self.manifest)

    def test_wrong_secret_rejected_without_printing_it(self):
        marker=b'private-synthetic-key-do-not-echo'*2
        with self.assertRaises(SchemaError) as failure:
            validate_silver(self.db,self.contract,sources=self.bronze['tables'],secret=marker)
        self.assertNotIn(marker.decode(),str(failure.exception))

    def test_click_range_and_derived_flags_are_checked(self):
        self.change('studentVle','SELECT * REPLACE(0::BIGINT AS sum_click) FROM original_studentVle')
        with self.assertRaisesRegex(SchemaError,'positive-click'):self.validate()
        self.change('studentVle','SELECT * REPLACE(99::INTEGER AS week_index) FROM original_studentVle')
        with self.assertRaisesRegex(SchemaError,'week-index'):self.validate()
        self.change('studentVle','SELECT * FROM original_studentVle')
        self.change('studentInfo',"SELECT * REPLACE('WRONG' AS imd_band_normalized) FROM original_studentInfo")
        with self.assertRaisesRegex(SchemaError,'imd-normalization'):self.validate()

    def test_warning_domains_and_partial_resource_schedule_do_not_become_errors(self):
        self.change('studentInfo',"SELECT * REPLACE('unknown' AS gender) FROM original_studentInfo")
        self.change('vle','SELECT * REPLACE(1::INTEGER AS week_from,false AS planned_window_unknown,true AS planned_window_incomplete) FROM original_vle')
        report=self.validate()
        self.assertEqual(report['checks']['studentInfo.domain.gender'],{'severity':'WARNING','count':1})
        self.assertEqual(report['checks']['vle.check.partial-window'],{'severity':'WARNING','count':1})

    def test_planned_start_after_end_is_error(self):
        self.change('vle','SELECT * REPLACE(2::INTEGER AS week_from,1::INTEGER AS week_to,false AS planned_window_unknown) FROM original_vle')
        with self.assertRaisesRegex(SchemaError,'planned-order'):self.validate()

    def test_missing_invalid_unknown_or_tampered_contract_rejected(self):
        with self.assertRaises(SchemaError):load_contract(self.fixture.root/'missing.json')
        p=self.fixture.root/'bad.json'
        for content in ('{broken','{}','{"contract_version":"unknown"}', '{"contract_version":"x","contract_version":"y"}'):
            p.write_text(content)
            with self.assertRaises(SchemaError):load_contract(p)
        bad=copy.deepcopy(self.contract);bad['tables']['courses']['columns'].pop()
        with self.assertRaises(SchemaError):validate_contract(bad)

    def test_expected_schema_is_not_derived_from_wrong_producer_types(self):
        import src.transform.normalize as producer
        with patch.dict(producer.TYPES,{'module_presentation_length':'BIGINT'}):
            self.assertEqual(load_contract()['tables']['courses']['columns'][2]['type'],'INTEGER')
            self.change('courses','SELECT * REPLACE(module_presentation_length::BIGINT AS module_presentation_length) FROM original_courses')
            with self.assertRaises(SchemaError):self.validate()

    def test_schema_report_completeness_and_consistency_required(self):
        good=self.manifest['quality']['schema_validation']
        for change in (lambda r:r['tables'].pop('courses'),lambda r:r['checks'].clear(),
                       lambda r:r.update(contract_version='wrong'),lambda r:r['hmac']['studentVle'].update(rows_verified=0),
                       lambda r:r['tables']['courses']['null_counts'].update(code_module=1)):
            bad=copy.deepcopy(good);change(bad)
            with self.assertRaises(SchemaError):validate_commit(bad,self.manifest)
        for value in (False,0.0):
            m=copy.deepcopy(self.manifest);m['tables']['courses']['null_counts']['code_module']=value
            with self.assertRaises(SchemaError):validate_commit(good,m)

    def test_contract_file_is_in_fingerprint_and_lineage(self):
        spec=self.manifest['processing']
        self.assertIn('config/silver_schema_contract.json',spec['code_sha256'])
        self.assertIn('src/quality/schema_contract.py',spec['code_sha256'])
        self.assertEqual(spec['schema_sha256'],CONTRACT_SHA256)
        self.assertEqual(spec['schema_contract_sha256'],self.manifest['lineage']['schema_contract_sha256'])

    def test_wrong_schema_producer_blocks_publication_and_keeps_old_pointer(self):
        from src.transform.normalize import silver_view as original
        client=self.fixture.bronze(lambda rows:rows['courses'][0].__setitem__(2,'14'))
        for k,v in self.client.objects.items():
            if k not in client.objects:client.objects[k]=v;client.metadata[k]=self.client.metadata.get(k,{})
        before=copy.deepcopy(client.objects)
        def wrong(db,name):
            original(db,name)
            if name=='courses':
                db.execute('CREATE TEMP TABLE wrong_courses AS SELECT * REPLACE(module_presentation_length::BIGINT AS module_presentation_length) FROM expected_courses')
                db.execute('CREATE OR REPLACE TEMP VIEW expected_courses AS SELECT * FROM wrong_courses')
                self.assertEqual(dict((r[0],r[1]) for r in db.execute('DESCRIBE expected_courses').fetchall())['module_presentation_length'],'BIGINT')
        with patch('src.transform.silver.silver_view',side_effect=wrong):
            with self.assertRaises(SchemaError):self.fixture.run_snapshot(client)
        self.assertTrue(all(client.objects[k]==v for k,v in before.items()))
        self.assertEqual(client.objects['published/silver.json'],before['published/silver.json'])

    def test_tampered_schema_commit_rejected_on_reuse_without_pointer_update(self):
        p=json.loads(self.client.objects['published/silver.json']);m=json.loads(self.client.objects[p['manifest_key']])
        m['quality']['schema_validation']['checks'].clear()
        self.client.objects[p['manifest_key']]=canonical(m);p['manifest_sha256']=fingerprint(m)
        self.client.objects['published/silver.json']=canonical(p)
        before=copy.deepcopy(self.client.objects)
        with self.assertRaises(SnapshotIntegrityError):verify_published_silver(self.fixture.config,self.client,self.fixture.secret,'test-v1')
        self.assertEqual(before,self.client.objects)

    def test_m4_v2_snapshot_still_verifies_without_new_schema_metadata(self):
        from scripts.profile_oulad import SCHEMA,RELATIONS
        from src.transform.normalize import TYPES,NULLABLE
        m=copy.deepcopy(self.manifest);spec=m['processing'];spec['contract']='oulad-silver-v2'
        spec.pop('key_registry_reference');spec['runtime'].pop('sqlite')
        spec['schema_version']='oulad-silver-schema-v1';spec.pop('schema_contract_sha256')
        spec['schema_definition']={'tables':{n:{'source_columns':c.split(),'source_key':list(k),'nullable':sorted(NULLABLE[n])} for n,(c,k) in SCHEMA.items()},'types':dict(TYPES),'relations':[[c,p,list(k)] for c,p,k in RELATIONS]}
        spec['schema_sha256']=fingerprint(spec['schema_definition'])
        for name in ('config/silver_schema_contract.json','src/quality/schema_contract.py','src/transform/key_registry.py'):spec['code_sha256'].pop(name)
        spec['code_version']=code_version(spec);m['quality'].pop('schema_validation')
        m['lineage']=make_lineage(spec,m['input'],m['lineage']['git'])
        version=fingerprint({'source_version':m['source_version'],'processing':spec});m['dataset_version']=version
        for name,t in m['tables'].items():
            key=f'silver/dataset_version={version}/table={name}/part-00000.parquet'
            self.client.objects[key]=self.client.objects[t['parquet_key']];t['parquet_key']=key
        key=f'manifests/dataset_version={version}/silver.json';self.client.objects[key]=canonical(m)
        self.client.objects['published/silver.json']=canonical({'source_version':m['source_version'],'dataset_version':version,'manifest_key':key,'manifest_sha256':fingerprint(m)})
        before=copy.deepcopy(self.client.objects)
        result=verify_published_silver(self.fixture.config,self.client,self.fixture.secret,'test-v1')
        self.assertEqual(result['status'],'reused');self.assertEqual(before,self.client.objects)
        self.assertNotIn('schema_contract_sha256',json.loads(self.client.objects[key])['lineage'])
