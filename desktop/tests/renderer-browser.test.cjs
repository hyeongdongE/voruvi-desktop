const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
let chromium;try{({chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright'));}catch{try{({chromium}=require('../../tests/browser/node_modules/playwright'));}catch{}}
const renderer=path.resolve(__dirname,'../renderer');
test('mock IPC Chromium: actual controls save exact text, preview, consent, source provenance, and action inventory',{skip:!chromium,timeout:30000},async()=>{
 const browser=await chromium.launch({headless:true});
 try{
  const page=await browser.newPage({viewport:{width:1440,height:1000}});page.setDefaultTimeout(4000);const pageErrors=[];page.on('pageerror',e=>pageErrors.push(e.message));
  await page.route('http://desktop.test/**',route=>{const name=new URL(route.request().url()).pathname.slice(1)||'index.html';const file=path.join(renderer,name);if(!file.startsWith(renderer+path.sep)||!fs.existsSync(file))return route.fulfill({status:404,body:''});return route.fulfill({path:file,contentType:name.endsWith('.js')?'text/javascript':name.endsWith('.css')?'text/css':'text/html'});});
  await page.addInitScript(()=>{localStorage.setItem('voruvi.language','ko');
   const draft={instruction:'',criteria:'',goal:'',priority:'normal',outputs:[],reference_ids:[]};let imported=false;window.__calls=[];
   const source={source_id:'source_test',original_name:'synthetic.txt',content_hash:'a'.repeat(64),source_type:'text',size_bytes:4,candidates:['candidate_test'],status:'RAW',verification:'NOT_RUN'};
   window.aiSupervisor={invoke:async(action,payload={})=>{window.__calls.push({action,payload});const data={
    'app.status':{version:'0.1.0',mode:'NATIVE_LOCAL',engine:{state:'RUNNING',platform:'test'},workspace:{id:'workspace_test',name:'개인 워크스페이스'},account:{status:'LOCAL_OS_PROFILE',label:'OS 프로필'},capabilities:{local_knowledge:true,company:false,test_fixture:false,execution:false,billing:false,provider_connection:false}},
    'app.preferences':{sidebar_collapsed:false,notifications:false},'auth.session':{authenticated:false,state:'DISCONNECTED'},
    'files.pick':{files:[{selection_id:'ticket',name:'synthetic.txt',size_bytes:4}]},'knowledge.read':{source,content:'safe',integrity:'CURRENT',candidate_status:'CANDIDATE'},'knowledge.export':{saved:true}};
    if(action==='draft.save'){Object.assign(draft,payload);return {ok:true,data:{...draft,saved_at:'now'}};}
    if(action==='draft.load')return {ok:true,data:draft};
    if(action==='plan.preview')return {ok:true,data:{criteria:payload.criteria,contract_preview:{instruction:payload.instruction},execution_status:'BLOCKED',cost:'UNKNOWN',duration:'UNKNOWN'}};
    if(action==='knowledge.import'){imported=true;return {ok:true,data:{sources:[source]}};}
    if(action==='knowledge.list'||action==='knowledge.search')return {ok:true,data:{sources:imported?[source]:[],candidates:imported?[{candidate_id:'candidate_test',source_id:'source_test'}]:[],notes:[],workspace_id:'workspace_test'}};
    if(action==='app.preferences.save')return {ok:true,data:{sidebar_collapsed:false,notifications:false,...payload}};
    return {ok:true,data:data[action]||{}};
   }};
  });
  await page.goto('http://desktop.test/index.html');await page.getByTestId('nav-knowledge').waitFor();
  await page.getByTestId('nav-settings').click();
  await page.waitForFunction(()=>!document.querySelector('[data-testid="nav-knowledge"]').disabled);
  assert.equal(await page.getByTestId('nav-knowledge').isEnabled(),true,'completed navigation must re-enable navigation buttons');
  await page.getByTestId('nav-knowledge').click();
  assert.equal(await page.getByTestId('brain-panel').count(),1);
  assert.equal(await page.locator('[data-action=knowledge-tab],#knowledge-query,[data-action=knowledge-search],[data-action=knowledge-refresh],.knowledge-page table').count(),0);
  assert.doesNotMatch(await page.locator('.knowledge-page').innerText(),/저장한 참고자료|정리한 지식 후보|확인된 지식|채택 전 후보|연결된 원본에서 확인/);
  await page.setViewportSize({width:600,height:512});
  const knowledgeShape=await page.locator('.knowledge-page').evaluate(n=>{const header=n.querySelector('.page-heading'),r=header.getBoundingClientRect();return {pageOverflow:n.scrollWidth>n.clientWidth+1,headerOverflow:[...header.children].some(x=>x.getBoundingClientRect().right>r.right+1)};});
  assert.deepEqual(knowledgeShape,{pageOverflow:false,headerOverflow:false},'knowledge controls and tabs must fit the narrow content pane at150%');
  await page.setViewportSize({width:1440,height:1000});
  await page.keyboard.press('Control+n');await page.getByTestId('instruction').fill('\n  exact\n한글 text\t ');await page.locator('#criteria').fill(' first\n\n second ');
  await page.waitForFunction(()=>window.__calls.some(x=>x.action==='draft.save'&&x.payload.criteria===' first\n\n second '));
  assert.equal(await page.getByTestId('instruction').inputValue(),'\n  exact\n한글 text\t ');
  await page.getByTestId('plan-preview').click();await page.locator('.preview').waitFor();assert.match(await page.locator('.preview').innerText(),/first/);
  assert.equal(await page.getByTestId('company-draft').isDisabled(),true);
  await page.getByTestId('nav-knowledge').click();await page.getByTestId('files-pick').first().click();
  assert.equal(await page.getByTestId('knowledge-import').isDisabled(),true);await page.locator('#import-consent').check();await page.getByTestId('knowledge-import').click();
  assert.equal(await page.locator('.knowledge-page table').count(),0);
  await page.getByTestId('view-level').selectOption('expert');await page.getByTestId('knowledge-read').click();assert.equal(await page.getByTestId('source-hash').innerText(),'a'.repeat(64));assert.equal(await page.getByTestId('source-integrity').innerText(),'CURRENT');
  assert.equal(await page.getByTestId('sidebar').evaluate(n=>n.getBoundingClientRect().width),232);
  assert.equal(await page.locator('.topbar').evaluate(n=>n.getBoundingClientRect().height),52);
  assert.equal(await page.getByTestId('drawer').evaluate(n=>n.getBoundingClientRect().width),360);
  await page.getByTestId('drawer-width').click();assert.equal(await page.getByTestId('drawer').evaluate(n=>n.getBoundingClientRect().width),480);
  await page.locator('[data-action="drawer-tab"][data-value="content"]').click();assert.equal(await page.getByTestId('source-content').innerText(),'safe');
  await page.getByTestId('knowledge-export').click();assert.match(await page.locator('.notice').innerText(),/Raw/);
  const unknown=await page.evaluate(()=>{const all=new Set(Object.values(window.SupervisorActions).flat());return [...document.querySelectorAll('[data-action]')].map(n=>n.dataset.action).filter(a=>!all.has(a));});assert.deepEqual(unknown,[]);
  await page.keyboard.press('Escape');await page.keyboard.press('Control+k');await page.getByTestId('dialog').waitFor();await page.keyboard.press('Escape');
  for(const route of ['dashboard','new-request','requests','result','knowledge','billing','settings','login','onboarding']){
    await page.keyboard.press('Control+k');await page.locator(`[data-action="navigate"][data-value="${route}"]`).last().click();
    const missing=await page.evaluate(()=>{const inventory=new Set(Object.values(window.SupervisorActions).flat());return [...document.querySelectorAll('button,input,select,textarea,summary')].filter(n=>!n.dataset.action||!inventory.has(n.dataset.action)).map(n=>n.outerHTML.slice(0,100));});assert.deepEqual(missing,[],route);
  }
  assert.deepEqual(pageErrors,[]);
 }finally{await browser.close();}
});


test('mock IPC Chromium: beginner depth, eight-question consent, keyboard decline and four deliberate Company writes',{skip:!chromium,timeout:30000},async()=>{
 const browser=await chromium.launch({headless:true});
 try{
  const page=await browser.newPage({viewport:{width:1440,height:1000}});page.setDefaultTimeout(4000);const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.route('https://desktop.test/**',route=>{const name=new URL(route.request().url()).pathname.slice(1)||'index.html',file=path.join(renderer,name);if(!file.startsWith(renderer+path.sep)||!fs.existsSync(file))return route.fulfill({status:404,body:''});return route.fulfill({path:file,contentType:name.endsWith('.js')?'text/javascript':name.endsWith('.css')?'text/css':'text/html'});});
  await page.addInitScript(()=>{localStorage.setItem('voruvi.language','ko');
   window.__calls=[];let draft={instruction:'',criteria:'',outputs:[],reference_ids:[],priority:'normal',goal:''};
   const task={task:{task_id:7,original_request:'TEST beginner request',canonical_state:'REVIEWING',acceptance_criteria:['VALUE equals 1']},verification:{status:'NOT_APPROVED',execution_available:true,execution_state:'NOT_REQUESTED',contract:{version:1,contract_hash:'TEST-contract-exact',target_commit:'a'.repeat(40)},assurance:{test:{status:'PASS'},review:{status:'NOT_RUN'},completion:{status:'BLOCKED'},gate:{ok:false,reasons:['TEST independent review missing']}}},evidence_refs:[],runs:[],timeline:[]};
   window.aiSupervisor={invoke:async(action,payload={})=>{window.__calls.push({action,payload});let data={};
    if(action==='app.status')data={engine:{state:'RUNNING'},capabilities:{company:true,test_fixture:true},workspace:{name:'TEST isolated development'}};
    if(action==='app.preferences')data={sidebar_collapsed:false,notifications:false};
    if(action==='draft.load')data=draft;
    if(action==='draft.save'){draft={...draft,...payload,saved_at:'TEST-saved'};data=draft;}
    if(action==='knowledge.list')data={sources:[],candidates:[],notes:[]};
    if(action==='auth.session')data={authenticated:true,session:{principal_id:'TEST-user',scopes:['harness.task.create','harness.task.start']}};
    if(action==='company.projects')data={projects:[{project_id:1,name:'TEST project'}]};
    if(action==='company.project')data={project:{id:1,name:'TEST project'},expected_revision:'TEST-revision',target_commit:'a'.repeat(40),tasks:[{id:7,title:'TEST beginner request',canonical_state:task.task.canonical_state}]};
    if(action==='company.task')data=task;
    if(action==='company.draft')data={task_id:7};
    if(action==='company.approve'){task.verification.status='APPROVED';data={task_id:7};}
    if(action==='company.request'){task.verification.execution_state='RUNNING';data={task_id:7};}
    if(action==='company.cancel'){task.verification.execution_state='CANCELLED';task.task.canonical_state='CANCELLED';data={task_id:7};}
    return {ok:true,data};
   }};
  });
  await page.goto('https://desktop.test/index.html');await page.getByTestId('view-level').waitFor();assert.equal(await page.getByTestId('view-level').inputValue(),'basic');assert.match(await page.locator('#page').innerText(),/무엇을 도와드릴까요/);assert.doesNotMatch(await page.locator('#page').innerText(),/Contract|micros/);
  await page.locator('[data-action="project-select"][data-value="1"]').click();await page.keyboard.press('Control+n');await page.getByTestId('instruction').fill('  TEST exact\n request');await page.locator('#criteria').fill('VALUE equals 1');
  const writes=()=>page.evaluate(()=>window.__calls.filter(x=>/^company\.(draft|approve|request|cancel)$/.test(x.action)));
  await page.getByTestId('company-draft').click();assert.equal((await writes()).length,0);assert.equal(await page.locator('.permission-facts>div').count(),8);assert.equal(await page.evaluate(()=>[...document.querySelectorAll('[data-testid="dialog"] [data-action]')].every(n=>Object.values(SupervisorActions).flat().includes(n.dataset.action))),true);assert.match(await page.getByTestId('dialog').innerText(),/HTTP|WSL/);assert.match(await page.getByTestId('dialog').innerText(),/TEST exact/);
  assert.equal(await page.evaluate(()=>document.activeElement.dataset.action),'dialog-close');assert.equal(await page.getByTestId('dialog').evaluate(n=>n.scrollTop),0);await page.keyboard.press('Shift+Tab');assert.equal(await page.evaluate(()=>document.activeElement.dataset.action),'operation-confirm');await page.keyboard.press('Tab');assert.equal(await page.evaluate(()=>document.activeElement.dataset.action),'dialog-close');
  await page.keyboard.press('Escape');assert.equal((await writes()).length,0);assert.equal(await page.evaluate(()=>document.activeElement.dataset.action),'company-draft');assert.equal(await page.getByTestId('instruction').inputValue(),'  TEST exact\n request');
  for(const action of ['draft','approve','request','cancel']){
   await page.getByTestId('company-'+action).click();await page.getByTestId('operation-confirm').waitFor();const before=(await writes()).length;assert.equal(await page.locator('.permission-facts>div').count(),8);await page.getByTestId('operation-confirm').click();await page.waitForFunction(n=>window.__calls.filter(x=>/^company\.(draft|approve|request|cancel)$/.test(x.action)).length===n,before+1);await page.getByTestId('work-summary').first().waitFor();
  }
  const calls=await writes();assert.deepEqual(calls.map(x=>x.action),['company.draft','company.approve','company.request','company.cancel']);assert.equal(calls[0].payload.body.instruction,'  TEST exact\n request');assert.equal(calls[1].payload.body.max_micros,0);assert.equal(calls[1].payload.body.expected_revision,'TEST-contract-exact');
  assert.match(await page.getByTestId('work-summary').first().innerText(),/취소/);await page.getByTestId('view-level').selectOption('details');assert.match(await page.getByTestId('helper-summary').innerText(),/등록만 된 목록.*선택 결과/);await page.getByTestId('view-level').selectOption('expert');assert.match(await page.locator('#page').innerText(),/TEST-contract-exact/);assert.equal(await page.getByTestId('server-gate').innerText(),'DENY');
  await page.getByTestId('view-level').selectOption('basic');assert.doesNotMatch(await page.locator('#page').innerText(),/TEST-contract-exact|micros/);await page.setViewportSize({width:1024,height:768});assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});


test('mock IPC Chromium: editing criteria preserves its focus through plan invalidation and queued saves',{skip:!chromium,timeout:15000},async()=>{
 const browser=await chromium.launch({headless:true});
 try{
  const page=await browser.newPage();
  await page.route('https://desktop.test/**',route=>{const name=new URL(route.request().url()).pathname.slice(1)||'index.html',file=path.join(renderer,name);if(!file.startsWith(renderer+path.sep)||!fs.existsSync(file))return route.fulfill({status:404,body:''});return route.fulfill({path:file,contentType:name.endsWith('.js')?'text/javascript':name.endsWith('.css')?'text/css':'text/html'});});
  await page.addInitScript(()=>{localStorage.setItem('voruvi.language','ko');
   window.__saves=[];window.__release=[];
   window.aiSupervisor={invoke:async(action,payload={})=>{
    if(action==='draft.save'){window.__saves.push(payload);return new Promise(resolve=>window.__release.push(()=>resolve({ok:true,data:{...payload,saved_at:'TEST'}})));}
    const data=action==='app.status'?{capabilities:{company:false},engine:{state:'RUNNING'}}:action==='draft.load'?{instruction:'original',criteria:'',outputs:[],reference_ids:[]}:action==='knowledge.list'?{sources:[],candidates:[],notes:[]}:action==='auth.session'?{authenticated:false}:action==='knowledge.list'?{sources:[],candidates:[],notes:[]}:{};
    return {ok:true,data};
   }};
  });
  await page.goto('https://desktop.test');await page.getByTestId('nav-knowledge').waitFor();await page.keyboard.press('Control+n');
  const active=await page.locator('#criteria').evaluate(node=>{node.focus();node.value='criteria remains separate';node.dispatchEvent(new Event('input',{bubbles:true}));return document.activeElement.id;});
  assert.equal(active,'criteria');
  await page.waitForFunction(()=>window.__release.length===1);await page.evaluate(()=>window.__release.shift()());
  await page.waitForFunction(()=>document.querySelector('#draft-save-status')?.textContent==='초안 저장됨');
  assert.equal(await page.evaluate(()=>document.activeElement.id),'criteria');
  assert.equal(await page.getByTestId('instruction').inputValue(),'original');assert.equal(await page.locator('#criteria').inputValue(),'criteria remains separate');
  assert.equal(await page.evaluate(()=>window.__saves[0].instruction),'original');
 }finally{await browser.close();}
});

test('mock IPC Chromium: startup failure diagnostics retry and post-ready crash preserve unsaved work',{skip:!chromium,timeout:30000},async()=>{
 const browser=await chromium.launch({headless:true});try{const page=await browser.newPage();page.setDefaultTimeout(4000);await page.route('http://stability.test/**',route=>{const name=new URL(route.request().url()).pathname.slice(1)||'index.html',file=path.join(renderer,name);if(!fs.existsSync(file))return route.fulfill({status:404,body:''});return route.fulfill({path:file,contentType:name.endsWith('.js')?'text/javascript':name.endsWith('.css')?'text/css':'text/html'});});
 await page.addInitScript(()=>{localStorage.setItem('voruvi.language','ko');let state='FAILED',observer;window.aiSupervisor={onRuntime:fn=>{observer=fn;return ()=>{};},invoke:async action=>{if(action==='app.retry')state='RUNNING';return {ok:true,data:action==='app.status'?{engine:{state},capabilities:{},workspace:{name:'TEST-local'}}:action==='app.diagnostics'?{kind:'LOCAL_DIAGNOSTICS_NOT_EVIDENCE',code:'ENGINE_PROFILE_UNAVAILABLE'}:action==='draft.load'?{instruction:'',criteria:'',outputs:[],reference_ids:[]}:action==='auth.session'?{authenticated:false}:action==='knowledge.list'?{sources:[],candidates:[],notes:[]}:{}};}};window.__crash=()=>observer({state:'FAILED',code:'ENGINE_EXIT'});});
 await page.goto('http://stability.test/');await page.getByTestId('startup-state').waitFor();assert.match(await page.getByTestId('startup-state').innerText(),/Voruvi를 준비하지 못했어요/);await page.getByTestId('startup-diagnostics').click();await page.waitForFunction(()=>document.body.textContent.includes('LOCAL_DIAGNOSTICS_NOT_EVIDENCE'));await page.getByTestId('startup-retry').click();await page.getByTestId('startup-state').waitFor({state:'hidden'});await page.keyboard.press('Control+n');await page.getByTestId('instruction').fill('TEST unsaved request remains');await page.evaluate(()=>window.__crash());await page.getByTestId('startup-state').waitFor();await page.getByTestId('startup-retry').click();await page.getByTestId('instruction').waitFor();assert.equal(await page.getByTestId('instruction').inputValue(),'TEST unsaved request remains');
 }finally{await browser.close();}
});

test('mock IPC Chromium: persisted-draft hydration cannot expose an editable empty request',{skip:!chromium,timeout:15000},async()=>{
 const browser=await chromium.launch({headless:true});try{const page=await browser.newPage();page.setDefaultTimeout(4000);await page.route('http://hydrate.test/**',route=>{const name=new URL(route.request().url()).pathname.slice(1)||'index.html',file=path.join(renderer,name);if(!fs.existsSync(file))return route.fulfill({status:404,body:''});return route.fulfill({path:file,contentType:name.endsWith('.js')?'text/javascript':name.endsWith('.css')?'text/css':'text/html'});});
 await page.addInitScript(()=>{localStorage.setItem('voruvi.language','ko');let release;const held=new Promise(r=>release=r);window.__releaseDraft=()=>release({instruction:'TEST persisted draft',criteria:'',outputs:[],reference_ids:[]});window.aiSupervisor={invoke:async action=>{if(action==='draft.load'){window.__draftRequested=true;return {ok:true,data:await held};}return {ok:true,data:action==='app.status'?{engine:{state:'RUNNING'},capabilities:{},workspace:{name:'TEST'}}:action==='knowledge.list'?{sources:[],candidates:[],notes:[]}:action==='auth.session'?{authenticated:false}:{}};}};});
 await page.goto('http://hydrate.test/');await page.waitForFunction(()=>window.__draftRequested===true);assert.equal(await page.locator('#quick-instruction').count(),0,'editing is unavailable until saved state is loaded');await page.evaluate(()=>window.__releaseDraft());await page.locator('#quick-instruction').waitFor();assert.equal(await page.locator('#quick-instruction').inputValue(),'TEST persisted draft');
 }finally{await browser.close();}
});


test('mock IPC Chromium: open approval closes on crash and hydration cannot revive stale consent',{skip:!chromium,timeout:20000},async()=>{
 const browser=await chromium.launch({headless:true});try{const page=await browser.newPage();page.setDefaultTimeout(4000);await page.route('http://review.test/**',route=>{const name=new URL(route.request().url()).pathname.slice(1)||'index.html',file=path.join(renderer,name);if(!fs.existsSync(file))return route.fulfill({status:404,body:''});let body=fs.readFileSync(file,'utf8');if(name==='runtime.js')body+=';{const Base=globalThis.SupervisorRuntime;globalThis.SupervisorRuntime=class extends Base{constructor(...args){super(...args);globalThis.__runtime=this;}};}';return route.fulfill({body,contentType:name.endsWith('.js')?'text/javascript':name.endsWith('.css')?'text/css':'text/html'});});
 await page.addInitScript(()=>{localStorage.setItem('voruvi.language','ko');window.__calls=[];let observer;window.aiSupervisor={onRuntime:fn=>{observer=fn;return ()=>{};},invoke:async action=>{window.__calls.push(action);return {ok:true,data:action==='app.status'?{engine:{state:'RUNNING'},capabilities:{company:true,test_fixture:true},workspace:{name:'TEST'}}:action==='auth.session'?{authenticated:true,session:{scopes:['harness.task.start']}}:action==='draft.load'?{instruction:'TEST saved',criteria:'',outputs:[],reference_ids:[]}:action==='knowledge.list'?{sources:[],candidates:[],notes:[]}:action==='company.projects'?{projects:[]}:{}};}};window.__emit=state=>observer({state});});
 await page.goto('http://review.test/');await page.getByTestId('startup-state').waitFor({state:'hidden'});await page.waitForFunction(()=>window.__runtime?.hydrated);await page.evaluate(()=>{const r=window.__runtime;r.state.projectId=1;r.state.context={expected_revision:'TEST-project',target_commit:'a'.repeat(40)};r.state.detail={task:{task_id:7},verification:{status:'NOT_APPROVED',contract:{contract_hash:'TEST-contract'}}};r.reviewOperation('approve',{max_micros:0,project_limit_micros:0});});await page.getByTestId('operation-confirm').waitFor();await page.evaluate(()=>window.__emit('FAILED'));assert.equal(await page.getByTestId('dialog').count(),0,'crashed engine cannot leave approval interactive');assert.equal(await page.getByTestId('drawer').count(),0);assert.equal(await page.evaluate(async()=>{try{await __runtime.confirmOperation();return false;}catch{return true;}}),true);await page.evaluate(()=>window.__emit('STARTING'));await page.evaluate(async()=>{try{await __runtime.companyMutation('approve',{max_micros:0,project_limit_micros:0});}catch{}});await page.evaluate(async()=>{window.__emit('RUNNING');await __runtime.start({preserveDraft:true});});assert.equal(await page.evaluate(()=>__runtime.state.detail),null);assert.equal(await page.evaluate(()=>__runtime.state.context),null);assert.equal(await page.evaluate(()=>{try{__runtime.reviewOperation('approve',{max_micros:0,project_limit_micros:0});return false;}catch{return true;}}),true);assert.equal(await page.evaluate(()=>__calls.filter(a=>/^company\.(draft|approve|request|cancel)$/.test(a)).length),0);
 }finally{await browser.close();}
});
