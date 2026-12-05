(function(){
  'use strict';const I=globalThis.SupervisorI18n||{text:v=>v,fragment:v=>v,labels:v=>v,html:(s,...v)=>s.reduce((o,p,i)=>o+p+(i<v.length?v[i]:''),'')};
  const M=globalThis.SupervisorModel,C=globalThis.SupervisorComponents;
  const appNode=document.getElementById('app'),dialogRoot=document.getElementById('dialog-root');
  let previousDialog=null,previousDetailTab=null,returnFocus=null,composing=false,compositionFinish=null,rendering=false,localChangeNumber=0;const pending=new Set(),chatScrolls=new Map(),inputPositions=new Map(),approvalScrolls=new Map(),disclosures=new Map();
  function render(s){
    if(composing)return;
    document.documentElement.lang=globalThis.SupervisorI18n?.language||'en';
    local?.layout?.capture();local?.layout?.paint();
    document.body.dataset.density=s.preferences?.compact_layout?'compact':'comfortable';
    const active=document.activeElement,focusedDisclosure=active?.matches('details[data-disclosure] > summary')?active.parentElement.dataset.disclosure:null,focusId=active?.id,focusWasDialog=dialogRoot.contains(active);
    const selection=active&&typeof active.selectionStart==='number'?[active.selectionStart,active.selectionEnd]:null;
    const scroll=document.getElementById('page')?.scrollTop||0;
    const oldChat=document.querySelector('.local-conversation'),oldMessages=document.querySelector('.local-messages'),oldNavScroll=document.querySelector('.local-session-nav')?.scrollTop||0;
    if(oldChat&&oldMessages)chatScrolls.set(oldChat.dataset.sessionId,{top:oldMessages.scrollTop,following:oldMessages.scrollHeight-oldMessages.scrollTop-oldMessages.clientHeight<72});
    const oldInput=document.getElementById('local-message');if(oldChat&&oldInput)inputPositions.set(oldChat.dataset.sessionId,[oldInput.selectionStart,oldInput.selectionEnd]);
    document.querySelectorAll('[data-approval-scroll]').forEach(n=>approvalScrolls.set(n.dataset.approvalScroll,[n.scrollLeft,n.scrollTop]));if(approvalScrolls.size>32)approvalScrolls.delete(approvalScrolls.keys().next().value);
    document.querySelectorAll('details[data-disclosure]').forEach(n=>disclosures.set(n.dataset.disclosure,n.open));
    rendering=true;try{
    globalThis.SupervisorWiki?.beforeRender();
    appNode.innerHTML=C.shell(s);
    document.getElementById('status-region').innerHTML=C.status(s);
    document.getElementById('page').innerHTML=C.page(s);
    document.getElementById('drawer-slot').innerHTML=C.drawer(s);
    dialogRoot.innerHTML=C.dialogs(s);
    globalThis.SupervisorWiki?.mount(s);
    const requestedDetailTab=s.localDetails?s.localDetailTab:null,changedDetailTab=requestedDetailTab&&requestedDetailTab!=='summary'&&requestedDetailTab!==previousDetailTab;
    document.querySelectorAll('details[data-disclosure]').forEach(n=>{if(changedDetailTab&&n.classList.contains('local-technical'))n.open=true;else if(disclosures.has(n.dataset.disclosure))n.open=disclosures.get(n.dataset.disclosure);});previousDetailTab=requestedDetailTab;
    for(const button of document.querySelectorAll('[data-action=workflow-insights]')){const insights=button.dataset.value?[...document.querySelectorAll('.workflow-insights')].find(n=>n.dataset.disclosure==='workflow-insights-'+button.dataset.value):document.querySelector('#workflow-insights');button.setAttribute('aria-expanded',String(!!insights?.open));}
    appNode.inert=s.dialog==='local-approval-preview'||s.dialog==='local-editor';
    document.querySelectorAll('[data-approval-scroll]').forEach(n=>{const p=approvalScrolls.get(n.dataset.approvalScroll);if(p){n.scrollLeft=p[0];n.scrollTop=p[1];}});
    document.querySelectorAll('[data-action]').forEach(node=>{if(pending.has(node.dataset.action)||pending.has(node.dataset.action+':'+(node.dataset.sessionId||s.localSessionId)))node.disabled=true;});
    const nextChat=document.querySelector('.local-conversation'),nextMessages=document.querySelector('.local-messages');if(nextMessages){const saved=chatScrolls.get(nextChat.dataset.sessionId);nextMessages.scrollTop=!saved||saved.following?nextMessages.scrollHeight:saved.top;}
    const nextInput=document.getElementById('local-message');if(nextInput&&nextChat){const position=inputPositions.get(nextChat.dataset.sessionId)||[nextInput.value.length,nextInput.value.length];nextInput.setSelectionRange(...position);}
    document.querySelectorAll('[data-action="local-copy-code"]').forEach(node=>{if(s.localCopied===node.dataset.messageId+'/'+node.dataset.codeIndex)node.textContent=I.text('복사됨');});
    const nextNav=document.querySelector('.local-session-nav');if(nextNav)nextNav.scrollTop=oldNavScroll;
    appNode.setAttribute('aria-busy',String(s.busy));
    document.getElementById('page').scrollTop=scroll;
    if(focusedDisclosure){[...document.querySelectorAll('details[data-disclosure]')].find(n=>n.dataset.disclosure===focusedDisclosure)?.querySelector(':scope > summary')?.focus({preventScroll:true});}
    else if(focusId&&document.getElementById(focusId)){
      const next=document.getElementById(focusId);next.focus({preventScroll:true});
      if(selection&&(['text','search',undefined].includes(next.type)||next.tagName==='TEXTAREA'))next.setSelectionRange(...selection);
    }else if(s.dialog&&(s.dialog!==previousDialog||focusWasDialog)){(dialogRoot.querySelector('button[data-action="dialog-close"]')||dialogRoot.querySelector('input,button,.dialog'))?.focus({preventScroll:true});}
    if((!focusId||!document.getElementById(focusId))&&!s.dialog&&!previousDialog&&active?.dataset.action){[...document.querySelectorAll('[data-action]')].find(n=>n.dataset.action===active.dataset.action&&n.dataset.value===active.dataset.value)?.focus({preventScroll:true});}
    if(!s.dialog&&previousDialog&&returnFocus){[...document.querySelectorAll('button[data-action]')].find(n=>n.dataset.action===returnFocus.action&&n.dataset.value===returnFocus.value)?.focus();returnFocus=null;}
    previousDialog=s.dialog;
    }finally{rendering=false;}
  }
  const runtime=new globalThis.SupervisorRuntime({
    observe:globalThis.aiSupervisor.onRuntime,
    invoke:(action,payload)=>window.aiSupervisor.invoke(action,payload),changed:render,uuid:()=>crypto.randomUUID()
  });
  const s=runtime.state;
  const local=globalThis.SupervisorLocal?.wire(runtime,globalThis.aiSupervisor,render);
  function localError(error){if(!error.details){M.applyError(s,{status:400,code:'INVALID_ACTION',message:error.message});render(s);}}
  async function guarded(action,work,node){const key=['local-send','local-stop','local-approve','local-deny'].includes(action)?action+':'+(node?.dataset.sessionId||s.localSessionId):action;if(pending.has(key))return;pending.add(key);if(action.startsWith('local-'))render(s);try{await work();}catch(error){localError(error);}finally{pending.delete(key);if(action==='preferences-language'||action==='navigate'||action==='sidebar-toggle'||/^(workspace-|local-|composition-|verification-|brain-|wiki-|workflow-|product-|batch-|playground-)/.test(action))render(s);}}
  function navigate(route){
    if(!Object.hasOwn(C.routes,route))return;
    local?.onNavigate?.();
    if(route==='knowledge'&&s.status?.capabilities?.local_trusted&&local?.handlers['brain-open']){runtime.dismissReview();s.dialog=null;s.drawer=null;s.notice='';s.localRailOpen=false;return local.handlers['brain-open']();}
    runtime.dismissReview();s.route=route;s.dialog=null;s.drawer=null;s.notice='';s.localRailOpen=false;
    if(route==='settings')s.settingsTab='account';
    render(s);document.getElementById('page').scrollTop=0;
    if(route==='knowledge')return runtime.refreshKnowledge();
  }
  const handlers={
    'navigate':node=>navigate(node.dataset.value),
    'sidebar-toggle':()=>runtime.preference({sidebar_collapsed:!s.preferences.sidebar_collapsed}),
    'preferences-reset-layout':()=>runtime.preference({sidebar_collapsed:false,compact_layout:false}),
    'quick-open':()=>navigate('new-request'),
    'draft-save':()=>runtime.saveDraft(),
    'output-toggle':node=>{const v=node.dataset.value;s.draft.outputs=s.draft.outputs.includes(v)?s.draft.outputs.filter(x=>x!==v):[...s.draft.outputs,v];render(s);return runtime.saveDraft();},
    'reference-add':node=>{if(!s.draft.reference_ids.includes(node.dataset.value))s.draft.reference_ids.push(node.dataset.value);s.notice='이 기기의 초안에 참고 자료를 연결했습니다. Company Context를 변경하지 않았습니다.';return runtime.saveDraft();},
    'reference-remove':node=>{s.draft.reference_ids=s.draft.reference_ids.filter(id=>id!==node.dataset.value);return runtime.saveDraft();},
    'operation-recover':()=>runtime.reviewRecovery(),
    'runtime-probe':()=>runtime.probeRuntime(),
    'startup-retry':async()=>{await runtime.retryStartup();if(s.status?.capabilities?.local_trusted&&local)await local.refresh();},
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
    'settings-section':node=>{if(!['general','connections','data','advanced'].includes(node.dataset.value))return;const section=document.getElementById('preferences-'+node.dataset.value);if(!section)return;section.scrollIntoView({block:'start'});const scroll=document.getElementById('page'),nav=document.querySelector('.workspace-settings-nav'),overlap=nav?nav.getBoundingClientRect().bottom+12-section.getBoundingClientRect().top:0;if(scroll&&overlap>0)scroll.scrollTop=Math.max(0,scroll.scrollTop-overlap);section.focus({preventScroll:true});},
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
    'dialog-close':()=>{if(s.dialog==='local-editor'){if(s.localEditor?.saving)return;if(globalThis.SupervisorWorkspace?.dirty(s)){s.localEditor.discard=true;render(s);return;}}runtime.dismissReview();s.dialog=null;s.selectedFiles=[];s.importConsent=false;render(s);}
  };
  const inputActions=['task-field','brain-field','draft-input','quick-input','knowledge-query','command-query','auth-code','budget-input'];
  if(local)Object.assign(handlers,local.handlers);
  const changeActions=['project-select','knowledge-filter','preferences-language','preferences-notifications','preferences-background','preferences-compact','import-consent','view-level'];
  globalThis.SupervisorActions=Object.freeze({click:Object.freeze(Object.keys(handlers)),input:Object.freeze(inputActions),change:Object.freeze(changeActions),native:['advanced-toggle','preview-detail','review-identifiers'],disabled:['project-create','reviewer-edit','review-approve','result-export','result-share','knowledge-promote','knowledge-sync','billing-plan','billing-purchase','billing-receipt','app-update','provider-connect','data-delete','settings-unavailable','auth-email','auth-google','auth-github','auth-sso','agent-choice','artifact-open']});
  document.addEventListener('click',event=>{
    const link=event.target.closest('.local-markdown a');if(link){event.preventDefault();guarded('local-open-link',()=>local.handlers['local-open-link'](link));return;}
    const node=event.target.closest('[data-action]');if(!node||node.disabled)return;
    const action=node.dataset.action;if(['company-draft','company-approve','company-request','company-cancel','files-pick','local-approval-expand'].includes(action))returnFocus={action,value:node.dataset.value};if(handlers[action]&&node.tagName!=='SELECT')guarded(action,()=>handlers[action](node),node);
  });
  function onInput(event){
    if(event.target.dataset.personalInput||event.target.dataset.personalNote){local?.input(event.target);return;}
    if(event.target.dataset.scheduleInput){local?.input(event.target);return;}
    if(event.target.dataset.playgroundInput){local?.input(event.target);return;}
    const node=event.target,action=node.dataset.action;
    if(node.dataset.taskField){if(node.dataset.taskField==='confirm')local?.input(node);return;}
    if(node.dataset.workspaceEditor||node.dataset.workflowInput||node.dataset.localInput||node.dataset.localAnswer||node.dataset.verificationField||node.dataset.verificationSetting||node.dataset.verificationBudget||node.dataset.verificationConsent){local?.input(node);return;}
    if(action==='draft-input'){
      const field=node.dataset.field,value=node.value;
      s.draft[field]=value;s.preview=null;runtime.invalidatePlan();
      runtime.saveDraft().catch(localError);
    }else if(action==='quick-input'){s.draft.instruction=node.value;s.preview=null;runtime.invalidatePlan();runtime.saveDraft().catch(localError);}
    else if(action==='knowledge-query')s.query=node.value;
    else if(action==='budget-input')s[node.id]=node.value;
  }
  document.addEventListener('input',onInput);
  document.addEventListener('change',event=>{
    if(event.target.dataset.personalInput||event.target.dataset.personalNote){local?.input(event.target);return;}
    if(event.target.dataset.scheduleInput){local?.input(event.target);return;}
    if(event.target.dataset.workflowChange||event.target.dataset.taskField||event.target.dataset.localChange||event.target.dataset.verificationField||event.target.dataset.verificationSetting||event.target.dataset.verificationBudget||event.target.dataset.verificationConsent){const node=event.target;guarded('local-change-'+(++localChangeNumber),()=>local.change(node));return;}
    if(event.target.dataset.workflowInput||event.target.dataset.localInput){local.input(event.target);return;}
    const node=event.target,action=node.dataset.action;
    if(action==='view-level'){if(['basic','details','expert'].includes(node.value)){s.viewLevel=node.value;render(s);}}
    else if(action==='project-select')guarded(action,()=>handlers[action](node));
    else if(action==='knowledge-filter'){s.knowledgeFilter=node.value;render(s);}
    else if(action==='preferences-language')guarded(action,async()=>{const language=node.value;await runtime.call('app.language',{language});globalThis.SupervisorI18n.setLanguage(language);render(s);});
    else if(action==='preferences-background')guarded(action,()=>runtime.preference({background_on_close:node.checked}));
    else if(action==='preferences-compact')guarded(action,()=>runtime.preference({compact_layout:node.checked}));
    else if(action==='preferences-notifications')guarded(action,()=>runtime.preference({notifications:node.checked}));
    else if(action==='import-consent'){s.importConsent=node.checked;render(s);}
  });
  document.addEventListener('toggle',event=>{if(event.target.classList?.contains('workflow-insights'))for(const button of document.querySelectorAll('[data-action=workflow-insights]'))if(button.dataset.value?'workflow-insights-'+button.dataset.value===event.target.dataset.disclosure:event.target.id==='workflow-insights')button.setAttribute('aria-expanded',String(event.target.open));},true);
  document.addEventListener('keydown',event=>{
    if(composing||event.isComposing||event.keyCode===229)return;
    if(local&&event.target.dataset.localInput==='message'&&event.key==='Enter'&&!event.shiftKey){if(composing||event.isComposing||event.keyCode===229)return;const result=local.keydown(event);if(result&&typeof result.catch==='function')result.catch(localError);if(result!==false)return;}
    if(s.dialog==='local-editor'&&(event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='s'){event.preventDefault();guarded('workspace-editor-save',()=>local?.handlers['workspace-editor-save']?.());}
    else if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='k'){event.preventDefault();handlers['command-open']();}
    else if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='n'){event.preventDefault();guarded('navigate',()=>navigate('new-request'));}
    else if((event.ctrlKey||event.metaKey)&&event.key==='Enter'&&s.route==='new-request'){event.preventDefault();guarded('plan-preview',()=>runtime.preview());}
    else if(event.key==='Enter'&&event.target.id==='quick-instruction'){event.preventDefault();navigate('new-request');}
    else if(event.key==='Enter'&&event.target.id==='wiki-query'){event.preventDefault();guarded('wiki-search',()=>local?.handlers['wiki-search']?.());}
    else if(event.key==='Enter'&&event.target.id==='knowledge-query'){event.preventDefault();guarded('knowledge-search',()=>runtime.refreshKnowledge(true));}
    else if(event.key==='Enter'&&event.target.id==='command-query'){event.preventDefault();guarded('command-search',()=>handlers['command-search']());}
    else if(event.key==='Escape'){if(s.dialog)handlers['dialog-close']();else if(s.drawer)handlers['drawer-close']();else local?.keydown(event);}
    else if(event.key==='Tab'&&s.dialog){const nodes=[...dialogRoot.querySelectorAll('button:not(:disabled),input,select,textarea,[tabindex="0"]')];const first=nodes[0],last=nodes[nodes.length-1];if(event.shiftKey&&document.activeElement===first){event.preventDefault();last?.focus();}else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first?.focus();}}
  });
  document.addEventListener('compositionstart',event=>{
    if(event.target.matches('input,textarea,[contenteditable="true"]')){if(compositionFinish!==null)cancelAnimationFrame(compositionFinish);compositionFinish=null;composing=true;}});
  document.addEventListener('compositionend',event=>{if(composing){
    try{onInput(event);}finally{
      if(compositionFinish!==null)cancelAnimationFrame(compositionFinish);
      // Windows may still send final input or start the next syllable in this native event batch.
      compositionFinish=requestAnimationFrame(()=>{compositionFinish=null;composing=false;render(s);});
    }
  }});
  document.addEventListener('focusout',event=>{if(!rendering&&event.target.dataset.localChange)requestAnimationFrame(()=>render(s));});
  document.addEventListener('dragover',event=>{event.preventDefault();});
  document.addEventListener('drop',event=>{
    event.preventDefault();if(!['knowledge','new-request'].includes(s.route))return;
    const files=Array.from(event.dataTransfer?.files||[]);if(!files.length)return;
    guarded('files-drop',async()=>{const result=await window.aiSupervisor.selectDroppedFiles(files);if(!result?.ok){const error=new Error(result?.error?.message||'파일 선택을 확인하지 못했습니다.');error.details=result?.error;M.applyError(s,error.details||{status:0,message:error.message});render(s);throw error;}runtime.offerFiles(result.data);});
  });
  if(globalThis.SupervisorI18n)Promise.resolve().then(()=>window.aiSupervisor.invoke('app.language',{language:globalThis.SupervisorI18n.language})).catch(()=>{});
  render(s);runtime.start().then(async()=>{if(s.status?.capabilities?.local_trusted&&local)await local.refresh();}).catch(localError);
})();
