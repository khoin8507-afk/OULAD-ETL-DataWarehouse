"""Synthetic in-memory fact tests; imports fixture setup, never runs old suites."""
from pathlib import Path
import unittest
import test_dimensions as dimension_fixture
ROOT=Path(__file__).resolve().parents[2]
FACTS=('fact_enrollment','fact_activity_daily')

class FactTests(unittest.TestCase):
    def setUp(self):
        self.f=dimension_fixture.DimensionTests('test_grain_keys_relationship_and_source_mapping');self.f.setUp();self.addCleanup(self.f.doCleanups);self.db=self.f.db
        self.db.execute('alter table stg_student_registration add column code_module varchar')
        self.db.execute('alter table stg_student_registration add column code_presentation varchar')
        self.db.execute('alter table stg_student_registration add column registration_date_unknown boolean')
        self.db.execute("update stg_student_registration set code_module=case when date_registration=-8 then 'AAA' else 'BBB' end,code_presentation=case when date_registration=-8 then '2013J' else '2014J' end,registration_date_unknown=(date_registration is null)")
        self.db.execute('alter table stg_student_vle add column sum_click bigint')
        self.db.execute('alter table stg_student_vle add column eligible_day boolean')
        self.db.execute("update stg_student_vle set sum_click=2,eligible_day=(date>=0 and student_key=repeat('a',64))")
        self.db.execute("insert into stg_student_vle select * from stg_student_vle where code_module='AAA' and date=0")
        self.db.execute("insert into stg_student_vle select student_key,date,code_module,code_presentation,id_site,3,eligible_day from stg_student_vle where code_module='AAA' and date=0 limit 1")
        self.build()
    def build(self):
        for n in FACTS:self.db.execute('create or replace table '+n+' as '+self.f.render(ROOT/'dbt/models/facts'/(n+'.sql')))
    def check(self,name):return self.db.execute(self.f.render(ROOT/'dbt/tests'/name)).fetchall()
    def test_grain_fk_and_full_source_mapping(self):
        for p in (ROOT/'dbt/tests').glob('fact_*.sql'):self.assertEqual(self.check(p.name),[])
    def test_sum_and_count_preserve_exact_duplicates(self):
        self.assertEqual(self.db.execute('select count(*),sum(clicks),sum(source_row_count) from fact_activity_daily').fetchone(),(6,17,8))
        self.assertEqual(self.db.execute('select clicks,source_row_count from fact_activity_daily where student_key=repeat(\'a\',64) and relative_day=0').fetchone(),(7,3))
    def test_null_negative_and_ineligible_rows_are_kept(self):
        self.assertEqual(self.db.execute('select count(*) from fact_enrollment').fetchone()[0],3)
        self.assertEqual(self.db.execute('select count(*) from fact_enrollment where date_registration is null and registration_date_unknown').fetchone()[0],1)
        self.assertEqual(self.db.execute('select date_registration from fact_enrollment where date_registration<0').fetchone()[0],-8)
        self.assertEqual(self.db.execute('select count(*) from fact_activity_daily where relative_day<0').fetchone()[0],1)
        self.assertEqual(self.db.execute('select count(*) from fact_activity_daily where not eligible_day').fetchone()[0],2)
    def test_rerun_with_reordered_source_is_identical(self):
        before={n:self.db.execute('select * from '+n+' order by all').fetchall() for n in FACTS}
        self.db.execute('create or replace table stg_student_vle as select * from stg_student_vle order by all desc');self.build()
        self.assertEqual(before,{n:self.db.execute('select * from '+n+' order by all').fetchall() for n in FACTS})
    def test_wrong_resource_course_is_detected(self):
        self.db.execute("update fact_activity_daily set course_key=(select course_key from dim_course where code_module='BBB') where relative_day<0")
        self.assertIn(('resource_course_mismatch',),self.check('fact_invariants.sql'))
    def test_duplicate_pk_is_detected(self):
        self.db.execute('insert into fact_enrollment select * from fact_enrollment limit 1')
        self.assertIn(('enrollment_pk',),self.check('fact_grain.sql'))
    def test_conflicting_source_eligibility_is_rejected(self):
        self.db.execute("update stg_student_vle set eligible_day=false where code_module='AAA' and date=0 and sum_click=3");self.build()
        self.assertIn(('source_eligibility_conflict',),self.check('fact_invariants.sql'))
    def test_required_null_is_detected_and_raw_id_absent(self):
        for n in FACTS:self.assertNotIn('id_student',[r[0] for r in self.db.execute('describe '+n).fetchall()])
        self.db.execute('update fact_activity_daily set clicks=NULL where relative_day<0')
        self.assertIn(('invalid_metrics',),self.check('fact_invariants.sql'))

if __name__=='__main__':unittest.main()
