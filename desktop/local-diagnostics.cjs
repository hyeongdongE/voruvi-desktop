// Content-free diagnostics only. No prompts, execution policy, token estimates,
// files, or billing calculations. Persisted by the existing Runtime ledger.
const {createHash,randomUUID}=require('node:crypto'),path=require('node:path');
const UNKNOWN='UNKNOWN',LIMIT=128;
const hash=value=>createHash('sha256').update(typeof value==='string'?value:JSON.stringify(value)).digest('hex');
const digest=v=>typeof v==='string'&&/^[a-f0-9]{64}$/.test(v)?v:UNKNOWN;
const count=v=>Number.isSafeInteger(v)&&v>=0?v:UNKNOWN;
const purpose=v=>['INITIAL','REWORK','REVIEW','HANDOFF','PREVIEW','DIRECT'].includes(String(v).toUpperCase())?String(v).toUpperCase():UNKNOWN;
function payload(value){if(value===undefined||value===null)return {resultHash:UNKNOWN,resultBytes:UNKNOWN};try{const text=typeof value==='string'?value:JSON.stringify(value);return {resultHash:hash(text),resultBytes:Buffer.byteLength(text)};}catch{return {resultHash:UNKNOWN,resultBytes:UNKNOWN};}}
function target(value,cwd=''){if(typeof value!=='string'||!value)return UNKNOWN;const api=/^[a-z]:[\\/]|^\\\\/i.test(cwd)||/^[a-z]:[\\/]/i.test(value)?path.win32:path;if(!cwd&&!api.isAbsolute(value))return hash(['UNRESOLVED_RELATIVE',value]);return hash(api===path.win32?api.resolve(cwd||'.',value).toLowerCase():api.resolve(cwd||'.',value));}
function codex(frame){
 const p=frame?.params||{},i=p.item,header={kind:'diagnostic',providerSessionId:p.threadId,executionId:p.turnId,caller:'PROVIDER_CODEX'};
 if(frame?.method==='model/rerouted')return {...header,eventId:hash(['reroute',p.threadId,p.turnId,p.fromModel,p.toModel,p.reason]),stage:'ROUTING',boundary:'UPDATED',queryId:hash([p.fromModel,p.toModel,p.reason])};
 if(!['item/started','item/completed'].includes(frame?.method)||!i?.id)return null;
 const boundary=frame.method==='item/started'?'STARTED':'COMPLETED',itemIdHash=hash(i.id),eventId=hash(['codex',p.threadId,p.turnId,i.id,boundary]);
 if(i.type==='contextCompaction')return {...header,eventId,itemIdHash,stage:'CONTINUITY',boundary,operation:'COMPACTION'};
 if(!['commandExecution','mcpToolCall','dynamicToolCall'].includes(i.type))return null;
 const actions=Array.isArray(i.commandActions)?i.commandActions.slice(0,16):[],operation=i.type!=='commandExecution'?'MCP':actions.length&&actions.every(a=>a.type==='read')?'READ':actions.length&&actions.every(a=>a.type==='search')?'SEARCH':actions.length&&actions.every(a=>a.type==='listFiles')?'LIST':'COMMAND';
 return {...header,eventId,itemIdHash,stage:'TOOL',boundary,operation,cwdHash:typeof i.cwd==='string'?target(i.cwd):UNKNOWN,
  queryId:hash([i.type,typeof i.cwd==='string'?target(i.cwd):UNKNOWN,i.command||i.tool||UNKNOWN,i.server||UNKNOWN,i.arguments??null]),targetIds:actions.map(a=>target(a.path,i.cwd)).filter(x=>x!==UNKNOWN),
  status:['completed','failed','declined','inProgress'].includes(i.status)?i.status:UNKNOWN,exitCode:Number.isSafeInteger(i.exitCode)?i.exitCode:UNKNOWN,durationMs:count(i.durationMs),
  ...(boundary==='COMPLETED'?payload(i.type==='commandExecution'?i.aggregatedOutput:i.result??i.contentItems):payload()),resultCoverage:'PROVIDER_VISIBLE_PAYLOAD'};
}
function claude(message){
 if(message?.isReplay===true)return [];
 if(!['assistant','user'].includes(message?.type)||!Array.isArray(message.message?.content))return [];
 return message.message.content.flatMap(b=>{
  const start=b.type==='tool_use',end=b.type==='tool_result';if(!start&&!end)return [];const id=start?b.id:b.tool_use_id;if(typeof id!=='string')return [];
  const operation=start?({Read:'READ',Glob:'LIST',Grep:'SEARCH',Bash:'COMMAND'}[b.name]||'MCP'):UNKNOWN;
  return [{kind:'diagnostic',providerSessionId:message.session_id,eventId:hash(['claude',message.session_id,id,start?'STARTED':'COMPLETED']),itemIdHash:hash(id),stage:'TOOL',boundary:start?'STARTED':'COMPLETED',operation,
   caller:message.parent_tool_use_id?'PROVIDER_CLAUDE_SUBAGENT':'PROVIDER_CLAUDE',callerIdHash:message.parent_tool_use_id?hash(message.parent_tool_use_id):UNKNOWN,
   queryId:start?hash([b.name,b.input]):UNKNOWN,targetIds:start&&typeof b.input?.file_path==='string'?[target(b.input.file_path)]:[],
   status:end?(b.is_error?'failed':'completed'):UNKNOWN,...(end?payload(b.content):payload()),resultCoverage:'PROVIDER_VISIBLE_PAYLOAD'}];
 });
}
function knowledge(request,value,phase){return {kind:'diagnostic',eventId:hash(randomUUID()),stage:'KNOWLEDGE',boundary:'COMPLETED',caller:'KNOWLEDGE_GATEWAY',purpose:purpose(phase),operation:'SEARCH',
 queryId:hash([request.projectId,request.query,request.context]),targetIds:(value.items||[]).slice(0,16).map(i=>hash([i.noteId,i.revisionHash])),...payload(value.warm),status:['ON','OFF','UNAVAILABLE'].includes(value.status)?value.status:UNKNOWN,resultCoverage:'SELECTED_WARM',itemCount:count(value.items?.length)};}
