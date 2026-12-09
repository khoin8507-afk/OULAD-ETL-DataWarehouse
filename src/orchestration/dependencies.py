"""Keep the proven Windows lock; accept only its explicit Linux platform delta."""
import importlib.metadata as metadata
import platform,re
from pathlib import Path
def entries(path):
    result={}
    for line in Path(path).read_text().splitlines():
        if not line or line.startswith('#'):continue
        if not re.fullmatch(r'[A-Za-z0-9_.-]+==[A-Za-z0-9_.+!-]+',line):raise ValueError('Unpinned dependency')
        name,version=line.split('==');name=re.sub('[-_.]+','-',name).lower()
        if name in result:raise ValueError('Duplicate dependency')
        result[name]=version
    if not result:raise ValueError('Empty dependency lock')
    return result
def verify_dependencies(root,system=None,version=metadata.version):
    system=system or platform.system();root=Path(root)
    expected=entries(root/'orchestration/requirements.lock')
    if system=='Linux':
        if expected.pop('pywin32',None)!='312':raise ValueError('Unknown Windows-only dependency delta')
        if entries(root/'orchestration/linux-locks/prefect.lock')!=expected:raise ValueError('Linux lock differs outside approved platform delta')
    elif system!='Windows':raise ValueError('Unverified runtime platform')
    for name,pinned in expected.items():
        if version(name)!=pinned:raise ValueError('Orchestration dependency version differs')
    return len(expected)
