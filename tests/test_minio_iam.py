"""Synthetic IAM contract/bootstrap tests. They do NOT prove MinIO server enforcement."""
import copy
import fnmatch
import hashlib
import json
import os
import tempfile
import shutil
from uuid import uuid4
from contextlib import contextmanager

@contextmanager
def fixture_directory():
    p=Path(tempfile.gettempdir())/("oulad-iam-fixture-"+uuid4().hex)
    p.mkdir()
    try:yield str(p)
    finally:shutil.rmtree(p)

import unittest
from pathlib import Path
from unittest.mock import patch
from dataclasses import replace

from src.load.storage import StorageConfig,load_config
from src.load.credentials import credentials,runtime_values
from src.load.iam import parent_policy,BronzeCandidateStore,CONTRACT
from src.load import minio_admin
from test_bronze import MemoryS3


def permits(policy,action,resource,prefix=None):
    matches=[]
    for rule in policy['Statement']:
        if not any(fnmatch.fnmatchcase(action,a) for a in rule['Action']):continue
        if not any(fnmatch.fnmatchcase(resource,r) for r in rule['Resource']):continue
        cond=rule.get('Condition',{}).get('StringLike',{}).get('s3:prefix')
        if cond is not None and (prefix is None or not any(fnmatch.fnmatchcase(prefix,p) for p in cond)):continue
        matches.append(rule['Effect'])
    return 'Deny' not in matches and 'Allow' in matches


class Missing(Exception):
    def __init__(self,code):self.code=code


class AdminFixture:
    def __init__(self):self.users={};self.policies={};self.events=[]
    def user_info(self,name):
        if name not in self.users:raise Missing('XMinioAdminNoSuchUser')
        return json.dumps(self.users[name])
    def policy_info(self,name):
        if name not in self.policies:raise Missing('XMinioAdminNoSuchPolicy')
        return json.dumps(self.policies[name])
    def policy_add(self,name,*,policy):self.policies[name]=policy;self.events.append('policy_add')
    def user_add(self,name,secret):self.users[name]={'status':'enabled','policyName':'','memberOf':[]};self.events.append('user_add')
    def policy_set(self,name,*,user):self.users[user]['policyName']=name;self.events.append('policy_set')
    def user_disable(self,name):self.users[name]['status']='disabled';self.events.append('user_disable')


