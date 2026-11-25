const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),{fixture}=require('./workflow-fixture.cjs');
async function completed(f,i=0){await f.wait(()=>f.workers.length>i);await f.finish(i);await f.wait(()=>f.r.composition.list().at(-1).checks.tasks.one?.current);await f.r.composition.idle();}
test('direct handoff creates a new unapproved session in the same working folder and rejects duplicate or late links',async t=>{
 const f=await fixture(t),{groups,handoffSource}=require('../renderer/local-conversations.js');
 const first=await f.r.createSession({projectId:f.project.id,provider:'codex'});first.state='COMPLETED';first.runId='old-run';first.providerSessionId='old-provider-id';await f.r.persist();
 const source=handoffSource(f.r.data,f.project.id,{sessionId:first.id});
 const payload={projectId:f.project.id,provider:'claude',handoff:{sessionId:first.id,stamp:source.stamp}};
 await assert.rejects(()=>f.r.createSession({...payload,handoff:{...payload.handoff,stamp:'old'}}),/바뀌었어요/);
 await assert.rejects(()=>f.r.createSession({...payload,provider:'codex'}),/바뀌었어요/);
 const [accepted,duplicate]=await Promise.allSettled([f.r.createSession(payload),f.r.createSession(payload)]);
 assert.equal(accepted.status,'fulfilled');assert.equal(duplicate.status,'rejected');
 const child=accepted.value;assert.equal(child.cwd,first.cwd);assert.equal(child.providerSessionId,null);assert.equal(child.approval,null);assert.equal(f.workers.length,0);
 assert.equal(groups(f.r.data,f.project.id).length,1);assert.equal(first.providerSessionId,'old-provider-id');
 await assert.rejects(()=>f.r.createSession(payload));assert.equal(f.r.data.sessions.length,2);
 await assert.rejects(()=>f.r.send({sessionId:child.id,text:'handed off request',consent:false}),/먼저 확인/);
 await assert.rejects(()=>f.r.send({sessionId:first.id,text:'old branch',consent:true}),/인계가 끝났어요/);
 assert.equal(f.workers.length,0);
 const {LocalRuntime}=require('../local-runtime.cjs');await f.r.shutdown();
 const next=new LocalRuntime({store:f.r.store,stateDir:f.dir,providers:f.r.providerReader,createWorker:f.r.createWorker});t.after(()=>next.shutdown());
 await next.init();assert.equal(groups(next.data,f.project.id)[0].session.id,child.id);assert.equal(next.session(first.id).providerSessionId,'old-provider-id');
});
test('team handoff retains original plan evidence and prior project permission',async t=>{
 const f=await fixture(t),{groups,handoffSource}=require('../renderer/local-conversations.js');
 await f.configure();const started=await f.start();await completed(f);
 const source=handoffSource(f.r.data,f.project.id,{planId:started.id}),before=structuredClone(f.r.composition.plan(started.id)),grant=structuredClone(f.project.workflow);
 const next=await f.r.createSession({projectId:f.project.id,provider:'claude',handoff:{planId:started.id,stamp:source.stamp}});
 assert.equal(groups(f.r.data,f.project.id)[0].handoffSessions[0].id,next.id);
 assert.equal(next.cwd,f.dir);assert.deepEqual(f.r.composition.plan(started.id),before);assert.deepEqual(f.project.workflow,grant);assert.equal(f.workers.length,1);
 await assert.rejects(()=>f.start({continuePlanId:started.id}),/최신 대화/);
});
test('switching providers keeps separate explicit project grants and scoped revocation preserves the other AI',async t=>{
 const f=await fixture(t);await f.configure();const codex=f.r.composition.workflowGrant(f.project.id,'codex');
 assert.throws(()=>f.r.composition.workflowGrant(f.project.id,'claude',codex.id));
 await f.r.configureWorkflow({projectId:f.project.id,provider:'claude',permission:'MANUAL',consent:true});
 const claude=f.r.composition.workflowGrant(f.project.id,'claude');assert.equal(claude.permission,'MANUAL');assert.notEqual(claude.id,codex.id);
 assert.equal(f.r.composition.workflowGrant(f.project.id,'codex',codex.id).permission,codex.permission);
 assert.throws(()=>f.r.composition.workflowGrant(f.project.id,'claude',codex.id));
 await f.r.configureWorkflow({projectId:f.project.id,provider:'claude',revoke:true});
 assert.throws(()=>f.r.composition.workflowGrant(f.project.id,'claude',claude.id));
 assert.equal(f.r.composition.workflowGrant(f.project.id,'codex',codex.id).id,codex.id);
 await f.r.configureWorkflow({projectId:f.project.id,revoke:true});
 for(const provider of ['codex','claude'])assert.throws(()=>f.r.composition.workflowGrant(f.project.id,provider));
 await f.r.configureWorkflow({projectId:f.project.id,provider:'codex',permission:'MANUAL',consent:true});
 assert.throws(()=>f.r.composition.workflowGrant(f.project.id,'claude'));
});
test('handoff IPC accepts one source reference and rejects client-controlled authority or paths',()=>{
 const {validateAction}=require('../security.cjs'),request={projectId:'p',provider:'claude'},valid={sessionId:'s',stamp:'current'};
 assert.doesNotThrow(()=>validateAction('local.session.create',{...request,handoff:valid}));
 for(const handoff of [{...valid,planId:'p'},{...valid,cwd:'C:/OTHER'},{...valid,permission:'FULL_ACCESS'},{stamp:'current'},{...valid,stamp:123}])assert.throws(()=>validateAction('local.session.create',{...request,handoff}));
 assert.throws(()=>validateAction('local.session.create',{...request,handoff:valid,worktreePath:'C:/OTHER'}));
});
test('follow-up requests bind one conversation, retain bounded context and preserve prior records and current grant',async t=>{
 const f=await fixture(t);await f.configure();const first=await f.start({permission:'FULL_ACCESS',permissionConfirmed:true,consent:true});await completed(f);const before=structuredClone(f.r.composition.plan(first.id));const next=await f.start({continuePlanId:first.id,text:'이어서 API 오류를 고쳐줘'});await f.wait(()=>f.workers.length===2);
 assert.deepEqual(next.conversation,{rootPlanId:first.id,previousPlanId:first.id});const prior=f.r.composition.plan(first.id);assert.equal(prior.goal,before.goal);assert.deepEqual(prior.approval,before.approval);assert.equal(prior.tasks[0].result.summary,before.tasks[0].result.summary);assert.deepEqual(prior.checks.tasks.one.history,before.checks.tasks.one.history);assert.equal(prior.checks.status,'STALE');assert.match(f.workers[1].sent[0].text,/Fix API input validation/);assert.match(f.workers[1].sent[0].text,/TEST result/);assert.equal(f.workers[1].sent[0].permission.requested,'PROJECT_AUTO');assert.equal(f.workers.length,2);
});
test('continuing a stale or foreign conversation fails before creating or dispatching a plan',async t=>{
 const f=await fixture(t);await f.configure();const a=await f.start();await completed(f);const b=await f.start({continuePlanId:a.id});await completed(f,1);const count=f.r.composition.list().length;await assert.rejects(()=>f.start({continuePlanId:a.id}),/최신|대화/);const foreign=await f.r.addProject(await fs.mkdtemp(f.dir+'/other-'));await assert.rejects(()=>f.r.composition.start({projectId:foreign.id,text:'x',preferred:'codex',continuePlanId:b.id}),/프로젝트|대화/);assert.equal(f.r.composition.list().length,count);assert.equal(f.workers.length,2);
});
test('new conversation has a fresh root and never inherits the previous conversation context',async t=>{
 const f=await fixture(t);await f.configure();const a=await f.start({text:'FIRST_CONVERSATION_PRIVATE_CONTEXT'});await completed(f);const b=await f.start({text:'새 대화'});await f.wait(()=>f.workers.length===2);assert.equal(b.conversation.rootPlanId,b.id);assert.equal(b.conversation.previousPlanId,null);assert.doesNotMatch(f.workers[1].sent[0].text,/FIRST_CONVERSATION_PRIVATE_CONTEXT/);assert.notEqual(a.id,b.id);
});
test('continuation IPC accepts only the plan reference and not client-forged roots or history',()=>{
 const {validateAction}=require('../security.cjs');assert.doesNotThrow(()=>validateAction('local.workflow.start',{expectedGrantId:'test-grant',projectId:'p',text:'x',continuePlanId:'existing'}));for(const extra of [{conversation:{rootPlanId:'fake'}},{conversationContext:'fake'},{continuePlanId:42}])assert.throws(()=>validateAction('local.workflow.start',{expectedGrantId:'test-grant',projectId:'p',text:'x',...extra}));
});
test('no intermediate Runtime event exposes an internal assignment as an extra sidebar conversation',async t=>{
 const f=await fixture(t),{groups}=require('../renderer/local-conversations.js'),counts=[];await f.configure();f.r.on('changed',data=>counts.push(groups(data,f.project.id).length));const a=await f.start();await completed(f);await f.start({continuePlanId:a.id});await f.wait(()=>f.workers.length===2);assert.ok(counts.length);assert.equal(Math.max(...counts),1);
});
test('Git follow-up reuses the approved managed worktree and its uncommitted output rather than a clean seed',async t=>{
 const f=await fixture(t);let created=0;f.r.gitView=async()=>({git:true,files:[],diff:''});f.r.git=async()=> 'a'.repeat(40);f.r.worktreeList=async()=>f.r.data.worktrees.map(w=>({...w,managed:true}));f.r.createWorktree=async projectId=>{const path=f.dir+'/managed-'+(++created);await fs.mkdir(path);const tree={path,projectId,status:'READY'};f.r.data.worktrees.push(tree);await f.r.persist();return tree;};await f.configure();const a=await f.start();await f.wait(()=>f.workers.length===1);const cwd=f.workers[0].sent[0].cwd;await fs.writeFile(cwd+'/existing-change.txt','PRESERVE_AGENT_CHANGE');await completed(f);await f.start({continuePlanId:a.id});await f.wait(()=>f.workers.length===2);assert.equal(f.workers[1].sent[0].cwd,cwd);assert.equal(created,1);assert.equal(await fs.readFile(cwd+'/existing-change.txt','utf8'),'PRESERVE_AGENT_CHANGE');
});
test('rejected continuation composition leaves no child plan and does not poison the previous conversation',async t=>{
 const f=await fixture(t);await f.configure();const a=await f.start();await completed(f);const original=f.r.store,count=f.r.composition.list().length;
 f.r.store=async(action,payload)=>{const value=await original(action,payload);if(action==='composition.preview')value.tasks.push({...value.tasks[0],id:'independent',workspace:'other'});return value;};
 await assert.rejects(()=>f.start({continuePlanId:a.id}),/독립 작업 공간/);assert.equal(f.r.composition.list().length,count);f.r.store=original;await f.start({continuePlanId:a.id});await f.wait(()=>f.workers.length===2);
});
test('a zero-binding clarification turn retains the previous working folder on the next follow-up',async t=>{
 const f=await fixture(t);await f.configure();const a=await f.start();await completed(f);const original=f.r.store;f.r.store=async(action,payload)=>{const value=await original(action,payload);if(action==='composition.preview')value.analysis.questions=['SYNTHETIC clarification'];return value;};const b=await f.start({continuePlanId:a.id,text:'확인이 필요한 요청'});assert.equal(b.state,'DRAFT');assert.equal(Object.keys(b.bindings).length,0);assert.equal(b.continuationWorkspace,f.dir);f.r.store=original;const c=await f.start({continuePlanId:b.id,text:'확인한 후속 요청'});await f.wait(()=>f.workers.length===2);assert.equal(c.continuationWorkspace,f.dir);assert.equal(f.workers[1].sent[0].cwd,f.dir);
});
test('restart discards only provably unexecuted staged drafts and preserves inconsistent staged records without running them',async t=>{
 const f=await fixture(t),{LocalRuntime}=require('../local-runtime.cjs');await f.configure();const a=await f.start();await completed(f);const staged=structuredClone(f.r.composition.plan(a.id));Object.assign(staged,{id:'pending',state:'DRAFT',approval:null,pendingConversationStart:true,conversation:{rootPlanId:a.id,previousPlanId:a.id}});for(const task of staged.tasks)Object.assign(task,{sessionId:null,runId:null,result:null,attempts:[]});staged.checks.calls=[];staged.checks.tasks={};f.r.data.plans.push(staged);const inconsistent=structuredClone(staged);inconsistent.id='inconsistent';inconsistent.tasks[0].sessionId=f.r.data.sessions[0].id;f.r.data.plans.push(inconsistent);await f.r.persist();await f.r.shutdown();const next=new LocalRuntime({store:f.r.store,stateDir:f.dir,providers:f.r.providerReader,createWorker:f.r.createWorker});t.after(()=>next.shutdown());await next.init();assert.ok(!next.data.plans.some(p=>p.id==='pending'));assert.equal(next.data.plans.find(p=>p.id==='inconsistent').state,'PAUSED');assert.equal(next.data.plans.find(p=>p.id==='inconsistent').conversationQuarantined,true);assert.equal(next.data.plans.find(p=>p.id==='inconsistent').pendingConversationStart,undefined);await assert.rejects(()=>next.composition.retry({planId:'inconsistent',version:1,consent:true}),/읽기 전용/);assert.equal(next.data.sessions.length,1);assert.equal(f.workers.length,1);
});
test('approval persistence failure never runs the staged child and restart recovers the preceding conversation',async t=>{
 const f=await fixture(t),{LocalRuntime}=require('../local-runtime.cjs');await f.configure();const a=await f.start();await completed(f);const original=f.r.store;f.r.store=async(action,payload)=>{if(action==='local.state.write'&&payload.value.plans.some(p=>p.conversation?.previousPlanId===a.id&&p.state==='RUNNING'))throw Error('SYNTHETIC approval write failure');return original(action,payload);};await assert.rejects(()=>f.start({continuePlanId:a.id}),/approval write failure/);assert.equal(f.workers.length,1);await f.r.shutdown();const next=new LocalRuntime({store:original,stateDir:f.dir,providers:f.r.providerReader,createWorker:f.r.createWorker});t.after(()=>next.shutdown());await next.init();assert.equal(next.data.plans.length,1);assert.equal(next.data.plans[0].id,a.id);assert.equal(next.data.sessions.length,1);
});
test('quarantined approved verification cannot be resumed or schedule commands or extra workers',async t=>{
 const f=await fixture(t);await f.configure();const a=await f.start();await completed(f);const p=f.r.composition.plan(a.id);p.conversationQuarantined=true;p.checks.stopped=true;p.checks.tasks.one.force=true;const before=JSON.stringify(p.checks);await assert.rejects(()=>f.r.composition.verifier.run({planId:p.id,version:p.version,consent:true}),/읽기 전용/);await f.r.composition.verifier.tick();assert.equal(JSON.stringify(p.checks),before);assert.equal(f.r.composition.verifier.approved(p),false);assert.equal(f.workers.length,1);
});

test('follow-up while prior verification owns the workspace creates no failed child or extra conversation',async t=>{
 const f=await fixture(t);await f.configure();const a=await f.start();await completed(f);const verifier=f.r.composition.verifier,original=verifier.busyWorkspace;verifier.busyWorkspace=()=>true;const count=f.r.composition.list().length;await assert.rejects(()=>f.start({continuePlanId:a.id}),/검증이 끝난/);assert.equal(f.r.composition.list().length,count);assert.equal(f.workers.length,1);verifier.busyWorkspace=original;
});
