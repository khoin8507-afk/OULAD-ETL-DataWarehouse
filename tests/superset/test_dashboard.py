"""Small release boundary checks; no live service, ETL or credential access."""
import hashlib,json,sys,unittest,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'superset'))
from api_client import SupersetAPI
from dashboard_spec import SQL,CHARTS,params
class DashboardReleaseTests(unittest.TestCase):
    def test_sql_contract_unchanged(self):
        contract=json.loads((ROOT/'superset/kpi-sql-contract.json').read_bytes())
        self.assertEqual(contract['sql'],SQL)
        self.assertEqual(contract['sha256'],hashlib.sha256(json.dumps(SQL,sort_keys=True).encode()).hexdigest())
    def test_reject_credential_exfiltration_urls_before_file_read(self):
        for url in ('http://example.com','file:///private','http://127.0.0.1@example.com','http://user:secret@127.0.0.1:18088','http://127.0.0.1:18088/?secret=x','http://127.0.0.1:18088/private'):
            with self.subTest(url=url),self.assertRaises(ValueError):SupersetAPI(base_url=url,login_file='MUST_NOT_BE_READ')
    def test_chart_grain_guards(self):
        self.assertEqual(len(CHARTS),11)
        for k in ('active','rate','avg_clicks','avg_days','inactive','resource_share'):
            self.assertIn('COUNT(DISTINCT (course_key, week_index)) = 1',SQL[k]);self.assertIn('ELSE NULL',SQL[k])
        for k in ('rate','avg_clicks','avg_days','resource_share'):self.assertIn('NULLIF(',SQL[k])
        self.assertEqual(SQL['resource_clicks'],'SUM(resource_clicks)')
        self.assertNotIn('SUM(total_clicks)',SQL['resource_share'])
        self.assertEqual(params(next(c for c in CHARTS if c['key']=='scope'))['page_length'],0)
    def test_export_inventory_and_safe_connection(self):
        with zipfile.ZipFile(ROOT/'superset/exports/oulad-learning-analytics.zip') as z:
            names=z.namelist()
            for folder,count in (('dashboards',1),('charts',11),('datasets',2),('databases',1)):self.assertEqual(sum('/'+folder+'/' in n for n in names),count)
            text=z.read(next(n for n in names if '/databases/' in n)).decode()
            self.assertIn('duckdb:',text);self.assertIn('read_only',text);self.assertNotIn('postgresql',text)
    def test_pinned_runtime_inventory(self):
        p=ROOT/'superset/deployment';versions=json.loads((p/'versions.json').read_bytes());inventory=json.loads((p/'runtime-packages.json').read_bytes())
        self.assertEqual(hashlib.sha256((p/'runtime-packages.json').read_bytes()).hexdigest(),versions['runtime_inventory_sha256'])
        for key,package in (('superset','apache-superset'),('duckdb','duckdb'),('duckdb-engine','duckdb-engine'),('sqlalchemy','sqlalchemy'),('psycopg2-binary','psycopg2-binary')):self.assertEqual(inventory[package],versions[key])
        self.assertNotIn('latest',versions['superset_base']);self.assertIn('@sha256:',versions['postgres_image'])
if __name__=='__main__':unittest.main()
