"""M4 version/lineage tests; all snapshot writes use MemoryS3 fixtures."""
import copy
import json
import shutil
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import test_silver as fixtures
from src.extract.oulad import canonical, fingerprint
from src.load.storage import ROOT
from src.transform.silver import SnapshotIntegrityError, verify_published_silver
from src.transform.versioning import (
    VersionError, build_processing, processing_files, locked_dependencies, git_provenance,
    validate_lineage,
)
from src.transform.key_registry import REGISTRY_CONTRACT


def versioning_reference():
    return {'contract':REGISTRY_CONTRACT,'registry_id':'a'*32,'key_version':'test-v1',
            'key_binding':'f'*64,'registration_event_sha256':'e'*64}


class ProcessingVersionTest(unittest.TestCase):
    def setUp(self):
        self.fixture=fixtures.SilverTest();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        self.root=self.fixture.root/'version-tree';self.root.mkdir()
        for folder in ('src','scripts','config'):
            shutil.copytree(ROOT/folder,self.root/folder,ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copyfile(ROOT/'requirements.txt',self.root/'requirements.txt')
        self.pointer={'dataset_version':'d'*64,'manifest_sha256':'e'*64}

    def spec(self):
        return build_processing(self.root,self.pointer,self.fixture.config,'test-v1','f'*64,versioning_reference())[0]

    def test_same_input_and_content_have_stable_identity(self):
        a,b=self.spec(),self.spec()
        self.assertEqual(a,b)
        self.assertEqual(fingerprint({'source_version':'c'*64,'processing':a}),
                         fingerprint({'source_version':'c'*64,'processing':b}))

    def test_absolute_location_and_timestamps_do_not_affect_identity(self):
        a=self.spec()
        root=self.fixture.root/'relocated';shutil.copytree(self.root,root)
        for p in root.rglob('*.py'):
            __import__('os').utime(p,(1000000000,1000000000))
        b=build_processing(root,self.pointer,self.fixture.config,'test-v1','f'*64,versioning_reference())[0]
        self.assertEqual(a,b)
        self.assertNotIn(str(self.root),json.dumps(a))

    def test_all_shared_helpers_and_schema_changes_are_detected(self):
        for name in ('scripts/profile_oulad.py','src/extract/bronze.py','src/extract/oulad.py',
                     'src/load/storage.py','src/transform/normalize.py','src/transform/pseudonymize.py',
                     'src/quality/silver.py','src/quality/metric_registry.py','scripts/run_silver.py'):
            before=self.spec();p=self.root/name;original=p.read_bytes()
            p.write_bytes(original+b'\n# synthetic version test\n')
            try:self.assertNotEqual(before['code_version'],self.spec()['code_version'])
            finally:p.write_bytes(original)

    def test_registry_changes_are_detected(self):
        a=self.spec();p=self.root/'config/silver_metric_registry.json'
        p.write_bytes(p.read_bytes()+b'\n')
        self.assertNotEqual(a['code_version'],self.spec()['code_version'])

    def test_schema_values_and_runtime_versions_change_identity(self):
        a=self.spec()
        with patch('src.transform.versioning.TYPES',{**__import__('src.transform.normalize',fromlist=['TYPES']).TYPES,'date':'BIGINT'}):
            b=self.spec()
        # M5: expected schema must remain independent of producer TYPES in memory.
        self.assertEqual(a['schema_sha256'],b['schema_sha256'])
        self.assertEqual(a['code_version'],b['code_version'])
        with patch('src.transform.versioning.platform.python_version',return_value='99.0.0'):
            self.assertNotEqual(a['code_version'],self.spec()['code_version'])

    def test_documents_tests_and_other_local_files_do_not_change_identity(self):
        a=self.spec()
        (self.root/'docs').mkdir();(self.root/'docs/note.md').write_text('changed documentation')
        (self.root/'.env').write_text('SYNTHETIC_SECRET=do-not-fingerprint')
        (self.root/'tests').mkdir();(self.root/'tests/test_example.py').write_text('# unrelated test')
        self.assertEqual(a,self.spec())

    def test_new_local_import_is_discovered(self):
        a=self.spec();p=self.root/'src/transform/extra_helper.py';p.write_text('VALUE=1\n')
        entry=self.root/'src/transform/normalize.py'
        entry.write_bytes(entry.read_bytes()+b'\nfrom src.transform.extra_helper import VALUE\n')
        b=self.spec()
        self.assertIn('src/transform/extra_helper.py',b['code_sha256'])
        self.assertNotEqual(a['code_version'],b['code_version'])

    def test_missing_local_dependency_fails_closed(self):
        (self.root/'src/extract/oulad.py').unlink()
        with self.assertRaises(VersionError):self.spec()

    def test_wrong_or_missing_dependency_lock_fails_closed(self):
        p=self.root/'config/silver_dependencies.lock';original=p.read_text()
        p.write_text(original+'unknown-package==1.0\n')
        with self.assertRaises(VersionError):locked_dependencies(self.root)
        p.unlink()
        with self.assertRaises((VersionError,FileNotFoundError)):self.spec()

    def test_dependency_change_requires_matching_lock_and_changes_version(self):
        a=self.spec();versions=dict(a['dependencies']);versions['duckdb']='99.0.0'
        (self.root/'config/silver_dependencies.lock').write_text(''.join(f'{k}=={v}\n' for k,v in versions.items()))
        requirements=self.root/'requirements.txt'
        requirements.write_text(requirements.read_text().replace('duckdb=='+a['dependencies']['duckdb'],'duckdb==99.0.0'))
        with patch('src.transform.versioning.dependency_versions',return_value=versions):b=self.spec()
        self.assertNotEqual(a['code_version'],b['code_version'])

    def test_git_records_dirty_state_without_exposing_paths(self):
        responses=[Mock(returncode=0,stdout=str(self.root).encode()),Mock(returncode=0,stdout=b'1'*40+b'\n'),
                   Mock(returncode=0,stdout=b'?? synthetic-file\0')]
        with patch('src.transform.versioning.subprocess.run',side_effect=responses):result=git_provenance(self.root)
        self.assertEqual(result,{'commit':'1'*40,'working_tree':'dirty','scope':'repository-including-untracked'})
        self.assertNotIn('synthetic-file',json.dumps(result))

    def test_git_unavailable_or_wrong_repository_is_rejected(self):
        for response in (Mock(returncode=1,stdout=b''),Mock(returncode=0,stdout=b'/wrong/repository')):
            with patch('src.transform.versioning.subprocess.run',return_value=response):
                with self.assertRaises(VersionError):git_provenance(self.root)


class SnapshotLineageTest(unittest.TestCase):
    def setUp(self):
        self.fixture=fixtures.SilverTest();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        self.client=self.fixture.bronze();self.fixture.run_snapshot(self.client)

    def alter_manifest(self,change):
        pointer=json.loads(self.client.objects['published/silver.json'])
        m=json.loads(self.client.objects[pointer['manifest_key']]);change(m)
        self.client.objects[pointer['manifest_key']]=canonical(m)
        pointer['manifest_sha256']=fingerprint(m)
        self.client.objects['published/silver.json']=canonical(pointer)

    def reject(self):
        before=copy.deepcopy(self.client.objects)
        with self.assertRaises(SnapshotIntegrityError):
            verify_published_silver(self.fixture.config,self.client,self.fixture.secret,'test-v1')
        self.assertEqual(before,self.client.objects)

    def test_new_manifest_has_complete_consistent_lineage(self):
        p=json.loads(self.client.objects['published/silver.json']);m=json.loads(self.client.objects[p['manifest_key']])
        self.assertEqual(m['processing']['contract'],'oulad-silver-v4')
        self.assertEqual(m['lineage']['bronze'],m['input'])
        self.assertEqual(m['lineage']['processing_code_version'],m['processing']['code_version'])
        self.assertEqual(m['lineage']['hmac_key_version'],'test-v1')
        self.assertIn('config/silver_dependencies.lock',m['processing']['code_sha256'])

    def test_new_processing_cannot_downgrade_to_legacy_to_skip_lineage(self):
        p=json.loads(self.client.objects['published/silver.json']);m=json.loads(self.client.objects[p['manifest_key']])
        m['processing']['contract']='oulad-silver-v1';m.pop('lineage')
        with self.assertRaises(VersionError):validate_lineage(m)

    def test_missing_lineage_or_each_required_lineage_field_rejected(self):
        original=copy.deepcopy(self.client.objects)
        p=json.loads(original['published/silver.json']);m=json.loads(original[p['manifest_key']])
        changes=[lambda x:x.pop('lineage')]+[lambda x,key=k:x['lineage'].pop(key) for k in m['lineage']]
        for change in changes:
            self.client.objects=copy.deepcopy(original);self.alter_manifest(change);self.reject()

    def test_wrong_lineage_and_missing_processing_components_rejected(self):
        original=copy.deepcopy(self.client.objects)
        for change in (lambda m:m['lineage'].update(schema_version='wrong'),
                       lambda m:m['lineage']['git'].update(commit='not-a-commit'),
                       lambda m:m['lineage']['bronze'].update(dataset_version='0'*64),
                       lambda m:m['processing'].pop('dependencies'),
                       lambda m:m['processing'].update(code_version='0'*64)):
            self.client.objects=copy.deepcopy(original);self.alter_manifest(change);self.reject()

    def test_bronze_manifest_changed_or_missing_rejected_without_writes(self):
        p=json.loads(self.client.objects['published/bronze.json']);key=p['manifest_key']
        original=copy.deepcopy(self.client.objects)
        for missing in (False,True):
            self.client.objects=copy.deepcopy(original)
            if missing:self.client.objects.pop(key)
            else:self.client.objects[key]+=b'\n'
            self.reject()

    def test_missing_or_wrong_lineage_fails_rerun_without_pointer_update(self):
        self.alter_manifest(lambda m:m.pop('lineage'))
        before={k:v for k,v in self.client.objects.items() if not k.startswith('quality/')}
        with self.assertRaises(SnapshotIntegrityError):self.fixture.run_snapshot(self.client)
        self.assertEqual(before,{k:v for k,v in self.client.objects.items() if not k.startswith('quality/')})

    def test_changed_helper_builds_distinct_fixture_snapshot_not_reused(self):
        p=json.loads(self.client.objects['published/silver.json'])
        root=self.fixture.root/'changed-code';root.mkdir()
        for folder in ('src','scripts','config'):shutil.copytree(ROOT/folder,root/folder)
        shutil.copyfile(ROOT/'requirements.txt',root/'requirements.txt')
        helper=root/'scripts/profile_oulad.py';helper.write_bytes(helper.read_bytes()+b'\n# changed helper fixture\n')
        with patch('src.transform.silver.ROOT',root):result=self.fixture.run_snapshot(self.client)
        self.assertEqual(result['status'],'published')
        self.assertNotEqual(result['dataset_version'],p['dataset_version'])

    def test_processing_change_mid_run_blocks_publication(self):
        from src.transform.versioning import build_processing as real_build
        client=self.fixture.bronze();before=copy.deepcopy(client.objects);calls=[]
        def changed(*args):
            spec,domains=real_build(*args);calls.append(True)
            if len(calls)>1:spec['code_version']='0'*64
            return spec,domains
        with patch('src.transform.silver.build_processing',side_effect=changed):
            with self.assertRaises(SnapshotIntegrityError):self.fixture.run_snapshot(client)
        self.assertNotIn('published/silver.json',client.objects)
        self.assertTrue(all(client.objects[k]==v for k,v in before.items()))

    def test_git_commit_change_does_not_change_dataset_or_rewrite_creator(self):
        first=json.loads(self.client.objects['published/silver.json'])
        result=self.fixture.run_snapshot(self.client,git={
            'commit':'2'*40,'working_tree':'clean','scope':'repository-including-untracked'})
        self.assertEqual(result['dataset_version'],first['dataset_version'])
        self.assertEqual(result['status'],'reused')
        m=json.loads(self.client.objects[first['manifest_key']])
        self.assertEqual(m['lineage']['git']['commit'],'1'*40)
        self.assertEqual(result['git']['commit'],'2'*40)

    def test_historical_v1_snapshot_verifies_without_fabricating_lineage(self):
        from src.quality.metric_registry import REGISTRY_PATH,registry,LEGACY_CONTRACT,status
        pointer=json.loads(self.client.objects['published/silver.json'])
        m=json.loads(self.client.objects[pointer['manifest_key']]);spec=m['processing']
        document=json.loads(REGISTRY_PATH.read_text(encoding='utf-8'))
        old={k:spec[k] for k in ('duckdb','key_version','key_binding','input_manifest_sha256',
                                'silver_prefix','imd_mapping','multiplicity','domain_sha256')}
        old.update(contract='oulad-silver-v1',code_sha256=document['legacy_producer_sha256'])
        m['processing']=old;m.pop('lineage')
        m['quality'].pop('schema_validation',None)
        old_rules=registry(LEGACY_CONTRACT)
        m['quality']['rules']=[{'rule':old_rules[r['metric_id']]['rule'],
            'table':old_rules[r['metric_id']]['table'],'severity':old_rules[r['metric_id']]['severity'],
            'count':r['count'],'status':status(r['count'],old_rules[r['metric_id']]['severity'])}
            for r in m['quality']['rules'] if r['metric_id'] in old_rules]
        gx=m['quality']['gx'];m['quality']['gx']={k:gx[k] for k in ('engine','version','success','error_count')}
        m['quality']['gx']['checked_rule_metrics']=232
        version=fingerprint({'source_version':m['source_version'],'processing':old})
        m['dataset_version']=version
        for name,t in m['tables'].items():
            key=f'silver/dataset_version={version}/table={name}/part-00000.parquet'
            self.client.objects[key]=self.client.objects[t['parquet_key']];t['parquet_key']=key
        key=f'manifests/dataset_version={version}/silver.json'
        self.client.objects[key]=canonical(m)
        self.client.objects['published/silver.json']=canonical({
            'source_version':m['source_version'],'dataset_version':version,'manifest_key':key,'manifest_sha256':fingerprint(m)})
        before=copy.deepcopy(self.client.objects)
        result=verify_published_silver(self.fixture.config,self.client,self.fixture.secret,'test-v1')
        self.assertEqual(result['status'],'reused')
        self.assertEqual(before,self.client.objects)
        self.assertNotIn('lineage',json.loads(self.client.objects[key]))
