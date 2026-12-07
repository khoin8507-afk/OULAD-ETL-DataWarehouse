"""Synthetic CAS/IAM contract probes. No real endpoints or credentials."""
import hashlib,io,json,threading,copy,tempfile
from pathlib import Path
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
import unittest
from botocore.exceptions import ClientError,EndpointConnectionError,ParamValidationError
from src.gold.publication import cas,PublicationConflict,PublicationRetryable,PublicationUnsupported,PublicationIntegrityError,validate_manifest,publish,rollback,CONTRACT,TABLES
from src.gold.storage import policy

class FakeGoldS3:
    def __init__(self):self.objects={};self.lock=threading.RLock();self.before=False;self.after=False;self.unsupported=False;self.puts=0
    def get_object(self,**kw):
        with self.lock:
            if kw['Key'] not in self.objects:raise ClientError({'Error':{'Code':'NoSuchKey'},'ResponseMetadata':{'HTTPStatusCode':404}},'GetObject')
            data=self.objects[kw['Key']];return {'Body':io.BytesIO(data),'ETag':'"'+hashlib.sha256(data).hexdigest()+'"'}
    def put_object(self,**kw):
        with self.lock:
            self.puts+=1
            if self.unsupported:raise ParamValidationError(report='synthetic conditional-write unsupported')
            if self.before:raise EndpointConnectionError(endpoint_url='http://synthetic.invalid')
            old=self.objects.get(kw['Key']);etag=None if old is None else '"'+hashlib.sha256(old).hexdigest()+'"'
            if kw.get('IfMatch') is not None and kw['IfMatch']!=etag or kw.get('IfNoneMatch')=='*' and old is not None:raise ClientError({'Error':{'Code':'PreconditionFailed'},'ResponseMetadata':{'HTTPStatusCode':412}},'PutObject')
            self.objects[kw['Key']]=kw['Body']
            if self.after:raise EndpointConnectionError(endpoint_url='http://synthetic.invalid')
            return {}

