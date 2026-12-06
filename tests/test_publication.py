import json
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import patch

from botocore.exceptions import ClientError, ReadTimeoutError, EndpointConnectionError, ParamValidationError

from scripts.profile_oulad import SCHEMA
from src.extract.oulad import canonical, fingerprint
from src.load.publication import (
    get_json, publish_pointer, PublicationConflict, PublicationRetryable,
    PublicationIndeterminate, PublicationUnsupported, PublicationIntegrityError,
)
from src.load.storage import create_client, StorageConfig
from test_bronze import MemoryS3
import test_silver


def service_error(status, code):
    return ClientError({'ResponseMetadata': {'HTTPStatusCode': status}, 'Error': {'Code': code}}, 'PutObject')


class PublicationTest(unittest.TestCase):
    def setUp(self):
        self.client = MemoryS3()
        self.bucket = 'fixture'
        self.pointer = 'published/bronze.json'
        self.a, self.ak = self.manifest('a')
        self.b, self.bk = self.manifest('b')

    def manifest(self, identity):
        manifest = {'source_version': 'source', 'dataset_version': identity, 'status': 'complete',
                    'tables': {n: {'status': 'verified'} for n in SCHEMA}}
        key = 'manifests/'+identity+'.json'
        self.client.put_object(Bucket=self.bucket, Key=key, Body=canonical(manifest))
        return manifest, key

    def publish(self, manifest=None, key=None, previous=None, etag=None, **kwargs):
        return publish_pointer(self.client, self.bucket, self.pointer,
                               manifest or self.a, key or self.ak, previous, etag, **kwargs)

    def observation(self):
        return get_json(self.client, self.bucket, self.pointer)

    def test_first_publication_requires_absence(self):
        self.assertTrue(self.publish())
        original = self.observation()
        with self.assertRaises(PublicationConflict):
            self.publish(self.b, self.bk)
        self.assertEqual(self.observation(), original)

    def test_valid_etag_updates_pointer(self):
        self.publish()
        previous, etag = self.observation()
        self.assertTrue(self.publish(self.b, self.bk, previous, etag))
        self.assertEqual(self.observation()[0]['dataset_version'], 'b')

    def test_stale_etag_cannot_overwrite_equal_length_different_payload(self):
        self.publish()
        previous, etag = self.observation()
        self.publish(self.b, self.bk, previous, etag)
        current = self.observation()
        self.assertNotEqual(current[1], etag)
        with self.assertRaises(PublicationConflict):
            self.publish(self.a, self.ak, previous, etag)
        self.assertEqual(self.observation(), current)

    def test_fake_if_match_missing_object_rejected(self):
        with self.assertRaises(ClientError) as ctx:
            self.client.put_object(Bucket=self.bucket, Key='missing', Body=b'x', IfMatch='"stale"')
        self.assertEqual(ctx.exception.response['ResponseMetadata']['HTTPStatusCode'], 412)
        self.assertNotIn('missing', self.client.objects)

    def test_fake_rejects_conflicting_conditions(self):
        with self.assertRaises(ClientError):
            self.client.put_object(Bucket=self.bucket, Key='x', Body=b'x', IfMatch='"x"', IfNoneMatch='*')
        self.assertNotIn('x', self.client.objects)

    def race(self, existing):
        if existing:
            self.publish()
        previous, etag = self.observation()
        c, ck = self.manifest('c')
        barrier = threading.Barrier(2)
        def writer(pair):
            barrier.wait(timeout=10)
            try:
                self.publish(*pair, previous, etag)
                return 'won'
            except PublicationConflict:
                return 'conflict'
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(writer, [(self.b,self.bk),(c,ck)]))
        self.assertEqual(sorted(results), ['conflict','won'])
        self.assertIn(self.observation()[0]['dataset_version'], ('b','c'))

    def test_concurrent_updates_one_winner(self):
        self.race(True)

    def test_concurrent_first_publications_one_winner(self):
        self.race(False)

    def test_retry_after_conflict_requires_fresh_observation_and_validation(self):
        self.publish()
        old = self.observation()
        self.publish(self.b,self.bk,*old)
        c,ck = self.manifest('c')
        with self.assertRaises(PublicationConflict):
            self.publish(c,ck,*old)
        validations = []
        self.assertTrue(self.publish(c,ck,*self.observation(),validate_manifest=lambda m: validations.append(m)))
        self.assertEqual(validations,[c])

    def test_reuse_rechecks_observed_pointer(self):
        self.publish()
        old = self.observation()
        self.publish(self.b,self.bk,*old)
        with self.assertRaises(PublicationConflict):
            self.publish(self.a,self.ak,*old)

    def test_same_snapshot_rerun_returns_no_change(self):
        self.publish()
        with patch.object(self.client,'put_object',wraps=self.client.put_object) as put:
            self.assertFalse(self.publish(self.a,self.ak,*self.observation()))
            put.assert_not_called()

    def test_network_before_write_is_not_blindly_retried(self):
        with patch.object(self.client,'put_object',side_effect=EndpointConnectionError(endpoint_url='http://fixture')) as put:
            with self.assertRaises(PublicationRetryable): self.publish()
            self.assertEqual(put.call_count,1)
        self.assertEqual(self.observation(),(None,None))

    def test_network_after_write_readback_proves_success(self):
        original = self.client.put_object
        def lost(**kwargs):
            original(**kwargs)
            raise ReadTimeoutError(endpoint_url='http://fixture')
        with patch.object(self.client,'put_object',side_effect=lost) as put:
            self.assertTrue(self.publish())
            self.assertEqual(put.call_count,1)
        self.assertEqual(self.observation()[0]['dataset_version'],'a')

    def test_network_then_competing_writer_is_conflict(self):
        def changed(**kwargs):
            value={'source_version':'source','dataset_version':'other','manifest_key':'other','manifest_sha256':'x'}
            self.client.objects[self.pointer]=canonical(value)
            raise ReadTimeoutError(endpoint_url='http://fixture')
        with patch.object(self.client,'put_object',side_effect=changed):
            with self.assertRaises(PublicationConflict): self.publish()
        self.assertEqual(self.observation()[0]['dataset_version'],'other')

    def test_network_and_readback_failure_is_indeterminate(self):
        original=self.client.get_object
        def get(**kwargs):
            if kwargs['Key']==self.pointer:raise EndpointConnectionError(endpoint_url='http://fixture')
            return original(**kwargs)
        with patch.object(self.client,'get_object',side_effect=get),patch.object(
                self.client,'put_object',side_effect=ReadTimeoutError(endpoint_url='http://fixture')) as put:
            with self.assertRaises(PublicationIndeterminate):self.publish()
            self.assertEqual(put.call_count,1)

    def test_permission_error_remains_distinct(self):
        with patch.object(self.client,'put_object',side_effect=service_error(403,'AccessDenied')) as put:
            with self.assertRaises(ClientError) as ctx:self.publish()
            self.assertEqual(ctx.exception.response['Error']['Code'],'AccessDenied')
            self.assertEqual(put.call_count,1)
        self.assertEqual(self.observation(),(None,None))

    def test_409_is_conflict_without_retry(self):
        with patch.object(self.client,'put_object',side_effect=service_error(409,'ConditionalRequestConflict')) as put:
            with self.assertRaises(PublicationConflict):self.publish()
            self.assertEqual(put.call_count,1)

    def test_500_unknown_outcome_is_reconciled(self):
        original=self.client.put_object
        def failed(**kwargs):
            original(**kwargs)
            raise service_error(500,'InternalError')
        with patch.object(self.client,'put_object',side_effect=failed) as put:
            self.assertTrue(self.publish())
            self.assertEqual(put.call_count,1)

    def test_server_unsupported_has_no_unconditional_fallback(self):
        for error in (service_error(501,'NotImplemented'),service_error(400,'InvalidRequest'),
                      ParamValidationError(report='Unsupported conditional parameters')):
            with self.subTest(error=type(error).__name__),patch.object(self.client,'put_object',side_effect=error) as put:
                with self.assertRaises(PublicationUnsupported):self.publish()
                self.assertEqual(put.call_count,1)
                self.assertEqual(put.call_args.kwargs['IfNoneMatch'],'*')
        self.assertEqual(self.observation(),(None,None))

    def test_client_with_automatic_retries_is_rejected(self):
        self.client.meta=SimpleNamespace(service_model=SimpleNamespace(operation_model=lambda n:
            SimpleNamespace(input_shape=SimpleNamespace(members={'IfMatch':1,'IfNoneMatch':1}))),
            config=SimpleNamespace(retries={'total_max_attempts':3}))
        with self.assertRaises(PublicationUnsupported):self.publish()
        self.assertEqual(self.observation(),(None,None))

    def test_sdk_without_conditional_parameters_is_rejected(self):
        self.client.meta=SimpleNamespace(service_model=SimpleNamespace(operation_model=lambda n:
            SimpleNamespace(input_shape=SimpleNamespace(members={}))),config=SimpleNamespace(retries={'total_max_attempts':1}))
        with self.assertRaises(PublicationUnsupported):self.publish()

    def test_pointer_observation_and_etag_must_be_paired(self):
        for previous,etag in (({},None),(None,'"x"'),({},'*'),({},'unquoted')):
            with self.subTest(etag=etag),self.assertRaises(PublicationIntegrityError):
                self.publish(previous=previous,etag=etag)
        self.assertEqual(self.observation(),(None,None))

    def test_unverified_snapshot_does_not_publish(self):
        for change in ({'status':'building'},{'tables':{}},{'tables':{n:{'status':'failed'} for n in SCHEMA}}):
            bad={**self.a,**change}
            with self.assertRaises(PublicationIntegrityError):self.publish(bad)
        self.assertEqual(self.observation(),(None,None))

    def test_manifest_missing_or_changed_does_not_publish(self):
        self.client.objects[self.ak]=canonical({**self.a,'unexpected':True})
        with self.assertRaises(PublicationIntegrityError):self.publish()
        del self.client.objects[self.ak]
        with self.assertRaises(PublicationIntegrityError):self.publish()
        self.assertEqual(self.observation(),(None,None))

    def test_silver_requires_validation_callback(self):
        self.pointer='published/silver.json'
        with self.assertRaises(PublicationIntegrityError):self.publish()
        self.assertEqual(self.observation(),(None,None))

    def test_invalid_readback_is_integrity_error(self):
        def bad(**kwargs):
            self.client.objects[self.pointer]=b'not-json'
            raise ReadTimeoutError(endpoint_url='http://fixture')
        with patch.object(self.client,'put_object',side_effect=bad):
            with self.assertRaises(PublicationIntegrityError):self.publish()

    def test_client_factory_disables_retries_explicitly(self):
        config=StorageConfig('http://localhost:9000','us-east-1','fixture',{},'fake','fake')
        with patch('src.load.storage.boto3.client') as factory:
            create_client(config,max_attempts=1)
            self.assertEqual(factory.call_args.kwargs['config'].retries['total_max_attempts'],1)


