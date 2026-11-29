import unittest

import duckdb

from scripts.profile_oulad import (
    ENROL, RULES, count, duplicate_excess, missing_parts, orphan_rows, typed,
)


class ProfilingRulesTest(unittest.TestCase):
    def setUp(self):
        self.db = duckdb.connect()
        self.addCleanup(self.db.close)

    def test_event_key_and_exact_duplicates_are_different(self):
        self.db.execute("CREATE TABLE events AS SELECT * FROM (VALUES "
                        "(1, -2, 3), (1, -2, 3), (1, -2, 5), (1, -1, 3)) v(student, day, clicks)")
        self.assertEqual(duplicate_excess(self.db, "events", ("student", "day")), 2)
        self.assertEqual(duplicate_excess(self.db, "events", ("student", "day", "clicks")), 1)

    def test_foreign_key_requires_matching_offering(self):
        self.db.execute("CREATE TABLE parent AS SELECT * FROM (VALUES ('AAA','2013J',1)) "
                        "v(code_module,code_presentation,id_student)")
        self.db.execute("CREATE TABLE child AS SELECT * FROM (VALUES "
                        "('AAA','2013J',1),('AAA','2014J',1),('AAA',NULL,1)) "
                        "v(code_module,code_presentation,id_student)")
        self.assertEqual(orphan_rows(self.db, "child", "parent", ENROL),
                         {"orphan_rows": 1, "uncheckable_key_rows": 1})

    def test_non_integer_and_nonpositive_clicks(self):
        self.db.execute("CREATE TABLE raw_clicks(sum_click VARCHAR)")
        self.db.execute("INSERT INTO raw_clicks VALUES ('1'), ('0'), ('-1'), ('1.5'), ('NaN'), (NULL)")
        self.db.execute(f"CREATE VIEW clicks AS SELECT {typed('sum_click')} sum_click FROM raw_clicks")
        self.assertEqual(count(self.db, "raw_clicks", f"sum_click IS NOT NULL AND {typed('sum_click')} IS NULL"), 2)
        rule = next(predicate for name, predicate, _ in RULES["studentVle"] if name == "nonpositive_click")
        self.assertEqual(count(self.db, "clicks", rule), 2)

    def test_exam_missing_deadline_is_expected(self):
        self.db.execute("CREATE TABLE raw_assessments(date VARCHAR, assessment_type VARCHAR)")
        self.db.execute("INSERT INTO raw_assessments VALUES (NULL,'Exam'),(NULL,'TMA'),('abc','Exam')")
        self.assertEqual(missing_parts(self.db, "assessments", "date", 2),
                         {"expected": 1, "unexpected": 1})

    def test_missing_unregistration_count_is_not_multiplied_by_join(self):
        self.db.execute("CREATE TABLE raw_studentRegistration AS SELECT * FROM (VALUES "
                        "('AAA','2013J',1,NULL),('AAA','2013J',2,NULL)) "
                        "v(code_module,code_presentation,id_student,date_unregistration)")
        self.db.execute("CREATE TABLE studentInfo AS SELECT * FROM (VALUES "
                        "('AAA','2013J',1,'Pass'),('AAA','2013J',1,'Pass'),('AAA','2013J',2,'Withdrawn')) "
                        "v(code_module,code_presentation,id_student,final_result)")
        self.assertEqual(missing_parts(self.db, "studentRegistration", "date_unregistration", 2),
                         {"expected": 1, "review": 1})


if __name__ == "__main__":
    unittest.main()
