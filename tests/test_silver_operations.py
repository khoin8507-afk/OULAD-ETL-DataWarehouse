"""Real pipeline + synthetic MemoryS3 only; no production credentials or objects."""
import contextlib
import copy
import io
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import test_silver
from test_bronze import MemoryS3
from src.load import silver_operations as ops
from src.extract.oulad import canonical, fingerprint
from scripts.operate_silver import load_approved,receipt_journal


class OperationsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.f=test_silver.SilverTest();cls.f.setUp()
        cls.cfg=cls.f.config;cls.secret=cls.f.secret;cls.key_version='test-v1'
        with contextlib.redirect_stdout(io.StringIO()):
            old=cls.f.bronze();cls.f.run_snapshot(old)
            new=cls.f.bronze(lambda rows:rows['studentVle'][2].__setitem__(5,'4'))
            for k,v in old.objects.items():
                if k!='published/bronze.json':new.objects.setdefault(k,v);new.metadata.setdefault(k,old.metadata[k])
            with patch.object(ops,'private_workspace',return_value=cls.f.root):
                cls.acceptance=ops.build_candidate(cls.cfg,new,cls.secret,cls.key_version,cls.f.root,'candidates/silver/'+'a'*32+'/')
        cls.base_objects=copy.deepcopy(new.objects);cls.base_metadata=copy.deepcopy(new.metadata)

    @classmethod
    def tearDownClass(cls):cls.f.doCleanups()

    def setUp(self):
        self.client=MemoryS3();self.client.objects=copy.deepcopy(self.base_objects);self.client.metadata=copy.deepcopy(self.base_metadata)
        self.a=copy.deepcopy(self.acceptance)
        self.patch=patch.object(ops,'private_workspace',return_value=self.f.root);self.patch.start();self.addCleanup(self.patch.stop)

    def proposal(self):return ops.propose_publication(self.cfg,self.client,self.secret,self.key_version,self.a,self.f.root)

    def publish(self,p=None,approved=True):
        return ops.publish(self.cfg,self.client,self.secret,self.key_version,self.a,p or self.proposal(),self.f.root,approved=approved)

    def assert_rejected(self,fn):
        before=copy.deepcopy(self.client.objects)
        with self.assertRaises(ValueError):fn()
        self.assertEqual(before,self.client.objects)

    def test_candidate_has_no_canonical_new_artifacts_or_production_pointer_change(self):
        self.assertEqual(ops.get_json(self.client,self.cfg.bucket,ops.POINTER)[0],self.a['expected_previous'])
        self.assertNotIn(self.a['pointer']['manifest_key'],self.client.objects)
        self.assertIn(self.a['namespace']+self.a['pointer']['manifest_key'],self.client.objects)

    def test_candidate_verify_fresh_schema_hmac_and_rows(self):
        m,r=ops.verify_candidate(self.cfg,self.client,self.secret,self.key_version,self.a,self.f.root)
        self.assertEqual(r['metric_count'],244);self.assertEqual(len(r['schema']['tables']),7)
        self.assertEqual(m['tables']['studentVle']['sum_click'],8)

    def test_rerun_reuses_candidate_immutable_objects(self):
        keys={k:v for k,v in self.client.objects.items() if k.startswith(self.a['namespace']) and '/quality/' not in k}
        with contextlib.redirect_stdout(io.StringIO()):r=ops.build_candidate(self.cfg,self.client,self.secret,self.key_version,self.f.root,self.a['namespace'])
        self.assertEqual(r['build_mode'],'reused');self.assertTrue(all(self.client.objects[k]==v for k,v in keys.items()))

    def test_missing_explicit_approval_rejected(self):self.assert_rejected(lambda:self.publish(approved=False))

    def test_wrong_approval_action_rejected(self):
        p=self.proposal();p['action']='rollback';self.assert_rejected(lambda:self.publish(p))

    def test_approval_cannot_rebase_accepted_etag(self):
        p=self.proposal();p['expected_etag']='"changed"';self.assert_rejected(lambda:self.publish(p))

    def test_changed_acceptance_rejected(self):
        p=self.proposal();self.a['pointer']['manifest_sha256']='0'*64;self.assert_rejected(lambda:self.publish(p))

    def test_wrong_manifest_bytes_rejected(self):
        p=self.proposal();key=self.a['namespace']+self.a['pointer']['manifest_key'];self.client.objects[key]+=b' '
        self.assert_rejected(lambda:self.publish(p))

    def test_wrong_processing_fingerprint_rejected(self):
        self.a['processing_code_version']='0'*64
        self.assert_rejected(lambda:ops.verify_candidate(self.cfg,self.client,self.secret,self.key_version,self.a,self.f.root))

    def test_wrong_operation_version_rejected(self):
        p=self.proposal();p['operation_version']='0'*64;self.assert_rejected(lambda:self.publish(p))

    def test_stale_etag_rejected_before_promotion(self):
        p=self.proposal();old,_=ops.get_json(self.client,self.cfg.bucket,ops.POINTER)
        self.client.put_object(Bucket=self.cfg.bucket,Key=ops.POINTER,Body=canonical({**old,'other_writer':True}))
        self.assert_rejected(lambda:self.publish(p))

    def test_two_approved_writers_only_first_can_publish(self):
        p=self.proposal();r=self.publish(p);self.assertEqual(r['status'],'VERIFIED')
        self.assert_rejected(lambda:self.publish(p))

    def test_publication_and_separately_approved_rollback(self):
        old=ops.get_json(self.client,self.cfg.bucket,ops.POINTER)[0]
        r=self.publish();p=ops.propose_rollback(self.cfg,self.client,r)
        self.assert_rejected(lambda:ops.rollback(self.cfg,self.client,self.secret,self.key_version,r,p))
        result=ops.rollback(self.cfg,self.client,self.secret,self.key_version,r,p,approved=True)
        self.assertEqual(result['status'],'VERIFIED');self.assertEqual(ops.get_json(self.client,self.cfg.bucket,ops.POINTER)[0],old)
        self.assertIn(r['desired']['manifest_key'],self.client.objects)

    def test_rollback_stale_etag_rejected(self):
        r=self.publish();p=ops.propose_rollback(self.cfg,self.client,r)
        self.client.objects[ops.POINTER]+=b' '
        self.assert_rejected(lambda:ops.rollback(self.cfg,self.client,self.secret,self.key_version,r,p,approved=True))

    def test_candidate_write_guard_blocks_production_and_unconditional_artifact(self):
        v=ops.CandidateStore(self.client,self.cfg,self.a['namespace'])
        with self.assertRaises(ValueError):v.put_object(Bucket=self.cfg.bucket,Key='published/bronze.json',Body=b'bad')
        with self.assertRaises(ValueError):v.put_object(Bucket=self.cfg.bucket,Key=self.a['pointer']['manifest_key'],Body=b'bad')

    def test_first_publication_is_conditional_and_not_automatically_rollbackable(self):
        del self.client.objects[ops.POINTER]
        self.a['expected_previous']=self.a['expected_etag']=None
        r=self.publish();self.assertEqual(r['status'],'VERIFIED');self.assertIsNone(r['previous'])
        with self.assertRaises(ValueError):ops.propose_rollback(self.cfg,self.client,r)

    def test_wrong_storage_rejected(self):
        self.a['storage']['bucket']='different-bucket'
        self.assert_rejected(lambda:ops.verify_candidate(self.cfg,self.client,self.secret,self.key_version,self.a,self.f.root))

    def test_wrong_parquet_checksum_rejected(self):
        p=self.proposal();m=json.loads(self.client.objects[self.a['namespace']+self.a['pointer']['manifest_key']])
        self.client.objects[self.a['namespace']+m['tables']['courses']['parquet_key']]+=b'bad'
        self.assert_rejected(lambda:self.publish(p))

    def test_rollback_uses_its_own_action_approval(self):
        p=self.proposal();r=self.publish(p)
        self.assert_rejected(lambda:ops.rollback(self.cfg,self.client,self.secret,self.key_version,r,p,approved=True))

    def test_rollback_receipt_mutation_rejected(self):
        r=self.publish();p=ops.propose_rollback(self.cfg,self.client,r);r['new_etag']='"changed"'
        self.assert_rejected(lambda:ops.rollback(self.cfg,self.client,self.secret,self.key_version,r,p,approved=True))

    def test_candidate_namespace_validation(self):
        for namespace in ('','published/','candidates/silver/../','candidates/silver/'+'a'*31+'/'):
            with self.assertRaises(ValueError):ops.CandidateStore(self.client,self.cfg,namespace)

    def test_hash_pinned_evidence_input(self):
        p=self.f.root/'evidence.json';p.write_bytes(canonical(self.a))
        self.assertEqual(load_approved(p,fingerprint(self.a)),self.a)
        with self.assertRaises(ValueError):load_approved(p,'0'*64)

    def test_receipt_refuses_preexisting_file(self):
        p=self.f.root/'preexisting-receipt.json';p.write_bytes(b'keep')
        with self.assertRaises(FileExistsError):receipt_journal(p)({'status':'INTENT'})
        self.assertEqual(p.read_bytes(),b'keep')

    def test_receipt_updates_only_its_own_journal(self):
        p=self.f.root/'own-receipt.json';write=receipt_journal(p)
        write({'status':'INTENT'});write({'status':'VERIFIED'})
        self.assertEqual(json.loads(p.read_bytes())['status'],'VERIFIED')
        p.write_bytes(b'other writer')
        with self.assertRaises(ValueError):write({'status':'changed'})
        self.assertEqual(p.read_bytes(),b'other writer')

    def test_cli_help_is_repository_relative_and_needs_no_secrets(self):
        root=Path(__file__).resolve().parents[1]
        r=subprocess.run([sys.executable,'-B','-m','scripts.operate_silver','--help'],cwd=root,capture_output=True)
        self.assertEqual(r.returncode,0);self.assertIn(b'propose-rollback',r.stdout)

    def test_reuse_existing_canonical_never_rebuilds_or_changes_production(self):
        self.publish();before=copy.deepcopy(self.client.objects)
        with contextlib.redirect_stdout(io.StringIO()):r=ops.build_candidate(self.cfg,self.client,self.secret,self.key_version,self.f.root,'candidates/silver/'+'b'*32+'/')
        self.assertEqual(r['build_mode'],'reused_verified_canonical')
        self.assertTrue(all(self.client.objects[k]==v for k,v in before.items()))


if __name__=='__main__':unittest.main()
