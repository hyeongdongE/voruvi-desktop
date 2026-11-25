(function(root){
 'use strict';
 // Read-only conversation projection. These links never grant execution rights.
 function lineage(plans,plan){
  if(!plan||plan.pendingConversationStart||plan.conversationQuarantined)return [];const result=[],seen=new Set(),project=plan.projectId,rootId=plan.conversation?.rootPlanId||plan.id;let current=plan;
  const byId=new Map(),children=new Map();for(const p of plans){if(p.projectId!==project||p.pendingConversationStart||p.conversationQuarantined)continue;if(!byId.has(p.id))byId.set(p.id,p);if(p.conversation?.rootPlanId===rootId&&typeof p.conversation.previousPlanId==='string')children.set(p.conversation.previousPlanId,(children.get(p.conversation.previousPlanId)||0)+1);}
  while(current){
   if(current.projectId!==project||seen.has(current.id))return [];seen.add(current.id);result.unshift(current);
   const link=current.conversation;
   if(!link||link.previousPlanId===null)return current.id===rootId&&(!link||link.rootPlanId===rootId)?result:[];
   if(link.rootPlanId!==rootId||typeof link.previousPlanId!=='string'||children.get(link.previousPlanId)>1)return [];
   current=byId.get(link.previousPlanId);
  }
  return [];
 }
 function groups(data,projectId){
  const plans=(data.plans||[]).filter(p=>p.projectId===projectId&&!p.pendingConversationStart&&!p.conversationQuarantined),sessions=(data.sessions||[]).filter(s=>s.projectId===projectId),byRoot=new Map();
  for(const p of plans){const chain=lineage(plans,p),first=chain[0]||p,key=first.id,old=byRoot.get(key);if(!old||chain.length>old.plans.length)byRoot.set(key,{kind:'plan',id:key,root:first,plan:p,plans:chain.length?chain:[p]});}
  const direct=sessions.filter(s=>!plans.some(p=>belongs(p,s)));
  const claimed=new Set(),childrenByPlan=new Map(),childrenBySession=new Map();
  for(const session of direct){
   const link=session.handoff;
   if(!link||Boolean(link.sessionId)===Boolean(link.planId)||!['codex','claude'].includes(session.provider))continue;
   const links=link.sessionId?childrenBySession:childrenByPlan,id=link.sessionId||link.planId;
   if(!links.has(id))links.set(id,[]);
   links.get(id).push(session);
  }
  const follow=(reference,provider,cwd)=>{const result=[],seen=new Set(reference.sessionId?[reference.sessionId]:[]);for(;;){
   const children=reference.sessionId?childrenBySession.get(reference.sessionId):childrenByPlan.get(reference.planId);
   const matches=(children||[]).filter(s=>s.provider!==provider&&sameFolder(cwd,s.cwd));
   if(matches.length!==1)break;
   const next=matches[0];if(seen.has(next.id)||claimed.has(next.id))return [];
   seen.add(next.id);result.push(next);reference={sessionId:next.id};provider=next.provider;
  }for(const session of result)claimed.add(session.id);return result;};
  for(const group of byRoot.values()){const chain=follow({planId:group.plan.id},group.plan.preferred,planFolder(group));if(chain.length)group.handoffSessions=chain;}
  const rows=[];
  for(const session of [...direct.filter(s=>!s.handoff),...direct.filter(s=>s.handoff)]){
   if(claimed.has(session.id))continue;
   claimed.add(session.id);const chain=follow({sessionId:session.id},session.provider,session.cwd);
   rows.push({kind:'session',id:session.id,session:chain.at(-1)||session,...(chain.length?{handoffSessions:[session,...chain]}:{})});
  }
  return [...byRoot.values(),...rows];
 }
 function sameFolder(a,b){if(typeof a!=='string'||typeof b!=='string'||!a||!b)return false;const normalize=value=>/^(?:[a-z]:|\\\\)/i.test(value)?value.replace(/\\/g,'/').toLowerCase():value;return normalize(a)===normalize(b);}
 function planFolder(group){
  const paths=group.plans.flatMap(p=>[...Object.values(p.bindings||{}),...(p.continuationWorkspace?[p.continuationWorkspace]:[])]);
  return paths.length&&paths.every(p=>sameFolder(p,paths[0]))?paths[0]:paths.length?null:group.plan.basePath;
 }
 const stopped=new Set(['COMPLETED','FAILED','INTERRUPTED','RECOVERABLE','STOPPED','CANCELLED']);
 function handoffSource(data,projectId,{sessionId,planId},freshness=data.sourceFreshness){
  const group=groups(data,projectId).find(g=>sessionId?g.session?.id===sessionId||g.handoffSessions?.at(-1)?.id===sessionId:g.plan?.id===planId&&!g.handoffSessions);
  const source=sessionId?(group?.handoffSessions?.at(-1)||group?.session):group?.plan;
  if(!source||!stopped.has(source.state)||source.previousProcessAlive||sessionId&&source.planId)return null;
  if(planId&&!source.checks?.stopped&&Object.values(source.checks?.tasks||{}).some(r=>r.force||['VERIFYING','REVIEWING','REWORKING'].includes(r.phase)))return null;
  const cwd=sessionId?source.cwd:planFolder(group),provider=sessionId?source.provider:source.preferred;
  if(!cwd||!['codex','claude'].includes(provider))return null;
  const checks=Object.values(source.checks?.tasks||{}).map(r=>[r.status,r.current?.id]);
  const proof=source.checks?.status==='PASS'?freshness?.phase==='READY'?'CHECKED':'UNCERTAIN':null;
  const stamp=JSON.stringify([source.id,source.state,source.runId,source.updatedAt,source.endedAt,source.version,source.checks?.status,checks,cwd,proof]);
  return {source,cwd,provider,stamp};
 }
 function executions(data,plan){const rows=[],seen=new Set();for(const task of plan.tasks||[])for(const run of [...(task.attempts||[]),{sessionId:task.sessionId,runId:task.runId,result:task.result}]){const session=(data.sessions||[]).find(s=>s.id===run.sessionId&&s.projectId===plan.projectId&&s.planId===plan.id&&s.planTaskId===task.id);if(!session||!run.runId)continue;const key=task.id+'/'+session.id+'/'+run.runId;if(seen.has(key)||session.runId!==run.runId&&!session.messages?.some(m=>m.runId===run.runId)&&!session.usageRuns?.some(r=>r.runId===run.runId))continue;seen.add(key);rows.push({task,session,runId:run.runId,result:run.result,historical:run.runId!==task.runId||run.sessionId!==task.sessionId});}return rows;}
 function belongs(plan,session){if(plan.projectId!==session.projectId||plan.id!==session.planId)return false;const task=plan.tasks?.find(t=>t.id===session.planTaskId);if(!task)return false;if(task.sessionId===session.id||task.attempts?.some(a=>a.sessionId===session.id))return true;return !!plan.checks?.calls?.some(call=>call.kind==='review'&&call.sessionId===session.id&&call.taskId===task.id&&call.provider===session.provider&&(!session.reviewCallId||session.reviewCallId===call.id)&&plan.checks.contract?.criteria?.some(c=>c.kind==='review'&&c.taskId===task.id&&c.provider===session.provider&&(!session.reviewCriterionId||c.id===session.reviewCriterionId)));}
 const api=Object.freeze({lineage,groups,executions,belongs,handoffSource});if(typeof module==='object'&&module.exports)module.exports=api;else root.SupervisorConversations=api;
})(globalThis);
