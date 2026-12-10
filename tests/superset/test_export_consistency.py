"""Compare the accepted Superset export with the executable dashboard spec."""
import json
import re
import sys
import unittest
import zipfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'superset'))
from dashboard_spec import CHARTS, MARKER, SQL, TITLE, SLUG, identity


class ExportConsistencyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle = ROOT / 'superset/exports/oulad-learning-analytics.zip'
        with zipfile.ZipFile(cls.bundle) as archive:
            cls.raw = {name.split('/', 1)[1]: archive.read(name)
                       for name in archive.namelist() if '/' in name}
        cls.docs = {name: yaml.safe_load(content) for name, content in cls.raw.items()}
        cls.dashboard = next(value for name, value in cls.docs.items() if name.startswith('dashboards/'))
        cls.charts = {value['description'].split(' | ')[1]: value for name, value in cls.docs.items()
                      if name.startswith('charts/')}
        cls.datasets = {value['table_name']: value for name, value in cls.docs.items()
                        if name.startswith('datasets/')}
        cls.chart_ids = {node['meta']['uuid']: node['meta']['chartId']
                         for node in cls.dashboard['position'].values()
                         if isinstance(node, dict) and node.get('type') == 'CHART'}

    def test_chart_inventory_identity_and_sql_match_bootstrap_spec(self):
        self.assertEqual(len(self.datasets), 2)
        self.assertEqual(set(self.datasets), {'kpi_weekly_engagement', 'kpi_weekly_resource'})
        self.assertEqual(len(self.charts), 11)
        self.assertEqual(set(self.charts), {chart['key'] for chart in CHARTS})
        self.assertEqual(self.dashboard['dashboard_title'], TITLE)
        self.assertEqual(self.dashboard['slug'], SLUG)
        expected_uuids = {identity(chart['key']) for chart in CHARTS}
        self.assertEqual(set(self.chart_ids), expected_uuids)
        for chart in CHARTS:
            with self.subTest(chart=chart['key']):
                exported = self.charts[chart['key']]
                self.assertEqual(exported['slice_name'], chart['name'])
                self.assertTrue(exported['description'].startswith(MARKER + ' | ' + chart['key'] + ' |'))
                self.assertEqual(exported['uuid'], identity(chart['key']))
                dataset_name = 'kpi_weekly_engagement' if chart['dataset'] == 1 else 'kpi_weekly_resource'
                self.assertEqual(exported['dataset_uuid'], self.datasets[dataset_name]['uuid'])
                form = exported['params']
                metrics = [form['metric']] if 'metric' in form else form['metrics']
                self.assertEqual([metric['sqlExpression'] for metric in metrics],
                                 [SQL[key] for key in chart['metrics']])
                context = json.loads(exported['query_context'])
                self.assertEqual([metric['sqlExpression'] for metric in context['queries'][0]['metrics']],
                                 [SQL[key] for key in chart['metrics']])

    def test_export_filter_defaults_and_chart_scopes(self):
        filters = {f['id']: f for f in self.dashboard['metadata']['native_filter_configuration']}
        self.assertEqual(set(filters), {'NATIVE_FILTER-' + key for key in
                                        ('module', 'presentation', 'week', 'resource')})
        expected = {'module': ('code_module', ['AAA'], []),
                    'presentation': ('code_presentation', ['2013J'], ['module']),
                    'week': ('week_number', [1], ['module', 'presentation']),
                    'resource': ('activity_type', None, ['module', 'presentation'])}
        ids = {chart['key']: self.chart_ids[identity(chart['key'])] for chart in CHARTS}
        all_ids = set(ids.values())
        for key, (column, default, parents) in expected.items():
            with self.subTest(filter=key):
                f = filters['NATIVE_FILTER-' + key]
                self.assertEqual(f['targets'][0]['column']['name'], column)
                self.assertEqual(f['cascadeParentIds'], ['NATIVE_FILTER-' + p for p in parents])
                self.assertEqual(f['defaultDataMask']['filterState'].get('value'), default)
                if default is not None:
                    self.assertEqual(f['defaultDataMask']['extraFormData']['filters'],
                                     [{'col': column, 'op': 'IN', 'val': default}])
        trend = {ids['weekly'], ids['participation']}
        resource = {ids['resource_clicks'], ids['resource_share']}
        self.assertEqual(set(filters['NATIVE_FILTER-week']['scope']['excluded']), trend)
        self.assertEqual(set(filters['NATIVE_FILTER-resource']['scope']['excluded']), all_ids - resource)
        for key, excluded in (('module', set()), ('presentation', set()),
                              ('week', trend), ('resource', all_ids - resource)):
            f = filters['NATIVE_FILTER-' + key]
            self.assertEqual(set(f['chartsInScope']), all_ids - excluded)

    def test_export_connection_remains_read_only_and_credential_free(self):
        databases = [value for name, value in self.docs.items() if name.startswith('databases/')]
        self.assertEqual(len(databases), 1)
        database = databases[0]
        uri = database['sqlalchemy_uri']
        self.assertRegex(uri, r'^duckdb:////warehouse/releases/[0-9a-f]{64}/dimensions\.duckdb$')
        self.assertNotIn('@', uri)
        self.assertTrue(database['extra']['engine_params']['connect_args']['read_only'])
        self.assertFalse(database['extra']['engine_params']['connect_args']['config']['enable_external_access'])
        for field in ('allow_dml', 'allow_ctas', 'allow_cvas', 'allow_file_upload'):
            self.assertFalse(database[field])
        secret_fields = re.compile(r'(?im)^\s*(password|access_key|secret_key|api_key|token)\s*:')
        for name, content in self.raw.items():
            with self.subTest(file=name):
                self.assertNotRegex(content.decode('utf-8'), secret_fields)


if __name__ == '__main__':
    unittest.main()
