"""Local Trusted role composition; declarations never become Governed trust.

Uses the read-only Registry and existing vocabulary/hints/exclusion rules. Native
CLI probes are supplied by Desktop; this module never executes a Provider.
"""
from itertools import combinations
from pathlib import Path
import re
from registry.catalog import read_catalog, manifest_hash
from registry.models import CAPABILITIES
from registry.store import seed_dir, registry_home
from supervisor.capability import HINTS, ACTION_WORDS
from supervisor.team import excluded_by_rule


def catalog(agents=None,home=None,required=True):
    if agents is None:
        directory=Path(home) if home is not None else registry_home()
        if home is not None and required and not directory.is_dir():raise ValueError('설정된 Registry 폴더가 없습니다.')
        agents=read_catalog(directory if directory.is_dir() else seed_dir())
    return [dict(agentId=a.agent_id,role=a.name,description=a.description,
                 capabilities=list(a.capabilities),manifestHash=manifest_hash(a),
                 instructions=a.instructions,restrictions=list(a.non_responsibility),
                 inputContract=list(a.input_contract),outputContract=a.output_contract,
                 permissions=list(a.permissions),verification='NOT_PROVEN',
                 provenance=a.source,executionKind='LOCAL_TRUSTED_ROLE_TEMPLATE',
                 runtime=a.runtime,exclusions=list(a.non_selection_rule)) for a in agents]


def _provider(roles, providers, preferred=None):
    if preferred is not None and preferred not in ('codex','claude'):
        raise ValueError('지원하지 않는 Provider입니다.')
    valid=[p for p in providers if p.get('provider') in ('codex','claude') and
           p.get('available') is True and p.get('authenticated') is True and
           (preferred is None or p['provider']==preferred)]
    metadata=roles.get('runtime') or {}
    if metadata:
        if (metadata.get('availability')!='available' or 'windows' not in metadata.get('supported_platforms',[])
                or 'LOCAL_TRUSTED' not in metadata.get('execution_modes',[])):return None
        valid=[p for p in valid if p['provider'] in metadata.get('provider_requirements',[])]
    return min(valid,key=lambda p:(p.get('active',0),p['provider']))['provider'] if valid else None


def _requirements(instruction, context):
    mode=context.get('mode','AUTO')
    if mode not in ('AUTO','PLANNING','DEVELOPMENT','DOCUMENTATION'):raise ValueError('Unsupported task mode')
    if mode=='PLANNING':return ['product.plan'],[]
    if mode=='DOCUMENTATION':return ['docs.write'],[]
    text=instruction.lower();caps=[]
    def has(words):return any(bool(re.search(r'(?<![a-z0-9_])'+re.escape(w)+r'(?![a-z0-9_])',text)) if w.isascii() and len(w)<=3 else w in text for w in words)
    build=has(ACTION_WORDS) or has(('build','create')) and has(('api','backend','frontend','code','project','app'))
    if re.search(r'(수정|변경|구현|고치).{0,4}(하지\s*말|말고|금지)|do not (modify|change)|read.only',text):build=False
    frontend=has(HINTS['frontend.implement'])
    backend=has(('api','backend','server','서버','백엔드','엔드포인트','spring','jwt'))
    if has(('시장 조사','시장조사','market research')):return ['research.market'],[]
    if has(('발표 자료','발표자료','presentation','슬라이드','ppt')):return ['presentation.create'],[]
    if frontend and build:caps.append('frontend.implement')
    if build and (backend or not frontend and has(('로그인','인증','인가'))):caps.append('backend.implement')
    for cap in ['db.migrate','docs.write','quality.review','perf.optimize','release.prepare','deploy.prepare','arch.design','test.mutate','supply.review','a11y.review']:
        if has(HINTS.get(cap,())):caps.append(cap)
    if has(('테스트','시험','test')) and not re.search(r'(테스트|시험).{0,8}(작성하지|제외|금지)|no tests|do not write tests',text):
        writes_tests=has(('테스트 작성','테스트까지 작성','write tests','시험 작성')) or bool(re.search(r'(테스트|시험)(를|을)\s*작성한\s*(뒤|후)',text))
        caps.append('test.run' if has(HINTS['test.run']) and not writes_tests else 'test.write')
    if has(('ui 설계','ui 디자인','디자인 설계','design layout','디자인을')):caps.append('ui.design')
    if has(('ux 설계','사용자 흐름 설계','ux design')):caps.append('ux.design')
    if has(('계획을','기획','planning','plan the')):caps.append('product.plan')
    if has(('보안 검토','보안 감사','security review')):caps.append('security.review')
    if not caps and build:
        stack=' '.join(context.get('stack',[])).lower()
        caps.append('frontend.implement' if any(x in stack for x in ['react','vue','angular']) else 'backend.implement' if 'spring' in stack else 'code.modify')
    if not caps and has(('분석','구조','설명','analy','repository','저장소')):caps.append('repo.analyze')
    caps=list(dict.fromkeys(caps))
    return caps,[] if caps else ['어떤 파일이나 기능을 어떻게 바꾸고, 어떤 결과를 원하시나요?']


