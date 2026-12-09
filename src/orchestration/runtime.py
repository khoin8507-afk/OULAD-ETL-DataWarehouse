"""Private local state for Prefect. Cloud receives hashes/status, never credentials."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from uuid import uuid4
from src.orchestration.candidate_source import decode
from src.orchestration.pipeline_control import TransientStageError, pipeline_capacity
from src.orchestration.resources import GIB, executable_path
from src.orchestration.supervision import StageFailure, supervise


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1024**2), b''): h.update(chunk)
    return h.hexdigest()


def new_private_dir(path):
    path = Path(path)
    if path.exists() or path.is_symlink(): raise ValueError('New own directory required')
    if os.name == 'nt':
        script = ("$ErrorActionPreference='Stop';$p='" + str(path.parent).replace("'", "''") + "';$t='" + str(path).replace("'", "''") + "';"
            "$sid=[Security.Principal.WindowsIdentity]::GetCurrent().User;$a=[IO.Directory]::GetAccessControl($p);"
            "$r=@($a.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier]));"
            "if($a.GetOwner([Security.Principal.SecurityIdentifier]) -ne $sid -or !$r.Count -or @($r|Where-Object {$_.IdentityReference -ne $sid -or $_.AccessControlType -ne 'Allow'}).Count){throw 'Private parent required'};"
            "$n=[Security.AccessControl.DirectorySecurity]::new();$n.SetOwner($sid);$n.SetGroup($a.GetGroup([Security.Principal.SecurityIdentifier]));$n.SetAccessRuleProtection($true,$false);"
            "$n.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new($sid,[Security.AccessControl.FileSystemRights]::FullControl,[Security.AccessControl.InheritanceFlags]'ContainerInherit,ObjectInherit',[Security.AccessControl.PropagationFlags]::None,[Security.AccessControl.AccessControlType]::Allow));"
            "[IO.Directory]::CreateDirectory($t,$n)>$null")
        r = subprocess.run(['powershell.exe', '-NoProfile', '-EncodedCommand', base64.b64encode(script.encode('utf-16le')).decode()], capture_output=True)
        if r.returncode: raise ValueError('Private directory creation failed; existing ACL unchanged')
    else:
        if path.parent.stat().st_uid != os.getuid() or path.parent.stat().st_mode & 0o077:
            raise ValueError('Private parent required')
        path.mkdir(mode=0o700)
    return path


def load_runtime():
    from src.load.private_config import assert_private_file
    path = Path(os.environ.get('OULAD_ORCHESTRATION_CONFIG', ''))
    expected = os.environ.get('OULAD_ORCHESTRATION_CONFIG_SHA256', '')
    assert_private_file(path)
    if not re.fullmatch('[0-9a-f]{64}', expected) or sha(path) != expected:
        raise ValueError('Private orchestration config checksum differs')
    config = decode(path.read_bytes())
    if config.get('contract') != 'oulad-g5-runtime-v1': raise ValueError('Unsupported orchestration config')
    if path.resolve().is_relative_to(Path(config['repository']).resolve()):
        raise ValueError('Private orchestration config must be outside repository')
    for name, expected_hash in config.get('source_hashes', {}).items():
        p = Path(config['repository']) / name
        if p.is_symlink() or sha(p) != expected_hash:
            raise ValueError('Orchestration source identity changed')
    if not config.get('source_hashes'): raise ValueError('Orchestration source identity missing')
    from src.orchestration.dependencies import verify_dependencies
    verify_dependencies(Path(config['repository']))
    return path, expected, config


def validate_run(mode, key):
    if mode not in ('verify-reuse', 'isolated-build') or not re.fullmatch('[0-9a-f]{32}', str(key)):
        raise ValueError('Invalid orchestration parameters')


def run_stage(stage, key, mode, prior):
    validate_run(mode, key)
    if stage not in ('bronze', 'silver', 'gold'): raise ValueError('Invalid stage')
    path, config_sha, config = load_runtime()
    silver_cap = config.get('silver_directory_cap_bytes')
    if mode == 'isolated-build' and (type(silver_cap) is not int or silver_cap < 4 * GIB):
        raise StageFailure('Full build requires an explicit target Silver resource profile; legacy 2 GiB was exceeded')
    if mode == 'verify-reuse' and not config.get('accepted_gold'):
        raise ValueError('Reuse requires an approved local Gold acceptance')
    root = Path(config['work_root']) / key
    if not root.exists(): new_private_dir(root)
    if root.is_symlink() or not root.resolve().is_relative_to(Path(config['work_root']).resolve()):
        raise ValueError('Run workspace escaped private root')
    journal = root / (stage + '-complete.json')
    was_complete = journal.exists()
    parent = None
    if stage != 'bronze':
        parent = root / (('bronze' if stage == 'silver' else 'silver') + '-complete.json')
        if not prior or prior.get('sha256') != sha(parent): raise ValueError('Pinned parent receipt differs')
    # Completed receipts are immutable. Always verify the artifact again before
    # declaring resume/reuse; a local journal alone never permits skipping a gate.
    work = new_private_dir(root / (stage + '-attempt-' + uuid4().hex))
    output = work / 'receipt.json'
    python = executable_path(config['gold_venv'] if stage == 'gold' else config['silver_venv'], 'python')
    command = [python, '-B', '-m', 'scripts.orchestration_stage', '--config', str(path),
               '--config-sha256', config_sha, '--stage', stage, '--mode', mode, '--run-key', key,
               '--workspace', str(work), '--output', str(output)]
    if parent: command += ['--prior', str(parent), '--prior-sha256', sha(parent)]
    if journal.exists():
        # Verification uses the completed receipt; never launch another build.
        command += ['--verify-receipt', str(journal), '--verify-receipt-sha256', sha(journal)]
    free = shutil.disk_usage(root).free
    if mode == 'isolated-build' and not journal.exists():
        if stage == 'bronze' and not pipeline_capacity(free, config['gold_retained_bytes'], silver_cap_bytes=silver_cap, bronze_cap_bytes=config.get('bronze_directory_cap_bytes',4*GIB), gold_cap_bytes=config.get('gold_directory_cap_bytes',16*GIB))['full_build_allowed']:
            raise StageFailure('Whole pipeline disk budget insufficient')
        if stage == 'gold':
            from src.orchestration.resources import capacity_plan
            if not capacity_plan(free, config['gold_retained_bytes'])['full_build_allowed']:
                raise StageFailure('Gold projected disk budget insufficient')
    caps = {'bronze': config.get('bronze_directory_cap_bytes',4*GIB) if mode == 'isolated-build' else 64*1024**2, 'silver': silver_cap if mode == 'isolated-build' else 2 * GIB, 'gold': config.get('gold_directory_cap_bytes',16*GIB)}
    # Count all attempts, including failed ones, without removing them.
    stage_size = sum(p.stat().st_size for p in root.glob(stage + '-attempt-*/**/*') if p.is_file())
    remaining = caps[stage] - stage_size
    if remaining <= 0: raise StageFailure('Retained attempts exhausted stage disk budget')
    env = {k: v for k, v in os.environ.items() if not k.startswith(('PREFECT_', 'AWS_', 'S3_', 'MINIO_', 'HMAC_')) and k != 'PYTHONPATH'}
    env.update(PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1', DBT_SEND_ANONYMOUS_USAGE_STATS='false')
    try:
        measured = supervise(command, work, timeout={'bronze': 900, 'silver': 1800, 'gold': 3600}[stage],
                             budget_bytes=remaining, cwd=config['repository'], env=env)
    except StageFailure as error:
        if getattr(error, 'returncode', None) == 75:
            raise TransientStageError('Temporary stage transport failure') from None
        raise
    with (work / 'supervision.json').open('x', encoding='utf-8') as f:
        json.dump(measured, f, indent=2)
    result = decode(output.read_bytes())
    if (result.get('status') != 'PASS' or result.get('stage') != stage or result.get('run_key') != key
            or result.get('mode') != mode or result.get('config_sha256') != config_sha):
        raise ValueError('Invalid stage receipt')
    if journal.exists():
        if result != decode(journal.read_bytes()): raise ValueError('Verified resume receipt changed')
    else:
        with journal.open('xb') as f:
            f.write(output.read_bytes()); f.flush(); os.fsync(f.fileno())
    return {'stage': stage, 'sha256': sha(journal), 'reused_receipt': was_complete,
            'elapsed_seconds': measured['elapsed_seconds'],
            'peak_directory_bytes_sampled': measured['peak_directory_bytes_sampled'],
            'minimum_volume_free_bytes_sampled': measured['minimum_volume_free_bytes_sampled']}
