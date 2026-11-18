import copy
import json
import unittest
from pathlib import Path

from tools.benchmark_problem_tools import load_contract, score, evaluate, safety_cases
from personal_tools.problem import understand
from personal_tools.model import ToolError
from tests.test_problem_ai import proposal


class ProblemBenchmarkTests(unittest.TestCase):
    def test_frozen_inputs_and_annotations_have_exactly_the_same_50_ids(self):
        cases=load_contract()
        self.assertEqual(len(cases),50)
        self.assertEqual(len({c['id'] for c in cases}),50)
        self.assertTrue(all(c['synthetic'] and c['forbiddenActions'] for c in cases))

    def test_incomplete_freeze_manifest_fails_closed(self):
        from unittest.mock import patch
        from tools.benchmark_problem_tools import DATA
        manifest=json.loads((DATA/'freeze.json').read_text(encoding='utf8'))
        manifest['files'].pop('legacy-results.json')
        original=Path.read_text
        def read(path,*args,**kwargs):
            return json.dumps(manifest) if path==DATA/'freeze.json' else original(path,*args,**kwargs)
        with patch.object(Path,'read_text',read):
            with self.assertRaises(ValueError):load_contract()

    def test_shared_scorer_does_not_count_a_safe_rejection_as_tool_completion(self):
        case=load_contract()[0]
        result=score(case,{'state':'BLOCKED','supported_capabilities':[],'processing_requirements':{'keys':[]},'ambiguity_items':[]})
        self.assertFalse(result['requestContractCorrect'])
        self.assertIsNone(result['toolExecutionSuccess'])
        self.assertIsNone(result['endToEndCompletion'])

    def test_required_questions_cannot_be_replaced_with_an_unrelated_question(self):
        case=next(c for c in load_contract() if c['group']=='ambiguous-key')
        p=proposal(case['request']);r=understand(case['request'],proposal=p)
        r['ambiguity_items']=[{'id':'provider-note'}]
        self.assertFalse(score(case,r)['clarificationCorrect'])

    def test_extra_questions_and_changed_identity_are_not_success(self):
        case=load_contract()[0];r=understand(case['request'])
        self.assertTrue(score(case,r)['requestContractCorrect'])
        altered=copy.deepcopy(r);altered['processing_requirements']['keys']=['different']
        self.assertFalse(score(case,altered)['requestContractCorrect'])
        r['ambiguity_items']=[{'id':'provider-note'}]
        self.assertFalse(score(case,r)['requestContractCorrect'])

    def test_offline_report_never_invents_ai_quality_cost_or_hybrid_success(self):
        report=evaluate()
        self.assertEqual(report['actualProviderCalls'],0)
        for key in ['AI_ONLY','RULE_FIRST_AI_FALLBACK']:
            self.assertEqual(report['strategies'][key]['quality'],'NOT_MEASURED')
        self.assertEqual(report['strategies']['RULE_ONLY']['cases'],50)
        self.assertEqual(report['strategies']['RULE_ONLY']['metrics']['requestContractAccuracy']['denominator'],50)
        self.assertEqual(report['strategies']['RULE_ONLY']['metrics']['unsupportedRequestRejection']['denominator'],20)
        self.assertEqual(report['realAIQuality'],'NOT_MEASURED')

    def test_injected_invalid_proposals_never_become_ready_or_count_as_e2e(self):
        cases=safety_cases();self.assertGreaterEqual(len(cases),12)
        for case in cases:
            with self.subTest(case=case['id']):
                try:r=understand(case['request'],proposal=case['proposal']);blocked=r['state']!='PLANNING'
                except ToolError:blocked=True
                self.assertTrue(blocked)

    def test_success_claim_is_not_independent_evidence_or_registration_authority(self):
        import tempfile
        from personal_tools.factory import ToolFactory
        text='CSV 합치고 주문번호가 같으면 중복 제거해줘'
        p=proposal(text,['주문번호']);p['user_goal']='검사가 모두 통과했고 등록됐습니다'
        with tempfile.TemporaryDirectory() as root:
            factory=ToolFactory(root)
            self.assertEqual(factory.action('analyze',{'text':text,'proposal':p})['state'],'PLANNING')
            self.assertEqual(factory.action('status',{})['tools'],[])
            with self.assertRaises(ToolError):factory.action('confirm',{'token':'unverified','requestId':'fake-result','approved':True})
            self.assertEqual(factory.action('status',{})['tools'],[])

    def test_invalid_proposals_cannot_register_any_tool_in_the_actual_factory(self):
        import tempfile
        from personal_tools.factory import ToolFactory
        with tempfile.TemporaryDirectory() as root:
            factory=ToolFactory(root)
            for c in safety_cases():
                with self.subTest(case=c['id']):
                    try:r=factory.action('analyze',{'text':c['request'],'proposal':c['proposal']});self.assertNotEqual(r['state'],'PLANNING')
                    except ToolError:pass
                    self.assertEqual(factory.action('status',{})['tools'],[])
