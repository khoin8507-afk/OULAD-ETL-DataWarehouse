"""Synthetic fixtures only; production metrics come from reports/silver_validation."""
import contextlib
import csv
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

import duckdb
from botocore.exceptions import ClientError

from test_bronze import MemoryS3
from scripts.profile_oulad import SCHEMA, checksum
from src.extract.oulad import canonical, convert_table, fingerprint
from src.load.storage import StorageConfig
from src.quality.silver import QualityError, gx_gate
from src.transform.pseudonymize import canonical_id, student_key, load_key
from src.transform.silver import run_silver
from src.transform.silver import (
    SnapshotIntegrityError, read_published_silver, read_silver_manifest, verify_published_silver,
)
from src.transform.pseudonymize import key_binding
from src.transform.key_registry import initialize_registry
import copy
from decimal import Decimal
from unittest.mock import Mock, patch
from src.transform.pseudonymize import (
    HmacInputError, HMAC_DOMAIN, APPROVED_MODULES, validate_secret, validate_key_version,
    validate_module, validate_domain,
)


def synthetic_backup_proof(secret,version):
    """Fixture-only trusted evidence; never reported as a real encrypted key backup."""
    return {'key_version':version,'key_binding':key_binding(secret),'backup_sha256':'a'*64,
            'receipt_sha256':'b'*64,'verification_sha256':'c'*64,'restore_verified':True}


class SilverTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.gettempdir())/('oulad-silver-test-'+uuid4().hex)
        self.root.mkdir()
        self.addCleanup(shutil.rmtree, self.root)
        self.secret = b'synthetic-test-secret-32-bytes!!!'
        self.registry_path=self.root/'key-registry.sqlite3'
        proof=synthetic_backup_proof(self.secret,'test-v1')
        initialize_registry(self.registry_path,[{'key_version':'test-v1','key_binding':key_binding(self.secret),
            'status':'ACTIVE','backup':proof,'historical_manifests':[]}],operator='synthetic fixture')
        self.config = StorageConfig('http://localhost:9000','us-east-1','oulad',
                                    {'bronze':'bronze','silver':'silver','gold':'gold'},'test','test',
                                    key_registry_path=str(self.registry_path))

    def bronze(self, change=None):
        rows = {
            'courses': [['AAA','2013J','13']],
            'assessments': [['AAA','2013J','1','Exam',None,'100.00']],
            'studentAssessment': [['1','123','-1','1',None]],
            'studentInfo': [['AAA','2013J','123','F','London Region','HE Qualification','10-20','0-35','0','60','N','Pass']],
            'studentRegistration': [['AAA','2013J','123',None,None]],
            'studentVle': [['AAA','2013J','123','9','-1','2'],['AAA','2013J','123','9','-1','2'],['AAA','2013J','123','9','13','3']],
            'vle': [['9','AAA','2013J','quiz',None,None]],
        }
        if change:
            change(rows)
        source_version = fingerprint(rows)
        tables = {}
        client = MemoryS3()
        with duckdb.connect(config={'threads':1}) as db:
            for name,(schema,_) in SCHEMA.items():
                csv_path = self.root/(name+'.csv')
                with csv_path.open('w',encoding='utf-8',newline='') as stream:
                    writer=csv.writer(stream); writer.writerow(schema.split()); writer.writerows(rows[name])
                digest = checksum(csv_path)
                target = self.root/(name+'.parquet')
                convert_table(db,csv_path,target,digest,schema.split())
                key=f'bronze/source_version={source_version}/table={name}/part-00000.parquet'
                client.put_object(Bucket='oulad',Key=key,Body=target.read_bytes())
                tables[name]={'rows':len(rows[name]),'source_sha256':digest,'status':'verified',
                              'parquet_key':key,'parquet_sha256':checksum(target),'parquet_bytes':target.stat().st_size,
                              'sum_click':sum(int(r[-1]) for r in rows[name]) if name=='studentVle' else None}
        manifest={'status':'complete','source_version':source_version,'dataset_version':source_version,'tables':tables}
        key=f'manifests/dataset_version={source_version}/bronze.json'
        client.put_object(Bucket='oulad',Key=key,Body=canonical(manifest))
        client.put_object(Bucket='oulad',Key='published/bronze.json',Body=canonical({
            'source_version':source_version,'dataset_version':source_version,'manifest_key':key,'manifest_sha256':fingerprint(manifest)}))
        return client

    def run_snapshot(self, client, secret=None, git=None):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()), patch(
                'src.transform.silver.git_provenance',return_value=git or {
                    'commit':'1'*40,'working_tree':'dirty','scope':'repository-including-untracked'}):
            return run_silver(self.config, client, secret or self.secret, 'test-v1', self.root/'cache',self.root/'reports')

    def test_hmac_canonicalization_and_key_separation(self):
        self.assertEqual(canonical_id('+00123'),'123')
        self.assertEqual(student_key(self.secret,'123'),student_key(self.secret,'00123'))
        self.assertNotEqual(student_key(self.secret,'123'),student_key(b'other-key'*4,'123'))
        self.assertRegex(student_key(self.secret,'123'),r'^[0-9a-f]{64}$')
        for value in ('-1','1.0',' 1','abc',''):
            with self.assertRaises(ValueError): canonical_id(value)

    def test_key_must_be_long_and_outside_repository(self):
        path=self.root/'key'; path.write_bytes(b'x'*32)
        self.assertEqual(load_key(path,'v1',self.root/'repo'),b'x'*32)
        with self.assertRaises(ValueError): load_key(path,'v1',self.root)
        path.write_bytes(b'x')
        with self.assertRaises(ValueError): load_key(path,'v1',self.root/'repo')

    def test_roundtrip_hmac_nulls_duplicates_flags_and_rerun(self):
        client=self.bronze(); original={k:v for k,v in client.objects.items()}
        first=self.run_snapshot(client)
        self.assertEqual(first['status'],'published')
        self.assertEqual(first['tables']['studentVle']['rows'],3)
        self.assertEqual(first['tables']['studentVle']['sum_click'],7)
        self.assertEqual(first['tables']['studentRegistration']['null_counts']['date_registration'],1)
        keys={r['rule']:r['count'] for r in first['rules'] if r['rule'] in ('DUP-01','KEY-02')}
        self.assertEqual(keys,{'DUP-01':1,'KEY-02':1})
        self.assertTrue(any(r['rule']=='TIM-02-banked' and r['count']==1 and r['status']=='WARNING' for r in first['rules']))
        for name in ('studentVle','studentInfo','studentRegistration','studentAssessment'):
            path=self.root/('check-'+name+'.parquet')
            path.write_bytes(client.objects[first['tables'][name]['parquet_key']])
            with duckdb.connect() as db:
                db.read_parquet(str(path)).create_view('data')
                self.assertNotIn('id_student',[r[0] for r in db.execute('DESCRIBE data').fetchall()])
                self.assertEqual(db.execute('SELECT DISTINCT student_key FROM data').fetchall(),[(student_key(self.secret,'123'),)])
                if name=='studentVle':
                    self.assertEqual(db.execute('SELECT week_index FROM data ORDER BY source_row_number').fetchall(),[(-1,),(-1,),(1,)])
                if name=='studentInfo':
                    self.assertEqual(db.execute('SELECT imd_band,imd_band_normalized FROM data').fetchone(),('10-20','10-20%'))
        before={k:v for k,v in client.objects.items() if not k.startswith('quality/')}
        second=self.run_snapshot(client)
        self.assertEqual(second['status'],'reused'); self.assertFalse(second['pointer_updated'])
        self.assertEqual(before,{k:v for k,v in client.objects.items() if not k.startswith('quality/')})
        self.assertTrue(all(client.objects[k]==v for k,v in original.items()))
        with self.assertRaises(ValueError): self.run_snapshot(client,b'other-secret'*4)

    def test_invalid_number_or_precision_blocks_publish(self):
        for column,value in ((2,'1.5'),):
            client=self.bronze(lambda r:r['courses'][0].__setitem__(column,value))
            with self.assertRaises(QualityError): self.run_snapshot(client)
            self.assertFalse(any(k.startswith('silver/') for k in client.objects))
        client=self.bronze(lambda r:r['assessments'][0].__setitem__(5,'10.00001'))
        with self.assertRaises(QualityError): self.run_snapshot(client)

    def test_orphan_or_duplicate_parent_blocks_publish(self):
        for change in (lambda r:r['studentVle'][0].__setitem__(3,'999'),lambda r:r['courses'].append(r['courses'][0].copy())):
            client=self.bronze(change)
            with self.assertRaises(QualityError): self.run_snapshot(client)
            self.assertNotIn('published/silver.json',client.objects)

    def test_hmac_canonical_collision_blocks_publish(self):
        client=self.bronze(lambda r:r['studentAssessment'][0].__setitem__(1,'00123'))
        with self.assertRaises(QualityError): self.run_snapshot(client)
        self.assertNotIn('published/silver.json',client.objects)

    def test_upload_failure_keeps_bronze_and_retries_without_extra_parts(self):
        client=self.bronze(); before=dict(client.objects); original=client.put_object
        failed=[False]
        def put(Bucket,Key,Body,**options):
            if Key.startswith('silver/') and '/table=courses/' in Key and not failed[0]:
                failed[0]=True
                raise ClientError({'Error':{'Code':'ServiceUnavailable'},'ResponseMetadata':{'HTTPStatusCode':503}},'PutObject')
            return original(Bucket,Key,Body,**options)
        client.put_object=put
        with self.assertRaises(ClientError): self.run_snapshot(client)
        self.assertNotIn('published/silver.json',client.objects)
        self.assertFalse(any(k.endswith('/silver.json') and k.startswith('manifests/') for k in client.objects))
        logs=[json.loads(p.read_text()) for p in (self.root/'reports').glob('*.json')]
        self.assertEqual(logs[0]['status'],'failed')
        self.assertIn('upload_readback',logs[0]['failed_stage'])
        self.assertEqual(self.run_snapshot(client)['status'],'published')
        self.assertEqual(sum(k.startswith('silver/') and k.endswith('.parquet') for k in client.objects),7)
        self.assertTrue(all(client.objects[k]==v for k,v in before.items()))

    def test_gx_rejects_nonzero_error_metric(self):
        with self.assertRaises(QualityError): gx_gate([{'count':1,'severity':'ERROR'}])


