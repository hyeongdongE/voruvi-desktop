const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path');
const {verified}=require('./repeat-fixture.cjs'),inputs=require('../local-schedule-inputs.cjs');
const config=f=>({projectId:f.project.id,workflowId:f.saved.id,rule:'DAILY',time:'09:00',weekday:null,maxRuns:2});
test('explicit CSV values can change, each run copies current bytes before verification and rechecks before dispatch',async t=>{
 const f=await verified(t,{git:true}),s=f.r.schedules;let at=new Date(2026,10,18,8).getTime();s.clock=()=>at;s.timers=false;
 const original=path.join(f.dir,'data/orders.csv'),grant=structuredClone(f.r.project(f.project.id).workflow);
 const selection=await s.selectInputs(config(f),[original]),q=await s.prepare({...config(f),inputSelectionId:selection.id}),a=await s.create({quoteId:q.quoteId,confirmed:true});
 await fs.writeFile(original,'order,amount\nB,20\nC,30\n');
 const current=await s.check(s.get(a.id));assert.notEqual(current.stamp,q.stamp);assert.equal(current.ruleStamp,q.ruleStamp);
 at=Date.parse(a.nextRunAt);await s.tick();await f.wait(()=>{const p=f.r.data.plans.find(p=>p.id===s.get(a.id).occurrence?.planId);if(p?.state==='FAILED')throw Error(p.error);return f.workers.length===2;});
 const p=f.r.composition.plan(s.get(a.id).occurrence.planId),session=f.r.session(p.tasks[0].sessionId);
 assert.notEqual(session.cwd,f.dir);assert.equal(await fs.readFile(path.join(session.cwd,'data/orders.csv'),'utf8'),'order,amount\nB,20\nC,30\n');
 assert.equal(f.r.composition.approvalCurrent(p),true);assert.ok(p.tasks[0].sourceBaseline.files.some(v=>v.path==='data/orders.csv'&&v.sha256===p.workflow.schedule.inputFiles[0].sha256));
 await f.finish(1);await f.wait(()=>p.state==='COMPLETED'&&!f.r.composition.verifier.operations.size);await s.tick();assert.equal(s.get(a.id).occurrence.status,'VERIFIED');
 await fs.writeFile(original,'order,amount\nD,40\n');at=Date.parse(s.get(a.id).nextRunAt);await s.tick();await f.wait(()=>f.workers.length===3);
 const next=f.r.composition.plan(s.get(a.id).occurrence.planId),nextSession=f.r.session(next.tasks[0].sessionId);assert.equal(await fs.readFile(path.join(nextSession.cwd,'data/orders.csv'),'utf8'),'order,amount\nD,40\n');
 await fs.writeFile(original,'order,amount\nE,50\n');await assert.rejects(()=>s.beforeDispatch(nextSession));
 assert.deepEqual(f.r.project(f.project.id).workflow,grant);assert.equal(await fs.readFile(original,'utf8'),'order,amount\nE,50\n');
});
test('schema changes, code changes, ignored inputs and editable CSV scope never dispatch automatically',async t=>{
 const f=await verified(t,{git:true}),s=f.r.schedules;s.timers=false;let at=new Date(2026,10,18,8).getTime();s.clock=()=>at;
 const original=path.join(f.dir,'data/orders.csv'),selection=await s.selectInputs(config(f),[original]),q=await s.prepare({...config(f),inputSelectionId:selection.id});
 await fs.writeFile(original,'order,amount\nB,not-a-number\n');await assert.rejects(()=>s.create({quoteId:q.quoteId,confirmed:true}));
 await fs.writeFile(original,'renamed,amount\nB,20\n');await assert.rejects(()=>s.create({quoteId:q.quoteId,confirmed:true}));
 await fs.writeFile(original,'order,amount\nA,10\n');const a=await s.create({quoteId:q.quoteId,confirmed:true});
 await fs.appendFile(path.join(f.dir,'check.cjs'),'\n// changed rule');at=Date.parse(a.nextRunAt);await s.tick();assert.equal(s.get(a.id).state,'ATTENTION');assert.equal(f.workers.length,1);
 await assert.rejects(()=>inputs.observe(f.r,f.project.id,f.dir,['data/orders.csv'],['data/**']));
 await fs.writeFile(path.join(f.dir,'.gitignore'),'ignored.csv\n');await fs.writeFile(path.join(f.dir,'ignored.csv'),'order,amount\nA,10\n');await assert.rejects(()=>s.selectInputs(config(f),[path.join(f.dir,'ignored.csv')]));
 for(const names of [['../private.csv'],['.env.csv'],['data/*.csv'],['data/orders.csv','data/ORDERS.csv']])assert.throws(()=>inputs.paths(names));
});
test('nonisolated input schedules and external or hardlinked files are rejected',async t=>{
 const f=await verified(t),s=f.r.schedules;await fs.writeFile(path.join(f.dir,'data.csv'),'id,value\nA,1\n');await assert.rejects(()=>s.selectInputs(config(f),[path.join(f.dir,'data.csv')]));
 const g=await verified(t,{git:true});await fs.link(path.join(g.dir,'data/orders.csv'),path.join(g.dir,'linked.csv'));await assert.rejects(()=>g.r.schedules.selectInputs(config(g),[path.join(g.dir,'linked.csv')]));await assert.rejects(()=>g.r.schedules.selectInputs(config(g),[path.join(f.dir,'data.csv')]));
});
test('a rule edit during final persistence stops the dispatch and retains the changed original',async t=>{
 const f=await verified(t,{git:true}),s=f.r.schedules;s.timers=false;let at=new Date(2026,10,18,8).getTime();s.clock=()=>at;
 const selection=await s.selectInputs(config(f),[path.join(f.dir,'data/orders.csv')]),q=await s.prepare({...config(f),inputSelectionId:selection.id}),a=await s.create({quoteId:q.quoteId,confirmed:true});
 const persist=f.r.persist.bind(f.r);let injected=false;
 f.r.persist=async()=>{await persist();if(!injected&&f.r.data.sessions.some(v=>v.state==='STARTING'&&f.r.data.plans.find(p=>p.id===v.planId)?.workflow?.schedule)){injected=true;await fs.appendFile(path.join(f.dir,'check.cjs'),'\n// user changed this before dispatch');}};
 at=Date.parse(a.nextRunAt);await s.tick();await f.wait(()=>f.r.data.plans.some(p=>p.workflow?.schedule&&p.state==='FAILED'));await s.tick();
 assert.equal(injected,true);assert.equal(f.workers.length,1);assert.equal(s.get(a.id).state,'ATTENTION');assert.match(await fs.readFile(path.join(f.dir,'check.cjs'),'utf8'),/user changed/);
});
test('HEAD checkout cannot silently omit approved ignored sources; newly selected untracked CSV remains supported',async t=>{
 const f=await verified(t,{git:true,allowedChanges:['answer.txt','ignored.csv']}),s=f.r.schedules;s.timers=false;
 const check=path.join(f.dir,'check.cjs'),before=await fs.readFile(check);
 await fs.appendFile(check,'\n// local uncommitted change');await assert.rejects(()=>s.selectInputs(config(f),[path.join(f.dir,'data/orders.csv')]));await fs.writeFile(check,before);
 const other=path.join(f.dir,'unselected.txt');await fs.writeFile(other,'untracked data');await assert.rejects(()=>s.selectInputs(config(f),[path.join(f.dir,'data/orders.csv')]));await fs.unlink(other);
 await fs.writeFile(path.join(f.dir,'ignored.csv'),'order,amount\nA,10\n');
 await assert.rejects(()=>s.selectInputs(config(f),[path.join(f.dir,'data/orders.csv')]));assert.equal(f.workers.length,1);
 await fs.unlink(path.join(f.dir,'ignored.csv'));
 const extra=path.join(f.dir,'data/new.csv');await fs.writeFile(extra,'order,amount\nX,90\n');
 const selection=await s.selectInputs(config(f),[extra]),q=await s.prepare({...config(f),inputSelectionId:selection.id}),a=await s.create({quoteId:q.quoteId,confirmed:true});s.clock=()=>Date.parse(a.nextRunAt);
 await s.tick();await f.wait(()=>{const p=f.r.data.plans.find(p=>p.workflow?.schedule);if(p?.state==='FAILED')throw Error(p.error);return f.workers.length===2;});
 const p=f.r.composition.plan(s.get(a.id).occurrence.planId);assert.equal(await fs.readFile(path.join(Object.values(p.bindings)[0],'data/new.csv'),'utf8'),'order,amount\nX,90\n');assert.equal(await fs.readFile(extra,'utf8'),'order,amount\nX,90\n');
});
