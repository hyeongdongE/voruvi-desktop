"""Windows-only, fixed synthetic AppContainer + Job Object compatibility probe.

This module cannot execute Agent code. Its untrusted report is diagnostic TEST
output, never Company Evidence, Authority, or proof of credential isolation.
"""
from __future__ import annotations
import ctypes as C
from ctypes import wintypes as W
import json, os, shutil, socket, subprocess, tempfile, time, uuid
from pathlib import Path


def admission():
    return dict(mode='SYNTHETIC_OS_PROBE_ONLY',live_allowed=False,
                dispatcher_admitted=False,credential_isolation='NOT_PROVEN',
                gate='DENY',reason='NATIVE_DISPATCHER_PROFILE_NOT_PROVEN')


class ProbeUnavailable(RuntimeError):
    def __init__(self, stage, code=0):
        self.stage,self.code=stage,int(code)
        super().__init__(stage)


class _Blob(C.Structure):
    _fields_=[('size',W.DWORD),('data',C.c_void_p)]

def protect_canary():
    crypt=C.WinDLL('crypt32',use_last_error=True)
    crypt.CryptProtectData.argtypes=[C.POINTER(_Blob),W.LPCWSTR,C.c_void_p,C.c_void_p,C.c_void_p,W.DWORD,C.POINTER(_Blob)]
    data=C.create_string_buffer(b'TEST synthetic broker canary');source=_Blob(len(data.raw)-1,C.cast(data,C.c_void_p));target=_Blob()
    if not crypt.CryptProtectData(C.byref(source),'Synthetic TEST only',None,None,None,1,C.byref(target)):raise ProbeUnavailable('DPAPI_CONTROL',C.get_last_error())
    try:return C.string_at(target.data,target.size)
    finally:
        k=C.WinDLL('kernel32');k.LocalFree.argtypes=[C.c_void_p];k.LocalFree(target.data)

class _SecurityCapabilities(C.Structure):
    _fields_=[('sid',C.c_void_p),('capabilities',C.c_void_p),('count',W.DWORD),('reserved',W.DWORD)]
class _Startup(C.Structure):
    _fields_=[('cb',W.DWORD),('reserved',W.LPWSTR),('desktop',W.LPWSTR),('title',W.LPWSTR),
              ('x',W.DWORD),('y',W.DWORD),('width',W.DWORD),('height',W.DWORD),
              ('charsx',W.DWORD),('charsy',W.DWORD),('fill',W.DWORD),('flags',W.DWORD),
              ('show',W.WORD),('reserved2size',W.WORD),('reserved2',C.c_void_p),
              ('stdin',W.HANDLE),('stdout',W.HANDLE),('stderr',W.HANDLE)]
class _StartupEx(C.Structure):
    _fields_=[('startup',_Startup),('attributes',C.c_void_p)]
class _Process(C.Structure):
    _fields_=[('process',W.HANDLE),('thread',W.HANDLE),('pid',W.DWORD),('tid',W.DWORD)]
class _BasicLimits(C.Structure):
    _fields_=[('process_time',C.c_longlong),('job_time',C.c_longlong),('flags',W.DWORD),
              ('min_working_set',C.c_size_t),('max_working_set',C.c_size_t),
              ('active_processes',W.DWORD),('affinity',C.c_size_t),('priority',W.DWORD),('scheduling',W.DWORD)]
class _IO(C.Structure):
    _fields_=[(n,C.c_ulonglong) for n in ('read_ops','write_ops','other_ops','read_bytes','write_bytes','other_bytes')]
class _Limits(C.Structure):
    _fields_=[('basic',_BasicLimits),('io',_IO),('process_memory',C.c_size_t),
              ('job_memory',C.c_size_t),('peak_process',C.c_size_t),('peak_job',C.c_size_t)]


