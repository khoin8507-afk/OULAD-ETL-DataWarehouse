"""Small synthetic in-memory tables; renders the actual dbt dimension SQL."""
import hashlib
import json
from pathlib import Path
import unittest
import duckdb
from jinja2 import Environment,StrictUndefined

ROOT=Path(__file__).resolve().parents[2]
NAMES=('dim_student','dim_course','dim_resource','dim_relative_day')

def stable_key(values):return hashlib.sha256(json.dumps(values,ensure_ascii=False,separators=(',',':')).encode('utf-8')).hexdigest()

class DimensionTests(unittest.TestCase):
    def setUp(self):
        self.db=duckdb.connect(config={'threads':1});self.addCleanup(self.db.close)
        self.db.execute('create table stg_courses(code_module varchar,code_presentation varchar,module_presentation_length integer)')
        self.db.execute("insert into stg_courses values ('AAA','2013J',13),('BBB','2014J',7)")
        self.db.execute('create table stg_student_registration(student_key varchar,date_registration integer,date_unregistration integer)')
        self.db.executemany('insert into stg_student_registration values (?,?,?)',[('a'*64,-8,None),('a'*64,0,13),('b'*64,None,101)])
        self.db.execute('create table stg_student_vle(student_key varchar,date integer,code_module varchar,code_presentation varchar,id_site bigint)')
        self.db.executemany('insert into stg_student_vle values (?,?,?,?,?)',[('a'*64,d,'AAA','2013J',9) for d in (-1,0,6,7,13)]+[('b'*64,0,'BBB','2014J',9)])
        self.db.execute('create table stg_vle(code_module varchar,code_presentation varchar,id_site bigint,activity_type varchar,week_from integer,week_to integer)')
        self.db.execute("insert into stg_vle values ('AAA','2013J',9,'quiz',NULL,NULL),('BBB','2014J',9,'forumng',1,2)")
        self.build()
    def render(self,path):
        macro=(ROOT/'dbt/macros/stable_json_key.sql').read_text(encoding='utf-8')
        return Environment(undefined=StrictUndefined).from_string(macro+'\n'+path.read_text(encoding='utf-8')).render(ref=lambda x:x,var=lambda x:'test-v1',config=lambda **kw:'')
    def build(self):
        for name in NAMES:self.db.execute('create or replace table '+name+' as '+self.render(ROOT/'dbt/models/dimensions'/(name+'.sql')))
    def test_grain_keys_relationship_and_source_mapping(self):
        for name,pk in zip(NAMES,('student_key','course_key','resource_key','relative_day')):
            self.assertEqual(self.db.execute('select count(*)-count(distinct '+pk+') from '+name).fetchone()[0],0)
            self.assertEqual(self.db.execute('select count(*) from '+name+' where '+pk+' is null').fetchone()[0],0)
        for p in (ROOT/'dbt/tests').glob('dimension_*.sql'):self.assertEqual(self.db.execute(self.render(p)).fetchall(),[])
    def test_hashes_use_canonical_typed_json(self):
        for key,module,presentation in self.db.execute('select course_key,code_module,code_presentation from dim_course').fetchall():self.assertEqual(key,stable_key([module,presentation]))
        rows=self.db.execute('select r.resource_key,c.code_module,c.code_presentation,r.id_site from dim_resource r join dim_course c using(course_key)').fetchall()
        for key,module,presentation,site in rows:self.assertEqual(key,stable_key([module,presentation,site]))
        self.assertEqual(len({r[0] for r in rows}),2)
        values=['A"/Á','B\\C',123]
        expr='select sha256(cast(json_array(?,?,?) as varchar))'
        self.assertEqual(self.db.execute(expr,values).fetchone()[0],stable_key(values))
    def test_negative_days_week_boundaries_and_inclusive_end(self):
        rows=dict((d,(w,n)) for d,w,n in self.db.execute('select * from dim_relative_day').fetchall())
        self.assertEqual(rows[-8],(-2,-1));self.assertEqual(rows[-1],(-1,0))
        self.assertEqual(rows[0],(0,1));self.assertEqual(rows[6],(0,1));self.assertEqual(rows[7],(1,2));self.assertIn(13,rows);self.assertIn(101,rows)
        self.assertEqual(set(rows),set(range(14))|{-8,-1,101})
        self.assertEqual(self.db.execute('select week_from,week_to from dim_resource where activity_type=\'quiz\'').fetchone(),(None,None))
    def test_rerun_and_reordered_inputs_are_identical(self):
        before={name:self.db.execute('select * from '+name+' order by all').fetchall() for name in NAMES}
        for name in ('stg_courses','stg_vle','stg_student_registration','stg_student_vle'):self.db.execute('create or replace table '+name+' as select * from '+name+' order by all desc')
        self.build()
        self.assertEqual(before,{name:self.db.execute('select * from '+name+' order by all').fetchall() for name in NAMES})
    def test_relationship_violation_is_detected(self):
        self.db.execute("update dim_resource set course_key='missing' where activity_type='quiz'")
        self.assertTrue(self.db.execute(self.render(ROOT/'dbt/tests/dimension_mapping.sql')).fetchall())
        self.assertTrue(self.db.execute(self.render(ROOT/'dbt/tests/dimension_source_coverage.sql')).fetchall())
    def test_student_has_no_raw_identifier_and_preserves_hmac(self):
        columns=[r[0] for r in self.db.execute('describe dim_student').fetchall()]
        self.assertEqual(columns,['student_key','key_version'])
        self.assertEqual(self.db.execute('select * from dim_student order by student_key').fetchall(),[('a'*64,'test-v1'),('b'*64,'test-v1')])

if __name__=='__main__':unittest.main()
