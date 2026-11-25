const test=require('node:test'),assert=require('node:assert/strict');
const {LocalRuntime}=require('../local-runtime.cjs');
const {dispatchExecution}=require('../execution-dispatch.cjs');
const {validateAction,assetPath}=require('../security.cjs');

test('retired workspace features have no renderer or execution-host entry points',async()=>{
 const actions=[
  ['factory.status',{}],
  ['factory.analyze',{text:'CSV files'}],
  ['local.followup.prepare',{projectId:'project',workflowId:'saved',url:'https://github.com/owner/repo/pull/1'}],
  ['local.followup.start',{quoteId:'quote',maxProviderRequests:1,confirmed:true}],
  ['local.followup.check',{followupId:'watch'}],
  ['local.followup.stop',{followupId:'watch'}],
 ];
 for(const [action,payload] of actions){
  assert.throws(()=>validateAction(action,payload),action);
  await assert.rejects(dispatchExecution({init(){throw Error('must not initialize');}},action,payload),e=>e.code==='BOUNDARY_DENIED',action);
 }
 for(const asset of ['local-pr-followups.js','local-tool-factory.js','tool-factory.css'])
  assert.throws(()=>assetPath('supervisor://app/'+asset,'C:/bundle'),asset);
 assert.doesNotThrow(()=>validateAction('app.language',{language:'ko'}));
 assert.doesNotThrow(()=>validateAction('app.language',{language:'en'}));
 assert.doesNotThrow(()=>validateAction('local.schedule.pause',{scheduleId:'s',revision:1}));
});

test('a reopened profile pauses stored PR watches without rechecking or discarding history',async t=>{
 const watch={id:'watch',projectId:'p',state:'WATCHING',url:'https://github.com/owner/repo/pull/1',events:[{id:'historical'}],planId:'previous',reason:'old'};
 const complete={...watch,id:'done',state:'STOPPED'};
 const initial={projects:[{id:'p',path:process.cwd(),workflow:{id:'saved-grant'}}],sessions:[],plans:[],worktrees:[],followups:[watch,complete]};
 let saved=structuredClone(initial),reads=0,workers=0;
 const r=new LocalRuntime({store:async(action,payload)=>{
  if(action==='local.state.read')return {revision:1,value:structuredClone(saved)};
  if(action==='local.state.write'){saved=structuredClone(payload.value);return {revision:2};}
  throw Error('Unexpected store action '+action);
 },providers:async()=>[],createWorker:()=>{workers++;throw Error('must not start an AI');}});
 r.followups.reader=async()=>{reads++;throw Error('must not contact GitHub');};t.after(()=>r.shutdown());
 await r.init();
 assert.equal(saved.followups[0].state,'PAUSED');
 assert.deepEqual(saved.followups[0].events,watch.events);
 assert.equal(saved.followups[0].planId,watch.planId);
 assert.deepEqual(saved.followups[1],complete);
 assert.deepEqual(saved.projects,initial.projects);
 await assert.rejects(r.followups.check({followupId:'watch'}),/후속 확인/);
 assert.equal(reads,0);assert.equal(workers,0);
 const oldPlan={id:'previous',version:1,state:'PAUSED',followup:{id:'watch'},tasks:[]};
 r.data.plans.push(oldPlan);
 await assert.rejects(r.composition.retry({planId:'previous',version:1,consent:true}),/후속 확인/);
 await assert.rejects(r.composition.verifier.run({planId:'previous',version:1,consent:true}),/후속 확인/);
 assert.equal(oldPlan.state,'PAUSED');assert.equal(reads,0);assert.equal(workers,0);
});