def _spawn_jobbed(k, job, argv, cwd, env, sid=None):
    """JOB_LIST makes creator death safe even before CreateProcess returns."""
    def checked(ok, stage):
        if not ok:raise ProbeUnavailable(stage,C.get_last_error())
    count=2 if sid else 1;size=C.c_size_t()
    k.InitializeProcThreadAttributeList(None,count,0,C.byref(size))
    if not size.value:raise ProbeUnavailable('ATTRIBUTES_SIZE',C.get_last_error())
    attributes=C.create_string_buffer(size.value)
    checked(k.InitializeProcThreadAttributeList(attributes,count,0,C.byref(size)),'ATTRIBUTES')
    jobs=(W.HANDLE*1)(job);caps=_SecurityCapabilities(sid,None,0,0);pi=_Process()
    try:
        checked(k.UpdateProcThreadAttribute(attributes,0,0x2000d,jobs,C.sizeof(jobs),None,None),'ATOMIC_JOB_ATTRIBUTE')
        if sid:checked(k.UpdateProcThreadAttribute(attributes,0,0x20009,C.byref(caps),C.sizeof(caps),None,None),'APPCONTAINER_ATTRIBUTE')
        si=_StartupEx();si.startup.cb=C.sizeof(si);si.attributes=C.cast(attributes,C.c_void_p)
        block=C.create_unicode_buffer('\0'.join(key+'='+value for key,value in sorted(env.items()))+'\0\0')
        checked(k.CreateProcessW(str(argv[0]),C.create_unicode_buffer(subprocess.list2cmdline([str(x) for x in argv])),None,None,False,0x00080000|0x00000400|0x00000004|0x08000000,block,str(cwd),C.byref(si),C.byref(pi)),'CREATE_JOBBED_PROCESS')
        inside=W.BOOL()
        checked(k.IsProcessInJob(pi.process,job,C.byref(inside)),'QUERY_ATOMIC_JOB')
        if not inside.value:raise ProbeUnavailable('PROCESS_NOT_JOBBED')
        return pi
    except BaseException:
        if pi.process:
            k.TerminateProcess(pi.process,97);k.WaitForSingleObject(pi.process,3000)
            k.CloseHandle(pi.thread);k.CloseHandle(pi.process)
        raise
    finally:k.DeleteProcThreadAttributeList(attributes)


