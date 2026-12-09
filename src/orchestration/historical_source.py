"""Allow one checksum-pinned historical Bronze manifest during Silver validation."""
import hashlib,io,json,re
from src.orchestration.candidate_source import CandidateSource,require,decode

class HistoricalBronzeSource(CandidateSource):
    def __init__(self,*args,historical_pointer,historical_bytes,**kwargs):
        super().__init__(*args,**kwargs)
        p=historical_pointer
        require(isinstance(historical_bytes,bytes) and len(historical_bytes)<=8*1024**2,'Historical manifest too large or not bytes')
        require(all(re.fullmatch('[0-9a-f]{64}',str(p.get(k,''))) for k in ('dataset_version','source_version','manifest_sha256')),'Malformed historical identity')
        m=decode(historical_bytes)
        require(self.layer=='bronze' and p.get('manifest_key')==f'manifests/dataset_version={p.get("dataset_version")}/bronze.json','Historical Bronze key differs')
        require(hashlib.sha256(historical_bytes).hexdigest()==p.get('manifest_sha256'),'Historical Bronze checksum differs')
        require(m.get('status')=='complete' and m.get('dataset_version')==p.get('dataset_version') and m.get('source_version')==p.get('source_version')==self.pointer.get('source_version'),'Historical Bronze identity differs')
        require(p['manifest_key'] not in self.keys,'Historical manifest must not override candidate routing')
        self.historical_key,self.historical_bytes=p['manifest_key'],historical_bytes
    def get_object(self,**kw):
        if kw.get('Key')!=self.historical_key:return super().get_object(**kw)
        require(kw.get('Bucket')==self.bucket,'Historical read outside approved bucket')
        response=self.client.get_object(**kw)
        try:raw=response['Body'].read(8*1024**2+1)
        finally:response['Body'].close()
        require(raw==self.historical_bytes,'Historical Bronze changed after pinning')
        return {**response,'Body':io.BytesIO(raw)}

def routed_source(client,cfg,config,bronze,namespace=None):
    from scripts.orchestration_stage import pinned_manifest
    raw,_=pinned_manifest(client,cfg,bronze['pointer'],bronze['namespace'])
    previous=config['production_baseline']['silver'][0]
    _,silver=pinned_manifest(client,cfg,previous)
    history=config['production_baseline']['bronze'][0]
    require(silver['input']==history,'Historical Silver parent differs from approved baseline')
    if history['manifest_key']==bronze['pointer']['manifest_key']:
        return CandidateSource(client,cfg.bucket,'bronze',bronze['namespace'],bronze['pointer'],raw,output_namespace=namespace,allow_other_reads=True)
    historical_bytes,_=pinned_manifest(client,cfg,history)
    return HistoricalBronzeSource(client,cfg.bucket,'bronze',bronze['namespace'],bronze['pointer'],raw,
        historical_pointer=history,historical_bytes=historical_bytes,output_namespace=namespace,allow_other_reads=True)
