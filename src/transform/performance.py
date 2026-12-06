"""Monotonic phase timing and sampled Windows process-tree resources; no third-party agent."""
import ctypes
import os
import platform
import threading
import time
from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps

_active = ContextVar('silver_performance', default=None)


class WindowsProcesses:
    def __init__(self):
        from ctypes import wintypes as w
        if os.name != 'nt':
            raise OSError('Windows process monitoring unavailable')
        self.w = w
        self.kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        self.psapi = ctypes.WinDLL('psapi', use_last_error=True)
        class Entry(ctypes.Structure):
            _fields_ = [('size',w.DWORD),('usage',w.DWORD),('pid',w.DWORD),('heap',ctypes.c_size_t),
                        ('module',w.DWORD),('threads',w.DWORD),('parent',w.DWORD),
                        ('priority',w.LONG),('flags',w.DWORD),('exe',w.WCHAR*260)]
        class Memory(ctypes.Structure):
            _fields_ = [('cb',w.DWORD),('faults',w.DWORD),
                        *[(n,ctypes.c_size_t) for n in ('peak_rss','rss','peak_pool','pool','peak_nonpaged',
                                                       'nonpaged','pagefile','peak_pagefile','private')]]
        self.Entry,self.Memory=Entry,Memory
        for name,args,result in (
            ('CreateToolhelp32Snapshot',[w.DWORD,w.DWORD],w.HANDLE),
            ('Process32FirstW',[w.HANDLE,ctypes.POINTER(Entry)],w.BOOL),
            ('Process32NextW',[w.HANDLE,ctypes.POINTER(Entry)],w.BOOL),
            ('OpenProcess',[w.DWORD,w.BOOL,w.DWORD],w.HANDLE),
            ('GetProcessTimes',[w.HANDLE,*([ctypes.POINTER(w.FILETIME)]*4)],w.BOOL),
            ('CloseHandle',[w.HANDLE],w.BOOL)):
            function=getattr(self.kernel,name);function.argtypes=args;function.restype=result
        self.psapi.GetProcessMemoryInfo.argtypes=[w.HANDLE,ctypes.POINTER(Memory),w.DWORD]
        self.psapi.GetProcessMemoryInfo.restype=w.BOOL

    def sample(self):
        k=self.kernel
        snapshot=k.CreateToolhelp32Snapshot(2,0)
        if snapshot==ctypes.c_void_p(-1).value:raise OSError('Process enumeration failed')
        parents={}
        try:
            entry=self.Entry();entry.size=ctypes.sizeof(entry)
            available=k.Process32FirstW(snapshot,ctypes.byref(entry))
            while available:
                parents[entry.pid]=entry.parent
                available=k.Process32NextW(snapshot,ctypes.byref(entry))
        finally:k.CloseHandle(snapshot)
        pids={os.getpid()}
        while True:
            found={pid for pid,parent in parents.items() if parent in pids}
            if found<=pids:break
            pids|=found
        rows=[]
        for pid in pids:
            handle=k.OpenProcess(0x400|0x10,False,pid)
            if not handle:continue
            try:
                ft=[self.w.FILETIME() for _ in range(4)]
                memory=self.Memory();memory.cb=ctypes.sizeof(memory)
                if not k.GetProcessTimes(handle,*map(ctypes.byref,ft)) or not self.psapi.GetProcessMemoryInfo(handle,ctypes.byref(memory),memory.cb):continue
                ticks=lambda f:(f.dwHighDateTime<<32)|f.dwLowDateTime
                rows.append({'identity':(pid,ticks(ft[0])),'root':pid==os.getpid(),
                             'cpu':(ticks(ft[2])+ticks(ft[3]))/10_000_000,
                             'rss':memory.rss,'private':memory.private,'lifetime_peak_rss':memory.peak_rss})
            finally:k.CloseHandle(handle)
        if not any(r['root'] for r in rows):raise OSError('Root process counters unavailable')
        return rows


