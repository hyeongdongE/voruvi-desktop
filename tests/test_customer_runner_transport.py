"""Real loopback TLS and separate DEV process. Not another physical host.

The TEST TLS terminator never exposes a listener outside 127.0.0.1. No customer
credentials, Provider calls, trusted remote PASS or mock Review are used.
"""
import json
import os
from pathlib import Path
import ssl
import subprocess
import sys
import threading
import time
import unittest
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer

from harness.customer_runner import Runner,State
from tests import test_customer_runner as runner_tests


class CustomerRunnerTransportTests(runner_tests.local_tests.ManagedFixture,unittest.TestCase):
    request=runner_tests.CustomerRunnerTests.request;login=runner_tests.CustomerRunnerTests.login;context=runner_tests.CustomerRunnerTests.context
    body=runner_tests.CustomerRunnerTests.body;prepare=runner_tests.CustomerRunnerTests.prepare;report=runner_tests.CustomerRunnerTests.report
    native=runner_tests.CustomerRunnerTests.native;command=runner_tests.CustomerRunnerTests.command;pair_device=runner_tests.CustomerRunnerTests.pair_device
    delegate=runner_tests.CustomerRunnerTests.delegate;assignment=runner_tests.CustomerRunnerTests.assignment;finished=runner_tests.CustomerRunnerTests.finished
    stop_workers=runner_tests.CustomerRunnerTests.stop_workers;slow_task=runner_tests.CustomerRunnerTests.slow_task

    def setUp(self):
        self.ca=None
        runner_tests.CustomerRunnerTests.setUp(self)

    def trace(self,kind,value):
        import tempfile
        root=Path(__file__).resolve().parents[1]/'_workspace/mvp-runner-validation'
        root.mkdir(parents=True,exist_ok=True)
        folder=Path(tempfile.mkdtemp(prefix=kind+'-',dir=root))
        with (folder/'trace.json').open('x') as stream:
            json.dump({'scope':'SAME_HOST_TEST_NOT_CUSTOMER_HOST_OR_PROVIDER','kind':kind,**value},stream,indent=2)
        print('Runner validation trace: '+str(folder),flush=True)

    def cli(self,action,*args,input=None,wait=True,check=True):
        cmd=[sys.executable,'-m','harness.customer_runner',action,'--state',str(self.state),*args]
        env=dict(os.environ)
        if self.ca:env['SSL_CERT_FILE']=str(self.ca)
        if not wait:return subprocess.Popen(cmd,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        result=subprocess.run(cmd,env=env,input=input,text=True,capture_output=True,timeout=25)
        if check:self.assertEqual(result.returncode,0,result.stderr)
        return result

    def tls(self):
        folder=Path(self.tmp.name);cert=folder/'TEST-localhost.pem';key=folder/'TEST-localhost.key'
        made=subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1',
            '-keyout',str(key),'-out',str(cert),'-subj','/CN=localhost',
            '-addext','subjectAltName=DNS:localhost'],capture_output=True,timeout=15)
        self.assertEqual(made.returncode,0,'TEST certificate generation failed')
        self.outage=threading.Event();self.redirect=threading.Event();self.paths=[];self.tls_versions=set()
        outer=self
        class Proxy(BaseHTTPRequestHandler):
            def log_message(self,*args):pass  # No headers, bodies or credentials in logs.
            def do_POST(self):
                outer.paths.append(self.path)
                outer.tls_versions.add(self.connection.version())
                if outer.outage.is_set():self.send_error(503);return
                if outer.redirect.is_set():
                    self.send_response(302);self.send_header('Location','https://attacker.invalid/');self.end_headers();return
                if not self.path.startswith('/api/local-runner/'):
                    self.send_error(404);return
                length=int(self.headers.get('Content-Length','0'))
                if length>16384:self.send_error(413);return
                conn=HTTPConnection('127.0.0.1',outer.fixture.server.server_port,timeout=5)
                try:
                    conn.request('POST',self.path,self.rfile.read(length),
                        {'Content-Type':'application/json','Authorization':self.headers.get('Authorization','')})
                    response=conn.getresponse();data=response.read()
                    self.send_response(response.status);self.send_header('Content-Type','application/json')
                    self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
                finally:conn.close()
        server=ThreadingHTTPServer(('127.0.0.1',0),Proxy)
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.minimum_version=ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(cert,key);server.socket=ctx.wrap_socket(server.socket,server_side=True)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        self.addCleanup(lambda:(server.shutdown(),server.server_close(),thread.join(timeout=2)))
        self.ca=cert;self.tls_origin=f'https://localhost:{server.server_port}'
        state=State(self.state);config=state.read('connection.json');config['server']=self.tls_origin;state.write('connection.json',config)

    def test_real_tls_pairing_isolated_process_result_and_untrusted_gate(self):
        self.tls();self.pair_device();self.delegate()
        before=self.fixture.f.customer.root.joinpath('app.py').read_bytes()
        result=self.cli('run','--once');self.assertEqual(json.loads(result.stdout)['status'],'RECORDED')
        self.assertEqual(self.finished()['outcome'],'TEST_PASS')
        self.assertEqual(before,self.fixture.f.customer.root.joinpath('app.py').read_bytes())
        from harness import gate
        self.assertFalse(gate.evaluate(self.fixture.f.conn,self.tid,self.root).ok)
        self.assertEqual(self.report()['execution_trust'],'UNATTESTED_CUSTOMER_RUNNER')
        for suffix in ('exchange','poll','start','lease','result'):self.assertIn('/api/local-runner/'+suffix,self.paths)
        self.trace('tls-positive',{'tls_versions':sorted(self.tls_versions),'report':self.report(),'job':self.finished(),
            'gate':self.fixture.adapter.detail(self.auth,self.pid,self.tid)['verification']['assurance']['gate']})

    def test_untrusted_tls_and_hostname_mismatch_fail_before_credentials(self):
        self.tls()
        self.ca=None
        result=self.cli('pair',input='TEST-code-not-a-credential\n',check=False)
        self.assertNotEqual(result.returncode,0);self.assertEqual(self.paths,[])
        self.ca=Path(self.tmp.name)/'TEST-localhost.pem'
        state=State(self.state);config=state.read('connection.json')
        config['server']=self.tls_origin.replace('localhost','127.0.0.1');state.write('connection.json',config)
        result=self.cli('pair',input='TEST-code-not-a-credential\n',check=False)
        self.assertNotEqual(result.returncode,0);self.assertEqual(self.paths,[])

    def test_tls_redirect_never_forwards_credentials(self):
        self.tls();self.pair_device();self.redirect.set()
        result=self.cli('run','--once',check=False)
        self.assertNotEqual(result.returncode,0)
        self.assertNotIn(self.token,result.stdout+result.stderr)
        self.assertTrue(all(path.startswith('/api/local-runner/') for path in self.paths))

    def test_network_loss_and_restart_resubmit_result_without_reexecution(self):
        self.slow_task();self.tls();self.pair_device();self.delegate()
        child=self.cli('run','--once',wait=False);self.addCleanup(lambda:child.poll() is None and child.kill())
        job=next(iter(self.fixture.adapter.runners.jobs.values()))
        deadline=time.monotonic()+8
        while time.monotonic()<deadline and not job.started:time.sleep(.05)
        self.assertTrue(job.started);time.sleep(.2);self.outage.set()
        out,err=child.communicate(timeout=10);self.assertNotEqual(child.returncode,0)
        self.assertNotIn(self.token,out+err);self.assertNotIn(self.device_secret,out+err)
        journal=State(self.state).read('execution_'+job.packet['execution_id']+'.json')
        self.assertEqual(journal['state'],'RESULT');self.assertNotEqual(journal['report']['status'],'PASS')
        self.outage.clear()
        self.assertEqual(json.loads(self.cli('run','--once').stdout)['status'],'RECORDED')
        self.finished();self.assertNotEqual(self.report()['status'],'PASS')
        self.assertEqual(self.fixture.f.conn.execute('SELECT COUNT(*) FROM execution_claims').fetchone()[0],1)
        self.trace('network-reconnect',{'report':self.report(),'claims':1,'native_restart':'RESULT_RESUBMITTED_NOT_REEXECUTED'})

    def test_provider_preparation_rechecks_real_context_but_never_launches(self):
        self.pair_device();self.delegate();packet=self.assignment()
        runner=Runner(State(self.state))
        for provider in ('claude','codex'):
            value=runner.prepare_provider(packet,provider)
            self.assertFalse(value['launch_allowed']);self.assertEqual(value['authentication_status'],'NOT_PROBED')
            self.assertEqual(value['task_input']['context_sha256'],packet['context_sha256'])
            self.assertNotIn(packet['context'],json.dumps(value))
        from tests.test_managed_knowledge import selected
        from urllib.error import HTTPError
        old=self.store.view()['notes'][0];self.write([selected(content='# New Knowledge',base=old)])
        self.assertRaises((HTTPError,ValueError),runner.prepare_provider,packet,'claude')

    def test_trusted_rerun_uses_new_approved_version_not_imported_device_pass(self):
        import uuid
        from harness import gate
        from harness.dispatcher import ReadyTaskDispatcher
        self.pair_device();self.delegate();self.cli('run','--once');self.finished()
        parent=self.tid;old=self.report();self.assertNotIn('test',gate.evaluate(self.fixture.f.conn,parent,self.root).evidence)
        self.login(scopes=['auth.read','knowledge.manage','harness.task.start','harness.task.create'])
        self.auth=self.fixture.auth.store.authenticate(self.cookie.split('=',1)[1])
        code,project,_=self.request('GET',f'/api/verification/projects/{self.pid}');self.assertEqual(code,200)
        body={'idempotency_key':'rerun_'+uuid.uuid4().hex,'expected_revision':project['expected_revision'],
            'instruction':'Independently rerun exact committed tests','criteria':['VALUE equals 1'],
            'target_commit':old['contract']['target_commit'],'parent_task_id':parent}
        code,new,_=self.request('POST',f'/api/verification/projects/{self.pid}/drafts',body);self.assertEqual(code,201,new)
        self.tid=new['task_id'];item=new['contract']
        self.assertEqual(item['version'],old['contract']['version']+1)
        code,approved,_=self.request('POST',f'/api/verification/projects/{self.pid}/tasks/{self.tid}/approve',
            {'idempotency_key':'approve_'+uuid.uuid4().hex,'expected_revision':item['contract_hash'],'max_micros':0,'project_limit_micros':0})
        self.assertEqual(code,200,approved)
        self.path=f'/api/verification/projects/{self.pid}/knowledge/tasks/{self.tid}/context'
        code,prepared,_=self.prepare();self.assertEqual(code,200,prepared)
        code,queued,_=self.request('POST',f'/api/verification/projects/{self.pid}/tasks/{self.tid}/request',
            {'idempotency_key':'request_'+uuid.uuid4().hex,'expected_revision':item['contract_hash']})
        self.assertEqual(code,200,queued)
        delivery=self.fixture.adapter.local_context_delivery(self.auth,self.pid,self.tid,context_id=prepared['context_id'],consent=True)
        outcome=ReadyTaskDispatcher(self.root,local_context_delivery=delivery).dispatch_once(task_id=self.tid)
        self.assertEqual(outcome.outcome,'TEST_PASS')
        verdict=gate.evaluate(self.fixture.f.conn,self.tid,self.root)
        self.assertIn('test',verdict.evidence);self.assertNotIn('review',verdict.evidence);self.assertFalse(verdict.ok)
        reports=[json.loads(p.read_text()) for p in (self.root/'_workspace/verification').glob('*.json')]
        current=next(r for r in reports if r['task_id']==self.tid)
        self.assertNotEqual(current['claim_id'],old['claim_id'])
        self.assertNotEqual(current.get('execution_trust'),'UNATTESTED_CUSTOMER_RUNNER')
        self.assertEqual(current['contract']['target_commit'],old['contract']['target_commit'])
        self.trace('trusted-rerun',{'remote_report':old,'trusted_report':current,
            'gate':self.fixture.adapter.detail(self.auth,self.pid,self.tid)['verification']['assurance']['gate']})

    def test_explicit_cli_diagnostic_is_local_only_and_never_requests_work(self):
        import hashlib
        self.tls()
        # Actual native fixture process, NOT the installed Claude/Codex client.
        binary=Path(self.tmp.name)/'TEST-native-diagnostic'
        binary.write_text('#!'+sys.executable+'\nimport sys\n'
            'assert sys.argv[1:] in (["--version"],["auth","status"])\n'
            'print("2.1.268 (Claude Code)" if sys.argv[1:]==["--version"] else '
            '\'{"loggedIn":false,"authMethod":"none","email":"SECRET-TEST"}\')\n'
            'sys.exit(0 if sys.argv[1:]==["--version"] else 1)\n')
        binary.chmod(0o700)
        done=self.cli('diagnose-provider','--provider','claude','--binary',str(binary),
            '--expected-sha256',hashlib.sha256(binary.read_bytes()).hexdigest(),'--consent-local-probe')
        value=json.loads(done.stdout)
        self.assertEqual(value['diagnostic']['authentication'],'REAUTHENTICATION_REQUIRED')
        self.assertNotIn('SECRET-TEST',done.stdout);self.assertFalse(value['launch_allowed'])
        self.assertEqual(self.paths,[])  # Count traffic from the actual CLI process.


