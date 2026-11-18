const test=require('node:test'),assert=require('node:assert/strict');
const memory=require('../local-workflow-memory.cjs');
const plan={id:'p',preferred:'codex',context:{versions:{'package.json':'v1'}},workflow:{grantId:'g'},checks:{contract:{hash:'c',criteria:[{kind:'command',required:true,argv:['node','--test']}]}}};
const current={versions:{'package.json':'v1'},grantId:'g',provider:'codex',testArgv:['node','--test']};
test('verified workflow metadata is reference only and never copies execution authority',()=>{
 const saved=memory.capture(plan),result=memory.compare(saved,current);
 assert.equal(result.status,'MATCHED_DECLARED_CONTEXT');assert.equal(result.currentSource,'NOT_RECHECKED');assert.equal(result.canExecute,false);
 assert.deepEqual(result.commands,[['node','--test']]);
 for(const k of ['consent','permission','budget','maxInitialRequests'])assert.equal(k in saved,false);
});
test('missing legacy reference, changed manifest, grant, provider or command requires review',()=>{
 assert.equal(memory.compare(null,current).status,'REFERENCE_UNAVAILABLE');
 for(const patch of [{versions:{'package.json':'v2'}},{grantId:'new'},{grantId:null},{provider:'claude'},{testArgv:['npm','test']}]){
  const r=memory.compare(memory.capture(plan),{...current,...patch});assert.equal(r.status,'REVIEW_REQUIRED');assert.equal(r.canExecute,false);
 }
 assert.equal(memory.compare(memory.capture({...plan,context:{}}),current).status,'REVIEW_REQUIRED');
});

test('malformed legacy references remain non-executable and do not throw while loading a saved request',()=>{for(const patch of [{commands:null},{commands:'node --test'},{commands:[null]},{commands:[['']]},{versions:[]},{provider:'other'},{consent:true}]){const r=memory.compare({...memory.capture(plan),...patch},current);assert.equal(r.canExecute,false);assert.equal(r.status,'REFERENCE_UNAVAILABLE');assert.deepEqual(r.commands,[]);}});

test('restore drops only invalid optional references, retaining legacy text and valid records without mutating input',()=>{const good={id:'a',text:'keep',sourcePlanId:'p',memoryReference:memory.capture(plan)},bad={id:'b',text:'preserve',sourcePlanId:'p',memoryReference:{version:1,commands:'node'}},foreign={...good,id:'c',sourcePlanId:'different'},legacy={id:'d',text:'old'},items=[good,bad,foreign,legacy],before=structuredClone(items),after=memory.restore(items);assert.deepEqual(items,before);assert.deepEqual(after,[good,{id:'b',text:'preserve',sourcePlanId:'p'},{id:'c',text:'keep',sourcePlanId:'different'},legacy]);});
