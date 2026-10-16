"""DEV-only failure regressions: real subprocess output, no Root/UID996 claim."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from deploy.authority import validate_claim_worker as admin
from harness import worker_channel as wire


class FailureOutputTests(unittest.TestCase):
    def scenario(self, code=None, *, before_start=False, after_unit=False, timeout=False, command=None):
        original=subprocess.Popen
        def start(args, **kwargs):
            if before_start:raise FileNotFoundError('TEST bwrap not installed')
            # Real DEV process; the Root-only privilege path is NOT executed.
            for key in ('user','group','extra_groups','pass_fds'):kwargs.pop(key,None)
            return original(command or ['/usr/bin/python3.12','-I','-S','-c',code],**kwargs)
        def serve(sock, **kwargs):
            kwargs['_diagnostics']['phase']='AWAITING_REQUEST'
            if after_unit:
                kwargs['_diagnostics'].update(unit='ai-verification-'+'d'*32+'.service',
                    phase='EXECUTION_PREPARING',worker_cleanup={'verified':False})
            if timeout:raise admin.GuardianStopped('TEST guardian timeout')
            # Actual EOF on the authenticated SOCK_SEQPACKET path.
            return wire.Channel(sock,1001).receive()
        with tempfile.TemporaryDirectory() as folder:
            path=list(sys.path)
            try:
                with patch.object(admin.os,'getuid',return_value=0),patch.object(admin.os,'geteuid',return_value=0), \
                     patch.object(admin.os,'chown'),patch.object(admin.tempfile,'mkdtemp',return_value=folder), \
                     patch.object(admin,'freeze'),patch.object(admin,'freeze_fixture'), \
                     patch.object(admin.subprocess,'Popen',side_effect=start), \
                     patch.object(wire,'serve_once',side_effect=serve):
                    result=admin.validate(run=True)
                saved=json.loads((Path(folder)/'result.json').read_text())
                self.assertEqual(result,saved)
                self.assertNotEqual(saved['status'],'PASS')
                return saved
            finally:sys.path[:]=path

    def test_pre_exec_failure_is_distinct_and_records_all_empty_streams(self):
        r=self.scenario(before_start=True)
        self.assertEqual(r['status'],'BLOCKED')
        self.assertEqual(r['failure']['type'],'FileNotFoundError')
        self.assertEqual(r['failure_origin_hint'],'EXEC_START_FAILED')
        self.assertIsNone(r['control_exit'])
        self.assertEqual(r['fixture_stderr']['bytes'],0)
        self.assertEqual(r['fixture_cleanup']['descendants'],'NOT_STARTED')

    def test_bwrap_option_rejection_and_setpriv_error_are_retained(self):
        for message in ('bwrap: Unknown option --TEST-invalid','setpriv: setresuid failed: TEST'):
            r=self.scenario(f'import sys;sys.stderr.write({message!r});sys.exit(1)')
            self.assertEqual(r['failure']['type'],'ValueError')
            self.assertIn('disconnected',r['failure']['detail'])
            self.assertIn(message,r['fixture_stderr']['text'])
            self.assertEqual(r['control_exit'],1)
            self.assertEqual(r['failure_origin_hint'],'PRE_PYTHON_BWRAP_OR_SETPRIV')

    def test_installed_bwrap_actually_rejects_bad_option_without_root_or_fixture(self):
        r=self.scenario(command=['/usr/bin/bwrap','--TEST-invalid-option'])
        self.assertEqual(r['control_exit'],1)
        self.assertIn('--TEST-invalid-option',r['fixture_stderr']['text'])
        self.assertNotEqual(r['status'],'PASS')

    def test_python_import_and_argument_failure_keep_original_traceback(self):
        prefix="import sys;print('FIXTURE_STAGE=PYTHON_STARTED',file=sys.stderr,flush=True);"
        for code, expected in (("import TEST_nonexistent_fixture",'ModuleNotFoundError'),
                               ("(lambda fd: None)(1,output_root='/TEST')",'TypeError')):
            r=self.scenario(prefix+code)
            self.assertIn(expected,r['fixture_stderr']['text'])
            self.assertIn('Traceback',r['fixture_stderr']['text'])
            self.assertEqual(r['control_exit'],1)
            self.assertEqual(r['fixture_last_stage'],'PYTHON_STARTED')

    def test_early_exit_zero_and_socket_loss_are_never_success(self):
        r=self.scenario("import sys;print('TEST fixture early exit',file=sys.stderr)")
        self.assertEqual(r['control_exit'],0)
        self.assertTrue(r['fixture_process_exited'])
        self.assertEqual(r['fixture_cleanup']['descendants'],'UNKNOWN')
        self.assertEqual(r['status'],'UNKNOWN')
        self.assertEqual(r['worker_unit_state'],'NOT_REQUESTED')
        self.assertIn('TEST fixture early exit',r['fixture_stderr']['text'])

    def test_after_worker_start_and_result_channel_loss_keeps_unknown(self):
        r=self.scenario("import sys;sys.stderr.write('TEST result transmission lost')",after_unit=True)
        self.assertEqual(r['status'],'UNKNOWN')
        self.assertEqual(r['worker_unit_state'],'PREPARED_OR_STARTED')
        self.assertFalse(r['guardian_diagnostics']['worker_cleanup']['verified'])
        self.assertIn('TEST result transmission lost',r['fixture_stderr']['text'])

    def test_guardian_timeout_still_collects_output_after_bounded_cleanup(self):
        r=self.scenario("import sys;sys.stderr.write('TEST before guardian timeout');sys.stderr.flush()",timeout=True)
        self.assertEqual(r['failure']['type'],'GuardianStopped')
        self.assertTrue(r['fixture_process_exited'])
        self.assertIn('TEST before guardian timeout',r['fixture_stderr']['text'])

    def test_output_bound_and_redaction_preserve_error_tail(self):
        r=self.scenario("import sys;sys.stdout.write('x'*140000);sys.stderr.write('password=TEST-secret /root/private/example Traceback TEST')")
        self.assertTrue(r['fixture_stdout']['truncated'])
        self.assertLess(len(r['fixture_stdout']['text']),132000)
        self.assertEqual(r['status'],'UNKNOWN')
        self.assertNotIn('TEST-secret',r['fixture_stderr']['text'])
        self.assertNotIn('/root/private',r['fixture_stderr']['text'])
        self.assertIn('Traceback TEST',r['fixture_stderr']['text'])


class NamespaceWitnessTests(unittest.TestCase):
    def test_real_dev_bwrap_namespace_init_and_children_exit(self):
        # No canonical fixtures/AI/DBs needed. Uses only this UID's userns.
        with tempfile.TemporaryDirectory() as folder,tempfile.TemporaryFile() as info:
            base=Path(folder);(base/'fixture-code').mkdir();(base/'fixture-results').mkdir()
            code="import time;time.sleep(20)"
            proc=subprocess.Popen(admin.fixture_command(base,code,_development=True,info_fd=info.fileno()),
                stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,
                pass_fds=(info.fileno(),),start_new_session=True)
            witness=admin.observe_fixture(proc,info)
            cleanup=admin.stop_fixture(proc,witness)
            _,err=proc.communicate(timeout=5)
            self.assertEqual(witness[0]['status'],'OBSERVED',err.decode())
            self.assertTrue(cleanup['main_exited'])
            self.assertEqual(cleanup['descendants'],'VERIFIED_NAMESPACE_TERMINATED',cleanup)
            self.assertTrue(cleanup['namespace_init_pidfd_exited'])

    def test_main_exit_without_child_witness_is_unknown(self):
        proc=subprocess.Popen(['/usr/bin/true'],start_new_session=True);proc.wait(timeout=5)
        r=admin.stop_fixture(proc)
        self.assertTrue(r['main_exited']);self.assertEqual(r['status'],'UNKNOWN')
        self.assertEqual(r['descendants'],'UNKNOWN')

    def test_missing_or_unrelated_pid_witness_is_not_trusted_or_signalled(self):
        proc=subprocess.Popen(['/usr/bin/true'],start_new_session=True);proc.wait(timeout=5)
        with tempfile.TemporaryFile() as info:
            proof,handles=admin.observe_fixture(proc,info)
            self.assertEqual(proof['status'],'UNKNOWN');self.assertFalse(handles)
        with tempfile.TemporaryFile() as info:
            info.write(json.dumps({'child-pid':os.getpid()}).encode());info.flush()
            proof,handles=admin.observe_fixture(proc,info)
            self.assertEqual(proof['status'],'UNKNOWN');self.assertFalse(handles)


class FrozenTemporaryDirectoryTests(unittest.TestCase):
    def test_nonwritable_private_tmp_reproduces_eof_then_fixed_tmp_reaches_real_request(self):
        """Root0755/nonowner write denial reproduced as DEV0555/no capabilities.

        NOT a Root/setpriv run. Both tests use the real frozen fixture. The
        only differing sandbox permission is /tmp; never weaken host paths.
        """
        for mode in ('0555','1777'):
            with self.subTest(mode=mode),tempfile.TemporaryDirectory() as folder, \
                 tempfile.TemporaryFile() as out,tempfile.TemporaryFile() as err, \
                 tempfile.TemporaryFile() as info:
                base=Path(folder);admin.freeze_fixture(base);(base/'fixture-results').mkdir()
                code="""import os,sys
