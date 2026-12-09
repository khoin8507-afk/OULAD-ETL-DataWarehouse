"""Deterministic processing identity; Git records provenance, never dataset identity."""
import ast
import importlib.metadata as metadata
import json
import os
import platform
import re
import subprocess
import sqlite3
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

from scripts.profile_oulad import SCHEMA, RELATIONS, checksum
from src.extract.oulad import fingerprint
from src.quality.metric_registry import CURRENT_CONTRACT
from src.transform.normalize import TYPES, NULLABLE
from src.quality.schema_contract import load_contract, validate_contract, SchemaError, SCHEMA_VERSION
from src.transform.key_registry import validate_reference,KeyRegistryError
from src.transform.linux_profile import strict_linux_dependencies,verify_source_export,valid_export_lineage,EXPORT

CONTRACT = 'oulad-silver-v4'
VERSION_CONTRACT = 'oulad-processing-v1'
LINEAGE_CONTRACT = 'oulad-silver-lineage-v1'
DEPENDENCY_ROOTS = ('duckdb','boto3','python-dotenv','great-expectations','pandas','packaging')
LEGACY_ASSETS = ('requirements.txt','config/silver_metric_registry.json','config/silver_dependencies.lock')
ASSETS = (*LEGACY_ASSETS,'config/silver_schema_contract.json')
IDENTITY_FIELDS = ('fingerprint_contract','code_sha256','schema_version','schema_definition',
                   'schema_sha256','domain_sha256','quality_contract_version','dependencies',
                   'runtime','imd_mapping','multiplicity')


class VersionError(ValueError):
    """Fixed messages only; never include configuration or raw Git output."""


def processing_files(root):
    root = Path(root)
    pending = ['scripts/run_silver.py','scripts/manage_key_registry.py']
    found = set()
    while pending:
        relative = pending.pop()
        if relative in found:
            continue
        path = root/relative
        if not path.is_file() or path.is_symlink():
            raise VersionError('Missing or linked processing dependency')
        found.add(relative)
        tree = ast.parse(path.read_text(encoding='utf-8-sig'))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    raise VersionError('Relative local imports require explicit dependency resolution')
                modules = [node.module or '']
                if node.module:
                    modules += [node.module+'.'+a.name for a in node.names]
            else:
                continue
            for module in modules:
                if module.split('.')[0] not in ('src','scripts'):
                    continue
                parts = module.split('.')
                file = '/'.join(parts)+'.py'
                package = '/'.join(parts)+'/__init__.py'
                if (root/file).is_file():
                    pending.append(file)
                elif (root/package).is_file():
                    pending.append(package)
                elif isinstance(node, ast.Import) or module == node.module:
                    if not (root/('/'.join(parts))).is_dir():
                        raise VersionError('Unresolved local processing import')
                for index in range(1,len(parts)):
                    init = '/'.join(parts[:index])+'/__init__.py'
                    if (root/init).is_file():
                        pending.append(init)
    for relative in ASSETS:
        if not (root/relative).is_file() or (root/relative).is_symlink():
            raise VersionError('Missing or linked processing configuration')
    extra={EXPORT} if (root/EXPORT).is_file() else set()
    if extra and (root/EXPORT).is_symlink():raise VersionError('Linked source-export provenance')
    return sorted(found | set(ASSETS) | extra)


def dependency_versions():
    versions, pending = {}, list(DEPENDENCY_ROOTS)
    while pending:
        name = canonicalize_name(pending.pop())
        if name in versions:
            continue
        versions[name] = metadata.version(name)
        for text in metadata.requires(name) or []:
            requirement = Requirement(text)
            if requirement.marker is None or requirement.marker.evaluate({'extra':''}):
                pending.append(requirement.name)
    return dict(sorted(versions.items()))


def locked_dependencies(root):
    text = (Path(root)/'config/silver_dependencies.lock').read_text(encoding='utf-8')
    locked = {}
    for line in text.splitlines():
        if not line or line.startswith('#'):
            continue
        if not re.fullmatch(r'[A-Za-z0-9_.-]+==[A-Za-z0-9_.+!-]+',line):
            raise VersionError('Dependency lock must contain exact public package versions only')
        name,version = line.split('==')
        name = canonicalize_name(name)
        if name in locked:
            raise VersionError('Duplicate dependency lock entry')
        locked[name] = version
    actual = dependency_versions()
    if platform.system()=='Linux':
        try:actual=strict_linux_dependencies(root,locked,actual)
        except ValueError:raise VersionError('Installed processing dependencies do not match the explicit Linux lock profile') from None
    elif locked != actual:
        raise VersionError('Installed processing dependencies do not match the versioned lock')
    for line in (Path(root)/'requirements.txt').read_text(encoding='utf-8-sig').splitlines():
        if not line or line.startswith('#'):
            continue
        if not re.fullmatch(r'[A-Za-z0-9_.-]+==[A-Za-z0-9_.+!-]+',line):
            raise VersionError('Direct requirements must use exact package versions')
        name,version = line.split('==')
        if actual.get(canonicalize_name(name)) != version:
            raise VersionError('Direct requirements and dependency lock disagree')
    return actual


