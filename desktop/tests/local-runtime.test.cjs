const test=require('node:test'),assert=require('node:assert/strict'),{EventEmitter}=require('node:events'),fs=require('node:fs/promises'),os=require('node:os'),path=require('node:path'),{execFile}=require('node:child_process'),{promisify}=require('node:util');
const exec=promisify(execFile);
async function fixture(t,Runtime){
 const LocalRuntime=Runtime||require('../local-runtime.cjs').LocalRuntime;const folder=await fs.mkdtemp(path.join(os.tmpdir(),'AI 한글 P0 '));t.after(()=>fs.rm(folder,{recursive:true,force:true}));
 let revision=0,value={projects:[],sessions:[],worktrees:[]};const workers=[];
 const store=async(method,p={})=>{if(method==='local.state.read')return {revision,value:structuredClone(value)};assert.equal(p.revision,revision);value=structuredClone(p.value);return {revision:++revision};};
 const make=()=>{const w=new EventEmitter();w.sent=[];w.send=m=>{w.sent.push(m);if(m.type==='stop')setImmediate(()=>w.emit('exit',0));};w.kill=()=>w.emit('exit',1);workers.push(w);return w;};
 const r=new LocalRuntime({store,stateDir:folder,createWorker:make,providers:async()=>[{provider:'codex',available:true,authenticated:true,path:process.execPath,version:'TEST'},{provider:'claude',available:true,authenticated:true,authMethod:'API_KEY',path:process.execPath,version:'TEST'}]});
 await r.init();const p=await r.addProject(folder);return {r,p,folder,workers,store,make};
}
test('late completion cannot overwrite an interrupted run and approval is single use',async t=>{
 const f=await fixture(t);const s=await f.r.createSession({projectId:f.p.id,provider:'codex'});
 await f.r.send({sessionId:s.id,text:'한글',consent:true});const w=f.workers[0];w.emit('message',{kind:'approval',requestId:'a',title:'command',detail:'echo TEST'});await f.r.idle();
 await f.r.approve({sessionId:s.id,runId:s.runId,requestId:'a',allow:false});await assert.rejects(()=>f.r.approve({sessionId:s.id,runId:s.runId,requestId:'a',allow:true}));
 await f.r.stop(s.id);w.emit('message',{kind:'terminal',status:'COMPLETED'});w.emit('exit',0);await f.r.idle();assert.equal(s.state,'INTERRUPTED');assert.equal(s.messages[0].text,'한글');
});
for(const method of ['SUBSCRIPTION','API_KEY','CLOUD_PROVIDER','UNKNOWN',undefined])test(`authenticated Claude CLI method ${method} keeps its own official authentication and reaches the scoped worker`,async t=>{
 const f=await fixture(t);f.r.providerReader=async()=>[{provider:'claude',available:true,authenticated:true,authMethod:method,path:'NO-REAL-CLI',version:'2.1.302'}];
 const s=await f.r.createSession({projectId:f.p.id,provider:'claude'});
 await f.r.send({sessionId:s.id,text:'Keep this request',consent:true});
 assert.equal(f.workers.length,1);assert.equal(s.state,'RUNNING');assert.equal(f.workers[0].sent[0].permission.requested,'MANUAL');assert.equal(f.workers[0].sent[0].binary,'NO-REAL-CLI');await f.r.stop(s.id);
});