fd=os.dup(0);null=os.open('/dev/null',os.O_RDONLY);os.dup2(null,0);os.close(null)
assert int(next(l.split(':')[1].strip() for l in open('/proc/self/status') if l.startswith('CapEff:')),16)==0
print('TMP_WRITABLE='+str(os.access('/tmp',os.W_OK)),file=sys.stderr,flush=True)
sys.path.insert(0,'/fixture-code')
from tests.test_worker_claim_context import administrator_scenario
administrator_scenario(fd,output_root='/results')
"""
                args=admin.fixture_command(base,code,_development=True,info_fd=info.fileno())
                index=args.index('--tmpfs');self.assertEqual(args[index-2:index],['--perms','1777'])
                args[index-1]=mode
                a,b=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET)
                proc=subprocess.Popen(args,stdin=b,stdout=out,stderr=err,pass_fds=(info.fileno(),),start_new_session=True)
                b.close();witness=admin.observe_fixture(proc,info)
                try:
                    channel=wire.Channel(a,os.getuid())
                    if mode=='0555':
                        with self.assertRaisesRegex(ValueError,'disconnected'):channel.receive()
                    else:
                        request=channel.receive()
                        self.assertEqual(request['package']['task_id'],1)
                        self.assertTrue(request['package']['execution_id'].startswith('ec_'))
                        wire.validate_request(request)
                finally:
                    # No Root response is forged, and no Worker is requested.
                    a.close()
                    try:proc.wait(timeout=8)
                    finally:cleanup=admin.stop_fixture(proc,witness)
                stderr=admin.capture_output(err)['text']
                self.assertEqual(proc.returncode,1)  # no Root/Worker => no success
                if mode=='0555':
                    self.assertIn('TMP_WRITABLE=False',stderr)
                    self.assertIn('No usable temporary directory found',stderr)
                else:
                    self.assertIn('TMP_WRITABLE=True',stderr)
                    self.assertNotIn('No usable temporary directory found',stderr)
                self.assertEqual(cleanup['descendants'],'VERIFIED_NAMESPACE_TERMINATED',cleanup)
                import uuid
                target=Path(__file__).resolve().parents[1]/'_workspace/mvp-worker-ipc'/('dev-'+uuid.uuid4().hex)
                target.mkdir(parents=True)
                with (target/'tmp-permission.json').open('x') as f:
                    json.dump({'scope':'ACTUAL_DEV_UID_NOT_ROOT_OR_996','uid':os.getuid(),
                        'private_tmp_mode':mode,'stderr':stderr,'cleanup':cleanup,
                        'first_request_received':mode=='1777','worker_started':False,
                        'root_admin_e2e':'NOT_RUN','actual_ai_calls':0},f,indent=2)
                print('DEV IPC temporary-directory proof:',target/'tmp-permission.json')


class PrivateMountParentTests(unittest.TestCase):
    def test_explicit_private_parents_precede_readonly_mounts_without_boundary_changes(self):
        args=admin.fixture_command(Path('/run/TEST'),'print("TEST")')
        first_mount=args.index('--ro-bind')
        for directory in ('/usr','/lib64'):
            index=next(i for i in range(len(args)-1) if args[i:i+2]==['--dir',directory])
            self.assertEqual(args[index-2:index],['--perms','0755'])
            self.assertLess(index,first_mount)
        self.assertLess(args.index('/usr'),args.index('/lib64'))
        index=args.index('--tmpfs')
        self.assertEqual(args[index-2:index+2],['--perms','1777','--tmpfs','/tmp'])
        for flag in ('--unshare-pid','--unshare-net','--unshare-ipc','--unshare-uts',
                     '--die-with-parent','--cap-drop','--remount-ro','--no-new-privs',
                     '--reuid=1001','--regid=1001','--clear-groups','--bounding-set=-all'):
            self.assertIn(flag,args)
        self.assertEqual([args[i+1] for i,v in enumerate(args) if v=='--cap-add'],
                         ['CAP_SETUID','CAP_SETGID','CAP_SETPCAP'])
        self.assertNotIn('--unshare-user',args)  # Root SCM_CREDENTIALS remains UID0.
        self.assertNotIn('--share-net',args)

    def test_actual_dev_python_sqlite_and_boundaries_with_umask077(self):
        """Actual DEV UID1001; not Root setpriv or actual Worker996 proof."""
        code="""import os,json,socket,sqlite3,tempfile,time
