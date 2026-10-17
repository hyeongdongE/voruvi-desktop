const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
let chromium;try{({chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright'));}catch{try{({chromium}=require('../../tests/browser/node_modules/playwright'));}catch{}}
const renderer=path.resolve(__dirname,'../renderer');
test('mock IPC Chromium: actual controls save exact text, preview, consent, source provenance, and action inventory',{skip:!chromium,timeout:30000},async()=>{
 const browser=await chromium.launch({headless:true});
 try{
  const page=await browser.newPage({viewport:{width:1440,height:1000}});page.setDefaultTimeout(4000);const pageErrors=[];page.on('pageerror',e=>pageErrors.push(e.message));
  await page.route('http://desktop.test/**',route=>{const name=new URL(route.request().url()).pathname.slice(1)||'index.html';const file=path.join(renderer,name);if(!file.startsWith(renderer+path.sep)||!fs.existsSync(file))return route.fulfill({status:404,body:''});return route.fulfill({path:file,contentType:name.endsWith('.js')?'text/javascript':name.endsWith('.css')?'text/css':'text/html'});});
  await page.addInitScript(()=>{
   const draft={instruction:'',criteria:'',goal:'',priority:'normal',outputs:[],reference_ids:[]};let imported=false;window.__calls=[];
   const source={source_id:'source_test',original_name:'synthetic.txt',content_hash:'a'.repeat(64),source_type:'text',size_bytes:4,candidates:['candidate_test'],status:'RAW',verification:'NOT_RUN'};
   window.aiSupervisor={invoke:async(action,payload={})=>{window.__calls.push({action,payload});const data={
    'app.status':{version:'0.1.0',mode:'NATIVE_LOCAL',engine:{state:'READY',platform:'test'},workspace:{id:'workspace_test',name:'개인 워크스페이스'},account:{status:'LOCAL_OS_PROFILE',label:'OS 프로필'},capabilities:{local_knowledge:true,company:false,test_fixture:false,execution:false,billing:false,provider_connection:false}},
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
  await page.keyboard.press('Control+n');await page.getByTestId('instruction').fill('\n  exact\n한글 text\t ');await page.locator('#criteria').fill(' first\n\n second ');
  await page.waitForFunction(()=>window.__calls.some(x=>x.action==='draft.save'&&x.payload.criteria===' first\n\n second '));
  assert.equal(await page.getByTestId('instruction').inputValue(),'\n  exact\n한글 text\t ');
  await page.getByTestId('plan-preview').click();await page.locator('.preview').waitFor();assert.match(await page.locator('.preview').innerText(),/first/);
  assert.equal(await page.getByTestId('company-draft').isDisabled(),true);
  await page.getByTestId('nav-knowledge').click();await page.getByTestId('files-pick').first().click();
  assert.equal(await page.getByTestId('knowledge-import').isDisabled(),true);await page.locator('#import-consent').check();await page.getByTestId('knowledge-import').click();
  await page.getByTestId('knowledge-read').click();assert.equal(await page.getByTestId('source-hash').innerText(),'a'.repeat(64));assert.equal(await page.getByTestId('source-integrity').innerText(),'CURRENT');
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