class Performance:
    def __init__(self, interval=0.1):
        if type(interval) not in (int,float) or not 0.02<=interval<=10:
            raise ValueError('Sampling interval must be between 0.02 and 10 seconds')
        self.interval=interval;self.timings=defaultdict(lambda:{'seconds':0.,'exclusive_seconds':0.,'calls':0})
        self.stack=[];self.stop_event=threading.Event();self.samples=0;self.sample_errors=0
        self.peaks={'root_rss_bytes':0,'observed_tree_rss_bytes':0,'observed_tree_private_bytes':0,'root_lifetime_peak_rss_bytes':0}
        self.child_start={};self.child_last={};self.cpu_intervals=[];self.last_sample=None

    def sample(self):
        try:
            rows=self.backend.sample();now=time.perf_counter();self.samples+=1
            root=next(r for r in rows if r['root'])
            self.peaks['root_rss_bytes']=max(self.peaks['root_rss_bytes'],root['rss'])
            self.peaks['root_lifetime_peak_rss_bytes']=max(self.peaks['root_lifetime_peak_rss_bytes'],root['lifetime_peak_rss'])
            self.peaks['observed_tree_rss_bytes']=max(self.peaks['observed_tree_rss_bytes'],sum(r['rss'] for r in rows))
            self.peaks['observed_tree_private_bytes']=max(self.peaks['observed_tree_private_bytes'],sum(r['private'] for r in rows))
            for row in rows:
                if not row['root']:
                    identity=row['identity']
                    self.child_start.setdefault(identity,row['cpu'] if self.samples==1 else 0.)
                    self.child_last[identity]=max(self.child_last.get(identity,0),row['cpu'])
            cpu=root['cpu']+sum(self.child_last[i]-v for i,v in self.child_start.items())
            if self.last_sample:
                dt=now-self.last_sample[0]
                self.cpu_intervals.append(max(0,100*(cpu-self.last_sample[1])/dt))
            self.last_sample=(now,cpu)
        except Exception:self.sample_errors+=1

    def start(self):
        self.started=time.perf_counter();self.cpu_start=time.process_time();self.token=_active.set(self)
        try:self.backend=WindowsProcesses()
        except OSError:self.backend=None
        self.thread=None
        if self.backend:
            self.sample()
            def loop():
                while not self.stop_event.wait(self.interval):self.sample()
            self.thread=threading.Thread(target=loop,name='silver-resource-monitor',daemon=True);self.thread.start()
        return self

    def finish(self,rows=0,input_bytes=0,output_bytes=0):
        self.stop_event.set()
        if self.thread:self.thread.join();self.sample()
        elapsed=time.perf_counter()-self.started;cpu=time.process_time()-self.cpu_start
        child=sum(self.child_last[i]-v for i,v in self.child_start.items())
        _active.reset(self.token)
        phases={n:{k:round(v,6) if isinstance(v,float) else v for k,v in t.items()} for n,t in self.timings.items()}
        return {'contract':'oulad-performance-v1','elapsed_seconds':round(elapsed,6),
                'clock':'time.perf_counter','cpu_seconds_root':round(cpu,6),'cpu_seconds_children_observed':round(child,6),
                'cpu_percent_one_core':round(100*(cpu+child)/elapsed,3),
                'cpu_percent_machine':round(100*(cpu+child)/elapsed/(os.cpu_count() or 1),3),
                'peak_interval_cpu_percent_one_core':round(max(self.cpu_intervals,default=0),3),
                'logical_cpu_count':os.cpu_count(),'os':platform.platform(),
                'sampling_interval_seconds':self.interval,'resource_samples':self.samples,'resource_sample_errors':self.sample_errors,
                'resource_monitor_status':'AVAILABLE' if self.backend and self.samples else 'UNAVAILABLE',
                'memory':self.peaks,'phases':phases,
                'unattributed_seconds':round(max(0,elapsed-sum(t['exclusive_seconds'] for t in self.timings.values())),6),
                'rows':rows,'rows_per_second':round(rows/elapsed,3),'input_parquet_bytes':input_bytes,'output_parquet_bytes':output_bytes,
                'scope':'ETL after preflight through DB close, excludes report serialization/telemetry upload; phases inclusive, exclusive removes timed children',
                'resource_scope':'Python + observed descendants; DuckDB threads are inside Python. Excludes Docker/MinIO/WSL2. Short-lived children may be missed; sampled RSS is a lower bound; lifetime root peak cannot be reset.'}


@contextmanager
def phase(name):
    active=_active.get()
    if active is None:
        yield;return
    parent=active.stack[-1]['name'] if active.stack else 'pipeline'
    frame={'start':time.perf_counter(),'children':0.,'name':name};active.stack.append(frame)
    try:yield
    finally:
        elapsed=time.perf_counter()-frame['start'];active.stack.pop()
        total=active.timings[name];total['seconds']+=elapsed;total['exclusive_seconds']+=elapsed-frame['children'];total['calls']+=1
        if parent not in total.setdefault('parent_scopes',[]):total['parent_scopes'].append(parent)
        if active.stack:active.stack[-1]['children']+=elapsed


def timed(name):
    def decorate(function):
        @wraps(function)
        def wrapped(*args,**kwargs):
            with phase(name):return function(*args,**kwargs)
        return wrapped
    return decorate


def measured_verify(function):
    @wraps(function)
    def wrapped(*args,**kwargs):
        monitor=Performance().start();result=None
        try:
            with phase('verify_published_readonly'):result=function(*args,**kwargs)
            return result
        finally:
            performance=monitor.finish(rows=result.get('total_rows',0) if result else 0,
                                       input_bytes=result.get('total_parquet_bytes',0) if result else 0)
            if result is not None:result['performance']=performance
    return wrapped
