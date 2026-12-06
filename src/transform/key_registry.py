"""Append-only key-version history. No key plaintext, auto-bootstrap or silent repair."""
import hashlib
import hmac
import json
import os
import re
import sqlite3
from datetime import datetime,timezone
from contextlib import closing
from pathlib import Path
from uuid import uuid4
from types import MappingProxyType

from src.transform.pseudonymize import validate_key_version,key_binding

REGISTRY_CONTRACT='oulad-key-registry-v1'
ZERO='0'*64
SCHEMA=(
 'CREATE TABLE registry_meta (id INTEGER PRIMARY KEY CHECK(id=1), registry_id TEXT NOT NULL, contract TEXT NOT NULL)',
 'CREATE TABLE events (seq INTEGER PRIMARY KEY, payload TEXT NOT NULL, previous_sha256 TEXT NOT NULL, event_sha256 TEXT NOT NULL)',
 "CREATE TRIGGER no_event_update BEFORE UPDATE ON events BEGIN SELECT RAISE(ABORT,'append only'); END",
 "CREATE TRIGGER no_event_delete BEFORE DELETE ON events BEGIN SELECT RAISE(ABORT,'append only'); END",
 "CREATE TRIGGER no_meta_update BEFORE UPDATE ON registry_meta BEGIN SELECT RAISE(ABORT,'immutable identity'); END",
 "CREATE TRIGGER no_meta_delete BEFORE DELETE ON registry_meta BEGIN SELECT RAISE(ABORT,'immutable identity'); END",
)


class KeyRegistryError(ValueError):
    """Fixed messages: never echo keys, bindings or input record values."""


def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')