test('CLI workspace still rejects logged-out providers before dispatch and preserves the draft',async t=>{
 const f=await fixture(t);f.r.providerReader=async()=>[{provider:'claude',available:true,authenticated:false,authMethod:'SUBSCRIPTION',path:'NO-REAL-CLI',version:'2.1.302'}];const s=await f.r.createSession({projectId:f.p.id,provider:'claude'});
 await assert.rejects(()=>f.r.send({sessionId:s.id,text:'Keep draft',consent:true}),/로그인/);assert.equal(f.workers.length,0);assert.equal(s.state,'CREATED');assert.equal(s.messages.length,0);
});
test('unsupported official CLI version is explained before worker dispatch and preserves the draft',async t=>{
 const f=await fixture(t);f.r.providerReader=async()=>[{provider:'claude',available:true,authenticated:true,authMethod:'SUBSCRIPTION',hostSupported:false,path:'NO-REAL-CLI',version:'2.1.200'}];const s=await f.r.createSession({projectId:f.p.id,provider:'claude'});await assert.rejects(()=>f.r.send({sessionId:s.id,text:'Keep draft',consent:true}),/2.1.207/);assert.equal(f.workers.length,0);assert.equal(s.messages.length,0);assert.equal(s.state,'CREATED');
});
test('distinct working directories run independently; same directory is blocked',async t=>{
 const f=await fixture(t),other=path.join(f.folder,'second');await fs.mkdir(other);const p2=await f.r.addProject(other);
 const a=await f.r.createSession({projectId:f.p.id,provider:'codex'}),b=await f.r.createSession({projectId:p2.id,provider:'claude'}),c=await f.r.createSession({projectId:f.p.id,provider:'claude'});
 await f.r.send({sessionId:a.id,text:'A',consent:true});await f.r.send({sessionId:b.id,text:'B',consent:true});await assert.rejects(()=>f.r.send({sessionId:c.id,text:'C',consent:true}),/작업 폴더/);
 f.workers[1].emit('message',{kind:'text',text:'only B'});await f.r.idle();await f.r.stop(a.id);assert.equal(b.state,'RUNNING');assert.equal(b.messages.at(-1).text,'only B');await f.r.stop(b.id);
});
test('startup restores history but never pretends dead processes are running',async t=>{
 const f=await fixture(t);const s=await f.r.createSession({projectId:f.p.id,provider:'codex'});await f.r.send({sessionId:s.id,text:'keep me',consent:true});f.workers[0].emit('message',{kind:'identity',providerSessionId:'provider-123'});await f.r.idle();
 const snapshot=await f.store('local.state.read');const restartStore=async(method,p)=>method==='local.state.read'?snapshot:{revision:p.revision+1};
 const {LocalRuntime}=require('../local-runtime.cjs');const reopened=new LocalRuntime({store:restartStore,stateDir:f.folder,createWorker:f.make,providers:async()=>[]});await reopened.init();const saved=(await reopened.snapshot()).sessions[0];assert.equal(saved.state,'RECOVERABLE');assert.equal(saved.providerSessionId,'provider-123');assert.equal(saved.messages[0].text,'keep me');assert.equal(saved.approval,null);await f.r.stop(s.id);
});
test('native Git worktrees preserve dirty files and require clean explicit removal',async t=>{
 const f=await fixture(t);await exec('git',['init','-q',f.folder]);await fs.writeFile(path.join(f.folder,'file.txt'),'base\n');await exec('git',['-C',f.folder,'add','file.txt']);await exec('git',['-C',f.folder,'-c','user.name=TEST','-c','user.email=test@example.invalid','commit','-qm','TEST fixture']);
 const worktree=await f.r.createWorktree(f.p.id);assert.ok((await f.r.worktreeList(f.p.id)).some(t=>t.path===worktree.path));await fs.writeFile(path.join(worktree.path,'한글.txt'),'preserve');const diff=await f.r.gitView(f.p.id,worktree.path);assert.ok(diff.files.some(x=>x.path==='한글.txt'));await assert.rejects(()=>f.r.removeWorktree({projectId:f.p.id,path:worktree.path,confirm:true}),/변경/);await assert.rejects(()=>f.r.removeWorktree({projectId:f.p.id,path:worktree.path,confirm:false}));
});
test('failed durable write never starts a provider process',async t=>{
 const f=await fixture(t);const s=await f.r.createSession({projectId:f.p.id,provider:'codex'});f.r.store=async()=>{throw Error('TEST disk full');};
 await assert.rejects(()=>f.r.send({sessionId:s.id,text:'must not run',consent:true}),/disk full/);assert.equal(f.workers.length,0);assert.equal(s.state,'FAILED');
});
test('registered non-Git project root is a valid session working directory',async t=>{
 const f=await fixture(t);const s=await f.r.createSession({projectId:f.p.id,provider:'codex',worktreePath:f.p.path});assert.equal(s.cwd,f.p.path);
});
test('parallel duplicate sends reserve one process and one user message',async t=>{
 const f=await fixture(t),s=await f.r.createSession({projectId:f.p.id,provider:'codex'});
 const results=await Promise.allSettled([f.r.send({sessionId:s.id,text:'one',consent:true}),f.r.send({sessionId:s.id,text:'two',consent:true})]);
 assert.equal(results.filter(r=>r.status==='fulfilled').length,1);assert.equal(f.workers.length,1);assert.equal(s.messages.length,1);await f.r.stop(s.id);
});
test('worktree cleanup reserves the directory before the asynchronous clean check',async t=>{
 const f=await fixture(t);await exec('git',['init','-q',f.folder]);await fs.writeFile(path.join(f.folder,'file'),'TEST');await exec('git',['-C',f.folder,'add','file']);await exec('git',['-C',f.folder,'-c','user.name=TEST','-c','user.email=test@example.invalid','commit','-qm','TEST fixture']);
 const tree=await f.r.createWorktree(f.p.id),s=await f.r.createSession({projectId:f.p.id,provider:'codex',worktreePath:tree.path});
 const view=f.r.gitView.bind(f.r);let reached,release;const reachedCheck=new Promise(r=>{reached=r;}),hold=new Promise(r=>{release=r;});f.r.gitView=async(...args)=>{reached();await hold;return view(...args);};
 const removal=f.r.removeWorktree({projectId:f.p.id,path:tree.path,confirm:true});await reachedCheck;
 await assert.rejects(()=>f.r.send({sessionId:s.id,text:'must not start while deleting',consent:true}),/정리/);release();await removal;assert.equal(f.workers.length,0);
});
test('a durable write failure restores the last durable project list and exposes fail-stopped storage',async t=>{
 const f=await fixture(t),folder=path.join(f.folder,'unsaved');await fs.mkdir(folder);f.r.store=async()=>{throw Error('TEST unavailable');};await assert.rejects(()=>f.r.addProject(folder));
 const state=await f.r.snapshot();assert.equal(state.projects.length,1);assert.ok(state.storageError);assert.equal(f.r.closed,true);
});
test('unconfirmed termination keeps the working directory reserved',async t=>{
 const f=await fixture(t),s=await f.r.createSession({projectId:f.p.id,provider:'codex'});f.r.stopTimeoutMs=10;f.r.terminateWorker=async()=>{throw Error('TEST kill denied');};await f.r.send({sessionId:s.id,text:'TEST',consent:true});f.workers[0].send=()=>{};
 await assert.rejects(()=>f.r.stop(s.id),/종료/);assert.equal(f.r.active.has(s.id),true);assert.equal(s.state,'INTERRUPTING');await assert.rejects(()=>f.r.send({sessionId:s.id,text:'duplicate',consent:true}));f.workers[0].emit('exit',1);await f.r.idle();assert.equal(s.state,'INTERRUPTED');
});
test('shutdown rejects while a worker is unconfirmed and succeeds after observed exit',async t=>{
 const f=await fixture(t),s=await f.r.createSession({projectId:f.p.id,provider:'codex'});f.r.stopTimeoutMs=10;f.r.terminateWorker=async()=>{throw Error('TEST denied');};await f.r.send({sessionId:s.id,text:'TEST',consent:true});f.workers[0].send=()=>{};
 await assert.rejects(()=>f.r.shutdown(),/종료/);assert.equal(f.r.active.has(s.id),true);f.workers[0].emit('exit',1);await f.r.idle();await f.r.shutdown();assert.equal(f.r.active.size,0);
});
async function gitProject(f){await exec('git',['init','-q',f.folder]);await fs.writeFile(path.join(f.folder,'file'),'TEST');await exec('git',['-C',f.folder,'add','file']);await exec('git',['-C',f.folder,'-c','user.name=TEST','-c','user.email=test@example.invalid','commit','-qm','TEST fixture']);}
test('Windows worktree ACL preparation failure never exposes a READY tree or starts Git add',{skip:process.platform!=='win32'},async t=>{
 const file=path.join(__dirname,'../local-runtime.cjs'),req=require('node:module').createRequire(file),childProcess=req('node:child_process');
 const failedExec=()=>{};failedExec[promisify.custom]=async(binary,args,options)=>{if(/powershell\.exe$/i.test(binary))throw Error('TEST worktree ACL unavailable');return exec(binary,args,options);};
 const module={exports:{}};require('node:vm').runInNewContext(await fs.readFile(file,'utf8'),{module,exports:module.exports,require:name=>name==='node:child_process'?{...childProcess,execFile:failedExec}:req(name),process,structuredClone,setTimeout,clearTimeout,__dirname:path.dirname(file)});
 const f=await fixture(t,module.exports.LocalRuntime);await gitProject(f);let additions=0;const git=f.r.git.bind(f.r);f.r.git=(cwd,args)=>{if(args[0]==='worktree'&&args[1]==='add')additions++;return git(cwd,args);};
 await assert.rejects(()=>f.r.createWorktree(f.p.id),/TEST worktree ACL unavailable/);assert.equal(additions,0);assert.equal(f.r.data.worktrees[0].status,'CREATE_FAILED');assert.equal((await f.r.worktreeList(f.p.id)).length,1);
});
test('created worktree is recovered from durable intent after final metadata write fails',async t=>{
 const f=await fixture(t);await gitProject(f);let writes=0;f.r.store=async(method,p)=>{if(method==='local.state.write'&&++writes===2)throw Error('TEST disk failure');return f.store(method,p);};await assert.rejects(()=>f.r.createWorktree(f.p.id));
 const saved=await f.store('local.state.read');assert.equal(saved.value.worktrees[0].status,'CREATING');const folder=saved.value.worktrees[0].path;await fs.access(folder);
 const {LocalRuntime}=require('../local-runtime.cjs'),reopened=new LocalRuntime({store:f.store,stateDir:f.folder,providers:async()=>[]});await reopened.init();assert.equal(reopened.data.worktrees[0].status,'READY');
 const listed=await reopened.worktreeList(f.p.id);assert.ok(listed.find(t=>t.path===folder)?.managed);assert.equal(listed.find(t=>t.path===folder)?.status,'READY');
 assert.equal(listed.find(t=>!t.managed)?.status,undefined);
 reopened.data.worktrees[0].status='REMOVING';assert.equal((await reopened.worktreeList(f.p.id)).find(t=>t.path===folder)?.status,'REMOVING');
});
test('a managed path on a different branch or marked prunable cannot be reused or automatically recovered',async t=>{
 const f=await fixture(t);await gitProject(f);const tree=await f.r.createWorktree(f.p.id);
 await exec('git',['-C',tree.path,'switch','-qc','unrelated-fixture-branch']);
 assert.equal((await f.r.worktreeList(f.p.id)).find(v=>v.path===tree.path)?.status,'NEEDS_REVIEW');
 const {seed}=require('../local-schedule-inputs.cjs');
 await assert.rejects(seed(f.r,{projectId:f.p.id,git:true,workflow:{schedule:{inputFiles:[]}}},tree.path),{scheduleReason:'INPUT_CHANGED'});
 await assert.rejects(f.r.removeWorktree({projectId:f.p.id,path:tree.path,confirm:true}),/브랜치/);
 assert.equal((await exec('git',['-C',tree.path,'branch','--show-current'])).stdout.trim(),'unrelated-fixture-branch');
 tree.status='CREATING';await f.r.reconcileWorktrees();assert.equal(tree.status,'NEEDS_REVIEW');
 await exec('git',['-C',tree.path,'switch','-q',tree.branch]);
 const git=f.r.git.bind(f.r);f.r.git=async(cwd,args)=>args[0]==='worktree'&&args[1]==='list'?'worktree '+tree.path+'\0branch refs/heads/'+tree.branch+'\0prunable fixture\0\0':git(cwd,args);
 tree.status='CREATING';await f.r.reconcileWorktrees();assert.equal(tree.status,'NEEDS_REVIEW');
 assert.equal((await f.r.worktreeList(f.p.id))[0].status,'NEEDS_REVIEW');
});
test('removed worktree is reconciled after final metadata deletion fails',async t=>{
 const f=await fixture(t);await gitProject(f);const tree=await f.r.createWorktree(f.p.id);let writes=0;f.r.store=async(method,p)=>{if(method==='local.state.write'&&++writes===2)throw Error('TEST disk failure');return f.store(method,p);};await assert.rejects(()=>f.r.removeWorktree({projectId:f.p.id,path:tree.path,confirm:true}));
 assert.equal((await f.store('local.state.read')).value.worktrees[0].status,'REMOVING');await assert.rejects(()=>fs.access(tree.path));
 const {LocalRuntime}=require('../local-runtime.cjs'),reopened=new LocalRuntime({store:f.store,stateDir:f.folder,providers:async()=>[]});await reopened.init();assert.equal(reopened.data.worktrees.length,0);assert.ok((await reopened.git(f.folder,['branch','--list',tree.branch])).includes(tree.branch));
});
test('stop during the initial durable send write never starts a provider afterwards',async t=>{
 const f=await fixture(t),s=await f.r.createSession({projectId:f.p.id,provider:'codex'});let reached,release,held=false;const entered=new Promise(r=>{reached=r;}),hold=new Promise(r=>{release=r;});f.r.store=async(method,p)=>{if(method==='local.state.write'&&!held){held=true;reached();await hold;}return f.store(method,p);};
 const sending=f.r.send({sessionId:s.id,text:'TEST cancel before spawn',consent:true});await entered;const stopping=f.r.stop(s.id);release();await Promise.all([sending,stopping]);await f.r.idle();assert.equal(f.workers.length,0);assert.equal(s.state,'INTERRUPTED');assert.equal(f.r.active.size,0);
});
test('broken stop IPC still attempts confirmed tree termination',async t=>{
 const f=await fixture(t),s=await f.r.createSession({projectId:f.p.id,provider:'codex'});await f.r.send({sessionId:s.id,text:'TEST',consent:true});const worker=f.workers[0];worker.send=()=>{throw Error('TEST closed IPC');};let forced=false;f.r.terminateWorker=async w=>{forced=true;w.exitCode=1;w.emit('exit',1);};await f.r.stop(s.id);assert.equal(forced,true);assert.equal(s.state,'INTERRUPTED');assert.equal(f.r.active.size,0);
});
test('partially unregistered worktree with a residual folder remains visible for review',async t=>{
 const f=await fixture(t);await gitProject(f);const tree=await f.r.createWorktree(f.p.id),git=f.r.git.bind(f.r);f.r.git=async(cwd,args)=>{if(args[0]==='worktree'&&args[1]==='remove'){await git(cwd,args);await fs.mkdir(tree.path);await fs.writeFile(path.join(tree.path,'leftover.txt'),'TEST preserve');throw Error('TEST partial Git removal');}return git(cwd,args);};await assert.rejects(()=>f.r.removeWorktree({projectId:f.p.id,path:tree.path,confirm:true}));
 const saved=await f.store('local.state.read');const {LocalRuntime}=require('../local-runtime.cjs'),reopened=new LocalRuntime({store:f.store,stateDir:f.folder,providers:async()=>[]});await reopened.init();assert.equal(reopened.data.worktrees[0].status,'NEEDS_REVIEW');assert.equal(await fs.readFile(path.join(tree.path,'leftover.txt'),'utf8'),'TEST preserve');
});
test('a registered worktree is reconciled when Git reports failure after creation',async t=>{
 const f=await fixture(t);await gitProject(f);const git=f.r.git.bind(f.r);f.r.git=async(cwd,args)=>{const result=await git(cwd,args);if(args[0]==='worktree'&&args[1]==='add')throw Error('TEST partial Git creation');return result;};await assert.rejects(()=>f.r.createWorktree(f.p.id));
 const {LocalRuntime}=require('../local-runtime.cjs'),reopened=new LocalRuntime({store:f.store,stateDir:f.folder,providers:async()=>[]});await reopened.init();assert.equal(reopened.data.worktrees[0].status,'READY');assert.ok((await reopened.worktreeList(f.p.id))[1].managed);
});
test('post-spawn storage failure retains worker ownership until observed exit',async t=>{
 const f=await fixture(t),s=await f.r.createSession({projectId:f.p.id,provider:'codex'}),make=f.r.createWorker;f.r.createWorker=()=>{const worker=make();worker.send=()=>{};return worker;};let writes=0;f.r.store=async(method,p)=>{if(method==='local.state.write'&&++writes===2)throw Error('TEST post-spawn disk failure');return f.store(method,p);};
 await assert.rejects(()=>f.r.send({sessionId:s.id,text:'TEST',consent:true}),/disk failure/);assert.equal(f.r.active.has(s.id),true);f.r.stopTimeoutMs=10;f.r.terminateWorker=async()=>{throw Error('TEST unconfirmed termination');};await assert.rejects(()=>f.r.shutdown(),/종료/);f.workers[0].emit('exit',1);await f.r.idle().catch(()=>{});assert.equal(f.r.active.size,0);await f.r.shutdown();
});


