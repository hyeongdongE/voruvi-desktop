const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),os=require('node:os'),path=require('node:path');
const {ProblemProposalClient,proposalOptions,createProposalTransport}=require('../problem-provider.cjs'),{ledgerStore}=require('./proposal-store.cjs');
const scope='VORUVI_BETA47_2_EVALUATION',model='synthetic-model';
const grant=()=>({id:'model-policy-node',approved:true,calls:3,maxUsd:0.01,totalUsd:0.03,expiresAt:Date.now()+60000,model,scope});
const body=id=>({requestId:id,text:'CSV 합치고 주문번호가 같으면 중복 제거해줘',context:{},consent:true,maxUsd:0.01});

test('a nonzero allowance needs an explicit model and current evaluation scope',()=>{
 for(const change of [{model:undefined},{scope:undefined},{scope:'OLD_EVALUATION'},{model:'auto'},{model:'UNKNOWN'}])assert.throws(()=>new ProblemProposalClient({store:async()=>{},transport:async()=>{},grant:{...grant(),...change}}));
});

test('proposal-only SDK options pin the native approved model and reject implicit aliases',()=>{
 assert.equal(proposalOptions(0.01,model,scope).model,model);
 assert.throws(()=>proposalOptions(0.01));assert.throws(()=>proposalOptions(0.01,'sonnet',scope));
});

test('existing Claude adapter receives only the native approved model; fake adapter never calls SDK',async t=>{
 const providers=require('../local-providers.cjs'),oldResolve=providers.resolveBinary,oldStart=providers.startClaude;
 const root=fs.mkdtempSync(path.join(os.tmpdir(),'voruvi-model-transport-'));let config,closed=false;
 t.after(()=>{providers.resolveBinary=oldResolve;providers.startClaude=oldStart;fs.rmSync(root,{recursive:true,force:true});});
 providers.resolveBinary=async()=> 'synthetic-binary-not-executed';
 providers.startClaude=async(c,emit)=>{config=c;emit({kind:'provider-meta',model});emit({kind:'text',text:'{}'});emit({kind:'usage',reportedModel:'synthetic-model',providerEstimatedUSD:0.001,models:[{model,tokens:{}}]});emit({kind:'terminal',status:'COMPLETED'});return {ready:Promise.resolve(),close:async()=>{closed=true;},stop:async()=>{}};};
 const answer=await createProposalTransport({root})({text:'synthetic',context:{},capabilities:[],maxUsd:0.01,model,scope,signal:new AbortController().signal});
 assert.equal(config.model,model);assert.equal(config.evaluationScope,scope);assert.equal(answer.text,'{}');assert.equal(answer.usage.reportedModel,model);assert.equal(closed,true);
});

test('conflicting SDK init model cannot be disguised by matching usage model',async t=>{
 const providers=require('../local-providers.cjs'),oldResolve=providers.resolveBinary,oldStart=providers.startClaude,root=fs.mkdtempSync(path.join(os.tmpdir(),'voruvi-init-conflict-'));let stopped=0;
 t.after(()=>{providers.resolveBinary=oldResolve;providers.startClaude=oldStart;fs.rmSync(root,{recursive:true,force:true});});providers.resolveBinary=async()=> 'synthetic';
 providers.startClaude=async(c,emit)=>{emit({kind:'provider-meta',model:'other-model'});emit({kind:'usage',providerEstimatedUSD:0.003,models:[{model,tokens:{}}]});emit({kind:'terminal',status:'COMPLETED'});return {ready:Promise.resolve(),close:async()=>{},stop:async()=>{stopped++;}};};
 const answer=await createProposalTransport({root})({text:'synthetic',context:{},capabilities:[],maxUsd:0.01,model,scope,signal:new AbortController().signal});assert.equal(answer.outcome,'FAILED');assert.equal(answer.usage.reportedModel,'other-model');assert.equal(answer.usage.providerEstimatedUSD,0.003);assert.ok(stopped>0);
});

test('failed SDK run preserves observed usage without presenting a successful proposal',async t=>{
 const providers=require('../local-providers.cjs'),oldResolve=providers.resolveBinary,oldStart=providers.startClaude,root=fs.mkdtempSync(path.join(os.tmpdir(),'voruvi-failed-usage-'));
 t.after(()=>{providers.resolveBinary=oldResolve;providers.startClaude=oldStart;fs.rmSync(root,{recursive:true,force:true});});providers.resolveBinary=async()=> 'synthetic';
 providers.startClaude=async(c,emit)=>{emit({kind:'provider-meta',model});emit({kind:'usage',providerEstimatedUSD:0.002,models:[{model,tokens:{}}]});emit({kind:'terminal',status:'FAILED'});return {ready:Promise.resolve(),close:async()=>{},stop:async()=>{}};};
 const answer=await createProposalTransport({root})({text:'synthetic',context:{},capabilities:[],maxUsd:0.01,model,scope,signal:new AbortController().signal});assert.equal(answer.outcome,'FAILED');assert.equal(answer.usage.providerEstimatedUSD,0.002);
});

