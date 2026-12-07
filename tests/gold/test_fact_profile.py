"""Synthetic spill regression for the real adapter; no OULAD data or credentials."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from uuid import uuid4
from dbt.adapters.duckdb.credentials import DuckDBCredentials
from dbt.adapters.duckdb.environments.local import LocalEnvironment
from scripts.run_gold_facts import local_fact_profile
ROOT=Path(__file__).resolve().parents[2]

class FactProfileRegressionTests(unittest.TestCase):
    def test_spill_configuration_survives_new_adapter_cursor(self):
        parent=Path(tempfile.gettempdir()).resolve();root=parent/('oulad-fact-profile-fixture-'+uuid4().hex);root.mkdir()
        def cleanup():
            resolved=root.resolve()
            if resolved.parent!=parent or not resolved.name.startswith('oulad-fact-profile-fixture-'):raise AssertionError('Unsafe fixture cleanup path')
            shutil.rmtree(resolved)
        self.addCleanup(cleanup)
        template=json.loads((ROOT/'dbt/profiles.yml.example').read_text(encoding='utf-8'));original=json.loads(json.dumps(template));cases={}
        for mode in ('old_cursor_settings','connection_config'):
            folder=root/mode;folder.mkdir();spill=folder/'spill';spill.mkdir();profile=local_fact_profile(template,spill);self.assertEqual(template,original)
            target=profile['oulad_gold']['outputs']['local'];self.assertNotIn('temp_directory',target['settings']);self.assertNotIn('max_temp_directory_size',target['settings'])
            self.assertEqual(target['settings']['memory_limit'],'1GB')
            target['settings']['memory_limit']='64MB'  # Small synthetic fixture only; production remains 1GB.
            config=target['config_options']
            if mode=='old_cursor_settings':target['settings'].update(config);config={}
            creds=DuckDBCredentials(schema='main',path=str(folder/'synthetic.duckdb'),keep_open=True,settings=target['settings'],config_options=config)
            env=LocalEnvironment(creds);first=None;second=None
            try:
                first=env.handle();c=first.cursor();c.execute("create table synthetic as select i,repeat(md5(i::varchar),4) as payload from range(1000000) t(i)")
                c.execute('select * from synthetic order by payload');c.fetchmany(1)
                probe=env.conn.cursor();files=probe.execute('select count(*) from duckdb_temporary_files()').fetchone()[0];probe.close();self.assertGreater(files,0)
                first.close();first=None
                if mode=='old_cursor_settings':
                    with self.assertRaisesRegex(Exception,'Cannot switch temporary directory'):env.handle()
                    cases[mode]='reproduced'
                else:
                    second=env.handle();second.cursor().execute('select 42');self.assertEqual(second.cursor().fetchone()[0],42);cases[mode]='PASS'
            finally:
                if second is not None:second.close()
                if first is not None:first.close()
                env.close()
        self.assertEqual(cases,{'old_cursor_settings':'reproduced','connection_config':'PASS'})

if __name__=='__main__':unittest.main()