status=dict(l.split(':',1) for l in open('/proc/self/status') if ':' in l)
assert os.getuid()==os.geteuid()==1001 and os.getgid()==1001
assert int(status['CapEff'].strip(),16)==0 and status['NoNewPrivs'].strip()=='1'
modes={p:os.stat(p).st_mode & 0o7777 for p in ('/usr','/lib64','/tmp')}
assert modes=={'/usr':0o755,'/lib64':0o755,'/tmp':0o1777},modes
assert not any(os.path.exists(p) for p in ('/srv','/home','/run'))
with tempfile.TemporaryDirectory(dir='/tmp') as d:
 db=sqlite3.connect(d+'/temporary.db')
 db.execute('create table test(value text)');db.execute("insert into test values('TEST')");db.commit()
 assert db.execute('select value from test').fetchone()==('TEST',);db.close()
try:open('/fixture-code/canary.txt','a')
except OSError:pass
else:raise AssertionError('Frozen source must remain read-only')
try:socket.create_connection(('127.0.0.1',HOST_TEST_PORT),timeout=.3).close()
except OSError:pass
else:raise AssertionError('Private network reached host listener')
print(json.dumps({'scope':'ACTUAL_DEV_UID1001_NOT_ROOT_OR_996','uid':os.getuid(),
 'modes':modes,'sqlite':'PASS','source_read_only':True,'host_paths_absent':True,
 'host_network_denied':True,'effective_capabilities':0,'no_new_privs':True,
 'namespaces':{n:os.readlink('/proc/self/ns/'+n) for n in ('pid','net','ipc','uts')},
 'actual_ai_calls':0}),flush=True)
