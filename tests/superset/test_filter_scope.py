"""Validate native filter behavior from the real bootstrap payload, offline."""
import json
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'superset'))
import bootstrap
from dashboard_spec import CHARTS, OFFERING_WEEK, identity


class FakeAPI:
    def __init__(self):
        self.chart_ids = {}
        self.dashboard = None

    def list(self, kind):
        if kind == 'dataset':
            return [{'id': 1, 'schema': 'gold', 'table_name': 'kpi_weekly_engagement'},
                    {'id': 2, 'schema': 'gold', 'table_name': 'kpi_weekly_resource'}]
        return []

    def call(self, method, path, payload=None):
        if (method, path) == ('GET', '/api/v1/dataset/1'):
            return {'result': {'table_name': 'kpi_weekly_engagement', 'schema': 'gold',
                               'columns': [{'column_name': 'g63_offering_week', 'expression': OFFERING_WEEK}]}}
        if (method, path) == ('POST', '/api/v1/dashboard/'):
            return {'id': 42}
        if (method, path) == ('POST', '/api/v1/chart/'):
            chart_id = 100 + len(self.chart_ids)
            self.chart_ids[payload['uuid']] = chart_id
            return {'id': chart_id}
        if (method, path) == ('PUT', '/api/v1/dashboard/42'):
            self.dashboard = payload
            return {}
        raise AssertionError((method, path))


class NativeFilterScopeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.api = FakeAPI()
        with tempfile.TemporaryDirectory() as output:
            with contextlib.redirect_stdout(io.StringIO()):
                bootstrap.main(cls.api, output)
        cls.filters = {f['id']: f for f in json.loads(cls.api.dashboard['json_metadata'])['native_filter_configuration']}

    def test_defaults_and_cascade_match_user_scope(self):
        expected = {'module': ('code_module', ['AAA'], []),
                    'presentation': ('code_presentation', ['2013J'], ['module']),
                    'week': ('week_number', [1], ['module', 'presentation']),
                    'resource': ('activity_type', None, ['module', 'presentation'])}
        self.assertEqual(set(self.filters), {'NATIVE_FILTER-' + key for key in expected})
        for key, (column, value, parents) in expected.items():
            with self.subTest(key=key):
                f = self.filters['NATIVE_FILTER-' + key]
                self.assertEqual(f['targets'][0]['column']['name'], column)
                self.assertEqual(f['cascadeParentIds'], ['NATIVE_FILTER-' + p for p in parents])
                self.assertEqual(f['defaultDataMask']['filterState'].get('value'), value)
                if value is not None:
                    self.assertEqual(f['defaultDataMask']['extraFormData']['filters'],
                                     [{'col': column, 'op': 'IN', 'val': value}])
                else:
                    self.assertEqual(f['defaultDataMask']['extraFormData'], {})

    def test_week_filter_preserves_both_trends(self):
        all_ids = set(self.api.chart_ids.values())
        trend_ids = {self.api.chart_ids[identity(key)] for key in ('weekly', 'participation')}
        week = self.filters['NATIVE_FILTER-week']
        self.assertEqual(set(week['scope']['excluded']), trend_ids)
        self.assertEqual(set(week['chartsInScope']), all_ids - trend_ids)

    def test_resource_filter_reaches_only_resource_charts(self):
        all_ids = set(self.api.chart_ids.values())
        resource_ids = {self.api.chart_ids[identity(key)] for key in ('resource_clicks', 'resource_share')}
        resource = self.filters['NATIVE_FILTER-resource']
        self.assertEqual(resource['targets'][0]['datasetId'], 2)
        self.assertEqual(set(resource['chartsInScope']), resource_ids)
        self.assertEqual(set(resource['scope']['excluded']), all_ids - resource_ids)

    def test_chart_identity_and_global_filter_scope(self):
        all_ids = set(self.api.chart_ids.values())
        self.assertEqual(set(self.api.chart_ids), {identity(c['key']) for c in CHARTS})
        for key in ('module', 'presentation'):
            f = self.filters['NATIVE_FILTER-' + key]
            self.assertEqual(f['scope']['excluded'], [])
            self.assertEqual(set(f['chartsInScope']), all_ids)
        positions = json.loads(self.api.dashboard['position_json'])
        self.assertEqual({node['meta']['chartId'] for node in positions.values()
                          if isinstance(node, dict) and node.get('type') == 'CHART'}, all_ids)


if __name__ == '__main__':
    unittest.main()
