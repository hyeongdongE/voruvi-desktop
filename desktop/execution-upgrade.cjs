// Update control only. Never cancels work or changes a saved grant.
const fail=(code='EXECUTION_UPGRADE_DEFERRED')=>Object.assign(Error('진행 중인 작업을 유지하고 있어요. 작업이 끝난 뒤 다시 확인해 주세요.'),{code,status:409});
class IdleHandover{
 constructor({runtime,instance,operations,clients=()=>0,stop}){Object.assign(this,{runtime,instance,operations,clients,stop});this.admitting=true;}
 inspect(){
  const r=this.runtime(),reasons=[];if(!r?.data||!r.composition||!Array.isArray(r.data.sessions)||!Array.isArray(r.data.plans))return {state:'DEFERRED',reasons:['NOT_READY'],instance:this.instance(),revision:null};
  if(r.storageError||r.closed)reasons.push('RUNTIME_UNAVAILABLE');
  if(this.clients())reasons.push('CLIENT_ATTACHED');
  if(this.operations())reasons.push('REQUEST_IN_FLIGHT');
  if(r.active.size||r.data.sessions.some(s=>s.previousProcessAlive||['STARTING','RUNNING','WAITING_APPROVAL','INTERRUPTING'].includes(s.state)))reasons.push('SESSION');
  if(r.composition.starting.size||r.composition.scheduled||r.data.plans.some(p=>p.pendingConversationStart||['RUNNING','STOPPING','PLANNING','VERIFYING'].includes(p.state)))reasons.push('PLAN');
  if(r.composition.verifier.operations.size||r.composition.verifier.scheduled||r.data.plans.some(p=>Object.values(p.checks?.tasks||{}).some(c=>c.phase&&c.phase!=='IDLE'||c.force)))reasons.push('CHECK');
  if((r.data.schedules||[]).some(s=>s.state==='ACTIVE'||s.occurrence&&!['VERIFIED','FAILED','NEEDS_REVIEW','INTERRUPTED'].includes(s.occurrence.status)))reasons.push('SCHEDULE');
  if(r.followups.controllers.size||r.followups.scheduled||(r.data.followups||[]).some(w=>!['PAUSED','STOPPED','ATTENTION','REVIEW_READY'].includes(w.state)))reasons.push('FOLLOWUP');
  if(r.batches.scheduled||(r.data.batches||[]).some(b=>!['COMPLETED','STOPPED','FAILED','ATTENTION'].includes(b.state)))reasons.push('BATCH');
  const liveQuote=(m,used=[])=>m&&[...m.entries()].some(([id,q])=>{if(used.some(v=>v.quoteId===id))return false;const at=Number(q.quoteExpiresAt??q.expiresAt);return !Number.isFinite(at)||at>Date.now();});if(liveQuote(r.followups.quotes,r.data.followups)||liveQuote(r.batches.quotes,r.data.batches)||liveQuote(r.schedules.quotes)||liveQuote(r.schedules.selections))reasons.push('PREPARATION');
  if(r.workspaceEdits?.size)reasons.push('EDITOR');
  if(r.removing.size)reasons.push('WORKTREE');
  return {state:reasons.length?'DEFERRED':'IDLE',reasons,instance:this.instance(),revision:r.revision};
 }
 async stopIdle(payload){
  if(!payload||Object.keys(payload).sort().join()!=='expectedInstance,expectedRevision'||payload.expectedInstance!==this.instance()||!Number.isSafeInteger(payload.expectedRevision)||payload.expectedRevision<0)throw fail('EXECUTION_UPGRADE_STALE');
  if(!this.admitting)throw fail();const before=this.inspect();if(before.state!=='IDLE'||before.revision!==payload.expectedRevision)throw fail();
  const r=this.runtime();this.admitting=false;r.upgradeQuiescing=true;
  try{
   await Promise.all([r.idle(),r.composition.idle(),r.batches.idle(),r.followups.idle(),r.schedules.pending,r.composition.verifier.drain()]);await r.idle();
   const after=this.inspect();if(after.state!=='IDLE'||after.revision!==payload.expectedRevision)throw fail();
  }catch(e){r.upgradeQuiescing=false;this.admitting=true;throw e;}
  // The host callback drains idle timers and stops its engine, never runtime.shutdown().
  await this.stop();return {stopped:true,instance:this.instance(),revision:payload.expectedRevision};
 }
}
module.exports={IdleHandover};
