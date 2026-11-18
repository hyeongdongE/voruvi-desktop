import copy
import unittest

from personal_tools.model import ToolError
from personal_tools.problem import understand, CAPABILITY_IDS, PERMISSIONS


def proposal(request, keys=None, fmt='CSV'):
    return {'schema_version':1,'original_request':request,'problem_summary':'주문 자료의 반복 정리','user_goal':'자료를 하나로 정리',
        'input_requirements':{'format':fmt,'selection':'USER_SELECTED_FILES'},
        'output_requirements':{'format':'CSV','originals':'PRESERVED'},
        'processing_steps':[{'id':k,'version':1,'parameters':{'keys':keys or [],'mode':'EXACT'} if k=='rows.deduplicate' else {}} for k in CAPABILITY_IDS],
        'ambiguity_items':[],'clarification_required':False,'capability_candidates':[{'id':k,'version':1} for k in CAPABILITY_IDS],
        'unsupported_requirements':[],'required_permissions':dict(PERMISSIONS),'risk_level':'LOW_LOCAL_COPY',
        'expected_validation':['row-count','original-values','order','dedup-key','decimal-totals'],'estimated_cost':'UNKNOWN'}


class ProblemAITests(unittest.TestCase):
    def test_subject_particle_does_not_require_scope_confirmation(self):
        request='CSV 합쳐서 주문번호가 같은 행은 중복 제거해줘'
        self.assertEqual(understand(request)['state'],'PLANNING')
        self.assertEqual(understand(request,proposal=proposal(request,['주문번호']))['state'],'PLANNING')

    def test_subject_particle_does_not_hide_other_requirements(self):
        for suffix in [' 암호화해줘',' 원본 삭제해줘',' 중복 제거하지 말고 표시만 해줘',' 다른 파일도 수정해줘']:
            request='CSV 합쳐서 주문번호가 같은 행은 중복 제거해줘'+suffix
            with self.subTest(suffix=suffix):
                self.assertNotEqual(understand(request,proposal=proposal(request,['주문번호']))['state'],'PLANNING')

    def test_free_expression_uses_validated_ai_plan_without_old_grammar_gate(self):
        request='다운받은 CSV들이 흩어져 있어 불편합니다. 주문번호가 겹치는 레코드는 하나만 보관할 도구가 필요해요.'
        self.assertFalse(understand(request)['supported'])
        p=proposal(request,['주문번호']); first=understand(request,proposal=p)
        self.assertTrue(first['clarification_required'])
        result=understand(request,context={'planAccepted':True},proposal=p)
        self.assertTrue(result['supported']); self.assertFalse(result['clarification_required'])
        self.assertEqual(result['processing_requirements']['keys'],['주문번호'])
        self.assertEqual(result['confidence']['source'],'PROVIDER_PROPOSAL')

    def test_missing_format_and_identity_require_answers_without_guessing(self):
        request='매달 받는 주문 자료에서 중복 주문을 하나만 남겨 주세요.'
        p=proposal(request,[],fmt='UNKNOWN')
        result=understand(request,proposal=p)
        self.assertTrue(result['clarification_required'])
        self.assertEqual({a['id'] for a in result['ambiguity_items']},{'inputFormat','keys','planReview'})
        clarified=understand(request,context={'inputFormat':'CSV','keys':['주문번호'],'planAccepted':True},proposal=p)
        self.assertTrue(clarified['supported']); self.assertFalse(clarified['clarification_required'])

    def test_cannot_invent_key_or_ignore_explicit_identity(self):
        request='CSV 합치고 고객번호가 같으면 중복 제거해줘'
        for keys in [['주문번호'],[]]:
            with self.subTest(keys=keys),self.assertRaises(ToolError):understand(request,proposal=proposal(request,keys))

    def test_unsafe_requirements_cannot_be_omitted_by_ai(self):
        for request in ['CSV 합치고 중복 제거 후 원본 삭제','CSV 합치고 중복 제거하고 메일 전송','CSV 합치고 중복 제거하고 월별 매출 합계 계산','CSV 합치고 중복 제거; powershell 실행해','XLSX 합치고 중복 제거해','CSV 합치고 중복 제거하지 말고 표시만 해']:
            with self.subTest(request=request):
                self.assertFalse(understand(request,proposal=proposal(request))['supported'])

    def test_invalid_schema_permission_order_version_and_cost_cannot_execute(self):
        request='CSV 합치고 주문번호가 같으면 중복 제거해줘'
        p=proposal(request,['주문번호'])
        changes=[('required_permissions',{**PERMISSIONS,'network':True}),('processing_steps',list(reversed(p['processing_steps']))),('capability_candidates',[{'id':'shell.exec','version':1}]),('original_request','different'),('estimated_cost',0),('user_goal','x'*1001),('unknown','run code')]
        for key,value in changes:
            bad=copy.deepcopy(p);bad[key]=value
            with self.subTest(key=key),self.assertRaises(ToolError):understand(request,proposal=bad)

    def test_plan_is_not_ready_with_unknown_dedup_intent(self):
        request='CSV 파일들을 한 곳으로 모아 주세요'
        p=proposal(request);p['processing_steps'][3]['parameters']['mode']='UNSPECIFIED'
        r=understand(request,proposal=p)
        self.assertTrue(r['clarification_required'])
        self.assertIn('deduplicate',{a['id'] for a in r['ambiguity_items']})

    def test_existing_factory_can_bind_ai_draft_and_clarify_without_new_call(self):
        import tempfile
        from personal_tools.factory import ToolFactory
        request='매달 받는 주문 자료에서 중복 주문을 하나만 남겨 주세요.'
        with tempfile.TemporaryDirectory() as root:
            f=ToolFactory(root); first=f.action('analyze',{'text':request,'proposal':proposal(request,fmt='UNKNOWN')})
            second=f.action('clarify',{'draftId':first['draftId'],'context':{'inputFormat':'CSV','keys':['주문번호'],'planAccepted':True}})
            self.assertFalse(second['clarification_required']);self.assertEqual(second['original_request'],request)
            self.assertEqual(second['confidence']['source'],'PROVIDER_PROPOSAL')

    def test_ai_cannot_silently_omit_unsupported_or_invent_core_operation(self):
        request='CSV 합치고 주문번호가 같으면 중복 제거하고 암호화해줘'
        self.assertFalse(understand(request,proposal=proposal(request,['주문번호']))['supported'])
        self.assertFalse(understand(request,context={'planAccepted':True},proposal=proposal(request,['주문번호']))['supported'])
        request='CSV 합치고 주문번호가 같으면 중복 제거하고 마법처리해줘'
        p=proposal(request,['주문번호'])
        self.assertEqual(understand(request,proposal=p)['state'],'NEEDS_REVIEW')
        narrowed=understand(request,context={'planAccepted':True},proposal=p)
        self.assertEqual(narrowed['accepted_scope'],'CSV_MERGE_EXACT_DEDUP_ONLY')
        self.assertTrue(narrowed['supported'])
        p['planAccepted']=True
        with self.assertRaises(ToolError):understand(request,proposal=p)

    def test_narrowed_scope_stays_in_run_evidence_when_reusing_old_tool(self):
        import base64,tempfile
        from personal_tools.factory import ToolFactory
        inputs=[{'name':'one.csv','data':base64.b64encode('주문번호,금액\nA1,10\n'.encode()).decode()}]
        with tempfile.TemporaryDirectory() as root:
            f=ToolFactory(root)
            initial=f.action('analyze',{'text':'매달 CSV 합치고 주문번호가 같으면 중복 제거해줘'})
            view=f.action('preview',{'text':initial['original_request'],'draftId':initial['draftId'],'inputs':inputs})
            old=f.action('confirm',{'token':view['token'],'requestId':'old','approved':True})
            request='매달 CSV 합치고 주문번호가 같으면 중복 제거하고 마법처리해줘'
            draft=f.action('analyze',{'text':request,'proposal':proposal(request,['주문번호'])})
            draft=f.action('clarify',{'draftId':draft['draftId'],'context':{'planAccepted':True}})
            view=f.action('preview',{'text':request,'draftId':draft['draftId'],'inputs':inputs})
            self.assertEqual(view['reusedExistingTool']['id'],old['tool']['id'])
            run=f.action('confirm',{'token':view['token'],'requestId':'narrowed','approved':True})
            self.assertEqual(run['requestPlanning']['acceptedScope'],'CSV_MERGE_EXACT_DEDUP_ONLY')
            self.assertEqual(run['requestPlanning']['originalRequest'],request)
            state=ToolFactory(root).action('status',{})
            self.assertEqual(next(r for r in state['runs'] if r['id']==run['id'])['requestPlanning'],run['requestPlanning'])