class SilverPublicationIntegrationTest(unittest.TestCase):
    def fixture(self):
        fixture=test_silver.SilverTest()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        return fixture,fixture.bronze()

    def test_gx_failure_keeps_published_pointer_unchanged(self):
        fixture,client=self.fixture()
        with patch('src.transform.silver.gx_gate',side_effect=ValueError('GX fixture failure')):
            with self.assertRaises(ValueError):fixture.run_snapshot(client)
        self.assertNotIn('published/silver.json',client.objects)

    def test_competing_writer_cannot_be_overwritten_by_silver_pipeline(self):
        fixture,client=self.fixture()
        original=client.put_object
        competitor=canonical({'dataset_version':'other-writer'})
        def race(**kwargs):
            if kwargs['Key']=='published/silver.json':
                client.objects[kwargs['Key']]=competitor
            return original(**kwargs)
        with patch.object(client,'put_object',side_effect=race):
            with self.assertRaises(PublicationConflict):fixture.run_snapshot(client)
        self.assertEqual(client.objects['published/silver.json'],competitor)

    def test_silver_rerun_remains_reused_with_verified_gate(self):
        fixture,client=self.fixture()
        first=fixture.run_snapshot(client)
        pointer=client.objects['published/silver.json']
        rerun=fixture.run_snapshot(client)
        self.assertEqual((first['status'],rerun['status']),('published','reused'))
        self.assertFalse(rerun['pointer_updated'])
        self.assertEqual(client.objects['published/silver.json'],pointer)