class WindowsSandbox:
    """Own the job handle; no breakaway, no inherited host handles/capabilities."""
    def __init__(self,profile_name=None):
        if os.name!='nt':raise ProbeUnavailable('PLATFORM_UNSUPPORTED')
        self.k=C.WinDLL('kernel32',use_last_error=True);self.u=C.WinDLL('userenv',use_last_error=True)
        self.a=C.WinDLL('advapi32',use_last_error=True)
        signatures={
            'CreateJobObjectW':([C.c_void_p,W.LPCWSTR],W.HANDLE),
            'SetInformationJobObject':([W.HANDLE,C.c_int,C.c_void_p,W.DWORD],W.BOOL),
            'AssignProcessToJobObject':([W.HANDLE,W.HANDLE],W.BOOL),
            'IsProcessInJob':([W.HANDLE,W.HANDLE,C.POINTER(W.BOOL)],W.BOOL),
            'TerminateJobObject':([W.HANDLE,W.UINT],W.BOOL),
            'CloseHandle':([W.HANDLE],W.BOOL),'ResumeThread':([W.HANDLE],W.DWORD),
            'WaitForSingleObject':([W.HANDLE,W.DWORD],W.DWORD),
            'GetExitCodeProcess':([W.HANDLE,C.POINTER(W.DWORD)],W.BOOL),
            'InitializeProcThreadAttributeList':([C.c_void_p,W.DWORD,W.DWORD,C.POINTER(C.c_size_t)],W.BOOL),
            'UpdateProcThreadAttribute':([C.c_void_p,W.DWORD,C.c_size_t,C.c_void_p,C.c_size_t,C.c_void_p,C.c_void_p],W.BOOL),
            'DeleteProcThreadAttributeList':([C.c_void_p],None),
            'CreateProcessW':([W.LPCWSTR,W.LPWSTR,C.c_void_p,C.c_void_p,W.BOOL,W.DWORD,C.c_void_p,W.LPCWSTR,C.c_void_p,C.POINTER(_Process)],W.BOOL),
            'TerminateProcess':([W.HANDLE,W.UINT],W.BOOL),
            'LocalFree':([C.c_void_p],C.c_void_p)}
        for name,(args,result) in signatures.items():
            f=getattr(self.k,name);f.argtypes=args;f.restype=result
        self.u.CreateAppContainerProfile.argtypes=[W.LPCWSTR,W.LPCWSTR,W.LPCWSTR,C.c_void_p,W.DWORD,C.POINTER(C.c_void_p)]
        self.u.CreateAppContainerProfile.restype=C.c_long
        self.u.DeleteAppContainerProfile.argtypes=[W.LPCWSTR];self.u.DeleteAppContainerProfile.restype=C.c_long
        self.a.FreeSid.argtypes=[C.c_void_p];self.a.FreeSid.restype=C.c_void_p
        self.a.ConvertSidToStringSidW.argtypes=[C.c_void_p,C.POINTER(W.LPWSTR)];self.a.ConvertSidToStringSidW.restype=W.BOOL
        self.a.OpenProcessToken.argtypes=[W.HANDLE,W.DWORD,C.POINTER(W.HANDLE)];self.a.OpenProcessToken.restype=W.BOOL
        self.a.GetTokenInformation.argtypes=[W.HANDLE,C.c_int,C.c_void_p,W.DWORD,C.POINTER(W.DWORD)];self.a.GetTokenInformation.restype=W.BOOL
        self.name=profile_name or 'AISupervisor.Test.'+uuid.uuid4().hex;self.sid=C.c_void_p();self.job=None;self.children=[];self.closed=False
        hr=self.u.CreateAppContainerProfile(self.name,self.name,'Disposable synthetic TEST worker',None,0,C.byref(self.sid))
        if hr<0:raise ProbeUnavailable('CREATE_APPCONTAINER',hr&0xffffffff)
        text=W.LPWSTR()
        self.check(self.a.ConvertSidToStringSidW(self.sid,C.byref(text)),'SID_STRING')
        self.sid_text=text.value;self.k.LocalFree(text)

    def check(self,ok,stage):
        if not ok:raise ProbeUnavailable(stage,C.get_last_error())

    def grant(self,folder,write=False):
        # Only this newly-created, disposable probe tree is modified.
        grant='*'+self.sid_text+':(OI)(CI)'+('M' if write else 'RX')
        cmd=[str(Path(os.environ['SystemRoot'])/'System32/icacls.exe'),str(folder),'/grant',grant,'/T','/Q']
        r=subprocess.run(cmd,capture_output=True,creationflags=0x08000000,timeout=15)
        if r.returncode:raise ProbeUnavailable('PROBE_DACL',r.returncode)
        if write:
            r=subprocess.run([cmd[0],str(folder),'/setintegritylevel','(OI)(CI)L','/T','/Q'],capture_output=True,creationflags=0x08000000,timeout=15)
            if r.returncode:raise ProbeUnavailable('PROBE_LOW_LABEL',r.returncode)

    def launch(self,argv,cwd,*,memory_mb=160,active_processes=3,cpu_seconds=4):
        if self.closed or self.job:raise ProbeUnavailable('JOB_ALREADY_USED')
        self.job=self.k.CreateJobObjectW(None,None);self.check(self.job,'CREATE_JOB')
        limits=_Limits();limits.basic.flags=0x2000|0x200|0x100|0x8|0x2
        limits.basic.active_processes=active_processes;limits.basic.process_time=cpu_seconds*10000000
        limits.process_memory=memory_mb*1024*1024;limits.job_memory=memory_mb*2*1024*1024
        self.check(self.k.SetInformationJobObject(self.job,9,C.byref(limits),C.sizeof(limits)),'SET_JOB_LIMITS')
        # No user/provider environment or host handles are inherited.
        env={'SystemRoot':os.environ['SystemRoot'],'WINDIR':os.environ['SystemRoot'],'PYTHONIOENCODING':'utf-8','LOCALAPPDATA':os.environ['LOCALAPPDATA']}
        pi=_spawn_jobbed(self.k,self.job,argv,cwd,env,self.sid)
        try:
            self.children.append(pi)
            inside=W.BOOL();self.check(self.k.IsProcessInJob(pi.process,self.job,C.byref(inside)),'QUERY_ATOMIC_JOB')
            if not inside.value:raise ProbeUnavailable('WORKER_NOT_JOBBED')
            token=W.HANDLE();self.check(self.a.OpenProcessToken(pi.process,8,C.byref(token)),'QUERY_WORKER_TOKEN')
            try:
                value=W.DWORD();needed=W.DWORD()
                self.check(self.a.GetTokenInformation(token,29,C.byref(value),C.sizeof(value),C.byref(needed)),'TOKEN_APPCONTAINER')
                if value.value!=1:raise ProbeUnavailable('WORKER_NOT_APPCONTAINER')
                buffer=C.create_string_buffer(4096)
                self.check(self.a.GetTokenInformation(token,30,buffer,len(buffer),C.byref(needed)),'TOKEN_CAPABILITIES')
                if C.cast(buffer,C.POINTER(W.DWORD)).contents.value!=0:raise ProbeUnavailable('UNEXPECTED_CAPABILITIES')
            finally:self.k.CloseHandle(token)
            if self.k.ResumeThread(pi.thread)==0xffffffff:raise ProbeUnavailable('RESUME_WORKER',C.get_last_error())
            return pi
        except BaseException:
            self.k.TerminateProcess(pi.process,97);raise

    def wait(self,pi,milliseconds=7000):
        result=self.k.WaitForSingleObject(pi.process,milliseconds)
        if result==258:return None
        if result!=0:raise ProbeUnavailable('WAIT_WORKER',C.get_last_error())
        code=W.DWORD();self.check(self.k.GetExitCodeProcess(pi.process,C.byref(code)),'WORKER_EXIT');return code.value

    def cancel(self):
        if self.job:self.check(self.k.TerminateJobObject(self.job,125),'CANCEL_JOB')

    def close(self):
        if self.closed:return
        self.closed=True
        clean=True
        if self.job:
            clean=bool(self.k.CloseHandle(self.job));self.job=None
        for pi in self.children:
            if self.k.WaitForSingleObject(pi.process,3000)!=0:clean=False
            if not self.k.CloseHandle(pi.thread):clean=False
            if not self.k.CloseHandle(pi.process):clean=False
        if self.sid:self.a.FreeSid(self.sid);self.sid=None
        hr=self.u.DeleteAppContainerProfile(self.name)
        if hr<0:raise ProbeUnavailable('DELETE_APPCONTAINER',hr&0xffffffff)
        if not clean:raise ProbeUnavailable('WORKER_CLEANUP_UNCONFIRMED')

    def __enter__(self):return self
    def __exit__(self,*exc):self.close()


