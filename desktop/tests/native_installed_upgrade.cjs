// Genuine old/new NSIS installs, normal profile. No AI requests. All records synthetic.
const {_electron}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict');
const {createHash}=require('node:crypto');
const exe=process.env.VORUVI_INSTALLED_EXE,out=process.env.VORUVI_INSTALL_QA_DIR,mode=process.argv[2];
if(!exe||!out||!['seed','check'].includes(mode))throw Error('Specify installed exe, QA output and seed/check');
const base=path.join(out,'upgrade-synthetic'),profile=path.join(base,'profile'),project=path.join(base,'project'),record=path.join(base,'before.json'),errors=[];
let app,page;
const note='Synthetic upgrade note — no customer or provider data.';
const draft='Synthetic unsubmitted draft';
async function invoke(action,payload={}){const r=await page.evaluate(({action,payload})=>aiSupervisor.invoke(action,payload),{action,payload});assert.equal(r.ok,true,JSON.stringify(r.error));return r.data;}
async function launch(){const env={...process.env};for(const k of ['ELECTRON_RUN_AS_NODE','AI_SUPERVISOR_TEST_STATE','AI_SUPERVISOR_FIXTURE_URL','AI_SUPERVISOR_FIXTURE_ID'])delete env[k];
 app=await _electron.launch({executablePath:exe,args:['--user-data-dir='+profile],env});
 assert.equal(await app.evaluate(({app})=>app.isPackaged),true);
 assert.equal(path.resolve(await app.evaluate(({app})=>app.getPath('userData'))).toLowerCase(),path.resolve(profile).toLowerCase());
 page=await app.firstWindow();page.setDefaultTimeout(30000);page.on('pageerror',e=>errors.push(e.message));
 await page.waitForFunction(()=>typeof aiSupervisor!=='undefined');
 for(let i=0;i<100;i++){const r=await page.evaluate(()=>aiSupervisor.invoke('local.snapshot',{}));if(r.ok)return;await new Promise(r=>setTimeout(r,250));}throw Error('Local engine unavailable');
}
async function hash(file){return createHash('sha256').update(await fs.readFile(file)).digest('hex');}
async function getState(projectId){const s=await invoke('local.snapshot'),k=await invoke('local.brain.list',{projectId,query:''});return {project:s.projects.find(p=>p.id===projectId),sessions:s.sessions.filter(p=>p.projectId===projectId).map(p=>({id:p.id,provider:p.provider,cwd:p.cwd,state:p.state})),knowledge:k.items.filter(p=>p.title==='Synthetic upgrade knowledge').map(p=>({title:p.title,content:p.content})),draft:(await invoke('draft.load')).instruction,preferences:await invoke('app.preferences'),fileSha:await hash(path.join(project,'original.txt'))};}
(async()=>{
 await fs.mkdir(base,{recursive:true});
 if(mode==='seed'){
  await fs.mkdir(project);await fs.writeFile(path.join(project,'original.txt'),'Original synthetic project content.','utf8');
  await launch();assert.equal(await app.evaluate(({app})=>app.getVersion()),'0.4.1-beta.47.7');
  await app.evaluate(({dialog},folder)=>{dialog.showOpenDialog=async()=>({canceled:false,filePaths:[folder]});},project);
  await invoke('local.project.pick');const initial=await invoke('local.snapshot');assert.equal(initial.projects.length,1);const projectId=initial.projects[0].id;
  await invoke('local.session.create',{projectId,provider:'codex'});
  await invoke('local.brain.remember',{projectId,title:'Synthetic upgrade knowledge',content:note,scope:'PROJECT',mode:'AUTO',kind:'USER_PROVIDED',consent:true});
  await invoke('draft.save',{instruction:draft,criteria:[],goal:'',priority:'normal',outputs:[],reference_ids:[]});
  await invoke('app.preferences.save',{background_on_close:true});
  const before=await getState(projectId);assert.equal(before.sessions.length,1);assert.equal(before.knowledge.length,1);assert.match(before.knowledge[0].content,/Synthetic upgrade note/);assert.equal(before.draft,draft);
  await fs.writeFile(record,JSON.stringify({projectId,before}));await app.close();app=null;assert.deepEqual(errors,[]);console.log('PASS old installed profile seeded.');
 }else{
  const {projectId,before}=JSON.parse(await fs.readFile(record,'utf8'));await launch();assert.equal(await app.evaluate(({app})=>app.getVersion()),require('../package.json').version);
  const after=await getState(projectId);
  assert.equal(after.project.id,before.project.id);assert.equal(after.project.path,before.project.path);
  for(const key of ['sessions','knowledge','draft','preferences','fileSha'])assert.deepEqual(after[key],before[key],key+' not preserved');
  await page.getByTestId('local-room-open').click();
  const room=page.locator('.vr-room');
  const click=async(op,key='')=>{
   await room.locator('[data-do="'+op+'"]'+(key?'[data-key="'+key+'"]':'')).first().click({timeout:10000});
   await page.waitForFunction(()=>!document.querySelector('.vr-room section')?.inert);
  };
  await room.locator('[name=lead]').fill('검증팀');
  await click('workspace');await click('tab','edit');await click('sample');
  await click('save');await click('confirm');
  await room.locator('[data-do=link]').first().waitFor({timeout:10000});
  assert.equal(await room.locator('[data-do=link]').count(),2);
  await page.screenshot({path:path.join(out,'installed-brief.png')});
  await click('link','API');await click('bind');
  const checked=await invoke('local.room',{op:'read',body:{},projectId,revision:''});
  assert.equal(checked.bindings.length,1);
  assert.equal(checked.board.requirements[0].id,'REQ-1');assert.equal(checked.board.apis[0].method,'GET');
  await page.screenshot({path:path.join(out,'installed-team.png')});
  await click('close');console.log('PASS installed team workspace, requirements, API and session binding. No AI calls.');
  await page.locator('[data-action=local-personal-open]').first().click();await page.getByTestId('personal-workspace').waitFor();
  const personal=await invoke('personal.list');assert.deepEqual(personal.works,[]);assert.deepEqual(personal.knowledge,[]);
  const layout=[];
  for(const language of ['en','ko']){
   await page.locator('[data-action=navigate][data-value=settings]').last().click();
   await page.getByTestId('interface-language').selectOption(language);
   await page.waitForFunction(v=>document.documentElement.lang===v,language);
   await page.locator('[data-action=local-personal-open]').first().click();
   await page.getByTestId('personal-workspace').waitFor();
   for(const theme of ['light','dark']){
    await page.emulateMedia({colorScheme:theme});
    for(const [width,height,zoom] of [[1280,800,1],[1024,768,1],[1280,800,1.25]]){
     await app.evaluate(({BrowserWindow},{width,height,zoom})=>{const w=BrowserWindow.getAllWindows()[0];w.setSize(width,height);w.webContents.setZoomFactor(zoom);},{width,height,zoom});
     await page.waitForFunction(()=>document.querySelector('[data-testid=personal-workspace]'));
     assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false,'Horizontal viewport overflow');
     assert.equal(await page.locator('#personal-title').isVisible(),true);
     layout.push({language,theme,width,height,zoom});
    }
   }
  }
  await page.screenshot({path:path.join(out,'upgrade-personal-workspace.png')});await app.close();app=null;assert.deepEqual(errors,[]);
  await fs.writeFile(path.join(out,'installed-upgrade-results.json'),JSON.stringify({status:'PASS',oldVersion:'0.4.1-beta.47.7',newVersion:require('../package.json').version,installed:true,projectPreserved:true,sessionPreserved:true,knowledgePreserved:true,draftPreserved:true,preferencesPreserved:true,originalFilePreserved:true,newWorkspaceInitialized:true,automatedLayoutCases:layout,providerActionRequested:false,errors},null,2));
  console.log('PASS actual installer upgrade: project/session/knowledge/draft/preferences/original file preserved.');
 }
})().catch(async e=>{console.error(e.stack);if(page)await page.screenshot({path:path.join(out,'upgrade-failure.png')}).catch(()=>{});process.exitCode=1;}).finally(async()=>{if(app)await app.close().catch(()=>{});});
