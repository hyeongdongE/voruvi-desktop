const test=require('node:test'),assert=require('node:assert/strict');
const U=()=>require('../local-usage.cjs');
const codex=(input=100,extra={})=>U().codexUsage({threadId:'thread',turnId:'turn',tokenUsage:{total:{inputTokens:input,cachedInputTokens:40,outputTokens:10,...extra},last:{inputTokens:999}}});
const session=(provider='codex',resume=null)=>({id:'s',projectId:'p',provider,providerSessionId:resume,planId:'plan',planTaskId:'task',runId:'run',state:'RUNNING',startedAt:'2026-10-18T00:00:00Z'});
function begin(s,sessions=[s]){U().beginUsage(s,sessions,'SYNTHETIC');return s.usageRuns.at(-1);}
test('Codex uses cumulative total, preserves missing cache write, never adds last or reasoning',()=>{
 const s=session(),r=begin(s);U().receiveUsage(s,codex());U().receiveUsage(s,codex());assert.equal(r.models[0].tokens.inputTokens,100);assert.equal(r.models[0].tokens.cacheWriteTokens,'UNKNOWN');assert.equal(r.totals.totalInputTokens,100);assert.equal(r.totals.outputTokens,10);assert.equal(r.totals.internalModelRequests,'UNKNOWN');assert.equal(r.attemptId,'run');assert.equal(r.taskId,'task');assert.equal(r.evidence,'SYNTHETIC');
 U().receiveUsage(s,codex(120,{cacheWriteInputTokens:5,reasoningOutputTokens:8}));assert.equal(r.totals.totalInputTokens,120);assert.equal(r.totals.uncachedInputTokens,75);assert.equal(r.totals.outputTokens,10);U().receiveUsage(s,codex(100));assert.equal(r.totals.totalInputTokens,120);
});
test('Claude separates cache inputs and uses modelUsage, not narrower result.usage',()=>{
 const s=session('claude'),r=begin(s);const e=U().claudeUsage({session_id:'thread',type:'result',num_turns:3,total_cost_usd:.02,modelUsage:{'claude-test':{inputTokens:10,cacheReadInputTokens:30,cacheCreationInputTokens:20,outputTokens:5,costUSD:.02,costBasis:'list'}},usage:{input_tokens:999}},'2.1.276');U().receiveUsage(s,e);U().receiveUsage(s,e);assert.equal(r.totals.totalInputTokens,60);assert.equal(r.totals.uncachedInputTokens,10);assert.equal(r.totals.internalModelRequests,3);assert.equal(r.requestCountScope,'MAIN_LOOP');assert.equal(r.totals.apiEquivalentUSD,.02);assert.equal(r.costKind,'API_EQUIVALENT_ESTIMATE_NOT_SUBSCRIPTION_BILL');
});
test('missing and invalid fields stay UNKNOWN; telemetry without usage does not break a run',()=>{
 const s=session(),r=begin(s);U().receiveUsage(s,U().codexUsage({threadId:'thread',turnId:'turn',tokenUsage:{total:{inputTokens:-1,outputTokens:Infinity}}}));assert.equal(r.totals.totalInputTokens,'UNKNOWN');assert.equal(r.totals.outputTokens,'UNKNOWN');assert.equal(U().claudeUsage({type:'assistant'},'2.1.277'),null);assert.equal(U().codexUsage({}),null);
});
test('session cumulative resume uses stored baseline; imported resume without baseline stays UNKNOWN',()=>{
 const s=session();begin(s);U().receiveUsage(s,codex(100,{cacheWriteInputTokens:0}));s.usageRuns[0].result='COMPLETED';s.providerSessionId='thread';s.runId='next';const r=begin(s);U().receiveUsage(s,{...codex(150,{cacheWriteInputTokens:0}),executionId:'turn2'});assert.equal(r.totals.totalInputTokens,50);assert.equal(U().summarize([s]).totals.totalInputTokens,150);
 const old=session('codex','imported'),v=begin(old);U().receiveUsage(old,{...codex(500),providerSessionId:'imported'});assert.equal(v.totals.totalInputTokens,'UNKNOWN');assert.equal(v.snapshots[0].models[0].tokens.inputTokens,500);
});
test('Claude modern resume subtracts session baseline, legacy query resume starts fresh, unknown CLI is conservative',()=>{
 const msg=n=>({type:'result',session_id:'thread',modelUsage:{model:{inputTokens:n,cacheReadInputTokens:0,cacheCreationInputTokens:0,outputTokens:2,costUSD:n/1000}},num_turns:1});
 for(const version of ['2.1.277','2.1.276',null]){const s=session('claude');begin(s);U().receiveUsage(s,U().claudeUsage(msg(10),version));s.usageRuns[0].result='COMPLETED';s.providerSessionId='thread';s.runId='two';const r=begin(s);U().receiveUsage(s,U().claudeUsage(msg(30),version));assert.equal(r.totals.totalInputTokens,version==='2.1.277'?20:version==='2.1.276'?30:'UNKNOWN');}
});
test('wrong provider session, stale execution, reset and crash-zero snapshots do not inflate or erase measured usage',()=>{
 const s=session(),r=begin(s);U().receiveUsage(s,codex(100));U().receiveUsage(s,{...codex(999),providerSessionId:'other'});U().receiveUsage(s,{...codex(999),executionId:'other'});assert.equal(r.totals.totalInputTokens,100);
 const c=session('claude'),v=begin(c),e=U().claudeUsage({type:'result',session_id:'c',modelUsage:{m:{inputTokens:5,outputTokens:2}},is_error:false},'2.1.276');U().receiveUsage(c,e);U().receiveUsage(c,U().claudeUsage({type:'result',session_id:'c',is_error:true,modelUsage:{m:{inputTokens:0,outputTokens:0}}},'2.1.276'));assert.equal(v.models[0].tokens.inputTokens,5);
});
test('malformed model entries fail soft and do not corrupt measured values',()=>{
 const s=session(),r=begin(s);U().receiveUsage(s,codex());assert.doesNotThrow(()=>U().receiveUsage(s,{...codex(),models:[null]}));assert.equal(r.totals.totalInputTokens,100);
 assert.equal(U().receiveUsage(s,{...codex(),models:[...codex().models,...codex().models]}),false);
});
test('legacy user dispatches are explicitly unmetered, never omitted from complete totals',()=>{
 const s=session();s.messages=[{role:'user',runId:'old'}];begin(s);U().receiveUsage(s,codex());const v=U().summarize([s]);assert.equal(v.unmeteredHistoricalRuns,1);assert.equal(v.totals.totalInputTokens,'UNKNOWN');assert.equal(v.knownSubtotal.totalInputTokens,100);
});
test('resume after interrupted prior execution cannot attribute unobserved crash spend to new attempt',()=>{
 const s=session();const first=begin(s);U().receiveUsage(s,codex());first.result='FAILED';s.providerSessionId='thread';s.runId='recovered';const r=begin(s);U().receiveUsage(s,codex(500));assert.equal(r.totals.totalInputTokens,'UNKNOWN');
});
test('Claude result UUID and explicit conversation reset retain evidence but mark incomplete attempt totals UNKNOWN',()=>{
 const s=session('claude'),r=begin(s);U().receiveUsage(s,U().claudeUsage({type:'result',session_id:'c',uuid:'result-uuid',num_turns:1,modelUsage:{m:{inputTokens:10,cacheReadInputTokens:0,cacheCreationInputTokens:0,outputTokens:2,costUSD:.01}}},'2.1.277'));
 assert.equal(r.executionId,'result-uuid');assert.equal(r.totals.apiEquivalentUSD,.01);U().resetUsage(s);assert.equal(r.totals.totalInputTokens,'UNKNOWN');assert.equal(r.snapshots[0].models[0].tokens.inputTokens,10);assert.equal(r.coverage,'UNKNOWN_COUNTER_RESET');
});
test('oversize Claude model usage is not silently truncated and empty events cannot claim identity',()=>{
 const m={type:'result',session_id:'c',modelUsage:Object.fromEntries(Array.from({length:65},(_,n)=>['model-'+n,{inputTokens:1,outputTokens:1}]))};assert.equal(U().claudeUsage(m,'2.1.277'),null);
 const s=session(),r=begin(s);assert.equal(U().receiveUsage(s,{...codex(),providerSessionId:'poison',executionId:'poison',models:[]}),false);U().receiveUsage(s,codex());assert.equal(r.totals.totalInputTokens,100);assert.equal(r.providerSessionId,'thread');
});
test('managed or unknown pricing never inherits an earlier list-price API equivalent',()=>{
 for(const basis of ['managed','unknown']){const s=session('claude'),r=begin(s),event=(input,costBasis)=>U().claudeUsage({type:'result',session_id:'c',modelUsage:{m:{inputTokens:input,cacheReadInputTokens:0,cacheCreationInputTokens:0,outputTokens:2,costUSD:.1,costBasis}}},'2.1.276');U().receiveUsage(s,event(10,'list'));assert.equal(r.totals.apiEquivalentUSD,.1);U().receiveUsage(s,event(20,basis));assert.equal(r.totals.apiEquivalentUSD,'UNKNOWN');assert.equal(r.snapshots[0].models[0].providerEstimatedUSD,.1);}
});