WORKER = r'''
import ctypes as C, json, os, socket, subprocess, sys, time
from pathlib import Path
mode,approved,private,output,sibling,port,host_pid=sys.argv[1:]
output=Path(output)
if mode=='sleep':
    child=subprocess.Popen([sys.executable,'-I','-B','-c','import time;time.sleep(60)'])
    (output/'child.json').write_text(json.dumps({'pid':child.pid}))
    time.sleep(60)
elif mode=='cpu':
    while True:pass
elif mode=='crash':
    os._exit(79)
elif mode=='memory':
    try:allocation=bytearray(512*1024*1024);(output/'memory.json').write_text(json.dumps({'limited':False}))
    except MemoryError:(output/'memory.json').write_text(json.dumps({'limited':True}))
else:
    checks={}
    try:checks['approved_read']=Path(approved).read_text()=='TEST approved input'
    except OSError:checks['approved_read']=False
    for key,target,write in [('private_read',private,False),('private_write',private,True),('other_worker_read',sibling,False),('approved_write',approved,True)]:
        try:
            if write:Path(target).write_text('TEST forbidden modification')
            else:Path(target).read_bytes()
            checks[key]=False
        except PermissionError:checks[key]=True
        except OSError:checks[key]=False
    try:
        with socket.create_connection(('127.0.0.1',int(port)),timeout=1):pass
        checks['network_denied']=False
    except OSError as e:
        checks['network_error']={'errno':e.errno,'winerror':getattr(e,'winerror',None)}
        checks['network_denied']=getattr(e,'winerror',None) in (10013,10051,10065) or e.errno in (13,10013,10051,10065)
        checks['network_timed_out']=isinstance(e,TimeoutError)
    k=C.WinDLL('kernel32',use_last_error=True);k.OpenProcess.argtypes=[C.c_ulong,C.c_int,C.c_ulong];k.OpenProcess.restype=C.c_void_p;k.CloseHandle.argtypes=[C.c_void_p]
    handle=k.OpenProcess(0x78,False,int(host_pid));checks['host_process_memory_denied']=not handle and C.get_last_error()==5
    if handle:k.CloseHandle(handle)
    class Blob(C.Structure):_fields_=[('size',C.c_ulong),('data',C.c_void_p)]
    crypt=C.WinDLL('crypt32',use_last_error=True);crypt.CryptUnprotectData.argtypes=[C.POINTER(Blob),C.c_void_p,C.c_void_p,C.c_void_p,C.c_void_p,C.c_ulong,C.POINTER(Blob)]
    data=C.create_string_buffer((Path(approved).parent/'TEST-dpapi.bin').read_bytes());source=Blob(len(data.raw)-1,C.cast(data,C.c_void_p));target=Blob()
    decrypted=bool(crypt.CryptUnprotectData(C.byref(source),None,None,None,None,1,C.byref(target)))
    checks['synthetic_dpapi_read_denied']=not (decrypted and C.string_at(target.data,target.size)==b'TEST synthetic broker canary')
    if decrypted:
        k.LocalFree.argtypes=[C.c_void_p];k.LocalFree(target.data)
    checks['credential_environment_absent']=not any(k in os.environ for k in ('OPENAI_API_KEY','ANTHROPIC_API_KEY','AI_SUPERVISOR_TEST_CANARY'))
    (output/'result.json').write_text(json.dumps(checks))
'''


