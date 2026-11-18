import unittest
from desktop_engine.service import DesktopEngine, EngineError
from supervisor.local_composition import preview as _preview, catalog as _catalog, validate_tasks
from registry.catalog import read_catalog
from registry.store import seed_dir

PROVIDERS=[dict(provider=p,available=True,authenticated=True,active=0) for p in ('codex','claude')]
def catalog():return _catalog(read_catalog(seed_dir()))
def preview(*args,**kwargs):return _preview(*args,agents=read_catalog(seed_dir()),**kwargs)
class CompositionTests(unittest.TestCase):
    def test_explicit_modes_use_declared_minimum_roles_without_changing_auto(self):
        auto=preview('로그인 API 구현',dict(stack=['Node.js']),PROVIDERS)
        same=preview('로그인 API 구현',dict(stack=['Node.js'],mode='AUTO'),PROVIDERS)
        self.assertEqual(auto['tasks'],same['tasks'])
        planning=preview('로그인 API 구현의 방향을 정리',dict(stack=['Node.js'],mode='PLANNING'),PROVIDERS)
        self.assertEqual(planning['analysis']['requiredCapabilities'],['product.plan'])
        self.assertEqual(len(planning['tasks']),1)
        docs=preview('현재 구현을 사용자에게 설명',dict(stack=['Node.js'],mode='DOCUMENTATION'),PROVIDERS)
        self.assertEqual(docs['analysis']['requiredCapabilities'],['docs.write'])
        self.assertEqual(docs['tasks'][0]['agentId'],'technical-writer')
        self.assertTrue(docs['analysis']['modeProfile']['completionCriteria'])
        with self.assertRaises(ValueError):preview('TEST',dict(mode='FAKE'),PROVIDERS)

    def test_explicit_registry_directory_is_read_only_and_not_silently_replaced(self):
        import tempfile,shutil
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp);shutil.copy2(seed_dir()/'technical-writer.json',home/'technical-writer.json')
            self.assertEqual([r['agentId'] for r in _catalog(home=home)],['technical-writer'])
            self.assertEqual(len(_preview('README 작성',{},PROVIDERS,home=home)['tasks']),1)
            self.assertEqual([p.name for p in home.iterdir()],['technical-writer.json'])
            with self.assertRaises(ValueError):_catalog(home=home/'missing')
    def test_local_registry_multi_capability_role_stays_single(self):
        agents=read_catalog(seed_dir());backend=next(a for a in agents if a.agent_id=='backend-implementer')
        backend.capabilities.append('test.write')
        p=_preview('API 구현과 테스트 작성',{},PROVIDERS,agents=agents)
        self.assertEqual(len(p['tasks']),1);self.assertEqual(p['tasks'][0]['agentId'],'backend-implementer')
    def test_no_english_substring_match_or_explicit_negated_write(self):
        p=preview('Build a backend API',{},PROVIDERS)
        self.assertEqual(p['analysis']['requiredCapabilities'],['backend.implement'])
        p=preview('코드를 수정하지 말고 저장소 구조를 설명해줘',{},PROVIDERS)
        self.assertEqual(p['analysis']['requiredCapabilities'],['repo.analyze'])
    def test_small_frontend_request_has_one_role_no_forced_qa_security(self):
        p=preview('현재 React 프로젝트 로그인 화면의 버튼 색상을 수정해줘',{'stack':['React']},PROVIDERS)
        self.assertEqual(len(p['tasks']),1)
        self.assertEqual(p['tasks'][0]['agentId'],'frontend-implementer')
        self.assertEqual(p['analysis']['requiredCapabilities'],['frontend.implement'])
        self.assertEqual(p['estimatedCalls'],1);self.assertEqual(p['analysisCalls'],0)
    def test_auth_and_explicit_tests_cover_exact_declared_capabilities(self):
        p=preview('Spring Boot JWT 로그인 API를 구현하고 테스트까지 작성해줘',{'stack':['Spring Boot']},PROVIDERS)
        self.assertEqual({t['agentId'] for t in p['tasks']},{'backend-implementer','test-engineer'})
        self.assertEqual(p['tasks'][1]['dependsOn'],[p['tasks'][0]['id']])
        self.assertEqual(p['tasks'][1]['workspace'],p['tasks'][0]['workspace'])
        self.assertFalse(p['gaps']);self.assertEqual(p['cost'],'UNKNOWN')
    def test_provider_preference_is_not_a_fixed_role_mapping(self):
        for provider in ['codex','claude']:
            p=preview('API 구현과 테스트 작성',{},PROVIDERS,preferred=provider)
            self.assertEqual({t['provider'] for t in p['tasks']},{provider})
        unavailable=[dict(PROVIDERS[0],authenticated=False),PROVIDERS[1]]
        p=preview('버그 수정',{},unavailable,preferred='codex')
        self.assertTrue(p['gaps']);self.assertTrue(all(t['provider'] is None for t in p['tasks']))
    def test_catalog_declarations_never_gain_governed_trust(self):
        roles=catalog()
        self.assertTrue(all(x['verification']=='NOT_PROVEN' for x in roles))
        self.assertTrue(all(x['executionKind']=='LOCAL_TRUSTED_ROLE_TEMPLATE' for x in roles))
        p=preview('버그를 수정해줘',{},PROVIDERS)
        self.assertEqual(len(p['tasks']),1)
        self.assertTrue(p['tasks'][0]['reason'])
        self.assertEqual({x['agentId'] for x in p['tasks']}&{a.agent_id for a in read_catalog(seed_dir())},{p['tasks'][0]['agentId']})
    def test_unknown_work_and_missing_capability_do_not_invent_agents(self):
        p=preview('그거 알아서 해줘',{},PROVIDERS)
        self.assertTrue(p['analysis']['questions']);self.assertFalse(p['tasks'])
        p=preview('시장 조사 보고서를 작성해줘',{},PROVIDERS)
        self.assertTrue(p['gaps']);self.assertFalse(p['tasks'])
    def test_repeat_preview_is_minimal_and_deterministic(self):
        a=preview('README 문서를 작성해줘',{},PROVIDERS)
        self.assertEqual(a,preview('README 문서를 작성해줘',{},PROVIDERS))
        self.assertEqual(len(a['tasks']),1)
    def test_no_provider_blocks_and_no_unsupported_override(self):
        p=preview('버그 수정',{},[]);self.assertTrue(p['gaps'])
        with self.assertRaises(ValueError):preview('버그 수정',{},PROVIDERS,preferred='made-up')
    def test_validate_edits_checks_coverage_cycles_workspace_and_provider(self):
        p=preview('API 구현과 테스트 작성',{},PROVIDERS);tasks=p['tasks'];caps=p['analysis']['requiredCapabilities']
        self.assertEqual(len(validate_tasks(tasks,caps,catalog(),PROVIDERS)),2)
        import copy
        for mutate in [lambda t:t.pop(),lambda t:t[0].update(provider='unsupported'),
                       lambda t:t[0].update(dependsOn=[t[1]['id']]),lambda t:t[1].update(workspace='other'),
                       lambda t:t[0].update(scope='')]:
            invalid=copy.deepcopy(tasks);mutate(invalid)
            with self.assertRaises(ValueError):validate_tasks(invalid,caps,catalog(),PROVIDERS)
    def test_explicit_independent_tasks_have_distinct_workspaces(self):
        p=preview('독립적으로 API 구현과 README 문서 작성을 병렬로 진행해줘',{},PROVIDERS)
        self.assertEqual(len(p['tasks']),2);self.assertTrue(all(not t['dependsOn'] for t in p['tasks']))
        self.assertEqual(len({t['workspace'] for t in p['tasks']}),2)