test('approval IPC failure terminates uncertain run instead of displaying normal execution or replaying',async t=>{
 const f=await fixture(t),s=await f.r.createSession({projectId:f.p.id,provider:'codex'});await f.r.send({sessionId:s.id,text:'TEST approval transport',consent:true});const w=f.workers[0];w.emit('message',{kind:'approval',requestId:'transport',title:'command',detail:'TEST'});await f.r.idle();const send=w.send;w.send=m=>{if(m.type==='approval')throw Error('TEST IPC disconnected');return send(m);};
 await assert.rejects(()=>f.r.approve({sessionId:s.id,runId:s.runId,requestId:'transport',allow:true}));await f.r.idle();assert.equal(s.state,'INTERRUPTED');assert.equal(f.r.active.has(s.id),false);assert.match(s.error,/승인.*전달/);assert.equal(s.usageRuns[0].valueMeasurement.approvalEvents[0].decision,'ALLOW');assert.equal(w.sent.filter(m=>m.type==='approval').length,0);assert.equal(f.workers.length,1);await assert.rejects(()=>f.r.approve({sessionId:s.id,runId:s.runId,requestId:'transport',allow:true}));
});


test('actual30minute timer closes unselected approval as abandoned and late completion cannot turn it into PASS',async t=>{
 const f=await fixture(t),s=await f.r.createSession({projectId:f.p.id,provider:'codex'});t.mock.timers.enable({apis:['setTimeout','Date'],now:Date.now()});await f.r.send({sessionId:s.id,text:'TEST timeout without user choice',consent:true});const w=f.workers[0];w.emit('message',{kind:'approval',requestId:'waiting',title:'command',detail:'TEST'});await f.r.idle();assert.equal(s.state,'WAITING_APPROVAL');assert.equal(w.sent.filter(m=>m.type==='approval').length,0);t.mock.timers.tick(30*60*1000);for(let i=0;i<4;i++)await new Promise(resolve=>setImmediate(resolve));await f.r.idle();assert.equal(s.state,'INTERRUPTED');assert.equal(s.error,'작업 시간이 30분을 초과했습니다.');assert.equal(s.approval,null);assert.equal(s.usageRuns[0].valueMeasurement.approvalEvents[0].decision,'ABANDONED');w.emit('message',{kind:'terminal',status:'COMPLETED'});await f.r.idle();assert.equal(s.state,'INTERRUPTED');assert.equal(f.workers.length,1);t.mock.timers.reset();
});

