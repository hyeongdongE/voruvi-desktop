"""Authenticated HTTP -> existing Dispatcher -> real isolated Test -> GUI data."""
import unittest
from unittest.mock import patch

from harness import tasks, gate, verification_execution as execution
from harness.dispatcher import ReadyTaskDispatcher
from tests import test_verification_web as web_tests


class IsolatedWebTests(unittest.TestCase):
    request=web_tests.VerificationWebTests.request
    login=web_tests.VerificationWebTests.login
    context=web_tests.VerificationWebTests.context
    draft=web_tests.VerificationWebTests.draft
    approval=web_tests.VerificationWebTests.approval

    def setUp(self):
        self.fixture=web_tests.ProductWebFixture(isolated=True);self.addCleanup(self.fixture.close)
        self.pid=self.fixture.f.pid;self.cookie=None;self.csrf=None
        self.login()

    def action(self, draft, action='request', **extra):
        body={'idempotency_key':'execution_'+action+'_1234567890123456',
              'expected_revision':draft['contract']['contract_hash'],**extra}
        return self.request('POST',f'/api/verification/projects/{self.pid}/tasks/{draft["task_id"]}/{action}',body)

    def test_real_http_queue_test_evidence_and_review_blocked(self):
        draft=self.draft()[1];tid=draft['task_id']
        self.assertEqual(self.action(draft)[0],409,'approval required')
        self.assertEqual(self.approval(tid,draft['contract'])[0],200)
        first=self.action(draft,idempotency_key='approved_12345678901234')
        self.assertEqual(first[0],200,first);self.assertEqual(first[1]['status'],'QUEUED')
        again=self.action(draft,idempotency_key='approved_12345678901234')
        self.assertEqual(first[:2],again[:2])
        with patch('harness.dispatcher._invoke_supervisor',side_effect=AssertionError('paid AI forbidden')):
            result=ReadyTaskDispatcher(self.fixture.f.root).dispatch_once(task_id=tid)
        self.assertEqual(result.outcome,'TEST_PASS')
        detail=self.request('GET',f'/api/verification/projects/{self.pid}/tasks/{tid}')[1]
        self.assertEqual(detail['verification']['status'],'NOT_VERIFIED')
        self.assertEqual(detail['verification']['execution_result']['status'],'PASS')
        self.assertEqual(detail['verification']['execution_result']['execution_cost_type'],'DETERMINISTIC')
        self.assertEqual(detail['verification']['execution_cost_type'],'DETERMINISTIC')
        self.assertTrue(detail['verification']['execution_result']['evidence_id'].startswith('ev_'))
        self.assertEqual(detail['verification']['budget_reservation']['actual_micros'],0)
        self.assertFalse(detail['verification']['execution_available'])
        assurance=detail['verification']['assurance']
        self.assertEqual(assurance['test']['status'],'PASS')
        self.assertEqual(assurance['review']['status'],'NOT_RUN')
        self.assertEqual(assurance['completion']['status'],'BLOCKED')
        self.assertTrue(assurance['budget']['settled'])
        self.assertEqual(assurance['review']['target']['task_id'],tid)
        self.assertEqual(assurance['review']['target']['project_id'],self.pid)
        self.assertEqual(assurance['review']['target']['test_evidence_id'],detail['verification']['execution_result']['evidence_id'])
        self.assertFalse(assurance['review']['execution_available'])
        self.assertEqual({b['code'] for b in assurance['review']['blockers']},
                         {'BOUNDED_PROVIDER_CONTRACT_REQUIRED','GOVERNED_EXECUTION_CHAIN_REQUIRED'})
        # This exact-target metadata is only inside the existing project-scoped detail.
        self.assertEqual(self.request('GET',f'/api/verification/projects/{self.pid+1}/tasks/{tid}')[0],403)
        self.assertFalse(gate.evaluate(self.fixture.f.conn,tid,self.fixture.f.root).ok)

    def test_wrong_revision_and_cross_project_execution_denied(self):
        draft=self.draft()[1];self.approval(draft['task_id'],draft['contract'])
        self.assertEqual(self.action(draft,expected_revision='f'*64)[0],409)
        self.assertEqual(self.request('POST',f'/api/verification/projects/{self.pid+1}/tasks/{draft["task_id"]}/request',{
            'idempotency_key':'cross_scope_123456789012','expected_revision':draft['contract']['contract_hash']})[0],403)
        self.assertEqual(self.fixture.f.conn.execute('SELECT COUNT(*) FROM execution_claims').fetchone()[0],0)

    def test_profile_changed_or_removed_after_approval_denies_execution(self):
        draft=self.draft()[1];self.approval(draft['task_id'],draft['contract'])
        self.fixture.f.control.write('deploy/verification_profiles.json','{"schema_version":1,"projects":{}}')
        self.assertEqual(self.action(draft)[0],409)

    def test_source_changed_after_tests_requires_new_contract(self):
        draft=self.draft()[1];self.approval(draft['task_id'],draft['contract']);self.action(draft)
        ReadyTaskDispatcher(self.fixture.f.root).dispatch_once(task_id=draft['task_id'])
        self.fixture.f.customer.write('app.py','VALUE=2\n')
        detail=self.request('GET',f'/api/verification/projects/{self.pid}/tasks/{draft["task_id"]}')[1]
        self.assertEqual(detail['verification']['status'],'STALE')
        self.assertEqual(detail['verification']['assurance']['freshness'],'STALE')
        self.assertNotIn('target',detail['verification']['assurance']['review'])
        self.assertFalse(detail['verification']['execution_available'])
        # A stale target must remain cancellable, not authorize a new run.
        self.assertEqual(self.action(draft,'cancel')[0],200)

    def test_cancel_queued_request_is_authenticated_and_observed(self):
        draft=self.draft()[1];self.approval(draft['task_id'],draft['contract']);self.action(draft)
        self.assertEqual(self.action(draft,'cancel')[0],200)
        result=ReadyTaskDispatcher(self.fixture.f.root).dispatch_once(task_id=draft['task_id'])
        self.assertEqual(result.outcome,'TEST_CANCELLED')
        self.assertEqual(self.fixture.f.conn.execute('SELECT status,actual_micros FROM execution_budget_reservations').fetchone()[:],('SETTLED',0))
