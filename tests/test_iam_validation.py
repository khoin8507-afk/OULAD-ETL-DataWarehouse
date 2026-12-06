"""Tests of the live-probe implementation using an explicitly fake policy-enforcing S3."""
import io
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from dataclasses import replace
from datetime import datetime,timezone
from urllib.error import HTTPError

from botocore.exceptions import ClientError
from src.load.storage import StorageConfig
from src.load.iam import parent_policy
from src.load import iam_validation as live
from test_bronze import MemoryS3
from test_minio_iam import permits


def fail(code='AccessDenied',status=403):
    return ClientError({'Error':{'Code':code},'ResponseMetadata':{'HTTPStatusCode':status}},'SyntheticProbe')


class PolicyClient:
    def __init__(self,store,role,config,invalid=False):self.store,self.role,self.config,self.invalid=store,role,config,invalid
    def guard(self,action,key=None,prefix=None):
        if self.invalid:raise fail('SignatureDoesNotMatch')
        resource='arn:aws:s3:::oulad'+('/'+key if key is not None else '')
        if not permits(parent_policy(self.config,self.role),action,resource,prefix):raise fail()
    def get_object(self,**kw):self.guard('s3:GetObject',kw['Key']);return self.store.get_object(**kw)
    def put_object(self,**kw):self.guard('s3:PutObject',kw['Key']);return self.store.put_object(**kw)
    def delete_object(self,**kw):self.guard('s3:DeleteObject',kw['Key']);self.store.objects.pop(kw['Key'],None);return {}
    def list_objects_v2(self,**kw):
        self.guard('s3:ListBucket',prefix=kw.get('Prefix',''))
        return {'Contents':[{'Key':k} for k in self.store.objects if k.startswith(kw.get('Prefix',''))]}
    def list_buckets(self):raise fail()
    def get_bucket_versioning(self,**kw):return {}
    def close(self):pass


class LiveProbeTests(unittest.TestCase):
    def setUp(self):
        self.store=MemoryS3();self.store.put_object(Bucket='oulad',Key='published/silver.json',Body=b'{"fixture":true}')
        self.configs={r:StorageConfig('http://localhost:9000','us-east-1','oulad',{'bronze':'bronze','silver':'silver','gold':'gold'},r,'synthetic-secret') for r in ('build','publish','verify')}
    def client(self,cfg,**kw):return PolicyClient(self.store,cfg.access_key,cfg,cfg.secret_key.startswith('deliberately-invalid'))
    def test_positive_negative_cas_and_cleanup_with_fake_server(self):
        before=dict(self.store.objects)
        opener=SimpleNamespace(open=lambda *a,**kw:(_ for _ in ()).throw(HTTPError('fixture',403,'denied',{},io.BytesIO(b'{}'))))
        with patch.object(live,'create_client',side_effect=self.client),patch.object(live,'admin_denied',return_value=True),patch.object(live,'build_opener',return_value=opener):
            result=live.check_live(self.configs)
        self.assertEqual(result['status'],'PASS');self.assertTrue(all(result['checks'].values()))
        self.assertEqual(self.store.objects,before)
    def test_wrong_role_set_rejected_before_any_client(self):
        with self.assertRaises(ValueError):live.check_live({'build':self.configs['build']})
    def test_denial_helper_rejects_missing_object_as_permission_evidence(self):
        with self.assertRaises(ClientError):live.denied(lambda:(_ for _ in ()).throw(fail('NoSuchKey',404)))
    def test_denial_helper_rejects_signature_error_as_policy_evidence(self):
        with self.assertRaises(ClientError):live.denied(lambda:(_ for _ in ()).throw(fail('SignatureDoesNotMatch')))
    def test_denial_helper_rejects_an_unexpected_success(self):
        with self.assertRaises(ValueError):live.denied(lambda:{})
    def test_signed_admin_access_denied_is_checked(self):
        opener=SimpleNamespace(open=lambda *a,**kw:(_ for _ in ()).throw(HTTPError('fixture',403,'denied',{},io.BytesIO(b'{"Code":"AccessDenied"}'))))
        with patch.object(live,'build_opener',return_value=opener):self.assertTrue(live.admin_denied(self.configs['verify']))
    def test_bad_signature_is_not_claimed_as_admin_denial(self):
        opener=SimpleNamespace(open=lambda *a,**kw:(_ for _ in ()).throw(HTTPError('fixture',403,'denied',{},io.BytesIO(b'{"Code":"SignatureDoesNotMatch"}'))))
        with patch.object(live,'build_opener',return_value=opener):
            with self.assertRaises(ValueError):live.admin_denied(self.configs['verify'])
    def test_expiry_verifier_requires_real_server_denial_and_valid_parent(self):
        expired=SimpleNamespace(get_object=lambda **kw:(_ for _ in ()).throw(fail('ExpiredToken')),close=lambda:None)
        with patch.object(live,'create_client',side_effect=self.client):
            result=live.finish_expiry_probe(self.configs['verify'],expired,datetime(2000,1,1,tzinfo=timezone.utc))
        self.assertTrue(result['expired_sts_denied']);self.assertTrue(result['permanent_verifier_still_valid'])
    def test_expired_session_success_is_never_passed(self):
        expired=SimpleNamespace(get_object=lambda **kw:{},close=lambda:None)
        with self.assertRaises(ValueError):live.finish_expiry_probe(self.configs['verify'],expired,datetime(2000,1,1,tzinfo=timezone.utc))
    def test_expiry_network_failure_is_not_a_pass(self):
        expired=SimpleNamespace(get_object=lambda **kw:(_ for _ in ()).throw(OSError('synthetic')),close=lambda:None)
        with self.assertRaises(OSError):live.finish_expiry_probe(self.configs['verify'],expired,datetime(2000,1,1,tzinfo=timezone.utc))