def digest(value):return hashlib.sha256(canonical(value)).hexdigest()
def file_hash(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def is_digest(value):return type(value) is str and re.fullmatch('[0-9a-f]{64}',value) is not None
def checkpoint_path(path):return Path(path).with_suffix('.checkpoint.json')
def default_registry_path():return Path(os.environ.get('HMAC_KEY_REGISTRY_FILE') or Path.home()/'OULAD-Key-Registry'/'key-registry.sqlite3')


def read_json(path):
    def pairs(items):
        result={}
        for k,v in items:
            if k in result:raise KeyRegistryError('Duplicate registry metadata field')
            result[k]=v
        return result
    try:return json.loads(Path(path).read_text(encoding='utf-8-sig'),object_pairs_hook=pairs)
    except (OSError,ValueError,TypeError):raise KeyRegistryError('Registry metadata is missing or invalid') from None


def write_json(path,value,exclusive=False):
    data=canonical(value)
    if exclusive:
        with Path(path).open('xb') as stream:stream.write(data);stream.flush();os.fsync(stream.fileno())
    else:
        pending=Path(str(path)+'.pending-'+uuid4().hex)
        with pending.open('xb') as stream:stream.write(data);stream.flush();os.fsync(stream.fileno())
        os.replace(pending,path)


def validate_backup(proof,version,binding):
    if (type(proof) is not dict or set(proof)!={'key_version','key_binding','backup_sha256','receipt_sha256','verification_sha256','restore_verified'}
            or proof['key_version']!=version or proof['key_binding']!=binding or proof['restore_verified'] is not True
            or not all(is_digest(proof[k]) for k in ('key_binding','backup_sha256','receipt_sha256','verification_sha256'))):
        raise KeyRegistryError('Verified backup evidence is required for the exact key version and binding')


def backup_evidence(backup,receipt,verification,trusted_verification_sha256,version,binding):
    if not is_digest(trusted_verification_sha256) or file_hash(verification)!=trusted_verification_sha256:
        raise KeyRegistryError('Restore verification report does not match its trusted hash')
    r,v=read_json(receipt),read_json(verification)
    required=('fingerprint_match','key_binding_match','hmac_pseudonyms_match','isolated_process')
    if (r.get('format')!='oulad-key-reference-v1' or r.get('key_version')!=version or r.get('key_binding')!=binding or r.get('backup_sha256')!=file_hash(backup)
            or v.get('status')!='PASS' or v.get('key_version')!=version or v.get('synthetic_id_cases')!=6
            or v.get('plaintext_written_to_disk') is not False or not all(v.get(k) is True for k in required)):
        raise KeyRegistryError('Backup or restore evidence is inconsistent')
    proof={'key_version':version,'key_binding':binding,'backup_sha256':file_hash(backup),
           'receipt_sha256':file_hash(receipt),'verification_sha256':trusted_verification_sha256,'restore_verified':True}
    validate_backup(proof,version,binding)
    return proof


def validate_reference(ref,version,binding):
    if (type(ref) is not dict or set(ref)!={'contract','registry_id','key_version','key_binding','registration_event_sha256'}
            or ref['contract']!=REGISTRY_CONTRACT or type(ref['registry_id']) is not str
            or not re.fullmatch('[0-9a-f]{32}',ref['registry_id']) or ref['key_version']!=version
            or ref['key_binding']!=binding or not is_digest(binding) or not is_digest(ref['registration_event_sha256'])):
        raise KeyRegistryError('Invalid key registry lineage reference')


def replay(events):
    keys={};previous=ZERO
    for index,(seq,text,prior,sha) in enumerate(events,1):
        try:p=json.loads(text)
        except (ValueError,TypeError):raise KeyRegistryError('Invalid registry event') from None
        if (seq!=index or prior!=previous or canonical(p).decode('utf-8')!=text
                or sha!=digest({'seq':seq,'payload':p,'previous_sha256':prior})
                or type(p) is not dict or not isinstance(p.get('operator'),str) or not p['operator']
                or not isinstance(p.get('created_utc'),str)):
            raise KeyRegistryError('Registry event chain is inconsistent')
        try:
            datetime.fromisoformat(p['created_utc'])
            if index==1 and p['operation']=='BOOTSTRAP':
                if set(p)!={'operation','keys','operator','created_utc'} or type(p['keys']) is not list or not p['keys']:
                    raise KeyRegistryError('Invalid registry bootstrap event')
                for row in p['keys']:
                    version=row['key_version'];validate_key_version(version)
                    if (set(row)!={'key_version','key_binding','status','backup','historical_manifests'} or version in keys
                            or not is_digest(row['key_binding']) or row['status'] not in ('ACTIVE','RETIRED')
                            or type(row['historical_manifests']) is not list):raise KeyRegistryError('Invalid imported key history')
                    for m in row['historical_manifests']:
                        if (set(m)!={'manifest_key','manifest_sha256','dataset_version','key_version','key_binding'}
                                or m['key_version']!=version or m['key_binding']!=row['key_binding']
                                or not is_digest(m['manifest_sha256']) or not is_digest(m['dataset_version'])
                                or m['manifest_key']!=f'manifests/dataset_version={m["dataset_version"]}/silver.json'):
                            raise KeyRegistryError('Historical manifest binding is inconsistent')
                    if row['status']=='ACTIVE':validate_backup(row['backup'],version,row['key_binding'])
                    keys[version]={**row,'registration_event_sha256':sha}
            elif index>1 and p['operation']=='ROTATE':
                if set(p)!={'operation','from_version','key_version','key_binding','backup','operator','created_utc'}:
                    raise KeyRegistryError('Invalid rotation event')
                version=p['key_version'];validate_key_version(version)
                if (version in keys or p['from_version'] not in keys or keys[p['from_version']]['status']!='ACTIVE'
                        or not is_digest(p['key_binding']) or any(k['key_binding']==p['key_binding'] for k in keys.values())):
                    raise KeyRegistryError('Rotation cannot reuse a key version or historical key binding')
                validate_backup(p['backup'],version,p['key_binding'])
                keys[p['from_version']]['status']='RETIRED'
                keys[version]={'key_version':version,'key_binding':p['key_binding'],'status':'ACTIVE',
                               'backup':p['backup'],'historical_manifests':[],'registration_event_sha256':sha}
            else:raise KeyRegistryError('Unsupported registry transition')
        except (KeyError,TypeError,ValueError):raise KeyRegistryError('Registry lifecycle metadata is invalid') from None
        if sum(k['status']=='ACTIVE' for k in keys.values())!=1:raise KeyRegistryError('Registry must contain exactly one active key version')
        previous=sha
    if not events:raise KeyRegistryError('Registry history is empty')
    return keys,previous


class KeyRegistry:
    def __init__(self,path):
        self.path=Path(path).resolve();self.anchor_path=checkpoint_path(self.path)
        if not self.path.is_file() or not self.anchor_path.is_file() or self.path.is_symlink() or self.anchor_path.is_symlink():
            raise KeyRegistryError('Key registry or checkpoint is missing; explicit recovery is required')
        try:
            self.file_sha256=file_hash(self.path);self.anchor_sha256=file_hash(self.anchor_path)
            self.checkpoint=read_json(self.anchor_path)
            with closing(sqlite3.connect(self.path.as_uri()+'?mode=ro',uri=True)) as db:
                if db.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:raise KeyRegistryError('Registry SQLite integrity check failed')
                sql=[r[0] for r in db.execute("SELECT sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY name")]
                normalize=lambda s:re.sub(r'\s+',' ',s).strip().rstrip(';')
                if sorted(map(normalize,sql))!=sorted(map(normalize,SCHEMA)):raise KeyRegistryError('Registry schema or append-only controls differ')
                header=db.execute('SELECT id,registry_id,contract FROM registry_meta').fetchall()
                events=db.execute('SELECT seq,payload,previous_sha256,event_sha256 FROM events ORDER BY seq').fetchall()
            if len(header)!=1 or header[0][0]!=1 or header[0][2]!=REGISTRY_CONTRACT or not re.fullmatch('[0-9a-f]{32}',header[0][1]):
                raise KeyRegistryError('Registry identity is invalid')
            self.registry_id=header[0][1];keys,self.head=replay(events);self.sequence=len(events)
            self.keys=MappingProxyType({version:MappingProxyType(row) for version,row in keys.items()})
            expected={'contract':REGISTRY_CONTRACT,'registry_id':self.registry_id,'sequence':self.sequence,
                      'event_head_sha256':self.head,'database_sha256':self.file_sha256}
            if canonical(self.checkpoint)!=canonical(expected):raise KeyRegistryError('Registry checkpoint mismatch; no automatic reset is allowed')
            self.assert_unchanged()
        except (sqlite3.Error,OSError,TypeError,ValueError):raise KeyRegistryError('Key registry cannot be verified') from None

    def assert_unchanged(self):
        try:matches=file_hash(self.path)==self.file_sha256 and file_hash(self.anchor_path)==self.anchor_sha256
        except OSError:matches=False
        if not matches:raise KeyRegistryError('Key registry changed during validation; restart under the accepted checkpoint')

    def reference(self,version,binding,*,active=False):
        validate_key_version(version);self.assert_unchanged()
        row=self.keys.get(version)
        if row is None or not is_digest(binding) or not hmac.compare_digest(row['key_binding'],binding):
            raise KeyRegistryError('Key version is not registered with this immutable binding')
        if active and row['status']!='ACTIVE':raise KeyRegistryError('Retired key versions are verification-only')
        return {'contract':REGISTRY_CONTRACT,'registry_id':self.registry_id,'key_version':version,
                'key_binding':binding,'registration_event_sha256':row['registration_event_sha256']}

    def snapshot_reference(self,version):
        if version not in self.keys:raise KeyRegistryError('Snapshot key version is absent from historical registry')
        return self.reference(version,self.keys[version]['key_binding'])

    def trusted_checkpoint(self):
        return {k:self.checkpoint[k] for k in ('contract','registry_id','sequence','event_head_sha256')}


def initialize_registry(path,rows,*,operator,registry_id=None,created_utc=None):
    """Explicit first-time operation only; never called by pipeline readers."""
    path=Path(path);anchor=checkpoint_path(path)
    if path.exists() or anchor.exists():raise KeyRegistryError('Refusing to overwrite or reinitialize registry history')
    registry_id=registry_id or uuid4().hex
    if not re.fullmatch('[0-9a-f]{32}',registry_id):raise KeyRegistryError('Invalid registry identity')
    payload={'operation':'BOOTSTRAP','keys':rows,'operator':operator,
             'created_utc':created_utc or datetime.now(timezone.utc).isoformat()}
    sha=digest({'seq':1,'payload':payload,'previous_sha256':ZERO})
    replay([(1,canonical(payload).decode(),ZERO,sha)])
    with path.open('xb'):pass
    try:
        with closing(sqlite3.connect(path,isolation_level=None)) as db:
            db.execute('PRAGMA journal_mode=DELETE');db.execute('PRAGMA synchronous=FULL');db.execute('BEGIN IMMEDIATE')
            for sql in SCHEMA:db.execute(sql)
            db.execute('INSERT INTO registry_meta VALUES(1,?,?)',(registry_id,REGISTRY_CONTRACT))
            db.execute('INSERT INTO events VALUES(1,?,?,?)',(canonical(payload).decode(),ZERO,sha));db.execute('COMMIT')
        write_json(anchor,{'contract':REGISTRY_CONTRACT,'registry_id':registry_id,'sequence':1,
                           'event_head_sha256':sha,'database_sha256':file_hash(path)},exclusive=True)
        return KeyRegistry(path)
    except Exception:
        # Retain incomplete artifacts for controlled recovery; never erase history and retry.
        raise


def rotate_registry(path,from_version,to_version,new_secret,proof,*,operator):
    old=KeyRegistry(path);binding=key_binding(new_secret);old.reference(from_version,old.keys.get(from_version,{}).get('key_binding'),active=True)
    payload={'operation':'ROTATE','from_version':from_version,'key_version':to_version,'key_binding':binding,
             'backup':proof,'operator':operator,'created_utc':datetime.now(timezone.utc).isoformat()}
    seq=old.sequence+1;sha=digest({'seq':seq,'payload':payload,'previous_sha256':old.head})
    with closing(sqlite3.connect(old.path,isolation_level=None)) as db:
        db.execute('PRAGMA synchronous=FULL');db.execute('BEGIN IMMEDIATE');old.assert_unchanged()
        events=db.execute('SELECT seq,payload,previous_sha256,event_sha256 FROM events ORDER BY seq').fetchall()
        replay(events+[(seq,canonical(payload).decode(),old.head,sha)])
        db.execute('INSERT INTO events VALUES(?,?,?,?)',(seq,canonical(payload).decode(),old.head,sha));db.execute('COMMIT')
    write_json(old.anchor_path,{'contract':REGISTRY_CONTRACT,'registry_id':old.registry_id,'sequence':seq,
                               'event_head_sha256':sha,'database_sha256':file_hash(old.path)})
    return KeyRegistry(old.path)


def backup_registry(path,destination):
    live=KeyRegistry(path);destination=Path(destination)
    anchor=checkpoint_path(destination);receipt=destination.with_suffix('.receipt.json')
    if any(p.exists() for p in (destination,anchor,receipt)):raise KeyRegistryError('Registry backup destination must be new')
    with destination.open('xb'):pass
    with closing(sqlite3.connect(live.path.as_uri()+'?mode=ro',uri=True)) as source,closing(sqlite3.connect(destination)) as target:
        source.backup(target)
    live.assert_unchanged()
    write_json(anchor,{**live.trusted_checkpoint(),'database_sha256':file_hash(destination)},exclusive=True)
    recovered=KeyRegistry(destination)
    if recovered.trusted_checkpoint()!=live.trusted_checkpoint():raise KeyRegistryError('Registry backup history differs')
    write_json(receipt,{'contract':REGISTRY_CONTRACT,'checkpoint':live.trusted_checkpoint(),
                        'database_sha256':file_hash(destination),'checkpoint_sha256':file_hash(anchor)},exclusive=True)
    return receipt


def restore_registry(backup,destination,trusted_checkpoint):
    backup=Path(backup);destination=Path(destination);receipt=read_json(backup.with_suffix('.receipt.json'))
    if (receipt.get('checkpoint')!=trusted_checkpoint or receipt.get('database_sha256')!=file_hash(backup)
            or receipt.get('checkpoint_sha256')!=file_hash(checkpoint_path(backup))):
        raise KeyRegistryError('Backup is corrupt or older than the trusted registry checkpoint')
    candidate=KeyRegistry(backup)
    if candidate.trusted_checkpoint()!=trusted_checkpoint:raise KeyRegistryError('Registry restore checkpoint is not trusted')
    if destination.exists() or checkpoint_path(destination).exists():raise KeyRegistryError('Registry restore must not overwrite a live or existing target')
    with destination.open('xb') as stream:stream.write(backup.read_bytes());stream.flush();os.fsync(stream.fileno())
    write_json(checkpoint_path(destination),{**trusted_checkpoint,'database_sha256':file_hash(destination)},exclusive=True)
    return KeyRegistry(destination)
