"""Final bounded audit: defaults, disposable CP, guardian/IPC teardown.

Mock records below are explicitly unit regressions, not UID996 execution proof.
The separate real-process test uses only the ordinary DEV UID/user manager.
"""
import copy
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from deploy.authority import validate_claim_worker as admin
from harness.worker_channel import WorkerChannel, serve_once
from harness import worker_channel as wire, verification_sandbox as sandbox
from tests.test_worker_claim_context import DevelopmentProfile

ROOT=Path(__file__).resolve().parents[1]


class DefaultWorkerTests(unittest.TestCase):
    def test_prepared_unit_identity_is_exclusive_and_not_execution_proof(self):
        from deploy.authority.worker_profile import DedicatedProfile
        with tempfile.TemporaryDirectory() as folder:
            service=DedicatedProfile.__new__(DedicatedProfile)
            service.runtime=Path(folder)/'harness';service.runtime.mkdir();service.unit=None
            unit='ai-verification-'+'a'*32+'.service'
            args=['/usr/bin/python3','--worker','/run/TEST/source','/run/TEST/context.json','a'*64]
            command,_=service.command(unit,args,{})
            self.assertIn('--property=User=996',command)
            receipt=json.loads((Path(folder)/'active-worker-unit.json').read_text())
            self.assertEqual(receipt['unit'],unit)
            self.assertEqual(receipt['phase'],'PREPARED_NOT_EXECUTION_OR_CLEANUP_PROOF')
            self.assertEqual(receipt['guardian_pid'],os.getpid())
            service.unit=None
            with self.assertRaises(FileExistsError):service.command(unit,args,{})

    def test_administrator_default_exchange_without_dev_expected_worker_override(self):
        a,b=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET)
        self.addCleanup(a.close);self.addCleanup(b.close)
        transport=WorkerChannel(a)
        self.assertEqual(transport.expected_worker,(996,988))
        for uid,status in ((996,'PASS'),(1001,'UNKNOWN')):
            result={'status':'PASS','context_receipt':{'context_received':'CTX'},
                'worker_cleanup':{'verified':True,'worker_uid':uid,'worker_gid':988}}
            # Only packet I/O is synthetic. Do not override the target UID.
            with patch.object(transport.channel,'send'),patch.object(transport.channel,'receive',return_value={
                    'kind':'result','request_sha256':'REQ','result':copy.deepcopy(result)}):
                actual=transport.exchange({'request_sha256':'REQ'},'CTX',lambda:False,lambda:None)
            self.assertEqual(actual['status'],status)
            self.assertFalse(actual['normal_task_completion'])

    def test_interrupted_guardian_aborts_exact_unit_and_exports_unknown_cleanup(self):
        from datetime import datetime,timedelta,timezone
        now=datetime.now(timezone.utc)
        value={'package':{'expires_at':(now+timedelta(seconds=60)).isoformat(),'package_sha256':'CTX'},
               'request_sha256':'REQ'}
        peer=Mock();peer.receive.side_effect=[value,{'kind':'lease','sequence':0,'state':'ACTIVE','request_sha256':'REQ'}]
        service=Mock(unit='ai-verification-'+'f'*32+'.service',last_cleanup=None)
        service.abort.return_value={'verified':False,'reason':'MISSING_KERNEL_WITNESS'}
        diagnostics={}
        with tempfile.TemporaryDirectory() as folder,patch.object(wire.os,'geteuid',return_value=0), \
             patch.object(wire.os,'chown'),patch.object(wire,'Channel',return_value=peer), \
             patch.object(wire,'validate_request',return_value={}), \
             patch('deploy.authority.worker_profile.DedicatedProfile',return_value=service), \
             patch.object(sandbox,'run',side_effect=admin.GuardianStopped('outer deadline')):
            with self.assertRaises(admin.GuardianStopped):
                serve_once(None,runtime=folder,spool=folder,_diagnostics=diagnostics)
        service.abort.assert_called_once_with()
        self.assertEqual(diagnostics['unit'],service.unit)
        self.assertFalse(diagnostics['worker_cleanup']['verified'])

    def test_connect_initializes_real_default_not_dev_override(self):
        from harness.dedicated_worker_delivery import DedicatedWorkerDelivery
        from harness.verification_execution import LocalContextDelivery
        original=LocalContextDelivery.__new__(LocalContextDelivery)
        original.check=Mock()
        a,b=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET)
        self.addCleanup(a.close);self.addCleanup(b.close)
        delivery=DedicatedWorkerDelivery.connect(original,a)
        self.assertEqual(delivery.transport.expected_worker,(996,988))
        self.assertEqual(delivery.runner_identity['worker_uid'],996)


