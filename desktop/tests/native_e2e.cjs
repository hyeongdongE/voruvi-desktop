const { _electron:electron }=require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const path=require('node:path'),fs=require('node:fs/promises'),assert=require('node:assert/strict');
const {spawn}=require('node:child_process');const {createInterface}=require('node:readline');const {createHash,randomUUID}=require('node:crypto');
const base=process.env.AI_SUPERVISOR_E2E_WORK;
const exe=process.env.AI_SUPERVISOR_E2E_EXE;
if(!base||!exe)throw new Error('Set AI_SUPERVISOR_E2E_WORK and AI_SUPERVISOR_E2E_EXE');
const run=path.join(base,'native-e2e-'+randomUUID());
const output=path.join(base,'results/screenshots');
const checks=[];let app,page,fixture;
function checked(name,details={}){checks.push({name,status:'PASS',...details});console.log(JSON.stringify({name,status:'PASS'}));}
async function launch(extra={}){
 app=await electron.launch({executablePath:exe,args:['--development-fixture'],env:{...process.env,PATH:process.env.SystemRoot+'\\System32',AI_SUPERVISOR_TEST_STATE:path.join(run,'profile'),...extra},timeout:30000});
 page=await app.firstWindow();await app.evaluate(({BrowserWindow})=>BrowserWindow.getAllWindows()[0].setContentSize(1440,1000));await page.setViewportSize({width:1440,height:1000});
 await page.waitForSelector('[data-testid="nav-knowledge"]',{timeout:30000}).catch(async error=>{console.error('SAFE_STARTUP_TRACE '+JSON.stringify({url:page.url(),body:(await page.locator('body').innerText().catch(()=>'' )).slice(-1200),status:await page.evaluate(()=>window.aiSupervisor?.invoke('app.status',{})).catch(()=>({unavailable:true}))}));throw error;});
 const errors=[];page.on('pageerror',e=>errors.push(e.message));return errors;
}
async function click(id){await page.getByTestId(id).first().click();if(/^company-(draft|approve|request|cancel)$/.test(id)){await page.getByTestId('operation-confirm').waitFor();assert.equal(await page.locator('.permission-facts>div').count(),11);assert.match(await page.getByTestId('review-subject').innerText(),/프로젝트|작업/);const identity=await invoke('auth.session');assert.ok(identity.data.session.principal.display_name);assert.ok((await page.getByTestId('review-subject').innerText()).includes(identity.data.session.principal.display_name));await shot('Permission-'+id);await page.getByTestId('operation-confirm').click();}}
async function nav(route){const direct=page.getByTestId('nav-'+route);if(await direct.isVisible()){await direct.click();return;}const link=page.locator(`[data-action="navigate"][data-value="${route}"]:visible`).first();if(await link.count()){await link.click();return;}await page.locator('[data-action="navigate"][data-value="dashboard"]:visible').first().click();await page.getByTestId('nav-'+route).click();}
async function shot(name){await page.screenshot({path:path.join(output,name+'.png'),fullPage:true});}
async function pick(paths){await app.evaluate(({dialog},files)=>{dialog.showOpenDialog=async()=>({canceled:false,filePaths:files});},paths);await click('files-pick');await page.locator('#import-consent').check();}
async function invoke(action,payload={}){return page.evaluate(({action,payload})=>window.aiSupervisor.invoke(action,payload),{action,payload});}
async function startFixture(){
 const repository=process.env.AI_SUPERVISOR_WSL_REPOSITORY;
 if(!repository||!repository.startsWith('/'))throw new Error('Set the explicit disposable development repository path');
 const child=spawn('wsl.exe',['-d',process.env.AI_SUPERVISOR_WSL_DISTRO||'Ubuntu-24.04','--cd',repository,'--','env','PYTHONPATH='+repository,repository+'/.venv/bin/python','-B',repository+'/desktop/tools/company_fixture.py'],{stdio:['pipe','pipe','pipe'],windowsHide:true});
 const waiting=[],queued=[];createInterface({input:child.stdout}).on('line',line=>{let item;try{item=JSON.parse(line);}catch{return;}const callback=waiting.shift();callback?callback(item):queued.push(item);});
 child.stderr.resume();const next=()=>queued.length?Promise.resolve(queued.shift()):new Promise((resolve,reject)=>{const timer=setTimeout(()=>reject(new Error('Fixture timeout')),30000);waiting.push(value=>{clearTimeout(timer);resolve(value);});});
 const config=await next();let reachable=false;for(let attempt=0;attempt<10;attempt++){try{const response=await fetch(config.base_url+'/api/health',{signal:AbortSignal.timeout(2000)});const data=await response.json();if(data.development_fixture_id===config.fixture_id){reachable=true;break;}}catch{}await new Promise(resolve=>setTimeout(resolve,200));}if(!reachable){child.stdin.end();throw new Error('Windows→WSL Fixture health preflight failed');}
 return {child,config,request:async value=>{child.stdin.write(JSON.stringify(value)+'\n');return next();}};
}
(async()=>{
 await fs.mkdir(run,{recursive:true});await fs.mkdir(output,{recursive:true});
 const source=path.join(run,'TEST-native-reference.md'),text='# TEST native reference\nExact original references remain raw and traceable after restart.\n';
 await fs.writeFile(source,text);const digest=createHash('sha256').update(text).digest('hex');
 let errors=await launch();
 const initial=await invoke('app.status');assert.equal(initial.ok,true);const workspace=initial.data.workspace.id;
 assert.equal(initial.data.engine.platform,'nt');assert.equal(initial.data.capabilities.execution,false);
 assert.equal(await page.evaluate(()=>typeof require),'undefined');
 const layout=await page.evaluate(()=>({width:innerWidth,sidebar:document.querySelector('.sidebar').getBoundingClientRect().width,topbar:document.querySelector('.topbar').getBoundingClientRect().height,font:getComputedStyle(document.body).fontFamily}));
 assert.equal(layout.width,1440);assert.equal(layout.sidebar,232);assert.equal(layout.topbar,52);
 assert.equal(await page.getByTestId('view-level').inputValue(),'basic');assert.match(await page.locator('#page').innerText(),/무엇을 도와드릴까요/);await shot('Dashboard');await page.getByTestId('view-level').selectOption('details');await shot('Dashboard-details');await page.getByTestId('view-level').selectOption('expert');await shot('Dashboard-expert');await page.getByTestId('view-level').selectOption('basic');checked('native-three-presentation-levels-preserve-default-basic');checked('packaged-native-window-bundled-engine-restricted-PATH',layout);
 await nav('knowledge');await pick([source]);assert.equal(await page.locator('.permission-facts>div').count(),8);await shot('Permission-import');await page.keyboard.press('Escape');assert.equal((await invoke('knowledge.list')).data.sources.length,0);checked('native-import-decline-keeps-original-and-sends-no-ingest');await pick([source]);await click('knowledge-import');
 await page.waitForFunction(()=>!document.querySelector('[data-testid="dialog"]'));
 const list=await invoke('knowledge.list');assert.equal(list.data.sources.length,1);const first=list.data.sources[0];
 assert.equal(first.content_hash,digest);assert.equal(first.status,'RAW');assert.equal(first.verification,'NOT_RUN');assert.ok(first.candidates[0].candidate_id);
 await page.locator(`[data-action="knowledge-read"][data-value="${first.source_id}"]`).click();
 await page.getByTestId('source-integrity').waitFor();await shot('Knowledge');await page.getByTestId('view-level').selectOption('expert');await page.getByTestId('source-hash').waitFor();assert.equal(await page.getByTestId('source-hash').innerText(),digest);
 await shot('Knowledge-expert');checked('native-GUI-real-Gateway-raw-candidate-provenance');
 await page.locator('[data-action="drawer-tab"][data-value="content"]').click();assert.equal(await page.getByTestId('source-content').innerText(),text);
 const receipt=path.join(run,'TEST-source-receipt.json');await app.evaluate(({dialog},file)=>{dialog.showSaveDialog=async()=>({canceled:false,filePath:file});},receipt);
 await click('knowledge-export');await page.waitForTimeout(150);const exported=JSON.parse(await fs.readFile(receipt,'utf8'));assert.equal(exported.content_hash,digest);assert.equal(exported.company_evidence,false);checked('native-source-receipt-export-no-company-evidence');
 await click('drawer-close');
 const good=path.join(run,'TEST-second-reference.md'),bad=path.join(run,'TEST-blocked-reference.md');await fs.writeFile(good,'# TEST second\nIndependent references never authorize provider execution.\n');await fs.writeFile(bad,'TEST synthetic blocked credential '+ 'sk-proj-'+'X'.repeat(32));
 await pick([good,bad]);await click('knowledge-import');await page.getByTestId('import-errors').waitFor();
 assert.match(await page.getByTestId('import-errors').innerText(),/1건 저장.*1건 저장 실패/s);assert.equal((await invoke('knowledge.list')).data.sources.length,2);checked('mixed-real-import-explicit-partial-result-secret-rejected');await click('dialog-close');
 const changed=path.join(run,'TEST-selected-change.md');await fs.writeFile(changed,'TEST selected exact bytes A');await pick([changed]);const selectedStat=await fs.stat(changed);await fs.writeFile(changed,'TEST selected exact bytes B');await fs.utimes(changed,selectedStat.atime,selectedStat.mtime);await click('knowledge-import');await page.getByTestId('import-errors').waitFor();assert.match(await page.getByTestId('import-errors').innerText(),/STALE|BOUNDARY_DENIED/);assert.equal((await invoke('knowledge.list')).data.sources.length,2);checked('selection-mutation-same-size-restored-mtime-denied');await click('dialog-close');
 await page.getByTestId('view-level').selectOption('basic');await nav('new-request');const draft='\n  Run committed tests\n  ';await page.getByTestId('instruction').fill(draft);await page.locator('#criteria').fill('VALUE equals 1');await click('draft-save');await page.waitForFunction(()=>document.querySelector('#draft-save-status')?.textContent==='초안 저장됨');
 await click('plan-preview');await page.waitForFunction(()=>document.querySelector('.preview'));await shot('NewRequest');checked('native-exact-draft-existing-parser-preview-no-execution');
 await nav('settings');await shot('Settings');await nav('login');await shot('Login');await nav('dashboard');await nav('onboarding');await shot('Onboarding');
 await nav('settings');const billingTab=page.locator('[data-action="settings-tab"][data-value="billing"]');if(await billingTab.count())await billingTab.click();
 const billing=page.locator('[data-action="navigate"][data-value="billing"]');if(await billing.count()){await billing.first().click();await shot('Billing');}
 assert.deepEqual(errors,[]);await app.close();app=null;
 errors=await launch();assert.equal((await invoke('app.status')).data.workspace.id,workspace);await nav('new-request');assert.equal(await page.getByTestId('instruction').inputValue(),draft);assert.equal((await invoke('knowledge.list')).data.sources.find(s=>s.source_id===first.source_id).content_hash,digest);checked('native-close-restart-exact-draft-and-source-persistence');await app.close();app=null;
 fixture=await startFixture();errors=await launch({AI_SUPERVISOR_FIXTURE_URL:fixture.config.base_url,AI_SUPERVISOR_FIXTURE_ID:fixture.config.fixture_id});page.on('console',m=>{if(m.text().startsWith('SAFE_TRACE'))console.log(m.text());});await page.evaluate(()=>{const original=SupervisorRuntime.prototype.call;SupervisorRuntime.prototype.call=async function(action,payload){if(action.startsWith('company.'))console.log('SAFE_TRACE '+JSON.stringify({action,stage:'begin',busy:this.state.busy,selected_task:this.state.detail?.task?.task_id}));const result=await original.call(this,action,payload);if(action.startsWith('company.'))console.log('SAFE_TRACE '+JSON.stringify({action,stage:'end',busy:this.state.busy,selected_task:this.state.detail?.task?.task_id,result_task:result.task?.task_id,test:result.verification?.assurance?.test?.status}));return result;};});
 await nav('settings');await nav('login');await page.locator('#exchange-code').fill(fixture.config.exchange_code);await click('auth-exchange');await page.locator(`[data-action="project-select"][data-value="${fixture.config.project_id}"]`).first().waitFor();await page.locator(`[data-action="project-select"][data-value="${fixture.config.project_id}"]`).first().click();
 await page.waitForFunction(()=>document.querySelector('[data-action="company-refresh"]'));
 await nav('new-request');await page.waitForFunction(()=>document.querySelector('[data-testid="company-draft"]')?.disabled===false);await click('plan-preview');
 await page.locator('[data-agent-id="test-engineer"]').waitFor();
 const firstPlan=await invoke('company.plan',{project_id:fixture.config.project_id,body:{instruction:draft,replacements:{}}});
 assert.equal(firstPlan.data.agent_plan.selected.length,2);await shot('Agents-selected');
 await fixture.request({action:'register-alternative'});await click('plan-preview');await page.getByTestId('view-level').selectOption('details');
 await page.locator('.helper-card details').first().evaluate(n=>n.open=true);
 await page.locator('[data-action="agent-replace"]').filter({hasText:'추가한 로컬 도우미'}).first().click();
 await page.locator('[data-agent-id="zz-local-alternative-reader"]').waitFor();await shot('Agents-new-manifest');
 checked('native-real-Registry-capability-selection-new-manifest-no-fixed-UI');
 await page.getByTestId('view-level').selectOption('basic');await click('company-draft');await page.getByTestId('company-approve').waitFor();
 const context=await invoke('company.project',{project_id:fixture.config.project_id});const task=context.data.tasks[0].id;
 await click('company-approve');await page.waitForFunction(()=>document.querySelector('[data-testid="company-request"]')?.disabled===false);await click('company-request');await page.waitForFunction(()=>document.querySelector('.notice')?.textContent.includes('개발용 테스트를 요청했어요')&&document.getElementById('app').getAttribute('aria-busy')==='false');
 const runResult=await fixture.request({action:'dispatch',task_id:task});assert.equal(runResult.outcome,'TEST_PASS');assert.equal(runResult.evidence_count,1);assert.equal(runResult.provider_calls,0);
 const fresh=await invoke('company.task',{project_id:fixture.config.project_id,task_id:task});console.log(JSON.stringify({stage:'after-dispatch',task_id:task,status:fresh.data?.verification?.status,test:fresh.data?.verification?.assurance?.test?.status,state:fresh.data?.verification?.execution_state,error:fresh.error?.code}));await click('company-refresh');await page.waitForFunction(()=>document.querySelector('[data-testid="work-summary"]')?.textContent.includes('추가 확인'));await shot('Run');await page.getByTestId('view-level').selectOption('expert');await page.waitForFunction(()=>document.querySelector('[data-testid="server-test"] .badge.pass'));
 assert.equal(await page.getByTestId('server-gate').innerText(),'DENY');await shot('Run-expert');
 await page.locator('[data-action="request-tab"][data-value="result"]').click();await shot('Result-expert');await page.getByTestId('view-level').selectOption('basic');await shot('Result');assert.match(await page.locator('#page').innerText(),/완료.*없|추가 확인/);await page.getByTestId('view-level').selectOption('expert');
 const detail=await invoke('company.task',{project_id:fixture.config.project_id,task_id:task});assert.equal(detail.data.verification.execution_result.status,'PASS');assert.equal(detail.data.verification.assurance.review.status,'NOT_RUN');assert.equal(detail.data.verification.assurance.completion.status,'BLOCKED');assert.equal(detail.data.verification.assurance.gate.ok,false);
 assert.equal(detail.data.agent_plan.selected.length,2);assert.ok(detail.data.agent_plan.selected.some(a=>a.agent_id==='zz-local-alternative-reader'));assert.equal(detail.data.evidence_refs.length,1);assert.ok(detail.data.evidence_refs[0].artifact_hash);assert.doesNotMatch(JSON.stringify(detail),/csrf_token|aicp_operator|_workspace/);assert.match(await page.locator('.record-list').last().innerText(),/ev_/);checked('native-GUI-real-HTTP-contract-approval-claim-test-evidence-Gate-DENY',runResult);
 const cross=await invoke('company.task',{project_id:fixture.config.project_id+1,task_id:task});assert.equal(cross.error.status,403);checked('real-Company-cross-project-403');
 const denied=await invoke('shell.execute',{});assert.equal(denied.ok,false);checked('native-generic-arbitrary-command-denied');
 await page.locator(`[data-action="project-select"][data-value="${fixture.config.project_id}"]`).first().evaluate((node,id)=>node.dataset.value=String(id),fixture.config.project_id+1);await page.locator(`[data-action="project-select"][data-value="${fixture.config.project_id+1}"]`).first().click();await page.getByTestId('error-banner').waitFor();assert.match(await page.getByTestId('error-banner').innerText(),/403/);await page.getByTestId('view-level').selectOption('basic');await shot('States');assert.equal((await invoke('draft.load')).data.instruction,draft);checked('real-403-GUI-draft-retention');
 await click('error-dismiss');await nav('settings');await click('auth-clear');await nav('login');await page.locator('#exchange-code').fill('TEST-invalid-exchange');await click('auth-exchange');await page.getByTestId('error-banner').waitFor();assert.match(await page.getByTestId('error-banner').innerText(),/401/);assert.equal((await invoke('draft.load')).data.instruction,draft);checked('real-401-GUI-explicit-auth-denial-draft-retention');
 assert.deepEqual(errors,[]);
 await fs.writeFile(path.join(base,'results/native-e2e.json'),JSON.stringify({checks,executable:'PACKAGED_WINDOWS_EXE',end_user_PATH:'System32 only',dialog_automation:'OS dialog return values substituted in test harness; real IPC/Gateway/Company backend used',source_hash:digest,full_t4:'NOT_RUN'},null,2));
})().catch(async e=>{console.error(e.stack);if(page)await page.screenshot({path:path.join(base,'results/native-e2e-failure.png')}).catch(()=>{});process.exitCode=1;}).finally(async()=>{if(app)await app.close().catch(()=>{});if(fixture){fixture.child.stdin.write('{"action":"stop"}\n');fixture.child.stdin.end();}});