class IAMContractTest(unittest.TestCase):
    def setUp(self):
        self.config=StorageConfig('http://127.0.0.1:9000','us-east-1','oulad',{'bronze':'bronze','silver':'silver','gold':'gold'},'synthetic','synthetic')
    def policy(self,role):return parent_policy(self.config,role)
    def object(self,name):return 'arn:aws:s3:::oulad/'+name

    def test_build_can_write_candidates(self):
        for layer in ('bronze','silver'):
            self.assertTrue(permits(self.policy('build'),'s3:PutObject',self.object('candidates/'+layer+'/x/file')))
    def test_build_cannot_write_production_or_gold(self):
        for key in ('published/silver.json','published/bronze.json','silver/x','bronze/x','manifests/x','gold/x'):
            self.assertFalse(permits(self.policy('build'),'s3:PutObject',self.object(key)))
    def test_verify_reads_published_snapshot(self):
        for key in ('published/silver.json','silver/x','bronze/x','manifests/dataset_version=x/silver.json'):
            self.assertTrue(permits(self.policy('verify'),'s3:GetObject',self.object(key)))
    def test_verify_cannot_write_or_delete_even_in_test_namespace(self):
        for op in ('s3:PutObject','s3:DeleteObject'):
            for key in ('published/silver.json','_checks/fa-m2/x','candidates/silver/x'):
                self.assertFalse(permits(self.policy('verify'),op,self.object(key)))
    def test_publication_scope_excludes_bronze_and_gold(self):
        self.assertTrue(permits(self.policy('publish'),'s3:PutObject',self.object('published/silver.json')))
        for key in ('published/bronze.json','bronze/x','gold/x','manifests/dataset_version=x/bronze.json'):
            self.assertFalse(permits(self.policy('publish'),'s3:PutObject',self.object(key)))
    def test_production_delete_is_never_allowed(self):
        for role in ('build','publish','verify'):
            self.assertFalse(permits(self.policy(role),'s3:DeleteObject',self.object('silver/x')))
    def test_no_runtime_admin_or_other_bucket_access(self):
        for role in ('build','publish','verify'):
            self.assertFalse(permits(self.policy(role),'admin:ListUsers','*'))
            self.assertFalse(permits(self.policy(role),'s3:GetObject','arn:aws:s3:::other/silver/x'))
            self.assertFalse(permits(self.policy(role),'s3:ListAllMyBuckets','*'))
    def test_list_bucket_is_prefix_limited(self):
        p=self.policy('verify');bucket='arn:aws:s3:::oulad'
        self.assertTrue(permits(p,'s3:ListBucket',bucket,'silver/'))
        self.assertFalse(permits(p,'s3:ListBucket',bucket,''))
        self.assertFalse(permits(p,'s3:ListBucket',bucket,'gold/'))
    def test_test_cleanup_is_limited_to_test_prefixes(self):
        self.assertTrue(permits(self.policy('build'),'s3:DeleteObject',self.object('_checks/l2/x')))
        self.assertTrue(permits(self.policy('publish'),'s3:DeleteObject',self.object('_checks/fa-m2/x')))
        self.assertFalse(permits(self.policy('publish'),'s3:DeleteObject',self.object('_checks/l2/x')))
    def test_no_allow_all_action_or_global_resource(self):
        for role in ('build','publish','verify'):
            for stmt in self.policy(role)['Statement']:
                if stmt['Effect']=='Allow':
                    self.assertNotIn('*',stmt['Resource']);self.assertFalse(any('*' in a for a in stmt['Action']))
    def test_policy_reproduces_for_same_configuration(self):self.assertEqual(self.policy('build'),self.policy('build'))
    def test_policy_uses_configured_bucket_and_prefixes(self):
        cfg=replace(self.config,bucket='different',prefixes={'bronze':'raw-zone','silver':'typed-zone','gold':'marts'})
        p=parent_policy(cfg,'verify');self.assertTrue(permits(p,'s3:GetObject','arn:aws:s3:::different/typed-zone/x'))
        self.assertFalse(permits(p,'s3:GetObject',self.object('silver/x')))
    def test_iam_does_not_claim_to_enforce_if_match(self):self.assertNotIn('IfMatch',json.dumps(self.policy('publish')))
    def test_invalid_role_rejected(self):
        with self.assertRaises(ValueError):self.policy('admin')
    def test_bronze_candidate_redirects_pointer_and_artifacts(self):
        fake=MemoryS3();ns='candidates/bronze/'+'a'*32+'/'
        store=BronzeCandidateStore(fake,self.config,ns)
        store.put_object(Bucket='oulad',Key='published/bronze.json',Body=b'{}',IfNoneMatch='*')
        self.assertNotIn('published/bronze.json',fake.objects);self.assertIn(ns+'published/bronze.json',fake.objects)
    def test_bronze_candidate_rejects_other_layer_and_unconditional_artifact(self):
        store=BronzeCandidateStore(MemoryS3(),self.config,'candidates/bronze/'+'a'*32+'/')
        for key in ('published/silver.json','gold/x','bronze/x'):
            with self.assertRaises(ValueError):store.put_object(Bucket='oulad',Key=key,Body=b'{}')


