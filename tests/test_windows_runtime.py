"""Native OS probe is never accepted as Company Evidence or LIVE admission."""
import os, unittest
from pathlib import Path
class NativeAdmissionTests(unittest.TestCase):
    def test_native_probe_never_admits_live_or_promotes_gate(self):
        from desktop_engine.windows_sandbox import admission
        a=admission()
        self.assertFalse(a['live_allowed']);self.assertFalse(a['dispatcher_admitted'])
        self.assertEqual(a['credential_isolation'],'NOT_PROVEN')
        self.assertEqual(a['gate'],'DENY')
    def test_posix_cannot_claim_windows_proof(self):
        from desktop_engine.windows_sandbox import run_probe
        if os.name=='nt':self.skipTest('native execution covered by Windows runner')
        r=run_probe(Path('/TEST/not-used'))
        self.assertEqual(r['status'],'UNSUPPORTED');self.assertEqual(r['checks'],[])

@unittest.skipUnless(os.name=='nt','actual Windows bundled runtime required')
class NativeWindowsProbeTests(unittest.TestCase):
    def test_actual_os_probe_retains_credential_blocker_and_never_admits_execution(self):
        import json,sys
        from desktop_engine.windows_sandbox import run_probe
        from unittest.mock import patch
        with patch.dict(os.environ,{'AI_SUPERVISOR_TEST_CANARY':'TEST-synthetic-canary'}):
            r=run_probe(Path(sys.executable).parent)
        evidence=os.environ.get('AI_SUPERVISOR_NATIVE_PROBE_REPORT')
        if evidence:Path(evidence).write_text(json.dumps(r,indent=2),encoding='utf-8')
        self.assertEqual(r['status'],'BLOCKED',r)
        self.assertFalse(r['company_evidence']);self.assertEqual(r['provider_live_calls'],0)
        self.assertFalse(r['admission']['dispatcher_admitted']);self.assertFalse(r['admission']['live_allowed'])
        checks={c['name']:c['status'] for c in r['checks']}
        for name in ['approved_read','private_read','private_write','other_worker_read','approved_write','host_process_memory_denied','credential_environment_absent','worker_network_not_established','cancel_terminates_worker','cancel_terminates_descendant','last_job_handle_close_terminates_tree','job_memory_limit_enforced','worker_crash_reported','actual_host_crash_kills_worker_tree','disposable_cleanup']:self.assertEqual(checks.get(name),'PASS',name)
        self.assertEqual(checks['synthetic_dpapi_read_denied'],'FAIL')
        self.assertEqual([n for n,s in checks.items() if s=='FAIL'],['synthetic_dpapi_read_denied'])
        for name in ['cpu_job_quota_event','network_explicit_os_denial']:self.assertIn(checks[name],['PASS','NOT_PROVEN'])

    def test_failed_owner_wait_preserves_stale_tree_instead_of_authorizing_delete(self):
        import ctypes,json,tempfile
        from unittest.mock import patch
        from desktop_engine.windows_sandbox import cleanup_stale
        real=ctypes.WinDLL('kernel32',use_last_error=True)
        class Kernel:
            OpenProcess=real.OpenProcess;CloseHandle=real.CloseHandle
            WaitForSingleObject=staticmethod(lambda *_:0xffffffff)
        original=ctypes.WinDLL
        with tempfile.TemporaryDirectory() as folder:
            parent=Path(folder);child=parent/'ai-supervisor-probe-TEST';child.mkdir()
            marker=child/'probe-state.json';marker.write_text(json.dumps(dict(format=1,owner_pid=os.getpid(),profiles=[])))
            with patch('ctypes.WinDLL',side_effect=lambda name,**kwargs:Kernel() if name=='kernel32' else original(name,**kwargs)):
                self.assertEqual(cleanup_stale(parent)['status'],'BLOCKED')
            self.assertTrue(marker.exists())

    def test_abrupt_host_death_during_runtime_copy_leaves_record_for_next_start(self):
        import subprocess,sys,tempfile,json
        from desktop_engine.windows_sandbox import cleanup_stale
        with tempfile.TemporaryDirectory() as folder:
            code="import os,sys;from pathlib import Path;from desktop_engine import windows_sandbox as m;m.shutil.copytree=lambda *a,**k:os._exit(88);m.run_probe(Path(sys.executable).parent,parent=sys.argv[1])"
            r=subprocess.run([sys.executable,'-I','-B','-c',code,folder],capture_output=True,timeout=10)
            self.assertEqual(r.returncode,88)
            roots=list(Path(folder).iterdir());self.assertEqual(len(roots),1)
            value=json.loads((roots[0]/'probe-state.json').read_text());self.assertEqual(value['profiles'],[])
            self.assertEqual(cleanup_stale(Path(folder)),dict(status='PASS',removed=1));self.assertEqual(list(Path(folder).iterdir()),[])

    def test_failed_profile_deletion_keeps_durable_record_for_a_later_trusted_host(self):
        import tempfile,json,subprocess,sys
        from unittest.mock import patch
        from desktop_engine.windows_sandbox import run_probe,cleanup_stale,ProbeUnavailable
        with tempfile.TemporaryDirectory() as folder:
            with patch('desktop_engine.windows_sandbox._delete_profiles',side_effect=ProbeUnavailable('TEST_DELETE_FAILURE')):
                r=run_probe(Path(folder)/'TEST-missing-runtime',parent=folder)
            self.assertEqual(r['status'],'BLOCKED')
            roots=list(Path(folder).iterdir());self.assertEqual(len(roots),1);marker=roots[0]/'probe-state.json';self.assertTrue(marker.exists())
            # Model the next host using a known child PID whose process has exited.
            child=subprocess.Popen([sys.executable,'-I','-B','-c','pass']);child.wait(timeout=5)
            value=json.loads(marker.read_text());value['owner_pid']=child.pid;marker.write_text(json.dumps(value))
            self.assertEqual(cleanup_stale(Path(folder))['status'],'PASS');self.assertFalse(roots[0].exists())

    def _check_creator_death(self, appcontainer):
        import ctypes,json,shutil,subprocess,sys,tempfile
        from ctypes import wintypes
        from desktop_engine.windows_sandbox import _delete_profiles
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);runtime=root/'python';shutil.copytree(Path(sys.executable).parent,runtime)
            code="""import ctypes as C,json,os,sys
from pathlib import Path
from desktop_engine.windows_sandbox import WindowsSandbox,_Process,_spawn_jobbed,_Limits
root=Path(sys.argv[1]);runtime=root/'python';s=WindowsSandbox();s.grant(runtime)
original=s.k.CreateProcessW
def interrupted(*args):
 ok=original(*args)
 if ok:
  pi=C.cast(args[-1],C.POINTER(_Process)).contents
  times=[C.c_ulonglong() for _ in range(4)];s.k.GetProcessTimes.argtypes=[C.c_void_p,*([C.c_void_p]*4)];assert s.k.GetProcessTimes(pi.process,*[C.byref(t) for t in times]);(root/'created.json').write_text(json.dumps(dict(pid=pi.pid,profile=s.name,created=times[0].value)))
  os._exit(88)
 return ok
s.k.CreateProcessW=interrupted
args=[runtime/'python.exe','-I','-B','-c','import time;time.sleep(30)']
if sys.argv[2]=='appcontainer':s.launch(args,runtime)
else:
 s.job=s.k.CreateJobObjectW(None,None);limits=_Limits();limits.basic.flags=0x2000;assert s.k.SetInformationJobObject(s.job,9,C.byref(limits),C.sizeof(limits));_spawn_jobbed(s.k,s.job,args,runtime,{k:os.environ[k] for k in ['SystemRoot','LOCALAPPDATA']})
"""
            child=subprocess.run([sys.executable,'-I','-B','-c',code,folder,'appcontainer' if appcontainer else 'helper'],capture_output=True,timeout=15)
            self.assertEqual(child.returncode,88)
            created=json.loads((root/'created.json').read_text())
            k=ctypes.WinDLL('kernel32',use_last_error=True);k.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD];k.OpenProcess.restype=wintypes.HANDLE;k.WaitForSingleObject.argtypes=[wintypes.HANDLE,wintypes.DWORD];k.WaitForSingleObject.restype=wintypes.DWORD;k.TerminateProcess.argtypes=[wintypes.HANDLE,wintypes.UINT];k.CloseHandle.argtypes=[wintypes.HANDLE]
            handle=k.OpenProcess(0x101001,False,created['pid']);same=False;image_confirmed=False
            try:
                if handle:
                    times=[ctypes.c_ulonglong() for _ in range(4)];k.GetProcessTimes.argtypes=[wintypes.HANDLE,*([ctypes.c_void_p]*4)]
                    self.assertTrue(k.GetProcessTimes(handle,*[ctypes.byref(t) for t in times]))
                    same=times[0].value==created['created']
                    ended=not same or k.WaitForSingleObject(handle,1500)==0
                    if same and not ended:
                        k.QueryFullProcessImageNameW.argtypes=[wintypes.HANDLE,wintypes.DWORD,wintypes.LPWSTR,ctypes.POINTER(wintypes.DWORD)]
                        buffer=ctypes.create_unicode_buffer(32768);size=wintypes.DWORD(len(buffer));self.assertTrue(k.QueryFullProcessImageNameW(handle,0,buffer,ctypes.byref(size)));self.assertEqual(Path(buffer.value).resolve(),(runtime/'python.exe').resolve());image_confirmed=True
                else:ended=ctypes.get_last_error()==87
                self.assertTrue(ended,'creator died before post-create job assignment: suspended Worker survived')
            finally:
                if handle:
                    if same and image_confirmed and k.WaitForSingleObject(handle,0)==258:k.TerminateProcess(handle,99);k.WaitForSingleObject(handle,3000)
                    k.CloseHandle(handle)
                _delete_profiles([created['profile']])

    def test_creator_death_immediately_after_createprocess_cannot_leave_suspended_worker(self):
        self._check_creator_death(True)

    def test_creator_death_cannot_orphan_atomic_job_only_trusted_helper(self):
        self._check_creator_death(False)
