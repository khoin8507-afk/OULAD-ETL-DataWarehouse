import os
import time
import unittest
from unittest.mock import patch

from src.transform.performance import Performance, phase, timed
from src.transform.versioning import processing_files
from src.load.storage import ROOT
import test_silver


class PerformanceTest(unittest.TestCase):
    def test_invalid_sampling_interval_rejected(self):
        for value in (0,-1,True,11,'0.1',float('nan')):
            with self.subTest(value=value),self.assertRaises(ValueError):Performance(value)

    def test_no_active_run_is_noop(self):
        with phase('outside'):pass

    def test_nested_phase_exclusive_accounting(self):
        monitor=Performance().start()
        with phase('outer'):
            with phase('inner'):sum(range(20000))
        result=monitor.finish(rows=100,input_bytes=10,output_bytes=20)
        outer,inner=result['phases']['outer'],result['phases']['inner']
        self.assertAlmostEqual(outer['seconds']-outer['exclusive_seconds'],inner['seconds'],places=5)
        self.assertEqual(inner['parent_scopes'],['outer'])
        self.assertGreater(result['rows_per_second'],0)
        self.assertEqual((result['input_parquet_bytes'],result['output_parquet_bytes']),(10,20))

    def test_phase_exception_recorded_and_context_restored(self):
        monitor=Performance().start()
        with self.assertRaises(ValueError):
            with phase('failed'):raise ValueError('fixture')
        result=monitor.finish()
        self.assertEqual(result['phases']['failed']['calls'],1)
        with phase('after'):pass
        self.assertNotIn('after',result['phases'])

    def test_decorator_records_calls_and_preserves_results(self):
        @timed('call')
        def add(a,b):return a+b
        monitor=Performance().start()
        self.assertEqual(add(1,2),3);self.assertEqual(add(2,3),5)
        self.assertEqual(monitor.finish()['phases']['call']['calls'],2)

    def test_windows_counters_are_real_and_scope_explicit(self):
        monitor=Performance(0.02).start();time.sleep(0.04);result=monitor.finish()
        if os.name=='nt':
            self.assertEqual(result['resource_monitor_status'],'AVAILABLE')
            self.assertGreater(result['memory']['root_rss_bytes'],0)
            self.assertGreaterEqual(result['resource_samples'],2)
        self.assertIn('Excludes Docker',result['resource_scope'])
        self.assertGreaterEqual(result['cpu_seconds_root'],0)

    def test_monitor_unavailable_is_reported_not_fabricated(self):
        with patch('src.transform.performance.WindowsProcesses',side_effect=OSError):
            result=Performance().start().finish()
        self.assertEqual(result['resource_monitor_status'],'UNAVAILABLE')
        self.assertEqual(result['resource_samples'],0)

    def test_m4_fingerprint_covers_instrumentation(self):
        self.assertIn('src/transform/performance.py',processing_files(ROOT))

    def test_invalid_threads_rejected_before_pipeline_io(self):
        from src.transform.silver import run_silver
        for threads in (0,-1,True,'2',(os.cpu_count() or 1)+1):
            with self.subTest(threads=threads),self.assertRaises(ValueError):
                run_silver(None,None,None,None,None,None,threads=threads)

    def test_pipeline_reports_full_and_reuse_without_changing_manifest_quality(self):
        fixture=test_silver.SilverTest();fixture.setUp();self.addCleanup(fixture.doCleanups)
        client=fixture.bronze();first=fixture.run_snapshot(client);again=fixture.run_snapshot(client)
        self.assertEqual((first['status'],again['status']),('published','reused'))
        self.assertFalse(again['pointer_updated'])
        for result in (first,again):
            perf=result['performance']
            self.assertEqual(perf['rows'],result['total_rows'])
            self.assertEqual(perf['duckdb_threads'],1)
            self.assertIn('great_expectations',perf['phases'])
            self.assertIn('schema_contract',perf['phases'])
        self.assertIn('parquet_materialization_combined_transform',first['performance']['phases'])
        self.assertNotIn('parquet_materialization_combined_transform',again['performance']['phases'])
        for name in ('bronze_read_verify','pseudonymization_identity_materialization','schema_contract',
                     'normalize_view_definition','parquet_materialization_combined_transform','publication_or_reuse_integrity'):
            self.assertEqual(first['performance']['phases'][name]['parent_scopes'],['pipeline'])
