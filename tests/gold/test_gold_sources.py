"""Synthetic metadata/Parquet fixtures only; no live MinIO credentials."""
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
import duckdb
from src.gold.sources import TABLES,ALL_TABLES,GoldSourceError,verify_manifest,download_verified,table_stats

class GetOnly:
    def __init__(self,data):self.data=data;self.calls=[]
    def get_object(self,**kw):self.calls.append(kw);return {'Body':io.BytesIO(self.data)}

class GoldSourceTests(unittest.TestCase):
    def fixture(self):
        v='a'*64
        tables={n:{} for n in ALL_TABLES}
        for n in TABLES:tables[n]={'status':'verified','rows':2,'input_rows':2,'mismatched_rows':0,'parquet_bytes':3,'parquet_sha256':hashlib.sha256(b'abc').hexdigest(),'parquet_key':f'silver/dataset_version={v}/table={n}/part-00000.parquet'}
        m=json.dumps({'status':'complete','dataset_version':v,'tables':tables}).encode();h=hashlib.sha256(m).hexdigest();p=json.dumps({'dataset_version':v,'manifest_sha256':h,'manifest_key':f'manifests/dataset_version={v}/silver.json'}).encode()
        return v,p,m,h
    def test_approved_manifest(self):
        v,p,m,h=self.fixture();self.assertEqual(len(verify_manifest(p,m,v,h,'silver')['tables']),7)
    def test_tampered_manifest(self):
        v,p,m,h=self.fixture()
        with self.assertRaises(GoldSourceError):verify_manifest(p,m+b' ',v,h,'silver')
    def test_wrong_published_version(self):
        v,p,m,h=self.fixture()
        with self.assertRaises(GoldSourceError):verify_manifest(p,m,'b'*64,h,'silver')
    def test_incomplete_manifest(self):
        v,p,m,h=self.fixture();d=json.loads(m);d['tables'].pop('courses');m=json.dumps(d).encode();h=hashlib.sha256(m).hexdigest();q=json.loads(p);q['manifest_sha256']=h
        with self.assertRaises(GoldSourceError):verify_manifest(json.dumps(q).encode(),m,v,h,'silver')
    def test_object_path_cannot_escape_snapshot(self):
        v,p,m,h=self.fixture();d=json.loads(m);d['tables']['courses']['parquet_key']='published/silver.json';m=json.dumps(d).encode();h=hashlib.sha256(m).hexdigest();q=json.loads(p);q['manifest_sha256']=h
        with self.assertRaises(GoldSourceError):verify_manifest(json.dumps(q).encode(),m,v,h,'silver')
    def test_download_checksum_and_get_only(self):
        with tempfile.TemporaryDirectory() as t:
            c=GetOnly(b'abc');e={'parquet_key':'fixture','parquet_sha256':hashlib.sha256(b'abc').hexdigest(),'parquet_bytes':3};p=Path(t)/'good.parquet'
            download_verified(c,'fixture',e,p);self.assertEqual(p.read_bytes(),b'abc');self.assertEqual(len(c.calls),1)
            c=GetOnly(b'bad')
            with self.assertRaises(GoldSourceError):download_verified(c,'fixture',e,Path(t)/'bad.parquet')
            self.assertFalse((Path(t)/'bad.parquet').exists())
    def test_schema_count_nullable_and_multiplicity(self):
        cols=[{'name':'x','type':'INTEGER','nullable':False}]
        with duckdb.connect(config={'threads':1}) as db:
            db.execute('create table sample(x integer)');db.execute('insert into sample values (1),(1)')
            self.assertEqual(table_stats(db,'sample',cols)['rows'],2)
            with self.assertRaises(GoldSourceError):table_stats(db,'sample',[{'name':'x','type':'BIGINT','nullable':False}])
            db.execute('insert into sample values (null)')
            with self.assertRaises(GoldSourceError):table_stats(db,'sample',cols)

if __name__=='__main__':unittest.main()
