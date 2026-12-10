"""Execute the actual dashboard SQL on small synthetic DuckDB relations."""
import sys
import unittest
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'superset'))
from dashboard_spec import SQL


class DashboardSQLExecutionTests(unittest.TestCase):
    def setUp(self):
        self.db = duckdb.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.execute('''CREATE TABLE engagement (
            course_key VARCHAR, week_index INTEGER, code_module VARCHAR,
            code_presentation VARCHAR, week_number INTEGER, total_clicks INTEGER,
            active_students INTEGER, eligible_students INTEGER,
            active_student_days INTEGER)''')
        self.db.executemany('INSERT INTO engagement VALUES (?,?,?,?,?,?,?,?,?)', [
            ('c1', 0, 'AAA', '2013J', 1, 10, 2, 4, 6),
            ('c1', 1, 'AAA', '2013J', 2, 20, 4, 5, 8),
            ('c2', 0, 'BBB', '2013J', 1, 7, 1, 2, 1),
            ('c3', 0, 'CCC', '2014J', 1, 0, 0, 0, 0),
        ])
        self.db.execute('''CREATE TABLE resource (
            course_key VARCHAR, week_index INTEGER, code_module VARCHAR,
            code_presentation VARCHAR, week_number INTEGER, activity_type VARCHAR,
            resource_clicks INTEGER, total_clicks INTEGER)''')
        self.db.executemany('INSERT INTO resource VALUES (?,?,?,?,?,?,?,?)', [
            ('c1', 0, 'AAA', '2013J', 1, 'forum', 4, 10),
            ('c1', 0, 'AAA', '2013J', 1, 'quiz', 6, 10),
            ('c1', 1, 'AAA', '2013J', 2, 'forum', 8, 20),
            ('c1', 1, 'AAA', '2013J', 2, 'quiz', 12, 20),
            ('c2', 0, 'BBB', '2013J', 1, 'forum', 7, 7),
            ('c3', 0, 'CCC', '2014J', 1, 'forum', 0, 0),
        ])

    def value(self, metric, relation='engagement', where='TRUE'):
        return self.db.execute(f'SELECT {SQL[metric]} FROM {relation} WHERE {where}').fetchone()[0]

    def test_one_offering_week_has_independently_expected_kpis(self):
        scope = "course_key='c1' AND week_index=0"
        expected = {'clicks': 10, 'active': 2, 'rate': 50.0,
                    'avg_clicks': 5.0, 'avg_days': 3.0, 'inactive': 2,
                    'scope': 'AAA / 2013J / Tuần 1'}
        for metric, value in expected.items():
            with self.subTest(metric=metric):
                self.assertEqual(self.value(metric, where=scope), value)

    def test_multiple_offerings_blank_non_additive_cards_but_sum_clicks(self):
        scope = 'week_index=0 AND course_key IN (\'c1\',\'c2\')'
        self.assertEqual(self.value('clicks', where=scope), 17)
        for metric in ('active', 'rate', 'avg_clicks', 'avg_days', 'inactive'):
            with self.subTest(metric=metric):
                self.assertIsNone(self.value(metric, where=scope))
        self.assertIn('CHỌN 1 HỌC PHẦN', self.value('scope', where=scope))

    def test_multiple_weeks_blank_non_additive_cards_but_sum_clicks(self):
        scope = "course_key='c1' AND week_index IN (0,1)"
        self.assertEqual(self.value('clicks', where=scope), 30)
        for metric in ('active', 'rate', 'avg_clicks', 'avg_days', 'inactive'):
            with self.subTest(metric=metric):
                self.assertIsNone(self.value(metric, where=scope))

    def test_empty_selection_and_zero_denominators_are_not_fabricated_zeros(self):
        empty = "course_key='missing'"
        self.assertIsNone(self.value('clicks', where=empty))
        for metric in ('active', 'rate', 'avg_clicks', 'avg_days', 'inactive'):
            with self.subTest(metric=metric):
                self.assertIsNone(self.value(metric, where=empty))
        zero = "course_key='c3'"
        self.assertEqual(self.value('active', where=zero), 0)
        self.assertEqual(self.value('inactive', where=zero), 0)
        self.assertIsNone(self.value('rate', where=zero))
        self.assertIsNone(self.value('avg_clicks', where=zero))
        self.assertIsNone(self.value('avg_days', where=zero))

    def test_resource_share_keeps_all_type_denominator_after_type_filter(self):
        forum = "course_key='c1' AND week_index=0 AND activity_type='forum'"
        self.assertEqual(self.value('resource_clicks', 'resource', forum), 4)
        self.assertEqual(self.value('resource_share', 'resource', forum), 40.0)
        self.assertEqual(self.value('resource_clicks', 'resource', "activity_type='forum' AND week_index=0"), 11)
        self.assertIsNone(self.value('resource_share', 'resource', "activity_type='forum' AND week_index=0"))
        self.assertIsNone(self.value('resource_share', 'resource', "course_key='c3'"))


if __name__ == '__main__':
    unittest.main()