function context(hot,warm,phase,query){const contextId=hash(randomUUID()),text=hot+(warm?'\n\n'+warm:'');return {contextId,purpose:purpose(phase),events:[...(query?[query]:[]),{kind:'diagnostic',eventId:hash([contextId,'built']),contextId,stage:'CONTEXT',boundary:'BUILT',caller:'CONTEXT_BUILDER',purpose:purpose(phase),...payload(text),hotBytes:Buffer.byteLength(hot),warmBytes:Buffer.byteLength(warm),chars:text.length}]};}
function delivery(text,envelope){return {kind:'diagnostic',eventId:hash([envelope?.contextId||randomUUID(),'sent']),contextId:envelope?.contextId,stage:'DELIVERY',boundary:'SENT',caller:'SESSION_RUNTIME',resultCoverage:'RUNTIME_TO_WORKER_IPC',purpose:purpose(envelope?.purpose||'DIRECT'),...payload(text),chars:text.length};}
function record(owner,event,scope={},history=[]){
 if(!event||digest(event.eventId)===UNKNOWN||!['TOOL','KNOWLEDGE','CONTEXT','DELIVERY','ROUTING','CONTINUITY'].includes(event.stage)||!['STARTED','COMPLETED','BUILT','SENT','UPDATED'].includes(event.boundary))return false;
 const d=owner.diagnostics||={schemaVersion:1,events:[],truncated:false,omittedEventCount:0};if(d.events.some(e=>e.eventId===event.eventId))return false;
 if(d.events.length>=LIMIT){if(d.truncated)return false;d.truncated=true;d.omittedEventCount=UNKNOWN;return true;}
 const e={eventId:event.eventId,stage:event.stage,boundary:event.boundary,at:new Date().toISOString(),
  caller:['PROVIDER_CODEX','PROVIDER_CLAUDE','PROVIDER_CLAUDE_SUBAGENT','KNOWLEDGE_GATEWAY','CONTEXT_BUILDER','SESSION_RUNTIME'].includes(event.caller)?event.caller:UNKNOWN,
  purpose:purpose(event.purpose)===UNKNOWN?purpose(scope.purpose):purpose(event.purpose),operation:['READ','SEARCH','LIST','COMMAND','MCP','COMPACTION'].includes(event.operation)?event.operation:UNKNOWN,
  resultCoverage:['PROVIDER_VISIBLE_PAYLOAD','SELECTED_WARM','RUNTIME_TO_WORKER_IPC'].includes(event.resultCoverage)?event.resultCoverage:UNKNOWN,
  status:['completed','failed','declined','inProgress','ON','OFF','UNAVAILABLE'].includes(event.status)?event.status:UNKNOWN,
  exitCode:Number.isSafeInteger(event.exitCode)?event.exitCode:UNKNOWN,tokenAttribution:'UNATTRIBUTED',avoidableTokens:UNKNOWN};
 for(const k of ['itemIdHash','queryId','resultHash','contextId','cwdHash','callerIdHash'])e[k]=digest(event[k]);
 for(const k of ['resultBytes','hotBytes','warmBytes','chars','durationMs','itemCount'])e[k]=count(event[k]);
 e.targetIds=Array.isArray(event.targetIds)?event.targetIds.slice(0,16).map(digest).filter(x=>x!==UNKNOWN):[];
 for(const k of ['projectId','planId','taskId','sessionId','attemptId','provider','providerSessionId','executionId'])e[k]=scope[k]||UNKNOWN;
 e.workspaceHash=digest(scope.workspaceHash);e.cwdMatchesWorkspace=e.workspaceHash!==UNKNOWN&&e.cwdHash!==UNKNOWN?e.workspaceHash===e.cwdHash:UNKNOWN;e.purposeSource=e.purpose===UNKNOWN?'UNKNOWN':'DECLARED_WORKFLOW_PHASE';
 // Claude result envelopes carry the tool ID but not its input a second time.
 const started=d.events.find(x=>e.itemIdHash!==UNKNOWN&&x.itemIdHash===e.itemIdHash&&x.boundary==='STARTED');
 if(started&&e.queryId===UNKNOWN){e.queryId=started.queryId;e.operation=started.operation;e.targetIds=started.targetIds;}
 const previous=[...history,...d.events].findLast(x=>e.queryId!==UNKNOWN&&x.queryId===e.queryId&&x.stage===e.stage&&x.boundary==='COMPLETED'&&!(e.itemIdHash!==UNKNOWN&&x.itemIdHash===e.itemIdHash));
 e.previousEventId=previous?.eventId||UNKNOWN;e.sameResult=previous&&e.resultHash!==UNKNOWN&&previous.resultHash!==UNKNOWN?previous.resultHash===e.resultHash:UNKNOWN;
 e.repeatCategory=!previous?'FIRST_OBSERVATION':previous.purpose==='PREVIEW'&&e.purpose==='INITIAL'?'PREVIEW_TO_EXECUTION_REVALIDATION':e.purpose==='HANDOFF'?'AGENT_HANDOFF_CONTEXT':previous.sessionId!==e.sessionId?'INDEPENDENT_SESSION_QUERY':e.purpose==='REWORK'?'REWORK_REVALIDATION':previous.attemptId!==e.attemptId&&scope.resumed?'SESSION_RECOVERY_REPEAT':previous.status==='failed'||previous.status==='declined'||typeof previous.exitCode==='number'&&previous.exitCode!==0?'RETRY_AFTER_FAILURE':e.sameResult===false?'RESULT_CHANGED_RECHECK':e.sameResult===true?(e.stage==='KNOWLEDGE'?'SECOND_BRAIN_REPEAT_CANDIDATE':'SAME_SESSION_REPEAT_CANDIDATE'):'REPEAT_RESULT_UNKNOWN';
 d.events.push(e);return true;
}
function attach(session,event,history=[]){const r=session.usageRuns?.find(x=>x.runId===session.runId);if(!r)return false;
 if(event.providerSessionId&&event.providerSessionId!==r.providerSessionId)return false;
 if(event.executionId&&event.executionId!==r.executionId)return false;
 return record(r,event,{...r,purpose:r.diagnostics?.purpose,resumed:r.resumed,workspaceHash:target(session.cwd)},history);
}
function bind(session){const r=session.usageRuns?.find(x=>x.runId===session.runId);if(!r)return;for(const e of r.diagnostics?.events||[]){if(e.providerSessionId!==UNKNOWN&&e.providerSessionId!==r.providerSessionId)continue;for(const k of ['providerSessionId','executionId'])if(e[k]===UNKNOWN&&r[k]!==UNKNOWN)e[k]=r[k];}}
function begin(session,text,envelope,history=[]){const r=session.usageRuns?.find(x=>x.runId===session.runId);if(!r)return;r.diagnostics={schemaVersion:1,events:[],truncated:false,omittedEventCount:0,purpose:purpose(envelope?.purpose||'DIRECT')};for(const e of (envelope?.events||[]).slice(0,32))attach(session,e,history);}
// Diagnostics are optional: malformed or unsupported telemetry cannot stop work.
const safe=(fn,fallback)=>(...args)=>{try{return fn(...args);}catch{return fallback;}};
module.exports={LIMIT,hash,payload,target,codex:safe(codex,null),claude:safe(claude,[]),knowledge:safe(knowledge,null),context:safe(context,null),delivery,record:safe(record,false),attach:safe(attach,false),bind:safe(bind,undefined),begin:safe(begin,undefined)};
