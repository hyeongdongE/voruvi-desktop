(function (root) {
  'use strict';
  const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  function initialState() {
    return {route:'dashboard',status:null,preferences:{sidebar_collapsed:false,notifications:false},
      draft:{instruction:'',criteria:'',goal:'',priority:'normal',outputs:[],reference_ids:[]},savedAt:null,
      error:null,notice:'',session:{authenticated:false},mutationReviewRequired:false,busy:false,
      knowledge:{sources:[],candidates:[],notes:[]},knowledgeTab:'sources',query:'',knowledgeFilter:'all',
      projects:[],projectId:null,context:null,detail:null,requestFilter:'all',requestTab:'execution',
      drawer:null,drawerTab:'info',drawerWide:false,dialog:null,selectedFiles:[],importResult:null,preview:null,settingsTab:'account'};
  }
  function applyError(state, error={}) {
    const kind = ({401:'AUTH_REQUIRED',403:'FORBIDDEN',503:'UNAVAILABLE'})[error.status] || (error.status ? 'REQUEST_FAILED' : 'NETWORK_UNKNOWN');
    state.error={...error,kind};
    if (['AUTH_REQUIRED','FORBIDDEN','UNAVAILABLE','NETWORK_UNKNOWN'].includes(kind)) state.mutationReviewRequired=true;
  }
  const criteriaLines = value => Array.isArray(value) ? value : String(value || '').split(/\r?\n/).map(s=>s.trim()).filter(Boolean);
  const draftPayload = draft => ({instruction:draft.instruction,criteria:draft.criteria,goal:draft.goal,priority:draft.priority,outputs:[...draft.outputs],reference_ids:[...draft.reference_ids]});
  function companyPermission(state, action) {
    const no = reason => ({allowed:false,reason});
    if (!state.status?.capabilities?.company || !state.status?.capabilities?.test_fixture) return no('이 기기의 로컬 모드에서는 Company 실행을 지원하지 않습니다.');
    if (!state.session?.authenticated) return no('개발 Fixture에 인증한 뒤 세션을 확인하세요.');
    if (state.mutationReviewRequired) return no('세션을 다시 동기화하고 현재 버전을 확인한 뒤 직접 다시 요청하세요.');
    if (state.busy) return no('현재 요청의 응답을 기다리고 있습니다.');
    const scopes=state.session.session?.scopes || state.session.scopes || [];
    if (!scopes.includes(action==='draft'?'harness.task.create':'harness.task.start')) return no('현재 세션에 이 작업의 권한이 없습니다.');
    if (action==='draft') return state.context?.expected_revision && state.context?.target_commit ? {allowed:true} : no('프로젝트의 현재 버전과 대상 Commit을 먼저 읽어야 합니다.');
    const v=state.detail?.verification;
    if (!v?.contract?.contract_hash) return no('정확한 Contract 버전이 있는 요청을 먼저 선택하세요.');
    if (action==='approve' && v.status!=='NOT_APPROVED') return no('현재 Contract는 승인 대기 상태가 아닙니다. 새 버전의 판정을 확인하세요.');
    if (action==='request' && !v.execution_available) return no(v.reason || '현재 버전을 실행할 수 없습니다. 승인과 실행 프로필을 확인하세요.');
    if (action==='cancel' && !['READY','RUNNING','VERIFYING'].includes(v.execution_state)) return no('취소할 활성 실행이 없습니다.');
    return {allowed:true};
  }
  function knowledgeRows(data,tab,query,filter='all') {
    const rows=(data?.[tab] || []).map(row=>tab==='sources'?{...row,status:'RAW',verification:'NOT_RUN'}:tab==='candidates'?{...row,status:'CANDIDATE'}:row);
    const q=String(query || '').toLocaleLowerCase();
    return rows.filter(row=>(!q || [row.original_name,row.name,row.title,row.source_id,row.candidate_id,row.summary].some(v=>String(v || '').toLocaleLowerCase().includes(q))) && (filter==='all' || row.status===filter));
  }
  function saveQueue(save) {
    let pending=Promise.resolve();
    return value => {const next=pending.catch(()=>{}).then(()=>save(value));pending=next;return next;};
  }
  function errorCopy(error) {
    return ({AUTH_REQUIRED:['인증을 다시 확인하세요','요청 인증이 거절되었습니다 (401). 초안을 유지했습니다. 세션 동기화 후 현재 버전을 직접 확인하세요.'],
      FORBIDDEN:['이 작업의 권한이 없습니다','인증과 별개로 작업 권한이 거절되었습니다 (403). 초안을 유지했습니다.'],
      UNAVAILABLE:['서비스를 사용할 수 없습니다','서버가 응답할 준비가 되지 않았습니다 (503). 실행 결과는 확인되지 않았습니다.'],
      NETWORK_UNKNOWN:['연결 상태를 확인할 수 없습니다','응답을 확인하지 못했습니다. 변경 요청을 자동으로 다시 보내지 않습니다.']})[error?.kind] || ['요청을 완료하지 못했습니다',error?.message || '상태를 확인한 뒤 다시 시도하세요.'];
  }
  root.SupervisorModel=Object.freeze({escape,initialState,applyError,criteriaLines,draftPayload,companyPermission,knowledgeRows,saveQueue,errorCopy});
})(globalThis);
