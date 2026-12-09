"""Explicit Linux installed-lock and reviewed source-export provenance profiles."""
import hashlib,importlib.metadata as metadata,json,re
from pathlib import Path,PurePosixPath
EXPORT='config/source_export_provenance.json'
EXPORT_CONTRACT='oulad-reviewed-linux-source-export-v1'
def require(ok,message):
    if not ok:raise ValueError(message)
def norm(s):return re.sub('[-_.]+','-',s).lower()
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def digest(h):return isinstance(h,str) and re.fullmatch('[0-9a-f]{64}',h) is not None
def validate_linux_sets(locked,active,runtime,installed):
    require(len(locked)==43 and locked==runtime and locked==installed,'Linux runtime must contain exactly the 43 pinned packages')
    require(set(locked)-set(active)=={'colorama','tzdata'} and not set(active)-set(locked),'Unknown Linux dependency marker delta')
    require(all(locked[n]==v for n,v in active.items()),'Active Linux package version differs')
def strict_linux_dependencies(root,locked,active):
    runtime={}
    for line in (Path(root)/'orchestration/linux-locks/silver.lock').read_text().splitlines():
        if not line or line.startswith('#'):continue
        require(re.fullmatch(r'[A-Za-z0-9_.-]+==[A-Za-z0-9_.+!-]+',line) is not None,'Unpinned Linux runtime lock')
        n,v=line.split('==');n=norm(n);require(n not in runtime,'Duplicate Linux runtime lock');runtime[n]=v
    installed={}
    for d in metadata.distributions():
        n=norm(d.metadata['Name'])
        if n=='pip':continue
        require(n not in installed,'Duplicate installed distribution');installed[n]=d.version
    validate_linux_sets(locked,active,runtime,installed)
    return dict(locked)
def verify_source_export(root,expected):
    root=Path(root);file=root/EXPORT
    require(digest(expected) and file.is_file() and not file.is_symlink() and sha(file)==expected,'Pinned source-export provenance required')
    p=json.loads(file.read_text());manifest_file=root/'g53-source-manifest.json'
    require(set(p)=={'contract','base_archive_sha256','base_manifest_sha256','baseline_commit','overrides','added_files'} and p['contract']==EXPORT_CONTRACT,'Source-export contract differs')
    require(digest(p['base_archive_sha256']) and digest(p['base_manifest_sha256']) and sha(manifest_file)==p['base_manifest_sha256'],'Accepted source manifest binding differs')
    m=json.loads(manifest_file.read_text())
    require(m['contract']=='oulad-g53-candidate-source-v1' and m['baseline_git_commit']==p['baseline_commit'] and re.fullmatch('[0-9a-f]{40}|[0-9a-f]{64}',p['baseline_commit']) is not None,'Export baseline reference differs')
    require(type(p['overrides']) is dict and type(p['added_files']) is dict and set(p['overrides'])<=set(m['files']) and not set(p['added_files'])&set(m['files']),'Reviewed overlay inventory invalid')
    expected_files={**m['files'],**p['overrides'],**p['added_files']}
    for n,h in expected_files.items():
        parts=PurePosixPath(n);f=root/n
        require(isinstance(n,str) and not parts.is_absolute() and '..' not in parts.parts and '\\' not in n and ':' not in n and digest(h),'Unsafe export file identity')
        require(f.is_file() and not f.is_symlink() and f.resolve().is_relative_to(root.resolve()) and sha(f)==h,'Reviewed export bytes differ')
    actual={f.relative_to(root).as_posix() for f in root.rglob('*') if f.is_file()}
    require(actual==set(expected_files)|{'g53-source-manifest.json',EXPORT},'Unreviewed file in source export')
    overlay=hashlib.sha256(json.dumps({'overrides':p['overrides'],'added_files':p['added_files']},sort_keys=True,separators=(',',':')).encode()).hexdigest()
    return {'contract':EXPORT_CONTRACT,'scope':'verified-source-export','baseline_commit':p['baseline_commit'],'base_archive_sha256':p['base_archive_sha256'],'base_manifest_sha256':p['base_manifest_sha256'],'reviewed_overlay_sha256':overlay,'provenance_sha256':expected}
def valid_export_lineage(p,files):
    return (type(p) is dict and set(p)=={'contract','scope','baseline_commit','base_archive_sha256','base_manifest_sha256','reviewed_overlay_sha256','provenance_sha256'} and p.get('contract')==EXPORT_CONTRACT and p.get('scope')=='verified-source-export'
        and isinstance(p.get('baseline_commit'),str) and re.fullmatch('[0-9a-f]{40}|[0-9a-f]{64}',p['baseline_commit']) is not None
        and all(digest(p.get(k)) for k in ('base_archive_sha256','base_manifest_sha256','reviewed_overlay_sha256','provenance_sha256')) and files.get(EXPORT)==p['provenance_sha256'])
