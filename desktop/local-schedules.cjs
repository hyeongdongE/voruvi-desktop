// Scheduling coordinates the existing verified-repeat path; it grants no new execution rights.
const {randomUUID}=require('node:crypto');
const outcomes=require('./local-outcomes.cjs');
const fail=message=>Object.assign(Error(message),{code:'SCHEDULE_ERROR',status:409});
const terminal=new Set(['VERIFIED','FAILED','NEEDS_REVIEW','INTERRUPTED']);
const iso=t=>new Date(t).toISOString();
function validateRule(value){
 if(!value||!['DAILY','WEEKLY'].includes(value.rule)||typeof value.time!=='string'||!/^([01]\d|2[0-3]):[0-5]\d$/.test(value.time)||
  (value.rule==='DAILY'?value.weekday!==null:!Number.isInteger(value.weekday)||value.weekday<0||value.weekday>6))throw fail('예약 요일과 시간을 확인해 주세요.');
 return {rule:value.rule,time:value.time,weekday:value.weekday};
}
function nextOccurrence(after,rule){
 validateRule(rule);if(!Number.isFinite(after))throw fail('예약 시각을 확인해 주세요.');
 const [h,m]=rule.time.split(':').map(Number),d=new Date(after);d.setHours(h,m,0,0);
 for(let n=0;n<9;n++){if(d.getTime()>after&&(rule.rule==='DAILY'||d.getDay()===rule.weekday))return d.getTime();d.setDate(d.getDate()+1);d.setHours(h,m,0,0);}
 throw fail('다음 예약 시각을 확인하지 못했어요.');
}
class LocalSchedules{
 constructor(r,{clock=Date.now,zone=()=>Intl.DateTimeFormat().resolvedOptions().timeZone,timers=true,verifiedResult=p=>outcomes.report(r.data,p.id).execution.verifiedSuccess===true}={}){
  this.r=r;this.clock=clock;this.zone=zone;this.timers=timers;this.verifiedResult=verifiedResult;this.quotes=new Map();this.pending=Promise.resolve();this.stopped=false;
 }
 serial(fn){const next=this.pending.then(fn);this.pending=next.catch(()=>{});return next;}
 list(){return this.r.data?.schedules||[];}
 view(){return structuredClone(this.list());}
 get(id){const s=this.list().find(v=>v.id===id);if(!s)throw fail('예약을 다시 선택해 주세요.');return s;}
 ready(){if(this.r.closed||this.r.storageError||this.stopped)throw fail('앱과 저장소 상태를 확인해 주세요.');}
 async current(projectId,workflowId){
  const p=await this.r.prepareReusable({projectId,workflowId}),source=this.r.composition.plan(p.sourcePlanId),g=this.r.composition.workflowGrant(projectId,p.provider);
  if((this.r.data.sessions||[]).some(s=>s.previousProcessAlive||s.projectId===projectId&&this.r.active.has(s.id)))throw fail('이전 AI 작업의 종료를 먼저 확인해 주세요.');
  this.r.batches?.assertIdleRoots?.([this.r.project(projectId).path,p.worktreePath].filter(Boolean));
  if(!['MANUAL','PROJECT_AUTO'].includes(source.permission)||source.permission!==g.permission||source.workflow?.grantId!==g.id||source.approval?.authorization?.grantId!==g.id||!this.r.composition.approvalCurrent(source))throw fail('현재 권한으로 검증된 작업 방식만 예약할 수 있어요. 전체 접근 작업은 예약하지 않아요.');
  return {prepared:p,grant:g,source};
 }
 async check(s){
  if(s.timeZone!==this.zone()||Date.parse(s.expiresAt)<=this.clock())throw fail('예약 기간이나 시간대가 달라졌어요. 새 예약을 준비해 주세요.');
  const c=await this.current(s.projectId,s.workflowId);
  if(c.prepared.stamp!==s.stamp||c.grant.id!==s.grantId||c.source.id!==s.sourcePlanId||c.source.permission!==s.permission||JSON.stringify(c.prepared.suggestedLimits)!==JSON.stringify(s.executionLimits))throw fail('파일, 검사 방법 또는 권한이 달라졌어요. 새 예약을 준비해 주세요.');
  return c.prepared;
 }
 async prepare(payload){
  await this.r.init();this.ready();validateRule(payload);
  if(!Number.isSafeInteger(payload.maxRuns)||payload.maxRuns<1||payload.maxRuns>30)throw fail('실행 횟수는 1~30회로 정해 주세요.');
  const {prepared:p,grant:g,source}=await this.current(payload.projectId,payload.workflowId),at=this.clock();
  for(const [id,q] of this.quotes)if(q.quoteExpiresAt<=at)this.quotes.delete(id);
  if(this.quotes.size>=10||this.list().length>=20)throw fail('예약 보관 한도에 도달했어요. 기존 기록은 보존돼요.');
  const q={schemaVersion:1,id:'schedule_'+randomUUID(),revision:1,projectId:p.projectId,workflowId:p.workflowId,quoteId:randomUUID(),stamp:p.stamp,grantId:g.id,sourcePlanId:p.sourcePlanId,permission:source.permission,...validateRule(payload),timeZone:this.zone(),maxRuns:payload.maxRuns,executionLimits:structuredClone(p.suggestedLimits),attempts:0,createdAt:iso(at),expiresAt:iso(at+30*86400000),nextRunAt:iso(nextOccurrence(at,payload)),state:'ACTIVE',reason:'',occurrence:null,history:[]};
  this.quotes.set(q.quoteId,{record:q,quoteExpiresAt:at+5*60000});
  return {...structuredClone(q),name:p.name,provider:p.provider,allowedChanges:p.allowedChanges,quoteExpiresAt:iso(at+5*60000)};
 }
 create(payload){return this.serial(async()=>{
  await this.r.init();this.ready();if(payload.confirmed!==true)throw fail('예약 시각에 AI 작업을 자동 실행할 범위를 직접 확인해 주세요.');
  const previous=this.list().find(s=>s.quoteId===payload.quoteId);if(previous)return structuredClone(previous);
  const q=this.quotes.get(payload.quoteId);if(!q||q.quoteExpiresAt<=this.clock()||Date.parse(q.record.nextRunAt)<=this.clock()||this.list().length>=20)throw fail('예약 내용을 새로 준비해 주세요.');
  await this.check(q.record);this.ready();const s=structuredClone(q.record);s.consent={version:1,at:iso(this.clock())};this.r.data.schedules=[...this.list(),s];await this.r.persist();this.r.broadcast();this.arm();return structuredClone(s);
 });}
 pause({scheduleId,revision}){return this.serial(async()=>{
  await this.r.init();this.ready();const s=this.get(scheduleId);if(s.revision!==revision||s.state==='FINISHED')throw fail('최신 예약 상태를 다시 확인해 주세요.');
  s.state='PAUSED';s.reason='PAUSED_BY_USER';s.revision++;await this.r.persist();this.r.broadcast();return structuredClone(s);
 });}
 resume({scheduleId,revision,confirmed}){return this.serial(async()=>{
  await this.r.init();await this.r.refreshRecovered?.();this.ready();const s=this.get(scheduleId);if(confirmed!==true||s.revision!==revision||!['PAUSED','ATTENTION'].includes(s.state)||s.attempts>=s.maxRuns)throw fail('최신 예약과 남은 실행 횟수를 확인해 주세요.');
  if(s.occurrence&&!terminal.has(s.occurrence.status))throw fail('이전 실행 기록을 먼저 확인해 주세요.');
  const prior=s.occurrence?.planId&&(this.r.data.plans||[]).find(p=>p.id===s.occurrence.planId);
  if(s.occurrence?.planId&&!this.boundPlan(prior,s,s.occurrence))throw fail('예약 실행 연결이 달라졌어요.');
  if(prior&&['RUNNING','STOPPING','DRAFT'].includes(prior.state))throw fail('이전 작업을 먼저 끝내 주세요.');
  await this.check(s);this.ready();s.state='ACTIVE';s.reason='';s.nextRunAt=iso(nextOccurrence(this.clock(),s));s.revision++;await this.r.persist();this.r.broadcast();this.arm();return structuredClone(s);
 });}
 restore(){
  const at=this.clock();for(const s of this.list()){
   if(s.occurrence&&!terminal.has(s.occurrence.status)){s.occurrence.status='INTERRUPTED';s.occurrence.reason='RESTART_REVIEW';s.state='ATTENTION';s.reason='RESTART_REVIEW';s.revision++;}
   else if(s.state==='ACTIVE'&&(s.timeZone!==this.zone()||Date.parse(s.expiresAt)<=at)){s.state='ATTENTION';s.reason='EXPIRED_OR_ZONE_CHANGED';s.revision++;}
   else if(s.state==='ACTIVE'&&Date.parse(s.nextRunAt)<=at){s.nextRunAt=iso(nextOccurrence(at,s));s.reason='MISSED_SLOT_SKIPPED';s.revision++;}
  }
 }
 attach(p,context){
  const s=this.get(context.scheduleId),o=s.occurrence;
  if(s.state!=='ACTIVE'||!o||o.id!==context.occurrenceId||o.status!=='RESERVED'||o.planId||p.projectId!==s.projectId||p.workflow?.grantId!==s.grantId)throw fail('예약 실행 연결이 달라졌어요.');
  // Included in the existing approval hash and persisted with the approved plan.
  p.workflow.schedule={scheduleId:s.id,occurrenceId:o.id,grantId:s.grantId,stamp:s.stamp,sourcePlanId:s.sourcePlanId,executionLimits:structuredClone(s.executionLimits),consent:structuredClone(s.consent)};o.planId=p.id;
 }
 boundPlan(p,s,o){const c=p?.workflow?.schedule;return Boolean(c&&c.scheduleId===s.id&&c.occurrenceId===o.id&&p.id===o.planId&&p.projectId===s.projectId&&s.grantId===p.workflow.grantId&&s.grantId===c.grantId&&s.stamp===c.stamp&&s.sourcePlanId===c.sourcePlanId&&JSON.stringify(s.executionLimits)===JSON.stringify(c.executionLimits)&&JSON.stringify(p.executionLimits)===JSON.stringify(s.executionLimits)&&JSON.stringify(s.consent)===JSON.stringify(c.consent)&&p.permission===s.permission);}
 assertPlan(p){
  const c=p.workflow?.schedule;if(!c)return;const s=this.get(c.scheduleId),o=s.occurrence;
  if(!o||!this.boundPlan(p,s,o)||!['RESERVED','RUNNING'].includes(o.status)||!['ACTIVE','PAUSED'].includes(s.state))throw fail('예약 실행 범위가 달라졌어요. 작업 기록을 확인해 주세요.');
 }
 assertDispatch(session){const p=(this.r.data.plans||[]).find(p=>p.id===session.planId);if(p?.workflow?.schedule){if((this.r.data.sessions||[]).some(s=>s.previousProcessAlive))throw fail('이전 AI 작업의 종료를 먼저 확인해 주세요.');this.r.batches?.assertIdleRoots?.([p.basePath,session.cwd].filter(Boolean),p.id);this.assertPlan(p);this.r.composition.workflowGrant(p.projectId,p.preferred,p.workflow.grantId);}}
 async settle(s){
  const o=s.occurrence;if(!o||terminal.has(o.status))return false;
  const p=(this.r.data.plans||[]).find(p=>p.id===o.planId);
  if(!this.boundPlan(p,s,o)){o.status='NEEDS_REVIEW';o.reason='BINDING_REVIEW';s.state='ATTENTION';s.reason='BINDING_REVIEW';s.revision++;return true;}
  if(p&&['RUNNING','STOPPING'].includes(p.state))return false;
  if(p&&(this.r.composition.verifier?.operations?.size||Object.values(p.checks?.tasks||{}).some(t=>t.phase&&t.phase!=='IDLE')))return false;
  if(p?.state==='COMPLETED'&&this.r.composition.approvalCurrent(p)&&this.verifiedResult(p)){o.status='VERIFIED';o.reason='';if(s.attempts>=s.maxRuns){s.state='FINISHED';s.reason='RUN_LIMIT_REACHED';}}
  else {o.status=p?.state==='COMPLETED'?'NEEDS_REVIEW':'FAILED';o.reason='RESULT_REVIEW';s.state='ATTENTION';s.reason='RESULT_REVIEW';}
  s.revision++;return true;
 }
 tick(){return this.serial(async()=>{
  if(this.r.closed||this.r.storageError||this.stopped)return;
  let changed=false;for(const s of this.list()){
   if(await this.settle(s))changed=true;
   if(s.state!=='ACTIVE'||s.occurrence&&!terminal.has(s.occurrence.status))continue;
   const at=this.clock();if(s.attempts>=s.maxRuns){s.state='FINISHED';s.reason='RUN_LIMIT_REACHED';s.revision++;changed=true;continue;}
   if(s.timeZone!==this.zone()||Date.parse(s.expiresAt)<=at){s.state='ATTENTION';s.reason='EXPIRED_OR_ZONE_CHANGED';s.revision++;changed=true;continue;}
   const due=Date.parse(s.nextRunAt);if(due>at)continue;
   if(at-due>5*60000||this.r.active.size|| (this.r.data.plans||[]).some(p=>p.projectId===s.projectId&&['RUNNING','STOPPING'].includes(p.state))){s.nextRunAt=iso(nextOccurrence(at,s));s.reason='MISSED_OR_BUSY_SLOT_SKIPPED';s.revision++;changed=true;continue;}
   try{
    if((this.r.data.plans||[]).length>=190)throw fail('작업 기록 보관 한도에 가까워 예약을 멈췄어요. 기존 기록은 보존돼요.');
    const p=await this.check(s);this.ready();
    if(s.occurrence)s.history.push(structuredClone(s.occurrence));
    s.occurrence={id:randomUUID(),scheduledAt:s.nextRunAt,status:'RESERVED',planId:null,reason:''};s.attempts++;s.revision++;s.nextRunAt=iso(nextOccurrence(at,s));s.reason='';
    await this.r.persist();this.ready();
    const result=await this.r.composition.start({projectId:s.projectId,text:p.text,preferred:p.provider,executionMode:p.executionMode,worktreePath:p.worktreePath,consent:true,permission:s.permission,permissionConfirmed:s.permission==='PROJECT_AUTO',allowedChanges:p.allowedChanges,executionLimits:s.executionLimits,repeatWorkflowId:s.workflowId,repeatStamp:s.stamp,uiStartId:'schedule-'+s.occurrence.id,scheduleContext:{scheduleId:s.id,occurrenceId:s.occurrence.id}});
    if(result.state!=='RUNNING')throw fail('실행 전에 추가 확인이 필요해요.');s.occurrence.status='RUNNING';changed=true;
   }catch(error){s.state='ATTENTION';s.reason='INPUT_OR_EXECUTION_REVIEW';s.revision++;if(s.occurrence&&!terminal.has(s.occurrence.status)){s.occurrence.status='FAILED';s.occurrence.reason='INPUT_OR_EXECUTION_REVIEW';}changed=true;if(this.r.closed||this.r.storageError)break;}
  }
  if(changed&&!this.r.closed&&!this.r.storageError){await this.r.persist();this.r.broadcast();}
 });}
 arm(){if(!this.timers||this.stopped||this.timer||this.r.closed||!this.list().some(s=>s.state==='ACTIVE'||s.occurrence&&!terminal.has(s.occurrence.status)))return;this.timer=setTimeout(()=>{this.timer=null;this.tick().catch(()=>{}).finally(()=>this.arm());},30000);this.timer.unref?.();}
 resumeService(){if(this.r.closed||this.r.storageError)return;this.stopped=false;this.arm();}
 async halt(){this.stopped=true;clearTimeout(this.timer);this.timer=null;await this.pending;}
}
module.exports={LocalSchedules,nextOccurrence,validateRule};
