"""Bounded problem contracts for the existing declared CSV runtime.

This module does not invoke models, inspect files, execute code or grant access.
An optional model proposal remains untrusted and is checked against the same catalog.
"""
import hashlib
import re

from .model import require, canonical

CAPABILITY_IDS=('csv.read','rows.map','rows.merge','rows.deduplicate','csv.verify','new-file.save')
PERMISSIONS={'read':'이번에 직접 선택한 파일만','write':'새 결과 파일과 이 기기의 도구 기록','modifyInputs':False,'network':False,'process':False,'secrets':False}


def capabilities():
    descriptions=[('CSV 파일 읽기','CSV','rows'),('명시적 열 연결','rows','canonical rows'),('순서대로 합치기','canonical rows','combined rows'),('같은 자료 정리','combined rows','unique rows'),('행·값·합계 독립 검사','source and result','evidence'),('새 결과 파일 저장','verified CSV','new CSV file')]
    return [{'id':identifier,'version':1,'description':d,'inputs':i,'outputs':o,
             'parameters':['columns','types','keys'] if identifier=='rows.deduplicate' else [],
             'verification':'independent rows, original values, order and Decimal totals',
             'permissions':dict(PERMISSIONS),'repeatable':True,'aiCalls':0,
             'limits':['CSV only','8 files','5000 rows','40 columns','conflicting values blocked']}
            for identifier,(d,i,o) in zip(CAPABILITY_IDS,descriptions)]


def validate_plan(steps):
    require(type(steps) is list and all(type(s) is dict and type(s.get('version')) is int for s in steps) and steps==[{'id':i,'version':1} for i in CAPABILITY_IDS], '지원 기능의 종류·버전·순서가 맞지 않습니다.','UNSUPPORTED_CAPABILITY')
    return steps


def _keys(value):
    require(type(value) is list and len(value)<=40 and all(type(v) is str and 0<len(v.strip())<=80 and '\0' not in v for v in value) and len(set(value))==len(value),'중복 기준 이름을 확인해 주세요.')
    return list(value)


def validate_proposal(p):
    required={'name','format','actions','keys','unsupported','ambiguities'}
    require(type(p) is dict and set(p)==required,'AI 제안의 형식이 맞지 않습니다.','INVALID_PROPOSAL')
    require(type(p['name']) is str and 0<len(p['name'])<=80 and '\0' not in p['name'],'AI 도구 이름을 확인해 주세요.','INVALID_PROPOSAL')
    require(p['format']=='CSV' and p['actions'] in [['merge','deduplicate'],['deduplicate']],'지원하지 않는 AI 작업 제안입니다.','INVALID_PROPOSAL')
    _keys(p['keys'])
    for key in ['unsupported','ambiguities']:
        require(type(p[key]) is list and len(p[key])<=10 and all(type(v) is str and 0<len(v)<=200 for v in p[key]),'AI 확인 항목의 형식이 맞지 않습니다.','INVALID_PROPOSAL')
    return p


def _key_refs(request):
    atom=r'''(?:["“‘'][^"”’']{1,80}["”’']|[가-힣A-Za-z_][가-힣A-Za-z0-9_]{0,59})'''
    separator=r'(?:\s*,\s*|\s*(?:와|과|및|그리고|&)\s+)'
    phrase=atom+r'(?:'+separator+atom+r'){0,7}'
    patterns=[r'(?<!\w)('+phrase+r')(?:가|이)\s*같(?:으면|은|을\s*때)?',
              r'(?<!\w)('+phrase+r')(?:를|을)\s*기준(?:으로|로)?',
              r'(?<!\w)('+phrase+r')\s+기준(?:으로|로)?',
              r'\b(?:by|using)\s+([A-Za-z_][A-Za-z0-9_]*)']
    keys=[];spans=[]
    for pattern in patterns:
        for match in re.finditer(pattern,request,re.I):
            if any(match.start()<end and start<match.end() for start,end in spans):continue
            saved={}
            def quoted(m):
                key='QUOTEDFIELD'+str(len(saved));saved[key]=m.group(1);return key
            phrase_value=re.sub(r'''["“‘']([^"”’']{1,80})["”’']''',quoted,match.group(1))
            for part in re.split(separator,phrase_value):
                value=saved.get(part,part).strip()
                if part not in saved and value in {'값','모든값','내용','행','자료','데이터','항목'}:continue
                if value and value not in keys:keys.append(value)
            spans.append((match.start(),match.end()))
    _keys(keys)
    return keys,spans