time.sleep(.2)
"""
        with tempfile.TemporaryDirectory() as folder,tempfile.TemporaryFile() as info, \
             tempfile.TemporaryFile() as out,tempfile.TemporaryFile() as err, \
             socket.socket() as host:
            base=Path(folder);(base/'fixture-code').mkdir();(base/'fixture-results').mkdir()
            (base/'fixture-code/canary.txt').write_text('TEST_ONLY')
            host.bind(('127.0.0.1',0));host.listen(1)
            code=code.replace('HOST_TEST_PORT',str(host.getsockname()[1]))
            proc=subprocess.Popen(admin.fixture_command(base,code,_development=True,info_fd=info.fileno()),
                stdin=subprocess.DEVNULL,stdout=out,stderr=err,pass_fds=(info.fileno(),),
                start_new_session=True,umask=0o077)
            witness=admin.observe_fixture(proc,info)
            try:proc.wait(timeout=10)
            finally:cleanup=admin.stop_fixture(proc,witness)
            stderr=admin.capture_output(err)
            self.assertEqual(proc.returncode,0,stderr['text'])
            proof=json.loads(admin.capture_output(out)['text'])
            for name,value in proof['namespaces'].items():
                self.assertNotEqual(value,os.readlink('/proc/self/ns/'+name))
            self.assertEqual(cleanup['descendants'],'VERIFIED_NAMESPACE_TERMINATED',cleanup)
            import uuid
            target=Path(__file__).resolve().parents[1]/'_workspace/mvp-bwrap-parents'/('dev-'+uuid.uuid4().hex)
            target.mkdir(parents=True)
            with (target/'mount-contract.json').open('x') as f:
                json.dump({'proof':proof,'child_umask':'0077','cleanup':cleanup,'stderr':stderr,
                           'root_native_setup':'NOT_RUN','canonical_uid996_e2e':'NOT_RUN'},f,indent=2)
            print('DEV explicit private mount parents:',target/'mount-contract.json')

    def test_missing_or_wrong_worker_cleanup_cannot_promote_pass(self):
        a,b=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET)
        self.addCleanup(a.close);self.addCleanup(b.close)
        transport=wire.WorkerChannel(a)
        for proof in (None,{}, {'verified':False,'worker_uid':996,'worker_gid':988}):
            # Packet-only unit regression, never an actual UID996 attestation.
            value={'status':'PASS','context_receipt':{'context_received':'CTX'},'worker_cleanup':proof}
            with patch.object(transport.channel,'send'),patch.object(transport.channel,'receive',return_value={
                    'kind':'result','request_sha256':'REQ','result':value}):
                result=transport.exchange({'request_sha256':'REQ'},'CTX',lambda:False,lambda:None)
            self.assertEqual(result['status'],'UNKNOWN')
            self.assertFalse(result['normal_task_completion'])