class GoldPublicationTests(unittest.TestCase):
    def setUp(self):self.c=FakeGoldS3();self.bucket='synthetic';self.key='_checks/gold/synthetic/pointer'
    def current(self):
        from src.load.publication import get_json
        return get_json(self.c,self.bucket,self.key)
    def test_initial_create_and_reuse(self):
        r=cas(self.c,self.bucket,self.key,{'v':1},None,None);self.assertTrue(r['updated']);p,e=self.current();self.assertFalse(cas(self.c,self.bucket,self.key,p,p,e)['updated']);self.assertEqual(self.c.puts,1)
    def test_matching_update(self):
        cas(self.c,self.bucket,self.key,{'v':1},None,None);p,e=self.current();cas(self.c,self.bucket,self.key,{'v':2},p,e);self.assertEqual(self.current()[0],{'v':2})
    def test_stale_etag_is_refused(self):
        cas(self.c,self.bucket,self.key,{'v':1},None,None);p,e=self.current();cas(self.c,self.bucket,self.key,{'v':2},p,e)
        with self.assertRaises(PublicationConflict):cas(self.c,self.bucket,self.key,{'v':3},p,e)
        self.assertEqual(self.current()[0],{'v':2})
    def test_two_writers_only_one_wins(self):
        cas(self.c,self.bucket,self.key,{'v':0},None,None);p,e=self.current();barrier=threading.Barrier(2)
        def writer(n):
            barrier.wait()
            try:cas(self.c,self.bucket,self.key,{'v':n},p,e);return 'WIN'
            except PublicationConflict:return 'CONFLICT'
        with ThreadPoolExecutor(2) as pool:self.assertCountEqual(list(pool.map(writer,(1,2))),['WIN','CONFLICT'])
    def test_first_publication_race(self):
        barrier=threading.Barrier(2)
        def writer(n):
            barrier.wait()
            try:cas(self.c,self.bucket,self.key,{'v':n},None,None);return 'WIN'
            except PublicationConflict:return 'CONFLICT'
        with ThreadPoolExecutor(2) as pool:self.assertCountEqual(list(pool.map(writer,(1,2))),['WIN','CONFLICT'])
    def test_network_before_write_no_blind_retry(self):
        self.c.before=True
        with self.assertRaises(PublicationRetryable):cas(self.c,self.bucket,self.key,{'v':1},None,None)
        self.assertEqual(self.c.puts,1);self.assertIsNone(self.current()[0])
    def test_network_after_write_readback_establishes_success(self):
        self.c.after=True;self.assertTrue(cas(self.c,self.bucket,self.key,{'v':1},None,None)['updated']);self.assertEqual(self.c.puts,1)
    def test_unsupported_never_falls_back(self):
        self.c.unsupported=True
        with self.assertRaises(PublicationUnsupported):cas(self.c,self.bucket,self.key,{'v':1},None,None)
        self.assertEqual(self.c.puts,1)
    def test_rollback_requires_current_etag(self):
        cas(self.c,self.bucket,self.key,{'v':1},None,None);old,old_e=self.current();cas(self.c,self.bucket,self.key,{'v':2},old,old_e);new,new_e=self.current();cas(self.c,self.bucket,self.key,old,new,new_e);self.assertEqual(self.current()[0],old)
    def test_bad_observation_refused(self):
        with self.assertRaises(ValueError):cas(self.c,self.bucket,self.key,{'v':1},{'v':0},None)
    def test_gold_policies_are_separate_and_verifier_has_no_writes(self):
        for role in ('build','publish','verify'):
            p=policy('oulad',role,'a'*64);allow=[x for x in p['Statement'] if x['Effect']=='Allow']
            writes=[r for x in allow if 's3:PutObject' in x['Action'] for r in x['Resource']]
            if role=='verify':self.assertEqual(writes,[])
            elif role=='build':self.assertTrue(all('candidates/gold/' in r or '_checks/gold/' in r for r in writes))
            else:self.assertTrue(all('/gold/' in r or '/gold.json' in r for r in writes))
            self.assertFalse(any('bronze/' in r or '/silver/' in r or '/published/silver.json' in r for r in writes))
    def test_policy_injection_refused(self):
        for bucket,role,version in [('oulad','root','a'*64),('oulad*','build','a'*64),('oulad','verify','*')]:
            with self.assertRaises(ValueError):policy(bucket,role,version)