test('host request presentation preserves the exact prompt and never applies to later direct messages',async t=>{const f=await fixture(t),s=await f.r.createSession({projectId:f.p.id,provider:'codex'});const p={id:'plan',version:1,projectId:f.p.id,goal:'Fix the login error',state:'DRAFT',tasks:[{id:'task',sessionId:s.id}]};s.planId=p.id;s.planTaskId='task';f.r.data.plans=[p];const scope={scope:'TASK',planId:p.id,version:1,approvalHash:'TEST'};f.r.composition.plan=()=>p;f.r.composition.permissionFor=()=>({permissionScope:scope,permission:'MANUAL'});f.r.composition.verifier.noteExecution=()=>{};const prompt='[HOST_ASSIGNED_ROLE] INTERNAL rules and original material';await f.r.send({sessionId:s.id,text:prompt,consent:true,permissionScope:scope});assert.equal(s.messages[0].text,prompt);assert.equal(s.messages[0].presentation.request,p.goal);assert.equal(s.messages[0].presentation.kind,'HOST_TASK');assert.equal(f.workers[0].sent[0].text,prompt);assert.equal(f.workers[0].sent[0].collaboration,undefined,'a single assigned Agent needs no team tool');const snapshot=await f.store('local.state.read');assert.equal(snapshot.value.sessions[0].messages[0].presentation.request,p.goal);await f.r.stop(s.id);await f.r.send({sessionId:s.id,text:'My own [HOST_ASSIGNED_ROLE] text',consent:true});assert.equal(s.messages.at(-1).text,'My own [HOST_ASSIGNED_ROLE] text');assert.equal(s.messages.at(-1).presentation,undefined);await f.r.stop(s.id);const reopened=new (require('../local-runtime.cjs').LocalRuntime)({store:f.store,stateDir:f.folder,createWorker:f.make,providers:async()=>[]});await reopened.init();assert.equal(reopened.data.sessions[0].messages[0].presentation.request,p.goal);assert.equal(reopened.data.sessions[0].messages[0].text,prompt);});
