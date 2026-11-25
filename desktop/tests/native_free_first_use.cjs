// Real Electron/IPC/SQLite with an isolated profile. Provider transport is forbidden.
const {_electron}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict');
const {stageEngine}=require('./helpers/native-engine.cjs');
const desktop=path.resolve(__dirname,'..'),output=process.env.FIRST_USE_CAPTURE_DIR;
if(!output)throw Error('Set FIRST_USE_CAPTURE_DIR to a dedicated verification folder');
let app,page,base,profile,wrapper;const errors=[],matrix=[];
async function capture(name){await app.evaluate(async({BrowserWindow},file)=>{process.getBuiltinModule('fs').writeFileSync(file,(await BrowserWindow.getAllWindows()[0].webContents.capturePage()).toPNG());},path.join(output,name));}
async function launch(){const env={...process.env,AI_SUPERVISOR_TEST_STATE:profile};delete env.ELECTRON_RUN_AS_NODE;app=await _electron.launch({executablePath:path.join(desktop,'node_modules/electron/dist/electron.exe'),args:[wrapper,'--development-fixture','--user-data-dir='+path.join(base,'browser')],env});page=await app.firstWindow();page.setDefaultTimeout(15000);page.on('pageerror',e=>errors.push(e.message));await page.getByTestId('local-project-add').first().waitFor();}
async function language(value){await page.locator('[data-action=navigate][data-value=settings]').last().click();await page.getByTestId('interface-language').selectOption(value);await page.waitForFunction(v=>document.documentElement.lang===v&&!document.querySelector('#interface-language').disabled,value);await page.locator('[data-action=local-return-to-work]').click();}
(async()=>{
 await fs.mkdir(output,{recursive:true});base=await fs.mkdtemp(path.join(output,'native-'));profile=path.join(base,'profile');wrapper=path.join(base,'entry.cjs');const engine=await stageEngine(desktop,base);
 await fs.writeFile(wrapper,`const {EngineClient}=require(${JSON.stringify(path.join(desktop,'engine-client.cjs'))}),start=EngineClient.prototype.start;EngineClient.prototype.start=function(){Object.assign(this.options,${JSON.stringify(engine)});return start.call(this);};const {LocalRuntime}=require(${JSON.stringify(path.join(desktop,'local-runtime.cjs'))}),init=LocalRuntime.prototype.init;LocalRuntime.prototype.init=function(){global.__firstUseRuntime=this;this.providerReader=async()=>['codex','claude'].map(provider=>({provider,available:provider==='claude',authenticated:provider==='claude',version:'SYNTHETIC_UI_ONLY'}));this.createWorker=()=>{global.__forbiddenProviderAttempts=(global.__forbiddenProviderAttempts||0)+1;throw Error('REAL_PROVIDER_FORBIDDEN');};return init.call(this);};require(${JSON.stringify(path.join(desktop,'main.cjs'))});`);
 await launch();await language('en');
 assert.equal(await page.locator('.workflow-first-steps li').count(),3);await capture('empty-en.png');
 const folder=path.join(base,'synthetic-project');await fs.mkdir(folder);await fs.writeFile(path.join(folder,'notes.txt'),'Synthetic test material. No customer data.');
 // Substitute only the native folder-dialog result; use the actual project picker IPC and persistence.
 await app.evaluate(({dialog},folder)=>{dialog.showOpenDialog=async()=>({canceled:false,filePaths:[folder]});},folder);
 await page.getByTestId('first-project-pick').click();await page.getByTestId('workflow-message').waitFor();
 await page.getByTestId('local-new').click();await page.getByTestId('workspace-agent').selectOption('claude');await page.locator('.local-direct-options > summary').click();await page.getByTestId('local-create').click();await page.getByTestId('local-new').click();await page.getByTestId('workflow-message').fill('Preserve this exact draft.');
 await language('ko');assert.equal(await page.getByTestId('workflow-message').inputValue(),'Preserve this exact draft.');
 await page.locator('[data-action=workflow-example]').first().click();assert.equal(await page.getByTestId('workflow-message').inputValue(),'Preserve this exact draft.');
 await page.getByTestId('workflow-message').fill('');await page.locator('[data-action=workflow-example]').first().click();assert.match(await page.getByTestId('workflow-message').inputValue(),/파일은 수정하지/);
 const before=await page.evaluate(()=>aiSupervisor.invoke('local.snapshot',{}));assert.equal(before.ok,true);const project=before.data.projects[0];assert.ok(project);assert.equal(project.workflow,undefined);assert.equal(before.data.membership.price.mode,'FREE');assert.equal(before.data.sessions.length,1);
 for(const lang of ['en','ko']){await language(lang);for(const theme of ['light','dark'])for(const [width,height,scale] of [[1440,900,1],[1024,768,1],[1024,768,1.5]]){
  await app.evaluate(({BrowserWindow,nativeTheme},v)=>{nativeTheme.themeSource=v.theme;const w=BrowserWindow.getAllWindows()[0];w.setContentSize(v.width,v.height);w.webContents.setZoomFactor(v.scale);},{theme,width,height,scale});await page.emulateMedia({colorScheme:theme,reducedMotion:'reduce'});await page.waitForTimeout(100);
  const shape=await page.evaluate(()=>({overflow:document.documentElement.scrollWidth>innerWidth+1,choices:document.querySelectorAll('#workflow-ready-provider,#workflow-provider').length,steps:document.querySelectorAll('.workflow-ready-step').length,sendVisible:document.querySelector('[data-action=workflow-send]').getBoundingClientRect().bottom<=innerHeight}));assert.equal(shape.overflow,false);assert.equal(shape.choices,0);assert.equal(shape.steps,3);assert.equal(shape.sendVisible,true);matrix.push({lang,theme,width,height,scale,...shape});await capture(`entry-${lang}-${theme}-${width}-${scale}.png`);
 }}
 await app.evaluate(({BrowserWindow})=>{const w=BrowserWindow.getAllWindows()[0];w.setContentSize(1280,800);w.webContents.setZoomFactor(1);});
 // Verify the actual native session selects its AI once and combines permissions, without dispatch.
 await page.locator('[data-action=local-session-select][data-value="'+before.data.sessions[0].id+'"]').click();
 await page.getByTestId('local-message').fill('Synthetic native consent check. Do not dispatch.');
 for(const lang of ['en','ko']){
  await language(lang);if(!await page.locator('.local-compose-options').evaluate(n=>n.open))await page.locator('.local-compose-options > summary').click();
  await page.getByTestId('task-permission').selectOption('PROJECT_AUTO');
  assert.equal(await page.getByTestId('task-confirm').count(),0);assert.equal(await page.locator('.local-composer input[type=checkbox]').count(),1);
  assert.equal(await page.getByTestId('local-send').isDisabled(),true);await page.locator('#local-consent').check();assert.equal(await page.getByTestId('local-send').isEnabled(),true);
  const label=await page.locator('.local-consent').innerText();assert.equal(/[가-힣]/.test(label),lang==='ko');await capture('combined-consent-'+lang+'.png');
  await page.locator('.local-compose-options > summary').click();await app.evaluate(({BrowserWindow})=>{const w=BrowserWindow.getAllWindows()[0];w.setContentSize(1024,768);w.webContents.setZoomFactor(1.5);});
  const compact=await page.evaluate(()=>({overflow:document.documentElement.scrollWidth>innerWidth+1,consentBottom:document.querySelector('.local-consent').getBoundingClientRect().bottom,height:innerHeight}));assert.equal(compact.overflow,false);assert.ok(compact.consentBottom<=compact.height,JSON.stringify(compact));await capture('combined-consent-small-'+lang+'.png');
  await app.evaluate(({BrowserWindow})=>{const w=BrowserWindow.getAllWindows()[0];w.setContentSize(1280,800);w.webContents.setZoomFactor(1);});await page.locator('.local-compose-options > summary').click();
  await page.getByTestId('task-permission').selectOption('MANUAL');assert.equal(await page.locator('#local-consent').isChecked(),false);
 }
 await page.getByTestId('local-new').click();await page.getByTestId('workflow-setup-open').click();
 assert.equal(await page.getByTestId('workflow-setup').locator('input[type=checkbox]').count(),1);
 assert.match(await page.getByTestId('workflow-check-policy').innerText(),/검사하지 않은|unchecked/);assert.equal(await page.getByTestId('workflow-configure').isDisabled(),true);
 await language('en');assert.doesNotMatch(await page.getByTestId('workflow-setup').innerText(),/[가-힣]/);await page.getByTestId('workflow-consent').check();await capture('combined-project-permission-en.png');
 await language('ko');assert.equal(await page.getByTestId('workflow-consent').isChecked(),false);assert.equal(await page.getByTestId('workflow-configure').isDisabled(),true);
 await page.getByTestId('workflow-consent').check();await capture('combined-project-permission-ko.png');await page.getByTestId('workflow-configure').click();await page.getByTestId('workflow-setup').waitFor({state:'hidden'});
 const configured=await page.evaluate(()=>aiSupervisor.invoke('local.snapshot',{}));const savedGrant=configured.data.projects[0].workflow;
 assert.equal(savedGrant.provider,'claude');assert.equal(savedGrant.permission,'MANUAL');assert.equal(savedGrant.consent,true);assert.deepEqual(savedGrant.testArgv,[]);
 await page.reload();await page.getByTestId('workflow-entry').waitFor();assert.match(await page.locator('.local-compose-options > summary').innerText(),/Claude Code/);const blankRestored=await page.evaluate(()=>aiSupervisor.invoke('local.snapshot',{}));assert.deepEqual(blankRestored.data.projects[0].workflow,savedGrant);
 const {fixture,checks}=require('./final-report-fixture.cjs'),{p}=fixture();p.projectId=project.id;p.goal='Update the synthetic code and ask another AI to review the changes.';p.workflow={};p.preferred='claude';p.basePath=folder;p.createdAt='2026-11-18T00:00:00Z';p.completedAt='2026-11-18T00:01:00Z';p.analysis={questions:[]};p.gaps=[];checks(p,'NOT_RUN');p.checks.configured=false;p.checks.contract.policy={enabled:false,maxRework:0};p.checks.contract.budget={codex:0,claude:0};
 await app.evaluate(async(_,p)=>{const r=global.__firstUseRuntime;r.data.plans.push(p);r.data.sessions.push(...p.tasks.map(t=>({id:t.sessionId,projectId:p.projectId,provider:t.provider,planId:p.id,planTaskId:t.id,runId:t.runId,cwd:r.data.projects[0].path,state:'COMPLETED',messages:[{id:'m-'+t.id,role:'assistant',runId:t.runId,text:t.result?.summary||''}],logs:[],approvals:[],createdAt:p.createdAt,updatedAt:p.completedAt})));await r.persist();r.broadcast();},p);
 await page.reload();await page.getByTestId('local-project').selectOption(project.id);await page.locator('[data-action=local-conversation-select]').first().click();await page.getByTestId('workflow-message').fill('Keep this follow-up.');await page.locator('[data-action=workflow-follow-up]').click();await page.waitForFunction(()=>document.activeElement?.id==='workflow-message');assert.equal(await page.getByTestId('workflow-message').inputValue(),'Keep this follow-up.');assert.equal(await page.getByTestId('workflow-message').evaluate(n=>document.activeElement===n),true);await capture('follow-up-ko.png');
 const rowCount=await page.getByTestId('conversation-list').locator('.local-session-row').count();
 await app.evaluate(()=>{const r=global.__firstUseRuntime;r.providers=r.providers.map(provider=>({...provider,available:true,authenticated:true}));r.broadcast();});
 await page.getByTestId('local-review-suggestion').getByRole('button',{name:'Codex에게 검토 맡기기'}).waitFor();
 await capture('review-suggestion-ko.png');
 await page.getByTestId('local-handoff-open').click();await page.getByTestId('local-handoff-preview').locator('pre').waitFor();await capture('handoff-preview-ko.png');
 assert.match(await page.getByTestId('local-handoff-preview').innerText(),/Codex.*검토 요청/);
 await page.getByTestId('local-handoff-confirm').click();await page.getByTestId('local-message').waitFor();
 assert.equal(await page.getByTestId('conversation-list').locator('.local-session-row').count(),rowCount);
 assert.equal(await page.locator('.workflow-process').count(),1);assert.equal(await page.getByTestId('local-send').isDisabled(),true);
 assert.equal(await page.locator('#local-consent').isChecked(),false);assert.match(await page.getByTestId('local-message').inputValue(),/검토해 주세요/);
 await capture('handoff-draft-ko.png');
 const retired=await app.evaluate(async()=>{
  const runtime=global.__firstUseRuntime;
  const inputs=['order,amount\n1,10\n','order,amount\n1,10\n2,20\n'].map((text,i)=>({name:'synthetic-'+i+'.csv',data:Buffer.from(text).toString('base64')}));
  const preview=await runtime.store('factory.preview',{text:'여러 CSV 파일을 합치고 중복을 제거해 줘',inputs});
  await runtime.store('factory.confirm',{token:preview.token,requestId:'retired-feature-fixture',approved:true});
  const project=runtime.data.projects[0],now=Date.now();
  const watch={version:1,id:'archived-fixture-pr',quoteId:'archived-fixture-quote',projectId:project.id,workflowId:project.workflow.id,provider:'claude',url:'https://github.com/test/repo/pull/1',head:'a'.repeat(40),grantId:'archived-fixture-grant',stamp:'b'.repeat(64),allowedChanges:[],maxProviderRequests:1,maxRework:0,state:'WATCHING',createdAt:new Date(now).toISOString(),expiresAt:new Date(now+3600000).toISOString(),checkedAt:null,reason:'Synthetic prior history',remoteStatus:'NOT_CHECKED',events:[{id:'keep-old-result',kind:'REVIEW_CHANGE',text:'Keep old result',digest:'c'.repeat(64)}],planId:null,preflight:null};
  runtime.data.followups=[watch];await runtime.persist();
  return {factory:await runtime.store('factory.status',{}),watch};
 });
 assert.equal(retired.factory.tools.length,1);assert.equal(retired.factory.runs.length,1);
 for(const [action,payload] of [['factory.status',{}],['local.followup.check',{followupId:retired.watch.id}]]){
  const response=await page.evaluate(({action,payload})=>aiSupervisor.invoke(action,payload),{action,payload});
  assert.equal(response.ok,false);assert.equal(response.error.code,'BOUNDARY_DENIED');
 }
 assert.equal(await page.getByTestId('factory-open').count(),0);assert.equal(await page.locator('.pr-followup-panel').count(),0);
 const workerAttemptsBeforeRestart=await app.evaluate(()=>global.__forbiddenProviderAttempts||0);assert.equal(workerAttemptsBeforeRestart,0);
 await app.close();app=null;await launch();const restored=await page.evaluate(()=>aiSupervisor.invoke('local.snapshot',{}));assert.equal(restored.data.projects.length,1);assert.equal(restored.data.plans.length,1);assert.equal(restored.data.sessions.length,p.tasks.length+2);assert.deepEqual(restored.data.projects[0].workflow,savedGrant);assert.equal(restored.data.sessions.at(-1).handoff.planId,p.id);assert.equal(restored.data.sessions.at(-1).providerSessionId,null);await page.getByTestId('local-message').waitFor();assert.equal(await page.getByTestId('conversation-list').locator('.local-session-row').count(),rowCount);assert.equal(await page.locator('.workflow-process').count(),1);assert.equal(restored.data.membership.price.mode,'FREE');assert.equal(await app.evaluate(()=>global.__forbiddenProviderAttempts||0),0);assert.deepEqual(errors,[]);
 const restoredFactory=await app.evaluate(()=>global.__firstUseRuntime.store('factory.status',{}));
 assert.deepEqual(restoredFactory.tools,retired.factory.tools);assert.deepEqual(restoredFactory.runs,retired.factory.runs);
 assert.equal(restored.data.followups[0].state,'PAUSED');assert.deepEqual(restored.data.followups[0].events,retired.watch.events);
 await fs.writeFile(path.join(output,'native-results.json'),JSON.stringify({status:'PASS',kind:'REAL_ELECTRON_SYNTHETIC_PROVIDER_STATUS_AND_COMPLETED_RECORDS',matrix,projectPicker:'REAL_IPC_SYNTHETIC_DIALOG_SELECTION',restartRecords:true,existingPermissionsUnchanged:true,combinedConsent:true,syntheticProjectGrantPersisted:true,handoffPersisted:true,reviewRecommendation:true,retiredWorkspaceDataPreserved:true,providerCalls:0,workerAttemptsBeforeRestart,workerAttemptsAfterRestart:await app.evaluate(()=>global.__forbiddenProviderAttempts||0),installation:'NOT_RUN',packaging:'NOT_RUN',realAiCompletion:'NOT_RUN',errors},null,2));console.log('PASS real Electron: bilingual workspace, combined consent, review handoff, and SQLite restart. Retired tools and PR history preserved, retired actions denied. Provider calls: 0.');
})().catch(async e=>{console.error(e);if(page)await capture('native-failure.png').catch(()=>{});process.exitCode=1;}).finally(async()=>{if(app)await app.close();});