class GoldManifestTests(unittest.TestCase):
    def manifest(self):
        from src.gold.storage import fingerprint
        tables={n:{'status':'verified','rows':1,'sha256':hashlib.sha256(n.encode()).hexdigest(),'bytes':10,'schema':[{'name':'synthetic','type':'BIGINT'}]} for n in TABLES}
        silver={'dataset_version':'a'*64,'manifest_sha256':'b'*64};operation='8'*64;acceptance='9'*64;artifact='c'*64;producer='d'*64
        version=fingerprint({'silver':silver,'processing':'e'*64,'acceptance':acceptance,'operation':operation,'artifact':artifact,'parquet':{n:t['sha256'] for n,t in sorted(tables.items())}});prefix='gold/dataset_version='+version+'/'
        files={}
        for n,t in tables.items():t['key']=prefix+'table='+n+'/part-00000.parquet';files[t['key']]={'sha256':t['sha256'],'bytes':10}
        for n in ('gold-acceptance.json','acceptance.json','target/run_results.json','target/manifest.json','producer-code.zip'):files[prefix+'metadata/'+n]={'sha256':acceptance if n=='gold-acceptance.json' else producer if n=='producer-code.zip' else 'f'*64,'bytes':10}
        dbkey=prefix+'serving/dimensions.duckdb';files[dbkey]={'sha256':artifact,'bytes':10}
        return {'contract':CONTRACT,'status':'complete','dataset_version':version,'operation_version':operation,'gold_acceptance_sha256':acceptance,'silver':silver,'processing_fingerprint':'e'*64,'tables':tables,'files':files,'artifact':{'key':dbkey,'sha256':artifact,'bytes':10},'producer':{'key':prefix+'metadata/producer-code.zip','sha256':producer,'files':{}},'validation':{'models':14,'test_count':110,'fact_clicks':39605099,'eligible_clicks':37342849,'engagement_rows':817,'resource_rows':8613}}
    def test_complete_manifest_contract(self):validate_manifest(self.manifest())
    def test_missing_table_refused(self):
        m=self.manifest();m['tables'].pop('stg_vle')
        with self.assertRaises(ValueError):validate_manifest(m)
    def test_extra_object_refused(self):
        m=self.manifest();m['files']['gold/dataset_version='+m['dataset_version']+'/extra']={'sha256':'a'*64,'bytes':1}
        with self.assertRaises(ValueError):validate_manifest(m)
    def test_missing_object_refused(self):
        m=self.manifest();m['files'].pop(m['artifact']['key'])
        with self.assertRaises(ValueError):validate_manifest(m)
    def test_artifact_binding_refused(self):
        m=self.manifest();m['files'][m['artifact']['key']]['sha256']='0'*64
        with self.assertRaises(ValueError):validate_manifest(m)
    def test_acceptance_binding_refused(self):
        m=self.manifest();key=next(k for k in m['files'] if k.endswith('/gold-acceptance.json'));m['files'][key]['sha256']='0'*64
        with self.assertRaises(ValueError):validate_manifest(m)
    def test_changed_version_refused(self):
        m=self.manifest();m['processing_fingerprint']='0'*64
        with self.assertRaises(ValueError):validate_manifest(m)
    def test_failed_quality_gate_does_not_update_pointer(self):
        c=FakeGoldS3();bundle={'manifest':{'operation_version':'op'},'pointer':{'v':1},'files':{}}
        with patch('src.gold.publication.validate_manifest'),patch('src.gold.publication.operation_version',return_value='op'),patch('src.gold.publication.verify_remote',side_effect=PublicationIntegrityError('synthetic quality gate failure')):
            with self.assertRaises(PublicationIntegrityError):publish(bundle,SimpleNamespace(bucket='synthetic'),c,c,Path('synthetic'),approved=True)
        self.assertEqual(c.objects,{})
    def test_missing_publication_approval_does_not_write(self):
        c=FakeGoldS3()
        with self.assertRaises(ValueError):publish({},SimpleNamespace(bucket='synthetic'),c,c,Path('synthetic'))
        self.assertEqual(c.objects,{})
    def test_valid_reuse_performs_no_object_writes(self):
        c=FakeGoldS3();pointer={'v':1};cas(c,'synthetic','published/gold.json',pointer,None,None)
        from src.load.publication import get_json
        previous,etag=get_json(c,'synthetic','published/gold.json');count=c.puts
        with patch('src.gold.publication.validate_manifest'),patch('src.gold.publication.operation_version',return_value='op'),patch('src.gold.publication.verify_remote',return_value={'status':'PASS'}):
            result=publish({'manifest':{'operation_version':'op'},'pointer':pointer,'files':{}},SimpleNamespace(bucket='synthetic'),c,c,Path('synthetic'),approved=True,expected_previous=previous,expected_etag=etag)
        self.assertEqual(result['status'],'REUSED_VERIFIED');self.assertFalse(result['cas']['updated']);self.assertEqual(c.puts,count)
    def test_rollback_requires_separate_approval(self):
        c=FakeGoldS3()
        with self.assertRaises(ValueError):rollback(SimpleNamespace(bucket='synthetic'),c,c,Path('synthetic'),{})
        self.assertEqual(c.objects,{})
    def test_initial_publication_cannot_rollback_to_absence(self):
        c=FakeGoldS3()
        with patch('src.gold.publication.operation_version',return_value='op'):
            with self.assertRaises(ValueError):rollback(SimpleNamespace(bucket='synthetic'),c,c,Path('synthetic'),{'contract':CONTRACT,'action':'rollback','operation_version':'op','desired':None,'previous':{'v':1},'expected_etag':'"etag"'},approved=True)
        self.assertEqual(c.objects,{})
