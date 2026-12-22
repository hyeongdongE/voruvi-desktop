const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright'),renderer=path.resolve(__dirname,'../renderer');
test('full renderer defaults to Korean, switches English without reload and preserves original data and saved choice',async()=>{
 const browser=await chromium.launch({headless:true});try{
 const page=await browser.newPage({viewport:{width:1280,height:800}}),errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.route('http://language.test/**',route=>{const name=new URL(route.request().url()).pathname.slice(1)||'index.html';const file=path.resolve(renderer,name);return route.fulfill(file.startsWith(renderer+path.sep)&&fs.existsSync(file)?{path:file,contentType:name.endsWith('.js')?'text/javascript':name.endsWith('.css')?'text/css':'text/html'}:{status:404,body:''});});
 await page.addInitScript(()=>{window.__calls=[];const snapshot={projects:[],sessions:[],plans:[],worktrees:[],providers:[],storageError:null};window.aiSupervisor={onRuntime:()=>()=>{},invoke:async(action,payload)=>{__calls.push({action,payload});const data={'app.status':{engine:{state:'RUNNING'},capabilities:{local_trusted:true},workspace:{}},'app.preferences':{sidebar_collapsed:false,notifications:false},'draft.load':{instruction:'내 지식이라는 원문 요청',criteria:'',outputs:[],reference_ids:[]},'knowledge.list':{sources:[],candidates:[],notes:[]},'auth.session':{authenticated:false},'local.snapshot':snapshot,'local.providers':[]};return {ok:true,data:data[action]||{}};}};});
 await page.goto('http://language.test/');await page.locator('[data-action=navigate][data-value=settings]').last().click();
 await page.getByTestId('interface-language').waitFor();
 assert.equal(await page.locator('html').getAttribute('lang'),'ko');assert.equal(await page.getByTestId('interface-language').inputValue(),'ko');
 await page.getByTestId('interface-language').selectOption('en');
 await page.waitForFunction(()=>document.documentElement.lang==='en'&&!document.getElementById('interface-language').disabled);
 assert.equal(await page.locator('html').getAttribute('lang'),'en');assert.equal(await page.getByTestId('interface-language').inputValue(),'en');assert.match(await page.locator('#page').innerText(),/Interface language/);
 assert.deepEqual(await page.evaluate(()=>[...document.querySelectorAll('[aria-label],[title],[placeholder]')].flatMap(n=>['aria-label','title','placeholder'].filter(k=>/[가-힣]/.test(n.getAttribute(k)||'')).map(k=>n.getAttribute(k)))),[],'English accessibility labels must also be translated');
 const requestsBefore=await page.evaluate(()=>__calls.filter(c=>c.action==='draft.save'||c.action.startsWith('local.session.send')||c.action==='local.workflow.start').length);
 await page.getByTestId('interface-language').selectOption('ko');assert.equal(await page.locator('html').getAttribute('lang'),'ko');assert.match(await page.locator('#page').innerText(),/화면 언어/);assert.equal(await page.evaluate(()=>localStorage.getItem('voruvi.language')),'ko');
 await page.waitForFunction(()=>!document.getElementById('interface-language').disabled,null,{timeout:2000});
 await page.getByTestId('interface-language').selectOption('en');await page.waitForFunction(()=>document.documentElement.lang==='en'&&!document.getElementById('interface-language').disabled);
 await page.getByTestId('interface-language').selectOption('ko');await page.waitForFunction(()=>document.documentElement.lang==='ko'&&!document.getElementById('interface-language').disabled);
 assert.equal(await page.evaluate(()=>__calls.filter(c=>c.action==='draft.save'||c.action.startsWith('local.session.send')||c.action==='local.workflow.start').length),requestsBefore);
 await page.reload();await page.locator('[data-action=navigate][data-value=settings]').last().click();await page.getByTestId('interface-language').waitFor();assert.equal(await page.getByTestId('interface-language').inputValue(),'ko');
 await page.getByTestId('interface-language').selectOption('en');assert.equal(await page.locator('html').getAttribute('lang'),'en');
 for(const [width,height] of [[1440,900],[1280,800],[1024,768]]){await page.setViewportSize({width,height});assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);}
 assert.deepEqual(errors,[]);
 if(process.env.LANGUAGE_CAPTURE_DIR){const out=process.env.LANGUAGE_CAPTURE_DIR;await fs.promises.mkdir(out,{recursive:true});await page.screenshot({path:path.join(out,'settings-english.png')});await fs.promises.writeFile(path.join(out,'settings-text.txt'),await page.locator('#page').innerText());}
 }finally{await browser.close();}
});
