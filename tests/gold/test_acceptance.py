"""Synthetic local artifacts only. No source OULAD, credentials, or MinIO."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
import duckdb
from registry_fixture import evidence

from src.gold import acceptance as a
from scripts import run_gold_staging as runner

ROOT=Path(__file__).resolve().parents[2]

class GoldAcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.work=Path(self.temp.name)
        self.spec=a.processing_identity(ROOT);self.silver={'dataset_version':'a'*64,'manifest_sha256':'b'*64,'processing_code_version':'c'*64,'key_version':'v1'}
        with duckdb.connect(str(self.work/'staging.duckdb')) as db:db.execute('create table fixture as select 42 as x')
        results,manifest=evidence('staging',ROOT)
        (self.work/'results.json').write_text(json.dumps(results),encoding='utf-8')
        (self.work/'dbt-manifest.json').write_text(json.dumps(manifest),encoding='utf-8')
        self.report={'status':'PASS','source_dataset':'a'*64,'source_manifest_sha256':'b'*64}
        self.sha=a.seal_acceptance(self.work,'staging.duckdb','staging',self.report,self.spec,self.silver,'results.json','dbt-manifest.json',root=ROOT)
    def verify(self,sha=None,**kw):return a.verify_acceptance(self.work,sha or self.sha,'a'*64,'b'*64,'staging',root=kw.get('root',ROOT))
    def altered(self,edit):
        p=self.work/'gold-acceptance.json';m=json.loads(p.read_text(encoding='utf-8'));edit(m);p.write_bytes(a.canonical(m));return a.checksum(p)
    def test_valid_manifest_and_deterministic_identity(self):
        m=self.verify();self.assertEqual(m['validation']['tests_passed'],38);self.assertEqual(self.spec,a.processing_identity(ROOT));self.assertFalse(Path(str(self.work/'staging.duckdb')+'.wal').exists())
    def test_modified_database_is_rejected(self):
        with (self.work/'staging.duckdb').open('ab') as f:f.write(b'tamper')
        with self.assertRaises(a.GoldSourceError):self.verify()
    def test_manifest_byte_tamper_is_rejected(self):
        with (self.work/'gold-acceptance.json').open('ab') as f:f.write(b' ')
        with self.assertRaises(a.GoldSourceError):self.verify()
    def test_wrong_manifest_approval_is_rejected(self):
        with self.assertRaises(a.GoldSourceError):self.verify('d'*64)
    def test_missing_contract_field_is_rejected(self):
        digest=self.altered(lambda m:m.pop('validation'))
        with self.assertRaises(a.GoldSourceError):self.verify(digest)
    def test_wrong_processing_fingerprint_is_rejected(self):
        digest=self.altered(lambda m:m['processing'].update(fingerprint='d'*64))
        with self.assertRaises(a.GoldSourceError):self.verify(digest)
    def test_wrong_dependency_metadata_is_rejected(self):
        digest=self.altered(lambda m:m['processing']['dependencies'].update(duckdb='0.0.0'))
        with self.assertRaises(a.GoldSourceError):self.verify(digest)
    def test_wrong_silver_snapshot_is_rejected(self):
        digest=self.altered(lambda m:m['silver'].update(dataset_version='d'*64))
        with self.assertRaises(a.GoldSourceError):self.verify(digest)
    def test_wrong_silver_manifest_is_rejected(self):
        digest=self.altered(lambda m:m['silver'].update(manifest_sha256='d'*64))
        with self.assertRaises(a.GoldSourceError):self.verify(digest)
    def test_report_and_test_evidence_are_bound(self):
        for name in ('acceptance.json','results.json','dbt-manifest.json'):
            p=self.work/name;original=p.read_bytes();p.write_bytes(original+b' ')
            with self.assertRaises(a.GoldSourceError):self.verify()
            p.write_bytes(original)
        self.verify()
    def test_missing_artifact_is_rejected(self):
        (self.work/'staging.duckdb').rename(self.work/'retained.duckdb')
        with self.assertRaises(a.GoldSourceError):self.verify()
    def test_wal_is_rejected_without_touching_db(self):
        (self.work/'staging.duckdb.wal').write_bytes(b'synthetic')
        with self.assertRaises(a.GoldSourceError):self.verify()
    def test_path_escape_is_rejected(self):
        digest=self.altered(lambda m:m['artifact'].update(file='../staging.duckdb'))
        with self.assertRaises(a.GoldSourceError):self.verify(digest)
    def test_verified_copy_is_separate_and_original_unchanged(self):
        before=a.checksum(self.work/'staging.duckdb')
        # The consumer's sibling workspace keeps the accepted database basename.
        sibling=Path(self.temp.name+'-copy');sibling.mkdir();self.addCleanup(shutil.rmtree,sibling)
        a.copy_verified_artifact(self.work,sibling/'staging.duckdb',self.sha,'a'*64,'b'*64,'staging',root=ROOT)
        with duckdb.connect(str(sibling/'staging.duckdb')) as db:db.execute('insert into fixture values (43)')
        self.assertEqual(a.checksum(self.work/'staging.duckdb'),before);self.verify()
    def test_copy_cannot_overwrite_or_mutate_accepted_workspace(self):
        with self.assertRaises(a.GoldSourceError):a.copy_verified_artifact(self.work,self.work/'staging.duckdb',self.sha,'a'*64,'b'*64,'staging',root=ROOT)
    def test_cannot_reseal_accepted_database(self):
        before={n:a.checksum(self.work/n) for n in ('staging.duckdb','gold-acceptance.json','acceptance.json')}
        with self.assertRaises(a.GoldSourceError):a.seal_acceptance(self.work,'staging.duckdb','staging',self.report,self.spec,self.silver,'results.json','dbt-manifest.json',root=ROOT)
        self.assertEqual(before,{n:a.checksum(self.work/n) for n in before})
    def test_bad_source_is_not_copied(self):
        target=self.work.parent/('uncreated-'+self.work.name)/'staging.duckdb'
        with (self.work/'staging.duckdb').open('ab') as f:f.write(b'tamper')
        with self.assertRaises(a.GoldSourceError):a.copy_verified_artifact(self.work,target,self.sha,'a'*64,'b'*64,'staging',root=ROOT)
        self.assertFalse(target.exists())
    def test_copy_refuses_another_accepted_workspace(self):
        target=Path(self.temp.name+'-accepted');target.mkdir();self.addCleanup(shutil.rmtree,target);(target/'gold-acceptance.json').write_text('synthetic accepted marker',encoding='utf-8')
        with self.assertRaises(a.GoldSourceError):a.copy_verified_artifact(self.work,target/'staging.duckdb',self.sha,'a'*64,'b'*64,'staging',root=ROOT)
    def test_failed_tests_cannot_be_sealed(self):
        p=self.work/'results.json';data=json.loads(p.read_text(encoding='utf-8'));data['results'][0]['status']='fail';p.write_text(json.dumps(data),encoding='utf-8')
        with self.assertRaises(a.GoldSourceError):a.test_evidence(self.work,'results.json','dbt-manifest.json','staging')
    def test_source_helper_changes_fingerprint_but_docs_do_not(self):
        root=self.work/'source';root.mkdir()
        for name in a.processing_files(ROOT):
            p=root/name;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/name,p)
        self.assertEqual(a.processing_identity(root),self.spec)
        (root/'README.md').write_text('synthetic unrelated documentation',encoding='utf-8');self.assertEqual(a.processing_identity(root),self.spec)
        with (root/'src/gold/sources.py').open('a',encoding='utf-8') as f:f.write('\n# synthetic code revision\n')
        self.assertNotEqual(a.processing_identity(root)['fingerprint'],self.spec['fingerprint'])
        with self.assertRaises(a.GoldSourceError):self.verify(root=root)
    def test_installed_dependency_mismatch_fails_closed(self):
        original=a.metadata.version
        with patch.object(a.metadata,'version',side_effect=lambda n:'0.0.0' if n=='duckdb' else original(n)):
            with self.assertRaises(a.GoldSourceError):self.verify()
    def test_early_configuration_failure_has_sanitized_durable_report(self):
        work=self.work/'bad-config'
        def factory(p):p.mkdir();return p
        args=['runner','--env','synthetic-missing.env','--workspace',str(work),'--expected-dataset','a'*64,'--expected-manifest-sha256','b'*64]
        with patch('sys.argv',args),patch.object(runner,'check_workspace',factory),patch.object(runner,'load_config',side_effect=ValueError('synthetic private text')),patch.object(runner,'create_client') as client:
            with self.assertRaises(ValueError):runner.main()
        report=json.loads((work/'acceptance.json').read_text(encoding='utf-8'));self.assertEqual((report['status'],report['phase'],report['error_type']),('FAIL','configuration','ValueError'));self.assertNotIn('synthetic private text',json.dumps(report));self.assertFalse(client.called);self.assertFalse((work/'gold-acceptance.json').exists())
    def test_target_path_uses_supported_environment(self):
        self.assertNotIn('target-path',json.loads((ROOT/'dbt/dbt_project.yml').read_text(encoding='utf-8')))
        for name in ('staging','dimensions','facts'):
            s=(ROOT/'scripts'/('run_gold_'+name+'.py')).read_text(encoding='utf-8');self.assertIn('DBT_TARGET_PATH',s);self.assertNotIn('OULAD_GOLD_TARGET_PATH',s)

if __name__=='__main__':unittest.main()
