const test=require('node:test'),assert=require('node:assert/strict');
const {ProblemProposalClient}=require('../problem-provider.cjs'),{ledgerStore}=require('./proposal-store.cjs');
const grant=()=>({id:'evaluation47',approved:true,model:'synthetic-model',scope:'VORUVI_BETA47_2_EVALUATION',calls:2,maxUsd:0.01,totalUsd:0.01,expiresAt:Date.now()+60000});
const body=id=>({text:'CSV 합치고 주문번호가 같으면 중복 제거해줘',context:{},consent:true,maxUsd:0.01,requestId:id});
const answer={text:JSON.stringify({name:'주문 정리',format:'CSV',actions:['merge','deduplicate'],keys:['주문번호'],unsupported:[],ambiguities:[]}),usage:{reportedModel:'synthetic-model',providerEstimatedUSD:0.001,internalModelRequests:1,models:[{model:'synthetic-model',tokens:{}}]}};
function store(){return ledgerStore(async(action,p)=>action==='factory.capabilities'?{capabilities:[{id:'csv.read',version:1}]}:{draftId:'a'.repeat(32),...p});}
test('persistent reservation and settlement precede model-result application',async()=>{
 const db=store();let dispatches=0;
 const c=new ProblemProposalClient({store:db,grant:grant(),transport:async()=>{dispatches++;const s=await db('factory.provider-ledger',{operation:'status',body:{}});assert.equal(s.requests[0].state,'DISPATCHED');return answer;}});
 const r=await c.analyze(body('request1'));assert.ok(r.draftId);assert.equal(dispatches,1);
 const snapshot=await db('factory.provider-ledger',{operation:'status',body:{}});assert.equal(snapshot.requests[0].state,'SETTLED');assert.equal(snapshot.heldMicroUsd,10000);
});
test('restart cannot redispatch a request or erase consumed session allowance',async()=>{
 const db=store(),g=grant();let dispatches=0;const transport=async()=>{dispatches++;return answer;};
 await new ProblemProposalClient({store:db,grant:g,transport}).analyze(body('request1'));
 const restarted=new ProblemProposalClient({store:db,grant:g,transport});
 await assert.rejects(restarted.analyze(body('request1')));await assert.rejects(restarted.analyze(body('request2')));assert.equal(dispatches,1);
});
test('timeout retains hold and late response records usage without applying plan',async()=>{
 const db=store();let finish,plans=0;
 const routed=async(a,p)=>{if(a==='factory.analyze')plans++;return db(a,p);};
 const c=new ProblemProposalClient({store:routed,grant:grant(),timeoutMs:10,transport:()=>new Promise(r=>finish=r)});
 await assert.rejects(c.analyze(body('timeout')));finish(answer);await new Promise(r=>setTimeout(r,400));
 const s=await db('factory.provider-ledger',{operation:'status',body:{}});assert.equal(s.heldMicroUsd,10000);assert.equal(s.requests[0].costState,'ESTIMATED');assert.equal(s.requests[0].analysisState,'REJECTED');assert.equal(s.requests[0].failureReason,'TIMEOUT');assert.equal(plans,0);
});
test('ledger failure prevents external dispatch and budget is not inferred from per-request limit',async()=>{
 let calls=0;const c=new ProblemProposalClient({store:async()=>{throw Error('storage failed')},grant:grant(),transport:async()=>{calls++;return answer;}});
 await assert.rejects(c.analyze(body('broken')));assert.equal(calls,0);
 assert.throws(()=>new ProblemProposalClient({store:store(),grant:{...grant(),totalUsd:undefined},transport:async()=>answer}));
});

test('response arriving during slow cancellation accounting is not lost',async()=>{
 const db=store();let finish;
 const routed=async(a,p)=>{if(a==='factory.provider-ledger'&&p.operation==='settle'&&['CANCELLED','TIMEOUT'].includes(p.body.outcome)){finish(answer);await new Promise(r=>setTimeout(r,60));}return db(a,p);};
 const c=new ProblemProposalClient({store:routed,grant:grant(),timeoutMs:10,transport:()=>new Promise(r=>finish=r)});
 await assert.rejects(c.analyze(body('late-during-settlement')));await new Promise(r=>setTimeout(r,300));
 const s=await db('factory.provider-ledger',{operation:'status',body:{}});assert.equal(s.requests[0].costState,'ESTIMATED');assert.equal(s.heldMicroUsd,10000);
});

test('settlement write failure never applies a plan or releases the persisted hold',async()=>{
 const db=store(),g=grant();let plans=0;
 const broken=async(a,p)=>{if(a==='factory.provider-ledger'&&p.operation==='settle')throw Error('synthetic write failure');if(a==='factory.analyze')plans++;return db(a,p);};
 const c=new ProblemProposalClient({store:broken,grant:g,transport:async()=>answer});
 await assert.rejects(c.analyze(body('write-failure')));assert.equal(c.status().available,false);assert.equal(plans,0);
 const s=await db('factory.provider-ledger',{operation:'status',body:{}});assert.equal(s.heldMicroUsd,10000);assert.equal(s.requests[0].state,'DISPATCHED');
 const restarted=new ProblemProposalClient({store:db,grant:g,transport:async()=>{throw Error('must not redispatch');}});await assert.rejects(restarted.analyze(body('write-failure')));
});

test('non-applicable accounting result is not relabeled as an analysis failure',async()=>{
 const db=store(),g={...grant(),totalUsd:0.02};let notes=0,settlements=0;
 const routed=async(a,p)=>{if(a==='factory.provider-ledger'&&p.operation==='note')notes++;const r=await db(a,p);if(a==='factory.provider-ledger'&&p.operation==='settle'&&++settlements===1)return {...r,applyAllowed:false};return r;};
 const c=new ProblemProposalClient({store:routed,grant:g,transport:async()=>answer});await assert.rejects(c.analyze(body('non-applicable')));assert.equal(notes,0);assert.equal(c.accountingError,false);
 await c.analyze(body('next-request'));assert.equal(notes,1);
});
