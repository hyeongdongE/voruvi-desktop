"""Disposable canonical stores: versions, approvals, claim and budget races."""
import concurrent.futures
import json
import unittest
import uuid
from unittest.mock import Mock, patch

from company import db as company_db
from company.delivery_spine import create_project, create_goal
from company.project_source import bind_source
from harness import db, tasks, gate, execution_authority as authority
from harness import verification_contract as contract
from tests.support import TempRepo
from tests.test_project_source import _request


class VerificationFixture:
    def __init__(self, *, with_session=False):
        self.control=TempRepo();self.customer=TempRepo()
        self.control.write('.gitignore','_workspace/\n')
        self.customer.write('app.py','VALUE=1\n')
        self.customer._git('add','app.py');self.customer._git('commit','-qm','initial')
        self.root=self.control.root
        self.company=company_db.connect(self.root);self.conn=db.connect(self.root)
        self.pid=create_project(self.company,'Version fixture',_request())
        self.goal=create_goal(self.company,self.conn,self.pid,'Verify')
        bind_source(self.company,self.root,self.pid,self.customer.root)
        self.sid = 'cs_test'
        if with_session:
            self.control._git('add','.gitignore');self.control._git('commit','-qm','test-only control plane')
            from company_session.store import SessionStore
            self.sid = SessionStore(self.root).create('Disposable isolated verification', provider='codex', goal_id=self.goal)['session']['company_session_id']

    def task(self,parent=None):
        policy=authority.define_policy(self.conn,policy_ref=uuid.uuid4().hex,project_id=self.pid,
            automated_allowed=True,approval_subject='verification:'+uuid.uuid4().hex,source='test-owned consent fixture')
        tid=tasks.create_task(self.conn,self.goal,'Preserve original request',['Value equals 1'],
            validation={'verification_required':True,'project_id':self.pid,'project_source_bound':True,'company_session_id':self.sid},execution_policy=policy)
        commit=contract.source(self.conn,self.root,tid)[0]
        contract.bind(self.conn,self.root,tid,project_id=self.pid,company_session_id=self.sid,expected_commit=commit,parent_task_id=parent)
        tasks.refresh_ready(self.conn,self.goal)
        return tid

    def approve(self,tid,cap=60,limit=100):
        binding=authority.approval_requirement(self.conn,tid)
        aid=company_db.record_approval(self.company,self.pid,binding['approval_subject'],'test-owned human','approved')
        with contract.transaction(self.conn):
            contract.consent(self.conn,tid,approval_ref=f'approval:{aid}',max_micros=cap,project_limit_micros=limit)
            authority.record_approval_proof(self.conn,tid,project_id=self.pid,approval_subject=binding['approval_subject'],approval_ref=f'approval:{aid}',approved_at=company_db.now(),commit=False)
        contract.request_execution(self.conn,self.root,tid)

    def claim(self,tid,conn=None):
        return authority.claim_task(conn or self.conn,tid,owner_id='test-worker',project_id=self.pid)

    def close(self):
        self.company.close();self.conn.close();self.customer.cleanup();self.control.cleanup()


