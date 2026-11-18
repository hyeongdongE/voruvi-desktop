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
  return [...byRoot.values(),...direct.map(session=>({kind:'session',id:session.id,session}))];
 }
 function executions(data,plan){const rows=[],seen=new Set();for(const task of plan.tasks||[])for(const run of [...(task.attempts||[]),{sessionId:task.sessionId,runId:task.runId,result:task.result}]){const session=(data.sessions||[]).find(s=>s.id===run.sessionId&&s.projectId===plan.projectId&&s.planId===plan.id&&s.planTaskId===task.id);if(!session||!run.runId)continue;const key=task.id+'/'+session.id+'/'+run.runId;if(seen.has(key)||session.runId!==run.runId&&!session.messages?.some(m=>m.runId===run.runId)&&!session.usageRuns?.some(r=>r.runId===run.runId))continue;seen.add(key);rows.push({task,session,runId:run.runId,result:run.result,historical:run.runId!==task.runId||run.sessionId!==task.sessionId});}return rows;}
 function belongs(plan,session){if(plan.projectId!==session.projectId||plan.id!==session.planId)return false;const task=plan.tasks?.find(t=>t.id===session.planTaskId);if(!task)return false;if(task.sessionId===session.id||task.attempts?.some(a=>a.sessionId===session.id))return true;return !!plan.checks?.calls?.some(call=>call.kind==='review'&&call.sessionId===session.id&&call.taskId===task.id&&call.provider===session.provider&&(!session.reviewCallId||session.reviewCallId===call.id)&&plan.checks.contract?.criteria?.some(c=>c.kind==='review'&&c.taskId===task.id&&c.provider===session.provider&&(!session.reviewCriterionId||c.id===session.reviewCriterionId)));}
 const api=Object.freeze({lineage,groups,executions,belongs});if(typeof module==='object'&&module.exports)module.exports=api;else root.SupervisorConversations=api;
})(globalThis);
