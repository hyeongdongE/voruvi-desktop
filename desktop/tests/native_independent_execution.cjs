// Real Windows Electron UI, detached host, Python SQLite and a synthetic worker process.
const {_electron}=require(process.env.PLAYWRIGHT_MODULE||'playwright'),fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict');
const {execFileSync}=require('node:child_process');
const {stageEngine}=require('./helpers/native-engine.cjs');
const desktop=path.resolve(__dirname,'..'),output=process.env.INDEPENDENT_CAPTURE_DIR;if(!output)throw Error('Set INDEPENDENT_CAPTURE_DIR');
let app,page,hostPid;const errors=[],alive=pid=>{try{process.kill(pid,0);return true;}catch{return false;}};
async function wait(fn){for(let i=0,deadline=Date.now()+40000;i<160&&Date.now()<deadline;i++){const v=await fn();if(v)return v;await new Promise(r=>setTimeout(r,100));}throw Error('Timed out');}
async function invoke(action,payload={}){const r=await page.evaluate(({action,payload})=>aiSupervisor.invoke(action,payload),{action,payload});assert.equal(r.ok,true,JSON.stringify(r));return r.data;}
(async()=>{
 await fs.mkdir(output,{recursive:true});const root=await fs.mkdtemp(path.join(output,'native-')),profile=path.join(root,'profile'),engine=await stageEngine(desktop,root),entry=path.join(root,'entry.cjs'),hostEntry=path.join(root,'host.cjs'),worker=path.join(root,'worker.cjs'),project=path.join(root,'project');await fs.mkdir(project);await fs.writeFile(path.join(project,'source.txt'),'Preserve native synthetic source');
 const dispatches=path.join(root,'synthetic-dispatches.txt');
 await fs.writeFile(worker,`process.on('disconnect',()=>process.exit());process.on('message',m=>{if(m.type==='stop')process.exit();if(m.type==='start'){require('node:fs').appendFileSync(${JSON.stringify(dispatches)},${JSON.stringify('start\n')});process.send({kind:'identity',providerSessionId:'synthetic-native'});process.send({kind:'text',text:'Synthetic continuity test. No real AI was called.'});setTimeout(()=>{process.send({kind:'terminal',status:'COMPLETED'});setTimeout(()=>process.exit(),50)},10000);}});`);
 await fs.writeFile(hostEntry,`require(${JSON.stringify(path.join(desktop,'execution-host.cjs'))}).runHost(JSON.parse(process.argv[2]),{runtimeOptions:{providers:async()=>[{provider:'codex',available:true,authenticated:true,path:'SYNTHETIC_ONLY',version:'TEST'}],createWorker:()=>require('node:child_process').fork(${JSON.stringify(worker)},[],{stdio:['ignore','ignore','ignore','ipc'],windowsHide:true,env:{...process.env,ELECTRON_RUN_AS_NODE:'1'}})}}).then(h=>h.runtime.schedules.timers=false).catch(e=>{require('node:fs').writeFileSync(${JSON.stringify(path.join(root,'host-error.json'))},JSON.stringify({code:e.code,message:e.message}));process.exit(1)});`);
 await fs.writeFile(entry,`const {EngineClient}=require(${JSON.stringify(path.join(desktop,'engine-client.cjs'))}),start=EngineClient.prototype.start;EngineClient.prototype.start=function(){Object.assign(this.options,${JSON.stringify(engine)});return start.call(this)};const {ExecutionConnection}=require(${JSON.stringify(path.join(desktop,'execution-connection.cjs'))}),init=ExecutionConnection.prototype.init;ExecutionConnection.prototype.init=function(){Object.assign(this.options,${JSON.stringify({...engine,entry:hostEntry})});global.__testExecution=this;return init.call(this)};require(${JSON.stringify(path.join(desktop,'main.cjs'))});`);
 const env={...process.env,AI_SUPERVISOR_TEST_STATE:profile};delete env.ELECTRON_RUN_AS_NODE;
 async function launch(useFlag=true){app=await _electron.launch({executablePath:path.join(desktop,'node_modules/electron/dist/electron.exe'),args:[entry,'--development-fixture',...(useFlag?['--independent-execution']:[]),'--user-data-dir='+path.join(root,'browser')],env});page=await app.firstWindow();page.on('pageerror',e=>errors.push(e.message));await wait(async()=>{try{return (await invoke('local.snapshot')).projects;}catch(e){console.error('readiness:',e.message);return false;}});}
 await launch();await app.evaluate(({dialog},folder)=>dialog.showOpenDialog=async()=>({canceled:false,filePaths:[folder]}),project);await invoke('local.project.pick');const state=await invoke('local.snapshot'),p=state.projects[0];const s=await invoke('local.session.create',{projectId:p.id,provider:'codex'});await invoke('local.session.send',{sessionId:s.id,text:'Synthetic native continuity check',consent:true});let snapshot=await invoke('local.snapshot');assert.equal(snapshot.sessions.find(x=>x.id===s.id).state,'RUNNING');hostPid=await app.evaluate(()=>global.__testExecution.client.descriptor().then(d=>d.pid));const workerPid=snapshot.sessions.find(x=>x.id===s.id).workerPid;assert.ok(alive(workerPid));
 await page.locator('[data-action=local-session-select][data-value="'+s.id+'"]').click();await page.getByTestId('local-message').waitFor();await page.screenshot({path:path.join(output,'before-ui-crash.png')});await app.evaluate(()=>process.exit(88)).catch(()=>{});app=null;assert.ok(alive(hostPid));assert.ok(alive(workerPid));await launch(false);assert.equal(await app.evaluate(()=>global.__testExecution.client.descriptor().then(d=>d.pid)),hostPid);
 await wait(async()=>{snapshot=await invoke('local.snapshot');return snapshot.sessions.find(x=>x.id===s.id)?.state==='COMPLETED';});assert.equal(snapshot.sessions.filter(x=>x.id===s.id).length,1);assert.equal(snapshot.executionHost.mode,'INDEPENDENT');assert.equal(snapshot.executionHost.pid,hostPid);await page.getByTestId('local-message').waitFor();assert.match(await page.locator('body').innerText(),/Synthetic continuity test/);await page.screenshot({path:path.join(output,'reconnected-result.png')});
 const second=await invoke('local.session.create',{projectId:p.id,provider:'codex'});await invoke('local.session.send',{sessionId:second.id,text:'Synthetic host failure check',consent:true});
 const active=await wait(async()=>{const session=(await invoke('local.snapshot')).sessions.find(x=>x.id===second.id);return session?.state==='RUNNING'&&session.providerSessionId&&session.workerPid?session:false;});
 const failedHost=hostPid;assert.ok(alive(failedHost));process.kill(failedHost);await wait(()=>!alive(failedHost));await wait(()=>!alive(active.workerPid));hostPid=null;
 // This window attached to an existing host. It must not take ownership or
 // replay work just because that host disappeared.
 const disconnected=await page.evaluate(()=>aiSupervisor.invoke('local.snapshot',{}));assert.equal(disconnected.ok,false);
 assert.equal((await fs.readFile(dispatches,'utf8')).trim().split(/\r?\n/).length,2);
 await app.evaluate(()=>process.exit(89)).catch(()=>{});app=null;
 await launch(true);const restored=await invoke('local.snapshot');hostPid=restored.executionHost.pid;
 assert.notEqual(hostPid,failedHost);assert.equal(restored.sessions.find(x=>x.id===s.id).state,'COMPLETED');const stopped=restored.sessions.find(x=>x.id===second.id);assert.equal(stopped.state,'RECOVERABLE');assert.equal(stopped.runId,active.runId);assert.equal(stopped.permission.ended,true);assert.equal(stopped.approval,null);assert.equal((await fs.readFile(dispatches,'utf8')).trim().split(/\r?\n/).length,2);
 assert.equal(await fs.readFile(path.join(project,'source.txt'),'utf8'),'Preserve native synthetic source');assert.deepEqual(errors,[]);
 await Promise.all([app.waitForEvent('close',{timeout:10000}),app.close()]);app=null;await wait(()=>!alive(hostPid));hostPid=null;
 await fs.writeFile(path.join(output,'results.json'),JSON.stringify({status:'PASS',kind:'REAL_ELECTRON_DETACHED_HOST_SYNTHETIC_PROVIDER',uiCrashSurvived:true,sameHostReconnected:true,actualHostTerminationRecoveredWithoutReplay:true,explicitQuitStoppedHost:true,sourcePreserved:true,realProviderCalls:0,errors},null,2));console.log('PASS native independent execution: UI crash/reconnect, actual host kill and safe recovery, explicit stop, original preserved, Provider0.');
})().catch(async e=>{console.error(e.stack);process.exitCode=1;if(page)await page.screenshot({path:path.join(output,'failure.png'),timeout:2000}).catch(()=>{});}).finally(()=>{
 // The Windows launcher can have a separate UI process. Reap only this test's
 // launch tree when graceful close stops at the production safety dialog.
 const child=app?.process();
 try{
  if(child&&child.exitCode===null&&child.signalCode===null){
   const taskkill=path.join(process.env.SystemRoot,'System32','taskkill.exe');
   execFileSync(taskkill,['/PID',String(child.pid),'/T','/F'],{windowsHide:true,timeout:10000,stdio:'ignore'});
  }
 }finally{if(hostPid&&alive(hostPid))process.kill(hostPid);}
});
