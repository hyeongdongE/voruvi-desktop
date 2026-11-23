const test=require('node:test'),assert=require('node:assert/strict'),{EventEmitter}=require('node:events'),fs=require('node:fs/promises'),path=require('node:path'),os=require('node:os');
const {LocalRuntime}=require('../local-runtime.cjs'),{codexUsage,claudeUsage}=require('../local-usage.cjs');
async function fixture(t){
 const folder=await fs.mkdtemp(path.join(os.tmpdir(),'Usage 한글 '));t.after(()=>fs.rm(folder,{recursive:true,force:true}));let revision=0,value={projects:[],sessions:[],worktrees:[],plans:[]};const workers=[];
 const store=async(method,p={})=>{if(method==='local.state.read')return {revision,value:structuredClone(value)};assert.equal(p.revision,revision);value=structuredClone(p.value);return {revision:++revision};};
 const options={store,stateDir:folder,usageEvidence:'SYNTHETIC',providers:async()=>['codex','claude'].map(provider=>({provider,available:true,authenticated:true,authMethod:'API_KEY',path:'FAKE'})),createWorker:()=>{const w=new EventEmitter();w.send=()=>{};workers.push(w);return w;}};
 const restart=async()=>{let saved=await store('local.state.read');const copy=async(method,p)=>method==='local.state.read'?structuredClone(saved):(saved={revision:p.revision+1,value:structuredClone(p.value)});const r=new LocalRuntime({...options,store:copy});await r.init();return r;};
 const r=new LocalRuntime(options);await r.init();const p=await r.addProject(folder);t.after(async()=>{for(const w of workers)w.emit('exit',0);await r.idle();});return {r,p,workers,options,folder,restart};
}
const usage=(thread='t',turn='v',input=100)=>codexUsage({threadId:thread,turnId:turn,tokenUsage:{total:{inputTokens:input,cachedInputTokens:20,cacheWriteInputTokens:0,outputTokens:10}}});
async function start(f,project=f.p,provider='codex'){const s=await f.r.createSession({projectId:project.id,provider});s.planId='plan';s.planTaskId='task';await f.r.send({sessionId:s.id,text:'SYNTHETIC',consent:true});return s;}

test('diagnostics follow owned Attempt through IPC, duplicate/foreign/old workers and restart without changing usage',async t=>{
 const D=require('../local-diagnostics.cjs'),f=await fixture(t),s=await start(f),w=f.workers[0];w.emit('message',{kind:'identity',providerSessionId:'t'});w.emit('message',usage());
 const e=D.codex({method:'item/completed',params:{threadId:'t',turnId:'v',item:{id:'i',type:'commandExecution',command:'PRIVATE command',aggregatedOutput:'PRIVATE output',status:'completed',exitCode:0}}});
 w.emit('message',e);w.emit('message',e);w.emit('message',{...e,eventId:D.hash('foreign'),providerSessionId:'foreign'});await f.r.idle();
 const u=s.usageRuns[0],tool=u.diagnostics.events.filter(e=>e.stage==='TOOL');assert.equal(tool.length,1);assert.equal(tool[0].attemptId,s.runId);assert.equal(tool[0].executionId,'v');assert.equal(tool[0].taskId,'task');assert.equal(u.totals.totalInputTokens,100);assert.doesNotMatch(JSON.stringify(u.diagnostics),/PRIVATE/);
 w.emit('message',{kind:'terminal',status:'COMPLETED'});w.emit('exit',0);await f.r.idle();const restored=await f.restart();assert.deepEqual(restored.session(s.id).usageRuns[0].diagnostics,u.diagnostics);
 await f.r.send({sessionId:s.id,text:'RESUME',consent:true});w.emit('message',{...e,eventId:D.hash('old worker')});await f.r.idle();assert.equal(s.usageRuns[1].diagnostics.events.some(x=>x.stage==='TOOL'),false);
});

test('built context is bound to new run and delivered byte-for-byte with content-free metadata',async t=>{
 const D=require('../local-diagnostics.cjs'),f=await fixture(t),s=await f.r.createSession({projectId:f.p.id,provider:'codex'}),sent=[],text='PRIVATE current goal\n\nPRIVATE warm';
 const envelope=D.context('PRIVATE current goal','PRIVATE warm','initial');f.r.createWorker=()=>{const w=new EventEmitter();w.send=m=>sent.push(m);f.workers.push(w);return w;};
 await f.r.send({sessionId:s.id,text,consent:true,diagnosticContext:envelope});const rows=s.usageRuns[0].diagnostics.events;
 assert.equal(sent[0].text,text);assert.equal(Object.hasOwn(sent[0],'diagnosticContext'),false);assert.equal(rows.find(e=>e.stage==='CONTEXT').resultHash,rows.find(e=>e.stage==='DELIVERY').resultHash);assert.equal(rows.find(e=>e.stage==='CONTEXT').attemptId,s.runId);assert.doesNotMatch(JSON.stringify(rows),/PRIVATE/);
});

