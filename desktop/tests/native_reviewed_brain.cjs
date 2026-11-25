// Real Electron, SQLite, IPC and command execution with synthetic workers only.
// An isolated profile and fixture Git metadata protect the user's projects.
const {_electron}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict');
const {stageEngine}=require('./helpers/native-engine.cjs');
const desktop=path.resolve(__dirname,'..'),output=process.env.BRAIN_CAPTURE_DIR;
if(!output)throw Error('BRAIN_CAPTURE_DIR must be a dedicated evidence directory');
let app,page,base,wrapper,project;const errors=[];
async function invoke(action,payload={}){const response=await page.evaluate(({action,payload})=>window.aiSupervisor.invoke(action,payload),{action,payload});assert.equal(response.ok,true,JSON.stringify(response));return response.data;}
async function wait(predicate){const deadline=Date.now()+45000;let state;while(Date.now()<deadline){state=await invoke('local.snapshot');assert.equal(state.storageError,null);if(predicate(state))return state;await new Promise(resolve=>setTimeout(resolve,120));}await fs.writeFile(path.join(output,'timeout-state.json'),JSON.stringify(state,null,2));throw Error('Reviewed Brain native flow timed out');}
async function launch(){
 const env={...process.env,AI_SUPERVISOR_TEST_STATE:path.join(base,'profile'),REGISTRY_HOME:path.join(base,'engine/backend/registry/seed')};delete env.ELECTRON_RUN_AS_NODE;
 app=await _electron.launch({executablePath:path.join(desktop,'node_modules/electron/dist/electron.exe'),args:[wrapper,'--development-fixture','--user-data-dir='+path.join(base,'browser')],env});
 page=await app.firstWindow();page.setDefaultTimeout(20000);page.on('pageerror',error=>errors.push(error.message));await page.getByTestId('local-project-add').first().waitFor();await invoke('local.snapshot');
}
async function capture(name){await app.evaluate(async({BrowserWindow},file)=>{const image=await BrowserWindow.getAllWindows()[0].webContents.capturePage();process.getBuiltinModule('fs').writeFileSync(file,image.toPNG());},path.join(output,name));}
async function run(projectId,repair){
 await page.getByTestId('local-new').click();
 const configure=page.getByTestId('composition-auto');
 await configure.waitFor({state:'attached'});
 for(const disclosure of await page.locator('details').filter({has:configure}).all())if(await disclosure.getAttribute('open')===null)await disclosure.locator(':scope > summary').click();
 await configure.click();
 await page.locator('[data-local-change="composition-preferred"]').selectOption('codex');
 await page.getByTestId('composition-request').fill('README 문서에 parser regression check.cjs 검사 결과를 작성해줘');await page.getByTestId('composition-preview').click();await page.getByTestId('composition-plan').waitFor();
 let p=(await invoke('local.snapshot')).plans.at(-1);assert.equal(p.tasks.length,1);
 const preparedItems=p.brain?.items||[];
 p=await invoke('local.verify.configure',{planId:p.id,version:p.version,value:{criteria:[{id:'parser',taskId:p.tasks[0].id,label:'실제 파일 결과 검사',kind:'command',required:true,argv:[process.execPath,'check.cjs'],protectedPaths:['check.cjs']},{id:'review',taskId:p.tasks[0].id,label:'독립 검토',kind:'review',required:true,provider:'claude'}],policy:{enabled:true,maxRework:repair?1:0},budget:{codex:repair?1:0,claude:1}}});
 // Reload the real UI so it receives the newly configured version and fresh consent state.
 await page.reload();await page.getByTestId('local-project-add').first().waitFor();
 await page.getByTestId('local-project').selectOption(projectId);
 const selected=page.locator(`[data-action="composition-select"][data-value="${p.id}"]`).first();if(!await selected.isVisible())await selected.locator('xpath=ancestor::details[1]').locator('summary').first().click();await selected.click();
 await page.getByTestId('verification-consent').check();await page.getByTestId('composition-consent').check();await page.getByTestId('composition-run').click();
 const state=await wait(s=>{const v=s.plans.find(x=>x.id===p.id);return v?.checks.status==='PASS'&&v.tasks[0].brain?.capture?.status==='VALIDATED';});
 return {plan:state.plans.find(x=>x.id===p.id),preparedItems};
}
async function runWorkflow(projectId){
 await invoke('local.workflow.configure',{projectId,provider:'codex',permission:'MANUAL',consent:true,maxInitialRequests:1,maxRework:0,testArgv:[process.execPath,'check.cjs'],protectedPaths:['check.cjs']});
 await page.reload();await page.getByTestId('local-project-add').first().waitFor();await page.getByTestId('local-new').click();
 const allowed=page.getByTestId('workflow-allowed-changes');for(const disclosure of await page.locator('details').filter({has:allowed}).all())if(await disclosure.getAttribute('open')===null)await disclosure.locator(':scope > summary').click();
 await allowed.fill('["answer.txt"]');await page.getByTestId('workflow-message').fill('README 문서에 parser regression check.cjs 검사 결과를 작성해줘');await page.getByTestId('workflow-send').click();
 const state=await wait(s=>s.plans.length===2&&s.plans.at(-1).checks.status==='PASS'&&s.plans.at(-1).tasks[0].brain?.capture?.status==='VALIDATED');
 const p=state.plans.at(-1);assert.ok(p.reporting);return {plan:p,preparedItems:p.brain.items};
}
(async()=>{
 await fs.mkdir(output,{recursive:true});base=await fs.mkdtemp(path.join(output,'native-'));project=path.join(base,'Synthetic parser project');await fs.mkdir(project);
 const check="const fs=require('node:fs');if(fs.readFileSync('answer.txt','utf8')!=='OK'){console.error('TEST answer must equal OK');process.exit(1)}console.log('TEST parser passed')";
 await fs.writeFile(path.join(project,'check.cjs'),check);await fs.writeFile(path.join(project,'package.json'),'{"name":"parser-fixture","version":"1.0.0"}');
 const engine=await stageEngine(desktop,base);wrapper=path.join(base,'entry.cjs');
 await fs.writeFile(wrapper,`
const {EngineClient}=require(${JSON.stringify(path.join(desktop,'engine-client.cjs'))}),start=EngineClient.prototype.start;EngineClient.prototype.start=function(){Object.assign(this.options,${JSON.stringify(engine)});return start.call(this);};
const {LocalRuntime}=require(${JSON.stringify(path.join(desktop,'local-runtime.cjs'))}),{EventEmitter}=require('node:events'),fs=require('node:fs/promises'),path=require('node:path'),{execFile}=require('node:child_process'),{promisify}=require('node:util'),exec=promisify(execFile);
const init=LocalRuntime.prototype.init,report=require(${JSON.stringify(path.join(desktop,'renderer/local-final-report.js'))});global.__brainTest={starts:[],implementationCount:0};
LocalRuntime.prototype.init=function(){if(!this.__brainFixture){this.__brainFixture=true;global.__brainRuntime=this;const runtime=this,git=this.git;this.providerReader=async()=>['codex','claude'].map(provider=>({provider,available:true,authenticated:true,authMethod:'API_KEY',path:'SYNTHETIC_NO_CLI',version:'TEST'}));
this.git=async(cwd,args)=>args[0]==='rev-parse'&&args[1]==='HEAD'?'a'.repeat(40):git.call(this,cwd,args);
this.gitView=async(projectId,cwd)=>({git:true,files:(await fs.readdir(cwd)).filter(name=>name.endsWith('.txt')).map(path=>({path,status:'??'})),diff:'SYNTHETIC Git metadata; real file hashes'});
this.createWorktree=async()=>{const folder=path.join(${JSON.stringify(base)},'tree-'+this.data.worktrees.length);await fs.mkdir(folder);await exec('git',['init','-q',folder]);for(const name of ['check.cjs','package.json'])await fs.copyFile(path.join(${JSON.stringify(project)},name),path.join(folder,name));const tree={path:folder,projectId:this.data.projects[0].id,status:'READY'};this.data.worktrees.push(tree);await this.persist();return tree;};
this.worktreeList=async()=>this.data.worktrees.map(tree=>({...tree,managed:true}));
this.createWorker=()=>{const worker=new EventEmitter();let stopped=false;worker.send=message=>{if(message.type==='stop'){stopped=true;setImmediate(()=>worker.emit('exit',0));return;}if(message.type!=='start')return;const n=__brainTest.starts.length;__brainTest.starts.push({provider:message.provider,text:message.text});setTimeout(async()=>{if(stopped)return;try{let text;if(message.text.startsWith('Independent Local Trusted review.')){const context=JSON.parse(message.text.split('\\n').at(-1));const evidence=context.evidence.find(e=>e.evidenceType==='command'&&e.status==='PASS');if(!evidence)throw Error('No real command evidence');text=JSON.stringify({status:'PASS',sourceFingerprint:context.sourceFingerprint,evidenceIds:[evidence.id],reviewedCriteria:[context.criterionId],reason:'SYNTHETIC reviewer cites the real executed command.'});}else{const good=__brainTest.implementationCount++>0;await fs.writeFile(path.join(message.cwd,'answer.txt'),good?'OK':'WRONG');const p=runtime.data.plans.find(p=>p.state==='RUNNING'),task=p.tasks[0];text=report.OPEN+JSON.stringify({planId:p.id,planVersion:p.version,reporterTaskId:task.id,coveredTaskIds:p.tasks.map(t=>t.id),summary:'검사 결과를 정리했어요.',changes:[{taskId:task.id,text:'자료 처리 결과를 수정했어요.'}],remaining:[]})+report.CLOSE;}
worker.emit('message',{kind:'identity',providerSessionId:'SYNTHETIC-THREAD-'+n});worker.emit('message',{kind:'text',text});worker.emit('message',{kind:'terminal',status:'COMPLETED'});worker.emit('exit',0);}catch(error){worker.emit('message',{kind:'terminal',status:'FAILED',error:error.message});worker.emit('exit',1);}},300);};return worker;};}return init.call(this);};
require(${JSON.stringify(path.join(desktop,'main.cjs'))});`);
 await launch();await app.evaluate(({dialog},folder)=>{dialog.showOpenDialog=async()=>({canceled:false,filePaths:[folder]});},project);await page.getByTestId('local-project-add').first().click();
 const projectId=(await invoke('local.snapshot')).projects[0].id,first=await run(projectId,true),task=first.plan.tasks[0],cid=task.brain.capture.candidateId;
 assert.equal(first.plan.checks.tasks[task.id].reworks.length,1);assert.ok(first.plan.checks.tasks[task.id].history.some(v=>v.assessment.status==='FAIL'));assert.equal(first.plan.checks.calls.filter(c=>c.kind==='review'&&c.status==='COMPLETED').length,1);
 const second=await runWorkflow(projectId);await fs.writeFile(path.join(output,'completed-plans.json'),JSON.stringify({first,second},null,2));assert.ok(second.preparedItems.some(item=>item.candidateId===cid));assert.ok(second.plan.tasks[0].brain.inclusion.candidateIds.includes(cid));
 const detail=await invoke('local.brain.detail',{projectId,candidateId:cid});assert.ok(detail.usage.some(x=>x.stage==='INCLUDED'));assert.ok(detail.usage.some(x=>x.stage==='OUTCOME_VERIFIED'));assert.ok(!detail.usage.some(x=>x.stage==='APPLIED'));
 const starts=await app.evaluate(()=>__brainTest.starts);assert.equal(starts.length,4);assert.match(starts[3].text,/WARM historical knowledge/);
 await page.getByTestId('local-project').selectOption(projectId);await page.locator('[data-action=local-conversation-select]').first().click();
 const options=page.locator('.local-compose-options[open]');if(await options.count())await options.locator(':scope > summary').click();
 await page.locator('.workflow-answer .final-outcome').filter({hasText:'검사 결과를 정리했어요.'}).waitFor();await page.locator('.workflow-answer [data-host-check-state="PASS"]').waitFor();
 const process=page.locator('.workflow-process');await process.waitFor();assert.equal(await process.getAttribute('open'),null);await process.locator(':scope > summary').click();assert.ok(await process.locator('.team-avatar').count()>0);await capture('agent-process.png');await process.locator(':scope > summary').click();assert.ok(!(await page.locator('.workflow-thread').innerText()).includes('<<<VORUVI_FINAL_REPORT_V1>>>'));await capture('conversation.png');
 await page.locator('[data-action=navigate][data-value=knowledge]').first().click();await page.getByTestId('wiki-page').waitFor();assert.equal(await page.getByTestId('wiki-graph').count(),0);await page.getByTestId('wiki-connections-tab').click();await page.locator('[data-action=wiki-overview]').click();await page.getByTestId('wiki-graph').waitFor();
 await page.locator('[data-action=wiki-node-open]').first().waitFor({state:'attached'});
 await page.waitForFunction(()=>[...document.querySelectorAll('[data-testid=wiki-graph] canvas')].some(canvas=>{const context=canvas.getContext('2d');return context&&context.getImageData(0,0,canvas.width,canvas.height).data.some((value,index)=>index%4===3&&value>0);}));
 await capture('knowledge.png');
 let languageJourney;if(globalThis.process.env.LANGUAGE_JOURNEY_CAPTURE_DIR)languageJourney=await require('./helpers/language-journey.cjs').verifyLanguageJourney({app,page,invoke,projectId,output:globalThis.process.env.LANGUAGE_JOURNEY_CAPTURE_DIR});
 const before=await invoke('local.snapshot');await app.close();app=null;await launch();const restored=await invoke('local.snapshot');assert.equal(restored.plans.length,before.plans.length);assert.equal(restored.sessions.length,before.sessions.length);assert.equal((await app.evaluate(()=>__brainTest.starts)).length,0);
 if(languageJourney){assert.equal(await page.locator('html').getAttribute('lang'),languageJourney.language);const notes=await invoke('local.brain.list',{projectId,query:''});assert.deepEqual(notes,languageJourney.knowledge);assert.ok(notes.items.some(n=>n.title===languageJourney.originalTitle&&n.content.includes(languageJourney.originalContent)));}
 assert.equal((await invoke('local.brain.detail',{projectId,candidateId:cid})).item.provenanceValid,true);assert.deepEqual(errors,[]);
 await fs.writeFile(path.join(output,'native-reviewed-brain.json'),JSON.stringify({status:'PASS',base,realProviderCalls:0,syntheticWorkerRuns:starts.length,realCommandExecution:true,repair:true,completedReviewBeforeCapture:true,retrievedInNextPlan:true,includedInNextRun:true,restartRestore:true,noRestartDispatch:true,uiErrors:errors,installation:'NOT_RUN',build:'NOT_RUN'},null,2));
 console.log('PASS native reviewed Brain: real command failure/rework/review/capture/next-request inclusion/SQLite restart; synthetic workers only.');
})().catch(async error=>{console.error(error);if(page)await capture('failure.png').catch(()=>{});process.exitCode=1;}).finally(async()=>{if(app)await app.close();});
