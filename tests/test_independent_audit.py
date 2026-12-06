"""Synthetic fixtures verify the auditor, not production acceptance numbers."""
import contextlib
import io
import sys
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'tests'))
import duckdb
import test_silver
import audit_sql as audit
from scripts.profile_oulad import SCHEMA,RELATIONS
from src.quality.metric_registry import registry
from src.quality.schema_contract import load_contract
from src.extract.bronze import get_json


class AuditorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture=test_silver.SilverTest();cls.fixture.setUp()
        cls.store=cls.fixture.bronze();cls.report=cls.fixture.run_snapshot(cls.store)
        cls.db=duckdb.connect(config={'threads':1})
        bp,_=get_json(cls.store,'oulad','published/bronze.json');bronze,_=get_json(cls.store,'oulad',bp['manifest_key'])
        sp,_=get_json(cls.store,'oulad','published/silver.json');cls.manifest,_=get_json(cls.store,'oulad',sp['manifest_key'])
        for prefix,manifest in (('b_',bronze),('s_',cls.manifest)):
            for name,t in manifest['tables'].items():
                path=cls.fixture.root/(prefix+name+'.parquet');path.write_bytes(cls.store.objects[t['parquet_key']])
                cls.db.read_parquet(str(path)).create_view(prefix+name)
        audit.typed(cls.db,SCHEMA);audit.identity(cls.db,cls.fixture.secret);audit.expected(cls.db,SCHEMA)

    @classmethod
    def tearDownClass(cls):cls.db.close();cls.fixture.doCleanups()

    def test_all_244_metrics_match_known_generated_fixture(self):
        import json
        domains=json.loads((ROOT/'config/silver_metric_registry.json').read_text(encoding='utf-8'))['source_domains']
        counts,_=audit.metrics(self.db,registry(),SCHEMA,RELATIONS,domains)
        self.assertEqual(len(counts),244)
        self.assertEqual(counts,{r['metric_id']:r['count'] for r in self.report['rules']})

    def test_all_75_expected_columns_match_valid_fixture(self):
        self.assertEqual(audit.row_differences(self.db,load_contract(ROOT/'config/silver_schema_contract.json')),{n:0 for n in SCHEMA})

    def test_hmac_checks_every_fixture_student_row(self):
        result=audit.hmac_rows(self.db,self.fixture.secret,{n:t['rows'] for n,t in self.manifest['tables'].items()})
        self.assertTrue(all(t['mismatches']==0 for t in result.values()))
        self.assertEqual(sum(t['rows'] for t in result.values()),6)

    def test_corrupt_expected_column_detected(self):
        self.db.execute('CREATE TEMP TABLE audit_original_courses AS SELECT * FROM audit_expected_courses')
        self.db.execute('CREATE OR REPLACE TEMP VIEW audit_expected_courses AS SELECT * REPLACE (module_presentation_length+1 AS module_presentation_length) FROM audit_original_courses')
        try:self.assertEqual(audit.row_differences(self.db,load_contract(ROOT/'config/silver_schema_contract.json'))['courses'],1)
        finally:
            self.db.execute('DROP VIEW audit_expected_courses');self.db.execute('CREATE TEMP VIEW audit_expected_courses AS SELECT * FROM audit_original_courses')


if __name__=='__main__':unittest.main()