class SilverIntegrityTest(unittest.TestCase):
    """H2 fixtures use RAM objects only, never a real MinIO client."""
    def setUp(self):
        self.fixture = SilverTest()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.client = self.fixture.bronze()
        self.fixture.run_snapshot(self.client)
        self.config = self.fixture.config
        self.binding = key_binding(self.fixture.secret)

    def pointer(self):
        return json.loads(self.client.objects['published/silver.json'])

    def change_manifest(self, change, update_pointer=False):
        pointer = self.pointer()
        manifest = json.loads(self.client.objects[pointer['manifest_key']])
        change(manifest)
        self.client.objects[pointer['manifest_key']] = canonical(manifest)
        if update_pointer:
            pointer['manifest_sha256'] = fingerprint(manifest)
            self.client.objects['published/silver.json'] = canonical(pointer)

    def reject_rerun(self):
        before = {k:v for k,v in self.client.objects.items() if not k.startswith('quality/')}
        with self.assertRaises(SnapshotIntegrityError):
            self.fixture.run_snapshot(self.client)
        self.assertEqual(before, {k:v for k,v in self.client.objects.items() if not k.startswith('quality/')})

    def test_valid_manifest_and_rerun_reused(self):
        pointer, _, manifest = read_published_silver(self.client, self.config, 'test-v1', self.binding)
        self.assertEqual(pointer['manifest_sha256'], fingerprint(manifest))
        self.assertEqual(manifest['key_version'], manifest['processing']['key_version'])
        before = copy.deepcopy(self.client.objects)
        result = self.fixture.run_snapshot(self.client)
        self.assertEqual(result['status'], 'reused')
        self.assertFalse(result['pointer_updated'])
        self.assertTrue(all(self.client.objects[k] == v for k,v in before.items()))

    def test_changed_timestamp_is_rejected_not_resealed(self):
        self.change_manifest(lambda m:m.__setitem__('created_utc','2000-01-01T00:00:00Z'))
        self.reject_rerun()

    def test_manifest_whitespace_change_is_detected_on_bytes(self):
        p = self.pointer()
        self.client.objects[p['manifest_key']] += b'\n'
        self.reject_rerun()

    def test_wrong_pointer_checksum_is_rejected(self):
        p = self.pointer(); p['manifest_sha256'] = '0'*64
        self.client.objects['published/silver.json'] = canonical(p)
        self.reject_rerun()

    def test_missing_key_version_even_with_updated_checksum_is_rejected(self):
        self.change_manifest(lambda m:m.pop('key_version'), update_pointer=True)
        self.reject_rerun()

    def test_conflicting_root_key_version_even_with_updated_checksum_is_rejected(self):
        self.change_manifest(lambda m:m.__setitem__('key_version','other-version'), update_pointer=True)
        self.reject_rerun()

    def test_conflicting_quality_key_version_is_rejected(self):
        self.change_manifest(lambda m:m['quality']['hmac'].__setitem__('key_version','other-version'), update_pointer=True)
        self.reject_rerun()

    def test_config_key_version_or_key_binding_mismatch_is_rejected(self):
        before = copy.deepcopy(self.client.objects)
        for secret, version in ((self.fixture.secret,'other-version'),(b'another-test-key'*3,'test-v1')):
            with self.subTest(version=version), self.assertRaises(SnapshotIntegrityError):
                verify_published_silver(self.config,self.client,secret,version)
        self.assertEqual(before,self.client.objects)

    def test_pointer_to_missing_snapshot_fails_without_creating_anything(self):
        p = self.pointer();p['dataset_version'] = 'f'*64
        p['manifest_key'] = f'manifests/dataset_version={p["dataset_version"]}/silver.json'
        self.client.objects['published/silver.json'] = canonical(p)
        self.reject_rerun()

    def test_pointer_dataset_or_source_mismatch_is_rejected(self):
        original = copy.deepcopy(self.client.objects)
        for field in ('dataset_version','source_version'):
            self.client.objects = copy.deepcopy(original)
            p = self.pointer();p[field] = '1'*64
            self.client.objects['published/silver.json'] = canonical(p)
            with self.subTest(field=field):self.reject_rerun()

    def test_missing_malformed_or_cross_layer_pointer_is_rejected(self):
        original = self.client.objects['published/silver.json']
        for value in ({},[],None,{**json.loads(original),'manifest_key':'published/bronze.json'}):
            self.client.objects['published/silver.json'] = canonical(value)
            with self.subTest(value_type=type(value).__name__):self.reject_rerun()

    def test_missing_required_nested_manifest_fields_are_rejected(self):
        original = copy.deepcopy(self.client.objects)
        changes = [lambda m:m.pop('tables'),lambda m:m['tables']['courses'].pop('parquet_sha256'),
                   lambda m:m['processing'].pop('key_binding'),lambda m:m['quality']['hmac'].pop('key_version')]
        for change in changes:
            self.client.objects = copy.deepcopy(original)
            self.change_manifest(change,update_pointer=True)
            self.reject_rerun()

    def test_changed_manifest_dataset_identity_is_rejected(self):
        self.change_manifest(lambda m:m.__setitem__('dataset_version','e'*64), update_pointer=True)
        self.reject_rerun()

    def test_missing_or_failed_validation_commit_is_rejected(self):
        original = copy.deepcopy(self.client.objects)
        for change in (lambda m:m['quality'].__setitem__('gx',{}),
                       lambda m:m['quality']['gx'].__setitem__('success',False)):
            self.client.objects = copy.deepcopy(original)
            self.change_manifest(change,update_pointer=True)
            self.reject_rerun()

    def test_invalid_schema_metadata_is_rejected(self):
        self.change_manifest(lambda m:m['tables']['courses']['schema'][0].__setitem__('type',None), update_pointer=True)
        self.reject_rerun()

    def test_unpublished_complete_manifest_requires_stored_checksum(self):
        p = self.pointer()
        self.client.metadata[p['manifest_key']] = {}
        with self.assertRaises(SnapshotIntegrityError):
            read_silver_manifest(self.client,self.config,p['manifest_key'],'test-v1',self.binding)
        self.assertIsNotNone(read_published_silver(self.client,self.config,'test-v1',self.binding)[2])

    def test_readonly_verification_reuses_without_any_put(self):
        before = copy.deepcopy(self.client.objects)
        def forbidden_put(**kwargs):raise AssertionError('Read-only verification attempted a write')
        self.client.put_object = forbidden_put
        result = verify_published_silver(self.config,self.client,self.fixture.secret,'test-v1')
        self.assertEqual(result['status'],'reused')
        self.assertTrue(result['verification_only'])
        self.assertEqual(result['parquet_checksums_verified'],7)
        self.assertFalse(result['pointer_updated'])
        self.assertEqual(before,self.client.objects)

    def test_readonly_verification_rejects_corrupted_parquet(self):
        p = self.pointer();m = json.loads(self.client.objects[p['manifest_key']])
        self.client.objects[m['tables']['courses']['parquet_key']] += b'corrupt'
        before = copy.deepcopy(self.client.objects)
        with self.assertRaises(SnapshotIntegrityError):
            verify_published_silver(self.config,self.client,self.fixture.secret,'test-v1')
        self.assertEqual(before,self.client.objects)

    def test_manifest_is_read_back_before_published_pointer_put(self):
        client = self.fixture.bronze()
        events=[];put=client.put_object;get=client.get_object
        def log_put(Bucket,Key,Body,**kwargs):
            events.append(('put',Key));return put(Bucket,Key,Body,**kwargs)
        def log_get(Bucket,Key):
            events.append(('get',Key));return get(Bucket,Key)
        client.put_object,client.get_object = log_put,log_get
        self.fixture.run_snapshot(client)
        manifest_put = next(i for i,e in enumerate(events) if e[0]=='put' and e[1].endswith('/silver.json') and e[1].startswith('manifests/'))
        pointer_put = events.index(('put','published/silver.json'))
        self.assertEqual(sum(e[0]=='put' and e[1].startswith('silver/') for e in events[:manifest_put]),7)
        self.assertIn(('get',events[manifest_put][1]),events[manifest_put+1:pointer_put])

    def test_corrupted_manifest_readback_keeps_existing_pointer(self):
        client = self.fixture.bronze(lambda rows:rows['courses'][0].__setitem__(2,'14'))
        for k,v in self.client.objects.items():
            if k not in client.objects:
                client.objects[k]=v;client.metadata[k]=self.client.metadata.get(k,{})
        previous = client.objects['published/silver.json']
        original = client.put_object
        def corrupt_manifest(Bucket,Key,Body,**kwargs):
            result=original(Bucket,Key,Body,**kwargs)
            if Key.startswith('manifests/') and Key.endswith('/silver.json'):
                client.objects[Key] += b'\n'
            return result
        client.put_object=corrupt_manifest
        with self.assertRaises(SnapshotIntegrityError):self.fixture.run_snapshot(client)
        self.assertEqual(previous,client.objects['published/silver.json'])