test('worker startup failure never records a context as dispatched',async t=>{
 const f=await fixture(t),s=await f.r.createSession({projectId:f.p.id,provider:'codex'});f.r.createWorker=()=>{throw Error('TEST worker unavailable');};await assert.rejects(()=>f.r.send({sessionId:s.id,text:'SYNTHETIC',consent:true}));assert.equal(s.usageRuns[0].diagnostics.events.some(e=>e.stage==='DELIVERY'),false);
});
test('worker usage persists by run and task, duplicates and late telemetry do not alter terminal; restart restores',async t=>{
 const f=await fixture(t),s=await start(f),w=f.workers[0];w.emit('message',{kind:'identity',providerSessionId:'t'});w.emit('message',usage());w.emit('message',usage());w.emit('message',{kind:'terminal',status:'COMPLETED',providerSessionId:'FOREIGN'});await f.r.idle();assert.equal(s.providerSessionId,'t');w.emit('message',usage('t','v',120));await f.r.idle();assert.equal(s.state,'COMPLETED');assert.equal(s.usageRuns[0].totals.totalInputTokens,120);assert.equal(s.usageRuns[0].result,'COMPLETED');w.emit('exit',0);await f.r.idle();
 const before=(await f.r.snapshot()).usage;assert.equal(before.tasks[0].totals.totalInputTokens,120);const restarted=await f.restart();assert.deepEqual((await restarted.snapshot()).usage,before);assert.deepEqual(restarted.session(s.id).usageRuns,s.usageRuns);
 await f.r.send({sessionId:s.id,text:'RESUME',consent:true});w.emit('message',usage('t','old',999));f.workers[1].emit('message',usage('t','next',150));f.workers[1].emit('exit',1);await f.r.idle();assert.equal(s.usageRuns[1].totals.totalInputTokens,30);assert.equal(s.usageRuns[1].result,'FAILED');assert.equal((await f.r.snapshot()).usage.tasks[0].totals.totalInputTokens,150);
});
test('parallel sessions, missing telemetry, interrupted startup restore and foreign IDs remain separate',async t=>{
 const f=await fixture(t),a=await start(f);const dir=path.join(f.folder,'other');await fs.mkdir(dir);const p=await f.r.addProject(dir),b=await start(f,p,'claude');f.workers[0].emit('message',usage());f.workers[0].emit('message',usage('foreign','v',999));f.workers[1].emit('message',claudeUsage({type:'result',session_id:'c',num_turns:2,modelUsage:{m:{inputTokens:5,cacheReadInputTokens:10,cacheCreationInputTokens:0,outputTokens:2}}},'2.1.276'));await f.r.idle();
 assert.equal(a.usageRuns[0].totals.totalInputTokens,100);assert.equal(b.usageRuns[0].totals.totalInputTokens,15);const restarted=await f.restart();assert.equal(restarted.session(a.id).usageRuns[0].result,'RECOVERABLE');assert.equal(restarted.session(a.id).usageRuns[0].totals.totalInputTokens,100);
 f.workers[0].emit('exit',0);f.workers[1].emit('exit',0);await f.r.idle();const c=await start(f);f.workers[2].emit('message',{kind:'terminal',status:'COMPLETED'});f.workers[2].emit('exit',0);await f.r.idle();assert.equal(c.state,'COMPLETED');assert.equal(c.usageRuns[0].totals.outputTokens,'UNKNOWN');assert.equal((await f.r.snapshot()).usage.totals.totalInputTokens,'UNKNOWN');
});
test('explicit Claude reset transitions only the owned run and survives a crash before result',async t=>{
 const f=await fixture(t),s=await start(f,f.p,'claude'),w=f.workers[0];w.emit('message',{kind:'identity',providerSessionId:'old'});w.emit('message',{kind:'usage-reset',providerSessionId:'old',newProviderSessionId:'new'});w.emit('message',claudeUsage({type:'result',session_id:'new',uuid:'after-reset',modelUsage:{m:{inputTokens:5,cacheReadInputTokens:0,cacheCreationInputTokens:0,outputTokens:1}}},'2.1.277'));await f.r.idle();assert.equal(s.providerSessionId,'new');assert.equal(s.usageRuns[0].totals.totalInputTokens,'UNKNOWN');assert.equal(s.usageRuns[0].snapshots[0].providerSessionId,'new');const restored=await f.restart();assert.equal(restored.session(s.id).providerSessionId,'new');assert.equal(restored.session(s.id).state,'RECOVERABLE');
});
