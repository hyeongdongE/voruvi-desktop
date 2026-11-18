const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path');
const {verified}=require('./repeat-fixture.cjs');
const {LocalRuntime}=require('../local-runtime.cjs');
test('scheduled saved method uses real repeat validation, approval, independent checks and durable restart without a real Provider',async t=>{
 const f=await verified(t);let at=new Date(2026,10,18,8).getTime();const s=f.r.schedules;s.timers=false;s.clock=()=>at;
 const before=structuredClone(f.r.project(f.project.id).workflow),q=await s.prepare({projectId:f.project.id,workflowId:f.saved.id,rule:'DAILY',time:'09:00',weekday:null,maxRuns:2});
 const a=await s.create({quoteId:q.quoteId,confirmed:true});at=Date.parse(a.nextRunAt);await Promise.all([s.tick(),s.tick()]);await f.wait(()=>f.workers.length===2);
 const p=f.r.composition.plan(s.list()[0].occurrence.planId);assert.equal(f.r.composition.approvalCurrent(p),true);assert.equal(p.workflow.schedule.scheduleId,a.id);
 await f.finish(1);await f.wait(()=>p.state==='COMPLETED'&&f.r.composition.verifier.operations.size===0);await s.tick();assert.equal(s.list()[0].occurrence.status,'VERIFIED');
 assert.deepEqual(f.r.project(f.project.id).workflow,before);assert.equal(await fs.readFile(path.join(f.dir,'answer.txt'),'utf8'),'OK');
 const persisted=f.durable();assert.equal(persisted.schedules[0].occurrence.planId,p.id);
 await f.r.shutdown();const resumed=new LocalRuntime({store:f.store,stateDir:f.dir,providers:async()=>[],createWorker:()=>{throw Error('Real Provider forbidden');}});t.after(()=>resumed.shutdown());await resumed.init();assert.equal(resumed.view().schedules.length,1);assert.equal(resumed.view().schedules[0].occurrence.status,'VERIFIED');
});
test('changed real input and revoked project grants pause automatic dispatch and preserve source',async t=>{
 const f=await verified(t);let at=new Date(2026,10,18,8).getTime();const s=f.r.schedules;s.timers=false;s.clock=()=>at;
 const q=await s.prepare({projectId:f.project.id,workflowId:f.saved.id,rule:'DAILY',time:'09:00',weekday:null,maxRuns:2});const a=await s.create({quoteId:q.quoteId,confirmed:true});
 await fs.writeFile(path.join(f.dir,'answer.txt'),'changed-by-user');at=Date.parse(a.nextRunAt);await s.tick();assert.equal(f.workers.length,1);assert.equal(s.list()[0].state,'ATTENTION');assert.equal(await fs.readFile(path.join(f.dir,'answer.txt'),'utf8'),'changed-by-user');
 await assert.rejects(()=>s.resume({scheduleId:a.id,revision:s.list()[0].revision,confirmed:true}));
});
test('a cancelled shutdown restores one scheduler timer without dispatching past a live process',async t=>{
 const f=await verified(t),s=f.r.schedules;let at=new Date(2026,10,18,8).getTime();s.clock=()=>at;
 const q=await s.prepare({projectId:f.project.id,workflowId:f.saved.id,rule:'DAILY',time:'09:00',weekday:null,maxRuns:2});const a=await s.create({quoteId:q.quoteId,confirmed:true}),stop=f.r.stop;
 f.r.active.set('synthetic-alive',{worker:{send(){}}});f.r.stop=async()=>{throw Error('SYNTHETIC_STOP_NOT_CONFIRMED');};
 try{await assert.rejects(()=>f.r.shutdown());assert.equal(f.r.closed,false);assert.equal(s.stopped,false);assert.ok(s.timer);const timer=s.timer;s.resumeService();assert.equal(s.timer,timer);at=Date.parse(a.nextRunAt);await s.tick();assert.equal(f.workers.length,1);}
 finally{f.r.active.delete('synthetic-alive');f.r.stop=stop;}
});
