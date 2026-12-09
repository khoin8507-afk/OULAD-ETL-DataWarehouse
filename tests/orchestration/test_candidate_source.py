import hashlib,io,json,unittest
from src.orchestration.candidate_source import CandidateSource,TABLES,from_record
class Fake:
    def __init__(self):self.calls=[];self.data=b'{}'
    def get_object(self,**kw):self.calls.append(kw);return {'Body':io.BytesIO(self.data)}
    def put_object(self,**kw):self.calls.append(kw);return {}
    def close(self):self.closed=True
class CandidateSourceTests(unittest.TestCase):
    def setUp(self):
        self.c=Fake();self.ns='candidates/bronze/'+'a'*32+'/';self.out='candidates/silver/'+'b'*32+'/';self.v='c'*64;self.s='d'*64
        self.m={'status':'complete','dataset_version':self.v,'source_version':self.s,'tables':{n:{'parquet_key':f'bronze/source_version={self.s}/table={n}/part-00000.parquet'} for n in TABLES}}
        self.raw=json.dumps(self.m).encode();self.p={'dataset_version':self.v,'source_version':self.s,'manifest_key':f'manifests/dataset_version={self.v}/bronze.json','manifest_sha256':hashlib.sha256(self.raw).hexdigest()}
    def make(self,**kw):return CandidateSource(self.c,'synthetic','bronze',self.ns,self.p,self.raw,**kw)
    def test_redirect_pointer_without_production_read(self):
        self.c.data=json.dumps(self.p).encode();self.make().get_object(Bucket='synthetic',Key='published/bronze.json');self.assertEqual(self.c.calls[0]['Key'],self.ns+'published/bronze.json')
    def test_manifest_checksum_rejected_before_io(self):
        with self.assertRaises(ValueError):CandidateSource(self.c,'synthetic','bronze',self.ns,self.p,self.raw+b' ')
        self.assertEqual(self.c.calls,[])
    def test_changed_pointer_rejected(self):
        with self.assertRaises(ValueError):self.make().get_object(Bucket='synthetic',Key='published/bronze.json')
    def test_other_source_version_never_falls_back(self):
        with self.assertRaises(ValueError):self.make(allow_other_reads=True).get_object(Bucket='synthetic',Key='bronze/source_version='+'e'*64+'/table=courses/part-00000.parquet')
        self.assertEqual(self.c.calls,[])
    def test_production_write_rejected(self):
        with self.assertRaises(ValueError):self.make(output_namespace=self.out).put_object(Bucket='synthetic',Key='published/silver.json',Body=b'{}',IfNoneMatch='*')
        self.assertEqual(self.c.calls,[])
    def test_isolated_conditional_write_allowed(self):
        self.make(output_namespace=self.out).put_object(Bucket='synthetic',Key=self.out+'published/silver.json',Body=b'{}',IfNoneMatch='*');self.assertEqual(len(self.c.calls),1)
    def test_unconditional_write_rejected(self):
        with self.assertRaises(ValueError):self.make(output_namespace=self.out).put_object(Bucket='synthetic',Key=self.out+'published/silver.json',Body=b'{}')
    def test_foreign_bucket_rejected(self):
        with self.assertRaises(ValueError):self.make().get_object(Bucket='other',Key='published/bronze.json')
    def test_record_hash_and_manifest_verified(self):
        record=json.dumps({'contract':'oulad-g5-candidate-source-v1','layer':'bronze','namespace':self.ns,'pointer':self.p}).encode()
        self.c.data=self.raw
        adapter=from_record(self.c,'synthetic',record,hashlib.sha256(record).hexdigest())
        self.assertEqual(adapter.pointer,self.p)
        adapter.close();self.assertTrue(self.c.closed)
    def test_record_tamper_rejected_before_remote_read(self):
        with self.assertRaises(ValueError):from_record(self.c,'synthetic',b'{}','a'*64)
        self.assertEqual(self.c.calls,[])