def preview(instruction, context, providers, preferred=None, agents=None,home=None,home_required=True):
    if not isinstance(instruction,str) or not instruction.strip() or len(instruction)>20000:raise ValueError('요청을 20,000자 이내로 입력하세요.')
    if not isinstance(context,dict) or not isinstance(context.get('stack',[]),list) or len(context.get('stack',[]))>30:raise ValueError('프로젝트 맥락 형식을 확인하세요.')
    if not isinstance(providers,list) or len(providers)>16 or any(not isinstance(p,dict) for p in providers):raise ValueError('Provider 정보를 확인하세요.')
    roles=catalog(agents,home=home,required=home_required)
    mode=context.get('mode','AUTO')
    completion={'AUTO':['사용자 요구사항과 산출물 대응','실제 검증 근거와 미해결 항목'],'PLANNING':['요구사항·모순·누락 확인','근거와 실행 가능한 계획'],'DEVELOPMENT':['실제 파일과 요구사항 대응','테스트·회귀·독립 검증 Evidence'],'DOCUMENTATION':['요청 형식의 실제 문서 산출물','프로젝트 사실·출처·누락 확인']}
    caps,questions=_requirements(instruction,context)
    requested=list(caps);host={};proof=context.get('approvedHostChecks')
    # Only the Desktop start path supplies a stamp from a current saved grant.
    # Discovered test candidates and Renderer hints are not execution consent.
    explicit_qa=bool(re.search(r'(별도|독립).{0,8}(qa|테스트|시험|검토)|(?:separate|independent).{0,12}(?:qa|test|review)|(?:qa|테스트|시험|검토).{0,8}(?:별도|독립)|(?:qa|test|review).{0,12}(?:separately|independently)',instruction.lower()))
    if (isinstance(proof,dict) and proof.get('kind')=='PROJECT_ALLOWANCE'
            and isinstance(proof.get('grantId'),str) and proof['grantId']
            and proof.get('provider') in ('codex','claude') and (preferred is None or preferred==proof['provider'])
            and re.fullmatch(r'[a-f0-9]{64}',str(proof.get('commandHash','')))
            and len(caps)==2 and 'test.run' in caps
            and set(caps)&{'backend.implement','frontend.implement','code.modify'} and not explicit_qa):
        caps=[c for c in caps if c!='test.run'];host={'test.run':'승인된 공개 검사는 호스트가 실행하고 독립 검증 근거를 기록합니다.'}
    # Bound exact set cover to the same small Registry admission limit (20).
    if len(roles)>20:raise ValueError('Registry 후보 한도를 초과했습니다.')
    pool=[]
    for role in roles:
        class Declared:
            non_selection_rule=role['exclusions']
        if not excluded_by_rule(Declared(),instruction) and set(role['capabilities'])&set(caps):pool.append(role)
    target=set(caps);covered=set().union(*(set(r['capabilities']) for r in pool)) if pool else set()
    gaps=[dict(capability=c,reason='Registry에 필요한 역할 선언이 없습니다.') for c in caps if c not in covered]
    wanted=target&covered;chosen=[]
    # Availability participates in selection: prefer a usable minimal cover. If
    # no live cover exists, keep a minimal declared cover and report its gap.
    live=[r for r in pool if _provider(r,providers,preferred)]
    candidates=live if wanted<=set().union(*(set(r['capabilities']) for r in live)) else pool
    for n in range(1,len(candidates)+1):
        options=[combo for combo in combinations(candidates,n) if wanted<=set().union(*(set(r['capabilities']) for r in combo))]
        if options:
            chosen=list(min(options,key=lambda combo:(sum(len(r['permissions']) for r in combo),tuple(r['agentId'] for r in combo))));break
    # Implementation precedes explicit tests/review; read/planning precedes writes.
    order={'product.plan':0,'repo.analyze':0,'arch.design':1,'ux.design':1,'ui.design':2,'backend.implement':3,'frontend.implement':3,'code.modify':3,'db.migrate':3,'test.write':4,'test.run':4,'quality.review':5,'docs.write':6}
    chosen.sort(key=lambda r:(min(order.get(c,3) for c in target&set(r['capabilities'])),r['agentId']))
    parallel=any(w in instruction.lower() for w in ['독립','각각','independent']) and any(w in instruction.lower() for w in ['병렬','동시에','parallel'])
    tasks=[]
    for i,role in enumerate(chosen):
        provider=_provider(role,providers,preferred)
        if provider is None:gaps.append(dict(capability=role['agentId'],reason='선택한 Provider가 미설치·미인증이거나 실행 조건을 지원하지 않습니다.'))
        own=[c for c in caps if c in role['capabilities']]
        tasks.append(dict(id=f'step-{i+1}',agentId=role['agentId'],role=role['role'],manifestHash=role['manifestHash'],
                          capabilities=own,provider=provider,scope=instruction,
                          reason=f"요청의 {', '.join(own)} 역량을 Registry가 선언하며, 필요한 역할 수를 최소화했습니다.",
                          dependsOn=[] if parallel or i==0 else [tasks[-1]['id']],workspace=f'isolated-{i+1}' if parallel else 'shared'))
    return dict(goal=instruction,analysis=dict(requiredCapabilities=caps,requestedCapabilities=requested,**({'hostVerification':dict(proof),'hostResponsibilities':list(host)} if host else {}),questions=questions,mode=mode,modeProfile=dict(mode=mode,completionCriteria=completion[mode]),stack=context.get('stack',[]),method='existing-registry-hints-and-bounded-cover',
                 ambiguity='NEEDS_INPUT' if questions else 'RULE_MATCH',expectedOutputs=[r['outputContract'] for r in chosen]),
                tasks=tasks,gaps=gaps,cost='UNKNOWN',estimatedCalls=len(tasks),analysisCalls=0,
                executionKind='LOCAL_TRUSTED',verification='NOT_PROVEN',catalog=roles)


