const test=require('node:test'),assert=require('node:assert/strict');
const {LocalSchedules,nextOccurrence,validateRule}=require('../local-schedules.cjs');
function fixture(){
 let time=new Date(2026,10,18,8,0).getTime(),dispatches=0,writes=0;const stamp='a'.repeat(64),g={id:'g',version:1,provider:'codex',permission:'MANUAL',consent:true},source={id:'source',projectId:'p',permission:'MANUAL',workflow:{grantId:'g'},approval:{authorization:{grantId:'g'}}};
 const r={data:{projects:[{id:'p',name:'Synthetic',workflow:g}],sessions:[],plans:[source],reusableRequests:[{id:'w',projectId:'p',name:'Verified method'}]},active:new Map(),maxConcurrent:4,closed:false,init:async()=>{},project:id=>{assert.equal(id,'p');return r.data.projects[0];},persist:async()=>{writes++;},broadcast:()=>{},prepareReusable:async()=>({projectId:'p',workflowId:'w',name:'Verified method',sourcePlanId:'source',text:'Check current files',executionMode:'AUTO',provider:'codex',stamp,allowedChanges:[],suggestedLimits:{maxProviderRequests:2,maxRework:1}})};
 r.composition={workflowGrant:()=>g,approvalCurrent:()=>true,plan:id=>r.data.plans.find(p=>p.id===id),start:async payload=>{const p={id:'run-'+(++dispatches),projectId:'p',state:'RUNNING',permission:payload.permission,executionLimits:payload.executionLimits,workflow:{grantId:'g'},uiStartId:payload.uiStartId};s.attach(p,payload.scheduleContext);r.data.plans.push(p);await r.persist();return structuredClone(p);}};
 const s=new LocalSchedules(r,{clock:()=>time,zone:()=> 'TEST_ZONE',timers:false,verifiedResult:p=>p.verified===true});r.schedules=s;
 return {r,s,g,source,stamp,setTime:t=>{time=t;},now:()=>time,dispatches:()=>dispatches,writes:()=>writes,prepare:extra=>s.prepare({projectId:'p',workflowId:'w',rule:'DAILY',time:'09:00',weekday:null,maxRuns:2,...extra})};
}
test('daily/weekly calendar is strictly future and validates local-clock configuration',()=>{
 const at=new Date(2026,10,18,9,0).getTime();assert.equal(new Date(nextOccurrence(at,{rule:'DAILY',time:'09:00',weekday:null})).getDate(),19);
 const next=new Date(nextOccurrence(at,{rule:'WEEKLY',time:'09:00',weekday:3}));assert.equal(next.getDay(),3);assert.equal(next.getDate(),25);
 for(const value of [{rule:'DAILY',time:'24:00',weekday:null},{rule:'WEEKLY',time:'09:00',weekday:true},{rule:'DAILY',time:'09:00',weekday:1},{rule:'CRON',time:'09:00',weekday:null}])assert.throws(()=>validateRule(value));
});
test('prepare is read only; explicit confirmation is required; double creation is idempotent and remains free',async()=>{
 const f=fixture(),before=structuredClone(f.r.data),q=await f.prepare();assert.deepEqual(f.r.data,before);assert.equal(f.writes(),0);assert.equal(f.dispatches(),0);
 await assert.rejects(()=>f.s.create({quoteId:q.quoteId,confirmed:false}));const a=await f.s.create({quoteId:q.quoteId,confirmed:true}),b=await f.s.create({quoteId:q.quoteId,confirmed:true});assert.equal(a.id,b.id);assert.equal(f.r.data.schedules.length,1);assert.equal(f.dispatches(),0);assert.deepEqual(f.g,before.projects[0].workflow);
});
test('due reservation persists first; concurrent ticks dispatch once; run and total limits are pinned',async()=>{
 const f=fixture(),q=await f.prepare(),a=await f.s.create({quoteId:q.quoteId,confirmed:true});f.setTime(Date.parse(a.nextRunAt));let durable=false;const persist=f.r.persist;f.r.persist=async()=>{await persist();durable=f.r.data.schedules[0].occurrence?.status==='RESERVED'||durable;};const start=f.r.composition.start;f.r.composition.start=async p=>{assert.equal(durable,true);assert.deepEqual(p.executionLimits,{maxProviderRequests:2,maxRework:1});return start(p);};
 await Promise.all([f.s.tick(),f.s.tick(),f.s.tick()]);assert.equal(f.dispatches(),1);assert.equal(f.r.data.schedules[0].attempts,1);assert.ok(f.r.data.plans[1].workflow.schedule);assert.equal(f.r.data.schedules[0].occurrence.planId,'run-1');
 f.r.data.plans[1].state='COMPLETED';f.r.data.plans[1].verified=true;await f.s.tick();const after=f.r.data.schedules[0];assert.equal(after.occurrence.status,'VERIFIED');f.setTime(Date.parse(after.nextRunAt));await f.s.tick();assert.equal(f.dispatches(),2);f.r.data.plans[2].state='COMPLETED';f.r.data.plans[2].verified=true;await f.s.tick();assert.equal(f.r.data.schedules[0].state,'FINISHED');await f.s.tick();assert.equal(f.dispatches(),2);
});
test('pause/resume binds revision and never replays missed time',async()=>{
 const f=fixture(),q=await f.prepare(),a=await f.s.create({quoteId:q.quoteId,confirmed:true});await f.s.pause({scheduleId:a.id,revision:a.revision});await assert.rejects(()=>f.s.pause({scheduleId:a.id,revision:a.revision}));f.setTime(Date.parse(a.nextRunAt)+86400000);await f.s.tick();assert.equal(f.dispatches(),0);const paused=f.r.data.schedules[0];await f.s.resume({scheduleId:a.id,revision:paused.revision,confirmed:true});assert.ok(Date.parse(f.r.data.schedules[0].nextRunAt)>f.now());assert.equal(f.dispatches(),0);
});
test('archive preserves receipts, frees only live capacity and restores paused without dispatch',async()=>{
 const f=fixture(),q=await f.prepare(),a=await f.s.create({quoteId:q.quoteId,confirmed:true});
 await assert.rejects(()=>f.s.archive({scheduleId:a.id,revision:a.revision}));
 await f.s.pause({scheduleId:a.id,revision:a.revision});const before=structuredClone(f.s.get(a.id));
 await f.s.archive({scheduleId:a.id,revision:before.revision});assert.equal(f.s.get(a.id).state,'ARCHIVED');assert.deepEqual(f.s.get(a.id).history,before.history);
 await assert.rejects(()=>f.s.pause({scheduleId:a.id,revision:f.s.get(a.id).revision}));await assert.rejects(()=>f.s.unarchive({scheduleId:a.id,revision:before.revision}));
 f.s.restore();await f.s.tick();assert.equal(f.dispatches(),0);await f.s.unarchive({scheduleId:a.id,revision:f.s.get(a.id).revision});assert.equal(f.s.get(a.id).state,'PAUSED');assert.equal(f.s.get(a.id).reasonCode,'RESTORED_PAUSED');assert.equal(f.s.get(a.id).archivedAt,undefined);assert.equal(f.dispatches(),0);
 f.r.data.schedules=Array.from({length:20},(_,i)=>({...structuredClone(before),id:'active'+i}));await assert.rejects(()=>f.prepare());
 f.r.data.schedules[0].state='ARCHIVED';assert.ok(await f.prepare());
 f.r.data.schedules=Array.from({length:200},(_,i)=>({...structuredClone(before),id:'old'+i,state:'ARCHIVED'}));await assert.rejects(()=>f.prepare());
});
test('archive rejects running, unknown binding, previous live processes and unfinished verification',async()=>{
 const f=fixture(),q=await f.prepare(),a=await f.s.create({quoteId:q.quoteId,confirmed:true});f.setTime(Date.parse(a.nextRunAt));await f.s.tick();await f.s.pause({scheduleId:a.id,revision:f.s.get(a.id).revision});
 await assert.rejects(()=>f.s.archive({scheduleId:a.id,revision:f.s.get(a.id).revision}));f.r.data.plans[1].state='COMPLETED';f.r.data.plans[1].verified=true;await f.s.tick();
 f.r.data.sessions.push({id:'previous',projectId:'p',previousProcessAlive:true});await assert.rejects(()=>f.s.archive({scheduleId:a.id,revision:f.s.get(a.id).revision}));f.r.data.sessions=[];
 f.r.composition.verifier={operations:new Set(['pending'])};await assert.rejects(()=>f.s.archive({scheduleId:a.id,revision:f.s.get(a.id).revision}));f.r.composition.verifier.operations.clear();
 const snapshot=structuredClone(f.s.get(a.id).occurrence);await f.s.archive({scheduleId:a.id,revision:f.s.get(a.id).revision});assert.deepEqual(f.s.get(a.id).occurrence,snapshot);
});
test('changed stamp, grant, unsupported FULL_ACCESS source or time zone do not acquire automatic authority',async()=>{
 for(const mutation of ['stamp','grant','zone']){const f=fixture(),q=await f.prepare(),a=await f.s.create({quoteId:q.quoteId,confirmed:true});f.setTime(Date.parse(a.nextRunAt));if(mutation==='stamp'){const prepare=f.r.prepareReusable;f.r.prepareReusable=async()=>({...await prepare(),stamp:'b'.repeat(64)});}if(mutation==='grant')f.g.id='changed';if(mutation==='zone')f.s.zone=()=> 'OTHER_ZONE';await f.s.tick();assert.equal(f.dispatches(),0);assert.equal(f.r.data.schedules[0].state,'ATTENTION');}
 const f=fixture();f.source.permission='FULL_ACCESS';await assert.rejects(()=>f.prepare());assert.equal(f.dispatches(),0);
});
test('restart pauses uncertain occurrences; missed slots and busy projects never catch up',async()=>{
 const f=fixture(),q=await f.prepare(),a=await f.s.create({quoteId:q.quoteId,confirmed:true});f.setTime(Date.parse(a.nextRunAt));await f.s.tick();f.s.restore();assert.equal(f.r.data.schedules[0].state,'ATTENTION');await f.s.tick();assert.equal(f.dispatches(),1);
 const b=fixture(),qb=await b.prepare(),ab=await b.s.create({quoteId:qb.quoteId,confirmed:true});b.setTime(Date.parse(ab.nextRunAt)+3600000);b.s.restore();await b.s.tick();assert.equal(b.dispatches(),0);assert.ok(Date.parse(b.r.data.schedules[0].nextRunAt)>b.now());
});
test('storage failures, DRAFT outputs, unavailable capacity and unverified results fail closed without retry',async()=>{
 for(const kind of ['storage','draft','capacity','unverified']){const f=fixture(),q=await f.prepare(),a=await f.s.create({quoteId:q.quoteId,confirmed:true});f.setTime(Date.parse(a.nextRunAt));if(kind==='storage')f.r.persist=async()=>{throw Error('disk');};if(kind==='draft'){const start=f.r.composition.start;f.r.composition.start=async p=>{const r=await start(p);f.r.data.plans.at(-1).state='DRAFT';return {...r,state:'DRAFT'};};}if(kind==='capacity')f.r.data.plans=Array.from({length:190},(_,i)=>({id:'old'+i})).concat(f.source);await f.s.tick().catch(()=>{});if(kind==='unverified'){f.r.data.plans.at(-1).state='COMPLETED';await f.s.tick();}assert.equal(f.r.data.schedules[0].state,'ATTENTION');assert.ok(f.dispatches()<=1);const count=f.dispatches();await f.s.tick().catch(()=>{});assert.equal(f.dispatches(),count);}
});
test('a surviving previous process blocks resume and due dispatch; reciprocal plan evidence cannot be swapped',async()=>{
 const f=fixture(),q=await f.prepare(),a=await f.s.create({quoteId:q.quoteId,confirmed:true});f.setTime(Date.parse(a.nextRunAt));await f.s.tick();f.s.restore();f.r.data.plans[1].state='PAUSED';f.r.data.sessions.push({id:'old',projectId:'p',planId:'run-1',previousProcessAlive:true});
 await assert.rejects(()=>f.s.resume({scheduleId:a.id,revision:f.s.list()[0].revision,confirmed:true}));await f.s.tick();assert.equal(f.dispatches(),1);
 f.r.data.sessions[0].previousProcessAlive=false;await f.s.resume({scheduleId:a.id,revision:f.s.list()[0].revision,confirmed:true});assert.equal(f.dispatches(),1);
 f.r.data.sessions.push({id:'nested-old',projectId:'other-project',cwd:'C:/parent/nested',previousProcessAlive:true});await assert.rejects(()=>f.prepare());f.setTime(Date.parse(f.s.list()[0].nextRunAt));await f.s.tick();assert.equal(f.dispatches(),1);assert.equal(f.s.list()[0].state,'ATTENTION');
 const g=fixture(),qg=await g.prepare(),ag=await g.s.create({quoteId:qg.quoteId,confirmed:true});g.setTime(Date.parse(ag.nextRunAt));await g.s.tick();g.r.data.plans.push({id:'unrelated',state:'COMPLETED',verified:true});g.s.list()[0].occurrence.planId='unrelated';await g.s.tick();assert.equal(g.s.list()[0].state,'ATTENTION');assert.equal(g.s.list()[0].occurrence.status,'NEEDS_REVIEW');await assert.rejects(()=>g.s.resume({scheduleId:ag.id,revision:g.s.list()[0].revision,confirmed:true}));assert.equal(g.dispatches(),1);
});
test('the app timer dispatches a due slot once, stops on halt, and skips busy or late slots',async t=>{
 t.mock.timers.enable({apis:['setTimeout']});const f=fixture();f.s.timers=true;const q=await f.prepare(),a=await f.s.create({quoteId:q.quoteId,confirmed:true});f.setTime(Date.parse(a.nextRunAt));t.mock.timers.tick(30000);await f.s.pending;assert.equal(f.dispatches(),1);await f.s.halt();t.mock.timers.tick(60000);await f.s.pending;assert.equal(f.dispatches(),1);
 for(const kind of ['busy','late']){const b=fixture(),qb=await b.prepare(),ab=await b.s.create({quoteId:qb.quoteId,confirmed:true});b.setTime(Date.parse(ab.nextRunAt)+(kind==='late'?3600000:0));if(kind==='busy')b.r.active.set('other',{});await b.s.tick();assert.equal(b.dispatches(),0);assert.ok(Date.parse(b.s.list()[0].nextRunAt)>b.now());assert.equal(b.s.list()[0].attempts,0);}
});