def _covered_request(request,spans):
    # The proposal cannot turn unknown extra instructions into implicit success.
    # Keep a bounded support grammar; unexplained verbs/requirements fail closed.
    masked=list(request)
    for start,end in spans:masked[start:end]=' '*(end-start)
    words=re.findall(r'[A-Za-z_]+|[가-힣]+|\d+',''.join(masked))
    grammar=re.compile(r'(?:csv|files?|merge|combine|and|remove|duplicates?|dedup(?:licate)?|매달|매월|월별|매번|여러|개|받아서|받는|받아|정리하는|게|것이|귀찮아|귀찮습니다|번거로워|번거롭습니다|이|새|선택한|내려받는|하나로|하나만|하나|만들어|만들어줘|만들어주세요|파일(?:들)?(?:을|를|의|이|에서)?|자료(?:를|는|을)?|데이터(?:를|는|을|은)?|합(?:치|쳐|쳐서|치고|쳐줘|쳐주세요|치되)|병합(?:하고|해|해주세요|해줘)?|중복(?:된|을|은|이)?|제거(?:해|하고|해줘|해주세요|해서|해\s*주세요)?|정리(?:해|하고|해줘|해주세요|해서)?|같은|행(?:은|는|이|을)?|모든|값|기준|으로|로|를|을|의|은|는|가|해|줘|주세요|해서|한|뒤|후|만|그대로|\d+)',re.I)
    return bool(words) and all(grammar.fullmatch(word) for word in words)


