"""Route a hash-pinned candidate as ETL input without updating a production pointer."""
import hashlib,io,json,re

TABLES={'assessments','courses','studentAssessment','studentInfo','studentRegistration','studentVle','vle'}
def require(ok,message):
    if not ok:raise ValueError(message)
def decode(raw):
    def pairs(items):
        d={}
        for k,v in items:
            require(k not in d,'Duplicate source metadata field');d[k]=v
        return d
    return json.loads(raw,object_pairs_hook=pairs)

class CandidateSource:
    def __init__(self,client,bucket,layer,namespace,pointer,manifest_bytes,*,output_namespace=None,allow_other_reads=False):
        require(layer in ('bronze','silver'),'Invalid source layer')
        require(re.fullmatch('candidates/'+layer+'/[0-9a-f]{32}/',namespace) is not None,'Invalid candidate input namespace')
        require(isinstance(pointer,dict) and re.fullmatch('[0-9a-f]{64}',str(pointer.get('dataset_version',''))) and re.fullmatch('[0-9a-f]{64}',str(pointer.get('manifest_sha256',''))),'Invalid pinned source identity')
        version=pointer['dataset_version'];key=f'manifests/dataset_version={version}/{layer}.json'
        require(pointer.get('manifest_key')==key and hashlib.sha256(manifest_bytes).hexdigest()==pointer['manifest_sha256'],'Pinned input manifest differs')
        m=decode(manifest_bytes);require(m.get('status')=='complete' and m.get('dataset_version')==version and set(m.get('tables',{}))==TABLES,'Candidate input inventory differs')
        root=(f'bronze/source_version={m.get("source_version")}/' if layer=='bronze' else f'silver/dataset_version={version}/')
        if layer=='bronze':require(re.fullmatch('[0-9a-f]{64}',str(m.get('source_version',''))) and pointer.get('source_version')==m['source_version'],'Bronze source version differs')
        keys={f'published/{layer}.json',key}
        for name,t in m['tables'].items():
            expected=root+'table='+name+'/part-00000.parquet';require(t.get('parquet_key')==expected,'Candidate table key differs');keys.add(expected)
        if output_namespace is not None:require(layer=='bronze' and re.fullmatch('candidates/silver/[0-9a-f]{32}/',output_namespace) is not None,'Only isolated Silver output allowed')
        self.client,self.bucket,self.layer,self.namespace=client,bucket,layer,namespace
        self.pointer,self.manifest_bytes,self.keys=pointer,manifest_bytes,keys
        self.output_namespace,self.allow_other_reads=output_namespace,allow_other_reads
    @property
    def meta(self):return getattr(self.client,'meta',None)
    def close(self):return self.client.close()
    def key(self,bucket,key):
        require(bucket==self.bucket and isinstance(key,str) and '..' not in key.split('/') and '\\' not in key,'Invalid source request')
        if key in self.keys:return self.namespace+key
        require(not key.startswith(self.layer+'/') and not (key.startswith('manifests/') and key.endswith('/'+self.layer+'.json')) and key!='published/'+self.layer+'.json','Unpinned source version; no published fallback')
        require(self.allow_other_reads,'Read outside pinned source');return key
    def get_object(self,**kw):
        original=kw['Key'];mapped=self.key(kw['Bucket'],original);response=self.client.get_object(**{**kw,'Key':mapped})
        if original in (f'published/{self.layer}.json',self.pointer['manifest_key']):
            try:raw=response['Body'].read(8*1024*1024+1)
            finally:response['Body'].close()
            require(len(raw)<=8*1024*1024,'Source metadata too large')
            require(decode(raw)==self.pointer if original.startswith('published/') else raw==self.manifest_bytes,'Candidate input changed during run')
            response={**response,'Body':io.BytesIO(raw)}
        return response
    def head_object(self,**kw):return self.client.head_object(**{**kw,'Key':self.key(kw['Bucket'],kw['Key'])})
    def download_file(self,bucket,key,target):return self.client.download_file(bucket,self.key(bucket,key),target)
    def put_object(self,**kw):
        require(self.output_namespace is not None and kw['Bucket']==self.bucket and kw['Key'].startswith(self.output_namespace) and '..' not in kw['Key'].split('/') and '\\' not in kw['Key'],'Write outside isolated output')
        require(kw.get('IfNoneMatch')=='*' or isinstance(kw.get('IfMatch'),str),'Conditional candidate write required')
        return self.client.put_object(**kw)

def from_record(client,bucket,raw,expected_sha256):
    require(isinstance(raw,bytes) and len(raw)<=2*1024*1024 and hashlib.sha256(raw).hexdigest()==expected_sha256,'Candidate source record checksum differs')
    record=decode(raw)
    require(isinstance(record,dict) and set(record)=={'contract','layer','namespace','pointer'} and record['contract']=='oulad-g5-candidate-source-v1','Invalid candidate source record')
    layer=record['layer'];namespace=record['namespace'];pointer=record['pointer']
    require(layer in ('bronze','silver') and isinstance(namespace,str) and re.fullmatch('candidates/'+layer+'/[0-9a-f]{32}/',namespace) is not None,'Invalid candidate source namespace')
    require(isinstance(pointer,dict) and re.fullmatch('[0-9a-f]{64}',str(pointer.get('dataset_version',''))) and pointer.get('manifest_key')==f'manifests/dataset_version={pointer["dataset_version"]}/{layer}.json','Invalid candidate source pointer')
    response=client.get_object(Bucket=bucket,Key=namespace+pointer['manifest_key'])
    try:manifest=response['Body'].read(8*1024*1024+1)
    finally:response['Body'].close()
    require(len(manifest)<=8*1024*1024,'Candidate manifest too large')
    return CandidateSource(client,bucket,layer,namespace,pointer,manifest)