class CredentialBoundaryTest(unittest.TestCase):
    def values(self,**updates):return {'S3_IDENTITY_ROLE':'build','S3_ACCESS_KEY':'synthetic-user','S3_SECRET_KEY':'synthetic-secret',**updates}
    def test_valid_role_bound_credentials(self):self.assertEqual(credentials(self.values(),'build')[:2],('synthetic-user','synthetic-secret'))
    def test_missing_credentials_do_not_use_root(self):
        with self.assertRaises(ValueError):credentials({'MINIO_ROOT_USER':'root-test','MINIO_ROOT_PASSWORD':'root-test-secret'},'build')
    def test_root_variables_rejected_even_with_explicit_runtime_credentials(self):
        with patch.dict(os.environ,{},clear=True),patch('src.load.storage.dotenv_values',return_value=self.values(MINIO_ROOT_USER='root-test')):
            with self.assertRaises(ValueError):load_config()
    def test_role_confusion_rejected(self):
        for role in ('publish','verify','admin',''):
            with self.assertRaises(ValueError):credentials(self.values(),role)
    def test_partial_credentials_rejected(self):
        for field in ('S3_ACCESS_KEY','S3_SECRET_KEY'):
            with self.assertRaises(ValueError):credentials(self.values(**{field:''}),'build')
    def test_whitespace_not_trimmed_to_accept_credentials(self):
        for field in ('S3_ACCESS_KEY','S3_SECRET_KEY'):
            with self.assertRaises(ValueError):credentials(self.values(**{field:' value '}),'build')
    def test_expired_credentials_rejected_locally(self):
        with self.assertRaises(ValueError):credentials(self.values(S3_CREDENTIALS_EXPIRES_UTC='2000-01-01T00:00:00Z'),'build')
    def test_malformed_or_naive_expiry_rejected(self):
        for value in ('bad','2100-01-01T00:00:00'):
            with self.assertRaises(ValueError):credentials(self.values(S3_CREDENTIALS_EXPIRES_UTC=value),'build')
    def test_runtime_values_never_search_admin_environment(self):
        with patch.dict(os.environ,{},clear=True),patch('src.load.credentials.dotenv_values',return_value={'OULAD_RAW_DIR':'data/raw'}) as read:
            self.assertEqual(runtime_values(Path('runtime-only.env')),{'OULAD_RAW_DIR':'data/raw'})
            read.assert_called_once_with(Path('runtime-only.env'),interpolate=False)
    def test_explicit_external_file_is_role_bound_and_acl_checked(self):
        with fixture_directory() as d:
            p=Path(d)/'build.env';p.write_text('S3_IDENTITY_ROLE=build\nS3_ACCESS_KEY=fixture\nS3_SECRET_KEY=fixture-secret\n')
            with patch('src.load.private_config.assert_private_file') as check:
                self.assertEqual(credentials({'S3_BUILD_CREDENTIALS_FILE':str(p),'S3_BUILD_ACCESS_KEY_SHA256':hashlib.sha256(b'fixture').hexdigest()},'build')[0],'fixture');check.assert_called_once_with(p)
    def test_unreadable_external_file_does_not_fallback_inline(self):
        with self.assertRaises(ValueError):credentials(self.values(S3_BUILD_CREDENTIALS_FILE='missing/credential.env'),'build')
    def test_forbidden_administrator_binding_rejected(self):
        with self.assertRaises(ValueError):credentials(self.values(S3_FORBIDDEN_ADMIN_ACCESS_KEY_SHA256=hashlib.sha256(b'synthetic-user').hexdigest()),'build')


