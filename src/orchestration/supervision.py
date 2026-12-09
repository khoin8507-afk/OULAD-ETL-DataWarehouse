"""Bound local process trees, disk use and concurrency; never repair permissions."""
from contextlib import contextmanager
import ctypes
import os
from pathlib import Path
import shutil
import signal
import subprocess
import time
from uuid import uuid4
from src.orchestration.resources import GIB


class StageFailure(RuntimeError):
    """Fixed messages suitable for Cloud; child logs remain local/private."""


@contextmanager
def single_run(path):
    with Path(path).open('a+b') as f:
        if f.tell() == 0:
            f.write(b'0'); f.flush()
        f.seek(0)
        if os.name == 'nt':
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            f.seek(0)
            if os.name == 'nt':
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)


def directory_bytes(root):
    total = 0
    for p in Path(root).rglob('*'):
        if p.is_symlink():
            raise StageFailure('Linked stage output rejected')
        if p.is_file():
            try:
                total += p.stat().st_size
            except FileNotFoundError:
                pass  # A DuckDB spill file may disappear between directory/stat calls.
    return total


class WindowsJob:
    def __init__(self, process):
        from ctypes import wintypes as w
        class Basic(ctypes.Structure):
            _fields_ = [('ProcessTime', ctypes.c_int64), ('JobTime', ctypes.c_int64),
                        ('Flags', w.DWORD), ('Min', ctypes.c_size_t), ('Max', ctypes.c_size_t),
                        ('Active', w.DWORD), ('Affinity', ctypes.c_size_t),
                        ('Priority', w.DWORD), ('Scheduling', w.DWORD)]
        class IO(ctypes.Structure):
            _fields_ = [(n, ctypes.c_uint64) for n in ('ReadOps', 'WriteOps', 'OtherOps',
                                                      'ReadBytes', 'WriteBytes', 'OtherBytes')]
        class Extended(ctypes.Structure):
            _fields_ = [('Basic', Basic), ('IO', IO), ('ProcessMemory', ctypes.c_size_t),
                        ('JobMemory', ctypes.c_size_t), ('PeakProcess', ctypes.c_size_t),
                        ('PeakJob', ctypes.c_size_t)]
        self.api = ctypes.WinDLL('kernel32', use_last_error=True)
        self.api.CreateJobObjectW.argtypes = [ctypes.c_void_p, w.LPCWSTR]
        self.api.CreateJobObjectW.restype = w.HANDLE
        self.api.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
        self.api.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
        self.api.CloseHandle.argtypes = [w.HANDLE]
        self.api.TerminateJobObject.argtypes = [w.HANDLE, w.UINT]
        self.api.QueryInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD, ctypes.c_void_p]
        self.handle = self.api.CreateJobObjectW(None, None)
        limits = Extended(); limits.Basic.Flags = 0x2000  # KILL_ON_JOB_CLOSE
        if (not self.handle or not self.api.SetInformationJobObject(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits))
                or not self.api.AssignProcessToJobObject(self.handle, int(process._handle))):
            self.close()
            raise StageFailure('Process containment unavailable')

    def close(self):
        if self.handle:
            try:
                self.api.TerminateJobObject(self.handle, 1)
                # Closing a job triggers asynchronous termination. Wait until no
                # descendants retain DB/log handles before releasing the run lock.
                deadline = time.monotonic() + 5
                while True:
                    accounting = ctypes.create_string_buffer(48)
                    if not self.api.QueryInformationJobObject(self.handle, 1, accounting, 48, None):
                        raise StageFailure('Process cleanup verification failed')
                    if int.from_bytes(accounting.raw[40:44], 'little') == 0:
                        break
                    if time.monotonic() >= deadline:
                        raise StageFailure('Process cleanup timeout')
                    time.sleep(.02)
            finally:
                self.api.CloseHandle(self.handle)
                self.handle = None


def supervise(command, workspace, *, timeout, budget_bytes, minimum_free_bytes=10 * GIB,
              cwd=None, env=None):
    if not command or timeout <= 0 or budget_bytes <= 0 or minimum_free_bytes < 0:
        raise ValueError('Invalid stage process limits')
    workspace = Path(workspace)
    if directory_bytes(workspace) >= budget_bytes:
        raise StageFailure('Stage disk budget exhausted')
    if shutil.disk_usage(workspace).free < minimum_free_bytes:
        raise StageFailure('Need 10 GiB free before stage')
    log_path = workspace / ('process-' + uuid4().hex + '.log')
    start = time.monotonic(); job = None; process = None
    peak_bytes = directory_bytes(workspace)
    min_free = shutil.disk_usage(workspace).free
    with log_path.open('xb') as log:
        try:
            bootstrap = Path(__file__).with_name('process_bootstrap.py')
            process = subprocess.Popen([command[0], '-B', str(bootstrap), *command], cwd=cwd,
                env=env, stdin=subprocess.PIPE, stdout=log, stderr=subprocess.STDOUT,
                start_new_session=os.name != 'nt',
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
            if os.name == 'nt':
                job = WindowsJob(process)
            process.stdin.write(b'GO\n'); process.stdin.close()
            while process.poll() is None:
                measured_bytes = directory_bytes(workspace)
                measured_free = shutil.disk_usage(workspace).free
                peak_bytes = max(peak_bytes, measured_bytes)
                min_free = min(min_free, measured_free)
                if time.monotonic() - start >= timeout:
                    raise StageFailure('Stage timeout reached')
                if measured_bytes >= budget_bytes:
                    raise StageFailure('Stage disk budget exhausted')
                # Keep an emergency reserve during SQL execution; 10 GiB remains
                # the stage-entry gate, not a fabricated measured peak guarantee.
                if minimum_free_bytes and measured_free < GIB:
                    raise StageFailure('Emergency disk reserve reached')
                time.sleep(.2)
            if process.returncode:
                error = StageFailure('Stage process failed')
                error.returncode = process.returncode
                raise error
            if directory_bytes(workspace) >= budget_bytes:
                raise StageFailure('Stage disk budget exhausted')
            return {'status': 'PASS', 'elapsed_seconds': time.monotonic() - start,
                    'log_file': log_path.name, 'process_tree_contained': True,
                    'peak_directory_bytes_sampled': max(peak_bytes, directory_bytes(workspace)),
                    'minimum_volume_free_bytes_sampled': min_free,
                    'sampling_seconds': .2, 'scope': 'own stage attempt files; free space is whole volume'}
        finally:
            if job is not None:
                job.close()
            elif process is not None and os.name != 'nt':
                try: os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError: pass
            if process is not None:
                if process.poll() is None:
                    process.kill()
                process.wait()
