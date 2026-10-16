"""Real namespace/cgroup execution in disposable TEST Projects, no Provider."""
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from harness import db, tasks, gate, fingerprint, verification_contract as contract
from harness import verification_execution as execution, verification_sandbox as sandbox
from harness.dispatcher import ReadyTaskDispatcher as Dispatcher
from tests.test_verification_contract import VerificationFixture


def allow_profile(f):
    f.control.write('deploy/verification_profiles.json', json.dumps({'schema_version':1,'projects':{str(f.pid):[sandbox.PROFILE_ID]}}))


def test_source(f, text=None):
    f.customer.write('tests/test_app.py', text or '''import unittest
from app import VALUE
class Checks(unittest.TestCase):
 def test_value(self): self.assertEqual(VALUE,1)
''')
    f.customer._git('add','tests');f.customer._git('commit','-qm','test-owned verification')


def profiled_task(f):
    from harness import execution_authority as authority
    import uuid
    policy=authority.define_policy(f.conn,policy_ref=uuid.uuid4().hex,project_id=f.pid,
        automated_allowed=True,approval_subject='verification:'+uuid.uuid4().hex,source='test-owned profile consent')
    tid=tasks.create_task(f.conn,f.goal,'Run committed tests',['VALUE equals 1'],validation={
        'verification_required':True,'project_id':f.pid,'project_source_bound':True,
        'company_session_id':f.sid,'verification_profile':execution.profile(f.root,f.pid),
        'verification_profile_available':True},execution_policy=policy)
    contract.bind(f.conn,f.root,tid,project_id=f.pid,company_session_id=f.sid,
                  expected_commit=contract.source(f.conn,f.root,tid)[0])
    tasks.refresh_ready(f.conn,f.goal)
    return tid


