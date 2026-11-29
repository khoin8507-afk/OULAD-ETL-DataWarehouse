import unittest

import duckdb

from scripts.analyze_student_vle import analyze, inspect_course_end


class SensitivityTest(unittest.TestCase):
    def test_mixed_duplicates_preserve_membership_but_change_clicks(self):
        with duckdb.connect() as db:
            db.execute("""CREATE TABLE studentVle AS SELECT * FROM (VALUES
                ('AAA','2013J',1,10,-1,2),
                ('AAA','2013J',1,10,-1,2),
                ('AAA','2013J',1,10,-1,5),
                ('AAA','2013J',2,10,0,3)
            ) v(code_module,code_presentation,id_student,id_site,date,sum_click)""")
            r = analyze(db)
            self.assertEqual(r["group_statistics"]["exact_duplicate_excess"], 1)
            self.assertEqual(r["group_statistics"]["key_duplicate_excess"], 2)
            self.assertEqual([(r["options"][n]["rows"], r["options"][n]["clicks"])
                              for n in ("keep", "distinct", "sum_by_key")],
                             [(4, 12), (3, 10), (2, 12)])
            self.assertEqual([w["week_index"] for w in r["options"]["keep"]["weekly"]], [-1, 0])

    def test_documented_kpi_sql_handles_withdrawal_and_empty_weeks(self):
        import re
        from pathlib import Path

        architecture = Path(__file__).resolve().parents[1] / "docs" / "architecture.md"
        fence = chr(96) * 3
        sql = re.findall(fence + r"sql\n(.*?)" + fence,
                         architecture.read_text(encoding="utf-8"), re.S)[0]
        with duckdb.connect() as db:
            db.execute("""CREATE TABLE courses AS SELECT * FROM (VALUES
                ('AAA','2013J',13)) v(code_module,code_presentation,module_presentation_length)""")
            db.execute("""CREATE TABLE studentRegistration AS SELECT * FROM (VALUES
                ('AAA','2013J',1,2,4), ('AAA','2013J',2,0,1),
                ('AAA','2013J',3,NULL,NULL))
                v(code_module,code_presentation,id_student,date_registration,date_unregistration)""")
            db.execute("""CREATE TABLE studentVle AS SELECT * FROM (VALUES
                ('AAA','2013J',1,10,1,99), ('AAA','2013J',1,10,2,2),
                ('AAA','2013J',1,10,3,3), ('AAA','2013J',1,10,4,99),
                ('AAA','2013J',3,10,3,99), ('AAA','2013J',2,10,0,0))
                v(code_module,code_presentation,id_student,id_site,date,sum_click)""")
            rows = db.execute(sql).fetchall()
            self.assertEqual(rows[0][3:9], (5, 1, 50.0, 5.0, 2.0, 1))
            self.assertEqual(rows[1][3:9], (0, 0, None, None, None, 0))

    def test_course_end_is_included_but_withdrawal_day_is_excluded(self):
        with duckdb.connect() as db:
            db.execute("""CREATE TABLE courses AS SELECT * FROM (VALUES
                ('AAA','2013J',7)) v(code_module,code_presentation,module_presentation_length)""")
            db.execute("""CREATE TABLE studentRegistration AS SELECT * FROM (VALUES
                ('AAA','2013J',1,0,NULL), ('AAA','2013J',2,0,7),
                ('AAA','2013J',3,NULL,NULL))
                v(code_module,code_presentation,id_student,date_registration,date_unregistration)""")
            db.execute("""CREATE TABLE studentVle AS SELECT * FROM (VALUES
                ('AAA','2013J',1,10,-1,2), ('AAA','2013J',1,10,7,3),
                ('AAA','2013J',2,10,7,5), ('AAA','2013J',1,10,8,7),
                ('AAA','2013J',3,10,6,11))
                v(code_module,code_presentation,id_student,id_site,date,sum_click)""")
            result = inspect_course_end(db)
            self.assertEqual(result["inclusive_end_eligible_clicks"], 3)
            self.assertEqual(result["lost_eligible_clicks_if_end_exclusive"], 3)
            self.assertEqual(result["at_course_length"][0]["clicks"], 8)
            self.assertEqual(result["at_course_length"][0]["active_students"], 1)
            self.assertEqual(sum(r["clicks"] for r in result["source_scope_ledger"]), 28)
