"""Validated AI problem proposals; data only, never an execution authority."""
import hashlib
import re

from .model import require, canonical
from .problem import CAPABILITY_IDS, PERMISSIONS, _keys, understand, validate_plan

FIELDS = {'schema_version','original_request','problem_summary','user_goal','input_requirements','output_requirements','processing_steps','ambiguity_items','clarification_required','capability_candidates','unsupported_requirements','required_permissions','risk_level','expected_validation','estimated_cost'}
VALIDATION = ['row-count','original-values','order','dedup-key','decimal-totals']


def structure(p):
    require(type(p) is dict and set(p)==FIELDS, 'AI 문제 정의의 필드가 맞지 않습니다.', 'INVALID_PROPOSAL')
    require(type(p['schema_version']) is int and p['schema_version']==1, '지원하지 않는 AI 문제 정의 버전입니다.', 'INVALID_PROPOSAL')
    for key,limit in [('original_request',2000),('problem_summary',1000),('user_goal',1000)]:
        require(type(p[key]) is str and 0<len(p[key].strip())<=limit and '\0' not in p[key], 'AI 문제 설명의 형식이 맞지 않습니다.', 'INVALID_PROPOSAL')
    require(p['input_requirements'] in [{'format':v,'selection':'USER_SELECTED_FILES'} for v in ['CSV','UNKNOWN']], '지원하지 않는 AI 입력입니다.', 'INVALID_PROPOSAL')
    require(p['output_requirements']=={'format':'CSV','originals':'PRESERVED'} and p['required_permissions']==PERMISSIONS, 'AI가 실행 권한이나 결과 형식을 바꿀 수 없습니다.', 'INVALID_PROPOSAL')
    require(p['risk_level'] in {'LOW_LOCAL_COPY','NEEDS_REVIEW'} and p['estimated_cost']=='UNKNOWN' and p['expected_validation']==VALIDATION, 'AI의 비용·검증 계약이 맞지 않습니다.', 'INVALID_PROPOSAL')
    validate_plan(p['capability_candidates'])
    steps=p['processing_steps']
    require(type(steps) is list and len(steps)==6 and all(type(s) is dict and set(s)=={'id','version','parameters'} for s in steps), 'AI 처리 단계가 맞지 않습니다.', 'INVALID_PROPOSAL')
    validate_plan([{'id':s['id'],'version':s['version']} for s in steps])
    for step in steps:
        params=step['parameters']
        if step['id']=='rows.deduplicate':
            require(type(params) is dict and set(params)=={'keys','mode'} and params['mode'] in {'EXACT','UNSPECIFIED'}, '중복 처리 방식이 맞지 않습니다.', 'INVALID_PROPOSAL')
            _keys(params['keys'])
        else: require(params=={}, '허용하지 않는 AI 작업 옵션입니다.', 'INVALID_PROPOSAL')
    issues=p['unsupported_requirements']; questions=p['ambiguity_items']
    require(type(issues) is list and len(issues)<=10 and all(type(v) is str and 0<len(v)<=200 and '\0' not in v for v in issues), '미지원 요청의 형식이 맞지 않습니다.', 'INVALID_PROPOSAL')
    require(type(questions) is list and len(questions)<=10 and type(p['clarification_required']) is bool and p['clarification_required']==bool(questions), '확인 질문의 상태가 맞지 않습니다.', 'INVALID_PROPOSAL')
    for q in questions:
        require(type(q) is dict and set(q)=={'id','question','options'} and q['id'] in {'inputFormat','deduplicate','keys','provider-note'} and type(q['question']) is str and 0<len(q['question'])<=200 and type(q['options']) is list and len(q['options'])<=8 and all(type(v) is str and 0<len(v)<=80 for v in q['options']), '확인 질문의 형식이 맞지 않습니다.', 'INVALID_PROPOSAL')
    return p