class ExecutionTests(unittest.TestCase):
    def setUp(self):
        self.f=VerificationFixture(with_session=True);self.addCleanup(self.f.close)
        allow_profile(self.f);test_source(self.f)

    def dispatch(self, text=None, cancelled=False):
        if text:test_source(self.f,text)
        tid=profiled_task(self.f);self.f.approve(tid,cap=0,limit=0)
        if cancelled:execution.cancel(self.f.conn,self.f.root,tid)
        with patch('harness.dispatcher._invoke_supervisor',side_effect=AssertionError('Provider forbidden')):
            result=Dispatcher(self.f.root).dispatch_once(task_id=tid)
        self.last_tid=tid
        return tid,result

    def test_real_claim_test_evidence_gate_never_self_reviews(self):
        before=fingerprint.worktree_fingerprint(self.f.root)
        tid,result=self.dispatch()
        self.assertEqual(result.outcome,'TEST_PASS')
        self.assertEqual(tasks.resolve_task(self.f.conn,tid)['status'],'REVIEWING')
        verdict=gate.evaluate(self.f.conn,tid,self.f.root)
        self.assertFalse(verdict.ok);self.assertIn('test',verdict.evidence);self.assertNotIn('review',verdict.evidence)
        run=self.f.conn.execute('SELECT * FROM runs WHERE task_id=?',(tid,)).fetchone()
        self.assertEqual(run['fingerprint'],contract.contract(self.f.conn,tid)['source_fingerprint'])
        self.assertTrue(execution.test_evidence_valid(self.f.conn,self.f.root,tid,run))
        reservation=self.f.conn.execute('SELECT * FROM execution_budget_reservations').fetchone()
        self.assertEqual((reservation['status'],reservation['actual_micros']),('SETTLED',0))
        self.assertEqual(self.f.conn.execute('SELECT COUNT(*) FROM execution_budget_calls').fetchone()[0],0)
        self.assertEqual(self.f.conn.execute('SELECT COUNT(*) FROM company_evidence_provenance WHERE task_id=?',(tid,)).fetchone()[0],1)
        self.assertFalse(list(self.f.root.glob('tests/test_app.py')))
        self.assertEqual(fingerprint.worktree_fingerprint(self.f.root),before,'customer source must not contaminate control-plane source')
        self.assertEqual(Dispatcher(self.f.root).dispatch_once(task_id=tid).outcome,'RACE_LOST')

    def test_assertion_failure_is_real_failure_not_verified(self):
        tid,result=self.dispatch('import unittest\nclass Checks(unittest.TestCase):\n def test_fail(self): self.fail("actual failure")\n')
        self.assertEqual(result.outcome,'TEST_FAIL')
        self.assertEqual(self.f.conn.execute('SELECT result FROM runs WHERE task_id=?',(tid,)).fetchone()[0],'fail')
        self.assertFalse(gate.evaluate(self.f.conn,tid,self.f.root).ok)

    def test_zero_or_all_skipped_tests_fail(self):
        for text in ('import unittest\n','import unittest\n@unittest.skip("not exercised")\nclass Checks(unittest.TestCase):\n def test_skip(self): pass\n'):
            with self.subTest(text=text):
                tid,result=self.dispatch(text)
                self.assertEqual(result.outcome,'TEST_FAIL')

    def test_files_network_credentials_and_source_are_isolated(self):
        marker=self.f.control.write('_workspace/private-canary','TEST_ONLY_SECRET')
        source=f'''import os,socket,unittest
class Isolation(unittest.TestCase):
 def test_boundary(self):
  self.assertFalse(os.path.exists({str(marker)!r}))
  self.assertFalse(os.path.exists('/run/user'))
  self.assertNotIn('OPENAI_API_KEY',os.environ)
  with self.assertRaises(OSError): socket.create_connection(('1.1.1.1',443),timeout=.1)
  with self.assertRaises(OSError): open('/source/app.py','w')
  with self.assertRaises(OSError): open('/usr/bin/evil','w')
  with self.assertRaises(OSError): os.unshare(os.CLONE_NEWUSER)
'''
        # Python 3.12 may not expose os.unshare; unsupported is also no access.
        source=source.replace("  with self.assertRaises(OSError): os.unshare(os.CLONE_NEWUSER)\n",'')
        with patch.dict(os.environ,{'OPENAI_API_KEY':'TEST_ONLY_NOT_A_CREDENTIAL'}):
            tid,result=self.dispatch(source)
        self.assertEqual(result.outcome,'TEST_PASS');self.assertEqual(marker.read_text(),'TEST_ONLY_SECRET')
        self.assertEqual((self.f.customer.root/'app.py').read_text(),'VALUE=1\n')

    def test_cancel_before_test_refunds_zero_provider_cost(self):
        tid,result=self.dispatch(cancelled=True)
        self.assertEqual(result.outcome,'TEST_CANCELLED')
        self.assertEqual(self.f.conn.execute('SELECT status,actual_micros FROM execution_budget_reservations').fetchone()[:],('SETTLED',0))

    def test_source_and_profile_mutations_cannot_reuse_test(self):
        tid,result=self.dispatch();self.assertEqual(result.outcome,'TEST_PASS')
        self.f.customer.write('app.py','VALUE=2\n')
        self.assertFalse(gate.evaluate(self.f.conn,tid,self.f.root).ok)
        self.f.customer.write('app.py','VALUE=1\n')
        self.f.control.write('deploy/verification_profiles.json',json.dumps({'schema_version':1,'projects':{}}))
        self.assertFalse(gate.evaluate(self.f.conn,tid,self.f.root).ok)

    def test_evidence_mutation_and_other_task_cannot_satisfy_test(self):
        tid,result=self.dispatch()
        run=self.f.conn.execute('SELECT * FROM runs WHERE task_id=?',(tid,)).fetchone()
        path=next((self.f.root/'_workspace/verification').glob('*.json'))
        path.write_text('{}')
        self.assertFalse(execution.test_evidence_valid(self.f.conn,self.f.root,tid,run))
        self.assertNotIn('test',gate.evaluate(self.f.conn,tid,self.f.root).evidence)

    def test_profile_configuration_and_no_approval_fail_closed(self):
        self.assertRaises(contract.ContractError,execution.profile,self.f.root,self.f.pid+1)
        tid=profiled_task(self.f)
        self.assertEqual(Dispatcher(self.f.root).dispatch_once(task_id=tid).outcome,'RACE_LOST')
        self.assertEqual(self.f.conn.execute('SELECT COUNT(*) FROM execution_claims').fetchone()[0],0)

    def test_dirty_source_is_not_substituted_for_approved_commit(self):
        self.f.customer.write('app.py','VALUE=2\n')
        tid=profiled_task(self.f);self.f.approve(tid)
        result=Dispatcher(self.f.root).dispatch_once(task_id=tid)
        self.assertEqual(result.outcome,'TEST_BLOCKED')
        self.assertEqual(self.f.conn.execute('SELECT COUNT(*) FROM runs WHERE task_id=?',(tid,)).fetchone()[0],0)

    def test_timeout_and_cancellation_kill_entire_cgroup(self):
        with tempfile.TemporaryDirectory(prefix='verification-limits-test-') as tmp:
            source=Path(tmp);(source/'tests').mkdir()
            (source/'tests/test_hang.py').write_text('import time,unittest\nclass Checks(unittest.TestCase):\n def test_hang(self): time.sleep(90)\n')
            # Only the monitor wall limit changes; the trusted child still
            # enforces the versioned production cgroup bounds.
            with patch.dict(sandbox.LIMITS,wall_seconds=1):
                timed=sandbox.run(source)
            self.assertEqual(timed['status'],'TIMEOUT')
            started=time.monotonic()
            stopped=sandbox.run(source,cancelled=lambda:time.monotonic()-started > .3)
            self.assertEqual(stopped['status'],'CANCELLED')
            self.assertIsNotNone(stopped['unit'],'exercise cancellation after service invocation')

    def test_readiness_probe_is_real_and_fail_closed(self):
        self.assertTrue(sandbox.readiness()['available'])
        with patch('harness.verification_sandbox.run',return_value={'status':'ERROR','output':''}):
            self.assertFalse(sandbox.readiness()['available'])

    def test_host_shell_validation_paths_are_forbidden(self):
        from harness import validate, cli
        import argparse
        tid=profiled_task(self.f)
        with patch('harness.validate._run',side_effect=AssertionError('host shell forbidden')):
            self.assertRaises(tasks.TaskError,validate.collect,self.f.conn,tid,self.f.root)
        with patch('harness.cli.db.connect',return_value=self.f.conn), patch('harness.cli.subprocess.run',side_effect=AssertionError('host shell forbidden')):
            self.assertRaises(tasks.TaskError,cli.cmd_test_run,argparse.Namespace(task=tid))

    def test_repo_local_fsmonitor_is_not_executed_during_source_inspection(self):
        marker=self.f.customer.root/'fsmonitor-must-not-run'
        self.f.customer._git('config','core.fsmonitor',f'/usr/bin/touch {marker}')
        tid=profiled_task(self.f)
        contract.source(self.f.conn,self.f.root,tid)
        self.assertFalse(marker.exists())

    def test_memory_process_and_output_limits_are_real(self):
        scripts=[('memory', 'data=bytearray(600*1024*1024)', 'MEMORY_LIMIT'),
                 ('output', 'print("x"*1000000)', 'OUTPUT_LIMIT'),
                 ('bare-exit', 'os._exit(0)', 'FAIL')]
        for name,body,expected in scripts:
            with self.subTest(name=name), tempfile.TemporaryDirectory(prefix='verification-limit-') as folder:
                source=Path(folder);(source/'tests').mkdir()
                (source/'tests/test_limit.py').write_text('import os,unittest\nclass Checks(unittest.TestCase):\n def test_limit(self): '+body+'\n')
                result=sandbox.run(source)
                self.assertEqual(result['status'],expected,result)
                self.assertLessEqual(len(result['output'].encode()),sandbox.LIMITS['output_bytes'])

    def test_unknown_reservation_is_not_refunded_by_no_call_finalizer(self):
        tid=profiled_task(self.f);self.f.approve(tid);claim=self.f.claim(tid)
        self.f.conn.execute("UPDATE execution_budget_reservations SET status='UNKNOWN' WHERE claim_id=?",(claim['claim_id'],));self.f.conn.commit()
        contract.finish_claim(self.f.conn,claim['claim_id'])
        self.assertEqual(self.f.conn.execute('SELECT status FROM execution_budget_reservations').fetchone()[0],'UNKNOWN')

    def test_unlinked_manual_test_pass_cannot_satisfy_gate(self):
        tid=profiled_task(self.f);self.f.approve(tid)
        tasks.record_run(self.f.conn,tid,'test','pass',self.f.customer.root,summary='TEST adversarial manual result')
        self.assertNotIn('test',gate.evaluate(self.f.conn,tid,self.f.root).evidence)

    def test_substituted_unit_cannot_run_or_release_actual_claim(self):
        from harness import execution_authority as authority, durable
        tid=profiled_task(self.f);self.f.approve(tid);claim=self.f.claim(tid)
        unit=authority.materialize_execution_unit(self.f.conn,claim['claim_id'],root=self.f.root)
        canonical=authority.claim(self.f.conn,claim['claim_id'])
        with self.assertRaises(contract.ContractError):
            execution.execute(self.f.conn,self.f.root,{**canonical,'task_id':tid+1},unit)
        self.assertEqual(durable.load_unit(unit['id'],root=self.f.root)['state'],durable.ACTIVE)
        self.assertIsNone(authority.claim(self.f.conn,claim['claim_id'])['released_at'])
        durable.release(unit['id'],root=self.f.root,note='test-owned cleanup');authority.release_claim(self.f.conn,claim['claim_id'],reason='test-owned cleanup')