class GuardianFailureTests(unittest.TestCase):
    def test_root_exception_timeout_and_failed_test_never_become_pass(self):
        for case in ('exception','timeout','interrupted','term_signal','test_failure'):
            with self.subTest(case=case),tempfile.TemporaryDirectory() as folder:
                proc=Mock(pid=987654);proc.poll.return_value=0;proc.wait.return_value=0;proc.returncode=0
                def run(*args,**kwargs):
                    kwargs['_diagnostics'].update(unit='ai-verification-'+'e'*32+'.service',
                        worker_cleanup={'verified':case=='test_failure'})
                    if case=='exception':raise RuntimeError('synthetic root exception')
                    if case=='timeout':raise subprocess.TimeoutExpired(['fixed TEST'],1)
                    if case=='interrupted':raise admin.GuardianStopped('synthetic SIGTERM')
                    if case=='term_signal':signal.getsignal(signal.SIGTERM)(signal.SIGTERM,None)
                    return {'status':'FAIL','worker_cleanup':{'verified':True,'worker_uid':996}}
                original_path=list(__import__('sys').path)
                try:
                    with patch.object(admin.os,'getuid',return_value=0),patch.object(admin.os,'geteuid',return_value=0), \
                         patch.object(admin.os,'chown'),patch.object(admin.tempfile,'mkdtemp',return_value=folder), \
                         patch.object(admin,'freeze'),patch.object(admin,'freeze_fixture'), \
                         patch.object(admin.subprocess,'Popen',return_value=proc), \
                         patch.object(wire,'serve_once',side_effect=run):
                        result=admin.validate(run=True)
                    # Worker FAIL is retained independently; an unobserved
                    # fixture namespace must make overall cleanup UNKNOWN.
                    if case=='test_failure':self.assertEqual(result['worker']['status'],'FAIL')
                    self.assertTrue(result['fixture_process_exited'])
                    self.assertEqual(result['fixture_cleanup']['descendants'],'UNKNOWN')
                    self.assertEqual(result['status'],'UNKNOWN')
                    self.assertTrue((Path(folder)/'result.json').is_file())
                finally:__import__('sys').path[:]=original_path

    def test_fixture_cleanup_timeout_stays_unknown_and_targets_its_new_session_only(self):
        proc=Mock(pid=987654);proc.poll.return_value=None
        proc.wait.side_effect=subprocess.TimeoutExpired(['fixture'],5)
        with patch.object(admin.os,'killpg') as kill:
            result=admin.stop_fixture(proc)
        self.assertFalse(result['main_exited']);self.assertEqual(result['status'],'UNKNOWN')
        self.assertEqual(kill.call_args_list[0].args,(987654,signal.SIGTERM))
        self.assertEqual(kill.call_args_list[1].args,(987654,signal.SIGKILL))

    def test_fixture_namespace_plan_has_no_live_repository_home_or_service_mount(self):
        args=admin.fixture_command(Path('/run/TEST'),'print("TEST")')
        self.assertIn('--unshare-pid',args);self.assertIn('--unshare-net',args)
        self.assertNotIn('--unshare-user',args);self.assertIn('--die-with-parent',args)
        self.assertIn('/usr/bin/setpriv',args);self.assertIn('--reuid=1001',args)
        self.assertIn('--bounding-set=-all',args);self.assertIn('--no-new-privs',args)
        self.assertNotIn('--share-net',args);self.assertIn('--remount-ro',args)
        self.assertNotIn('/srv/ai-company/repo',args);self.assertNotIn('/home',args)
        self.assertNotIn('/run/user/1001',args)


