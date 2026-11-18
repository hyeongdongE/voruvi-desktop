"""Pure Local Trusted contracts/decisions. Never grants Governed authority."""
from dataclasses import asdict
import hashlib
import json
import re
from supervisor.artifacts import Finding

STATES={'PASS','FAIL','INCONCLUSIVE','BLOCKED','NOT_RUN','STALE'}
KINDS={'manual','file_exists','file_contains','file_json','changed','command','review','change_scope'}

def _text(value,limit=2000):
    if not isinstance(value,str) or not value.strip() or len(value)>limit:raise ValueError('검증 조건의 입력 길이와 형식을 확인하세요.')
    return value

def _path(value):
    value=_text(value,1024).replace('\\','/')
    if value.startswith('/') or any(p in ('','..','.') or re.search(r'[:*?<>|\x00]',p) for p in value.split('/')):raise ValueError('검증 파일은 작업 공간 안의 상대 경로를 사용하세요.')
    return value


def _scope_paths(paths):
    if not isinstance(paths,list) or len(paths)>60:raise ValueError('변경 허용 경로는 상대 경로 배열 60개 이내로 입력하세요.')
    result=[]
    for path in paths:
        value=_text(path,1024).replace('\\','/')
        parts=value.split('/')
        if value.startswith('/') or any(p in ('','..','.') or p.lower()=='.git' or p.endswith(('.', ' ')) or re.search(r'[:?<>|"\x00-\x1f]',p) or re.match(r'^(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)',p,re.I) or '**' in p and (p!='**' or i!=len(parts)-1) for i,p in enumerate(parts)):
            raise ValueError('작업 공간의 상대 경로와 * 또는 마지막 /**만 사용할 수 있어요.')
        result.append(value)
    return list(dict.fromkeys(result))


