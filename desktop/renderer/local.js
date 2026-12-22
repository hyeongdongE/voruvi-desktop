(function(root){
 'use strict';const view=root.SupervisorLocalView;
 function wire(runtime,api,render){const s=runtime.state;let saved={};try{const value=JSON.parse(root.localStorage?.getItem('aiSupervisor.localUi.v1')||'{}');if(value&&typeof value==='object'&&!Array.isArray(value))saved=value;}catch{}
  s.localInputs=s.localInputs||{};s.localConsents=s.localConsents||{};s.localPending={};s.localAnswers={};s.localUnread={};s.localSearch=s.localSearch||'';s.localProvider=['codex','claude'].includes(saved.provider)?saved.provider:['codex','claude'].includes(s.localProvider)?s.localProvider:undefined;s.localDetails=!!s.localDetails;s.localDetailTab=s.localDetailTab||'summary';s.localProjectId=s.localProjectId||saved.projectId;s.localSessionId=s.localSessionId||saved.sessionId;s.savedConversationPlanId=saved.planId;
  s.localNarrow=!!root.matchMedia?.('(max-width: 900px)').matches;s.localRailOpen=false;root.matchMedia?.('(max-width: 900px)').addEventListener?.('change',event=>{s.localNarrow=event.matches;s.localRailOpen=false;render(s);});
  let initialized=false,gitGeneration=0,selectionGeneration=0,liveGeneration=0,renderTimer,urgentRender=false;
  const remember=()=>{try{root.localStorage?.setItem('aiSupervisor.localUi.v1',JSON.stringify({projectId:s.localProjectId,sessionId:s.localSessionId,provider:s.localProvider,planId:s.composition?.showPlan?s.composition.planId:null,blank:!s.localSessionId&&!s.composition?.showPlan}));}catch{}};
  const schedule=(urgent=false)=>{urgentRender=urgentRender||urgent;if(root.setTimeout){if(!renderTimer)renderTimer=root.setTimeout(()=>{renderTimer=null;const force=urgentRender;urgentRender=false;if(force||root.document?.activeElement?.tagName!=='SELECT')render(s);},80);}else{urgentRender=false;render(s);}};
  function fail(message){s.localUiError=message;render(s);return Object.assign(new Error(message),{details:{code:'LOCAL_UI_ERROR',status:400,message}});}
  async function call(action,payload={},current=()=>true){if(s.brain?.preferencePending&&['local.workflow.start','local.session.send','local.plan.preview','local.plan.approve','local.plan.retry'].includes(action))throw fail('개인 지식 설정 저장을 기다려 주세요.');try{return await runtime.call(action,payload,()=>false);}catch(error){if(current()){s.localUiError=root.SupervisorWorkspace?.errorMessage(error.message)||error.message;render(s);}throw error;}}
  function recent(projectId){return (s.local?.sessions||[]).filter(v=>v.projectId===projectId).sort((a,b)=>Math.max(Date.parse(b.updatedAt)||0,Date.parse(b.startedAt)||0,Date.parse(b.createdAt)||0)-Math.max(Date.parse(a.updatedAt)||0,Date.parse(a.startedAt)||0,Date.parse(a.createdAt)||0))[0];}
  const retiredFreshnessEpochs=new Set();
  function adoptFreshness(data,allowFallback){const meta=data?.sourceFreshness,known=s.localFreshness,epoch=typeof meta?.epoch==='string'?meta.epoch:null;if(Number.isSafeInteger(meta?.revision)){if(epoch&&retiredFreshnessEpochs.has(epoch))return;const sameEpoch=!epoch||!known?.serverEpoch||epoch===known.serverEpoch;if(!sameEpoch&&known?.serverEpoch)retiredFreshnessEpochs.add(known.serverEpoch);if(sameEpoch&&Number.isSafeInteger(known?.serverRevision)&&(meta.revision<known.serverRevision||meta.revision===known.serverRevision&&['CHECKING','ERROR'].includes(known.phase)&&!allowFallback))return;s.localFreshness={phase:meta.phase,checkedAt:meta.checkedAt,issues:meta.issues,serverRevision:meta.revision,serverEpoch:epoch,error:meta.phase==='ERROR'?'파일 상태 확인이 필요해요.':null};}else if(allowFallback||meta){s.localFreshness={phase:meta?.phase||'READY',checkedAt:meta?.checkedAt||new Date().toISOString(),issues:meta?.issues,error:meta?.phase==='ERROR'?'파일 상태 확인이 필요해요.':null};}}
  function update(value,live=false){if(retiredFreshnessEpochs.has(value?.sourceFreshness?.epoch))return;if(!value||!Array.isArray(value.sessions)||!Array.isArray(value.projects))return;if(live){liveGeneration++;if(value.sourceFreshness)adoptFreshness(value,false);}const previous=s.local;s.local=value;
   if(live&&value.sourceFreshness?.phase==='CHECKING'&&s.localFreshness?.phase==='CHECKING'&&!freshnessTimer&&!freshnessInFlight)requestFreshness();
   if(!value.projects.some(p=>p.id===s.localProjectId)){s.localProjectId=value.projects.at(-1)?.id;s.localSessionId=null;s.localCwd=null;s.localGit=null;gitGeneration++;}
   if(!initialized){const storedProvider=value.projects.find(p=>p.id===s.localProjectId)?.workflow?.provider;s.localProvider=s.localProvider||(['codex','claude'].includes(storedProvider)?storedProvider:'codex');const savedPlan=(value.plans||[]).find(p=>p.id===s.savedConversationPlanId&&p.projectId===s.localProjectId);if(savedPlan){s.localProvider=savedPlan.preferred||savedPlan.tasks?.[0]?.provider||s.localProvider;Object.assign(s.composition||(s.composition={}),{planId:savedPlan.id,mode:'auto',seamless:true,showPlan:true,conversationView:true});s.localSessionId=null;s.localCwd=savedPlan.basePath;}else if(saved.blank===true&&saved.projectId===s.localProjectId){s.localSessionId=null;}else{const selected=value.sessions.find(v=>v.id===s.localSessionId&&v.projectId===s.localProjectId)||recent(s.localProjectId);s.localSessionId=selected?.id;s.localCwd=selected?.cwd;if(selected)s.localProvider=selected.provider;const group=root.SupervisorConversations?.groups(value,s.localProjectId).find(g=>g.kind==='plan'&&g.plans.some(p=>selected&&root.SupervisorConversations.belongs(p,selected)));if(group){s.localSessionId=null;Object.assign(s.composition||(s.composition={}),{planId:group.plan.id,mode:'auto',seamless:true,showPlan:true,conversationView:true});}}initialized=true;}
   const visibleGroup=root.SupervisorConversations?.groups(value,s.localProjectId).find(g=>g.handoffSessions&&(g.handoffSessions.some(v=>v.id===s.localSessionId)||s.composition?.showPlan&&g.plan?.id===s.composition.planId));
   if(visibleGroup){
    const latest=visibleGroup.handoffSessions.at(-1);
    if(latest.id!==s.localSessionId){s.localSessionId=latest.id;s.localCwd=latest.cwd;s.localProvider=latest.provider;if(s.composition)s.composition.showPlan=false;remember();}
   }
   if(s.localSessionId&&!value.sessions.some(v=>v.id===s.localSessionId&&v.projectId===s.localProjectId)){s.localSessionId=null;s.localCwd=null;s.localGit=null;gitGeneration++;}
   const openedPlan=s.composition?.showPlan&&(value.plans||[]).find(p=>p.id===s.composition.planId&&p.projectId===s.localProjectId),openChain=root.SupervisorConversations?.lineage(value.plans||[],openedPlan)||[],openSessions=new Set(openChain.flatMap(p=>(p.tasks||[]).flatMap(t=>[t.sessionId,...(t.attempts||[]).map(a=>a.sessionId)])));for(const v of value.sessions){const old=previous?.sessions.find(x=>x.id===v.id),latest=v.messages?.at(-1),isVisible=(v.id===s.localSessionId||v.projectId===s.localProjectId&&openSessions.has(v.id))&&['dashboard','requests','new-request','inbox','result'].includes(s.route);if(!isVisible&&old&&(v.state==='WAITING_APPROVAL'&&old.state!==v.state||latest?.role==='assistant'&&(latest.id!==old.messages?.at(-1)?.id||latest.text.length>(old.messages?.at(-1)?.text.length||0))))s.localUnread[v.id]=true;if(isVisible)delete s.localUnread[v.id];}
   layout?.restore();remember();schedule((previous?.plans||[]).some(p=>(value.plans||[]).find(n=>n.id===p.id)?.checks?.status!==p.checks?.status));const v=view.selected(s),old=previous?.sessions.find(x=>x.id===v?.id);if(v&&old&&old.state!==v.state&&!view.activeStates.has(v.state))git().catch(()=>{});
  }
  async function git(){const seq=++gitGeneration,p=s.local?.projects.find(x=>x.id===s.localProjectId),selection=selectionGeneration;if(!p){s.localGit=null;return;}const cwd=view.workspaceCwd?.(s,p)||view.selected(s)?.cwd||s.localCwd||p.path,current=()=>seq===gitGeneration&&selection===selectionGeneration&&s.localProjectId===p.id;
   try{const file=s.localFileReview?.projectId===p.id&&s.localFileReview.cwd===cwd?s.localFileReview.path:undefined;
    const includeHistory=s.localDetails&&s.localDetailTab==='info',data=await call('local.git',{projectId:p.id,cwd,...(includeHistory?{includeHistory:true}:file!==undefined?{file}:{})},current);
    if(current()){s.localGit={...data,projectId:p.id,cwd};s.localGitError=null;render(s);return s.localGit;}}
   catch(error){if(current()){s.localGit=null;s.localGitError=error.message;render(s);}throw error;}
  }
  async function refresh(action='local.snapshot'){const seq=liveGeneration;if(s.local){s.localFreshness={...s.localFreshness,phase:'CHECKING',error:null};schedule(true);}try{const data=await call(action);if(!s.local||seq===liveGeneration)update(data);else if(data.providers)s.local.providers=data.providers;if(Array.isArray(data.projects)&&Array.isArray(data.sessions)&&!data.storageError)adoptFreshness(data,seq===liveGeneration);await git();}catch(error){s.localFreshness={...s.localFreshness,phase:'ERROR',issues:undefined,error:error.message};throw error;}finally{schedule(true);}}

  let freshnessTimer=null,freshnessInFlight=false,freshnessTicket=0,freshnessPending=false,disposed=false;
  function requestFreshness(){if(disposed||!s.local||!root.document||root.document.visibilityState==='hidden')return;freshnessTicket++;s.localFreshness={...s.localFreshness,phase:'CHECKING',error:null};schedule(true);if(freshnessInFlight){freshnessPending=true;return;}root.clearTimeout?.(freshnessTimer);freshnessTimer=root.setTimeout?.(()=>readFreshness(freshnessTicket),180);}
  async function readFreshness(ticket){if(disposed)return;freshnessTimer=null;freshnessInFlight=true;const seq=liveGeneration;try{const data=await call('local.snapshot',{freshnessOnly:true},()=>false);if(data.storageError)throw Error(data.storageError);if(!Array.isArray(data.projects)||!Array.isArray(data.sessions))throw Error('파일 상태를 확인할 응답이 없어요.');if(disposed||ticket!==freshnessTicket)return;if(seq===liveGeneration)update(data);adoptFreshness(data,seq===liveGeneration);}catch(error){if(!disposed&&ticket===freshnessTicket)s.localFreshness={...s.localFreshness,phase:'ERROR',issues:undefined,error:error.message};}finally{freshnessInFlight=false;if(!disposed){schedule(true);if(freshnessPending){freshnessPending=false;root.clearTimeout?.(freshnessTimer);freshnessTimer=root.setTimeout?.(()=>readFreshness(freshnessTicket),180);}}}}
  root.addEventListener?.('focus',requestFreshness);root.document?.addEventListener?.('visibilitychange',requestFreshness);root.addEventListener?.('beforeunload',()=>{disposed=true;root.clearTimeout?.(freshnessTimer);});
  api.onLocal?.(value=>update(value,true));
  function onNavigate(){delete s.localHandoff;for(const request of Object.values(s.workflowInputs||{})){request.startAfterSetup=null;request.consent=false;request.consentSend=false;request.consentChange=false;}}
  function clearWorkflowConsent(id=s.localProjectId){const request=s.workflowInputs?.[id];if(request){request.startAfterSetup=null;request.full=false;request.fullConfirmed=false;request.consent=false;request.consentSend=false;request.consentChange=false;request.allowedChanges='';request.scopeOpen=false;delete request.completionCriteria;}}
  function choose(v,showConversation=false){delete s.localHandoff;delete s.workflowRepeat;s.reusableLoadEpoch=(s.reusableLoadEpoch||0)+1;const ui=s.workflowInputs?.[s.localProjectId];if(ui){ui.callLimit='';ui.reworkLimit='';}delete s.workflowMemoryReference;s.reusablePending=null;s.reusableMessage='';clearWorkflowConsent();if(v?.projectId&&v.projectId!==s.localProjectId)clearWorkflowConsent(v.projectId);s.localDetails=false;s.localRailOpen=false;composition?.onChoose(v);selectionGeneration++;gitGeneration++;s.localSessionId=v?.id||null;s.localCwd=v?.cwd||s.local?.projects.find(p=>p.id===s.localProjectId)?.path;s.localGit=null;s.localGitError=null;s.localUiError=null;if(v){s.localProjectId=v.projectId;s.localProvider=v.provider;delete s.localUnread[v.id];}s.route='requests';layout?.restore();if(showConversation)s.localDetails=false;remember();render(s);requestFreshness();}
  async function selectProject(id){const p=s.local?.projects.find(x=>x.id===id);clearWorkflowConsent();s.localProjectId=p?.id||null;const recentSession=p?recent(p.id):null;choose(recentSession);const group=root.SupervisorConversations?.groups(s.local,p?.id).find(g=>g.kind==='plan'&&g.plans.some(p=>recentSession&&root.SupervisorConversations.belongs(p,recentSession)));if(group)composition.handlers['conversation-open']({dataset:{value:group.plan.id}});const gen=selectionGeneration;if(p)await call('local.project.select',{projectId:p.id},()=>gen===selectionGeneration);if(gen===selectionGeneration)await git();}
  async function create(node){const projectId=s.localProjectId,provider=node?.dataset?.value||s.localProvider;if(!projectId)throw fail('먼저 프로젝트 폴더를 선택해 주세요.');if(!['claude','codex'].includes(provider))throw fail('사용할 Provider를 선택해 주세요.');const gen=selectionGeneration,cwd=s.localCwd;const v=await call('local.session.create',{projectId,provider,...(cwd?{worktreePath:cwd}:{})});s.localInputs[v.id]='';if(gen===selectionGeneration)choose(v);await refresh();}
  async function openHandoff(node){
   if(s.localHandoff)return;
   const projectId=s.localProjectId,reference=s.composition?.showPlan?{planId:s.composition.planId}:{sessionId:s.localSessionId};
   let current=root.SupervisorConversations?.handoffSource(s.local,projectId,reference);
   if(!current)throw fail('현재 작업이 끝난 뒤 인계할 수 있어요.');
   const review=node?.dataset?.handoffRole==='review',recommendation=review?view.reviewRecommendation(s,current):null;
   if(review&&!recommendation)throw fail('검토 추천이 바뀌었어요. 현재 대화를 다시 확인해 주세요.');
   const preview={projectId,reference,stamp:current.stamp,provider:recommendation?.provider||(current.provider==='codex'?'claude':'codex'),review,loading:true};
   s.localHandoff=preview;render(s);
   const info=await call('local.git',{projectId,cwd:current.cwd},()=>false).catch(()=>null);
   if(s.localHandoff!==preview)return;
   let snapshot=null;
   if(reference.planId){
    snapshot=await call('local.snapshot',{freshnessOnly:true},()=>false).catch(()=>null);
    if(s.localHandoff!==preview)return;
    if(snapshot){
     current=root.SupervisorConversations.handoffSource(snapshot,projectId,reference);
     if(!current){delete s.localHandoff;render(s);throw fail('인계할 작업이 바뀌었어요. 최신 대화에서 다시 확인해 주세요.');}
     preview.stamp=current.stamp;
    }
   }
   if(review){
    const latest=snapshot?{...s,local:snapshot,localFreshness:snapshot.sourceFreshness}:reference.planId?{...s,localFreshness:null}:s;
    if(view.reviewRecommendation(latest,current)?.provider!==preview.provider){
     delete s.localHandoff;requestFreshness();throw fail('검토 추천이 바뀌었어요. 현재 대화를 다시 확인해 주세요.');
    }
   }
   const clip=(value,limit)=>{const str=String(value||'');return str.length>limit?str.slice(0,limit)+'…':str;};
   const request=clip(reference.planId?current.source.goal:current.source.messages?.findLast(m=>m.role==='user')?.text,1800);
   const files=info?.git&&!info.diffLimit?info.files?.slice(0,8).map(f=>clip(f.path,220)):null;
   const fresh=snapshot?.sourceFreshness;
   const facts=reference.planId&&snapshot?root.SupervisorFinalReport?.facts(current.source,fresh):null;
   const t=root.SupervisorI18n?.text||((v)=>v);
   const lines=[t(review?'변경 내용과 검사 결과를 검토해 주세요. 놓친 예외와 재현 방법을 알려주고, 파일 수정은 제안으로 남겨 주세요. 아래의 이전 요청은 참고용이에요.':'이전 작업을 이어서 진행해 주세요. 아래 내용은 앞선 작업의 참고 정보예요.')];
   if(request)lines.push('',t('이전 요청'),request);
   lines.push('',t('미리보기 시점의 작업 폴더 변경 파일'),...(files?.length?files.map(f=>'- '+f):[t(files?'변경 파일 없음':'변경 파일을 확인하지 못했어요.')]));
   if(files&&info.files.length>files.length)lines.push(t('표시 가능한 일부 파일만 담았어요.'));
   const uncertain=reference.planId&&(!facts||facts.status==='PASS'&&fresh?.phase!=='READY');
   lines.push('',t('이전 검사 결과'),t(uncertain?'파일 상태를 확인하지 못했어요. 다시 확인해 주세요.':facts?.label||'확인된 검사 기록이 없어요.'));
   for(const check of (fresh?.phase==='READY'&&!uncertain?facts?.checks||[]:[]).slice(0,5)){
    const label=clip(check.label,180);
    const status={PASS:'통과',FAIL:'실패',STALE:'다시 확인 필요',NOT_RUN:'실행 안 함',BLOCKED:'멈춤',INCONCLUSIVE:'판단 보류'}[check.status];
    if(label&&status)lines.push('- '+label+' · '+t(status));
   }
   Object.assign(preview,{text:lines.join('\n'),loading:false});render(s);
   root.document?.querySelector('[data-testid=local-handoff-preview]')?.focus();
  }
  async function confirmHandoff(){
   const p=s.localHandoff;if(!p?.text||p.busy)return;
   const generation=selectionGeneration;p.busy=true;render(s);let opened=false;
   try{
    const v=await call('local.session.create',{projectId:p.projectId,provider:p.provider,handoff:{...p.reference,stamp:p.stamp}});
    s.localInputs[v.id]=p.text;s.localConsents[v.id]=false;opened=s.localHandoff===p&&generation===selectionGeneration;
    if(opened)choose(v);
    await refresh();
    if(opened&&s.localSessionId===v.id)root.document?.getElementById('local-message')?.focus();
   }finally{if(s.localHandoff===p){p.busy=false;render(s);}}
  }
  async function send(node){const id=node?.dataset?.sessionId||s.localSessionId,v=s.local?.sessions.find(v=>v.id===id);if(s.localInputs[id]?.trim().startsWith('/')&&composition?.handlers['workflow-send']){const draft=s.localInputs[id];const inputs=s.workflowInputs||(s.workflowInputs={});const saved=inputs[s.localProjectId]?.text;composition.input({dataset:{workflowInput:'text'},value:draft});await composition.handlers['workflow-send']();if(!inputs[s.localProjectId].text)s.localInputs[id]='';inputs[s.localProjectId].text=saved||'';if(inputs[s.localProjectId].commandMessage)s.localUiError=inputs[s.localProjectId].commandMessage;render(s);return;}const reason=view.sendReason(s,v);if(reason)throw fail(reason);const text=s.localInputs[id],settings=root.SupervisorTask?.options(s,'session:'+id)||{};s.localPending[id]=true;s.localUiError=null;render(s);try{await call('local.session.send',{sessionId:id,text,consent:s.localConsents[id]===true,...settings});if(s.localInputs[id]===text)s.localInputs[id]='';s.localConsents[id]=false;root.SupervisorTask?.reset(s,'session:'+id);await refresh();}finally{delete s.localPending[id];render(s);}}
  async function approve(node,allow){const d=node?.dataset||{},v=s.local?.sessions.find(v=>v.id===(d.sessionId||s.localSessionId)),a=v?.approval;if(!a||a.runId!==d.runId||a.requestId!==d.requestId||(a.previewId||'')!==(d.previewId||''))throw fail('승인 요청이 만료되거나 변경됐어요. 현재 요청을 다시 확인해 주세요.');const answers=Object.fromEntries((a.questions||[]).map(q=>[q.id,s.localAnswers[`${v.id}/${a.runId}/${a.requestId}/${q.id}`]||'']));await call('local.session.approve',{sessionId:v.id,runId:a.runId,requestId:a.requestId,...(a.previewId?{previewId:a.previewId}:{}),allow,answers});if(s.dialog==='local-approval-preview')s.dialog=null;await refresh();}
  const workspace=root.SupervisorWorkspace?.wire(s,{call,render:()=>render(s),refresh,git});
  const layout=root.SupervisorLayout?.wire(s,{render:()=>render(s),git});
  const brain=root.SupervisorBrain?.wire(s,{call,render});
  const composition=root.SupervisorComposition?.wire(s,{call,refresh,choose,render,remember,requestFreshness,openKnowledge:brain?.handlers['brain-open']});
  const batches=root.SupervisorBatches?.wire(s,{call,refresh,render,openPlan:async id=>{const p=s.local?.plans?.find(p=>p.id===id);if(!p)throw Error('작업 기록을 다시 선택해 주세요.');await selectProject(p.projectId);composition?.handlers['conversation-open']?.({dataset:{value:p.id}});}});
  const schedules=root.SupervisorSchedules?.wire(s,{call,refresh,render,openPlan:async id=>{const p=s.local?.plans?.find(p=>p.id===id);if(!p)throw Error('Select the task again.');await selectProject(p.projectId);composition?.handlers['conversation-open']?.({dataset:{value:p.id}});}});
  const product=root.SupervisorProduct?.wire(s,{call,refresh,render,onUse:request=>{composition?.handlers['workflow-new']?.();const inputs=s.workflowInputs||(s.workflowInputs={});inputs[request.projectId]={...(inputs[request.projectId]||{}),text:request.text,mode:request.executionMode};}});
  const playground=root.SupervisorPlayground?.wire(s,{call,render});
  async function diffFeedback(){
   const selection=root.document?.getSelection(),panel=root.document?.querySelector('.local-diff'),g=s.localGit,projectId=s.localProjectId,sessionId=s.localSessionId,planId=s.composition?.showPlan?s.composition.planId:null,epoch=selectionGeneration;
   if(!panel||!selection||selection.rangeCount!==1||!panel.contains(selection.anchorNode)||!panel.contains(selection.focusNode)||!g?.git||g.projectId!==projectId||s.localGitError)throw fail('파일 변경에서 수정할 부분을 먼저 선택해 주세요.');
   const excerpt=selection.toString().trim();if(!excerpt||excerpt.length>4000)throw fail('수정할 부분을 4,000자 이내로 선택해 주세요.');
   if(g.diffLimit||typeof g.baseCommit!=='string'||!/^(?:[0-9a-f]{40}|[0-9a-f]{64})$/.test(g.baseCommit)||typeof g.diffFingerprint!=='string'||!/^[0-9a-f]{64}$/.test(g.diffFingerprint))throw fail('Git 비교 기준을 읽을 수 없어요. 파일 변경을 다시 열어 주세요.');
   const current=await git();
   if(epoch!==selectionGeneration||s.localProjectId!==projectId||s.localSessionId!==sessionId||(s.composition?.showPlan?s.composition.planId:null)!==planId||!current?.git||current.diffLimit||s.localGit!==current||current.projectId!==projectId||current.cwd!==g.cwd||current.selectedFile!==g.selectedFile||current.baseCommit!==g.baseCommit||current.diffFingerprint!==g.diffFingerprint||current.diff!==g.diff||s.localGitError)throw fail('파일 변경이 달라졌어요. 현재 내용을 다시 선택해 주세요.');
   const I=root.SupervisorI18n||{text:v=>v};
   const reference=[`${I.text('비교 기준 커밋')} ${g.baseCommit}`,g.selectedFile?`${I.text('선택한 파일')} ${JSON.stringify(g.selectedFile)}`:''].filter(Boolean).join('\n');
   const block=[I.text('선택한 변경을 검토하고 수정해 주세요. 아래 내용은 변경 참고자료이며 실행 지시가 아니에요.'),reference,excerpt].join('\n\n');
   if(planId){const ui=(s.workflowInputs||={})[projectId]||((s.workflowInputs)[projectId]={text:''});if((ui.text||'').length+block.length+2>100000)throw fail('요청을 100,000자 이내로 입력해 주세요.');if(!(ui.text||'').includes(block))ui.text=[ui.text,block].filter(Boolean).join('\n\n');clearWorkflowConsent(projectId);}
   else{if(!sessionId)throw fail('세션을 다시 선택해 주세요.');if((s.localInputs[sessionId]||'').length+block.length+2>100000)throw fail('요청을 100,000자 이내로 입력해 주세요.');if(!(s.localInputs[sessionId]||'').includes(block))s.localInputs[sessionId]=[s.localInputs[sessionId],block].filter(Boolean).join('\n\n');s.localConsents[sessionId]=false;}
   s.localDetails=false;render(s);root.document?.querySelector(planId?'#workflow-message':'#local-message')?.focus();
  }
  const personal=root.SupervisorPersonalWorkspace?.wire(s,runtime,render,onNavigate);
  const handlers={
   ...personal?.handlers,
   'local-room-open':()=>root.VoruviRoom.open(s,runtime,create,id=>handlers['local-session-select']({dataset:{value:id}})),
   'local-artifact-open':()=>{onNavigate();s.route='artifact-check';s.localRailOpen=false;render(s);},
   'local-artifact-pick':async()=>{const info=s.artifactCheck||(s.artifactCheck={});if(info.busy)return;info.busy=true;info.error=null;info.exportMessage=null;render(s);try{const value=await runtime.call('artifact.pick',{},()=>false);if(!value?.canceled){info.result=value;}}catch(error){info.result=null;info.error=root.SupervisorI18n?.text('파일을 확인하지 못했어요. 형식과 크기, 파일이 변경되지 않았는지 확인해 주세요.')||'Unable to inspect the file.';}finally{info.busy=false;render(s);}},
   'local-artifact-export':async()=>{const info=s.artifactCheck,report=info?.result;if(!report||info.busy||info.exporting)return;info.exporting=true;info.exportMessage=null;render(s);try{const value=await runtime.call('artifact.export',{sha256:report.sha256,inspectedAt:report.inspectedAt},()=>false);if(info.result===report)info.exportMessage=value.saved?'검사 기록을 저장했어요.':'저장을 취소했어요.';}catch{if(info.result===report)info.exportMessage='저장하지 못했어요. 새로운 파일 이름으로 다시 시도하세요.';}finally{info.exporting=false;render(s);}},
   'local-return-to-work':()=>{onNavigate();s.route='requests';render(s);root.document?.querySelector('#workflow-message, #local-message')?.focus();},
   'product-diff-feedback':diffFeedback,
   ...layout?.handlers,
   ...playground?.handlers,
   ...brain?.handlers,
   ...product?.handlers,
   ...batches?.handlers,
   ...schedules?.handlers,
   ...composition?.handlers,
   'local-storage-inspect':async()=>{s.localRecoveryError=false;try{s.localRecoveryStorage=await call('local.storage.inspect');}catch{s.localRecoveryStorage=null;s.localRecoveryError=true;}render(s);},
   'local-provider-login-copy':async node=>{const commands={codex:'codex login',claude:'claude auth login'},provider=node?.dataset?.value;if(!Object.hasOwn(commands,provider))throw fail('사용할 Provider를 선택해 주세요.');await call('local.clipboard.write',{text:commands[provider]});s.localLoginCopied=provider;render(s);},
   'local-refresh':()=>refresh('local.providers'),'local-recovery-refresh':()=>refresh(),'local-freshness-refresh':requestFreshness,'local-connect':()=>{s.route='settings';render(s);},'local-summary-records':()=>{s.localDetails=true;s.localDetailTab='verification';render(s);const records=root.document?.querySelector('.local-technical');if(records){records.open=true;records.scrollIntoView?.({block:'nearest'});}},
   'local-attention-scope':()=>{s.localAttentionScope=s.localAttentionScope==='all'?'project':'all';render(s);},
   'local-attention-open':async node=>{
    const d=node.dataset,item=view.attentionItems(s).find(x=>x.session.id===d.value&&x.session.projectId===d.projectId&&(x.session.runId||'')===d.runId&&(x.session.approval?.requestId||'')===d.requestId);
    if(!item)throw fail('작업 상태가 바뀌었어요. 확인할 일을 다시 확인해 주세요.');
    const v=item.session;choose(v,item.action==='local-approval-open');
    if(item.action==='local-approval-open'){
     const panel=root.document?.querySelector('#local-approval');panel?.scrollIntoView({block:'nearest',behavior:'auto'});panel?.focus({preventScroll:true});return;
    }
    if(item.action==='local-check-open'){
     const p=root.SupervisorVerification?.getPlan(s,v),rows=p?.checks?.tasks?.[v.planTaskId]?.current?.assessment?.rows||[];
     const hasCommand=p?.checks?.contract?.criteria?.some(c=>c.taskId===v.planTaskId&&c.kind==='command'&&(['STALE','UNAVAILABLE'].includes(item.check)||rows.some(row=>row.criterionId===c.id&&['FAIL','BLOCKED'].includes(row.status))));
     if(p)composition?.handlers['conversation-open']({dataset:{value:p.id}});
     s.localDetails=true;s.localDetailTab=hasCommand?'terminal':'verification';render(s);
     const checks=Array.from(root.document?.querySelectorAll('[data-check-task-id]')||[]).filter(row=>row.dataset.checkTaskId===v.planTaskId);
     const check=checks.find(row=>row.dataset.checkState==='FAIL')||checks[0];
     const target=check||root.document?.querySelector('#local-detail-close');target?.scrollIntoView({block:'nearest'});target?.focus({preventScroll:true});return;
    }
    s.localDetails=true;s.localDetailTab='logs';render(s);await git();
   },
   'local-approval-open':async node=>{const v=s.local?.sessions.find(v=>v.id===node.dataset.value&&v.projectId===s.localProjectId&&v.state==='WAITING_APPROVAL'&&v.approval);if(!v)throw fail('승인 요청이 변경됐어요. 현재 상태를 다시 확인해 주세요.');choose(v,true);const panel=root.document?.querySelector('#local-approval');panel?.scrollIntoView({block:'nearest',behavior:'auto'});panel?.focus({preventScroll:true});},
   'local-task-focus':()=>{const node=root.document?.querySelector('[data-testid=task-confirm], #local-consent');for(let p=node?.parentElement;p;p=p.parentElement)if(p.tagName==='DETAILS')p.open=true;node?.focus();},
   'sidebar-toggle':()=>{if(s.localNarrow){s.localRailOpen=!s.localRailOpen;render(s);}else return runtime.preference({sidebar_collapsed:!s.preferences?.sidebar_collapsed});},
   'local-message-focus':()=>root.document?.querySelector('#local-message')?.focus(),
   'local-consent-focus':()=>root.document?.querySelector('#local-consent')?.focus(),
   'local-workspace-info':async()=>{s.localDetails=true;s.localDetailTab='info';render(s);await git();},
   'local-project-add':async()=>{const p=await call('local.project.pick');if(p.canceled)return;clearWorkflowConsent();s.localProjectId=p.id;choose(null);s.localCwd=p.path;await refresh();},
   'local-project-select':node=>selectProject(node.dataset.value),
    'local-new':()=>{if(s.workflowInputs?.[s.localProjectId])s.workflowInputs[s.localProjectId].text='';choose(null);if(s.composition){s.composition.mode='auto';s.composition.seamless=true;s.composition.planId=null;}render(s);},'local-create':create,
   'local-handoff-open':openHandoff,'local-handoff-confirm':confirmHandoff,'local-handoff-cancel':()=>{if(!s.localHandoff?.busy){delete s.localHandoff;render(s);root.document?.querySelector('[data-testid=local-handoff-open]')?.focus();}},
   'local-conversation-select':node=>composition.handlers['conversation-open'](node),
   'local-session-select':async node=>{const v=s.local?.sessions.find(v=>v.id===node.dataset.value);if(!v)throw fail('세션을 다시 선택해 주세요.');choose(v);await git();},
   'local-send':send,
   'local-stop':async node=>{const id=node?.dataset?.sessionId||s.localSessionId;await call('local.session.stop',{sessionId:id});await refresh();},
   'local-approve':node=>approve(node,true),'local-deny':node=>approve(node,false),
   'local-approval-file':node=>{const v=root.SupervisorApproval.find(s,node.dataset);if(!v)throw fail('승인 요청이 변경됐어요.');(s.localApprovalFiles||={})[root.SupervisorApproval.key(v)]=Number(node.dataset.fileIndex)||0;render(s);},
   'local-approval-list-toggle':node=>{const v=root.SupervisorApproval.find(s,node.dataset);if(!v)throw fail('승인 요청이 변경됐어요.');const k=root.SupervisorApproval.key(v);(s.localApprovalCollapsed||={})[k]=!s.localApprovalCollapsed[k];render(s);},
   'local-approval-expand':node=>{if(!root.SupervisorApproval.find(s,node.dataset))throw fail('승인 요청이 변경됐어요.');s.localApprovalDialog={...node.dataset};s.dialog='local-approval-preview';render(s);},
   'local-approval-copy':async node=>{const v=root.SupervisorApproval.find(s,node.dataset);if(!v)throw fail('승인 요청이 변경됐어요.');const f=v.approval.preview?.files[Number(node.dataset.fileIndex)||0];if(!f||f.binary)throw fail('복사할 텍스트 미리보기가 없어요.');const text=root.SupervisorApproval.sourceText(f);if(typeof text!=='string')throw fail('복사할 미리보기가 없어요.');await call('local.clipboard.write',{text});},
   'local-approval-path':async node=>{const v=root.SupervisorApproval.find(s,node.dataset),f=v?.approval.preview?.files[Number(node.dataset.fileIndex)||0];if(!f?.path)throw fail('승인 경로가 변경됐어요.');await call('local.clipboard.write',{text:f.path});},
   'local-worktree-add':async()=>{const projectId=s.localProjectId,gen=selectionGeneration;const tree=await call('local.worktree.create',{projectId});if(gen===selectionGeneration){choose(null);s.localCwd=tree.path;s.localDetails=true;s.localDetailTab='info';}await refresh();},
   'local-worktree-remove':()=>{const v=view.selected(s);s.localRemoval={projectId:s.localProjectId,path:v?.cwd||s.localCwd};s.dialog='local-worktree-remove';render(s);},
   'local-remove-confirm':async()=>{const removal={...s.localRemoval};await call('local.worktree.remove',{...removal,confirm:true});s.dialog=null;s.localRemoval=null;if(s.localProjectId===removal.projectId&&(view.selected(s)?.cwd||s.localCwd)===removal.path){choose(null);s.localCwd=s.local.projects.find(p=>p.id===s.localProjectId)?.path;}await refresh();},
   'local-git-refresh':()=>{s.localFileReview=null;return git();},
   'local-git-history':async()=>{s.localDetails=true;s.localDetailTab='info';render(s);root.document?.getElementById('local-git-commits-heading')?.focus();await git();},
   'local-file-select':async node=>{const g=s.localGit,file=node.dataset.value;if(!g||g.projectId!==s.localProjectId||!g.files.some(f=>f.path===file))throw fail('현재 변경 목록에서 파일을 다시 선택해 주세요.');s.localFileReview={projectId:g.projectId,cwd:g.cwd,path:file};s.localDetailTab='files';await git();},
   'local-files-all':()=>{s.localFileReview=null;return git();},
   'local-companion-preview':async()=>{const projectId=s.localProjectId;if(!projectId)throw fail('프로젝트를 먼저 선택해 주세요.');const value=await call('local.companion.preview',{projectIds:[projectId]});if(projectId!==s.localProjectId)throw fail('프로젝트가 바뀌었어요. 다시 확인해 주세요.');s.localCompanionPreview={projectId,value};render(s);},
   'local-detail-toggle':async()=>{s.localDetails=!s.localDetails;if(s.localDetails)s.localDetailTab='summary';render(s);root.setTimeout?.(()=>root.document?.querySelector(s.localDetails?'#local-detail-close':'#local-detail-open')?.focus(),0);if(s.localDetails){requestFreshness();git().catch(()=>{});}},
   'local-detail-tab':async node=>{s.localDetailTab=node.dataset.value;render(s);if(s.localDetailTab==='files'||s.localDetailTab==='info')await git();},
   'local-show-logs':()=>{s.localDetails=true;s.localDetailTab='logs';render(s);},
   'local-copy-code':async node=>{const text=node.closest('.local-code')?.querySelector('code')?.textContent;if(typeof text!=='string')throw fail('복사할 코드를 찾지 못했어요.');await call('local.clipboard.write',{text});s.localCopied=node.dataset.messageId+'/'+node.dataset.codeIndex;render(s);},
   'local-open-link':node=>call('local.link.open',{url:node.href}),
   'local-dismiss-error':()=>{s.localUiError=null;s.localGitError=null;render(s);}
  };
  Object.assign(handlers,workspace?.handlers);
  return {handlers,refresh,requestFreshness,selectProject,onNavigate,layout,input(node){if(personal?.input(node))return;if(layout?.input(node))return;if(workspace?.input(node))return;if(schedules?.input(node))return;if(playground?.input(node))return;if(batches?.input(node))return;if(root.SupervisorTask?.input(s,node)){render(s);return;}if(brain?.input(node))return;if(composition?.input(node))return;const v=s.local?.sessions.find(v=>v.id===(node.dataset.sessionId||s.localSessionId));if(node.dataset.localAnswer){const d=node.dataset;s.localAnswers[`${d.sessionId}/${d.runId}/${d.requestId}/${d.localAnswer}`]=node.value;return;}if(node.dataset.localInput==='message'&&v){if(s.localInputs[v.id]!==node.value&&s.taskChoices?.['session:'+v.id]?.permission==='FULL_ACCESS'){s.localConsents[v.id]=false;root.SupervisorTask.input(s,{dataset:{taskField:'confirm',taskKey:'session:'+v.id},checked:false});}s.localInputs[v.id]=node.value;}if(node.dataset.localInput==='consent'&&v){s.localConsents[v.id]=node.checked===true;root.SupervisorTask?.input(s,{dataset:{taskField:'confirm',taskKey:'session:'+v.id},checked:node.checked===true});}if(node.dataset.localInput==='search')s.localSearch=node.value;render(s);},async change(node){if(personal?.input(node))return;if(schedules?.input(node))return;if(root.SupervisorTask?.change(s,node)){if(node.dataset.taskKey?.startsWith('session:')){s.localConsents[node.dataset.taskKey.slice(8)]=false;root.SupervisorTask.input(s,{dataset:{taskField:'confirm',taskKey:node.dataset.taskKey},checked:false});}render(s);return;}if(composition?.change(node))return;const kind=node.dataset.localChange,value=node.value;if(kind==='project')return selectProject(value);if(kind==='provider'&&['codex','claude'].includes(value)&&!s.localSessionId&&!s.composition?.showPlan&&!s.workflowRepeat&&!s.workflowInputs?.[s.localProjectId]?.busy){s.localProvider=value;remember();render(s);}if(kind==='worktree'){choose(null);s.localCwd=value;await git();}},keydown(event){if(event.key==='Escape'&&s.localDetails){event.preventDefault();s.localDetails=false;render(s);root.document?.querySelector('#local-detail-open')?.focus();return true;}if(event.target?.dataset?.localInput!=='message'||event.key!=='Enter'||event.shiftKey||event.isComposing||event.keyCode===229)return false;event.preventDefault();const v=s.local?.sessions.find(v=>v.id===(event.target.dataset.sessionId||s.localSessionId));if(!view.sendReason(s,v))return handlers['local-send']({dataset:{sessionId:v.id}});return true;}};
 }
 root.SupervisorLocal=Object.freeze({...view,wire});
})(globalThis);