def schema_definition(root):
    return load_contract(Path(root)/'config/silver_schema_contract.json')


def code_version(spec):
    try:
        return fingerprint({k:spec[k] for k in IDENTITY_FIELDS})
    except (KeyError,TypeError):
        raise VersionError('Processing identity is incomplete') from None


def build_processing(root, bronze_pointer, config, key_version, binding,key_registry_reference=None):
    try:validate_reference(key_registry_reference,key_version,binding)
    except KeyRegistryError:raise VersionError('Verified key registry reference is required') from None
    root = Path(root)
    domains = json.loads((root/'config/silver_metric_registry.json').read_text(encoding='utf-8'))['source_domains']
    schema = schema_definition(root)
    deps = locked_dependencies(root)
    spec = {'contract':CONTRACT,'fingerprint_contract':VERSION_CONTRACT,
            'duckdb':deps['duckdb'],'key_version':key_version,'key_binding':binding,
            'key_registry_reference':dict(key_registry_reference),
            'input_manifest_sha256':bronze_pointer['manifest_sha256'],
            'input_dataset_version':bronze_pointer['dataset_version'],
            'silver_prefix':config.prefixes['silver'],'quality_contract_version':CURRENT_CONTRACT,
            'schema_version':SCHEMA_VERSION,'schema_definition':schema,'schema_sha256':fingerprint(schema),
            'schema_contract_sha256':checksum(root/'config/silver_schema_contract.json'),
            'domain_sha256':fingerprint(domains),'imd_mapping':{'10-20':'10-20%'},'multiplicity':'preserve',
            'code_sha256':{n:checksum(root/n) for n in processing_files(root)},
            'dependencies':deps,'runtime':{'python':platform.python_version(),
                'implementation':platform.python_implementation(),'system':platform.system(),'machine':platform.machine(),
                'sqlite':sqlite3.sqlite_version}}
    spec['code_version'] = code_version(spec)
    return spec,domains


def git_provenance(root):
    root = Path(root).resolve()
    if not (root/'.git').exists() and (root/EXPORT).exists():
        if platform.system()!='Linux':raise VersionError('Source-export profile is restricted to Linux')
        try:return verify_source_export(root,os.environ.get('OULAD_SOURCE_PROVENANCE_SHA256',''))
        except (ValueError,OSError):raise VersionError('Verified source-export provenance is unavailable') from None
    env = {**os.environ,'GIT_OPTIONAL_LOCKS':'0'}
    def git(*args):
        result = subprocess.run(['git','--no-optional-locks','-c','core.fsmonitor=false','-C',str(root),*args],
                                env=env,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=20)
        if result.returncode:
            raise VersionError('Git provenance is unavailable')
        return result.stdout
    try:
        if Path(git('rev-parse','--show-toplevel').decode().strip()).resolve() != root:
            raise VersionError('Git provenance must belong to this repository')
        commit = git('rev-parse','--verify','HEAD').decode('ascii').strip()
        dirty = bool(git('status','--porcelain=v1','-z','--untracked-files=all'))
    except (OSError,UnicodeError,subprocess.TimeoutExpired):
        raise VersionError('Git provenance is unavailable') from None
    if not re.fullmatch(r'(?:[0-9a-f]{40}|[0-9a-f]{64})',commit):
        raise VersionError('Invalid Git commit identity')
    return {'commit':commit,'working_tree':'dirty' if dirty else 'clean',
            'scope':'repository-including-untracked'}


def make_lineage(spec, bronze_pointer, git):
    result = {'contract':LINEAGE_CONTRACT,'bronze':dict(bronze_pointer),
            'processing_code_version':spec['code_version'],'quality_contract_version':spec['quality_contract_version'],
            'schema_version':spec['schema_version'],'hmac_key_version':spec['key_version'],
            'hmac_key_binding':spec['key_binding'],'dependencies':dict(spec['dependencies']),'git':git}
    if spec['contract'] in ('oulad-silver-v3',CONTRACT):
        result['schema_contract_sha256'] = spec['schema_contract_sha256']
    if spec['contract']==CONTRACT:
        result['key_registry']=dict(spec['key_registry_reference'])
    return result


