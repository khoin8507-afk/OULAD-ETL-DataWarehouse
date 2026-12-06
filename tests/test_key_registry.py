"""M6: synthetic keys/SQLite registries and MemoryS3, never rotation of live key v1."""
import base64
import copy
import hashlib
import json
import sqlite3
import unittest
from contextlib import closing
from dataclasses import replace
from unittest.mock import patch

import test_silver as fixtures
from src.transform.pseudonymize import key_binding,student_key
from src.transform.key_registry import (
    KeyRegistry,KeyRegistryError,initialize_registry,rotate_registry,backup_registry,restore_registry,
    checkpoint_path,file_hash,read_json,backup_evidence,
)
from src.transform.silver import SnapshotIntegrityError,run_silver,verify_historical_snapshot

B=b'new-synthetic-key-v2-no-production-material'
C=b'wrong-synthetic-key-v1-no-production-material'


class KeyRegistryTest(unittest.TestCase):
    def setUp(self):
        self.fixture=fixtures.SilverTest();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        self.path=self.fixture.registry_path;self.secret=self.fixture.secret

    def rotate(self):
        return rotate_registry(self.path,'test-v1','test-v2',B,fixtures.synthetic_backup_proof(B,'test-v2'),operator='fixture')

    def test_valid_binding_and_repeat_reads_are_idempotent(self):
        r=KeyRegistry(self.path);before=file_hash(self.path)
        self.assertEqual(r.reference('test-v1',key_binding(self.secret)),KeyRegistry(self.path).reference('test-v1',key_binding(self.secret)))
        self.assertEqual(before,file_hash(self.path));self.assertEqual(r.sequence,1)
        with self.assertRaises(TypeError):r.keys['test-v1']['key_binding']=key_binding(C)

    def test_same_version_different_key_rejected(self):
        with self.assertRaises(KeyRegistryError):KeyRegistry(self.path).reference('test-v1',key_binding(C))

    def test_missing_database_or_checkpoint_never_initializes(self):
        missing=self.fixture.root/'absent.sqlite3'
        with self.assertRaises(KeyRegistryError):KeyRegistry(missing)
        self.assertFalse(missing.exists())
        checkpoint_path(self.path).unlink()
        with self.assertRaises(KeyRegistryError):KeyRegistry(self.path)

    def test_corrupt_database_and_checkpoint_are_rejected(self):
        original=self.path.read_bytes();anchor=checkpoint_path(self.path).read_bytes()
        self.path.write_bytes(original+b'corrupt')
        with self.assertRaises(KeyRegistryError):KeyRegistry(self.path)
        self.path.write_bytes(original);checkpoint_path(self.path).write_text('{broken')
        with self.assertRaises(KeyRegistryError):KeyRegistry(self.path)
        checkpoint_path(self.path).write_bytes(anchor)

    def test_conflicting_checkpoint_metadata_rejected(self):
        p=checkpoint_path(self.path);old=p.read_bytes();data=read_json(p)
        for field,value in (('sequence',True),('sequence',2),('registry_id','0'*32),('event_head_sha256','f'*64)):
            p.write_text(json.dumps({**data,field:value}))
            with self.assertRaises(KeyRegistryError):KeyRegistry(self.path)
        p.write_bytes(old)

    def test_sql_update_delete_and_reinitialization_forbidden(self):
        before=file_hash(self.path)
        with closing(sqlite3.connect(self.path)) as db:
            for sql in ('UPDATE events SET payload=payload','DELETE FROM events','UPDATE registry_meta SET registry_id=registry_id','DELETE FROM registry_meta'):
                with self.assertRaises(sqlite3.IntegrityError):db.execute(sql)
                db.rollback()
        with self.assertRaises(KeyRegistryError):initialize_registry(self.path,[],operator='fixture')
        self.assertEqual(before,file_hash(self.path))

    def test_hash_chain_and_schema_tampering_rejected_even_if_file_hash_resealed(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute('DROP TRIGGER no_event_update');db.execute("UPDATE events SET event_sha256=?",('f'*64,));db.commit()
        anchor=read_json(checkpoint_path(self.path));anchor['database_sha256']=file_hash(self.path)
        checkpoint_path(self.path).write_text(json.dumps(anchor))
        with self.assertRaises(KeyRegistryError):KeyRegistry(self.path)

    def test_conflicting_historical_manifest_cannot_be_imported(self):
        bad=[{'key_version':'test-v1','key_binding':key_binding(self.secret),'status':'ACTIVE',
              'backup':fixtures.synthetic_backup_proof(self.secret,'test-v1'),
              'historical_manifests':[{'manifest_key':'manifests/dataset_version='+('d'*64)+'/silver.json',
               'manifest_sha256':'e'*64,'dataset_version':'d'*64,'key_version':'test-v1','key_binding':key_binding(C)}]}]
        target=self.fixture.root/'invalid-import.sqlite3'
        with self.assertRaises(KeyRegistryError):initialize_registry(target,bad,operator='fixture')
        self.assertFalse(target.exists())

    def test_rotation_retires_v1_but_preserves_its_binding_and_history(self):
        first=KeyRegistry(self.path).reference('test-v1',key_binding(self.secret));r=self.rotate()
        self.assertEqual(r.keys['test-v1']['status'],'RETIRED');self.assertEqual(r.keys['test-v2']['status'],'ACTIVE')
        self.assertEqual(first,r.reference('test-v1',key_binding(self.secret)))
        self.assertEqual(r.sequence,2)
        with self.assertRaises(KeyRegistryError):r.reference('test-v1',key_binding(self.secret),active=True)

    def test_retired_version_cannot_be_reused_with_another_key(self):
        r=self.rotate()
        with self.assertRaises(KeyRegistryError):r.reference('test-v1',key_binding(C))
        with self.assertRaises(KeyRegistryError):rotate_registry(self.path,'test-v2','test-v1',C,fixtures.synthetic_backup_proof(C,'test-v1'),operator='fixture')
        self.assertEqual(KeyRegistry(self.path).sequence,2)

    def test_rotation_requires_new_version_new_key_and_verified_matching_backup(self):
        old=file_hash(self.path)
        for version,secret,proof in (
            ('test-v1',B,fixtures.synthetic_backup_proof(B,'test-v1')),
            ('test-v2',self.secret,fixtures.synthetic_backup_proof(self.secret,'test-v2')),
            ('test-v2',B,fixtures.synthetic_backup_proof(C,'test-v2')),
            ('test-v2',B,{**fixtures.synthetic_backup_proof(B,'test-v2'),'restore_verified':False}),
        ):
            with self.assertRaises(KeyRegistryError):rotate_registry(self.path,'test-v1',version,secret,proof,operator='fixture')
            self.assertEqual(file_hash(self.path),old)

    def test_stale_reader_rejects_lifecycle_change(self):
        old=KeyRegistry(self.path);self.rotate()
        with self.assertRaises(KeyRegistryError):old.assert_unchanged()

    def test_registry_and_backup_contain_no_plaintext_keys(self):
        self.rotate();destination=self.fixture.root/'registry-backup.sqlite3';backup_registry(self.path,destination)
        for p in (self.path,checkpoint_path(self.path),destination,checkpoint_path(destination),destination.with_suffix('.receipt.json')):
            for key in (self.secret,B):
                for needle in (key,key.hex().encode(),base64.b64encode(key)):self.assertNotIn(needle,p.read_bytes())

    def test_backup_restore_preserves_all_versions_and_does_not_overwrite_live(self):
        r=self.rotate();backup=self.fixture.root/'registry-backup.sqlite3';backup_registry(self.path,backup)
        original=file_hash(self.path);restored=restore_registry(backup,self.fixture.root/'restored.sqlite3',r.trusted_checkpoint())
        self.assertEqual(restored.keys,r.keys);self.assertEqual(original,file_hash(self.path))
        with self.assertRaises(KeyRegistryError):restore_registry(backup,self.path,r.trusted_checkpoint())

    def test_older_backup_cannot_erase_rotation_history(self):
        backup=self.fixture.root/'older.sqlite3';backup_registry(self.path,backup);latest=self.rotate()
        target=self.fixture.root/'rollback.sqlite3'
        with self.assertRaises(KeyRegistryError):restore_registry(backup,target,latest.trusted_checkpoint())
        self.assertFalse(target.exists())

    def test_corrupt_or_missing_registry_backup_rejected(self):
        backup=self.fixture.root/'backup.sqlite3';r=KeyRegistry(self.path);backup_registry(self.path,backup)
        backup.write_bytes(backup.read_bytes()+b'corrupt')
        with self.assertRaises(KeyRegistryError):restore_registry(backup,self.fixture.root/'bad-restore.sqlite3',r.trusted_checkpoint())
        with self.assertRaises(KeyRegistryError):restore_registry(self.fixture.root/'missing.sqlite3',self.fixture.root/'missing-restore.sqlite3',r.trusted_checkpoint())

    def test_backup_proof_is_hash_pinned_and_bound_to_exact_key(self):
        backup=self.fixture.root/'fake.enc';backup.write_bytes(b'synthetic fixture encrypted placeholder')
        receipt=self.fixture.root/'fake.receipt.json';verification=self.fixture.root/'fake.verification.json'
        receipt.write_text(json.dumps({'format':'oulad-key-reference-v1','key_version':'test-v2','key_binding':key_binding(B),'backup_sha256':file_hash(backup)}))
        verification.write_text(json.dumps({'status':'PASS','key_version':'test-v2','synthetic_id_cases':6,'plaintext_written_to_disk':False,
            'fingerprint_match':True,'key_binding_match':True,'hmac_pseudonyms_match':True,'isolated_process':True}))
        trusted=file_hash(verification)
        self.assertTrue(backup_evidence(backup,receipt,verification,trusted,'test-v2',key_binding(B))['restore_verified'])
        with self.assertRaises(KeyRegistryError):backup_evidence(backup,receipt,verification,trusted,'test-v2',key_binding(C))
        verification.write_text('{}')
        with self.assertRaises(KeyRegistryError):backup_evidence(backup,receipt,verification,trusted,'test-v2',key_binding(B))


class RegistryPublicationTest(unittest.TestCase):
    def setUp(self):
        self.fixture=fixtures.SilverTest();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        self.client=self.fixture.bronze();self.fixture.run_snapshot(self.client)

    def pointer(self):return json.loads(self.client.objects['published/silver.json'])

    def test_v1_to_v2_rotation_builds_new_fixture_mapping_and_keeps_v1_snapshot(self):
        old=self.pointer();before=copy.deepcopy(self.client.objects)
        rotate_registry(self.fixture.registry_path,'test-v1','test-v2',B,fixtures.synthetic_backup_proof(B,'test-v2'),operator='fixture')
        with patch('src.transform.silver.git_provenance',return_value={'commit':'2'*40,'working_tree':'dirty','scope':'repository-including-untracked'}):
            result=run_silver(self.fixture.config,self.client,B,'test-v2',self.fixture.root/'cache',self.fixture.root/'reports')
        self.assertEqual(result['status'],'published');self.assertNotEqual(result['dataset_version'],old['dataset_version'])
        self.assertNotEqual(student_key(self.fixture.secret,123),student_key(B,123))
        self.assertTrue(all(self.client.objects[k]==v for k,v in before.items() if k!='published/silver.json'))
        verified=verify_historical_snapshot(self.fixture.config,self.client,old['manifest_key'],old['manifest_sha256'],secret=self.fixture.secret,key_version='test-v1')
        self.assertEqual(verified['hmac_verification'],'KEY_BINDING_VERIFIED_ONLY')

    def test_reusing_retired_version_with_wrong_or_same_key_cannot_publish(self):
        rotate_registry(self.fixture.registry_path,'test-v1','test-v2',B,fixtures.synthetic_backup_proof(B,'test-v2'),operator='fixture')
        before=copy.deepcopy(self.client.objects)
        for key in (C,self.fixture.secret):
            with self.assertRaises(SnapshotIntegrityError):self.fixture.run_snapshot(self.client,secret=key)
        self.assertEqual(before,self.client.objects)

    def test_missing_corrupt_or_conflicting_registry_keeps_pointer_and_has_no_auto_reset(self):
        before=copy.deepcopy(self.client.objects)
        absent=self.fixture.root/'missing.sqlite3';config=replace(self.fixture.config,key_registry_path=str(absent))
        with self.assertRaises(SnapshotIntegrityError):run_silver(config,self.client,self.fixture.secret,'test-v1',self.fixture.root/'cache',self.fixture.root/'reports')
        self.assertFalse(absent.exists());self.assertEqual(before,self.client.objects)
        anchor=checkpoint_path(self.fixture.registry_path);data=read_json(anchor);data['sequence']=99;anchor.write_text(json.dumps(data))
        with self.assertRaises(SnapshotIntegrityError):self.fixture.run_snapshot(self.client)
        self.assertEqual(before,self.client.objects)

    def test_historical_without_key_is_checksums_only_and_never_claims_full_hmac(self):
        p=self.pointer();before=copy.deepcopy(self.client.objects)
        result=verify_historical_snapshot(self.fixture.config,self.client,p['manifest_key'],p['manifest_sha256'])
        self.assertEqual(result['hmac_verification'],'NOT_PERFORMED_NO_KEY');self.assertFalse(result['row_hmac_recomputed'])
        self.assertFalse(result['quality_gate_reexecuted']);self.assertFalse(result['eligible_for_current_processing_reuse'])
        self.assertEqual(before,self.client.objects)
        with self.assertRaises(SnapshotIntegrityError):verify_historical_snapshot(self.fixture.config,self.client,p['manifest_key'],p['manifest_sha256'],secret=C,key_version='test-v1')

    def test_lifecycle_change_during_build_blocks_pointer_update(self):
        from src.quality.schema_contract import validate_silver as actual
        before=copy.deepcopy(self.client.objects)
        def rotation(*args,**kwargs):
            result=actual(*args,**kwargs)
            rotate_registry(self.fixture.registry_path,'test-v1','test-v2',B,fixtures.synthetic_backup_proof(B,'test-v2'),operator='fixture')
            return result
        with patch('src.transform.silver.validate_silver',side_effect=rotation):
            with self.assertRaises(SnapshotIntegrityError):self.fixture.run_snapshot(self.client)
        self.assertEqual(before['published/silver.json'],self.client.objects['published/silver.json'])

    def test_registry_reference_is_in_lineage_and_has_no_machine_path(self):
        p=self.pointer();m=json.loads(self.client.objects[p['manifest_key']]);ref=m['processing']['key_registry_reference']
        self.assertEqual(ref,m['lineage']['key_registry']);self.assertNotIn(str(self.fixture.root),json.dumps(ref))
        self.assertIn('src/transform/key_registry.py',m['processing']['code_sha256'])
        self.assertIn('scripts/manage_key_registry.py',m['processing']['code_sha256'])
