"""Synthetic temporal/zero-week fixtures; renders actual Mart models and contracts."""
import json
from pathlib import Path
import unittest
import duckdb
from jinja2 import Environment,StrictUndefined
import test_acceptance as acceptance_fixture
from src.gold import acceptance as a
ROOT=Path(__file__).resolve().parents[2]
MARTS=('mart_weekly_engagement','mart_weekly_resource')

class MartTests(unittest.TestCase):
    def setUp(self):
        self.db=duckdb.connect(config={'threads':1});self.addCleanup(self.db.close)
        self.db.execute('create table dim_course(course_key varchar,module_presentation_length integer)');self.db.execute("insert into dim_course values ('c1',13),('c2',7),('c3',0)")
        self.db.execute('create table dim_resource(resource_key varchar,course_key varchar,activity_type varchar)');self.db.execute("insert into dim_resource values ('r1','c1','forum'),('r2','c1','forum'),('r3','c1','quiz'),('r4','c2','quiz'),('r5','c3','forum')")
        self.db.execute('create table fact_enrollment(student_key varchar,course_key varchar,date_registration integer,date_unregistration integer)')
        self.db.executemany('insert into fact_enrollment values (?,?,?,?)',[('s1','c1',-10,None),('s2','c1',0,7),('u','c1',None,None),('s3','c1',7,13),('s1','c2',0,None),('x','c2',6,7),('late','c2',7,None),('unknown','c3',None,None)])
        self.db.execute('create table fact_activity_daily(student_key varchar,course_key varchar,resource_key varchar,relative_day integer,clicks bigint,eligible_day boolean)')
        self.db.executemany('insert into fact_activity_daily values (?,?,?,?,?,?)',[
         ('s1','c1','r1',-1,5,False),('s1','c1','r1',0,2,True),('s1','c1','r2',0,3,True),('s2','c1','r3',6,7,True),
         ('s2','c1','r3',7,11,False),('s3','c1','r1',7,13,True),('s3','c1','r3',13,17,False),('s1','c1','r1',13,19,True),
         ('s1','c1','r1',14,23,False),('u','c1','r3',0,29,False),('s1','c2','r4',6,31,True),('late','c2','r4',7,37,True),('x','c2','r4',7,41,False),('s1','c1','r1',3,0,True)])
        self.build()
    def render(self,p):return Environment(undefined=StrictUndefined).from_string(p.read_text(encoding='utf-8')).render(ref=lambda n:n,config=lambda **kw:'')
    def build(self):
        for n in MARTS:self.db.execute('create or replace table '+n+' as '+self.render(ROOT/'dbt/models/marts'/(n+'.sql')))
    def check(self,n):return self.db.execute(self.render(ROOT/'dbt/tests'/n)).fetchall()
    def test_full_contract_and_independent_mapping(self):
        for p in (ROOT/'dbt/tests').glob('mart_weekly_*.sql'):self.assertEqual(self.db.execute(self.render(p)).fetchall(),[])
    def test_no_fanout_or_repeated_resource_days(self):
        self.assertEqual(self.db.execute("select eligible_students,total_clicks,active_students,active_student_days from mart_weekly_engagement where course_key='c1' and week_index=0").fetchone(),(2,12,2,2))
        self.assertEqual(self.db.execute('select sum(total_clicks) from mart_weekly_engagement').fetchone()[0],112)
    def test_null_negative_withdrawal_and_inclusive_last_day(self):
        self.assertEqual(self.db.execute("select eligible_students,total_clicks,active_students from mart_weekly_engagement where course_key='c1' and week_index=1").fetchone(),(2,32,2))
        self.assertEqual(self.db.execute("select week_start_day,week_end_day,total_clicks from mart_weekly_engagement where course_key='c2' and week_index=1").fetchone(),(7,7,37))
        self.assertEqual(self.db.execute('select min(week_start_day),max(week_number) from mart_weekly_engagement').fetchone(),(0,2))
    def test_empty_weeks_with_and_without_population(self):
        self.assertEqual(self.db.execute("select eligible_students,total_clicks,active_students,active_student_days from mart_weekly_engagement where course_key='c3'").fetchone(),(0,0,0,0))
        self.db.execute("delete from fact_activity_daily where course_key='c2'");self.build()
        self.assertEqual(self.db.execute("select count(*),min(eligible_students),sum(total_clicks),sum(active_students) from mart_weekly_engagement where course_key='c2'").fetchone(),(2,2,0,0))
    def test_dense_resource_grid_and_click_conservation(self):
        self.assertEqual(self.db.execute('select count(*),sum(resource_clicks),count(*) filter(where resource_clicks=0) from mart_weekly_resource').fetchone(),(7,112,2))
    def test_rerun_and_reordered_facts_are_identical(self):
        before={n:self.db.execute('select * from '+n+' order by all').fetchall() for n in MARTS}
        for n in ('fact_enrollment','fact_activity_daily'):self.db.execute('create or replace table '+n+' as select * from '+n+' order by all desc')
        self.build();self.assertEqual(before,{n:self.db.execute('select * from '+n+' order by all').fetchall() for n in MARTS})
    def test_grain_and_resource_tampering_are_detected(self):
        self.db.execute('insert into mart_weekly_engagement select * from mart_weekly_engagement limit 1');self.assertTrue(self.check('mart_weekly_grain.sql'))
        self.build();self.db.execute('update mart_weekly_resource set resource_clicks=resource_clicks+1');self.assertTrue(self.check('mart_weekly_contract.sql'));self.assertTrue(self.check('mart_weekly_mapping.sql'))
    def test_poisoned_eligibility_flag_fails_independent_gate(self):
        self.db.execute("update fact_activity_daily set eligible_day=true where student_key='u'");self.build();self.assertTrue(self.check('mart_weekly_mapping.sql'))

class HistoricalProcessingTests(unittest.TestCase):
    def test_explicit_legacy_contract_keeps_fingerprint_gate(self):
        f=acceptance_fixture.GoldAcceptanceTests('test_valid_manifest_and_deterministic_identity');f.setUp();self.addCleanup(f.doCleanups)
        m=json.loads((f.work/'gold-acceptance.json').read_text(encoding='utf-8'));m['processing']=a.processing_identity(ROOT,legacy=True);m['validation'].pop('required_test_contract')
        (f.work/'gold-acceptance.json').write_bytes(a.canonical(m));h=a.checksum(f.work/'gold-acceptance.json')
        self.assertEqual(a.verify_acceptance(f.work,h,'a'*64,'b'*64,'staging',root=ROOT)['processing']['contract'],'oulad-gold-processing-v1')
        m['processing']['fingerprint']='d'*64;(f.work/'gold-acceptance.json').write_bytes(a.canonical(m))
        with self.assertRaises(a.GoldSourceError):a.verify_acceptance(f.work,a.checksum(f.work/'gold-acceptance.json'),'a'*64,'b'*64,'staging',root=ROOT)