class BootstrapContractTest(unittest.TestCase):
    def setUp(self):
        self.root=Path(tempfile.gettempdir())/('oulad-iam-bootstrap-'+uuid4().hex);self.root.mkdir();self.addCleanup(shutil.rmtree,self.root)
        self.config=StorageConfig('http://localhost:9000','us-east-1','oulad',{'bronze':'bronze','silver':'silver','gold':'gold'},'fixture-admin','fixture-admin-secret')
        def reserve(directory,name,kind):
            p=Path(directory)/name;p.parent.mkdir(parents=True,exist_ok=True);p.open('xb').close();return p
        self.patch=patch.object(minio_admin,'reserve',side_effect=reserve);self.patch.start();self.addCleanup(self.patch.stop)
        self.plan=minio_admin.prepare(self.config,self.root/'admin',self.root/'runtime');self.admin=AdminFixture()
    def test_prepare_is_private_and_does_not_call_admin(self):
        self.assertEqual(self.admin.events,[]);self.assertEqual(set(self.plan['identities']),{'build','publish','verify'})
        self.assertNotIn(self.config.secret_key,json.dumps(self.plan))
    def test_create_three_users_with_exact_policies(self):
        r=minio_admin.apply(self.config,self.admin,self.plan);self.assertEqual(len(self.admin.users),3)
        self.assertEqual(r['status'],'IDENTITIES_CREATED_PENDING_LIVE_VERIFICATION')
    def test_existing_identity_is_not_rotated(self):
        key=self.plan['identities']['build']['access_key'];self.admin.users[key]={'status':'enabled','policyName':'foreign'}
        with self.assertRaises(ValueError):minio_admin.apply(self.config,self.admin,self.plan)
        self.assertEqual(self.admin.events,[])
    def test_changed_existing_policy_not_overwritten(self):
        item=self.plan['identities']['build'];self.admin.policies[item['policy_name']]={'bad':'policy'}
        with self.assertRaises(ValueError):minio_admin.apply(self.config,self.admin,self.plan)
        self.assertEqual(self.admin.events,[])
    def test_changed_role_policy_is_rejected(self):
        self.plan['identities']['build']['policy']['Statement'].append({'Effect':'Allow','Action':['s3:*'],'Resource':['*']})
        with self.assertRaises(ValueError):minio_admin.apply(self.config,self.admin,self.plan)
        self.assertEqual(self.admin.events,[])
    def test_changed_private_credentials_are_rejected(self):
        item=self.plan['identities']['build'];Path(item['credential_file']).write_text('changed')
        with self.assertRaises(ValueError):minio_admin.apply(self.config,self.admin,self.plan)
        self.assertNotIn('user_add',self.admin.events)
    def test_unknown_or_missing_roles_rejected(self):
        del self.plan['identities']['verify']
        with self.assertRaises(ValueError):minio_admin.apply(self.config,self.admin,self.plan)
    def test_rollback_disables_only_owned_users_no_data_delete(self):
        minio_admin.apply(self.config,self.admin,self.plan)
        r=minio_admin.disable_created_identities(self.config,self.admin,self.plan)
        self.assertTrue(all(u['status']=='disabled' for u in self.admin.users.values()));self.assertFalse(r['root_fallback_enabled'])
    def test_rollback_does_not_touch_a_modified_identity(self):
        minio_admin.apply(self.config,self.admin,self.plan);key=self.plan['identities']['verify']['access_key'];self.admin.users[key]['policyName']='foreign'
        before=list(self.admin.events)
        with self.assertRaises(ValueError):minio_admin.disable_created_identities(self.config,self.admin,self.plan)
        self.assertEqual(self.admin.events,before)
    def test_duplicate_prepare_does_not_overwrite_files(self):
        before=(self.root/'runtime/build.env').read_bytes()
        with self.assertRaises(FileExistsError):minio_admin.prepare(self.config,self.root/'admin',self.root/'runtime')
        self.assertEqual((self.root/'runtime/build.env').read_bytes(),before)
    def test_runtime_configuration_contains_no_administrative_credentials(self):
        content=minio_admin.runtime_configuration(self.config,self.plan,{'HMAC_KEY_FILE':'external/key','HMAC_KEY_VERSION':'v1'})
        self.assertNotIn(self.config.secret_key.encode(),content)
        self.assertNotIn(b'MINIO_ROOT_PASSWORD',content)
        self.assertNotIn(b'S3_SECRET_KEY=',content)
        self.assertIn(b'S3_BUILD_ACCESS_KEY_SHA256',content)