class VerificationContractTests(unittest.TestCase):
    def setUp(self):
        self.f=VerificationFixture();self.addCleanup(self.f.close)
        self.conn=self.f.conn;self.tid=self.f.task()

    def test_unapproved_manual_and_automated_execution_denied(self):
        for mode in ('manual','automated'):
            with self.assertRaises(authority.PolicyRejected):
                authority.claim_task(self.conn,self.tid,owner_id='test',project_id=self.f.pid,mode=mode)
        with self.assertRaises(tasks.TaskError):tasks.start(self.conn,self.tid)
        self.assertFalse(gate.evaluate(self.conn,self.tid,self.f.root).ok)
        self.assertEqual(self.conn.execute('SELECT COUNT(*) FROM execution_claims').fetchone()[0],0)

    def test_exact_approval_claim_and_reservation(self):
        self.f.approve(self.tid);claim=self.f.claim(self.tid)
        row=self.conn.execute('SELECT * FROM execution_budget_reservations').fetchone()
        self.assertEqual((row['claim_id'],row['max_micros'],row['status']),(claim['claim_id'],60,'HELD'))
        self.assertFalse(gate.evaluate(self.conn,self.tid,self.f.root).ok,'approval is not verification')

    def test_requirements_revision_preserves_old_task_and_invalidates_approval(self):
        self.f.approve(self.tid)
        successor=self.f.task(parent=self.tid)
        self.assertEqual(tasks.resolve_task(self.conn,self.tid)['objective'],'Preserve original request')
        with self.assertRaisesRegex(contract.ContractError,'STALE'):contract.require_current(self.conn,self.tid,self.f.root)
        with self.assertRaises(authority.PolicyRejected):self.f.claim(successor)
        self.assertEqual(contract.contract(self.conn,successor)['version'],2)

    def test_source_mutation_invalidates_approval_and_gate(self):
        self.f.approve(self.tid)
        self.f.customer.write('app.py','VALUE=2\n')
        with self.assertRaisesRegex(contract.ContractError,'STALE'):self.f.claim(self.tid)
        self.assertFalse(gate.evaluate(self.conn,self.tid,self.f.root).ok)

    def test_commit_only_change_also_invalidates_approval(self):
        self.f.approve(self.tid)
        self.f.customer._git('commit','--allow-empty','-qm','new target')
        with self.assertRaisesRegex(contract.ContractError,'STALE'):self.f.claim(self.tid)

    def test_approval_without_execution_request_cannot_be_dispatched(self):
        self.f.approve(self.tid)
        self.conn.execute("DELETE FROM events WHERE source='verification'");self.conn.commit()
        with self.assertRaises(authority.PolicyRejected):self.f.claim(self.tid)

    def test_direct_criteria_change_rejected(self):
        self.f.approve(self.tid)
        self.conn.execute('UPDATE tasks SET acceptance_criteria=? WHERE id=?',(json.dumps(['different']),self.tid));self.conn.commit()
        with self.assertRaisesRegex(contract.ContractError,'changed'):contract.require_current(self.conn,self.tid,self.f.root)

    def test_validation_command_change_also_invalidates_consent(self):
        self.f.approve(self.tid)
        value=tasks.validation(tasks.resolve_task(self.conn,self.tid));value['test_command']='different command'
        self.conn.execute('UPDATE tasks SET validation_requirements=? WHERE id=?',(json.dumps(value),self.tid));self.conn.commit()
        with self.assertRaisesRegex(contract.ContractError,'changed'):contract.require_current(self.conn,self.tid,self.f.root)

    def test_missing_contract_with_required_flag_denied(self):
        self.conn.execute('DELETE FROM verification_contracts WHERE task_id=?',(self.tid,));self.conn.commit()
        with self.assertRaises(authority.PolicyRejected):self.f.claim(self.tid)

    def test_no_provider_quote_never_invokes_runtime(self):
        self.f.approve(self.tid);self.f.claim(self.tid)
        runtime=Mock(spec=['run'])
        with self.assertRaisesRegex(contract.ContractError,'NOT_AVAILABLE'):
            contract.begin_provider_call(self.f.root,self.tid,runtime)
        runtime.run.assert_not_called()

    def test_unknown_usage_blocks_retries_and_preserves_reservation(self):
        self.f.approve(self.tid);claim=self.f.claim(self.tid)
        call=contract.begin_call(self.conn,self.tid,claim['claim_id'],guaranteed_max_micros=60)
        contract.settle_call(self.conn,call);authority.release_claim(self.conn,claim['claim_id'],reason='timeout')
        row=self.conn.execute('SELECT status,actual_micros FROM execution_budget_reservations').fetchone()
        self.assertEqual(tuple(row),('UNKNOWN',None))
        other=self.f.task();self.f.approve(other)
        with self.assertRaisesRegex(contract.ContractError,'budget exhausted'):self.f.claim(other)

    def test_pre_provider_cancel_refunds_without_inventing_provider_usage(self):
        self.f.approve(self.tid);claim=self.f.claim(self.tid)
        authority.release_claim(self.conn,claim['claim_id'],reason='cancel before invocation')
        self.assertEqual(tuple(self.conn.execute('SELECT status,actual_micros FROM execution_budget_reservations').fetchone()),('SETTLED',0))
        self.assertEqual(self.conn.execute('SELECT COUNT(*) FROM execution_budget_calls').fetchone()[0],0)

    def test_measured_settlement_idempotent_and_conflicting_replay_denied(self):
        self.f.approve(self.tid);claim=self.f.claim(self.tid)
        call=contract.begin_call(self.conn,self.tid,claim['claim_id'],guaranteed_max_micros=60)
        for _ in range(2):contract.settle_call(self.conn,call,actual_micros=10,usage_ref='provider:usage-1')
        with self.assertRaises(contract.ContractError):contract.settle_call(self.conn,call,actual_micros=0,usage_ref='fake')
        authority.release_claim(self.conn,claim['claim_id'],reason='done')
        self.assertEqual(tuple(self.conn.execute('SELECT status,actual_micros FROM execution_budget_reservations').fetchone()),('SETTLED',10))

    def test_quote_cannot_exceed_task_cap(self):
        self.f.approve(self.tid);claim=self.f.claim(self.tid)
        with self.assertRaises(contract.ContractError):contract.begin_call(self.conn,self.tid,claim['claim_id'],guaranteed_max_micros=61)

    def test_actual_overrun_is_preserved_and_blocks_new_work(self):
        self.f.approve(self.tid);claim=self.f.claim(self.tid)
        call=contract.begin_call(self.conn,self.tid,claim['claim_id'],guaranteed_max_micros=60)
        contract.settle_call(self.conn,call,actual_micros=150,usage_ref='provider:overrun')
        authority.release_claim(self.conn,claim['claim_id'],reason='failed')
        self.assertEqual(self.conn.execute('SELECT actual_micros FROM execution_budget_calls').fetchone()[0],150)
        other=self.f.task();self.f.approve(other)
        with self.assertRaises(contract.ContractError):self.f.claim(other)

    def test_unknown_billing_freezes_even_smaller_next_reservations(self):
        self.f.approve(self.tid);claim=self.f.claim(self.tid)
        call=contract.begin_call(self.conn,self.tid,claim['claim_id'],guaranteed_max_micros=60)
        contract.settle_call(self.conn,call)
        other=self.f.task();self.f.approve(other,cap=1)
        with self.assertRaisesRegex(contract.ContractError,'reconciliation'):self.f.claim(other)

    def test_concurrent_claims_cannot_overspend_project(self):
        other=self.f.task();self.f.approve(self.tid);self.f.approve(other)
        def run(tid):
            conn=db.connect(self.f.root)
            try:
                try:self.f.claim(tid,conn);return 'CLAIMED'
                except contract.ContractError:return 'DENIED'
            finally:conn.close()
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(run,[self.tid,other]))
        self.assertEqual(sorted(results),['CLAIMED','DENIED'])
        self.assertEqual(self.conn.execute('SELECT COUNT(*) FROM execution_claims').fetchone()[0],1)

    def test_invalid_money_never_coerced(self):
        for value in (True,-1,1.5,'10',None):
            with self.assertRaises(contract.ContractError):contract.money(value)