class ActualDevelopmentTeardownTests(unittest.TestCase):
    def test_actual_dev_guardian_exception_kills_detached_processes(self):
        from deploy.authority.validate_worker_isolation import PAYLOADS
        with tempfile.TemporaryDirectory(prefix='guardian-exit-DEV-') as folder:
            source=Path(folder);(source/'tests').mkdir()
            (source/'tests/test_detached.py').write_text(PAYLOADS['cancel_detached'])
            profile=DevelopmentProfile();deadline=__import__('time').monotonic()+8
            def stop_after_kernel_child_witness():
                if len(profile.processes)>=4:
                    raise admin.GuardianStopped('TEST_ONLY_DEV_GUARDIAN_INTERRUPTION')
                if __import__('time').monotonic()>deadline:
                    raise ValueError('Missing actual detached fixture witnesses')
            with self.assertRaises(admin.GuardianStopped):
                sandbox.run(source,validate_context=stop_after_kernel_child_witness,_service=profile)
            self.assertTrue(profile.last_cleanup['verified'],profile.last_cleanup)
            self.assertEqual(profile.last_cleanup['worker_uid'],os.getuid())
            self.assertTrue(all(p['pidfd_exited'] for p in profile.last_cleanup['processes']))
            import uuid
            target=ROOT/'_workspace/mvp-worker-final-audit'/('dev-'+uuid.uuid4().hex)
            target.mkdir(parents=True)
            with (target/'guardian-interruption.json').open('x') as f:
                json.dump({'scope':'ACTUAL_DEV_UID_NOT_996','cleanup':profile.last_cleanup,'actual_ai_calls':0},f,indent=2)
            print('DEV guardian interruption:',target/'guardian-interruption.json')


class ActualFrozenFixtureTests(unittest.TestCase):
    def test_frozen_fixture_prepares_with_no_live_stores_then_cleans_up(self):
        with tempfile.TemporaryDirectory(prefix='frozen-fixture-DEV-') as folder:
            base=Path(folder);admin.freeze_fixture(base);(base/'fixture-results').mkdir()
            code="""import sys,os,json,socket
s=socket.socket(fileno=os.dup(0));s.send(b'FROZEN_FIXTURE_IPC');s.close()
null=os.open('/dev/null',os.O_RDONLY);os.dup2(null,0);os.close(null)
sys.path.insert(0,'/fixture-code')
from tests.test_worker_claim_context import local_tests,fixture_locations
t=local_tests.LocalContextDeliveryTests('test_real_context_package_sandbox_receipt_evidence_gate')
try:
 t.setUp();paths=fixture_locations(t);t.delivery().check()
 assert not any(os.path.exists(p) for p in ('/srv','/home','/run'))
 try:open('/fixture-code/harness/worker_channel.py','a')
 except OSError:pass
 else:raise AssertionError('frozen code writable')
 print(json.dumps({'scope':'ACTUAL_DEV_FROZEN_FIXTURE_NOT_UID996','uid':os.getuid(),
       'paths':paths,'net_namespace':os.readlink('/proc/self/ns/net'),
       'fixture_module':local_tests.__file__,'code_readonly':True}),flush=True)
finally:t.doCleanups()
assert all(not os.path.exists(p) for p in paths.values())
print('FIXTURE_CLEANUP_VERIFIED',flush=True)
"""
            a,b=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET)
            b.settimeout(40);b.setsockopt(socket.SOL_SOCKET,socket.SO_PASSCRED,1)
            try:
                proc=subprocess.Popen(admin.fixture_command(base,code,_development=True),stdin=a,stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE,start_new_session=True)
                a.close();packet,anc,_,_=b.recvmsg(128,socket.CMSG_SPACE(12))
                self.assertEqual(packet,b'FROZEN_FIXTURE_IPC')
                import struct
                identity=next(struct.unpack('3i',v) for level,kind,v in anc
                              if level==socket.SOL_SOCKET and kind==socket.SCM_CREDENTIALS)
                self.assertEqual(identity[1],os.getuid())
                out,err=proc.communicate(timeout=40)
                self.assertEqual(proc.returncode,0,err.decode())
                self.assertIn(b'FIXTURE_CLEANUP_VERIFIED',out)
                proof=json.loads(out.splitlines()[0]);self.assertTrue(proof['code_readonly'])
                self.assertNotEqual(proof['net_namespace'],os.readlink('/proc/self/ns/net'))
                self.assertTrue(proof['fixture_module'].startswith('/fixture-code/'))
                import uuid
                target=ROOT/'_workspace/mvp-worker-final-audit'/('cp-'+uuid.uuid4().hex)
                target.mkdir(parents=True)
                with (target/'fixture-isolation.json').open('x') as f:
                    json.dump({'proof':proof,'manifest':admin.FIXTURE_MANIFEST_SHA256,
                        'cleanup':'VERIFIED','actual_ai_calls':0},f,indent=2)
                print('DEV frozen Fixture:',target/'fixture-isolation.json')
            finally:
                a.close();b.close()
                if 'proc' in locals() and proc.poll() is None:
                    proc.kill();proc.communicate(timeout=5)
