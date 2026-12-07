"""Pin and download approved Silver using the existing verify-only identity."""
import hashlib
import json
from pathlib import Path
import re

TABLES={'courses':'stg_courses','studentRegistration':'stg_student_registration','studentVle':'stg_student_vle','vle':'stg_vle'}
ALL_TABLES={'assessments','courses','studentAssessment','studentInfo','studentRegistration','studentVle','vle'}
class GoldSourceError(ValueError):pass

def decode(data):
    def pairs(items):
        result={}
        for key,value in items:
            if key in result:raise GoldSourceError('Duplicate JSON field')
            result[key]=value
        return result
    return json.loads(data,object_pairs_hook=pairs)

def verify_manifest(pointer_bytes,manifest_bytes,version,digest,prefix):
    if not re.fullmatch('[0-9a-f]{64}',version) or not re.fullmatch('[0-9a-f]{64}',digest):raise GoldSourceError('Expected source identity malformed')
    pointer=decode(pointer_bytes)
    if (pointer.get('dataset_version')!=version or pointer.get('manifest_sha256')!=digest
        or pointer.get('manifest_key')!=f'manifests/dataset_version={version}/silver.json'):raise GoldSourceError('Published Silver differs from approved input')
    if hashlib.sha256(manifest_bytes).hexdigest()!=digest:raise GoldSourceError('Manifest byte checksum differs')
    manifest=decode(manifest_bytes)
    if manifest.get('status')!='complete' or manifest.get('dataset_version')!=version or set(manifest.get('tables',{}))!=ALL_TABLES:raise GoldSourceError('Silver manifest incomplete or inconsistent')
    for name in TABLES:
        t=manifest['tables'][name]
        if (t.get('status')!='verified' or type(t.get('rows')) is not int or t['rows']<0 or t.get('input_rows')!=t['rows']
            or t.get('mismatched_rows')!=0 or type(t.get('parquet_bytes')) is not int or t['parquet_bytes']<=0
            or not re.fullmatch('[0-9a-f]{64}',str(t.get('parquet_sha256','')))
            or t.get('parquet_key')!=f'{prefix}/dataset_version={version}/table={name}/part-00000.parquet'):
            raise GoldSourceError('Selected Silver table metadata invalid')
    return manifest

def get_bytes(client,bucket,key):
    response=client.get_object(Bucket=bucket,Key=key)
    try:data=response['Body'].read(8*1024*1024+1)
    finally:response['Body'].close()
    if len(data)>8*1024*1024:raise GoldSourceError('Metadata too large')
    return data,response.get('ETag')

def download_verified(client,bucket,entry,target):
    target=Path(target);partial=target.with_suffix('.part')
    if target.exists() or partial.exists():raise GoldSourceError('Cache target exists; never overwrite')
    response=client.get_object(Bucket=bucket,Key=entry['parquet_key']);h=hashlib.sha256();size=0
    try:
        with partial.open('xb') as out:
            while chunk:=response['Body'].read(1024*1024):
                size+=len(chunk)
                if size>entry['parquet_bytes']:raise GoldSourceError('Downloaded Parquet exceeds approved size')
                h.update(chunk);out.write(chunk)
    finally:response['Body'].close()
    if size!=entry['parquet_bytes'] or h.hexdigest()!=entry['parquet_sha256']:raise GoldSourceError('Parquet checksum/size differs')
    partial.rename(target)
    return {'sha256':h.hexdigest(),'bytes':size}

def table_stats(db,relation,columns):
    actual=[(r[0],r[1]) for r in db.execute('describe select * from '+relation).fetchall()]
    expected=[(c['name'],c['type']) for c in columns]
    if actual!=expected or any(n=='id_student' for n,t in actual):raise GoldSourceError('Staging/source schema differs from independent Silver contract')
    expr=', '.join('count(*) filter (where "'+c['name']+'" is null)' for c in columns)
    values=db.execute('select count(*), '+expr+' from '+relation).fetchone()
    nulls={c['name']:values[i+1] for i,c in enumerate(columns)}
    if any(nulls[c['name']] and not c['nullable'] for c in columns):raise GoldSourceError('Logical nullable contract violated')
    return {'rows':values[0],'null_counts':nulls,'schema':[{'name':n,'type':t} for n,t in actual]}