def validate_tasks(tasks, required, roles, providers):
    if not isinstance(tasks,list) or not 1<=len(tasks)<=12:raise ValueError('역할은 1~12개로 구성하세요.')
    if not isinstance(required,list) or set(required)-set(CAPABILITIES):raise ValueError('지원하지 않는 Capability입니다.')
    ids=[t.get('id') for t in tasks]
    if any(not isinstance(x,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',x) for x in ids) or len(set(ids))!=len(ids):raise ValueError('역할 ID를 확인하세요.')
    lookup={r['agentId']:r for r in roles};result=[];coverage=set()
    for t in tasks:
        r=lookup.get(t.get('agentId'))
        if r is None:raise ValueError('Registry에 없는 역할입니다.')
        if t.get('manifestHash')!=r['manifestHash']:raise ValueError('Registry 역할이 변경됐습니다. 계획을 다시 확인하세요.')
        if _provider(r,providers,t.get('provider'))!=t.get('provider') or t.get('provider') is None:raise ValueError('선택한 Provider가 현재 실행 가능하지 않습니다.')
        if not isinstance(t.get('scope'),str) or not t['scope'].strip() or len(t['scope'])>20000:raise ValueError('역할별 작업 범위를 입력하세요.')
        if not isinstance(t.get('workspace'),str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}',t['workspace']):raise ValueError('작업 공간을 확인하세요.')
        deps=t.get('dependsOn')
        if not isinstance(deps,list) or any(not isinstance(d,str) for d in deps) or len(deps)!=len(set(deps)) or set(deps)-set(ids) or t['id'] in deps:raise ValueError('의존 관계를 확인하세요.')
        coverage.update(r['capabilities'])
        result.append({**{k:t[k] for k in ['id','agentId','manifestHash','provider','scope','dependsOn','workspace']},'role':r['role'],'capabilities':sorted(set(r['capabilities'])&set(required)),
                       'reason':f"Registry 선언 {', '.join(r['capabilities'])}와 사용자가 선택한 역할별 범위를 사용합니다.",
                       'instructions':r['instructions'],'restrictions':r['restrictions'],'verification':'NOT_PROVEN'})
    if set(required)-coverage:raise ValueError('필수 Capability가 빠졌습니다. 역할을 추가하거나 원래 요청을 수정하세요.')
    by_id={t['id']:t for t in result};done=set()
    while len(done)<len(result):
        ready=[t for t in result if t['id'] not in done and set(t['dependsOn'])<=done]
        if not ready:raise ValueError('순환 의존 관계는 실행할 수 없습니다.')
        for t in ready:
            if any(by_id[d]['workspace']!=t['workspace'] for d in t['dependsOn']):raise ValueError('의존 작업은 같은 Worktree를 사용하세요. 다른 Worktree의 변경은 자동 병합되지 않습니다.')
            done.add(t['id'])
    return result
