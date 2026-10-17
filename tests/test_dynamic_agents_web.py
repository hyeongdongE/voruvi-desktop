"""Real scoped HTTP → existing Task/Authority/Dispatcher; TEST is not LIVE."""
import json
from unittest.mock import patch
from tests.test_verification_web import VerificationWebTests, ProductWebFixture
from tests.dynamic_agent_fixture import install
from harness import tasks, verification_contract as contract
from harness.dispatcher import ReadyTaskDispatcher

class DynamicAgentWebTests(VerificationWebTests):
    # Inherit HTTP helpers, not historical test methods: load_tests below.
    def setUp(self):
        self.fixture=ProductWebFixture(isolated=True);self.addCleanup(self.fixture.close)
        self.pid=self.fixture.f.pid;self.cookie=None;self.csrf=None;self.store=install(self.fixture.f)
    def preview(self,instruction='Run committed tests',replacements=None):
        body={'instruction':instruction}
        if replacements is not None:body['replacements']=replacements
        return self.request('POST',f'/api/verification/projects/{self.pid}/agent-plan',body)
    def dynamic_draft(self,plan=None,key='dynamic_draft_1234567890',parent=None):
        if plan is None:plan=self.preview()[1]['agent_plan']
        c=self.context();body=dict(idempotency_key=key,expected_revision=c['expected_revision'],instruction=plan['request'],criteria=['VALUE equals 1'],target_commit=c['target_commit'],parent_task_id=parent,agent_plan_hash=plan['plan_hash'],agent_replacements=plan['replacements'])
        return self.request('POST',f'/api/verification/projects/{self.pid}/drafts',body)
    def test_dynamic_auth_project_csrf_boundaries(self):
        path=f'/api/verification/projects/{self.pid}/agents'
        self.assertEqual(self.request('GET',path)[0],401)
        self.login(projects=[self.pid+10]);self.assertEqual(self.request('GET',path)[0],403)
        self.login();self.csrf='invalid';self.assertEqual(self.preview()[0],401)
    def test_dynamic_catalog_plan_and_actual_task_contract(self):
        self.login();code,catalog,_=self.request('GET',f'/api/verification/projects/{self.pid}/agents');self.assertEqual(code,200,catalog)
        self.assertEqual(len(catalog['agents']),2);code,result,_=self.preview();self.assertEqual(code,200,result)
        plan=result['agent_plan'];self.assertEqual({a['agent_id'] for a in plan['selected']},{'repo-analyst','test-engineer'})
        code,draft,_=self.dynamic_draft(plan);self.assertEqual(code,201,draft)
        detail=self.request('GET',f'/api/verification/projects/{self.pid}/tasks/{draft["task_id"]}')[1]
        self.assertEqual(detail['agent_plan']['plan_hash'],plan['plan_hash'])
        task=tasks.resolve_task(self.fixture.f.conn,draft['task_id']);self.assertEqual(tasks.validation(task)['agent_plan']['plan_hash'],plan['plan_hash'])
        self.assertFalse(detail['agent_plan']['execution_authorized'])
    def test_dynamic_duplicate_draft_uses_existing_idempotency(self):
        self.login();p=self.preview()[1]['agent_plan'];first=self.dynamic_draft(p);second=self.dynamic_draft(p)
        self.assertEqual(first[:2],second[:2]);self.assertEqual(first[0],201,first)
        self.assertEqual(self.fixture.f.conn.execute('SELECT COUNT(*) FROM tasks').fetchone()[0],1)
    def test_dynamic_tampered_hash_does_not_create_task(self):
        self.login();p=self.preview()[1]['agent_plan'];p['plan_hash']='f'*64
        self.assertEqual(self.dynamic_draft(p)[0],409)
        self.assertEqual(self.fixture.f.conn.execute('SELECT COUNT(*) FROM tasks').fetchone()[0],0)
    def test_dynamic_old_preview_cannot_cross_operator_sessions(self):
        self.login();p=self.preview()[1]['agent_plan'];self.login()
        self.assertEqual(self.dynamic_draft(p)[0],409)
        self.assertEqual(self.fixture.f.conn.execute('SELECT COUNT(*) FROM tasks').fetchone()[0],0)

    def test_dynamic_missing_execution_tools_denies_approval(self):
        from registry.integrity import sign
        self.login();a=self.store.get('test-engineer');a.permissions=['Read'];a.verification.signature=sign(a,key_file=self.store.home/'local.key');self.store.save(a)
        p=self.preview()[1]['agent_plan'];self.assertTrue(p['gaps'])
        draft=self.dynamic_draft(p)[1]
        self.assertEqual(self.approval(draft['task_id'],draft['contract'],max_micros=0,project_limit_micros=0)[0],409)

    def test_dynamic_manifest_version_change_blocks_old_approval(self):
        self.login();draft=self.dynamic_draft()[1];a=self.store.get('test-engineer');a.version='2.0.0';self.store.save(a)
        self.assertEqual(self.approval(draft['task_id'],draft['contract'],max_micros=0,project_limit_micros=0)[0],409)
    def test_dynamic_dispatch_drift_denied_after_approval(self):
        self.login();draft=self.dynamic_draft()[1];self.assertEqual(self.approval(draft['task_id'],draft['contract'],max_micros=0,project_limit_micros=0)[0],200)
        a=self.store.get('test-engineer');a.runtime['external_data_transfer']=True;self.store.save(a)
        with patch('harness.dispatcher._invoke_supervisor',side_effect=AssertionError('LIVE forbidden')):
            r=ReadyTaskDispatcher(self.fixture.f.root).dispatch_once(task_id=draft['task_id'])
        self.assertNotEqual(r.outcome,'TEST_PASS');self.assertEqual(self.fixture.f.conn.execute('SELECT COUNT(*) FROM runs').fetchone()[0],0)
    def test_dynamic_new_manifest_replacement_requires_new_contract_approval(self):
        from registry.integrity import sign
        self.login();first=self.dynamic_draft()[1];self.approval(first['task_id'],first['contract'],max_micros=0,project_limit_micros=0)
        a=self.store.get('repo-analyst');a.agent_id='alternate-reader';a.name='Alternate reader';a.verification.signature=sign(a,key_file=self.store.home/'local.key');self.store.save(a)
        plan=self.preview(replacements={'repo.analyze':'alternate-reader'})[1]['agent_plan']
        code,second,_=self.dynamic_draft(plan,key='changed_123456789012345',parent=first['task_id']);self.assertEqual(code,201,second)
        self.assertNotEqual(first['contract']['contract_hash'],second['contract']['contract_hash'])
        self.assertRaises(contract.ContractError,contract.require_current,self.fixture.f.conn,second['task_id'],self.fixture.f.root)
    def test_dynamic_unsupported_capability_never_runs_test_as_agent_success(self):
        self.login();p=self.preview('Write documentation')[1]['agent_plan'];self.assertTrue(p['gaps'])
        code,draft,_=self.dynamic_draft(p);self.assertEqual(code,201,draft)
        self.assertEqual(self.approval(draft['task_id'],draft['contract'],max_micros=0,project_limit_micros=0)[0],409)
    def test_dynamic_complete_unsupported_selection_cannot_use_test_shortcut(self):
        from registry.integrity import sign
        self.login();a=self.store.get('repo-analyst');a.capabilities.append('docs.write')
        a.verification.signature=sign(a,key_file=self.store.home/'local.key');self.store.save(a)
        # docs.write requires writes: such capabilities cannot be admitted under
        # the fixed read-only TEST ceiling. Even trusted complete capability
        # metadata must be blocked by execution semantics independently.
        from web_control_plane.agent_registry import make_plan, require_plan
        from supervisor.selection import digest
        from unittest.mock import patch
        env=dict(platform='linux',providers=['TEST'],permissions=['Read','Glob','Grep','Edit','Write','Bash'],max_risk='medium',mode='TEST')
        a.permissions=env['permissions'];a.verification.signature=sign(a,key_file=self.store.home/'local.key');self.store.save(a)
        with patch('web_control_plane.agent_registry.environment',return_value=env):
            plan=make_plan(self.fixture.f.root,self.pid,self.fixture.f.sid,'TEST-principal','Write documentation',operator_session_id='TEST-public-session')
            self.assertEqual(plan['gaps'],[])
            with self.assertRaisesRegex(contract.ContractError,'adapter NOT_AVAILABLE'):
                require_plan(self.fixture.f.root,self.pid,self.fixture.f.sid,plan)
        self.assertEqual(self.fixture.f.conn.execute('SELECT COUNT(*) FROM runs').fetchone()[0],0)

    def test_dynamic_real_dispatch_evidence_actual_gate_denies_completion(self):
        self.login();draft=self.dynamic_draft()[1];self.assertEqual(self.approval(draft['task_id'],draft['contract'],max_micros=0,project_limit_micros=0)[0],200)
        body=dict(idempotency_key='dispatch_123456789012345',expected_revision=draft['contract']['contract_hash'])
        self.assertEqual(self.request('POST',f'/api/verification/projects/{self.pid}/tasks/{draft["task_id"]}/request',body)[0],200)
        with patch('harness.dispatcher._invoke_supervisor',side_effect=AssertionError('LIVE forbidden')):
            result=ReadyTaskDispatcher(self.fixture.f.root).dispatch_once(task_id=draft['task_id'])
        self.assertEqual(result.outcome,'TEST_PASS')
        detail=self.request('GET',f'/api/verification/projects/{self.pid}/tasks/{draft["task_id"]}')[1]
        self.assertEqual(detail['verification']['execution_result']['status'],'PASS');self.assertFalse(detail['verification']['assurance']['gate']['ok'])
        self.assertTrue(detail['evidence_refs']);self.assertEqual(self.fixture.f.conn.execute('SELECT COUNT(*) FROM execution_budget_calls').fetchone()[0],0)
        self.assertNotEqual(detail['verification']['status'],'VERIFIED')

def load_tests(loader,tests,pattern):
    import unittest
    return unittest.TestSuite(DynamicAgentWebTests(name) for name in loader.getTestCaseNames(DynamicAgentWebTests) if name.startswith('test_dynamic_'))
