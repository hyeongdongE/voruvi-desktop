// Real Windows Electron, IPC and SQLite; synthetic execution records and a forbidden Provider transport.
// Does not build, install, approve, execute model requests or touch the primary profile.
const {_electron}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict');
const {stageEngine}=require('./helpers/native-engine.cjs');
const desktop=path.resolve(__dirname,'..'),output=process.env.HERDR_CAPTURE_DIR;
if(!output)throw Error('HERDR_CAPTURE_DIR must point to a dedicated verification directory');
let base,profile,wrapper,engine,app,page;const errors=[],results=[];
async function capture(name){
 await app.evaluate(async({BrowserWindow},file)=>{const picture=await BrowserWindow.getAllWindows()[0].webContents.capturePage();process.getBuiltinModule('fs').writeFileSync(file,picture.toPNG());},path.join(output,name));
}
async function launch(){
 const env={...process.env,AI_SUPERVISOR_TEST_STATE:profile};delete env.ELECTRON_RUN_AS_NODE;
 app=await _electron.launch({executablePath:path.join(desktop,'node_modules/electron/dist/electron.exe'),args:[wrapper,'--development-fixture','--user-data-dir='+path.join(base,'browser')],env});
 page=await app.firstWindow();page.setDefaultTimeout(12000);page.on('pageerror',e=>errors.push(e.message));
 await page.getByTestId('local-project-add').first().waitFor();
 const snapshot=await page.evaluate(()=>window.aiSupervisor.invoke('local.snapshot',{}));assert.equal(snapshot.ok,true);
}
(async()=>{
 await fs.mkdir(output,{recursive:true});base=await fs.mkdtemp(path.join(output,'native-'));profile=path.join(base,'profile');wrapper=path.join(base,'entry.cjs');engine=await stageEngine(desktop,base);
 await fs.writeFile(wrapper,`const {EngineClient}=require(${JSON.stringify(path.join(desktop,'engine-client.cjs'))}),engineStart=EngineClient.prototype.start;EngineClient.prototype.start=function(){Object.assign(this.options,${JSON.stringify(engine)});return engineStart.call(this);};const {LocalRuntime}=require(${JSON.stringify(path.join(desktop,'local-runtime.cjs'))});
const init=LocalRuntime.prototype.init;
LocalRuntime.prototype.init=function(){global.__uxRuntime=this;this.providerReader=async()=>['codex','claude'].map(provider=>({provider,available:false,authenticated:false,version:'SYNTHETIC_UI_ONLY'}));this.createWorker=()=>{global.__forbiddenProviderAttempts=(global.__forbiddenProviderAttempts||0)+1;throw Error('REAL_PROVIDER_FORBIDDEN');};return init.call(this);};
require(${JSON.stringify(path.join(desktop,'main.cjs'))});
`);
 await launch();
 const policy=await page.evaluate(()=>window.aiSupervisor.invoke('local.snapshot',{}));assert.equal(policy.data.membership.label,'Voruvi');assert.equal(policy.data.membership.developmentAvailable,false);assert.equal(policy.data.membership.price.mode,'FREE');
  await page.locator('[data-action=navigate][data-value=settings]').first().click();await page.getByTestId('interface-language').selectOption('ko');await page.waitForFunction(()=>document.documentElement.lang==='ko'&&!document.querySelector('#interface-language').disabled);await page.getByRole('button',{name:'내 기록 내보내기',exact:true}).click();assert.doesNotMatch(await page.getByTestId('page').innerText(),/Plus|Free|멤버십|크레딧|14일|청구/);await capture('native-free-records.png');await page.getByTestId('nav-requests').click();
 const {fixture,checks}=require('./final-report-fixture.cjs'),{p}=fixture();p.goal='로그인 오류를 수정하고 화면 안내를 정리해 주세요';p.createdAt='2026-11-16T00:00:00Z';p.completedAt='2026-11-16T00:01:12Z';checks(p,'NOT_RUN');p.checks.configured=false;p.checks.contract.policy={enabled:false,maxRework:0};p.checks.contract.budget={codex:0,claude:0};p.workflow={};p.analysis={questions:[]};p.gaps=[];
 await fs.mkdir(path.join(base,'synthetic-project'),{recursive:true});
 const project=await app.evaluate(async(_,folder)=>{const r=global.__uxRuntime;if(r.data.projects.length)throw Error('Use a fresh verification profile');return r.addProject(folder);},path.join(base,'synthetic-project'));
 p.projectId=project.id;
 await app.evaluate(async(_,p)=>{
  const r=global.__uxRuntime;r.data.projects.find(x=>x.id===p.projectId).name='합성 화면 검증';
  r.data.sessions.push(...p.tasks.map(t=>({id:t.sessionId,projectId:p.projectId,provider:t.provider,planId:p.id,planTaskId:t.id,runId:t.runId,cwd:r.data.projects[0].path,state:'COMPLETED',messages:[{id:'m-'+t.id,role:'assistant',runId:t.runId,text:t.result?.summary||''}],logs:[],approvals:[],createdAt:p.createdAt,updatedAt:p.completedAt})),{id:'synthetic-failure',projectId:p.projectId,provider:'claude',state:'FAILED',runId:'synthetic-failed-run',title:'연결 오류 확인 예시',cwd:r.data.projects[0].path,messages:[],logs:[],approvals:[],error:'합성 오류: 실제 Provider를 호출하지 않았습니다.',createdAt:p.createdAt});
  r.data.plans.push(p);await r.persist();r.broadcast();
 },p);
 await page.reload();await page.getByTestId('local-project').selectOption(project.id);await page.locator('[data-action=local-conversation-select]').first().click();
 const companion=await page.evaluate(projectId=>window.aiSupervisor.invoke('local.companion.preview',{projectIds:[projectId]}),project.id);assert.equal(companion.ok,true);assert.equal(companion.data.transport,'NOT_CONNECTED');assert.deepEqual(companion.data.actions,[]);assert.equal(JSON.stringify(companion.data).includes(p.goal),false);assert.equal(JSON.stringify(companion.data).includes(path.join(base,'synthetic-project')),false);
 const processRow=page.locator('.workflow-process');await processRow.waitFor();assert.equal(await processRow.evaluate(n=>n.open),false);
 assert.equal(await processRow.locator('.workflow-team-preview .team-avatar').count(),2);
 await processRow.locator(':scope>summary').click();assert.equal(await processRow.locator('.agent-process').count(),2);
 await capture('native-team-expanded.png');await processRow.locator(':scope>summary').click();
 await page.locator('#local-detail-open').click();await page.getByTestId('local-details').waitFor();await capture('native-details.png');await page.keyboard.press('Escape');assert.equal(await page.getByTestId('local-details').count(),0);
 for(const theme of ['light','dark'])for(const [width,height] of [[1440,900],[1280,800],[1024,768]])for(const scale of [1,1.25,1.5]){
  await app.evaluate(({BrowserWindow,nativeTheme},{theme,width,height,scale})=>{nativeTheme.themeSource=theme;const w=BrowserWindow.getAllWindows()[0];w.setContentSize(width,height);w.webContents.setZoomFactor(scale);},{theme,width,height,scale});
  await page.emulateMedia({colorScheme:theme,reducedMotion:'reduce'});
  await page.waitForTimeout(180);
  const shape=await page.evaluate(()=>{const c=document.querySelector('.workflow-composer').getBoundingClientRect(),summary=document.querySelector('.workflow-process>summary');return {width:innerWidth,height:innerHeight,dark:matchMedia('(prefers-color-scheme:dark)').matches,surface:getComputedStyle(document.querySelector('.local-main')).backgroundColor,overflow:document.documentElement.scrollWidth>innerWidth+1,composerBottom:c.bottom,composerTop:c.top,processOverflow:summary.scrollWidth>summary.clientWidth+1,logoLoaded:[...document.querySelectorAll('.brand-wordmark')].some(n=>n.complete&&n.naturalWidth>0)};});
  results.push({theme,width,height,scale,shape});assert.equal(shape.overflow,false);assert.equal(shape.processOverflow,false);assert.ok(shape.composerBottom<=shape.height+1&&shape.composerTop>=0);assert.equal(shape.logoLoaded,true);
  assert.equal(shape.dark,theme==='dark');assert.equal(shape.surface,theme==='dark'?'rgb(28, 32, 39)':'rgb(255, 255, 255)');await capture(`native-${theme}-${width}-${height}-${scale}.png`);
 }
 const workerAttempts=await app.evaluate(()=>global.__forbiddenProviderAttempts||0);assert.equal(workerAttempts,0);
 await page.locator('[data-action=navigate][data-value=settings]').first().click();await page.locator('[data-action=preferences-background]').check();await page.locator('[data-action=preferences-compact]').check();await page.waitForFunction(()=>document.body.dataset.density==='compact');await capture('native-compact-settings.png');
 await app.close();app=null;await launch();
 await page.waitForFunction(()=>document.body.dataset.density==='compact');await page.locator('[data-action=navigate][data-value=settings]').first().click();await page.getByRole('button',{name:'화면 설정 초기화',exact:true}).click();await page.waitForFunction(()=>document.body.dataset.density==='comfortable');assert.equal(await page.locator('[data-action=preferences-background]').isChecked(),true);await page.getByTestId('nav-requests').click();
 await page.getByTestId('local-project').selectOption(project.id);await page.locator('[data-action=local-conversation-select]').first().click();await page.locator('.workflow-process').waitFor();assert.equal(await page.locator('.workflow-team-preview .team-avatar').count(),2);
 const restored=await page.evaluate(()=>window.aiSupervisor.invoke('local.snapshot',{}));assert.equal(restored.data.plans.length,1);assert.equal(restored.data.sessions.length,3);assert.equal(await app.evaluate(()=>global.__forbiddenProviderAttempts||0),0);assert.deepEqual(errors,[]);
 await fs.writeFile(path.join(output,'native-results.json'),JSON.stringify({status:'PASS',kind:'REAL_ELECTRON_SYNTHETIC_RECORDS',matrix:results,restartRestored:true,compactSettingRestored:true,layoutResetPreservesBackground:true,providerCalls:0,workerAttempts,errors,installation:'NOT_RUN',packaging:'NOT_RUN'},null,2));
 console.log('PASS Windows Electron UI: 18 actual window/theme/zoom combinations, team disclosure, detail Escape, isolated SQLite restart restore; 0 Provider calls. No packaging or installation.');
})().catch(async error=>{console.error(error);if(page)await capture('native-failure.png').catch(()=>{});process.exitCode=1;}).finally(async()=>{if(app)await app.close();});
