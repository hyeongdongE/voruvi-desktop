// Allowlisted protocol counters reduced into the existing session JSON ledger.
// UNKNOWN is deliberately different from measured zero. No raw prompts/events.
const UNKNOWN='UNKNOWN';
const tokenKeys=['inputTokens','cacheReadTokens','cacheWriteTokens','outputTokens'];
const totalKeys=['totalInputTokens','uncachedInputTokens','cacheReadTokens','cacheWriteTokens','outputTokens','internalModelRequests','apiEquivalentUSD'];
const text=v=>typeof v==='string'&&v.length>0&&v.length<=256?v:UNKNOWN;
const count=v=>Number.isSafeInteger(v)&&v>=0?v:UNKNOWN;
const money=v=>typeof v==='number'&&Number.isFinite(v)&&v>=0?v:UNKNOWN;
const sum=values=>values.length&&values.every(v=>typeof v==='number')?finite(values.reduce((a,b)=>a+b,0)):UNKNOWN;
const finite=v=>Number.isFinite(v)&&v>=0&&v<=Number.MAX_SAFE_INTEGER?v:UNKNOWN;
const difference=(a,b)=>typeof a==='number'&&typeof b==='number'&&a>=b?Number((a-b).toFixed(12)):UNKNOWN;
const emptyTotals=()=>Object.fromEntries(totalKeys.map(k=>[k,UNKNOWN]));
function codexUsage(p){
 if(!p?.tokenUsage?.total||text(p.threadId)===UNKNOWN||text(p.turnId)===UNKNOWN)return null;
 const v=p.tokenUsage.total;
 return {kind:'usage',providerSessionId:p.threadId,executionId:p.turnId,scope:'SESSION',source:'codex.thread/tokenUsage/updated',inputIncludesCache:true,
  models:[{model:UNKNOWN,tokens:{inputTokens:count(v.inputTokens),cacheReadTokens:count(v.cachedInputTokens),cacheWriteTokens:count(v.cacheWriteInputTokens),outputTokens:count(v.outputTokens)},apiEquivalentUSD:UNKNOWN}],internalModelRequests:UNKNOWN};
}
function claudeScope(version){
 const m=/^(\d+)\.(\d+)\.(\d+)$/.exec(version||'');if(!m)return UNKNOWN;
 const n=m.slice(1).map(Number);return n[0]>2||n[0]===2&&(n[1]>1||n[1]===1&&n[2]>=277)?'SESSION':'QUERY';
}
function claudeUsage(m,version){
 if(m?.type!=='result'||text(m.session_id)===UNKNOWN)return null;
 const entries=m.modelUsage&&typeof m.modelUsage==='object'?Object.entries(m.modelUsage):[];
 if(entries.length>64)return null;
 return {kind:'usage',providerSessionId:m.session_id,executionId:text(m.uuid),scope:claudeScope(version),source:'claude.result.modelUsage',inputIncludesCache:false,failed:m.is_error===true,
  internalModelRequests:count(m.num_turns),requestCountScope:'MAIN_LOOP',providerEstimatedUSD:money(m.total_cost_usd),
  models:entries.map(([model,v])=>({model:text(model),tokens:{inputTokens:count(v?.inputTokens),cacheReadTokens:count(v?.cacheReadInputTokens),cacheWriteTokens:count(v?.cacheCreationInputTokens),outputTokens:count(v?.outputTokens)},
   apiEquivalentUSD:v?.costBasis===undefined||v?.costBasis==='list'?money(v?.costUSD):UNKNOWN,providerEstimatedUSD:money(v?.costUSD),costBasis:['list','managed','unknown'].includes(v?.costBasis)?v.costBasis:v?.costBasis===undefined?'list':UNKNOWN,
   canonicalModel:text(v?.canonicalModel),apiProvider:text(v?.provider)}))};
}
function beginUsage(s,sessions,evidence='PROVIDER_REPORTED'){
 const prior=sessions.flatMap(v=>v.provider===s.provider?(v.usageRuns||[]):[])
  .filter(r=>r.providerSessionId===s.providerSessionId).sort((a,b)=>(a.startedAt||'').localeCompare(b.startedAt||''));
 const last=prior.at(-1),snapshot=last?.snapshots.at(-1);
 const r={schemaVersion:1,provider:s.provider,sessionId:s.id,projectId:s.projectId,planId:s.planId||UNKNOWN,taskId:s.planTaskId||UNKNOWN,attemptId:s.runId,runId:s.runId,
  providerSessionId:s.providerSessionId||UNKNOWN,executionId:UNKNOWN,configuredModel:UNKNOWN,modelSource:UNKNOWN,cliVersion:UNKNOWN,
  permission:s.permission?structuredClone(s.permission):undefined,executionMode:s.executionMode||'AUTO',startedAt:s.startedAt,endedAt:null,result:s.state,evidence:'UNKNOWN',expectedEvidence:evidence==='SYNTHETIC'?'SYNTHETIC':'PROVIDER_REPORTED',resumed:Boolean(s.providerSessionId),
  baseline:last?.result==='COMPLETED'&&last.coverage!=='UNKNOWN_COUNTER_RESET'&&snapshot?.scope==='SESSION'?structuredClone(snapshot):null,snapshots:[],models:[],totals:emptyTotals(),coverage:'OBSERVED_PROTOCOL_COUNTERS',costKind:'API_EQUIVALENT_ESTIMATE_NOT_SUBSCRIPTION_BILL',requestCountScope:UNKNOWN};
 (s.usageRuns||=[]).push(r);return r;
}
function current(s){return s.usageRuns?.find(r=>r.runId===s.runId);}
function metadata(s,event){
 const r=current(s);if(!r)return false;
 if(event.providerSessionId!==undefined&&text(event.providerSessionId)===UNKNOWN)return false;
 if(event.providerSessionId&&r.providerSessionId!==UNKNOWN&&r.providerSessionId!==event.providerSessionId)return false;
 if(event.executionId&&event.executionId!==UNKNOWN&&r.executionId!==UNKNOWN&&r.executionId!==event.executionId)return false;
 if(event.providerSessionId)r.providerSessionId=text(event.providerSessionId);
 if(event.executionId&&event.executionId!==UNKNOWN)r.executionId=text(event.executionId);
 if(event.model){r.configuredModel=text(event.model);r.modelSource='PROVIDER_CONFIGURATION';}
 if(event.cliVersion)r.cliVersion=text(event.cliVersion);
 return true;
}
function receiveUsage(s,event){
 const r=current(s);if(!r||!event||event.kind!=='usage'||!Array.isArray(event.models)||!['QUERY','SESSION',UNKNOWN].includes(event.scope))return false;
 if(!event.models.length||event.models.length>64||event.models.some(v=>!v||typeof v!=='object')||new Set(event.models.map(v=>text(v.model))).size!==event.models.length)return false;
 if(!metadata(s,event))return false;
 const incoming={providerSessionId:r.providerSessionId,executionId:r.executionId,scope:event.scope,inputIncludesCache:event.inputIncludesCache===true,source:text(event.source),observedAt:new Date().toISOString(),
  internalModelRequests:count(event.internalModelRequests),requestCountScope:event.requestCountScope==='MAIN_LOOP'?'MAIN_LOOP':UNKNOWN,providerEstimatedUSD:money(event.providerEstimatedUSD),
  models:event.models.map(v=>({model:text(v.model),tokens:Object.fromEntries(tokenKeys.map(k=>[k,count(v.tokens?.[k])])),apiEquivalentUSD:money(v.apiEquivalentUSD),providerEstimatedUSD:money(v.providerEstimatedUSD),costBasis:text(v.costBasis),canonicalModel:text(v.canonicalModel),apiProvider:text(v.apiProvider)}))};
 if(!incoming.models.length)return false;
 const previous=r.snapshots.at(-1),old=previous?.providerSessionId===incoming.providerSessionId?previous:null;
 // Older/out-of-order counters and crash-zero results must not erase high water.
 if(old&&incoming.models.some(v=>{const p=old.models.find(x=>x.model===v.model);return p&&tokenKeys.some(k=>typeof v.tokens[k]==='number'&&typeof p.tokens[k]==='number'&&v.tokens[k]<p.tokens[k]);}))return false;
 if(event.failed&&incoming.models.every(v=>tokenKeys.every(k=>v.tokens[k]===0||v.tokens[k]===UNKNOWN)))return false;
 if(old){for(const p of old.models){let v=incoming.models.find(x=>x.model===p.model);if(!v){incoming.models.push(structuredClone(p));continue;}for(const k of tokenKeys)if(v.tokens[k]===UNKNOWN)v.tokens[k]=p.tokens[k];}}
 // Exactly one replaceable cumulative snapshot per execution. Repeats never add.
 r.snapshots=[incoming];r.evidence=r.expectedEvidence;r.requestCountScope=incoming.requestCountScope;
 if(r.coverage==='UNKNOWN_COUNTER_RESET'){r.totals=emptyTotals();return true;}
 const baseline=event.scope==='QUERY'||!r.resumed?0:event.scope==='SESSION'?r.baseline:null;
 r.models=incoming.models.map(v=>{
  const b=baseline&&baseline.models.find(x=>x.model===v.model);
  const zero=baseline===0||baseline&&!b;
  return {model:v.model,inputIncludesCache:incoming.inputIncludesCache,tokens:Object.fromEntries(tokenKeys.map(k=>[k,difference(v.tokens[k],zero?0:b?.tokens[k])])),apiEquivalentUSD:difference(v.apiEquivalentUSD,zero?0:b?.apiEquivalentUSD)};
 });
 const modelTotals=r.models.map(v=>({...v.tokens,totalInputTokens:v.inputIncludesCache?v.tokens.inputTokens:sum([v.tokens.inputTokens,v.tokens.cacheReadTokens,v.tokens.cacheWriteTokens]),
  uncachedInputTokens:v.inputIncludesCache?difference(v.tokens.inputTokens,sum([v.tokens.cacheReadTokens,v.tokens.cacheWriteTokens])):v.tokens.inputTokens,apiEquivalentUSD:v.apiEquivalentUSD}));
 r.totals=Object.fromEntries(totalKeys.map(k=>[k,k==='internalModelRequests'?incoming.internalModelRequests:sum(modelTotals.map(v=>v[k]))]));
 // num_turns is per user turn, not the scope of cumulative modelUsage.
 r.updatedAt=incoming.observedAt;return true;
}
function finishUsage(s){const r=current(s);if(r){if(s.permission?.runId===r.runId)r.permission=structuredClone(s.permission);r.result=s.state;r.endedAt=s.endedAt||null;if(s.providerSessionId&&r.providerSessionId===UNKNOWN)r.providerSessionId=s.providerSessionId;}}
function resetUsage(s,event){
 const r=current(s);if(!r)return false;
 if(event){
  const next=text(event.newProviderSessionId),reported=text(event.providerSessionId);
  if(s.provider!=='claude'||next===UNKNOWN||reported===UNKNOWN||r.providerSessionId!==UNKNOWN&&reported!==r.providerSessionId&&reported!==next)return false;
  // SDK producers can envelope the reset under the old or the new session ID.
  r.lastReset={from:r.providerSessionId,to:next,providerEventSessionId:reported,previousExecutionId:r.executionId,at:new Date().toISOString()};
  r.providerSessionId=next;r.executionId=UNKNOWN;s.providerSessionId=next;
 }
 r.coverage='UNKNOWN_COUNTER_RESET';r.totals=emptyTotals();return true;
}
function summarize(sessions){
 const legacy=s=>(s.messages||[]).filter(m=>m.role==='user'&&!(s.usageRuns||[]).some(r=>r.runId===m.runId)).length;
 const runs=sessions.flatMap(s=>s.usageRuns||[]),aggregate=(list,unmetered=0)=>({runCount:list.length,reportedRunCount:list.filter(r=>r.evidence!=='UNKNOWN').length,unmeteredHistoricalRuns:unmetered,
  totals:Object.fromEntries(totalKeys.map(k=>[k,unmetered?UNKNOWN:sum(list.map(r=>r.totals[k]))])),knownRunCounts:Object.fromEntries(totalKeys.map(k=>[k,list.filter(r=>typeof r.totals[k]==='number').length])),
  knownSubtotal:Object.fromEntries(totalKeys.map(k=>[k,finite(list.reduce((n,r)=>typeof r.totals[k]==='number'?n+r.totals[k]:n,0))]))});
 const tasks=[];for(const r of runs){if(r.taskId===UNKNOWN)continue;let group=tasks.find(v=>v.projectId===r.projectId&&v.planId===r.planId&&v.taskId===r.taskId);if(!group){group={projectId:r.projectId,planId:r.planId,taskId:r.taskId,runs:[]};tasks.push(group);}group.runs.push(r);}
 return {...aggregate(runs,sessions.reduce((n,s)=>n+legacy(s),0)),sessions:sessions.map(s=>({sessionId:s.id,...aggregate(s.usageRuns||[],legacy(s))})),tasks:tasks.map(({runs,...ids})=>({...ids,...aggregate(runs,sessions.filter(s=>s.projectId===ids.projectId&&s.planId===ids.planId&&s.planTaskId===ids.taskId).reduce((n,s)=>n+legacy(s),0))})),costKind:'API_EQUIVALENT_ESTIMATE_NOT_SUBSCRIPTION_BILL',coverage:'OBSERVED_PROTOCOL_COUNTERS'};
}
module.exports={UNKNOWN,codexUsage,claudeUsage,beginUsage,metadata,receiveUsage,finishUsage,resetUsage,summarize};