def validate_lineage(manifest):
    spec = manifest['processing']
    # Preserve historical metadata as written; new requirements apply only to v2 producers.
    if spec['contract'] == 'oulad-silver-v1':
        old_fields = {'contract','duckdb','key_version','key_binding','input_manifest_sha256',
                      'silver_prefix','code_sha256','domain_sha256','imd_mapping','multiplicity'}
        old_files = {'src/transform/normalize.py','src/transform/pseudonymize.py',
                     'src/transform/silver.py','src/quality/silver.py'}
        m3_files = old_files | {'src/quality/metric_registry.py','config/silver_metric_registry.json'}
        files = spec.get('code_sha256')
        if (set(spec) not in (old_fields,old_fields | {'quality_contract_version'})
                or type(files) is not dict or set(files) not in (old_files,m3_files)
                or any(type(h) is not str or not re.fullmatch('[0-9a-f]{64}',h) for h in files.values())
                or 'lineage' in manifest):
            raise VersionError('New processing identity cannot downgrade to a historical contract')
        return
    try:
        lineage = manifest['lineage']
        lifecycle=spec['contract']==CONTRACT
        current = spec['contract'] in ('oulad-silver-v3',CONTRACT)
        if (spec['contract'] not in ('oulad-silver-v2','oulad-silver-v3',CONTRACT) or spec['fingerprint_contract'] != VERSION_CONTRACT
                or spec['code_version'] != code_version(spec)
                or spec['schema_version'] != (SCHEMA_VERSION if current else 'oulad-silver-schema-v1')
                or spec['schema_sha256'] != fingerprint(spec['schema_definition'])
                or spec['quality_contract_version'] != CURRENT_CONTRACT
                or spec['duckdb'] != spec['dependencies']['duckdb']
                or spec['input_dataset_version'] != manifest['input']['dataset_version']):
            raise VersionError('Processing lineage identity mismatch')
        files = spec['code_sha256']
        required = set(ASSETS if current else LEGACY_ASSETS) | {'scripts/profile_oulad.py','scripts/run_silver.py',
            'src/extract/bronze.py','src/extract/oulad.py','src/load/storage.py',
            'src/quality/silver.py','src/quality/metric_registry.py','src/transform/silver.py',
            'src/transform/versioning.py','src/transform/normalize.py','src/transform/pseudonymize.py'}
        if lifecycle:
            required.add('src/transform/key_registry.py')
            required.add('scripts/manage_key_registry.py')
            try:validate_reference(spec['key_registry_reference'],spec['key_version'],spec['key_binding'])
            except KeyRegistryError:raise VersionError('Invalid immutable key registry reference') from None
        elif 'key_registry_reference' in spec or 'src/transform/key_registry.py' in files:
            raise VersionError('Key registry lineage cannot downgrade to a historical producer')
        if current:
            required.add('src/quality/schema_contract.py')
            try:
                validate_contract(spec['schema_definition'])
            except SchemaError:
                raise VersionError('Invalid independent schema definition') from None
            if spec['schema_contract_sha256'] != files['config/silver_schema_contract.json']:
                raise VersionError('Schema contract fingerprint mismatch')
        elif ('schema_contract_sha256' in spec or 'config/silver_schema_contract.json' in files
                or 'src/quality/schema_contract.py' in files):
            raise VersionError('Independent schema contract cannot downgrade to legacy producer metadata')
        if (type(files) is not dict or not required.issubset(files)
                or any(type(n) is not str or not re.fullmatch(r'(?:src|scripts|config)/[A-Za-z0-9_./-]+|requirements[.]txt',n)
                       or '..' in n.split('/') or type(h) is not str or not re.fullmatch('[0-9a-f]{64}',h)
                       for n,h in files.items())
                or type(spec['dependencies']) is not dict or not set(DEPENDENCY_ROOTS).issubset(spec['dependencies'])
                or any(type(k) is not str or not re.fullmatch('[a-z0-9][a-z0-9-]*',k)
                       or type(v) is not str or not re.fullmatch('[A-Za-z0-9_.+!-]+',v)
                       for k,v in spec['dependencies'].items())
                or set(spec['runtime']) != ({'python','implementation','system','machine','sqlite'} if lifecycle else {'python','implementation','system','machine'})
                or any(type(v) is not str or not v for v in spec['runtime'].values())):
            raise VersionError('Processing dependency lineage is incomplete')
        git = lineage['git']
        legacy_git=(type(git) is dict and set(git)=={'commit','working_tree','scope'}
            and type(git['commit']) is str and re.fullmatch(r'(?:[0-9a-f]{40}|[0-9a-f]{64})',git['commit'])
            and git['working_tree'] in ('clean','dirty') and git['scope']=='repository-including-untracked')
        export_git=(spec['runtime'].get('system')=='Linux' and valid_export_lineage(git,files))
        if (not legacy_git and not export_git) or lineage != make_lineage(spec,manifest['input'],git):
            raise VersionError('Manifest lineage does not match its processing identity')
    except (KeyError,TypeError,AttributeError):
        raise VersionError('Required lineage fields are missing or invalid') from None
