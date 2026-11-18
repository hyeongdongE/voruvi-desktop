const finalReport=require('./renderer/local-final-report.js');
// Coordination is plan data, never execution authority. No Provider dispatch or filesystem operations.
const {randomUUID,createHash}=require('node:crypto');
const active=new Set(['STARTING','RUNNING','WAITING_APPROVAL']);
const digest=result=>createHash('sha256').update(JSON.stringify(result)).digest('hex');
const fail=message=>{throw Object.assign(new Error(message),{code:'TEAM_UNAVAILABLE'});};
const text=(v,max)=>{if(typeof v!=='string'||!v.trim()||v.length>max)fail('질문이나 답변의 길이를 확인해 주세요.');return v.trim();};
class LocalTeamCoordination{
 constructor(composition){this.c=composition;this.r=composition.r;}
 data(p){return p.collaboration||(p.collaboration={version:1,questions:[]});}
 current(s,run){const p=this.c.plan(s.planId),t=p.tasks.find(t=>t.id===s.planTaskId&&t.sessionId===s.id&&t.runId===run.runId);
  if(this.r.closed||this.r.storageError||this.r.active.get(s.id)!==run||run.stopRequested||run.finalReceived||s.runId!==run.runId||!active.has(s.state)||!t||p.state!=='RUNNING'||p.projectId!==s.projectId||p.version!==s.planVersion)fail('현재 실행에 연결된 팀 작업이 아니에요.');
  const scope=this.c.permissionFor(p).permissionScope;if(s.permission?.ended||s.permission?.approvalHash!==scope.approvalHash||s.permission?.version!==scope.version||s.permission?.planId!==p.id)fail('팀 작업의 기존 실행 허용을 확인할 수 없어요.');return {p,t};
 }
 bound(p,t){const s=this.r.data.sessions.find(s=>s.id===t.sessionId&&s.projectId===p.projectId);return !!(s&&t.runId&&s.runId===t.runId&&s.planId===p.id&&s.planTaskId===t.id);}
 live(p,t){return this.bound(p,t)&&active.has(this.r.session(t.sessionId).state)&&this.r.active.get(t.sessionId)?.runId===t.runId&&!this.r.active.get(t.sessionId)?.stopRequested;}
 record(p,t){const r=t.result;if(!this.bound(p,t)||t.status!=='COMPLETED'||r?.sessionId!==t.sessionId||r.runId!==t.runId)return null;return {taskId:t.id,sessionId:t.sessionId,runId:t.runId,resultHash:digest(r),summary:String(r.summary||'').slice(0,3000),files:Array.isArray(r.files)?r.files.filter(f=>typeof f==='string').slice(0,20):[],sourceProvenance:r.sourceProvenance||'UNKNOWN',verification:p.checks?.tasks?.[t.id]?.status||'NOT_RUN'};}
 reconcile(p,{restore=false}={}){let changed=false;for(const q of p.collaboration?.questions||[]){const from=p.tasks.find(t=>t.id===q.fromTaskId),to=p.tasks.find(t=>t.id===q.toTaskId);let status;
  if(!from||!to||q.status==='CONTEXT_PROVIDED'&&!from.dependsOn.includes(to.id)||q.planVersion!==p.version||q.approvalHash!==p.approval?.hash||!this.bound(p,from)||!this.bound(p,to)||from.runId!==q.fromRunId||to.runId!==q.toRunId)status='STALE';
  else if(q.status==='QUEUED'){if(restore||p.state!=='RUNNING'||!this.live(p,from)||!this.live(p,to))status='CLOSED';else if(Date.parse(q.expiresAt)<=Date.now())status='EXPIRED';}
  if(status&&status!==q.status){q.status=status;q.closedAt=new Date().toISOString();changed=true;}
 }return changed;}
 handoff(p,t,s){const sources=this.c.dependencies(p,t).map(id=>p.tasks.find(x=>x.id===id)).map(source=>source&&this.record(p,source)).filter(Boolean).map(({taskId,sessionId,runId,resultHash,verification})=>({taskId,sessionId,runId,resultHash,verification,...(finalReport.reporter(p,t)?{reportContentHash:finalReport.contentHash(p.tasks.find(x=>x.id===taskId).result)}:{})}));return {runId:s.runId,sourceTaskIds:this.c.dependencies(p,t),sources,sentAt:s.startedAt};}
 handle(s,run,input){const {p,t}=this.current(s,run);if(!input||typeof input!=='object'||Array.isArray(input)||Object.keys(input).some(k=>!['op','to','message','questionId'].includes(k)))fail('지원하지 않는 팀 요청이에요.');
  const fields={context:['op'],inbox:['op'],ask:['op','to','message'],reply:['op','questionId','message']}[input.op];if(!fields||Object.keys(input).some(k=>!fields.includes(k)))fail('팀 도구의 요청 형식을 확인해 주세요.');const dirty=this.reconcile(p);
  try{
  if((run.teamCalls||0)>=64)fail('현재 실행의 팀 도구 확인 한도에 도달했어요. 반복 확인 없이 맡은 작업을 진행해 주세요.');run.teamCalls=(run.teamCalls||0)+1;
  const authority='PEER_DATA_NOT_AUTHORIZATION',wrap=value=>({...value,authority});
  if(input.op==='context')return wrap({self:t.id,participants:p.tasks.slice(0,12).map(x=>({taskId:x.id,role:x.role,scope:String(x.scope||'').slice(0,300),status:x.status,canAsk:x.id!==t.id&&(this.live(p,x)||t.dependsOn.includes(x.id)&&!!this.record(p,x))})),dependencies:t.dependsOn.map(id=>p.tasks.find(x=>x.id===id)).map(x=>x&&this.record(p,x)).filter(Boolean)});
  const questions=this.data(p).questions;
  if(input.op==='inbox')return wrap({questions:questions.filter(q=>q.toTaskId===t.id&&q.toRunId===run.runId&&q.status==='QUEUED').map(q=>({...q})),answers:questions.filter(q=>q.fromTaskId===t.id&&q.fromRunId===run.runId&&q.status==='ANSWERED').map(q=>({...q}))});
  if(input.op==='reply'){const id=text(input.questionId,100),message=text(input.message,4000),q=questions.find(q=>q.id===id&&q.toTaskId===t.id&&q.toRunId===run.runId);if(!q)fail('현재 팀원에게 전달된 질문이 아니에요.');if(q.status==='ANSWERED'&&q.answer===message)return wrap({id:q.id,status:q.status});if(q.status!=='QUEUED')fail('이미 처리되었거나 만료된 질문이에요.');q.status='ANSWERED';q.answer=message;q.answeredAt=new Date().toISOString();return wrap({id:q.id,status:q.status});}
  const targetId=text(input.to,100),message=text(input.message,2000),target=p.tasks.find(x=>x.id===targetId);if(!target||target===t)fail('같은 작업의 다른 팀원 한 명을 선택해 주세요.');
  const existing=questions.find(q=>q.fromTaskId===t.id&&q.fromRunId===run.runId&&q.toTaskId===target.id&&q.toRunId===target.runId&&q.question===message&&['QUEUED','ANSWERED','CONTEXT_PROVIDED'].includes(q.status));
  if(existing){if(existing.status==='CONTEXT_PROVIDED'){if(!t.dependsOn.includes(target.id))fail('현재 과제의 선행 결과가 아니에요.');const record=this.record(p,target);if(!record||record.resultHash!==existing.resultHash)fail('기록된 선행 결과가 바뀌었어요.');return wrap({id:existing.id,status:'RECORDED_CONTEXT',source:'HOST_RECORDED_RESULT',record});}return wrap({id:existing.id,status:existing.status,...(existing.status==='ANSWERED'?{answer:existing.answer}:{})});}
  const record=t.dependsOn.includes(target.id)?this.record(p,target):null;if(!record&&!this.live(p,target))fail('지금 질문을 받을 수 있는 실행이나 연결된 선행 완료 기록이 없어요.');
  if(questions.length>=12||questions.filter(q=>q.fromTaskId===t.id&&q.status==='QUEUED').length>=2)fail('팀 질문 한도에 도달했어요. 기존 답변을 확인하고 필요한 사항만 남겨 주세요.');
  const reaches=(id,seen=new Set())=>{if(id===t.id)return true;if(seen.has(id))return false;seen.add(id);return questions.filter(q=>q.fromTaskId===id&&q.status==='QUEUED').some(q=>reaches(q.toTaskId,seen));};if(!record&&reaches(target.id))fail('팀원끼리 서로 답변을 기다리는 순환 질문은 보내지 않아요.');
  const at=Date.now(),q={id:'question_'+randomUUID(),planVersion:p.version,approvalHash:p.approval.hash,fromTaskId:t.id,fromSessionId:s.id,fromRunId:run.runId,toTaskId:target.id,toSessionId:target.sessionId,toRunId:target.runId,question:message,status:record?'CONTEXT_PROVIDED':'QUEUED',createdAt:new Date(at).toISOString(),expiresAt:new Date(at+300000).toISOString(),...(record?{resultHash:record.resultHash}:{})};questions.push(q);
  return wrap(record?{id:q.id,status:'RECORDED_CONTEXT',source:'HOST_RECORDED_RESULT',record}:{id:q.id,status:'QUEUED',note:'상대가 같은 실행에서 수신함을 확인할 때 전달돼요. 새 AI 실행은 시작하지 않아요.'});
  }catch(error){if(error.code==='TEAM_UNAVAILABLE')error.teamDirty=dirty;throw error;}
 }
}
module.exports={LocalTeamCoordination};
