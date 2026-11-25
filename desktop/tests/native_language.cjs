// Real Windows Electron/IPC/SQLite with an isolated profile and synthetic data.
// No Provider worker, installation replacement, remote access or user data.
const {_electron}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict');
const {stageEngine}=require('./helpers/native-engine.cjs');
const desktop=path.resolve(__dirname,'..'),out=process.env.LANGUAGE_CAPTURE_DIR;let app,page;
if(!out)throw Error('A dedicated LANGUAGE_CAPTURE_DIR is required');
async function invoke(action,payload={}){const result=await page.evaluate(({action,payload})=>aiSupervisor.invoke(action,payload),{action,payload});assert.equal(result.ok,true,JSON.stringify(result));return result.data;}
(async()=>{
 await fs.mkdir(out,{recursive:true});const base=await fs.mkdtemp(path.join(out,'native-language-')),engine=await stageEngine(desktop,base),wrapper=path.join(base,'entry.cjs'),errors=[];
 await fs.writeFile(wrapper,`const {EngineClient}=require(${JSON.stringify(path.join(desktop,'engine-client.cjs'))}),start=EngineClient.prototype.start;EngineClient.prototype.start=function(){Object.assign(this.options,${JSON.stringify(engine)});return start.call(this);};const {LocalRuntime}=require(${JSON.stringify(path.join(desktop,'local-runtime.cjs'))}),init=LocalRuntime.prototype.init;LocalRuntime.prototype.init=function(){this.providerReader=async()=>[];return init.call(this);};const {Menu}=require('electron'),build=Menu.buildFromTemplate;global.__languageMenus=[];Menu.buildFromTemplate=function(items){__languageMenus.push(items.map(item=>item.label||item.type));return build.call(this,items);};require(${JSON.stringify(path.join(desktop,'main.cjs'))});`);
 const env={...process.env,AI_SUPERVISOR_TEST_STATE:path.join(base,'profile'),REGISTRY_HOME:path.join(base,'engine/backend/registry/seed')};delete env.ELECTRON_RUN_AS_NODE;
 async function launch(){app=await _electron.launch({executablePath:path.join(desktop,'node_modules/electron/dist/electron.exe'),args:[wrapper,'--development-fixture','--user-data-dir='+path.join(base,'browser')],env});page=await app.firstWindow();page.setDefaultTimeout(25000);page.on('pageerror',e=>errors.push(e.message));await page.getByTestId('local-project-add').waitFor();await invoke('local.snapshot');}
 async function settings(){await page.locator('[data-action=navigate][data-value=settings]').last().click();await page.getByTestId('interface-language').waitFor();}
 await launch();assert.equal(await page.locator('html').getAttribute('lang'),'en');
 const project=path.join(base,'Synthetic project');await fs.mkdir(project);await app.evaluate(({dialog},folder)=>{dialog.showOpenDialog=async()=>({canceled:false,filePaths:[folder]});},project);await page.getByTestId('local-project-add').click();const projectId=(await invoke('local.snapshot')).projects[0].id;
 const original='내 지식\n내 도구함\nUser content stays unchanged.';
 await invoke('draft.save',{instruction:original,criteria:[],goal:'',priority:'normal',outputs:[],reference_ids:[]});
 const item=await invoke('local.brain.remember',{projectId,title:'내 지식',content:original,scope:'PROJECT',mode:'AUTO',kind:'USER_PROVIDED',consent:true});
 await invoke('local.brain.remember',{projectId,title:'Related fixture record',content:'Recorded reference to [[내 지식]].',scope:'PROJECT',mode:'AUTO',kind:'USER_PROVIDED',consent:true});
 const knowledgeBefore=await invoke('local.brain.list',{projectId,query:''});assert.ok(knowledgeBefore.items.some(v=>v.title==='내 지식'&&v.content.includes(original)));
 await invoke('app.preferences.save',{background_on_close:true});const preferencesBefore=await invoke('app.preferences');assert.ok((await app.evaluate(()=>__languageMenus.at(-1))).includes('Open Voruvi'));
 await settings();assert.match(await page.locator('#page').innerText(),/Interface language/);
 const matrix=[];for(const language of ['en','ko']){await page.getByTestId('interface-language').selectOption(language);await page.waitForFunction(language=>document.documentElement.lang===language,language);for(const theme of ['light','dark']){await page.emulateMedia({colorScheme:theme});for(const [width,height] of [[1440,900],[1280,800],[1024,768]])for(const zoom of [1,1.25,1.5]){
  await app.evaluate(({BrowserWindow},{width,height,zoom})=>{const w=BrowserWindow.getAllWindows()[0];w.setSize(width,height);w.webContents.setZoomFactor(zoom);},{width,height,zoom});
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);assert.ok(await page.getByTestId('interface-language').isVisible());matrix.push({language,theme,width,height,zoom});
 }}}
 await page.getByTestId('interface-language').selectOption('en');await page.waitForFunction(()=>document.documentElement.lang==='en');
 await app.evaluate(({BrowserWindow})=>{const w=BrowserWindow.getAllWindows()[0];w.setSize(1280,800);w.webContents.setZoomFactor(1);});await page.emulateMedia({colorScheme:'light'});await page.screenshot({path:path.join(out,'native-settings-english.png')});
 await page.getByTestId('interface-language').selectOption('ko');await page.waitForFunction(()=>document.documentElement.lang==='ko');assert.equal(await page.locator('html').getAttribute('lang'),'ko');assert.ok((await app.evaluate(()=>__languageMenus.at(-1))).includes('Voruvi 열기'));assert.deepEqual(await invoke('app.preferences'),preferencesBefore);await page.screenshot({path:path.join(out,'native-settings-korean.png')});assert.equal((await invoke('draft.load')).instruction,original);
 await app.close();app=null;await launch();await settings();assert.equal(await page.getByTestId('interface-language').inputValue(),'ko');await page.getByTestId('interface-language').selectOption('en');await page.waitForFunction(()=>document.documentElement.lang==='en');assert.ok((await app.evaluate(()=>__languageMenus.at(-1))).includes('Stop work and quit'));
 await page.locator('[data-action=navigate][data-value=knowledge]').last().click();await page.locator('[data-action=wiki-node-open]').first().waitFor({state:'attached'});assert.equal(await page.getByTestId('wiki-graph').count(),0);await page.getByTestId('wiki-connections-tab').click();await page.locator('[data-action=wiki-overview]').click();await page.waitForFunction(()=>[...document.querySelectorAll('[data-testid=wiki-graph] canvas')].some(c=>{const x=c.getContext('2d');return x&&x.getImageData(0,0,c.width,c.height).data.some((v,i)=>i%4===3&&v>0);}));
 await page.getByTestId('wiki-records-tab').click();assert.equal(await page.getByTestId('wiki-graph').count(),0);assert.equal(await page.locator('[data-action=wiki-node-open]').filter({hasText:'내 지식'}).count(),1);assert.match(await page.getByTestId('wiki-page').innerText(),/My knowledge/);
 assert.equal(await page.locator('#wiki-records-heading').innerText(),'Recent knowledge');
 assert.equal(await page.getByTestId('wiki-records-tab').getAttribute('aria-pressed'),'true');
 await page.locator('#wiki-query').fill('User content stays unchanged.');await page.locator('#wiki-query').press('Enter');
 await page.locator('#wiki-records-heading').getByText('Search results',{exact:true}).waitFor();
 await page.getByRole('button',{name:'내 지식',exact:true}).click();await page.getByTestId('wiki-detail').getByText(/User content stays unchanged/).first().waitFor();
 await page.screenshot({path:path.join(out,'native-knowledge-english.png')});
 const connectionChecks=[];
 for(const language of ['en','ko']){
  await settings();await page.getByTestId('interface-language').selectOption(language);await page.waitForFunction(value=>document.documentElement.lang===value,language);
  for(const [width,height,zoom] of [[1440,900,1],[1024,768,1.5]]){
   await app.evaluate(({BrowserWindow},{width,height,zoom})=>{const w=BrowserWindow.getAllWindows()[0];w.setContentSize(width,height);w.webContents.setZoomFactor(zoom);},{width,height,zoom});
   const theme=zoom===1?'light':'dark';await page.emulateMedia({colorScheme:theme});
   await page.locator('[data-action=navigate][data-value=knowledge]').last().click();
   await page.locator('#wiki-query').fill('User content stays unchanged.');await page.locator('#wiki-query').press('Enter');
   await page.getByTestId('wiki-page').getByRole('button',{name:'내 지식',exact:true}).click();
   await page.getByTestId('wiki-detail').locator('.wiki-page-content').getByText(/User content stays unchanged/).waitFor();
   await page.getByTestId('wiki-connections-tab').click();const relations=page.getByTestId('wiki-relations');
   await relations.getByText('Related fixture record',{exact:true}).waitFor();
   assert.match(await relations.innerText(),language==='en'?/Record referencing this one/:/이 기록을 참고한 항목/);
   assert.doesNotMatch(await relations.innerText(),/desktop-user-input:/);
   assert.equal(await page.getByTestId('wiki-graph').count(),0);
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth+1),false);
   await app.evaluate(async({BrowserWindow},file)=>{
    const image=await BrowserWindow.getAllWindows()[0].webContents.capturePage();
    process.getBuiltinModule('fs').writeFileSync(file,image.toPNG());
   },path.join(out,`connections-${language}-${width}.png`));
   await relations.getByText(language==='en'?'Manually entered note':'직접 입력한 메모',{exact:true}).click();
   await relations.getByText(/^desktop-user-input:/).waitFor();
   await relations.getByRole('button',{name:/내 지식/}).click();
   await page.getByTestId('wiki-records-tab').click();
   assert.equal(await page.locator('#wiki-query').inputValue(),'User content stays unchanged.');
   await page.getByTestId('wiki-detail').locator('.wiki-page-content').getByText(/User content stays unchanged/).waitFor();
   connectionChecks.push({language,theme,width,height,zoom});
  }
 }
 const knowledgeAfter=await invoke('local.brain.list',{projectId,query:''});assert.deepEqual(knowledgeAfter,knowledgeBefore);assert.equal((await invoke('draft.load')).instruction,original);assert.deepEqual(errors,[]);
 await fs.writeFile(path.join(out,'native-language.json'),JSON.stringify({status:'PASS',base,realProviderCalls:0,languagePersistence:true,knowledgeAndDraftPreserved:true,englishDefault:true,languageChoices:['en','ko'],matrix,connectionChecks,rendererErrors:errors,build:'NOT_RUN',installation:'NOT_RUN'},null,2));console.log('PASS native language and knowledge connections; original draft/knowledge retained, Provider calls 0.');
})().catch(async e=>{console.error(e);if(page)await page.screenshot({path:path.join(out,'native-language-failure.png')}).catch(()=>{});process.exitCode=1;}).finally(async()=>{if(app)await app.close();});