class CustomerProviderPreparationTests(unittest.TestCase):
    def test_existing_adapters_do_not_invoke_cli_or_auth_during_preparation(self):
        from unittest.mock import patch
        from supervisor.adapters.claude_code import ClaudeCodeAdapter
        from supervisor.adapters.codex import CodexAdapter
        for adapter in (ClaudeCodeAdapter(),CodexAdapter()):
            with patch('subprocess.run',side_effect=AssertionError('No Provider calls')):
                value=adapter.prepare_customer_local()
            self.assertFalse(value['launch_allowed']);self.assertFalse(value['automatic_api_fallback'])
            self.assertEqual(value['binary']['status'],'NOT_SELECTED')

    def test_executable_hash_is_observation_not_vendor_or_auth_proof(self):
        import tempfile
        from supervisor.adapters.base import prepare_customer_local
        with tempfile.TemporaryDirectory(prefix='TEST-cli-inspection-') as folder:
            path=Path(folder)/'TEST-not-a-vendor-client';path.write_text('#!/bin/false\n');path.chmod(0o700)
            value=prepare_customer_local('claude',binary=path)
            self.assertEqual(value['binary']['status'],'PRESENT_UNVERIFIED')
            self.assertEqual(value['binary']['vendor_origin'],'NOT_VERIFIED');self.assertFalse(value['launch_allowed'])
            path.chmod(0o600);self.assertRaises(ValueError,prepare_customer_local,'claude',binary=path)
            self.assertRaises(ValueError,prepare_customer_local,'codex',binary=Path('relative'))

    def test_cli_inspection_never_connects_or_claims_installed_means_authenticated(self):
        import tempfile
        from unittest.mock import patch
        with tempfile.TemporaryDirectory(prefix='TEST-cli-state-') as folder:
            state=State(Path(folder)/'private');state.write('connection.json',{'server':'https://invalid.example'})
            from harness.customer_runner import main
            import io
            from contextlib import redirect_stdout
            out=io.StringIO()
            with patch('subprocess.run',side_effect=AssertionError('No execution')),redirect_stdout(out):
                self.assertEqual(main(['inspect-provider','--state',str(state.root),'--provider','codex']),0)
            value=json.loads(out.getvalue());self.assertEqual(value['authentication_status'],'NOT_PROBED')
            self.assertFalse(value['credentials_to_server'])

