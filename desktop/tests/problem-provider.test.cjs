const test=require('node:test'),assert=require('node:assert/strict');
const {ProblemProposalClient,proposalOptions}=require('../problem-provider.cjs');
const proposal={name:'주문 정리',format:'CSV',actions:['merge','deduplicate'],keys:['주문번호'],unsupported:[],ambiguities:[]};
const grant=()=>({id:'mock-evaluation47',approved:true,model:'synthetic-model',scope:'VORUVI_BETA47_2_EVALUATION',calls:1,maxUsd:0.02,totalUsd:0.02,expiresAt:Date.now()+60000});
const body=()=>({text:'CSV 합치고 주문번호가 같으면 중복 제거해줘',context:{},consent:true,maxUsd:0.01,requestId:'request-1'});
function client(transport,options={}){const {ledgerStore}=require('./proposal-store.cjs'),{store,...rest}=options;return new ProblemProposalClient({grant:grant(),transport,...rest,store:ledgerStore(store|| (async(action,p)=>action==='factory.capabilities'?{capabilities:[{id:'csv.read',version:1}]}:({action,problem:p})))});}
test('proposal-only SDK options disable all tools, project settings, MCP and session persistence',()=>{
 const o=proposalOptions(0.01,'synthetic-model','VORUVI_BETA47_2_EVALUATION');assert.deepEqual(o.tools,[]);assert.deepEqual(o.allowedTools,[]);assert.deepEqual(o.mcpServers,{});assert.equal(o.strictMcpConfig,true);assert.deepEqual(o.settingSources,[]);assert.equal(o.persistSession,false);assert.equal(o.permissionMode,'dontAsk');assert.equal(o.maxTurns,1);assert.equal(o.maxBudgetUsd,0.01);
});
test('native grant and transfer consent are checked before any transport',async()=>{
 let calls=0;const transport=async()=>{calls++;throw Error('unexpected');};
 const closed=client(transport,{grant:{approved:false,calls:0,maxUsd:0,expiresAt:0}});
 await assert.rejects(closed.analyze(body()));assert.equal(closed.status().available,false);
 const open=client(transport);await assert.rejects(open.analyze({...body(),consent:false}));
 await assert.rejects(open.analyze({...body(),files:[{data:'secret'}]}));
 await assert.rejects(open.analyze({...body(),maxUsd:0.2}));assert.equal(calls,0);
});

test('evaluation gold and approval metadata cannot enter the Provider request',async()=>{
 let calls=0;const c=client(async()=>{calls++;throw Error('unexpected');});
 for(const extra of [{expectedIntent:'CSV_MERGE_EXACT_DEDUP'},{gold:{expectedKeys:['주문번호']}},{caseId:'clear-1'},{grant:grant()},{context:{expectedState:'PLANNING'}}])await assert.rejects(c.analyze({...body(),...extra}));
 assert.equal(calls,0);
});
test('mocked proposal sends only request and catalog, passes through domain validation and counts one call',async()=>{
 let calls=0;const c=client(async input=>{calls++;assert.equal(input.text,body().text);assert.ok(input.capabilities.length);assert.equal(input.files,undefined);return {text:JSON.stringify(proposal),usage:{reportedModel:'synthetic-model',providerEstimatedUSD:0.001,internalModelRequests:1,models:[{model:'synthetic-model',tokens:{}}]}};});
 const first=await c.analyze(body()),retry=await c.analyze(body());assert.deepEqual(retry,first);assert.equal(calls,1);assert.equal(first.problem.proposal.name,proposal.name);assert.equal(first.providerEvidence.modelRequests,1);assert.equal(first.providerEvidence.supplierBill,'UNKNOWN');assert.equal(c.status().remainingCalls,0);
});
test('malformed response, cost overrun and transport failure never reach tool planning',async()=>{
 for(const answer of [{text:'```json\n{}\n```',usage:{}},{text:JSON.stringify(proposal),usage:{providerEstimatedUSD:1}},{text:JSON.stringify({...proposal,command:'rm'}),usage:{reportedModel:'synthetic-model',providerEstimatedUSD:0.001}}]){
  let plans=0;const c=client(async()=>answer,{store:async action=>{if(action==='factory.capabilities')return {capabilities:[{id:'csv.read',version:1}]};plans++;}});await assert.rejects(c.analyze(body()));assert.equal(plans,0);assert.equal(c.status().remainingCalls,0);
 }
 const c=client(async()=>{throw Error('sk-secretvalue');});await assert.rejects(c.analyze(body()),e=>!e.message.includes('sk-secretvalue'));
});
test('timeout and explicit cancellation abort transport and cannot register a result',async()=>{
 for(const cancel of [false,true]){
  let signal,plans=0;const c=client(async input=>{signal=input.signal;return new Promise(()=>{});},{timeoutMs:20,store:async action=>{if(action==='factory.capabilities')return {capabilities:[{id:'csv.read',version:1}]};plans++;}});
  const work=c.analyze(body());if(cancel)setTimeout(()=>c.cancel(),5);
  await assert.rejects(work);assert.equal(signal.aborted,true);assert.equal(plans,0);
 }
});