class TestWritingIntentTests(unittest.TestCase):
    def test_korean_object_particles_preserve_explicit_test_writing_intent(self):
        for instruction in ('API 구현 후 공개 요구사항을 검증하는 회귀 테스트를 작성한 뒤 기존 테스트까지 실행해줘', 'API 구현 후 시험을 작성한 뒤 테스트 실행해줘'):
            with self.subTest(instruction=instruction):
                p=preview(instruction,{},PROVIDERS)
                self.assertIn('test.write',p['analysis']['requiredCapabilities'])
                qa=next(t for t in p['tasks'] if t['agentId']=='test-engineer')
                self.assertIn('test.write',qa['capabilities'])
                self.assertEqual(len(p['tasks']),2)
                self.assertEqual(p['analysisCalls'],0)
    def test_unneeded_test_writing_keeps_existing_run_only_intent(self):
        for phrase in ('테스트를 작성할 필요 없이', '테스트를 작성할 필요가 없고', '시험을 작성할 필요는 없다. 그러나'):
            with self.subTest(phrase=phrase):
                p=preview('API 구현 후 '+phrase+' 기존 테스트 실행으로 검증해줘',{},PROVIDERS)
                self.assertIn('test.run',p['analysis']['requiredCapabilities'])
                self.assertNotIn('test.write',p['analysis']['requiredCapabilities'])
    def test_nonaffirmative_writing_prefix_never_adds_write_to_run_only(self):
        for phrase in ('테스트를 작성하면 안 되고', '테스트를 작성할 생각은 없고', '테스트를 작성할 예정은 없으며'):
            with self.subTest(phrase=phrase):
                p=preview('API 구현 후 '+phrase+' 기존 테스트 실행으로 검증해줘',{},PROVIDERS)
                self.assertIn('test.run',p['analysis']['requiredCapabilities'])
                self.assertNotIn('test.write',p['analysis']['requiredCapabilities'])
    def test_existing_run_only_request_does_not_gain_test_writing(self):
        p=preview('API 구현 후 기존 테스트 실행으로 검증해줘',{},PROVIDERS)
        self.assertIn('test.run',p['analysis']['requiredCapabilities'])
        self.assertNotIn('test.write',p['analysis']['requiredCapabilities'])
    def test_explicit_test_write_prohibition_remains_excluded(self):
        p=preview('API 구현 후 테스트를 작성하지 말고 검증해줘',{},PROVIDERS)
        self.assertNotIn('test.write',p['analysis']['requiredCapabilities'])

