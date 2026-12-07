"""Wrong-set and changed-definition negative tests for FG-M1. Synthetic evidence only."""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from registry_fixture import evidence
import test_acceptance as acceptance_fixture
from src.gold import acceptance
from registry_fixture import evidence
from src.gold.test_contract import validate_required_tests,load_registry
from src.gold.sources import GoldSourceError
ROOT=Path(__file__).resolve().parents[2]

class RequiredGoldTestContractTests(unittest.TestCase):
    def setUp(self):self.results,self.manifest=evidence('kpis',ROOT)
    def verify(self):return validate_required_tests(self.results,self.manifest,'kpis',ROOT)
    def test_valid_exact_set(self):self.assertEqual(len(self.verify()['test_ids']),16)
    def test_empty_is_rejected(self):
        self.results['results']=[]
        with self.assertRaises(GoldSourceError):self.verify()
    def test_missing_is_rejected(self):
        self.results['results'].pop()
        with self.assertRaises(GoldSourceError):self.verify()
    def test_extra_is_rejected(self):
        self.results['results'].append({'unique_id':'test.synthetic.extra','status':'pass'})
        with self.assertRaises(GoldSourceError):self.verify()
    def test_duplicate_is_rejected(self):
        self.results['results'][0]=deepcopy(self.results['results'][1])
        with self.assertRaises(GoldSourceError):self.verify()
    def test_same_count_unrelated_set_is_rejected(self):
        ids=['test.synthetic.unrelated_'+str(i) for i in range(16)];self.results['results']=[{'unique_id':i,'status':'pass'} for i in ids];self.manifest['nodes']={n:{'unique_id':n,'resource_type':'test'} for n in ids}
        with self.assertRaises(GoldSourceError):self.verify()
    def test_single_substitution_with_same_count_is_rejected(self):
        self.results['results'][0]['unique_id']='test.synthetic.substitute'
        with self.assertRaises(GoldSourceError):self.verify()
    def test_changed_sql_is_rejected(self):
        self.manifest['nodes'][self.results['results'][0]['unique_id']]['raw_code']='select 1 where false'
        with self.assertRaises(GoldSourceError):self.verify()
    def test_changed_severity_is_rejected(self):
        self.manifest['nodes'][self.results['results'][0]['unique_id']]['config']['severity']='WARN'
        with self.assertRaises(GoldSourceError):self.verify()
    def test_changed_dependency_is_rejected(self):
        self.manifest['nodes'][self.results['results'][0]['unique_id']]['depends_on']['nodes']=[]
        with self.assertRaises(GoldSourceError):self.verify()
    def test_changed_arguments_is_rejected(self):
        n=next(n for n,v in self.manifest['nodes'].items() if v.get('test_metadata'));self.manifest['nodes'][n]['test_metadata']['kwargs']['model']='unrelated'
        with self.assertRaises(GoldSourceError):self.verify()
    def test_changed_macro_is_rejected(self):
        next(iter(self.manifest['macros'].values()))['macro_sql']='select 1'
        with self.assertRaises(GoldSourceError):self.verify()
    def test_missing_node_is_rejected(self):
        self.manifest['nodes'].pop(self.results['results'][0]['unique_id'])
        with self.assertRaises(GoldSourceError):self.verify()
    def test_failed_result_is_rejected(self):
        self.results['results'][0]['status']='fail'
        with self.assertRaises(GoldSourceError):self.verify()
    def test_stage_substitution_is_rejected(self):
        with self.assertRaises(GoldSourceError):validate_required_tests(self.results,self.manifest,'marts',ROOT)
    def test_all_stage_contracts_nonempty_and_named(self):
        r=load_registry(ROOT);self.assertEqual([len(v) for v in r['stages']['facts']],[20,79]);self.assertEqual(len(r['stages']['warehouse'][0]),110)
    def test_missing_macro_is_rejected(self):
        self.manifest['macros'].pop(next(iter(self.manifest['macros'])))
        with self.assertRaises(GoldSourceError):self.verify()

class RequiredContractAcceptanceBoundaryTests(unittest.TestCase):
    def test_seal_refuses_same_count_wrong_ids(self):
        f=acceptance_fixture.GoldAcceptanceTests('test_valid_manifest_and_deterministic_identity');f.setUp();self.addCleanup(f.doCleanups)
        target=f.work/'new';target.mkdir()
        import shutil
        shutil.copyfile(f.work/'staging.duckdb',target/'staging.duckdb')
        r,m=evidence('staging',ROOT);r['results'][0]['unique_id']='test.synthetic.wrong';(target/'r.json').write_text(json.dumps(r),encoding='utf-8');(target/'m.json').write_text(json.dumps(m),encoding='utf-8')
        with self.assertRaises(GoldSourceError):acceptance.seal_acceptance(target,'staging.duckdb','staging',f.report,f.spec,f.silver,'r.json','m.json',root=ROOT)
        self.assertFalse((target/'gold-acceptance.json').exists())
    def test_verify_refuses_rehashed_wrong_test_definition(self):
        f=acceptance_fixture.GoldAcceptanceTests('test_valid_manifest_and_deterministic_identity');f.setUp();self.addCleanup(f.doCleanups)
        path=f.work/'dbt-manifest.json';m=json.loads(path.read_text(encoding='utf-8'));node=next(n for n in m['nodes'].values() if n['resource_type']=='test');node['raw_code']='select 1 where false';path.write_text(json.dumps(m),encoding='utf-8')
        ap=f.work/'gold-acceptance.json';a=json.loads(ap.read_text(encoding='utf-8'));a['validation']['manifest_sha256']=acceptance.checksum(path);ap.write_bytes(acceptance.canonical(a))
        with self.assertRaises(GoldSourceError):f.verify(acceptance.checksum(ap))