def understand_ai(request, context, p):
    structure(p)
    require(p['original_request']==request, 'AI 응답의 원래 요청이 달라졌습니다.', 'INVALID_PROPOSAL')
    require(context is None or type(context) is dict and not set(context)-{'inputFormat','keys','deduplicate','planAccepted'}, '확인 답변의 형식이 맞지 않습니다.')
    context=context or {}
    require('planAccepted' not in context or context['planAccepted'] is True, '처리 범위를 명시적으로 확인해 주세요.')
    local=understand(request,{k:v for k,v in context.items() if k!='planAccepted'})
    uncovered=any('확인하지 못한 표현' in v or '구체적으로 알려' in v for v in local['unsupported_requirements'])
    unsupported=[v for v in local['unsupported_requirements'] if '확인하지 못한 표현' not in v and '구체적으로 알려' not in v]
    unsupported+=p['unsupported_requirements']
    fmt='CSV' if re.search('csv',request,re.I) or context.get('inputFormat')=='CSV' else 'UNKNOWN'
    params=p['processing_steps'][3]['parameters']; keys=params['keys']
    explicit=local['processing_requirements']['keys']
    if explicit: require(not keys or keys==explicit, 'AI가 지정된 중복 기준을 바꿨습니다.', 'INVALID_PROPOSAL')
    if explicit and not keys and 'keys' not in context: require(False, 'AI가 지정된 중복 기준을 누락했습니다.', 'INVALID_PROPOSAL')
    if 'keys' in context:
        require(not keys or keys==context['keys'], 'AI 제안과 확인한 중복 기준이 다릅니다.', 'INVALID_PROPOSAL')
        keys=context['keys']
    else: require(all(k in request for k in keys), 'AI가 요청에 없는 중복 기준을 만들었습니다.', 'INVALID_PROPOSAL')
    questions=[]
    if fmt=='UNKNOWN': questions.append({'id':'inputFormat','question':'자료가 CSV 파일인가요?','options':['CSV']})
    if params['mode']=='UNSPECIFIED' and context.get('deduplicate')!='EXACT': questions.append({'id':'deduplicate','question':'모든 값이 같은 행의 중복도 정리할까요?','options':['EXACT']})
    elif not keys and context.get('deduplicate')!='EXACT': questions.append({'id':'keys','question':'어떤 열이 같으면 같은 자료인가요? 열 이름을 입력하거나 모든 값이 같은 행만 정리할 수 있어요.','options':['EXACT']})
    for q in p['ambiguity_items']:
        if q['id']=='provider-note': questions.append({'id':'provider-note','question':q['question'],'options':[]})
    if uncovered and not context.get('planAccepted'):
        questions.append({'id':'planReview','question':'전체 요청을 해결할 수 있는지는 아직 확인하지 못했어요. 현재 지원하는 CSV 합치기와 정확한 중복 정리만 수행하고, 다른 작업은 진행하지 않는 범위로 바꿀까요?','options':['CSV_ONLY']})
    base=understand('CSV 합치고 중복 제거해줘', {'inputFormat':'CSV','deduplicate':'EXACT','keys':keys})
    base.update(original_request=request,problem=request,problem_summary=p['problem_summary'],user_goal=p['user_goal'],
                problem_id=hashlib.sha256(canonical({'request':request,'context':context,'proposal':p}).encode()).hexdigest()[:32],
                confidence={'source':'PROVIDER_PROPOSAL','calibrated':False,'score':None},method='AI 제안의 구조·기능·권한을 별도로 확인',
                ambiguity_items=questions,clarification_required=bool(questions),unsupported_requirements=unsupported,
                supported=not unsupported and fmt=='CSV',state='BLOCKED' if unsupported else 'NEEDS_REVIEW' if questions else 'PLANNING',
                risk_level='NEEDS_REVIEW' if questions or unsupported else 'LOW_LOCAL_COPY',
                estimated_cost={'modelRequests':'UNKNOWN','supplierBill':'UNKNOWN','reuseModelRequests':0},cost={'modelRequests':'UNKNOWN','supplierBill':'UNKNOWN','currency':'USD'})
    base['required_inputs']['format']=fmt
    if context.get('planAccepted'):
        base['accepted_scope']='CSV_MERGE_EXACT_DEDUP_ONLY'
        base['problem_summary']='사용자가 확인한 범위: CSV 합치기와 정확한 중복 정리. 원래 요청의 다른 작업은 수행하지 않습니다.'
    base['processing_requirements']['keys']=keys
    base['processing_requirements']['blankKeys']='BLOCK' if keys else 'EXACT_ROW_VALUES'
    base['confirmation']=unsupported[0] if unsupported else '빠진 조건을 확인해 주세요.' if questions else '처리 기준과 실제 결과를 확인하고 등록해 주세요.'
    if re.search('매달|매월|월별',request) and any('주문' in k for k in keys): base['label']='월별 주문 CSV 정리'
    elif keys: base['label']=('·'.join(keys)+' 기준 CSV 정리')[:80]
    return base
