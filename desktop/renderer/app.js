(function(){
  'use strict';
  const M=globalThis.SupervisorModel,C=globalThis.SupervisorComponents;
  const appNode=document.getElementById('app'),dialogRoot=document.getElementById('dialog-root');
  let previousDialog=null,returnFocus=null;
  function render(s){
    const active=document.activeElement,focusId=active?.id;
    const selection=active&&typeof active.selectionStart==='number'?[active.selectionStart,active.selectionEnd]:null;
    const scroll=document.getElementById('page')?.scrollTop||0;
    appNode.innerHTML=C.shell(s);
    document.getElementById('status-region').innerHTML=C.status(s);
    document.getElementById('page').innerHTML=C.page(s);
    document.getElementById('drawer-slot').innerHTML=C.drawer(s);
    dialogRoot.innerHTML=C.dialogs(s);
    appNode.setAttribute('aria-busy',String(s.busy));
    document.getElementById('page').scrollTop=scroll;
    if(focusId&&document.getElementById(focusId)){
      const next=document.getElementById(focusId);next.focus({preventScroll:true});
      if(selection&&(['text','search',undefined].includes(next.type)||next.tagName==='TEXTAREA'))next.setSelectionRange(...selection);
    }else if(s.dialog&&s.dialog!==previousDialog){(dialogRoot.querySelector('button[data-action="dialog-close"]')||dialogRoot.querySelector('input,button,.dialog'))?.focus({preventScroll:true});}
    if((!focusId||!document.getElementById(focusId))&&!s.dialog&&!previousDialog&&active?.dataset.action){[...document.querySelectorAll('[data-action]')].find(n=>n.dataset.action===active.dataset.action&&n.dataset.value===active.dataset.value)?.focus({preventScroll:true});}
    if(!s.dialog&&previousDialog&&returnFocus){[...document.querySelectorAll('button[data-action]')].find(n=>n.dataset.action===returnFocus.action&&n.dataset.value===returnFocus.value)?.focus();returnFocus=null;}
    previousDialog=s.dialog;
  }
  const runtime=new globalThis.SupervisorRuntime({
    observe:globalThis.aiSupervisor.onRuntime,
    invoke:(action,payload)=>window.aiSupervisor.invoke(action,payload),changed:render,uuid:()=>crypto.randomUUID()
  });
  const s=runtime.state;
  function localError(error){if(!error.details){M.applyError(s,{status:400,code:'INVALID_ACTION',message:error.message});render(s);}}
  const pending=new Set();
  async function guarded(action,work){if(pending.has(action))return;pending.add(action);try{await work();}catch(error){localError(error);}finally{pending.delete(action);}}
  function navigate(route){
    if(!Object.hasOwn(C.routes,route))return;
    runtime.dismissReview();s.route=route;s.dialog=null;s.drawer=null;s.notice='';
    if(route==='settings')s.settingsTab='account';
    render(s);document.getElementById('page').scrollTop=0;
    if(route==='knowledge')return runtime.refreshKnowledge();
  }
  const handlers={
    'navigate':node=>navigate(node.dataset.value),
    'sidebar-toggle':()=>runtime.preference({sidebar_collapsed:!s.preferences.sidebar_collapsed}),
    'quick-open':()=>navigate('new-request'),
    'draft-save':()=>runtime.saveDraft(),
    'output-toggle':node=>{const v=node.dataset.value;s.draft.outputs=s.draft.outputs.includes(v)?s.draft.outputs.filter(x=>x!==v):[...s.draft.outputs,v];render(s);return runtime.saveDraft();},
    'reference-add':node=>{if(!s.draft.reference_ids.includes(node.dataset.value))s.draft.reference_ids.push(node.dataset.value);s.notice='이 기기의 초안에 참고 자료를 연결했습니다. Company Context를 변경하지 않았습니다.';return runtime.saveDraft();},
    'reference-remove':node=>{s.draft.reference_ids=s.draft.reference_ids.filter(id=>id!==node.dataset.value);return runtime.saveDraft();},
    'operation-recover':()=>runtime.reviewRecovery(),
    'runtime-probe':()=>runtime.probeRuntime(),
    'startup-retry':()=>runtime.retryStartup(),
    'startup-diagnostics':()=>runtime.showDiagnostics(),
    'plan-preview':()=>runtime.preview(),
    'agent-replace':node=>runtime.replaceAgent(...JSON.parse(node.dataset.value)),
    'files-pick':()=>runtime.pickFiles(),
    'knowledge-import':()=>runtime.importFiles(),
    'knowledge-search':()=>runtime.refreshKnowledge(true),
    'knowledge-refresh':()=>runtime.refreshKnowledge(),
    'knowledge-read':node=>runtime.readSource(node.dataset.value),
    'knowledge-export':async node=>{const result=await runtime.call('knowledge.export',{source_id:node.dataset.value});s.notice=result.saved?'Raw 출처 영수증을 저장했습니다. 검증 Evidence 또는 결과 Export가 아닙니다.':'저장을 취소했습니다.';render(s);},
    'knowledge-tab':node=>{s.knowledgeTab=node.dataset.value;s.knowledgeFilter='all';render(s);},
    'request-filter':node=>{s.requestFilter=node.dataset.value;render(s);},
    'request-filter-link':node=>{s.requestFilter=node.dataset.value;runtime.closeTask();return navigate('requests');},
    'request-tab':node=>{s.requestTab=node.dataset.value;render(s);},
    'project-select':async node=>{s.route='requests';await runtime.selectProject(node.dataset.value??node.value);},
    'task-open':node=>runtime.openTask(node.dataset.value),
    'task-close':()=>runtime.closeTask(),
    'company-refresh':()=>runtime.refreshCompany(),
    'company-draft':()=>runtime.reviewOperation('draft'),
    'company-approve':()=>runtime.reviewOperation('approve',{max_micros:Number(document.getElementById('max-micros')?.value??s['max-micros']??s.detail?.verification?.approved_max_micros??0),project_limit_micros:Number(document.getElementById('project-limit-micros')?.value??s['project-limit-micros']??0)}),
    'company-request':()=>runtime.reviewOperation('request'),
    'company-cancel':()=>runtime.reviewOperation('cancel'),
    'company-knowledge':async()=>{const view=await runtime.call('company.knowledge',{project_id:s.projectId});s.drawer={kind:'company-knowledge',view};s.drawerTab='info';render(s);},
    'drawer-task':()=>{s.drawer={kind:'task'};s.drawerTab='info';render(s);},
    'drawer-close':()=>{s.drawer=null;render(s);},
    'drawer-width':()=>{s.drawerWide=!s.drawerWide;render(s);},
    'drawer-tab':node=>{s.drawerTab=node.dataset.value;render(s);},
    'settings-tab':node=>{s.route='settings';s.settingsTab=node.dataset.value;render(s);},
    'auth-resync':()=>runtime.resync(),
    'auth-clear':()=>runtime.clearAuth(),
    'auth-exchange':()=>{const field=document.getElementById('exchange-code'),code=field.value;field.value='';return runtime.exchange(code);},
    'auth-reviewed':()=>{s.mutationReviewRequired=false;s.dialog=null;s.notice='현재 상태를 확인했습니다. 필요한 행동을 직접 선택하세요.';render(s);},
    'error-dismiss':()=>{s.error=null;render(s);},
    'command-open':()=>{s.dialog='command';render(s);},
    'command-search':()=>{s.query=document.getElementById('command-query')?.value||'';s.knowledgeTab='sources';s.dialog=null;s.route='knowledge';render(s);return runtime.refreshKnowledge(true);},
    'operation-confirm':()=>runtime.confirmOperation(),
    'view-details':()=>{s.viewLevel='details';render(s);},
    'view-expert':()=>{s.viewLevel='expert';render(s);},
    'dialog-close':()=>{runtime.dismissReview();s.dialog=null;s.selectedFiles=[];s.importConsent=false;render(s);}
  };
  const inputActions=['draft-input','quick-input','knowledge-query','command-query','auth-code','budget-input'];
  const changeActions=['project-select','knowledge-filter','preferences-notifications','import-consent','view-level'];
  globalThis.SupervisorActions=Object.freeze({click:Object.freeze(Object.keys(handlers)),input:Object.freeze(inputActions),change:Object.freeze(changeActions),native:['advanced-toggle','preview-detail','review-identifiers'],disabled:['project-create','reviewer-edit','review-approve','result-export','result-share','knowledge-promote','knowledge-sync','billing-plan','billing-purchase','billing-receipt','app-update','provider-connect','data-delete','settings-unavailable','auth-email','auth-google','auth-github','auth-sso','agent-choice','artifact-open']});
  document.addEventListener('click',event=>{
    const node=event.target.closest('[data-action]');if(!node||node.disabled)return;
    const action=node.dataset.action;if(['company-draft','company-approve','company-request','company-cancel','files-pick'].includes(action))returnFocus={action,value:node.dataset.value};if(handlers[action]&&node.tagName!=='SELECT')guarded(action,()=>handlers[action](node));
  });
  document.addEventListener('input',event=>{
    const node=event.target,action=node.dataset.action;
    if(action==='draft-input'){
      const field=node.dataset.field,value=node.value;
      s.draft[field]=value;s.preview=null;runtime.invalidatePlan();
      runtime.saveDraft().catch(localError);
    }else if(action==='quick-input'){s.draft.instruction=node.value;s.preview=null;runtime.invalidatePlan();runtime.saveDraft().catch(localError);}
    else if(action==='knowledge-query')s.query=node.value;
    else if(action==='budget-input')s[node.id]=node.value;
  });
  document.addEventListener('change',event=>{
    const node=event.target,action=node.dataset.action;
    if(action==='view-level'){if(['basic','details','expert'].includes(node.value)){s.viewLevel=node.value;render(s);}}
    else if(action==='project-select')guarded(action,()=>handlers[action](node));
    else if(action==='knowledge-filter'){s.knowledgeFilter=node.value;render(s);}
    else if(action==='preferences-notifications')guarded(action,()=>runtime.preference({notifications:node.checked}));
    else if(action==='import-consent'){s.importConsent=node.checked;render(s);}
  });
  document.addEventListener('keydown',event=>{
    if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='k'){event.preventDefault();handlers['command-open']();}
    else if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='n'){event.preventDefault();guarded('navigate',()=>navigate('new-request'));}
    else if((event.ctrlKey||event.metaKey)&&event.key==='Enter'&&s.route==='new-request'){event.preventDefault();guarded('plan-preview',()=>runtime.preview());}
    else if(event.key==='Enter'&&event.target.id==='quick-instruction'){event.preventDefault();navigate('new-request');}
    else if(event.key==='Enter'&&event.target.id==='knowledge-query'){event.preventDefault();guarded('knowledge-search',()=>runtime.refreshKnowledge(true));}
    else if(event.key==='Enter'&&event.target.id==='command-query'){event.preventDefault();guarded('command-search',()=>handlers['command-search']());}
    else if(event.key==='Escape'){if(s.dialog)handlers['dialog-close']();else if(s.drawer)handlers['drawer-close']();}
    else if(event.key==='Tab'&&s.dialog){const nodes=[...dialogRoot.querySelectorAll('button:not(:disabled),input,select,textarea,[tabindex="0"]')];const first=nodes[0],last=nodes[nodes.length-1];if(event.shiftKey&&document.activeElement===first){event.preventDefault();last?.focus();}else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first?.focus();}}
  });
  document.addEventListener('dragover',event=>{event.preventDefault();});
  document.addEventListener('drop',event=>{
    event.preventDefault();if(!['knowledge','new-request'].includes(s.route))return;
    const files=Array.from(event.dataTransfer?.files||[]);if(!files.length)return;
    guarded('files-drop',async()=>{const result=await window.aiSupervisor.selectDroppedFiles(files);if(!result?.ok){const error=new Error(result?.error?.message||'파일 선택을 확인하지 못했습니다.');error.details=result?.error;M.applyError(s,error.details||{status:0,message:error.message});render(s);throw error;}runtime.offerFiles(result.data);});
  });
  render(s);runtime.start().catch(localError);
})();
