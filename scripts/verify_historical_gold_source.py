"""Verify frozen Gold producer bytes and fingerprint; never execute archived code."""
import argparse,hashlib,json,zipfile
from pathlib import Path
from src.gold.acceptance import processing_identity
from src.gold.sources import decode,GoldSourceError
from scripts.profile_oulad import checksum

def verify(archive,manifest,expected,output):
    archive=Path(archive);m=decode(Path(manifest).read_bytes());out=Path(output)
    if m.get('contract')!='oulad-gold-source-archive-v1' or m.get('processing',{}).get('fingerprint')!=expected or checksum(archive)!=m.get('archive_sha256'):raise GoldSourceError('Historical Gold archive identity differs')
    files=m['processing']['files']
    with zipfile.ZipFile(archive) as z:
        names=z.namelist()
        if len(names)!=len(set(n.casefold() for n in names)) or set(names)!=set(files):raise GoldSourceError('Historical Gold inventory differs')
        for n in names:
            if '\\' in n or ':' in n or Path(n).is_absolute() or '..' in Path(n).parts or z.getinfo(n).file_size>4*1024**2:raise GoldSourceError('Historical Gold archive path/size invalid')
            if hashlib.sha256(z.read(n)).hexdigest()!=files[n]:raise GoldSourceError('Historical Gold source checksum differs')
        out.mkdir(exist_ok=False)
        for n in names:
            p=out/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(z.read(n))
    actual=processing_identity(out)
    if actual!=m['processing']:raise GoldSourceError('Historical Gold processing/dependency/runtime differs')
    return {'status':'PASS','assets':len(files),'fingerprint':expected,'archived_code_executed':False}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--archive',required=True,type=Path);p.add_argument('--manifest',required=True,type=Path);p.add_argument('--expected-fingerprint',required=True);p.add_argument('--workspace',required=True,type=Path);a=p.parse_args()
    from scripts.run_gold_staging import check_workspace
    work=check_workspace(a.workspace);print(json.dumps(verify(a.archive,a.manifest,a.expected_fingerprint,work/'source')))
if __name__=='__main__':main()
