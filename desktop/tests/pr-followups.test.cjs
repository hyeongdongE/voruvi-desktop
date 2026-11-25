const test=require('node:test'),assert=require('node:assert/strict'),{verified}=require('./repeat-fixture.cjs'),fs=require('node:fs/promises'),path=require('node:path');
const {LocalRuntime}=require('../local-runtime.cjs');
const sha='a'.repeat(40),url='https://github.com/owner/repo/pull/7';
async function setup(t,{kind='REVIEW_CHANGE'}={}){
 const f=await verified(t,{prFollowupsEnabled:true}),git=f.r.git.bind(f.r);f.r.git=async(cwd,args)=>args[0]==='remote'?'git@github.com:owner/repo.git':args[0]==='rev-parse'?sha:args[0]==='status'?'':git(cwd,args);
 f.r.followups.reader=async()=>({head:sha,events:kind?[{id:'event:1',kind,text:'Handle empty input',digest:'b'.repeat(64)}]:[],pending:false,remoteStatus:kind?'ACTION_NEEDED':'WAITING',checkedAt:new Date().toISOString(),coverage:'CHECK_RUNS_AND_CHANGE_REVIEWS'});
 const prepare=()=>f.r.followups.prepare({projectId:f.project.id,workflowId:f.saved.id,url});
 const start=async q=>{q||=await prepare();return f.r.followups.start({quoteId:q.id,confirmed:true,maxProviderRequests:1});};
 const settle=async pred=>{const end=Date.now()+45000;while(Date.now()<end){await new Promise(r=>setTimeout(r,20));await f.r.idle();await f.r.composition.idle();await f.r.composition.verifier.drain();await f.r.followups.idle();if(pred())return;}assert.ok(pred(),'follow-up condition timeout');};
 return {...f,prepare,start,settle};
}
test('a repeat prepared with Codex keeps its exact grant after enabling and revoking Claude',async t=>{
 const f=await setup(t),grant=f.r.composition.workflowGrant(f.project.id,'codex');
 await f.r.configureWorkflow({projectId:f.project.id,provider:'claude',permission:'MANUAL',consent:true});
 const quote=await f.prepare();assert.equal(quote.provider,'codex');assert.equal(quote.grantId,grant.id);
 await f.r.configureWorkflow({projectId:f.project.id,provider:'claude',revoke:true});
 const watch=await f.start(quote);assert.equal(watch.provider,'codex');assert.equal(watch.grantId,grant.id);
 await f.settle(()=>f.workers.length===2);await f.finish(1);await f.settle(()=>f.r.followups.view()[0]?.state==='REVIEW_READY');
});
test('a change after a verified team handoff preview requires a new preview',async t=>{
 const f=await verified(t),{handoffSource}=require('../renderer/local-conversations.js');
 const source=handoffSource(await f.r.snapshot(false,{freshnessOnly:true}),f.project.id,{planId:f.source.id});
 assert.ok(source);assert.equal(source.source.checks.status,'PASS');
 const count=f.r.data.sessions.length;await fs.writeFile(path.join(f.dir,'answer.txt'),'Changed since verification');
 await assert.rejects(f.r.createSession({projectId:f.project.id,provider:'claude',handoff:{planId:f.source.id,stamp:source.stamp}}),/바뀌었어요/);
 assert.equal(f.r.data.sessions.length,count);assert.equal(f.source.checks.status,'STALE');assert.equal(f.workers.length,1);
});
test('preview is read-only, explicit start creates one bounded repair and duplicate start never dispatches twice',async t=>{
 const f=await setup(t),grant=structuredClone(f.r.project(f.project.id).workflow),q=await f.prepare();assert.equal(f.workers.length,1);assert.equal(f.r.data.followups,undefined);
 await assert.rejects(f.r.followups.start({quoteId:q.id,maxProviderRequests:1}));const w=await f.start(q);await f.settle(()=>f.workers.length===2);
 const again=await f.start(q);assert.equal(again.id,w.id);assert.equal(f.workers.length,2);
 const p=f.r.data.plans.find(p=>p.followup?.id===w.id);assert.ok(p);assert.deepEqual(p.checks.contract.criteria.find(c=>c.kind==='change_scope').allowedPaths,['answer.txt']);assert.equal(p.executionLimits.maxProviderRequests,1);
 await f.finish(1);await f.settle(()=>f.r.followups.view()[0].state==='REVIEW_READY');assert.equal(f.r.followups.view()[0].attempts,1);assert.equal(f.r.followups.view()[0].remaining,0);assert.equal(f.r.followups.view()[0].remoteStatus,'ACTION_NEEDED');assert.equal(f.r.followups.view()[0].localVerified,true);assert.deepEqual(f.r.project(f.project.id).workflow,grant);
 await f.r.followups.check({followupId:w.id});assert.equal(f.workers.length,2);
});
test('CI-only failure not reproduced by approved command stops without an AI request',async t=>{
 const f=await setup(t,{kind:'CI_FAILURE'});await f.start();await f.settle(()=>f.r.followups.view()[0]?.state==='ATTENTION');assert.equal(f.workers.length,1);assert.match(f.r.followups.view()[0].reason,/재현/);assert.equal(f.r.followups.view()[0].preflight.status,'PASS');
});
test('scope drift after preview, head mismatch and lack of a valid grant prevent start',async t=>{
 const f=await setup(t),q=await f.prepare();await fs.writeFile(path.join(f.dir,'answer.txt'),'changed');await assert.rejects(f.start(q));assert.equal(f.workers.length,1);
 await fs.writeFile(path.join(f.dir,'answer.txt'),'OK');f.r.followups.reader=async()=>({head:'c'.repeat(40),events:[],pending:false,remoteStatus:'WAITING'});await assert.rejects(f.prepare());f.r.project(f.project.id).workflow.revokedAt=new Date().toISOString();await assert.rejects(f.prepare());
});
test('restart pauses a watcher and never replays a request; stopping a check is durable',async t=>{
 const f=await setup(t,{kind:null}),w=await f.start();await f.settle(()=>f.r.followups.view()[0]?.state==='WATCHING');
 const data=f.durable();let calls=0,rev=0;const r=new LocalRuntime({prFollowupsEnabled:true,store:async(a,p)=>a==='local.state.read'?{revision:rev,value:structuredClone(data)}:{revision:++rev},stateDir:path.join(f.dir,'reopened'),createWorker:()=>{calls++;throw Error('must not run');}});await r.init();await r.followups.idle();assert.equal(r.followups.view()[0].state,'PAUSED');assert.equal(calls,0);await r.shutdown();
 await f.r.followups.stop({followupId:w.id});assert.equal(f.r.followups.view()[0].state,'STOPPED');await f.r.followups.check({followupId:w.id});assert.equal(f.workers.length,1);
});
test('unknown usage and terminal evidence invalidation never produce a verified success',async t=>{
 const f=await setup(t),w=await f.start();await f.settle(()=>f.workers.length===2);await f.finish(1);await f.settle(()=>f.r.followups.view()[0]?.state==='REVIEW_READY');
 const p=f.r.data.plans.find(p=>p.followup?.id===w.id),s=f.r.data.sessions.find(s=>s.planId===p.id);s.usageRuns=[];assert.equal(f.r.followups.view()[0].localVerified,false);assert.equal(f.r.followups.view()[0].attempts,'UNKNOWN');
});
test('reproduced CI failure uses actual public preflight, fixes only allowed file and keeps remote failure visible',async t=>{
 const f=await setup(t,{kind:'CI_FAILURE'});await fs.writeFile(path.join(f.dir,'answer.txt'),'BROKEN');const q=await f.prepare();await f.start(q);await f.settle(()=>f.workers.length===2);assert.equal(f.r.followups.view()[0].preflight.status,'FAIL');
 const w=f.r.followups.list()[0],p=f.r.data.plans.find(p=>p.followup?.id===w.id);assert.equal(p.executionLimits.maxRework,0);await fs.writeFile(path.join(f.dir,'answer.txt'),'OK');await f.finish(1);await f.settle(()=>f.r.followups.view()[0].state==='REVIEW_READY');assert.equal(f.r.followups.view()[0].remoteStatus,'ACTION_NEEDED');assert.ok(f.r.followups.view()[0].localVerified);
});
test('stopping a pending reader cancels it and reservation blocks competing manual work',async t=>{
 const f=await setup(t,{kind:null}),q=await f.prepare();let entered=false;
 f.r.followups.reader=async(ref,{signal})=>{entered=true;return new Promise((resolve,reject)=>signal.addEventListener('abort',()=>reject(Error('aborted')),{once:true}));};
 const w=await f.start(q);await f.wait(()=>entered);await assert.rejects(f.start());await assert.rejects(f.r.composition.start({projectId:f.project.id,text:'another',preferred:'codex'}),/후속/);
 await f.r.followups.stop({followupId:w.id});assert.equal(f.r.followups.view()[0].state,'STOPPED');assert.equal(f.workers.length,1);
});
test('missing command, changed remote request and auth errors cannot silently become AI repairs',async t=>{
 const f=await setup(t),q=await f.prepare();f.r.followups.reader=async()=>{throw Error('Authentication unavailable');};await f.start(q);await f.settle(()=>f.r.followups.view()[0]?.state==='ATTENTION');assert.equal(f.workers.length,1);
 f.r.project(f.project.id).workflow.testArgv=[];await assert.rejects(f.prepare());
});
test('storage failure before reservation is durable never sends a worker or claims success',async t=>{
 const f=await setup(t),q=await f.prepare(),store=f.r.store;f.r.store=async(a,p)=>{if(a==='local.state.write'&&p.value.followups?.length)throw Error('synthetic SQLite unavailable');return store(a,p);};await assert.rejects(f.start(q));assert.equal(f.workers.length,1);assert.equal(f.r.closed,true);assert.equal(f.r.followups.view().length,0);
});
test('mixed non-reproduced CI and change review stops without a repair; failed terminal plans can be stopped',async t=>{
 const f=await setup(t),original=f.r.followups.reader;f.r.followups.reader=async()=>{const s=await original();s.events.push({id:'ci:1',kind:'CI_FAILURE',text:'Environment differs',digest:'c'.repeat(64)});return s;};await f.start();await f.settle(()=>f.r.followups.view()[0]?.state==='ATTENTION');assert.equal(f.workers.length,1);
 await f.r.followups.stop({followupId:f.r.followups.list()[0].id});assert.equal(f.r.followups.view()[0].state,'STOPPED');
});
test('stopping a terminal failed repair preserves its result and clears the watcher',async t=>{
 const f=await setup(t),w=await f.start();await f.settle(()=>f.workers.length===2);const worker=f.workers[1];worker.emit('message',{kind:'terminal',status:'FAILED'});worker.emit('exit',1);await f.settle(()=>f.r.followups.view()[0].state==='ATTENTION');await f.r.followups.stop({followupId:w.id});assert.equal(f.r.followups.view()[0].state,'STOPPED');
});
test('a stop queued behind another operation prevents a not-yet-created controller from dispatching',async t=>{
 const f=await setup(t),q=await f.prepare(),w=await f.start(q);let release;const held=new Promise(resolve=>release=resolve);const hold=f.r.followups.serial(()=>held);const check=f.r.followups.check({followupId:w.id}),stop=f.r.followups.stop({followupId:w.id});release();await Promise.all([hold,check,stop]);assert.equal(f.workers.length,1);assert.equal(f.r.followups.view()[0].state,'STOPPED');
});
test('PR changes or stop during composition planning prevents dispatch and does not leave orphan usage',async t=>{
 for(const mode of ['head','stop']){const f=await setup(t),q=await f.prepare(),store=f.r.store;let changed=false,stopping;
  f.r.store=async(a,p)=>{if(a==='composition.preview'&&!changed){changed=true;if(mode==='head')f.r.followups.reader=async()=>({head:'c'.repeat(40),events:[],pending:false,remoteStatus:'WAITING'});else stopping=f.r.followups.stop({followupId:f.r.followups.list()[0].id});}return store(a,p);};
  await f.start(q);await f.settle(()=>['ATTENTION','STOPPED'].includes(f.r.followups.view()[0]?.state));if(stopping)await stopping;assert.equal(f.workers.length,1,mode);assert.equal(f.r.followups.view()[0].attempts,0,mode);assert.equal(f.r.followups.list()[0].planId,null,mode);
 }
});
test('automatic rework shares the same total cap and cannot dispatch a third request',async t=>{
 const f=await setup(t),q=await f.prepare(),w=await f.r.followups.start({quoteId:q.id,confirmed:true,maxProviderRequests:2});await f.settle(()=>f.workers.length===2);await fs.writeFile(path.join(f.dir,'answer.txt'),'BROKEN');await f.finish(1);await f.settle(()=>f.workers.length===3);await fs.writeFile(path.join(f.dir,'answer.txt'),'OK');await f.finish(2);await f.settle(()=>f.r.followups.view()[0].state==='REVIEW_READY');const view=f.r.followups.view()[0];assert.equal(view.attempts,2);assert.equal(view.remaining,0);const p=f.r.data.plans.find(p=>p.id===w.planId||p.followup?.id===w.id),s=f.r.data.sessions.find(s=>s.planId===p.id);assert.throws(()=>f.r.followups.assertDispatch(s));
});
test('stop during durable request reservation prevents creating the Provider worker',async t=>{
 const f=await setup(t),q=await f.prepare(),store=f.r.store;let release,entered=false,stop;
 f.r.store=async(a,p)=>{if(a==='local.state.write'&&p.value.followups?.some(w=>w.planId)&&p.value.sessions.some(s=>s.state==='STARTING'&&p.value.plans?.find(p=>p.id===s.planId)?.followup)&&!entered){entered=true;await new Promise(resolve=>{release=resolve;});}return store(a,p);};
 const w=await f.start(q);const deadline=Date.now()+10000;while(!entered&&Date.now()<deadline)await new Promise(r=>setTimeout(r,10));assert.ok(entered);stop=f.r.followups.stop({followupId:w.id});release();await stop;await f.r.composition.idle();assert.equal(f.workers.length,1);assert.equal(f.r.followups.view()[0].state,'STOPPED');
});
test('remote review text does not recompose the saved role, but is delivered as sealed untrusted context',async t=>{
 const f=await setup(t),store=f.r.store,instructions=[];f.r.store=async(a,p)=>{if(a==='composition.preview')instructions.push(p.instruction);return store(a,p);};await f.start();await f.settle(()=>f.workers.length===2);assert.equal(instructions[0],f.saved.text);const message=f.workers[1].sent.find(m=>m.type==='start');assert.match(message.text,/UNTRUSTED_PR_DATA/);assert.match(message.text,/Handle empty input/);
});
test('expired dispatch lease during persistence blocks worker creation without refunding unknown reservations',async t=>{
 const f=await setup(t),q=await f.prepare(),store=f.r.store;let expired=false;f.r.store=async(a,p)=>{if(a==='local.state.write'&&p.value.sessions.some(s=>s.state==='STARTING'&&p.value.plans?.find(p=>p.id===s.planId)?.followup)&&!expired){expired=true;f.r.followups.dispatchLeases.clear();}return store(a,p);};await f.start(q);await f.settle(()=>f.r.followups.view()[0]?.state==='ATTENTION');assert.equal(f.workers.length,1);assert.equal(f.r.followups.view()[0].localVerified,false);
});