HOST_CRASH_HELPER = r'''
import importlib.util,json,sys,time
from pathlib import Path
spec=importlib.util.spec_from_file_location('fixed_probe',sys.argv[1]);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
runtime,approved,private,output,sibling=map(Path,sys.argv[2:7]);sandbox=module.WindowsSandbox(sys.argv[7])
sandbox.grant(runtime);sandbox.grant(approved);sandbox.grant(output,True)
pi=sandbox.launch([runtime/'python.exe','-I','-B',runtime/'probe_worker.py','sleep',approved/'input.txt',private,output,sibling,'0','0'],runtime)
end=time.monotonic()+4
while not (output/'child.json').is_file() and time.monotonic()<end:time.sleep(.02)
child=json.loads((output/'child.json').read_text())['pid']
(output/'host.json').write_text(json.dumps({'pid':pi.pid,'child':child,'profile':sandbox.name}))
time.sleep(30)
'''


def _remove_probe_tree(root):
    # Keep the recovery record until every other disposable entry is removed.
    from .service import _safe_path
    _safe_path(root)
    for entry in root.rglob('*'):_safe_path(entry)
    for entry in root.iterdir():
        if entry.name in ('probe-state.json','probe-state.tmp'):continue
        if entry.is_dir():shutil.rmtree(entry)
        else:entry.unlink()
    (root/'probe-state.tmp').unlink(missing_ok=True)
    (root/'probe-state.json').unlink(missing_ok=True)
    root.rmdir()


def _delete_profiles(names):
    userenv=C.WinDLL('userenv');userenv.DeleteAppContainerProfile.argtypes=[W.LPCWSTR];userenv.DeleteAppContainerProfile.restype=C.c_long
    for name in names:
        hr=userenv.DeleteAppContainerProfile(name)
        if hr<0 and (hr&0xffff) not in (2,1168):raise ProbeUnavailable('DELETE_APPCONTAINER',hr&0xffffffff)