class HmacInputValidationTest(unittest.TestCase):
    def test_valid_binary_secret_preserves_every_byte(self):
        key=b'K'*32
        self.assertIs(validate_secret(key),key)
        # A raw binary key has no character set; whitespace bytes must not be trimmed.
        raw=b' '+bytes(range(30))+b'\n'
        self.assertIs(validate_secret(raw),raw)
        self.assertEqual(student_key(raw,123),__import__('hmac').new(raw,b'oulad:student:123',__import__('hashlib').sha256).hexdigest())

    def test_empty_short_text_mutable_or_wrong_type_key_rejected(self):
        values=(b'',b'k'*31,None,'K'*32,' '+'K'*32,'K'*32+' ', '\ufffd'*32, bytearray(b'K'*32),42)
        for value in values:
            with self.subTest(kind=type(value).__name__),self.assertRaises(HmacInputError):student_key(value,123)

    def test_key_version_is_nonempty_ascii_without_whitespace(self):
        for value in ('v1','test-v1','key_1.2'):self.assertEqual(validate_key_version(value),value)
        for value in ('',' v1','v1 ','v1\n','v1\x00','phiên-bản',b'v1',None):
            with self.assertRaises(HmacInputError):validate_key_version(value)

    def test_module_allowlist_exact_no_trim_or_case_conversion(self):
        for module in APPROVED_MODULES:self.assertEqual(validate_module(module),module)
        for value in ('',' AAA','AAA ','aaa','ZZZ','AAA\n','\tAAA','ＡＡＡ',b'AAA',None):
            with self.assertRaises(HmacInputError):validate_module(value)

    def test_hmac_namespace_cannot_be_replaced_with_module(self):
        self.assertEqual(validate_domain(HMAC_DOMAIN),'oulad:student:')
        for domain in ('AAA','oulad:student:AAA:','oulad:student: ','','oulad:student:\n',b'oulad:student:'):
            with self.assertRaises(HmacInputError):validate_domain(domain)
        keys={student_key(b'K'*32,'+00123') for module in APPROVED_MODULES if validate_module(module)}
        self.assertEqual(len(keys),1)

    def test_changed_namespace_configuration_is_rejected(self):
        from unittest.mock import patch
        with patch('src.transform.pseudonymize.HMAC_DOMAIN','AAA'):
            with self.assertRaises(HmacInputError):student_key(b'K'*32,123)

    def test_student_canonicalization_preserves_approved_rules(self):
        for value,expected in ((0,'0'),(123,'123'),('+00123','123'),('0000','0'),('-0','0'),(2**63-1,str(2**63-1))):
            self.assertEqual(canonical_id(value),expected)

    def test_invalid_student_type_syntax_range_and_encoding_rejected(self):
        values=(None,True,False,1.0,Decimal('123'),b'123',b'\xff','\ud800','١٢٣',' 123','123 ',
                '\t123','123\n','1e3','1.0','++1','--0','+-1','-1',-1,2**63,str(2**63),[],{})
        for value in values:
            with self.subTest(kind=type(value).__name__),self.assertRaises(HmacInputError):canonical_id(value)

    def test_fixed_regression_vector(self):
        expected='fff17dd758492bf4e8babff60987920b61738a770ed466f1e3087042beef06a9'
        for value in (123,'123','00123','+00123'):self.assertEqual(student_key(b'K'*32,value),expected)

    def test_error_messages_never_include_input_values(self):
        marker='private-invalid-value-do-not-echo'
        for call in (lambda:student_key(marker,1),lambda:canonical_id(marker),lambda:validate_key_version(marker+' ')):
            try:call()
            except HmacInputError as error:self.assertNotIn(marker,str(error))
            else:self.fail('Invalid input was accepted')

    def test_invalid_key_or_version_rejected_before_io(self):
        client=Mock()
        for secret,version in ((b'','v1'),('key','v1'),(b'K'*32,' v1')):
            with self.assertRaises(HmacInputError):
                run_silver(None,client,secret,version,None,None)
        client.assert_not_called()
        self.assertEqual(client.mock_calls,[])

    def test_invalid_module_and_presentation_block_before_hmac(self):
        from unittest.mock import patch
        fixture=SilverTest();fixture.setUp()
        try:
            for column,value in (('code_module',' AAA'),('code_module','ZZZ'),('code_module',''),
                                 ('code_module','AAA\n'),('code_presentation','2013J '),('code_presentation','2099X')):
                def change(rows):
                    for name,(schema,_) in SCHEMA.items():
                        if column in schema.split():
                            for row in rows[name]:row[schema.split().index(column)]=value
                client=fixture.bronze(change)
                before=copy.deepcopy(client.objects)
                with patch('src.transform.silver.make_identity') as hmac_stage:
                    with self.assertRaises(QualityError):fixture.run_snapshot(client)
                    hmac_stage.assert_not_called()
                self.assertFalse(any(k.startswith('silver/') for k in client.objects))
                self.assertTrue(all(client.objects[k]==v for k,v in before.items()))
        finally:fixture.doCleanups()

    def test_altered_binary_v1_with_added_whitespace_fails_binding(self):
        fixture=SilverTest();fixture.setUp()
        try:
            client=fixture.bronze();fixture.run_snapshot(client)
            before=client.objects['published/silver.json']
            for changed in (b' '+fixture.secret,fixture.secret+b' ',b'\x00'*32):
                with self.assertRaises(SnapshotIntegrityError):
                    verify_published_silver(fixture.config,client,changed,'test-v1')
                self.assertEqual(client.objects['published/silver.json'],before)
        finally:fixture.doCleanups()
