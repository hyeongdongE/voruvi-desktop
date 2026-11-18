// Limits constrain host dispatch attempts, not internal model calls or a monetary bill.
const fail=message=>Object.assign(Error(message),{code:'EXECUTION_LIMIT',status:409});
function policy(value){if(!value||typeof value!=='object'||Array.isArray(value)||Object.keys(value).sort().join(',')!=='maxProviderRequests,maxRework'||!Number.isSafeInteger(value.maxProviderRequests)||value.maxProviderRequests<1||value.maxProviderRequests>13||![0,1].includes(value.maxRework))throw fail('이번 작업의 AI 실행 한도를 확인해 주세요.');return {maxProviderRequests:value.maxProviderRequests,maxRework:value.maxRework};}
function normalize(value,grant){if(value===undefined)return null;const v=policy(value);if(!Number.isSafeInteger(grant?.maxInitialRequests)||grant.maxInitialRequests<1||grant.maxInitialRequests>12||![0,1].includes(grant.maxRework)||v.maxProviderRequests>grant.maxInitialRequests+grant.maxRework||v.maxRework>grant.maxRework)throw fail('프로젝트에 허용한 실행·재작업 한도 안에서만 줄일 수 있어요.');return v;}
function state(data,p){
 if(!p||!Object.hasOwn(p,'executionLimits'))return null;
 try{const v=policy(p.executionLimits),ids=new Set(),linked=new Set([...(p.tasks||[]).map(t=>t.sessionId),...(p.checks?.calls||[]).map(c=>c.sessionId),...Object.values(p.checks?.tasks||{}).flatMap(r=>[r.reviewSessionId,r.lastReviewSessionId])].filter(Boolean));
  if([...linked].some(id=>!data.sessions.some(s=>s.id===id)))throw fail('연결된 실행 기록을 확인할 수 없어요.');
  for(const s of data.sessions.filter(s=>s.planId===p.id||linked.has(s.id)||(s.usageRuns||[]).some(r=>r.planId===p.id))){
   if(s.planId!==p.id)throw fail('계획과 실행 기록의 연결이 달라요.');
   if(s.runId&&(!Array.isArray(s.usageRuns)||!s.usageRuns.some(r=>r.runId===s.runId)))throw fail('기존 실행 횟수를 확인할 수 없어요.');
   for(const run of s.usageRuns||[]){if(typeof run.runId!=='string'||!run.runId||run.planId!==p.id||run.sessionId!==s.id||ids.has(run.runId))throw fail('기존 실행 횟수를 확인할 수 없어요.');ids.add(run.runId);}
  }
  return {...v,attempts:ids.size,remaining:Math.max(0,v.maxProviderRequests-ids.size),basis:'HOST_DISPATCH_ATTEMPTS',actualBilledUSD:'UNKNOWN'};
 }catch{return {attempts:'UNKNOWN',remaining:0,basis:'UNAVAILABLE',actualBilledUSD:'UNKNOWN'};}
}
function assertDispatch(data,p){if(p?.batch){const b=data.batches?.find(b=>b.id===p.batch.batchId),item=b?.items.find(i=>i.id===p.batch.itemId&&i.planId===p.id);if(!b||b.state!=='RUNNING'||!item||!['STARTING','RUNNING'].includes(item.state)||require('./local-batches.cjs').budget(data,b).remaining<1)throw fail('업무 묶음의 전체 실행 한도 또는 연결을 확인해 주세요.');}const v=state(data,p);if(!v)return;if(v.attempts==='UNKNOWN')throw fail('이전 실행 횟수를 확인하지 못해 추가 실행을 막았어요.');if(v.remaining<1)throw fail('이번 작업의 AI 실행 한도에 도달했어요. 검사 기록은 보존하고 추가 호출을 중단해요.');}
function canDispatch(data,p){try{assertDispatch(data,p);return true;}catch{return false;}}
module.exports={normalize,state,assertDispatch,canDispatch};
