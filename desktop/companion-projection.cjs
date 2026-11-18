// Preparation only: read-only, explicitly scoped metadata for a future companion adapter.
// No listener, pairing, authentication, IPC action, file access or remote execution is enabled here.
const conversations=require('./renderer/local-conversations.js');
const states=new Set(['CREATED','STARTING','RUNNING','WAITING','WAITING_APPROVAL','INTERRUPTING','INTERRUPTED','COMPLETED','FAILED','RECOVERABLE','BLOCKED','PAUSED','STOPPED','CANCELLED']);
const checks=new Set(['PASS','FAIL','BLOCKED','STALE','PARTIAL','INCONCLUSIVE','NOT_RUN']);
const execution=value=>states.has(value)?value:'UNKNOWN';
const text=value=>Array.from(String(value??'').replace(/[\u0000-\u001f\u007f]/g,' ')).slice(0,160).join('');
const attention=s=>!!s&&(s.previousProcessAlive===true||s.state==='WAITING_APPROVAL'&&!!s.runId&&!!s.approval?.requestId&&s.approval.runId===s.runId||['FAILED','RECOVERABLE'].includes(s.state));
function projectCompanion(snapshot,{projectIds=[]}={}){
 if(!Array.isArray(projectIds)||projectIds.length>10||projectIds.some(id=>typeof id!=='string'||!id||id.length>128))throw Error('Choose up to ten explicit project IDs');
 const selected=new Set(projectIds),projects=(snapshot.projects||[]).filter(p=>selected.has(p.id));if(projects.length!==selected.size)throw Error('Unknown project scope');
 const sessions=snapshot.sessions||[],items=[];
 for(const project of projects)for(const group of conversations.groups(snapshot,project.id)){
  if(group.kind==='session'){
   const s=group.session;if(s.planId&&!s.previousProcessAlive)continue;
   items.push({id:text(s.id),projectId:project.id,title:'개인 대화 '+(items.length+1),execution:execution(s.state),recordedVerification:'NOT_RUN',currentVerification:'NOT_CHECKED',needsAttention:attention(s),team:[]});continue;
  }
  const p=group.plan,rows=(p.tasks||[]).map(t=>({task:t,session:sessions.find(s=>s.projectId===p.projectId&&s.planId===p.id&&s.planTaskId===t.id&&s.id===t.sessionId&&!!t.runId&&s.runId===t.runId)}));
  const reviewers=rows.flatMap(({task:t})=>{
   const id=p.checks?.tasks?.[t.id]?.reviewSessionId,s=sessions.find(s=>s.id===id&&s.projectId===p.projectId&&s.planId===p.id&&s.planTaskId===t.id);
   return s&&s.runId&&p.checks?.calls?.some(c=>c.kind==='review'&&c.taskId===t.id&&c.sessionId===s.id&&c.runId===s.runId&&c.provider===s.provider)?[s]:[];
  });
  const bound=rows.length>0&&rows.every(r=>r.session),consistent=bound&&(p.state!=='COMPLETED'||rows.every(r=>r.session.state==='COMPLETED'));
  items.push({id:text(group.id),projectId:project.id,title:'AI 팀 작업 '+(items.length+1),execution:consistent?execution(p.state):'UNKNOWN',recordedVerification:checks.has(p.checks?.status)?p.checks.status:'NOT_RUN',currentVerification:'NOT_CHECKED',needsAttention:rows.some(r=>attention(r.session))||reviewers.some(attention),team:rows.slice(0,20).map(({task:t,session:s})=>({taskId:text(t.id),agentId:text(t.agentId),role:text(t.role||'AI 팀원'),execution:s?execution(s.state):'UNKNOWN'}))});
 }
 items.sort((a,b)=>Number(b.needsAttention)-Number(a.needsAttention));
 return {schema:'voruvi-companion-metadata-v1',status:'PREPARATION_ONLY',transport:'NOT_CONNECTED',readOnly:true,actions:[],projects:projects.map(p=>({id:p.id,name:text(p.name||'내 프로젝트')})),items:items.slice(0,20),remaining:Math.max(0,items.length-20)};
}
module.exports={projectCompanion};
