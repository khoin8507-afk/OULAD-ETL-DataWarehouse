import json
import io
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from scripts.benchmark_silver import BenchmarkS3, DockerMonitor, _assert_private, run
from test_bronze import MemoryS3
import test_silver


class BenchmarkIsolationTest(unittest.TestCase):
    def setUp(self):
        self.store=MemoryS3();self.namespace='_checks/l2/'+'a'*32+'/t1-r1/'
        self.client=BenchmarkS3(self.store,self.namespace)

    def test_bronze_reads_stay_at_source(self):
        self.store.put_object(Bucket='fixture',Key='published/bronze.json',Body=b'original')
        self.assertEqual(self.client.get_object(Bucket='fixture',Key='published/bronze.json')['Body'].read(),b'original')

    def test_all_silver_metadata_writes_are_virtualized(self):
        for key in ('published/silver.json','manifests/dataset_version=x/silver.json','quality/run_id=x/validation.json'):
            self.client.put_object(Bucket='fixture',Key=key,Body=b'{}',IfNoneMatch='*')
            self.assertNotIn(key,self.store.objects)
            self.assertEqual(self.store.objects[self.namespace+key],b'{}')
            self.assertEqual(self.client.get_object(Bucket='fixture',Key=key)['Body'].read(),b'{}')

    def test_production_data_and_bronze_pointer_writes_rejected(self):
        for key in ('published/bronze.json','bronze/table=x/part.parquet','silver/production.parquet','arbitrary'):
            with self.subTest(key=key),self.assertRaises(ValueError):
                self.client.put_object(Bucket='fixture',Key=key,Body=b'never')
        self.assertEqual(self.store.objects,{})

    def test_private_workspace_cannot_be_repository_or_shared_output(self):
        for path in (Path('C:/NCKH/OULAD-ETL-DataWarehouse'),Path.cwd()):
            with self.subTest(path=str(path)),self.assertRaises(ValueError):_assert_private(path)

    def test_minio_stats_parsing_is_separate_from_python_memory(self):
        process=SimpleNamespace(stdout=io.StringIO(json.dumps({'MemUsage':'2MiB / 8GiB','CPUPerc':'12.5%'})+'\n'),
                                stderr=io.StringIO(),poll=lambda:0,wait=lambda timeout:0)
        with patch('scripts.benchmark_silver.subprocess.Popen',return_value=process):
            monitor=DockerMonitor().start();monitor.thread.join(timeout=5);result=monitor.finish()
        self.assertEqual(result['status'],'AVAILABLE')
        self.assertEqual(result['peak_memory_bytes'],2*1024**2)
        self.assertEqual(result['peak_cpu_percent'],12.5)
        self.assertIn('not WSL2',result['scope'])

    def test_failed_worker_retains_only_its_recorded_scope_for_review(self):
        fixture=test_silver.SilverTest();fixture.setUp();self.addCleanup(fixture.doCleanups)
        client=SimpleNamespace(get_bucket_versioning=lambda **kw:{},close=lambda:None)
        state={'started':False}
        def objects(client,bucket,prefix=''):
            return {prefix+'silver/part.parquet':{'etag':'fixture','bytes':1}} if state['started'] and '/t1-r1/' in prefix else {}
        def failed(*args,**kwargs):state['started']=True;return SimpleNamespace(returncode=1)
        docker=SimpleNamespace(label='',finish=lambda:{'status':'UNAVAILABLE'})
        docker.start=lambda:docker
        args=SimpleNamespace(private_root=fixture.root,env=fixture.root/'.env',result=fixture.root/'result.json')
        with patch('scripts.benchmark_silver._assert_private'),patch('scripts.benchmark_silver.load_config',return_value=fixture.config),patch(
                'scripts.benchmark_silver.create_client',return_value=client),patch('scripts.benchmark_silver._objects',side_effect=objects),patch(
                'scripts.benchmark_silver.DockerMonitor',return_value=docker),patch('scripts.benchmark_silver.subprocess.run',side_effect=failed):
            with self.assertRaises(RuntimeError):run(args)
        result=json.loads(args.result.read_text(encoding='utf-8'))
        self.assertEqual((result['status'],result['cleanup']),('FAILED','RETAINED_FOR_REVIEW'))
        self.assertEqual(len(result['owned_keys_recorded']),1)
        self.assertTrue(all(k.startswith(result['namespace']) for k in result['owned_keys_recorded']))
        self.assertTrue((fixture.root/'l2-owned-scope.json').is_file())