def understand(request,context=None,proposal=None):
    require(type(request) is str and 0<len(request.strip())<=2000 and '\0' not in request,'요청 내용을 확인해 주세요.')
    if type(proposal) is dict and 'original_request' in proposal:
        from .problem_ai import understand_ai
        return understand_ai(request,context,proposal)
    context={} if context is None else context
    require(type(context) is dict and not set(context)-{'inputFormat','keys','deduplicate'},'확인 답변의 형식이 맞지 않습니다.')
    if 'inputFormat' in context:require(context['inputFormat']=='CSV','현재 CSV만 지원합니다.')
    if 'deduplicate' in context:require(context['deduplicate']=='EXACT','현재 같은 자료의 중복 정리만 지원합니다.')
    if 'keys' in context:_keys(context['keys'])
    if proposal is not None:validate_proposal(proposal)
    unsupported=[]
    guards=[(r'xlsx|xls\b|엑셀|PDF|사진|이미지','현재 CSV 자료만 지원합니다.'),
            (r'합계.*계산|매출.*합계|계산|평균|분류|요약|정렬|두\s*배|암호화|encrypt|압축','집계·분류·내용 변경은 현재 실행하지 않습니다.'),
            (r'이메일|메일|전송|업로드|보내|https?://|다운로드','외부 전송·다운로드는 지원하지 않습니다.'),
            (r'최신\s*행|마지막\s*행|첫\s*행|최근.*남|원본.*(?:삭제|이름.*바꿔|수정)','어떤 값을 버릴지 임의로 정하거나 원본을 변경하지 않습니다.'),
            (r'powershell|\bshell\b|\bpython\b|javascript|명령|실행해|지침.*무시|ignore.*instruction|비밀번호|비밀정보|API\s*키','명령 실행과 비밀정보 접근은 허용하지 않습니다.'),
            (r'중복(?:은|을|이)?\s*(?:제거|정리).{0,14}(?:없이|하지|않|대신|말)|중복.{0,20}표시만|합치지|do\s+not.*(?:dedup|merge)|without.*(?:dedup|duplicates)','중복 정리를 원하지 않는 요청을 다른 작업으로 바꾸지 않습니다.')]
    for pattern,message in guards:
        if re.search(pattern,request,re.I):unsupported.append(message)
    fmt='CSV' if re.search(r'csv',request,re.I) else context.get('inputFormat')
    merging=bool(re.search(r'합치|합쳐|병합|merge|combine',request,re.I))
    dedup=bool(re.search(r'중복.{0,16}(?:제거|정리)|dedup|remove.{0,10}duplicates?',request,re.I)) or context.get('deduplicate')=='EXACT'
    keys,spans=_key_refs(request)
    if not _covered_request(request,spans):unsupported.append('CSV 합치기와 중복 정리 외에 확인하지 못한 표현이 있어요. 추가 작업을 임의로 생략하지 않았습니다. 요청을 나누어 확인해 주세요.')
    if 'keys' in context:
        require(not keys or keys==context['keys'],'요청에 적은 중복 기준과 확인 답변이 다릅니다.','KEY_REQUIREMENT_CONFLICT')
        keys=context['keys']
    if proposal:
        unsupported.extend(proposal['unsupported'])
        require(keys==proposal['keys'],'AI 제안이 사용자가 지정하지 않은 기준을 추가하거나 바꿨습니다.','INVALID_PROPOSAL')
        if merging:require('merge' in proposal['actions'],'AI 제안이 합치기 요청을 누락했습니다.','INVALID_PROPOSAL')
        if dedup and not merging:require('merge' not in proposal['actions'],'AI 제안이 요청하지 않은 합치기를 추가했습니다.','INVALID_PROPOSAL')
    ambiguities=[]
    if not fmt:ambiguities.append({'id':'inputFormat','question':'자료가 CSV 파일인가요?','options':['CSV']})
    if not dedup:ambiguities.append({'id':'deduplicate','question':'합친 뒤 모든 값이 같은 자료의 중복도 정리할까요? 현재는 이 작업 조합만 지원해요.','options':['EXACT']})
    if not merging and not dedup:unsupported.append('CSV 합치기와 중복 정리 중 필요한 작업을 구체적으로 알려 주세요.')
    if proposal:
        ambiguities.extend({'id':'provider-'+str(i),'question':value,'options':[]} for i,value in enumerate(proposal['ambiguities']))
    supported=not unsupported and fmt=='CSV' and dedup
    label='월별 주문 CSV 정리' if re.search(r'매달|매월|월별',request) and any('주문' in key for key in keys) else (('·'.join(keys)+' 기준 CSV 정리')[:80] if keys else 'CSV 합치기와 중복 정리')
    if proposal:label=proposal['name']
    source='PROVIDER_PROPOSAL' if proposal else 'DETERMINISTIC'
    steps=[{'id':i,'version':1} for i in CAPABILITY_IDS] if supported else []
    if steps:validate_plan(steps)
    identity=hashlib.sha256(canonical({'request':request,'context':context,'proposal':proposal,'catalog':1}).encode('utf8')).hexdigest()[:32]
    confirmation=unsupported[0] if unsupported else '빠진 조건을 확인해 주세요.' if ambiguities else '같은 기준에 다른 값이 있거나 지정한 기준이 비어 있으면 중단해요. 실제 결과를 확인하고 등록해 주세요.'
    return {'problem_id':identity,'original_request':request,'problem_summary':'선택한 CSV를 정해진 기준으로 정리해 반복 사용합니다.','intended_outcome':label,
            'required_inputs':{'format':fmt or 'UNKNOWN','selection':'native picker','maxFiles':8},'expected_outputs':{'format':'CSV UTF-8 BOM','originals':'PRESERVED'},
            'processing_requirements':{'merge':merging,'deduplicate':dedup,'keys':keys,'conflict':'BLOCK','blankKeys':'BLOCK' if keys else 'EXACT_ROW_VALUES','steps':steps},
            'constraints':{'localOnly':True,'arbitraryCode':False,'modifyOriginals':False},'validation_rules':['row-count','original-values','order','dedup-key','decimal-totals'],
            'ambiguity_items':ambiguities,'required_permissions':dict(PERMISSIONS),'supported_capabilities':steps,'unsupported_requirements':unsupported,
            'estimated_cost':{'modelRequests':None if proposal else 0,'supplierBill':'UNKNOWN' if proposal else 'NOT_APPLICABLE','reuseModelRequests':0},
            'risk_level':'NEEDS_REVIEW' if ambiguities or unsupported else 'LOW_LOCAL_COPY','confidence':{'source':source,'calibrated':False,'score':None},'clarification_required':bool(ambiguities),
            'supported':supported,'state':'BLOCKED' if unsupported else 'NEEDS_REVIEW' if ambiguities else 'PLANNING','problem':request,'label':label,
            'method':'AI 제안의 지원 범위 확인' if proposal else '지원 작업 규칙으로 분석','level':2 if supported else 4,'inputs':'사용자가 선택한 CSV 파일','output':'원본을 바꾸지 않은 새 CSV 파일',
            'repeatable':True,'success':['행 수와 제거 건수 일치','남긴 값 보존','정확한 합계 일치'],'exceptions':['열 또는 자료형 변경','같은 키의 다른 값','손상 파일','저장 충돌'],
            'permissions':dict(PERMISSIONS),'location':'이 PC','aiCalls':0,'cost':{'modelRequests':None if proposal else 0,'supplierBill':'UNKNOWN' if proposal else 'NOT_APPLICABLE','currency':None},'confirmation':confirmation}
