"""Separate DEV device process + actual outbound HTTP + real OS sandbox.

No live customer computer, Provider, mock Review or promoted trusted Test.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
import uuid
import hashlib
from http.client import HTTPConnection
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from tests import test_local_context_delivery as local_tests
from web_control_plane.operator_auth import RUNNER_SCOPE, AuthenticationError
from harness import verification_contract as contract, gate
from harness.customer_runner import State, Runner


class CustomerRunnerTests(local_tests.ManagedFixture,unittest.TestCase):
    request=local_tests.LocalContextDeliveryTests.request
    login=local_tests.LocalContextDeliveryTests.login
    context=local_tests.LocalContextDeliveryTests.context
    body=local_tests.LocalContextDeliveryTests.body
    prepare=local_tests.LocalContextDeliveryTests.prepare
    report=local_tests.LocalContextDeliveryTests.report
    def setUp(self):
        local_tests.LocalContextDeliveryTests.setUp(self)
        self.fixture.auth.store._canonical_root=self.root
        registry=json.loads(self.fixture.auth.registry_path.read_text())
        for principal in registry['principals']:principal['allowed_scopes'].append(RUNNER_SCOPE)
        self.fixture.auth.registry_path.write_text(json.dumps(registry))
        self.tmp=tempfile.TemporaryDirectory(prefix='TEST-customer-runner-');self.addCleanup(self.tmp.cleanup)
        self.state=Path(self.tmp.name)/'device';self.origin=f'http://127.0.0.1:{self.fixture.server.server_port}'
        result=self.cli('init','--server',self.origin,'--project',str(self.pid),'--project-root',str(self.fixture.f.customer.root),'--owner','company-test/human_founder')
        self.request_value=json.loads(result.stdout)
        self.device_secret=State(self.state).read('connection.json')['device_secret']
        self.runner_id=self.request_value['runner_id'];self.token=None
        self.addCleanup(self.stop_workers)

    def stop_workers(self):
        for job in self.fixture.adapter.runners.jobs.values():
            if not job.finished:job.disconnect()
            job.worker.join(timeout=5)

    def cli(self,action,*args,input=None,wait=True):
        cmd=[sys.executable,'-m','harness.customer_runner',action,'--state',str(self.state),*args]
        if not wait:return subprocess.Popen(cmd,cwd=Path(__file__).resolve().parents[1],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        result=subprocess.run(cmd,cwd=Path(__file__).resolve().parents[1],input=input,text=True,capture_output=True,timeout=25)
        self.assertEqual(result.returncode,0,result.stderr);return result

    def native(self,action,body,token=None,origin=None):
        conn=HTTPConnection('127.0.0.1',self.fixture.server.server_port,timeout=8)
        headers={'Content-Type':'application/json'}
        if token or self.token:headers['Authorization']='Bearer '+(token or self.token)
        if origin:headers['Origin']=origin
        conn.request('POST','/api/local-runner/'+action,json.dumps(body),headers)
        response=conn.getresponse();value=json.loads(response.read());code=response.status;conn.close()
        return code,value

    def command(self,action,**extra):
        body={'idempotency_key':'runner_'+uuid.uuid4().hex,'expected_revision':contract.digest(extra),**extra}
        return self.request('POST',f'/api/verification/projects/{self.pid}/runners/{action}',body)

    def pair_device(self):
        code,value,_=self.command('pair',consent=True,runner_request=self.request_value)
        self.assertEqual(code,200,value);self.pair_code=value['exchange_code']
        output=json.loads(self.cli('pair',input=self.pair_code+'\n').stdout)
        self.assertEqual(output['runner_id'],self.runner_id)
        self.token=State(self.state).read('connection.json')['credential']
        self.assertNotEqual(self.token,self.pair_code)
        self.assertEqual(self.native('poll',{})[0],200)
        code,value,_=self.prepare();self.assertEqual(code,200,value);self.context_id=value['context_id']
        return value

    def delegate(self):
        value=self.context()
        code,result,_=self.command('request',task_id=self.tid,runner_id=self.runner_id,
            context_id=self.context_id,consent=True,expected_revision=value['contract_hash'])
        self.assertEqual(code,200,result);return result

    def assignment(self):
        deadline=time.monotonic()+8
        while time.monotonic()<deadline:
            code,value=self.native('poll',{});self.assertEqual(code,200,value)
            if value['status']=='ASSIGNED':return value['package']
            time.sleep(.1)
        self.fail('Canonical Dispatcher did not deliver package')

    def finished(self):
        deadline=time.monotonic()+10
        while time.monotonic()<deadline:
            code,value,_=self.request('GET',f'/api/verification/projects/{self.pid}/runners')
            self.assertEqual(code,200,value)
            if value['jobs'] and value['jobs'][0]['finished']:return value['jobs'][0]
            time.sleep(.1)
        self.fail('Canonical worker did not finish')

    def test_device_real_subprocess_pair_execute_report_and_unchanged_gate(self):
        self.pair_device();self.delegate()
        output=json.loads(self.cli('run','--once').stdout)
        self.assertEqual(output['status'],'RECORDED')
        job=self.finished();self.assertEqual(job['outcome'],'TEST_PASS',job)
        self.assertTrue(job['evidence_id'].startswith('ev_'))
        report=self.report();self.assertEqual(report['execution_trust'],'UNATTESTED_CUSTOMER_RUNNER')
        self.assertEqual(report['status'],'PASS');self.assertEqual(report['customer_test_counts']['tests'],1)
        self.assertEqual(report['context_delivery']['runner_id'],self.runner_id)
        self.assertFalse(gate.evaluate(self.fixture.f.conn,self.tid,self.root).ok)
        self.assertNotIn('test',gate.evaluate(self.fixture.f.conn,self.tid,self.root).evidence)
        self.assertFalse(self.native('poll',{})[1].get('package'))
        self.assertEqual(self.fixture.f.conn.execute('SELECT COUNT(*) FROM execution_claims').fetchone()[0],1)

    def test_pairing_needs_device_secret_not_just_stolen_code_or_browser_exchange(self):
        code,value,_=self.command('pair',consent=True,runner_request=self.request_value);self.assertEqual(code,200,value)
        self.assertEqual(self.request('POST','/api/auth/exchange',{'exchange_code':value['exchange_code']})[0],401)
        for _ in range(3):self.assertEqual(self.native('exchange',{'pairing_code':value['exchange_code'],'device_secret':'x'*43})[0],401)
        secret=State(self.state).read('connection.json')['device_secret']
        self.assertEqual(self.native('exchange',{'pairing_code':value['exchange_code'],'device_secret':secret})[0],401)

    def test_pairing_expired_and_replay_are_rejected(self):
        self.pair_device()
        self.assertEqual(self.native('exchange',{'pairing_code':self.pair_code,'device_secret':self.device_secret})[0],401)
        # A fresh valid device proof cannot redeem an expired grant.
        other={**self.request_value,'runner_id':'lr_'+uuid.uuid4().hex}
        other['device_hash']=hashlib.sha256((self.device_secret+':'+other['owner']+':'+str(self.pid)+':'+other['runner_id']).encode()).hexdigest()
        code,value,_=self.command('pair',consent=True,runner_request=other);self.assertEqual(code,200,value)
        with patch('web_control_plane.operator_auth._utcnow',return_value=datetime.now(timezone.utc)+timedelta(minutes=6)):
            self.assertEqual(self.native('exchange',{'pairing_code':value['exchange_code'],'device_secret':self.device_secret})[0],401)

    def test_native_scope_cannot_approve_tasks_and_origin_is_not_localhost_trust(self):
        self.pair_device()
        self.assertEqual(self.native('poll',{},origin=self.origin)[0],403)
        original=self.cookie;self.cookie='aicp_operator='+self.token
        self.assertEqual(self.request('GET',f'/api/verification/projects/{self.pid}')[0],403)
        self.cookie=original
        self.assertEqual(self.native('poll',{'command':'rm anything','source_root':'/etc'})[0],409)

    def test_disconnect_blocks_device_and_cross_project_user(self):
        self.pair_device()
        path=f'/api/verification/projects/{self.pid+1}/runners'
        self.assertEqual(self.request('GET',path)[0],403)
        code,value,_=self.command('disconnect',runner_id=self.runner_id);self.assertEqual(code,200,value)
        self.assertEqual(self.native('poll',{})[0],401)

    def test_commit_or_knowledge_change_invalidates_pending_lease(self):
        self.pair_device();self.delegate();packet=self.assignment()
        target={'execution_id':packet['execution_id'],'package_sha256':packet['package_sha256']}
        old=self.store.view()['notes'][0]
        from tests.test_managed_knowledge import selected
        self.write([selected(content='# Changed while remote',base=old)])
        self.assertNotEqual(self.native('start',target)[0],200)
        self.finished()
        self.assertEqual(self.report()['status'],'UNKNOWN')
        self.assertEqual(self.fixture.f.conn.execute('SELECT status FROM execution_budget_reservations').fetchone()[0],'UNKNOWN')
        self.assertNotIn('test',gate.evaluate(self.fixture.f.conn,self.tid,self.root).evidence)

    def test_local_restart_journal_refuses_duplicate_execution(self):
        self.pair_device();self.delegate();packet=self.assignment()
        target={'execution_id':packet['execution_id'],'package_sha256':packet['package_sha256']}
        self.assertEqual(self.native('start',target)[0],200)
        state=State(self.state);state.write('execution_'+packet['execution_id']+'.json',{**target,'state':'STARTED'})
        output=json.loads(self.cli('run','--once').stdout)
        self.assertEqual(output['status'],'RECORDED')
        self.assertEqual(self.finished()['outcome'],'TEST_UNKNOWN')
        self.assertEqual(self.report()['status'],'UNKNOWN')
        self.assertEqual(self.fixture.f.conn.execute('SELECT status FROM execution_budget_reservations').fetchone()[0],'UNKNOWN')

    def test_device_packet_mutation_and_another_project_cannot_run(self):
        self.pair_device();self.delegate();packet=self.assignment();client=Runner(State(self.state))
        altered=json.loads(json.dumps(packet));altered['permissions']['network']=True
        altered['package_sha256']=contract.digest({k:v for k,v in altered.items() if k!='package_sha256'})
        self.assertRaises(ValueError,client.execute,altered)
        altered=json.loads(json.dumps(packet));altered['project_id']+=1
        altered['package_sha256']=contract.digest({k:v for k,v in altered.items() if k!='package_sha256'})
        self.assertRaises(ValueError,client.execute,altered)
        # Stop the pending canonical worker rather than leave a transport thread.
        from harness.verification_execution import cancel
        cancel(self.fixture.f.conn,self.root,self.tid)

    def test_result_retry_is_idempotent_and_different_report_is_rejected(self):
        self.pair_device();self.delegate();packet=self.assignment()
        client=Runner(State(self.state));self.assertEqual(client.execute(packet)['status'],'RECORDED')
        self.finished()
        repeated=Runner(State(self.state)).execute(packet)
        self.assertTrue(repeated['idempotent'])
        journal=State(self.state).read('execution_'+packet['execution_id']+'.json')
        journal['report']['output']='substituted report'
        code,_=self.native('result',{'execution_id':packet['execution_id'],'package_sha256':packet['package_sha256'],'report':journal['report']})
        self.assertEqual(code,409)
        self.assertEqual(self.fixture.f.conn.execute('SELECT COUNT(*) FROM execution_claims').fetchone()[0],1)

    def test_pairing_codes_and_tokens_are_not_stored_in_command_receipts(self):
        self.pair_device()
        with self.fixture.auth.store._connect() as conn:
            texts=[r[0] or '' for r in conn.execute('SELECT result_json FROM command_audit_receipts')]
            self.assertTrue(all(self.pair_code not in t and self.token not in t for t in texts))
        self.assertFalse(State(self.state).read('connection.json').get('device_secret'))
        self.assertEqual(self.state.stat().st_mode&0o777,0o700)
        self.assertEqual((self.state/'connection.json').stat().st_mode&0o777,0o600)

    def test_parent_scope_and_session_revocation_invalidate_device(self):
        self.pair_device()
        with self.fixture.auth.store._connect() as conn:
            conn.execute('UPDATE operator_sessions SET project_ids_json=? WHERE session_id=?',('[]',self.auth.session_id))
        self.assertEqual(self.native('poll',{})[0],403)

    def test_other_customer_device_cannot_read_or_start_task(self):
        # A real independently authenticated human B cannot redeem/access A's
        # device through a cookie or a caller-supplied identity label.
        issued=self.fixture.auth.issue(principal_id='customer_b',company_session_id=self.fixture.f.sid,
            scopes=['auth.read','knowledge.manage','harness.task.start'],project_ids=[self.pid],task_ids=[])
        _,human=self.fixture.auth.store.exchange(issued['exchange_code'])
        device={**self.request_value,'owner':'company-test/customer_b','runner_id':'lr_'+uuid.uuid4().hex}
        secret='TEST-other-device-secret-value-1234567890'
        device['device_hash']=hashlib.sha256((secret+':'+device['owner']+':'+str(self.pid)+':'+device['runner_id']).encode()).hexdigest()
        grant=self.fixture.auth.store.runner_pairing(human,self.pid,device)
        token,_,_=self.fixture.auth.store.runner_exchange(grant['exchange_code'],secret)
        self.pair_device();self.delegate();packet=self.assignment()
        self.assertEqual(self.native('poll',{},token=token)[1]['status'],'IDLE')
        self.assertEqual(self.native('start',{'execution_id':packet['execution_id'],'package_sha256':packet['package_sha256']},token=token)[0],403)

    def test_local_commit_change_refuses_execution_without_arbitrary_path_fallback(self):
        self.pair_device();self.delegate();packet=self.assignment()
        self.fixture.f.customer.write('app.py','VALUE=999\n')
        self.assertRaises(ValueError,Runner(State(self.state)).execute,packet)
        self.assertFalse((self.state/('execution_'+packet['execution_id']+'.json')).exists())

    def slow_task(self):
        from tests.test_verification_execution import test_source,profiled_task
        test_source(self.fixture.f,'import unittest,time\nclass Slow(unittest.TestCase):\n def test_wait(self): time.sleep(5)\n')
        self.tid=profiled_task(self.fixture.f);self.fixture.f.approve(self.tid,cap=0,limit=0)
        self.path=f'/api/verification/projects/{self.pid}/knowledge/tasks/{self.tid}/context'

    def test_actual_cancellation_stops_child_and_records_nonpass(self):
        self.slow_task();self.pair_device();self.delegate()
        child=self.cli('run','--once',wait=False);self.addCleanup(lambda:child.poll() is None and child.kill())
        deadline=time.monotonic()+7
        while time.monotonic()<deadline and not next(iter(self.fixture.adapter.runners.jobs.values())).started:time.sleep(.05)
        self.assertTrue(next(iter(self.fixture.adapter.runners.jobs.values())).started)
        time.sleep(.3)
        item=contract.contract(self.fixture.f.conn,self.tid)
        code,_,_=self.request('POST',f'/api/verification/projects/{self.pid}/tasks/{self.tid}/cancel',
            {'idempotency_key':'cancel_'+uuid.uuid4().hex,'expected_revision':item['contract_hash']})
        self.assertEqual(code,200)
        out,err=child.communicate(timeout=10);self.assertEqual(child.returncode,0,err)
        self.assertEqual(self.finished()['outcome'],'TEST_CANCELLED')
        self.assertNotIn('test',gate.evaluate(self.fixture.f.conn,self.tid,self.root).evidence)

    def test_revocation_during_execution_stops_device_and_retains_unknown(self):
        self.slow_task();self.pair_device();self.delegate()
        child=self.cli('run','--once',wait=False);self.addCleanup(lambda:child.poll() is None and child.kill())
        job=next(iter(self.fixture.adapter.runners.jobs.values()))
        deadline=time.monotonic()+7
        while time.monotonic()<deadline and not job.started:time.sleep(.05)
        self.assertTrue(job.started);time.sleep(.3)
        code,value,_=self.command('disconnect',runner_id=self.runner_id);self.assertEqual(code,200,value)
        child.communicate(timeout=10);self.assertNotEqual(child.returncode,0)
        # Revocation prohibits further reports. Do not infer proven teardown or
        # release exposure just because the DEV child stopped locally.
        job.worker.join(timeout=20);self.assertTrue(job.finished)
        self.assertEqual(self.report()['status'],'UNKNOWN')
        self.assertEqual(self.fixture.f.conn.execute('SELECT status FROM execution_budget_reservations').fetchone()[0],'UNKNOWN')
        journal=State(self.state).read('execution_'+job.packet['execution_id']+'.json')
        self.assertNotEqual(journal['report']['status'],'PASS')
        if journal['report']['unit']:
            result=subprocess.run(['systemctl','--user','show',journal['report']['unit'],'--property=ActiveState','--value'],capture_output=True,text=True,timeout=4)
            self.assertNotIn(result.stdout.strip(),{'active','activating','deactivating'})

    def test_expired_device_session_requires_new_pairing(self):
        self.pair_device()
        with patch('web_control_plane.operator_auth._utcnow',return_value=datetime.now(timezone.utc)+timedelta(minutes=31)):
            self.assertEqual(self.native('poll',{})[0],401)

    def test_state_symlink_and_duplicate_process_lock_are_rejected(self):
        import fcntl
        state=State(self.state);lock=state.lock()
        try:
            self.assertRaises(BlockingIOError,state.lock)
        finally:os.close(lock)
        target=Path(self.tmp.name)/'outside.json';target.write_text('{}');target.chmod(0o600)
        (self.state/'bad.json').symlink_to(target)
        self.assertRaises(OSError,state.read,'bad.json')
        (Path(self.tmp.name)/'alias').symlink_to(self.state,target_is_directory=True)
        self.assertRaises(ValueError,State,Path(self.tmp.name)/'alias')

    def test_device_request_cannot_be_authorized_for_another_owner_or_project(self):
        self.assertEqual(self.command('pair',consent=True,runner_request={**self.request_value,'owner':'company-test/customer_b'})[0],403)
        self.assertEqual(self.command('pair',consent=True,runner_request={**self.request_value,'project_id':self.pid+1})[0],403)

    def test_late_device_pass_after_cancellation_is_rejected(self):
        self.pair_device();self.delegate();packet=self.assignment()
        target={'execution_id':packet['execution_id'],'package_sha256':packet['package_sha256']}
        self.assertEqual(self.native('start',target)[0],200)
        from harness.verification_execution import cancel
        cancel(self.fixture.f.conn,self.root,self.tid)
        # Adversarial device assertion, not a real test success or Review.
        report={'status':'PASS','exit_code':0,'duration_seconds':0,'output':'',
            'customer_test_counts':{'tests':1,'skipped':0,'errors':0,'failures':0},
            'context_receipt':{'context_received':packet['package_sha256'],'context_id':packet['context_id']},
            'unit':None,'source_fingerprint':packet['project_source_fingerprint'],
            'commit':packet['target_commit'],'profile_hash':packet['permissions']['profile']['sha256']}
        self.assertEqual(self.native('result',{**target,'report':report})[0],409)
        self.assertNotIn('test',gate.evaluate(self.fixture.f.conn,self.tid,self.root).evidence)


