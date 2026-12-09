"""Regression gates for private setup and conditional auxiliary report delivery."""
import ast,hashlib,io,json,types,unittest
from pathlib import Path
from src.load.silver_operations import CandidateStore
from src.orchestration.historical_source import HistoricalBronzeSource
ROOT=Path(__file__).resolve().parents[2]
class ReleaseRegressions(unittest.TestCase):
    def test_prepare_umask_first(self):
        tree=ast.parse((ROOT/'scripts/prepare_orchestration.py').read_bytes());fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='main')
        self.assertEqual(ast.unparse(fn.body[0]),'os.umask(63)')
    def test_quality_upload_is_immutable(self):
        calls=[];cfg=types.SimpleNamespace(bucket='isolated',prefixes={'silver':'silver'})
        store=CandidateStore(types.SimpleNamespace(put_object=lambda **kw:calls.append(kw)),cfg,'candidates/silver/'+'a'*32+'/')
        raw=b'{"quality_upload_failed":true}'
        store.put_object(Bucket=cfg.bucket,Key='quality/run_id=synthetic/validation.json',Body=raw)
        self.assertEqual(calls[0]['IfNoneMatch'],'*');self.assertEqual(calls[0]['Body'],raw)
        self.assertTrue(calls[0]['Key'].startswith('candidates/silver/'))
    def source(self):
        sv='a'*64;v='b'*64;old='c'*64
        tables={n:{'parquet_key':f'bronze/source_version={sv}/table={n}/part-00000.parquet'} for n in ('assessments','courses','studentAssessment','studentInfo','studentRegistration','studentVle','vle')}
        def manifest(version):return json.dumps({'status':'complete','source_version':sv,'dataset_version':version,'tables':tables}).encode()
        raw=manifest(v);prior=manifest(old)
        def pointer(ver,data):return {'dataset_version':ver,'source_version':sv,'manifest_key':f'manifests/dataset_version={ver}/bronze.json','manifest_sha256':hashlib.sha256(data).hexdigest()}
        p=pointer(v,raw);h=pointer(old,prior)
        client=types.SimpleNamespace(get_object=lambda **kw:{'Body':io.BytesIO(prior)})
        return client,p,raw,h,prior
    def test_only_pinned_historical_manifest_read(self):
        c,p,raw,h,prior=self.source();s=HistoricalBronzeSource(c,'isolated','bronze','candidates/bronze/'+'a'*32+'/',p,raw,historical_pointer=h,historical_bytes=prior,allow_other_reads=True)
        self.assertEqual(s.get_object(Bucket='isolated',Key=h['manifest_key'])['Body'].read(),prior)
        with self.assertRaises(ValueError):s.get_object(Bucket='isolated',Key='manifests/dataset_version='+'d'*64+'/bronze.json')
    def test_historical_manifest_checksum_not_optional(self):
        c,p,raw,h,prior=self.source();h['manifest_sha256']='0'*64
        with self.assertRaises(ValueError):HistoricalBronzeSource(c,'isolated','bronze','candidates/bronze/'+'a'*32+'/',p,raw,historical_pointer=h,historical_bytes=prior,allow_other_reads=True)
if __name__=='__main__':unittest.main()