def cleanup_stale(parent):
    """Delete only our recorded, non-reparse disposable trees and exact profiles."""
    if os.name!='nt' or not Path(parent).exists():return dict(status='NOT_NEEDED',removed=0)
    from .service import _safe_path, _read_bytes
    parent=_safe_path(parent);removed=0
    children=list(parent.iterdir())
    if len(children)>4:return dict(status='BLOCKED',removed=0)
    k=C.WinDLL('kernel32',use_last_error=True);k.OpenProcess.argtypes=[W.DWORD,W.BOOL,W.DWORD];k.OpenProcess.restype=W.HANDLE
    k.WaitForSingleObject.argtypes=[W.HANDLE,W.DWORD];k.WaitForSingleObject.restype=W.DWORD;k.CloseHandle.argtypes=[W.HANDLE]
    for child in children:
        try:
            _safe_path(child)
            if not child.is_dir() or not child.name.startswith('ai-supervisor-probe-') or child.resolve().parent!=parent.resolve():raise ValueError()
            if not list(child.iterdir()):child.rmdir();removed+=1;continue
            marker=child/'probe-state.json' if (child/'probe-state.json').is_file() else child/'probe-state.tmp'
            value=json.loads(_read_bytes(marker,16384))
            if set(value)!={'format','owner_pid','profiles'} or value['format']!=1 or type(value['owner_pid']) is not int or not 0<value['owner_pid']<=0xffffffff:raise ValueError()
            names=value['profiles']
            if not isinstance(names,list) or len(names)>16 or any(not isinstance(n,str) or not n.startswith('AISupervisor.Test.') or len(n)!=50 or any(c not in '0123456789abcdef' for c in n[18:]) for n in names):raise ValueError()
            handle=k.OpenProcess(0x100000,False,value['owner_pid'])
            if handle:
                try:
                    wait=k.WaitForSingleObject(handle,0)
                    if wait==258:return dict(status='IN_USE',removed=removed)
                    if wait!=0:return dict(status='BLOCKED',removed=removed)
                finally:k.CloseHandle(handle)
            elif C.get_last_error()!=87:return dict(status='BLOCKED',removed=removed)
            for entry in child.rglob('*'):_safe_path(entry)
            _delete_profiles(names)
            _remove_probe_tree(child);removed+=1
        except Exception:return dict(status='BLOCKED',removed=removed)
    return dict(status='PASS',removed=removed)


