"""Real deterministic tests plus Review/cost boundary tests, never real AI.

Fixture/manual Review records below are adversarial inputs, not evidence of
independent Review execution. They must never complete a customer Task.
"""
import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from harness import db, durable, gate, tasks
from harness import verification_contract as contract, verification_execution as execution
from harness.dispatcher import ReadyTaskDispatcher
from supervisor.runtime_assignment import AssignmentContext, ObservedRuntime
from tests.test_verification_contract import VerificationFixture
from tests.test_verification_execution import allow_profile, profiled_task, test_source


class CompletionBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.f=VerificationFixture(with_session=True);self.addCleanup(self.f.close)
        allow_profile(self.f);test_source(self.f)

    def execute(self):
        tid=profiled_task(self.f);self.f.approve(tid,cap=0,limit=0)
        with patch('harness.dispatcher._invoke_supervisor',side_effect=AssertionError('Provider forbidden')):
            dispatched=ReadyTaskDispatcher(self.f.root).dispatch_once(task_id=tid)
        self.assertEqual(dispatched.outcome,'TEST_PASS')
        return tid

    def test_real_test_has_exact_review_target_but_no_independent_review(self):
        tid=self.execute();status=execution.assurance_status(self.f.conn,self.f.root,tid)
        self.assertEqual(status['test']['status'],'PASS')
        self.assertEqual(status['review']['status'],'NOT_RUN')
        self.assertFalse(status['review']['execution_available'])
        self.assertEqual(status['completion']['status'],'BLOCKED')
        target=status['review']['target']
        self.assertEqual(target['project_id'],self.f.pid)
        self.assertEqual(target['target_commit'],contract.contract(self.f.conn,tid)['target_commit'])
        self.assertEqual(execution.require_review_target(self.f.conn,self.f.root,tid,target),target)
        self.assertEqual(self.f.conn.execute("SELECT COUNT(*) FROM runs WHERE kind='review'").fetchone()[0],0)

    def test_review_preflight_is_read_only_repeatable_and_not_authority(self):
        tid=self.execute();before=self.f.conn.total_changes
        first=execution.assurance_status(self.f.conn,self.f.root,tid)
        second=execution.assurance_status(self.f.conn,self.f.root,tid)
        self.assertEqual(first,second);self.assertEqual(self.f.conn.total_changes,before)
        self.assertEqual(tasks.resolve_task(self.f.conn,tid)['status'],'REVIEWING')
        self.assertFalse(gate.evaluate(self.f.conn,tid,self.f.root).ok)

    def test_changed_commit_and_criteria_cannot_reuse_review_target(self):
        tid=self.execute();target=execution.assurance_status(self.f.conn,self.f.root,tid)['review']['target']
        self.f.customer._git('commit','--allow-empty','-qm','new approved target required')
        with self.assertRaises(contract.ContractError):execution.require_review_target(self.f.conn,self.f.root,tid,target)
        self.assertEqual(execution.assurance_status(self.f.conn,self.f.root,tid)['freshness'],'STALE')

    def test_wrong_project_task_hash_or_evidence_target_is_denied(self):
        tid=self.execute();target=execution.assurance_status(self.f.conn,self.f.root,tid)['review']['target']
        for field,value in (('project_id',self.f.pid+1),('project_id',float(self.f.pid)),
                            ('task_id',tid+1),('test_evidence_sha256','f'*64),('target_hash','f'*64)):
            with self.subTest(field=field),self.assertRaises(contract.ContractError):
                execution.require_review_target(self.f.conn,self.f.root,tid,{**target,field:value})

    def test_missing_or_mutated_unit_removes_test_eligibility(self):
        tid=self.execute();claim=self.f.conn.execute('SELECT * FROM execution_claims WHERE task_id=?',(tid,)).fetchone()
        path=durable.unit_path(claim['execution_unit_id'],root=self.f.root)
        original=path.read_bytes();unit=json.loads(original);unit['task_id']=tid+1;path.write_text(json.dumps(unit))
        status=execution.assurance_status(self.f.conn,self.f.root,tid)
        self.assertEqual(status['test']['status'],'INELIGIBLE');self.assertNotIn('target',status['review'])
        path.unlink()  # Test-owned corrupt provenance fixture only.
        self.assertFalse(gate.evaluate(self.f.conn,tid,self.f.root).ok)

    def test_manual_review_pass_is_ineligible_and_cannot_complete(self):
        tid=self.execute()
        tasks.record_run(self.f.conn,tid,'review','pass',self.f.customer.root,summary='ADVERSARIAL TEST INPUT: not an actual independent Review')
        status=execution.assurance_status(self.f.conn,self.f.root,tid)
        self.assertEqual(status['review']['status'],'INELIGIBLE')
        self.assertEqual(status['completion']['status'],'BLOCKED')
        self.assertFalse(status['gate']['ok'])

    def test_unknown_cost_keeps_real_test_pass_but_blocks_gate(self):
        tid=self.execute()
        self.f.conn.execute("UPDATE execution_budget_reservations SET status='UNKNOWN' WHERE task_id=?",(tid,));self.f.conn.commit()
        status=execution.assurance_status(self.f.conn,self.f.root,tid)
        self.assertEqual(status['test']['status'],'PASS');self.assertFalse(status['budget']['settled'])
        self.assertTrue(any('unsettled' in r for r in status['gate']['reasons']))
        contract.finish_claim(self.f.conn,self.f.conn.execute('SELECT claim_id FROM execution_claims WHERE task_id=?',(tid,)).fetchone()[0])
        self.assertEqual(self.f.conn.execute('SELECT status FROM execution_budget_reservations WHERE task_id=?',(tid,)).fetchone()[0],'UNKNOWN')

    def test_inconsistent_settlement_cannot_be_accepted_as_free_execution(self):
        tid=self.execute()
        self.f.conn.execute('UPDATE execution_budget_reservations SET actual_micros=1 WHERE task_id=?',(tid,));self.f.conn.commit()
        self.assertIsNotNone(contract.completion_budget_reason(self.f.conn,tid))
        self.assertFalse(gate.evaluate(self.f.conn,tid,self.f.root).ok)

    def test_test_only_approval_never_authorizes_a_zero_quote_model_review(self):
        tid=profiled_task(self.f);self.f.approve(tid,cap=0,limit=0);self.f.claim(tid)
        runtime=Mock();runtime.guaranteed_max_cost_micros=0
        context=AssignmentContext(self.f.root,tid,'not-an-authorized-review')
        with patch('harness.durable.begin_runtime_assignment') as assignment:
            with self.assertRaisesRegex(contract.ContractError,'test-only'):
                ObservedRuntime(runtime,context,role='INTERNAL_REVIEWER').run(agent=SimpleNamespace(agent_id='reviewer'),repo=self.f.customer.root,prompt='not called',timeout=1)
            assignment.assert_not_called();runtime.run.assert_not_called()
        self.assertEqual(self.f.conn.execute('SELECT COUNT(*) FROM execution_budget_calls').fetchone()[0],0)

    def test_subscription_label_and_zero_quote_never_bypass_entitlement_or_use_api_funds(self):
        tid=self.f.task();self.f.approve(tid,cap=0,limit=0);self.f.claim(tid)
        runtime=Mock();runtime.guaranteed_max_cost_micros=0
        runtime.execution_cost_type='CUSTOMER_SUBSCRIPTION';runtime.payer='CUSTOMER'
        with patch('harness.durable.begin_runtime_assignment') as assignment:
            with self.assertRaisesRegex(contract.ContractError,'official entitlement and usage consent'):
                ObservedRuntime(runtime,AssignmentContext(self.f.root,tid,'test-only')).run(
                    agent=SimpleNamespace(agent_id='reviewer'),repo=self.f.customer.root,prompt='no call',timeout=1)
            assignment.assert_not_called();runtime.run.assert_not_called()
        self.assertEqual(self.f.conn.execute('SELECT COUNT(*) FROM execution_budget_calls').fetchone()[0],0)
        self.assertEqual(self.f.conn.execute('SELECT status FROM execution_budget_reservations').fetchone()[0],'HELD')

    def test_legacy_adoption_task_has_no_unbudgeted_provider_fallback(self):
        tid=tasks.create_task(self.f.conn,self.f.goal,'TEST adoption audit', ['actual governed evidence required'],
            validation={'execution_mode':'READ_ONLY_REPORT','trust_root_candidate_id':'tra_test_only'})
        runtime=Mock();runtime.guaranteed_max_cost_micros=0
        with patch('harness.durable.begin_runtime_assignment') as assignment:
            with self.assertRaisesRegex(contract.ContractError,'maintenance Provider cost contract'):
                ObservedRuntime(runtime,AssignmentContext(self.f.root,tid,'test-no-provider')).run(agent=SimpleNamespace(agent_id='test-reporter'),repo=self.f.root,prompt='not called',timeout=1)
            assignment.assert_not_called();runtime.run.assert_not_called()

    def test_isolated_result_mutation_does_not_become_review_input(self):
        tid=self.execute()
        path=next((self.f.root/'_workspace/verification').glob('*.json'))
        path.write_text('{}')
        status=execution.assurance_status(self.f.conn,self.f.root,tid)
        self.assertEqual(status['test']['status'],'INELIGIBLE')
        self.assertNotIn('target',status['review'])

    def test_criteria_revision_revokes_old_review_preflight(self):
        tid=self.execute();target=execution.assurance_status(self.f.conn,self.f.root,tid)['review']['target']
        successor=self.f.task(parent=tid)
        with self.assertRaises(contract.ContractError):execution.require_review_target(self.f.conn,self.f.root,tid,target)
        self.assertIsNotNone(contract.contract(self.f.conn,successor))