def contract(value,task_ids,plan_version,version):
    if not isinstance(value,dict) or set(value)-{'criteria','policy','budget'}:raise ValueError('검증 계약 형식을 확인하세요.')
    criteria=value.get('criteria')
    if not isinstance(criteria,list) or not 1<=len(criteria)<=24:raise ValueError('검증 조건은 1~24개로 구성하세요.')
    result=[];ids=set()
    for c in criteria:
        if not isinstance(c,dict) or set(c)-{'id','taskId','label','kind','required','path','expected','argv','protectedPaths','timeoutMs','provider','allowedPaths'}:raise ValueError('검증 조건 형식을 확인하세요.')
        cid=_text(c.get('id'),80)
        if not re.fullmatch(r'[A-Za-z0-9_-]+',cid) or cid in ids:raise ValueError('검증 조건 ID가 중복되거나 올바르지 않습니다.')
        ids.add(cid)
        if c.get('taskId') not in task_ids or c.get('kind') not in KINDS or type(c.get('required')) is not bool:raise ValueError('담당 작업과 검증 방법/필수 여부를 확인하세요.')
        item=dict(id=cid,taskId=c['taskId'],label=_text(c.get('label')),kind=c['kind'],required=c['required'])
        if c.get('path') is not None:item['path']=_path(c['path'])
        if item['kind'].startswith('file_') and 'path' not in item:raise ValueError('확인할 파일 경로를 입력하세요.')
        if item['kind'] in ('file_contains','file_json'):
            item['expected']=_text(c.get('expected'),12000)
            if item['kind']=='file_json':json.loads(item['expected'])
        if item['kind']=='command':
            argv=c.get('argv')
            if not isinstance(argv,list) or not 1<=len(argv)<=32:raise ValueError('검사 명령은 실행파일과 인자의 배열로 명시하세요.')
            item['argv']=[_text(a,2048) for a in argv]
            timeout=c.get('timeoutMs',60000)
            if type(timeout) is not int or not 1000<=timeout<=120000:raise ValueError('검사 시간 제한은 1~120초입니다.')
            item['timeoutMs']=timeout
            paths=c.get('protectedPaths',[])
            if not isinstance(paths,list) or len(paths)>30:raise ValueError('고정할 테스트 파일 목록을 확인하세요.')
            item['protectedPaths']=[_path(p) for p in paths]
        if item['kind']=='change_scope' and 'allowedPaths' in c:item['allowedPaths']=_scope_paths(c['allowedPaths'])
        if item['kind']=='review':
            if c.get('provider') not in ('codex','claude'):raise ValueError('Reviewer Provider를 선택하세요.')
            item['provider']=c['provider']
        result.append(item)
    policy=value.get('policy',{});budget=value.get('budget',{})
    if not isinstance(policy,dict) or set(policy)-{'enabled','maxRework'} or not isinstance(budget,dict) or set(budget)-{'codex','claude'}:raise ValueError('재작업 정책과 추가 호출 예산을 확인하세요.')
    maximum=policy.get('maxRework',1);enabled=policy.get('enabled',True)
    if type(enabled) is not bool or type(maximum) is not int or not 0<=maximum<=2:raise ValueError('자동 재작업 상한은 최대 2회입니다.')
    limits={p:budget.get(p,0) for p in ('codex','claude')}
    if any(type(n) is not int or not 0<=n<=24 for n in limits.values()):raise ValueError('추가 Provider 호출 수는 0~24회로 지정하세요.')
    data=dict(version=version,planVersion=plan_version,criteria=result,policy=dict(enabled=enabled,maxRework=maximum),budget=limits,cost='UNKNOWN',mode='LOCAL_TRUSTED')
    data['hash']=hashlib.sha256(json.dumps(data,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
    return data

def assess(criteria,evidence,fingerprint):
    rows=[];findings=[]
    for c in criteria:
        e=next((e for e in reversed(evidence) if e.get('criterionId')==c['id']),None)
        status=e.get('status','INCONCLUSIVE') if e else 'NOT_RUN'
        if status not in STATES:status='INCONCLUSIVE'
        if e and e.get('sourceFingerprint')!=fingerprint:status='STALE'
        rows.append(dict(criterionId=c['id'],taskId=c['taskId'],required=c['required'],status=status,evidenceId=e.get('id') if e else None))
        if status=='FAIL':
            f=asdict(Finding(severity='major' if c['required'] else 'minor',summary=c['label']+' 검증 실패',pack='local-verification',against=c['taskId'],requirement_id=c['id'],detail=json.dumps(e.get('result',{}),ensure_ascii=False)[:6000]))
            findings.append({**f,'evidenceIds':[e['id']],'expected':c.get('expected') or c['label'],'status':'OPEN'})
    required=[r['status'] for r in rows if r['required']]
    status=next((s for s in ['FAIL','BLOCKED','STALE','INCONCLUSIVE'] if s in required),None)
    if status is None:status='PASS' if required and all(s=='PASS' for s in required) else 'INCONCLUSIVE'
    return dict(status=status,rows=rows,findings=findings,counts=dict(total=len(rows),required=len(required),**{s.lower():sum(r['status']==s for r in rows) for s in STATES}))

def review(text,evidence_ids,criterion_ids,fingerprint):
    try:
        text=text.strip()
        if text.startswith('```'):text=re.sub(r'^```(?:json)?\s*|\s*```$','',text)
        value=json.loads(text)
        if not isinstance(value,dict) or value.get('status') not in ('PASS','FAIL','INCONCLUSIVE') or value.get('sourceFingerprint')!=fingerprint:raise ValueError()
        refs=value.get('evidenceIds');covered=value.get('reviewedCriteria')
        if not isinstance(refs,list) or not refs or not set(refs)<=set(evidence_ids) or not isinstance(covered,list) or set(covered)!=set(criterion_ids):raise ValueError()
        reason=_text(value.get('reason'),6000)
        return dict(status=value['status'],reason=reason,evidenceIds=refs,reviewedCriteria=covered)
    except (ValueError,TypeError,KeyError):return dict(status='INCONCLUSIVE',reason='현재 Evidence와 조건을 인용한 구조화된 Reviewer 결과가 필요합니다.')
