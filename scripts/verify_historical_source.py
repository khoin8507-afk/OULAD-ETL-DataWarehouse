"""Verify a frozen code-only source bundle. Does not extract or execute archived code."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import zipfile

from src.transform.versioning import code_version, IDENTITY_FIELDS


def verify(archive, manifest, expected_code_version):
    archive,manifest=Path(archive),Path(manifest)
    metadata=json.loads(manifest.read_text(encoding='utf-8'))
    if metadata.get('contract')!='oulad-historical-source-v1' or metadata.get('code_version')!=expected_code_version:
        raise ValueError('Historical source contract or trusted code version differs')
    if hashlib.sha256(archive.read_bytes()).hexdigest()!=metadata.get('archive_sha256'):
        raise ValueError('Historical source archive checksum differs')
    assets=metadata['assets'];paths=[r['path'] for r in assets]
    if not paths or len(set(paths))!=len(paths):raise ValueError('Historical source inventory empty or duplicated')
    for path in paths:
        if not isinstance(path,str) or '\\' in path or PurePosixPath(path).is_absolute() or any(p in ('.','..') for p in path.split('/')) or ':' in path:
            raise ValueError('Unsafe historical source path')
        if not (path.startswith(('src/','scripts/','config/')) or path=='requirements.txt'):
            raise ValueError('Historical source path outside source inventory')
        if Path(path).suffix not in ('.py','.json','.lock','.txt'):raise ValueError('Unexpected historical source file type')
    with zipfile.ZipFile(archive) as z:
        members=z.infolist();names=[r.filename for r in members]
        if len(set(names))!=len(names) or set(names)!={'processing-identity.json',*['source/'+n for n in paths]}:
            raise ValueError('Historical archive member inventory differs')
        if any(r.is_dir() or r.file_size>4*1024**2 or (r.external_attr>>16)&0o170000==0o120000 for r in members):
            raise ValueError('Historical archive member unsafe or too large')
        identity_bytes=z.read('processing-identity.json')
        if hashlib.sha256(identity_bytes).hexdigest()!=metadata['processing_identity_sha256']:
            raise ValueError('Historical identity checksum differs')
        identity=json.loads(identity_bytes)
        if set(identity)!=set(IDENTITY_FIELDS)|{'code_version','producer_contract'}:
            raise ValueError('Historical identity fields differ or contain private metadata')
        if code_version(identity)!=expected_code_version or identity['code_version']!=expected_code_version:
            raise ValueError('Historical processing fingerprint differs')
        if identity['producer_contract']!=metadata['producer_contract'] or set(identity['code_sha256'])!=set(paths):
            raise ValueError('Historical producer or inventory differs')
        for row in assets:
            data=z.read('source/'+row['path'])
            if (hashlib.sha256(data).hexdigest()!=row['sha256'] or row['sha256']!=identity['code_sha256'][row['path']]
                    or len(data)!=row['bytes'] or data.count(b'\r\n')!=row['crlf_count'] or data.count(b'\n')!=row['lf_count']):
                raise ValueError('Historical source bytes differ')
    return {'status':'PASS','assets':len(paths),'code_version':expected_code_version,'new_dependency_environment_built':False,
            'snapshot_recreated':False,'archive_executed':False,'extracted':False}


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--archive',type=Path,required=True)
    p.add_argument('--manifest',type=Path,required=True);p.add_argument('--expected-code-version',required=True);a=p.parse_args()
    print(json.dumps(verify(a.archive,a.manifest,a.expected_code_version)))


if __name__=='__main__':
    try:main()
    except Exception as e:
        print(json.dumps({'status':'FAIL','error_type':type(e).__name__}));raise SystemExit(1) from None
