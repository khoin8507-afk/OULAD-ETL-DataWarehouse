"""Synthetic KPI arithmetic, NULL and aggregation fixtures; no real data or secrets."""
import json
from pathlib import Path
import unittest
import duckdb
from jinja2 import Environment,StrictUndefined
import test_acceptance as fixture
from src.gold import acceptance as acceptance
from src.gold.kpi_contract import validate_kpis
ROOT=Path(__file__).resolve().parents[2]
NAMES=('kpi_weekly_engagement','kpi_weekly_resource')

class KpiTests(unittest.TestCase):
    def setUp(self):
        self.db=duckdb.connect(config={'threads':1});self.addCleanup(self.db.close);self.db.execute("create schema gold;set schema='gold'")
        self.db.execute("create table dim_course as select 'c1' as course_key,'AAA' as code_module,'2013J' as code_presentation union all select 'c2','BBB','2014J'")
        self.db.execute('create table mart_weekly_engagement(course_key varchar,week_index integer,week_number integer,week_start_day integer,week_end_day integer,eligible_students bigint,total_clicks bigint,active_students bigint,active_student_days bigint)')
        self.db.execute("insert into mart_weekly_engagement values ('c1',0,1,0,6,2,10,1,2),('c1',1,2,7,13,3,30,3,9),('c1',2,3,14,20,2,0,0,0),('c2',0,1,0,6,0,0,0,0)")
        self.db.execute('create table mart_weekly_resource(course_key varchar,week_index integer,activity_type varchar,resource_clicks bigint)')
        self.db.execute("insert into mart_weekly_resource values ('c1',0,'forum',4),('c1',0,'quiz',6),('c1',1,'forum',20),('c1',1,'quiz',10),('c1',2,'forum',0),('c1',2,'quiz',0),('c2',0,'quiz',0)")
        self.build()
    def render(self,p):return Environment(undefined=StrictUndefined).from_string(p.read_text(encoding='utf-8')).render(ref=lambda n:n,config=lambda **kw:'')
    def build(self):
        for n in NAMES:self.db.execute('create or replace view '+n+' as '+self.render(ROOT/'dbt/models/kpis'/(n+'.sql')))
    def poison(self,name,query):
        self.db.execute('create table bad_output as select * from '+name);self.db.execute(query);self.db.execute('create or replace view '+name+' as select * from bad_output')
    def test_all_seven_kpis_and_preserved_components(self):
        self.assertEqual(self.db.execute("select total_clicks,active_students,active_rate,avg_clicks_per_active,avg_active_days,inactive_students from kpi_weekly_engagement where course_key='c1' and week_index=0").fetchone(),(10,1,50.0,10.0,2.0,1))
        self.assertEqual(self.db.execute("select resource_clicks,resource_share_pct from kpi_weekly_resource where course_key='c1' and week_index=0 and activity_type='forum'").fetchone(),(4,40.0))
        self.assertTrue(validate_kpis(self.db)['components_preserved'])
        for p in (ROOT/'dbt/tests').glob('kpi_weekly_*.sql'):self.assertEqual(self.db.execute(self.render(p)).fetchall(),[])
    def test_empty_weeks_and_zero_denominators(self):
        self.assertEqual(self.db.execute("select active_rate,avg_clicks_per_active,avg_active_days,inactive_students from kpi_weekly_engagement where course_key='c1' and week_index=2").fetchone(),(0.0,None,None,2))
        self.assertEqual(self.db.execute("select active_rate,avg_clicks_per_active,avg_active_days,inactive_students from kpi_weekly_engagement where course_key='c2'").fetchone(),(None,None,None,0))
        self.assertEqual(self.db.execute('select count(*) from kpi_weekly_resource where total_clicks=0 and resource_share_pct is null').fetchone()[0],3)
    def test_resource_share_reconciles_and_has_no_fanout(self):
        self.assertEqual(self.db.execute('select count(*),sum(resource_clicks) from kpi_weekly_resource').fetchone(),(7,40))
        for key,w,share in self.db.execute('select course_key,week_index,sum(resource_share_pct) from kpi_weekly_resource where total_clicks>0 group by course_key,week_index').fetchall():self.assertAlmostEqual(share,100.0,places=9)
    def test_decimal_reference_rejects_wrong_rate(self):
        self.poison('kpi_weekly_engagement','update bad_output set active_rate=active_rate+1 where active_rate is not null')
        with self.assertRaises(acceptance.GoldSourceError):validate_kpis(self.db)
    def test_decimal_reference_rejects_filled_nulls(self):
        self.poison('kpi_weekly_engagement','update bad_output set avg_clicks_per_active=0 where active_students=0')
        with self.assertRaises(acceptance.GoldSourceError):validate_kpis(self.db)
    def test_views_rerun_are_identical(self):
        before={n:self.db.execute('select * from '+n+' order by all').fetchall() for n in NAMES};self.build()
        self.assertEqual(before,{n:self.db.execute('select * from '+n+' order by all').fetchall() for n in NAMES})
        self.assertEqual(self.db.execute("select count(*) from duckdb_views() where schema_name='gold' and view_name in ('kpi_weekly_engagement','kpi_weekly_resource')").fetchone()[0],2)
    def test_ratio_average_is_not_an_aggregate_student_rate(self):
        naive,exposure=self.db.execute("select avg(active_rate),100.0*sum(active_students)/sum(eligible_students) from kpi_weekly_engagement where course_key='c1' and week_index<2").fetchone()
        self.assertEqual((naive,exposure),(75.0,80.0))
        self.assertNotEqual(naive,exposure)  # Neither is a global DISTINCT student count.

class HistoricalV2Tests(unittest.TestCase):
    def test_v2_verification_retains_fingerprint_validation(self):
        f=fixture.GoldAcceptanceTests('test_valid_manifest_and_deterministic_identity');f.setUp();self.addCleanup(f.doCleanups)
        m=json.loads((f.work/'gold-acceptance.json').read_text(encoding='utf-8'));m['processing']=acceptance.processing_identity(ROOT,version=2);m['validation'].pop('required_test_contract')
        path=f.work/'gold-acceptance.json';path.write_bytes(acceptance.canonical(m));h=acceptance.checksum(path)
        self.assertEqual(acceptance.verify_acceptance(f.work,h,'a'*64,'b'*64,'staging',root=ROOT)['processing']['contract'],'oulad-gold-processing-v2')
        m['processing']['fingerprint']='d'*64;path.write_bytes(acceptance.canonical(m))
        with self.assertRaises(acceptance.GoldSourceError):acceptance.verify_acceptance(f.work,acceptance.checksum(path),'a'*64,'b'*64,'staging',root=ROOT)
