(function(root){
  'use strict';const I=globalThis.SupervisorI18n||{text:v=>v,fragment:v=>v,labels:v=>v,html:(s,...v)=>s.reduce((o,p,i)=>o+p+(i<v.length?v[i]:''),'')};
  const terminology=Object.freeze({'Task':'작업','Run':'작업','Agent Registry':'AI 도우미','Repository':'프로젝트 파일','Knowledge':'내 지식','Second Brain':'내 지식','Context Package':'AI가 참고한 자료','Evidence':'검증 근거','Gate':'완료 검증','Approval':'사용자 확인','Artifact':'결과물'});
  const states=I.labels({
    UNKNOWN:['작업 상태를 아직 확인할 수 없어요','현재 기록을 먼저 확인하세요. 확인 전에는 같은 작업을 다시 시작하지 마세요.'],
    CANCELLED:['작업 취소가 기록되었어요','만들어진 자료와 종료 기록을 확인하세요. 완료된 작업으로 처리하지 않습니다.'],
    CANCELED:['작업 취소가 기록되었어요','만들어진 자료와 종료 기록을 확인하세요. 완료된 작업으로 처리하지 않습니다.'],
    REVOKED:['작업 권한이 철회되었어요','현재 권한과 종료 기록을 확인하세요. 자동으로 다시 실행하지 않습니다.'],
    FAILED:['작업 중 문제가 생겼어요','실패 기록과 저장된 자료를 확인한 뒤 필요한 조치를 선택하세요.'],
    STALE:['원본이나 작업 버전이 바뀌었어요','현재 자료와 버전을 다시 확인해야 합니다. 이전 확인으로 실행하지 마세요.'],
    BLOCKED:['지금은 작업을 진행할 수 없어요','차단 사유를 확인하세요. 작성한 요청은 유지됩니다.'],
    COMPLETED:['완료 상태로 기록되었어요','현재 완료 검증과 결과 근거를 함께 확인하세요.'],
    NOT_RUN:['아직 작업하지 않았어요','연결과 실행 권한을 먼저 확인하세요.'],
    NOT_APPROVED:['작업 계획 확인이 필요해요','이번 작업의 자료, 권한과 범위를 확인하세요. 확인만으로 실행되지는 않습니다.'],
    READY:['작업 시작을 기다리고 있어요','현재 버전과 실행 범위를 확인한 뒤 직접 시작하세요.'],
    RUNNING:['개발용 검증을 진행하고 있어요','진행 기록을 확인하세요. 실제 AI 서비스를 호출하는 작업이 아닙니다.'],
    VERIFYING:['개발용 검증 결과를 확인하고 있어요','검증이 끝날 때까지 현재 기록을 확인하세요.'],
    REVIEWING:['결과에 추가 확인이 필요해요','독립 검토와 완료 검증 결과를 확인하세요.'],
  });
  function statusCopy(raw){raw=String(raw||'UNKNOWN').toUpperCase();const v=states[raw]||states.UNKNOWN;return {raw,title:v[0],next:v[1],retryExecution:false};}
  function stateSummary(s){
    const d=s.detail,v=d?.verification||{},a=v.assurance||{};
    const rawGate=a.gate?.ok===true?'PASS':a.gate?.ok===false?'DENY':'UNKNOWN';
    const result={complete:false,rawGate,phase:I.text('요청 작성'),title:I.text('아직 AI가 작업하지 않았어요'),next:I.text('실행 연결이 준비되기 전에도 요청을 정리하고 자료를 저장할 수 있어요.')};
    if(s.error){const c=statusCopy(s.error.code==='STALE'||s.error.status===409?'STALE':'UNKNOWN');return {...result,...c,phase:I.text('상태 확인'),next:s.error.status===401?I.text('로그인 상태를 확인하세요. 요청은 그대로 보관되어 있어요.'):s.error.status===403?I.text('사용 권한을 확인하세요. 같은 요청을 다시 보내도 권한은 바뀌지 않아요.'):c.next};}
    if(!d)return {...result,phase:s.preview?I.text('계획 준비'):s.draft?.instruction?I.text('요청 작성'):I.text('시작'),title:s.preview?I.text('요청을 정리했어요. AI 실행 전이에요.'):s.draft?.instruction?I.text('작성 중인 요청이 있어요'):I.text('아직 AI가 작업하지 않았어요')};
    const raw=[d.task?.canonical_state,v.execution_state,v.status].map(x=>String(x||'').toUpperCase());
    for(const key of ['STALE','REVOKED','CANCELLED','CANCELED','FAILED','BLOCKED'])if(raw.includes(key))return {...result,...statusCopy(key),phase:I.text('추가 조치'),next:(d.task?.blocked_reason||v.reason)?I.html`${statusCopy(key).next} 서버 사유: ${d.task?.blocked_reason||v.reason}`:statusCopy(key).next};
    if(raw.includes('UNKNOWN')&&!raw.some(x=>['READY','RUNNING','VERIFYING','REVIEWING'].includes(x)))return {...result,...statusCopy('UNKNOWN'),phase:I.text('상태 확인')};
    if(a.test?.status==='PASS'&&(rawGate!=='PASS'||a.review?.status!=='PASS'||a.completion?.status!=='PASS'))return {...result,title:I.text('결과에 추가 확인이 필요해요'),phase:I.text('결과 확인'),next:I.text('개발용 테스트는 통과했지만 독립 검토와 완료 검증이 끝나지 않았어요. 완료 처리할 수 없어요.')};
    if(rawGate==='PASS'&&a.test?.status==='PASS'&&a.review?.status==='PASS'&&a.completion?.status==='PASS'&&raw.includes('COMPLETED'))return {...result,complete:true,phase:I.text('완료'),title:I.text('완료 검증을 통과했어요'),next:I.text('검증 근거와 실제 저장된 결과물을 확인하세요.')};
    const key=['RUNNING','VERIFYING','NOT_APPROVED','READY','BLOCKED','REVIEWING'].find(x=>raw.includes(x))||'UNKNOWN';
    return {...result,...statusCopy(key),phase:key==='RUNNING'?I.text('작업 진행'):key==='VERIFYING'||key==='REVIEWING'?I.text('결과 확인'):I.text('계획 확인')};
  }
  const stage=s=>({label:stateSummary(s).phase,source:s.detail?I.text('현재 서버 기록'):I.text('로컬 요청 기록'),progress:null});
  function helperSummary(s={}){
    const plan=s.route==='new-request'?s.agentPlan:(s.detail?.agent_plan||s.agentPlan);
    if(plan)return {status:plan.gaps?.length?'BLOCKED':'SELECTED_NOT_EXECUTED',selected:plan.selected||[],plan,
      title:plan.selected?.length?I.html`이 작업에 AI 도우미 ${plan.selected.length}명이 필요해요.`:I.text('필요한 능력을 맡을 수 있는 AI 도우미가 아직 없어요.'),
      reason:plan.gaps?.length?I.text('부족한 능력과 연결 조건을 확인해 주세요.'):I.text('등록된 능력과 현재 조건에 맞춰 자동 구성했어요. 아직 실행하지 않았어요.'),
      next:I.text('권한과 정확한 계획 버전을 확인해 주세요. TEST는 실제 AI 실행과 구분해요.')};
    return {status:'UNAVAILABLE',selected:[],title:I.text('아직 AI가 선택되지 않았어요'),reason:I.text('작성한 요청을 확인하면 실제 Registry에서 필요한 능력과 연결 조건을 비교해요. 등록만 된 목록을 선택 결과로 표시하지 않아요.'),next:I.text('작성한 요청 확인을 눌러 필요한 AI 도우미와 부족한 조건을 확인해 주세요.')};}
  function storageSummary(s){return {draft:I.text('이 Windows 사용자의 앱 데이터 폴더에 요청 초안'),references:I.text('내 지식에 저장한 참고자료 사본'),outputs:s.detail?.result?.artifact_refs?.length?I.text('서버 결과 참조가 있어요. 이 앱의 파일 열기 권한과 실제 경로는 아직 확인되지 않았어요.'):I.text('생성된 결과물의 저장 위치가 확인되지 않았어요.'),changes:I.text('이 앱의 로컬 자료 저장은 원본 파일을 수정하거나 삭제하지 않아요.')};}
  const operationLabels=I.labels({draft:'요청 보내기',approve:'이번 작업의 범위 확인',request:'개발용 검증 시작',cancel:'작업 취소 요청'});
  function permissionReview(s,kind,budgets={}){
    const contract=s.detail?.verification?.contract||{},task=s.detail?.task||{};
    const fields={draft:I.text('요청 원문·완료 조건·프로젝트 ID·대상 버전'),approve:I.text('작업 ID·작업 계약 지문·승인 상한·프로젝트 상한'),request:I.text('작업 ID·작업 계약 지문'),cancel:I.text('작업 ID·작업 계약 지문')}[kind];
    return {kind,planHash:(kind==='draft'?s.agentPlan:s.detail?.agent_plan)?.plan_hash||null,maxMicros:kind==='approve'?budgets.max_micros:null,projectLimitMicros:kind==='approve'?budgets.project_limit_micros:null,title:operationLabels[kind],projectId:s.projectId,projectName:s.context?.project?.name||s.context?.project?.title||I.html`프로젝트 ${s.projectId}`,taskId:kind==='draft'?null:task.task_id,taskName:task.original_request||task.title||I.html`작업 ${task.task_id||''}`,parentTaskId:kind==='draft'?(task.task_id||null):null,parentTaskName:kind==='draft'?(task.original_request||task.title||''):null,contractVersion:kind==='draft'?null:contract.version,principalName:s.session?.session?.principal?.display_name||null,sessionExpires:s.session?.session?.expires_at||null,principal:s.session?.session?.principal?.principal_id||s.session?.session?.principal_id||s.session?.session?.operator_id||s.session?.session?.subject||I.text('확인되지 않음'),requestText:s.draft?.instruction||'',criteria:[...(root.SupervisorModel.criteriaLines(s.draft?.criteria))],contractHash:kind==='draft'?s.context?.expected_revision:contract.contract_hash,targetCommit:kind==='draft'?s.context?.target_commit:contract.target_commit,
      facts:[
        ...((kind==='draft'?s.agentPlan:s.detail?.agent_plan)?[[I.text('선택된 AI 도우미와 버전'),(kind==='draft'?s.agentPlan:s.detail.agent_plan).selected.map(a=>`${a.display_name} ${a.version}`).join(', ')||I.text('없음')],[I.text('필요한 권한'),(kind==='draft'?s.agentPlan:s.detail.agent_plan).required_permissions.join(', ')||I.text('없음')],[I.text('계획 지문'),(kind==='draft'?s.agentPlan:s.detail.agent_plan).plan_hash]]:[]),
        [I.text('어떤 AI가 요청하나요?'),I.text('AI가 자동 요청한 권한이 아니에요. 사용자가 격리된 개발용 검증 기능에 요청해요. AI 서비스 실행은 없어요.')],
        [I.text('어떤 자료를 사용하나요?'),kind==='draft'?I.text('아래 요청 원문과 완료 조건을 보내요. 로컬 참고자료 내용과 ID는 자동 전송하거나 실행 자료에 연결하지 않아요.'):I.text('선택한 작업 계약을 대상으로 해요. 실행 중 접근할 파일·참고자료 전체 목록은 이 응답에서 확인되지 않았어요. 홈 폴더 접근을 허용하는 확인이 아니에요.')],
        [I.text('무엇을 하려 하나요?'),{draft:I.text('개발 서버에 작업 초안과 계약을 만들어요. AI 작업을 시작하지 않아요.'),approve:I.text('정확한 이번 작업 계약과 상한을 확인해요. 작업을 시작하거나 결과를 승인하지 않아요.'),request:I.text('기존 서버의 권한 검사를 거쳐 격리된 개발용 테스트를 요청해요. 실제 AI 작업이나 완료 처리가 아니에요.'),cancel:I.text('개발 서버에 취소를 요청해요. 응답 전에는 종료를 보장하지 않아요.')}[kind]],
        [I.text('파일이 수정되거나 삭제되나요?'),kind==='request'?I.text('테스트 작업 공간의 변경 범위는 서버 계약이 결정해요. 이 화면에 변경 미리보기는 없어요. 사용자 원본 파일 수정·삭제를 포괄 허용하지 않아요.'):I.text('이 동작은 개발 서버 기록을 만들거나 변경해요. 사용자 원본 파일을 수정하거나 삭제하지 않아요.')],
        [I.text('어디로 전송하나요?'),I.html`격리된 로컬 WSL 개발 Fixture에 HTTP로 ${fields}을 전송해요. 실제 Provider·외부 AI 서비스에는 보내지 않아요.`],
        [I.text('별도 비용이 발생하나요?'),kind==='approve'?I.html`작업 승인 상한 ${budgets.max_micros} micros, 프로젝트 상한 ${budgets.project_limit_micros} micros예요. 상한은 사용 금액이 아니에요. 통화·실제 비용은 확인되지 않았어요. 유료 AI 호출은 없어요.`:I.text('실제 유료 AI 호출은 없어요. 실제 사용 비용·통화 정보는 제공되지 않았어요.')],
        [I.text('승인 범위와 유효기간은?'), I.text('이번 프로젝트·작업·정확한 버전만 대상으로 해요. 변경되면 다시 확인해야 해요. 실행 권한의 유효기간은 서버가 판단하며 이 응답에 정확한 시간이 제공되지 않았어요. 영구 권한을 부여하지 않아요.')],
        [I.text('거절하면 어떻게 되나요?'),I.text('거절하거나 닫으면 이 요청을 전송하지 않아요. 작성 중인 요청과 이미 저장된 자료는 유지돼요.')]
      ]};
  }
  function importReview(s){return {facts:[[I.text('어떤 AI가 요청하나요?'),I.text('AI 요청이 아니라 사용자가 선택한 자료를 앱에 저장하는 동작이에요.')],[I.text('어떤 자료를 사용하나요?'),s.selectedFiles.map(f=>f.name).join(', ')],[I.text('무엇을 하나요?'),I.text('선택한 파일의 사본을 이 Windows 사용자의 내 지식에 저장해요.')],[I.text('파일이 수정되거나 삭제되나요?'),I.text('원본 파일은 수정·삭제하지 않아요.')],[I.text('외부로 전송하나요?'),I.text('로컬 앱에만 복사해요. 외부 서비스나 AI에 전송하지 않아요.')],[I.text('별도 비용이 발생하나요?'),I.text('유료 AI 호출이 없어 별도 AI 비용이 발생하지 않아요.')],[I.text('범위와 유효기간은?'),I.text('이번에 선택한 정확한 파일 내용만 허용해요. 선택 유효기간은 최대 10분이며 내용이 바뀌면 다시 선택해야 해요.')],[I.text('거절하면 어떻게 되나요?'),I.text('거절하면 가져오지 않아요. 작성한 요청은 유지돼요.')]]};}
  root.SupervisorExperience=Object.freeze({terminology,statusCopy,stateSummary,stage,helperSummary,storageSummary,permissionReview,importReview});
})(globalThis);