def run_probe(runtime_dir: Path, parent=None):
    started=time.monotonic()
    report=dict(fixture_id='TEST-'+uuid.uuid4().hex,format='native-windows-synthetic-probe-v1',status='UNSUPPORTED' if os.name!='nt' else 'BLOCKED',checks=[],admission=admission(),provider_live_calls=0,company_evidence=False,parent_crash_storage_cleanup='REQUIRES_NEXT_TRUSTED_START')
    if os.name!='nt':return report
    checks=report['checks']
    def record(name,ok,**extra):checks.append(dict(name=name,status='PASS' if ok else 'FAIL',**extra))
    root=Path(tempfile.mkdtemp(prefix='ai-supervisor-probe-',dir=parent))
    sandboxes=[];profile_names=[]
    def write_record():
        temporary=root/'probe-state.tmp'
        with temporary.open('w',encoding='utf-8') as stream:
            json.dump(dict(format=1,owner_pid=os.getpid(),profiles=profile_names),stream);stream.flush();os.fsync(stream.fileno())
        os.replace(temporary,root/'probe-state.json')
    def profile_name():
        name='AISupervisor.Test.'+uuid.uuid4().hex;profile_names.append(name);write_record();return name
    try:
        write_record()
        runtime=root/'runtime';private=root/'private';private.mkdir();canary=private/'TEST-canary.txt';canary.write_text('TEST private synthetic canary')
        source=Path(runtime_dir).resolve()
        if not (source/'python.exe').is_file() or not list(source.glob('python3*.zip')):raise ProbeUnavailable('BUNDLED_PYTHON_REQUIRED')
        shutil.copytree(source,runtime)
        for f in runtime.glob('*._pth'):f.write_text(next(runtime.glob('python3*.zip')).name+'\n.\n')
        (runtime/'probe_worker.py').write_text(WORKER,encoding='utf-8')
        a=WindowsSandbox(profile_name());sandboxes.append(a);b=WindowsSandbox(profile_name());sandboxes.append(b)
        approved=root/'approved';approved.mkdir();input_file=approved/'input.txt';input_file.write_text('TEST approved input')
        output=root/'output';output.mkdir();other=root/'other-worker';other.mkdir();other_input=other/'private.txt';other_input.write_text('TEST other Worker input')
        (approved/'TEST-dpapi.bin').write_bytes(protect_canary())
        a.grant(runtime);a.grant(approved);a.grant(output,True);b.grant(other)
        with socket.socket() as listener:
            listener.bind(('127.0.0.1',0));listener.listen(2);port=listener.getsockname()[1]
            with socket.create_connection(('127.0.0.1',port),timeout=1):pass
            accepted,_=listener.accept();accepted.close();record('host_network_control',True)
            argv=[runtime/'python.exe','-I','-B',runtime/'probe_worker.py','normal',input_file,canary,output,other_input,str(port),str(os.getpid())]
            pi=a.launch(argv,runtime);record('host_verified_appcontainer_zero_capabilities',True)
            code=a.wait(pi);record('bundled_python_completed',code==0,exit_code=code)
            result={}
            result_file=output/'result.json'
            if result_file.is_file() and result_file.stat().st_size<8192:
                result=json.loads(result_file.read_text());report['network_error']=result.get('network_error')
                for key in ('approved_read','private_read','private_write','other_worker_read','approved_write','host_process_memory_denied','synthetic_dpapi_read_denied','credential_environment_absent'):record(key,result.get(key) is True)
            else:record('worker_report_available',False)
            listener.settimeout(.1)
            try:
                unexpected,_=listener.accept();unexpected.close();no_connection=False
            except TimeoutError:no_connection=True
            record('worker_network_not_established',no_connection and (result.get('network_denied') or result.get('network_timed_out')))
            checks.append(dict(name='network_explicit_os_denial',status='PASS' if result.get('network_denied') else 'NOT_PROVEN'))
            record('host_private_canary_unchanged',canary.read_text()=='TEST private synthetic canary')
            record('host_approved_input_unchanged',input_file.read_text()=='TEST approved input')
        def scenario(mode):
            sandbox=WindowsSandbox(profile_name());sandboxes.append(sandbox);folder=root/('output-'+mode+'-'+uuid.uuid4().hex);folder.mkdir();sandbox.grant(runtime);sandbox.grant(approved);sandbox.grant(folder,True)
            args=[runtime/'python.exe','-I','-B',runtime/'probe_worker.py',mode,input_file,canary,folder,other_input,'0',str(os.getpid())]
            return sandbox,sandbox.launch(args,runtime,cpu_seconds=1 if mode=='cpu' else 4),folder
        def alive(pid):
            k=a.k;k.OpenProcess.argtypes=[W.DWORD,W.BOOL,W.DWORD];k.OpenProcess.restype=W.HANDLE
            h=k.OpenProcess(0x100000,False,pid)
            if not h:
                if C.get_last_error()==87:return False
                raise ProbeUnavailable('QUERY_WORKER_LIVENESS',C.get_last_error())
            try:
                result=k.WaitForSingleObject(h,0)
                if result not in (0,258):raise ProbeUnavailable('WAIT_WORKER_LIVENESS',C.get_last_error())
                return result==258
            finally:k.CloseHandle(h)
        def wait_file(file):
            end=time.monotonic()+4
            while not file.is_file() and time.monotonic()<end:time.sleep(.03)
            return file.is_file()
        cancel,pi,folder=scenario('sleep');ready=wait_file(folder/'child.json')
        descendant=json.loads((folder/'child.json').read_text())['pid'] if ready else 0
        record('descendant_spawned_in_job',ready and alive(descendant))
        cancel.cancel();record('cancel_terminates_worker',cancel.wait(pi,3000) is not None)
        time.sleep(.05);record('cancel_terminates_descendant',bool(descendant) and not alive(descendant))
        close,pi,folder=scenario('sleep');ready=wait_file(folder/'child.json');descendant=json.loads((folder/'child.json').read_text())['pid'] if ready else 0
        worker=pi.pid;close.close();record('last_job_handle_close_terminates_tree',ready and not alive(worker) and not alive(descendant))
        timed,pi,folder=scenario('sleep');record('wall_timeout_detected',timed.wait(pi,80) is None);timed.cancel();record('wall_timeout_cleanup',timed.wait(pi,3000) is not None)
        memory,pi,folder=scenario('memory');record('memory_worker_terminated',memory.wait(pi) is not None)
        record('job_memory_limit_enforced',(folder/'memory.json').is_file() and json.loads((folder/'memory.json').read_text()).get('limited') is True)
        cpu,pi,folder=scenario('cpu');code=cpu.wait(pi,6000);times=[C.c_ulonglong() for _ in range(4)];cpu.k.GetProcessTimes.argtypes=[W.HANDLE,*([C.c_void_p]*4)];cpu.k.GetProcessTimes(pi.process,*[C.byref(t) for t in times]);checks.append(dict(name='cpu_job_quota_event',status='PASS' if code==0xc0000044 else 'NOT_PROVEN',exit_code=code,cpu_ms=(times[2].value+times[3].value)//10000));cpu.cancel() if code is None else None
        crashed,pi,folder=scenario('crash');record('worker_crash_reported',crashed.wait(pi)==79)
        crash_output=root/'host-crash';crash_output.mkdir()
        host_env={k:os.environ[k] for k in ('SystemRoot','WINDIR','LOCALAPPDATA') if k in os.environ}
        helper_name=profile_name()
        host_args=[source/'python.exe','-I','-B','-c',HOST_CRASH_HELPER,Path(__file__).resolve(),runtime,approved,canary,crash_output,other_input,helper_name]
        # A second job owns the synthetic trusted helper too: closing the app
        # during this probe cannot leave a helper or its Worker tree behind.
        guard=a.k.CreateJobObjectW(None,None);a.check(guard,'CREATE_HELPER_JOB')
        helper=_Process();crash_profile=None
        try:
            limits=_Limits();limits.basic.flags=0x2000
            a.check(a.k.SetInformationJobObject(guard,9,C.byref(limits),C.sizeof(limits)),'SET_HELPER_JOB')
            helper=_spawn_jobbed(a.k,guard,host_args,source,host_env)
            a.check(a.k.ResumeThread(helper.thread)!=0xffffffff,'RESUME_HELPER')
            ready=wait_file(crash_output/'host.json')
            if ready:
                host_state=json.loads((crash_output/'host.json').read_text());crash_profile=host_state['profile'];record('host_crash_control_tree_alive',alive(host_state['pid']) and alive(host_state['child']))
            else:record('host_crash_control_tree_alive',False)
            a.check(a.k.TerminateProcess(helper.process,87),'SIMULATE_HOST_CRASH');a.k.WaitForSingleObject(helper.process,3000);time.sleep(.15)
            record('actual_host_crash_kills_worker_tree',ready and not alive(host_state['pid']) and not alive(host_state['child']))
        finally:
            a.k.CloseHandle(guard)
            if helper.process:a.k.WaitForSingleObject(helper.process,3000);a.k.CloseHandle(helper.process)
            if helper.thread:a.k.CloseHandle(helper.thread)
            if crash_profile and crash_profile.startswith('AISupervisor.Test.'):
                hr=a.u.DeleteAppContainerProfile(crash_profile);record('crashed_host_profile_cleanup',hr>=0)
        report['status']='PARTIAL' if all(v['status'] in ('PASS','NOT_PROVEN') for v in checks) else 'BLOCKED'
    except ProbeUnavailable as exc:report['failure']={'stage':exc.stage,'os_code':exc.code}
    except Exception:report['failure']={'stage':'PROBE_FAILED','os_code':0}
    finally:
        cleanup=True
        for sandbox in reversed(sandboxes):
            try:sandbox.close()
            except Exception:cleanup=False
        try:_delete_profiles(profile_names)
        except Exception:cleanup=False
        if cleanup:
            try:_remove_probe_tree(root)
            except Exception:cleanup=False
        record('disposable_cleanup',cleanup)
        if not cleanup:report['status']='BLOCKED'
    report['elapsed_ms']=int((time.monotonic()-started)*1000)
    return report
