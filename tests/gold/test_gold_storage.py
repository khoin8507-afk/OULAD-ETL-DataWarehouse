"""Gold role binding and least-privilege policy tests; synthetic credentials only."""
import hashlib,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from src.gold.storage import policy,load_gold,canonical,decode,ROLES,CONTRACT

class GoldStorageTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        self.doc={'contract':CONTRACT,'endpoint':'http://127.0.0.1:9000','region':'us-east-1','bucket':'oulad','silver_version':'a'*64,'forbidden_admin_sha256':'f'*64,'credentials':{}}
        for n in ROLES:
            data=('GOLD_IDENTITY_ROLE=gold-'+n+'\nS3_ACCESS_KEY=synthetic-'+n+'\nS3_SECRET_KEY=synthetic-secret-'+n+'\n').encode();p=self.root/(n+'.env');p.write_bytes(data)
            self.doc['credentials'][n]={'file':str(p),'sha256':hashlib.sha256(data).hexdigest(),'access_key_sha256':hashlib.sha256(('synthetic-'+n).encode()).hexdigest()}
        self.config=self.root/'runtime.json';self.save()
        self.acl=patch('src.gold.storage.assert_private_file');self.acl.start();self.addCleanup(self.acl.stop)
        self.client=patch('src.gold.storage.create_client',return_value='synthetic-client');self.factory=self.client.start();self.addCleanup(self.client.stop)
    def save(self):self.config.write_bytes(canonical(self.doc))
    def test_three_roles_use_explicit_bound_credentials(self):
        for n in ROLES:
            c,s=load_gold(self.config,n);self.assertEqual(c.access_key,'synthetic-'+n);self.assertEqual(s,'synthetic-client');self.assertEqual(self.factory.call_args.kwargs,{'max_attempts':1})
    def test_root_identity_is_rejected(self):
        self.doc['forbidden_admin_sha256']=self.doc['credentials']['build']['access_key_sha256'];self.save()
        with self.assertRaises(ValueError):load_gold(self.config,'build')
    def test_missing_root_binding_is_rejected(self):
        self.doc.pop('forbidden_admin_sha256');self.save()
        with self.assertRaises(ValueError):load_gold(self.config,'verify')
    def test_modified_credentials_are_rejected(self):
        (self.root/'build.env').write_text('synthetic changed',encoding='utf-8')
        with self.assertRaises(ValueError):load_gold(self.config,'build')
    def test_wrong_role_is_rejected(self):
        p=self.root/'build.env';raw=p.read_bytes().replace(b'gold-build',b'gold-verify');p.write_bytes(raw);self.doc['credentials']['build']['sha256']=hashlib.sha256(raw).hexdigest();self.save()
        with self.assertRaises(ValueError):load_gold(self.config,'build')
    def test_reused_identity_is_rejected(self):
        self.doc['credentials']['verify']=self.doc['credentials']['build'];self.save()
        with self.assertRaises(ValueError):load_gold(self.config,'verify')
    def test_embedded_endpoint_credentials_are_rejected(self):
        self.doc['endpoint']='http://synthetic:synthetic@127.0.0.1:9000';self.save()
        with self.assertRaises(ValueError):load_gold(self.config,'build')
    def test_duplicate_configuration_fields_are_rejected(self):
        with self.assertRaises(ValueError):decode('{"contract":1,"contract":2}')
    def test_build_reads_only_four_approved_silver_tables(self):
        p=policy('oulad','build','a'*64);r=[r for x in p['Statement'] if x['Effect']=='Allow' and 's3:GetObject' in x['Action'] for r in x['Resource']]
        silver=[x for x in r if '/silver/' in x];self.assertEqual(len(silver),4);self.assertTrue(all('*' not in x and 'a'*64 in x for x in silver))
    def test_verifier_has_no_write_permissions(self):
        p=policy('oulad','verify','a'*64);self.assertFalse(any(x['Effect']=='Allow' and 's3:PutObject' in x['Action'] for x in p['Statement']))
