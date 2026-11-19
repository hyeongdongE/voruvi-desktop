// A bounded coordinator over existing saved methods; never an execution or permission engine.
const {randomUUID}=require('node:crypto'),path=require('node:path');
const outcomes=require('./local-outcomes.cjs'),{safeError}=require('./local-providers.cjs');
const fail=message=>Object.assign(Error(message),{code:'BATCH_ERROR',status:409});
const now=()=>new Date().toISOString();
const key=p=>process.platform==='win32'?path.resolve(p).toLowerCase():path.resolve(p);
const overlaps=(a,b)=>{a=key(a);b=key(b);return a===b||a.startsWith(b+path.sep)||b.startsWith(a+path.sep);};
const pending=new Set(['WAITING','STARTING','RUNNING']);
function budget(data,b){
 try{
  const ids=new Set(),plans=(data.plans||[]).filter(p=>p.batch?.batchId===b.id);
  for(const item of b.items){if(item.planId&&!plans.some(p=>p.id===item.planId&&p.batch.itemId===item.id&&p.projectId===item.projectId))throw fail('업무 연결 기록을 확인해 주세요.');}
  for(const p of plans){if(!b.items.some(i=>i.planId===p.id&&i.id===p.batch.itemId&&i.projectId===p.projectId))throw fail('묶음 연결이 달라요.');
   for(const s of data.sessions.filter(s=>s.planId===p.id)){
    if(s.runId&&!(s.usageRuns||[]).some(r=>r.runId===s.runId))throw fail('실행 기록이 없어요.');
    for(const r of s.usageRuns||[]){if(!r.runId||r.planId!==p.id||r.sessionId!==s.id||ids.has(r.runId))throw fail('실행 기록을 확인해 주세요.');ids.add(r.runId);}
   }
  }
  return {attempts:ids.size,remaining:Math.max(0,b.maxProviderRequests-ids.size)};
 }catch{return {attempts:'UNKNOWN',remaining:0};}
}
class LocalBatches{
 constructor(r){this.r=r;this.quotes=new Map();this.pending=Promise.resolve();r.on('changed',()=>this.wake());}
 serial(fn){const next=this.pending.then(fn);this.pending=next.catch(()=>{});return next;}
 idle(){return this.pending;}
 list(){return this.r.data?.batches||[];}
 get(id){const b=this.list().find(b=>b.id===id);if(!b)throw fail('업무 묶음을 다시 선택해 주세요.');return b;}
 restore(){for(const b of this.list())if(['RUNNING','STOPPING'].includes(b.state)){
  b.state='PAUSED';for(const i of b.items)if(['STARTING','RUNNING'].includes(i.state)){i.state='ATTENTION';i.reason='앱이 다시 시작됐어요. 이전 작업은 다시 보내지 않았어요. 작업 기록을 확인해 주세요.';}
 }}
 assertIdleRoots(roots,exceptPlanId){
  const sessions=this.r.data.sessions.filter(s=>(!exceptPlanId||s.planId!==exceptPlanId)&&(this.r.active.has(s.id)||s.previousProcessAlive));
  const plans=(this.r.data.plans||[]).filter(p=>p.id!==exceptPlanId&&['RUNNING','STOPPING'].includes(p.state));
  const paths=[...sessions.map(s=>s.cwd),...plans.flatMap(p=>[p.basePath,...Object.values(p.bindings||{})]),...[...this.r.composition.verifier.operations].filter(([id])=>!exceptPlanId||!id.startsWith(exceptPlanId+'/')).map(([,o])=>o.cwd)].filter(Boolean);
  if(roots.some(root=>paths.some(p=>overlaps(root,p))))throw fail('선택한 폴더에서 다른 작업이나 검사가 진행 중이에요. 끝난 뒤 다시 준비해 주세요.');
 }
 async prepare({items}){
  await this.r.init();if(this.r.closed||this.r.storageError)throw fail('저장소 상태를 확인해 주세요.');
  if(!Array.isArray(items)||items.length<2||items.length>5||new Set(items.map(i=>i?.projectId)).size!==items.length)throw fail('서로 다른 프로젝트의 업무를 2~5개 선택해 주세요.');
  const roots=items.map(i=>this.r.project(i.projectId).path);if(roots.some((a,i)=>roots.slice(i+1).some(b=>overlaps(a,b))))throw fail('서로 겹치지 않는 프로젝트 폴더를 선택해 주세요.');this.assertIdleRoots(roots);
  const prepared=[];for(const i of items){if(!i||Object.keys(i).sort().join(',')!=='projectId,workflowId')throw fail('저장한 업무를 다시 선택해 주세요.');prepared.push(await this.r.prepareReusable(i));}
  for(const [id,q] of this.quotes)if(q.expiresAt<Date.now())this.quotes.delete(id);
  if(this.quotes.size>=10)throw fail('준비한 업무가 많아요. 잠시 후 다시 준비해 주세요.');
  this.assertIdleRoots(roots);const q={id:randomUUID(),expiresAt:Date.now()+10*60*1000,items:prepared};this.quotes.set(q.id,q);
  return {id:q.id,expiresAt:q.expiresAt,items:prepared.map(i=>({projectId:i.projectId,workflowId:i.workflowId,name:i.name,provider:i.provider,allowedChanges:i.allowedChanges,commands:i.memoryReference.commands})),suggestedMaxProviderRequests:prepared.reduce((n,i)=>n+i.suggestedLimits.maxProviderRequests,0)};
 }
 start(payload){return this.serial(async()=>{
  await this.r.init();if(this.r.closed||this.r.storageError||payload.confirmed!==true)throw fail('선택한 업무의 실행을 직접 확인해 주세요.');
  const previous=this.list().find(b=>b.quoteId===payload.quoteId);if(previous){if(previous.maxProviderRequests!==payload.maxProviderRequests)throw fail('이미 시작한 묶음의 한도는 바꾸지 않아요.');return structuredClone(previous);}
  if(this.list().some(b=>['RUNNING','STOPPING','PAUSED'].includes(b.state)))throw fail('진행 중이거나 멈춰 있는 업무 묶음을 먼저 확인해 주세요.');
  if(this.list().length>=50)throw fail('업무 묶음 보관 한도에 도달했어요. 기존 기록은 보존돼요.');
  const q=this.quotes.get(payload.quoteId);if(!q||q.expiresAt<Date.now())throw fail('업무 선택과 한도를 다시 준비해 주세요.');
  const ceiling=q.items.reduce((n,i)=>n+i.suggestedLimits.maxProviderRequests,0);
  if(!Number.isSafeInteger(payload.maxProviderRequests)||payload.maxProviderRequests<1||payload.maxProviderRequests>ceiling)throw fail('현재 허용 범위 안에서 전체 실행 한도를 정해 주세요.');
  for(const item of q.items){this.r.followups.assertStart(item.projectId);const current=await this.r.prepareReusable({projectId:item.projectId,workflowId:item.workflowId});if(current.stamp!==item.stamp)throw fail('파일이나 실행 범위가 변경됐어요. 업무를 다시 준비해 주세요.');}
  this.assertIdleRoots(q.items.map(i=>this.r.project(i.projectId).path));const b={version:1,id:'batch_'+randomUUID(),quoteId:q.id,state:'RUNNING',createdAt:now(),maxProviderRequests:payload.maxProviderRequests,items:q.items.map(i=>({id:randomUUID(),projectId:i.projectId,workflowId:i.workflowId,name:i.name,provider:i.provider,stamp:i.stamp,maxProviderRequests:i.suggestedLimits.maxProviderRequests,maxRework:i.suggestedLimits.maxRework,state:'WAITING',planId:null,reason:''}))};
  this.r.data.batches=[...this.list(),b];await this.r.persist();this.r.broadcast();return structuredClone(b);
 });}
 attach(p,context){const b=this.get(context.batchId),i=b.items.find(i=>i.id===context.itemId);if(b.state!=='RUNNING'||!i||i.state!=='STARTING'||i.planId||p.projectId!==i.projectId||p.workflow?.repeat?.workflowId!==i.workflowId||p.workflow.repeat.stamp!==i.stamp)throw fail('현재 묶음의 실행 연결을 확인해 주세요.');i.planId=p.id;p.batch={batchId:b.id,itemId:i.id};}
 assertDispatch(s){
  const p=this.r.data.plans?.find(p=>p.id===s.planId),owned=p?.batch;
  if(owned){const b=this.get(owned.batchId),i=b.items.find(i=>i.id===owned.itemId);if(b.state!=='RUNNING'||!i||i.planId!==p.id||!['STARTING','RUNNING'].includes(i.state))throw fail('중단되었거나 연결이 달라진 업무 묶음이에요.');if(budget(this.r.data,b).remaining<1)throw fail('업무 묶음의 전체 AI 실행 한도에 도달했어요.');this.assertIdleRoots([this.r.project(i.projectId).path,s.cwd],p.id);}
  for(const b of this.list())for(const i of b.items){if(b.state!=='RUNNING'||!pending.has(i.state))continue;const project=this.r.project(i.projectId),linked=i.planId&&this.r.data.plans?.find(p=>p.id===i.planId),roots=[project.path,...Object.values(linked?.bindings||{})];if(i.planId!==p?.id&&(s.projectId===i.projectId||roots.some(root=>overlaps(root,s.cwd))))throw fail('업무 묶음이 사용하는 폴더에서 다른 작업을 시작하지 않아요.');}
 }
 itemView(i){
  const p=i.planId&&this.r.data.plans?.find(p=>p.id===i.planId),sessions=p?(p.tasks||[]).map(t=>this.r.data.sessions.find(s=>s.id===t.sessionId)).filter(Boolean):[];
  if(['STARTING','RUNNING'].includes(i.state)&&sessions.some(s=>s.state==='WAITING_APPROVAL'))return {...i,state:'WAITING_APPROVAL',reason:'AI 도구의 추가 승인이 필요해요. 해당 작업에서 직접 결정해 주세요.'};
  if(i.state==='VERIFIED'){
   const fresh=this.r.composition.verifier.freshness,issue=fresh?.issues?.some(v=>v.planId===i.planId);
   if(!p||!this.r.composition.approvalCurrent(p)||!outcomes.report(this.r.data,p.id).execution.verifiedSuccess||issue)return {...i,state:'ATTENTION',reason:'파일이나 검사 기록이 바뀌었어요. 해당 작업을 다시 확인해 주세요.'};
  }
  return {...i};
 }
 view(){return this.list().map(b=>{const usage=budget(this.r.data,b),items=b.items.map(i=>{const v=this.itemView(i);return usage.attempts==='UNKNOWN'&&v.state==='VERIFIED'?{...v,state:'ATTENTION',reason:'실행 연결 기록을 확인하지 못했어요. 완료 여부를 다시 확인해 주세요.'}:v;}),attention=items.filter(i=>i.state==='ATTENTION').length,verified=items.filter(i=>i.state==='VERIFIED').length,state=['RUNNING','PAUSED','STOPPING','STOPPED'].includes(b.state)?b.state:attention?'ATTENTION':verified===items.length?'COMPLETED':'ATTENTION';return {...b,items,state,attention,verified,...usage,actualBilledUSD:'UNKNOWN'};});}
 wake(){if(this.scheduled||!this.r.data||this.r.closed||this.r.upgradeQuiescing||this.r.storageError||!this.list().some(b=>b.state==='RUNNING'))return;this.scheduled=true;setImmediate(()=>{this.scheduled=false;this.serial(()=>this.pump()).catch(error=>{this.lastError=error.message;});});}
 async pump(){
  if(this.r.closed||this.r.storageError)return;const b=this.list().find(b=>b.state==='RUNNING');if(!b)return;
  const active=b.items.find(i=>['STARTING','RUNNING'].includes(i.state));
  if(active){const p=this.r.data.plans?.find(p=>p.id===active.planId);if(!p){active.state='ATTENTION';active.reason='실행 연결을 확인하지 못했어요. 자동으로 다시 보내지 않아요.';}
   else if(['RUNNING','STOPPING'].includes(p.state)||p.tasks.some(t=>this.r.active.has(t.sessionId))||Object.values(p.checks?.tasks||{}).some(r=>r.phase!=='IDLE'||r.force))return;
   else if(p.state==='COMPLETED'&&p.tasks.some(t=>t.runId&&p.checks?.tasks?.[t.id]?.checkedRunId!==t.runId)&&p.checks?.configured&&!p.checks.stopped)return;
   else{const report=outcomes.report(this.r.data,p.id);active.state=report.execution.verifiedSuccess?'VERIFIED':'ATTENTION';active.reason=active.state==='VERIFIED'?'':p.error||Object.values(p.checks?.tasks||{}).map(r=>r.haltReason).find(Boolean)||'검사나 파일 범위를 확인하지 못했어요. 해당 작업의 결과를 확인해 주세요.';}
   await this.r.persist();this.r.broadcast();
  }
  const i=b.items.find(i=>i.state==='WAITING');if(!i){b.state=b.items.every(i=>i.state==='VERIFIED')?'COMPLETED':'ATTENTION';await this.r.persist();this.r.broadcast();return;}
  try{
   const remaining=budget(this.r.data,b).remaining;if(!remaining)throw fail('업무 묶음의 전체 AI 실행 한도에 도달했어요.');
   const prepared=await this.r.prepareReusable({projectId:i.projectId,workflowId:i.workflowId});if(prepared.stamp!==i.stamp)throw fail('대기 중 파일이나 실행 범위가 변경됐어요. 다시 준비해 주세요.');
   if(this.r.closed||b.state!=='RUNNING')return;
   i.state='STARTING';await this.r.persist();
   const p=await this.r.composition.start({projectId:i.projectId,text:prepared.text,preferred:prepared.provider,executionMode:prepared.executionMode,repeatWorkflowId:i.workflowId,repeatStamp:i.stamp,executionLimits:{maxProviderRequests:Math.min(i.maxProviderRequests,remaining),maxRework:i.maxRework},batchContext:{batchId:b.id,itemId:i.id}});
   i.state='RUNNING';i.planId=p.id;await this.r.persist();this.r.broadcast();
  }catch(error){if(this.r.closed||this.r.storageError)return;i.state='ATTENTION';i.reason=safeError(error.message).slice(0,4000);await this.r.persist();this.r.broadcast();}
 }
 stop({batchId}){return this.serial(async()=>{
  await this.r.init();const b=this.get(batchId);b.state='STOPPING';await this.r.persist();this.r.broadcast();
  try{for(const i of b.items){const p=i.planId&&this.r.data.plans?.find(p=>p.id===i.planId);if(p){
    if(['RUNNING','FAILED','PAUSED'].includes(p.state)&&(p.tasks.some(t=>this.r.active.has(t.sessionId))||p.state==='RUNNING'&&p.tasks.some(t=>t.status==='WAITING')))await this.r.composition.stop({planId:p.id,version:p.version});
    else await this.r.composition.verifier.stopPlan(p);
    if(p.tasks.some(t=>this.r.active.has(t.sessionId)||this.r.data.sessions.find(s=>s.id===t.sessionId)?.previousProcessAlive))throw fail('이전 실행의 종료를 아직 확인하지 못했어요. 작업 기록을 확인하고 중단을 다시 시도해 주세요.');
   }}
   for(const i of b.items)if(pending.has(i.state))i.state='STOPPED';b.state='STOPPED';await this.r.persist();this.r.broadcast();
  }catch(error){if(!this.r.storageError){await this.r.persist();this.r.broadcast();}throw error;}
 });}
 resume({batchId}){return this.serial(async()=>{await this.r.init();if(this.r.closed||this.r.storageError)throw fail('저장소 상태를 확인해 주세요.');const b=this.get(batchId);if(b.state!=='PAUSED')throw fail('멈춰 있는 업무 묶음만 이어갈 수 있어요.');if([...this.r.active.values()].length||this.r.data.sessions.some(s=>s.previousProcessAlive))throw fail('이전 실행 프로세스의 종료를 먼저 확인해 주세요.');b.state='RUNNING';await this.r.persist();this.r.broadcast();return structuredClone(b);});}
}
module.exports={LocalBatches,budget,overlaps};