test('wrong observed model retains cost, blocks plans and cannot dispatch another request',async()=>{
 let plans=0,calls=0;const store=ledgerStore(async a=>a==='factory.capabilities'?{capabilities:[{id:'csv.read',version:1}]}:(plans++,{}));
 const g=grant(),client=new ProblemProposalClient({store,grant:g,transport:async input=>{calls++;assert.equal(input.model,model);assert.equal(input.scope,scope);return {text:'{}',usage:{reportedModel:'synthetic-model',providerEstimatedUSD:0.003,models:[{model:'other-model',tokens:{}}]}};}});
 await assert.rejects(client.analyze(body('one')));assert.equal(plans,0);assert.equal(calls,1);assert.equal(client.status().available,false);
 const state=await store('factory.provider-ledger',{operation:'status',body:{}});assert.equal(state.requests[0].modelPolicyState,'MISMATCH');assert.equal(state.requests[0].estimatedCost,0.003);assert.equal(state.heldMicroUsd,10000);
 const restart=new ProblemProposalClient({store,grant:g,transport:async()=>{calls++;throw Error('unexpected');}});await assert.rejects(restart.analyze(body('two')));assert.equal(calls,1);
});

test('native approval revocation survives restart and cancellation never refunds a dispatched hold',{timeout:10000},async t=>{
 let entered,calls=0;const started=new Promise(r=>entered=r),store=ledgerStore(async a=>a==='factory.capabilities'?{capabilities:[{id:'csv.read',version:1}]}:{}),g=grant();
 const client=new ProblemProposalClient({store,grant:g,transport:input=>{calls++;entered();return new Promise((_,reject)=>input.signal.addEventListener('abort',()=>reject(Error('synthetic abort')),{once:true}));}});
 t.after(()=>client.cancel());
 const work=client.analyze(body('revoked'));const rejected=assert.rejects(work);await Promise.race([started,rejected.then(()=>{throw Error('Transport did not start; inspect the test Python/ledger failure.');})]);
 await client.revoke();await rejected;await client.close();
 const state=await store('factory.provider-ledger',{operation:'status',body:{}});assert.equal(state.heldMicroUsd,10000);assert.equal(state.requests[0].actualCost,'UNKNOWN');assert.equal(state.requests[0].failureReason,'GRANT_REVOKED');
 const restart=new ProblemProposalClient({store,grant:g,transport:async()=>{calls++;throw Error('unexpected');}});assert.equal((await restart.snapshot()).available,false);await assert.rejects(restart.analyze(body('after-revoke')));assert.equal(calls,1);
});

test('an unused native allowance can be revoked before the first request and stays disabled after restart',async()=>{
 let calls=0;const store=ledgerStore(async()=>({})),g=grant(),transport=async()=>{calls++;throw Error('unexpected');};
 const client=new ProblemProposalClient({store,grant:g,transport});assert.equal((await client.revoke()).revoked,true);
 const restarted=new ProblemProposalClient({store,grant:g,transport});assert.equal((await restarted.snapshot()).available,false);await assert.rejects(restarted.analyze(body('never-called')));assert.equal(calls,0);
});

test('revocation during pending analysis note cannot return or record a successful proposal',async()=>{
 let reached,release;const atNote=new Promise(r=>reached=r),continueNote=new Promise(r=>release=r);
 const db=ledgerStore(async a=>a==='factory.capabilities'?{capabilities:[{id:'csv.read',version:1}]}:{state:'PLANNING'});
 const store=async(a,p)=>{if(a==='factory.provider-ledger'&&p.operation==='note'&&p.body.analysisState==='PLANNING'){reached();await continueNote;}return db(a,p);};
 const client=new ProblemProposalClient({store,grant:grant(),transport:async()=>({text:JSON.stringify({name:'CSV',format:'CSV',actions:['merge','deduplicate'],keys:['주문번호'],unsupported:[],ambiguities:[]}),usage:{reportedModel:model,providerEstimatedUSD:0.001,models:[{model,tokens:{}}]}})});
 const work=client.analyze(body('pending-note')),rejected=assert.rejects(work);await atNote;await client.revoke();release();await rejected;
 const state=await db('factory.provider-ledger',{operation:'status',body:{}});assert.equal(state.requests[0].analysisState,'REJECTED');assert.equal(state.requests[0].failureReason,'GRANT_REVOKED');
});