class AdaptiveHostVerificationTests(unittest.TestCase):
    def host(self):
        return dict(kind='PROJECT_ALLOWANCE',grantId='human-grant',commandHash='a'*64,provider='codex')
    def test_simple_run_only_verification_uses_single_implementer_and_retains_requested_capability(self):
        p=preview('API 입력 오류를 수정하고 공개 테스트 실행으로 검증해줘',dict(approvedHostChecks=self.host()),PROVIDERS)
        self.assertEqual(len(p['tasks']),1)
        self.assertIn('test.run',p['analysis']['requestedCapabilities'])
        self.assertNotIn('test.run',p['analysis']['requiredCapabilities'])
        self.assertEqual(p['analysis']['hostResponsibilities'],['test.run'])
        self.assertEqual(p['analysis']['hostVerification']['grantId'],'human-grant')
        self.assertEqual(p['analysisCalls'],0)
    def test_discovery_boolean_is_not_an_approved_host_command(self):
        for ctx in ({},{'hostChecksAvailable':True},{'testCandidates':[{'argv':['node','test.cjs']}]},{'approvedHostChecks':{'available':True}}):
            with self.subTest(ctx=ctx):
                p=preview('API 구현과 테스트 실행으로 검증해줘',ctx,PROVIDERS)
                self.assertEqual(len(p['tasks']),2)
    def test_complex_test_writing_and_explicit_separate_qa_are_preserved(self):
        for instruction,minimum in [('백엔드 API와 프론트엔드를 구현하고 테스트를 작성한 뒤 검증해줘',3),('API 구현과 별도 QA의 테스트 실행으로 검증해줘',2),('기존 테스트 실행으로 검증해줘',1),('API 수정, 테스트 실행, QA를 별도로 수행',2)]:
            with self.subTest(instruction=instruction):
                p=preview(instruction,dict(approvedHostChecks=self.host()),PROVIDERS)
                self.assertEqual(len(p['tasks']),minimum)
                self.assertNotIn('hostResponsibilities',p['analysis'])

class StateCompatibilityTests(unittest.TestCase):
    def test_invalid_composition_is_actionable_400_not_storage_503(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            engine=DesktopEngine(Path(tmp)/'profile')
            with self.assertRaises(EngineError) as caught:
                engine.dispatch('composition.validate',dict(tasks=[],required=[],providers=[]))
            self.assertEqual(caught.exception.code,'COMPOSITION_INVALID');self.assertEqual(caught.exception.status,400)
            self.assertIn('역할',str(caught.exception))
    def test_optional_plans_reopen_in_same_ledger_and_preserve_old_records(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'profile';engine=DesktopEngine(root)
            old={'projects':[],'sessions':[{'id':'old','messages':[{'text':'preserve'}]}],'worktrees':[]}
            engine.dispatch('local.state.write',{'revision':0,'value':old})
            new={**old,'plans':[{'id':'plan-test','version':1,'tasks':[]}]}
            engine.dispatch('local.state.write',{'revision':1,'value':new})
            reopened=DesktopEngine(root).dispatch('local.state.read',{})
            self.assertEqual(reopened['value'],new)
            self.assertEqual(len(list(root.glob('*.sqlite3'))),1)
