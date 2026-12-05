// Acceptance against an installed, unmodified Voruvi executable. All data is synthetic.
const {_electron}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict');
const exe=process.env.VORUVI_INSTALLED_EXE,output=process.env.VORUVI_INSTALL_QA_DIR;
if(!exe||!output)throw Error('Set VORUVI_INSTALLED_EXE and VORUVI_INSTALL_QA_DIR');
let app,page,base;const errors=[];
const action=(name,selector='')=>page.locator(`[data-action="${name}"]${selector}`).first();
async function snapshot(){const r=await page.evaluate(()=>aiSupervisor.invoke('personal.list',{}));assert.equal(r.ok,true,JSON.stringify(r.error));return r.data;}
async function waitState(condition){const until=Date.now()+20000;let last;while(Date.now()<until){try{const data=await snapshot();if(condition(data))return data;last=JSON.stringify(data).slice(0,600);}catch(e){last=e.message;}await new Promise(r=>setTimeout(r,200));}throw Error("Workspace state timeout: "+last);}
async function launch(){
 const env={...process.env};for(const key of ['ELECTRON_RUN_AS_NODE','AI_SUPERVISOR_TEST_STATE','AI_SUPERVISOR_FIXTURE_URL','AI_SUPERVISOR_FIXTURE_ID'])delete env[key];
 app=await _electron.launch({executablePath:exe,args:['--user-data-dir='+path.join(base,'browser')],env});assert.equal(path.resolve(await app.evaluate(({app})=>app.getPath('userData'))).toLowerCase(),path.resolve(base,'browser').toLowerCase(),'Isolated standard user profile is required');page=await app.firstWindow();page.setDefaultTimeout(20000);page.on('pageerror',e=>errors.push(e.message));
 await action('local-personal-open').waitFor();await action('local-personal-open').click();await page.getByTestId('personal-workspace').waitFor();await action('local-personal-create').waitFor();await waitState(d=>Array.isArray(d.works));
}
(async()=>{
 await fs.mkdir(output,{recursive:true});base=await fs.mkdtemp(path.join(output,'installed-profile-'));
 // Do not launch from a source or unpacked build directory: caller supplies an installer-produced path.
 assert.equal(await appIsPackagedPath(),true);
 await launch();assert.equal(await app.evaluate(({app})=>app.isPackaged),true);
 await page.locator('#personal-title').fill('Installed QA report');await page.locator('#personal-goal').fill('Verify a synthetic report and reuse the method.');await action('local-personal-create').click();
 let data=await waitState(d=>d.works.length===1);let w=data.works[0];assert.equal(w.title,'Installed QA report');
 await page.locator('#personal-criterion').fill('Required text');await page.locator('[data-personal-input=kind]').selectOption('literal');await page.locator('#personal-phrase').fill('QA_REQUIRED');await action('local-personal-requirement').click();await waitState(d=>d.works[0].criteria.length===1);
 await page.locator('#personal-criterion').fill('Human check');await page.locator('[data-personal-input=kind]').selectOption('human');await action('local-personal-requirement').click();data=await waitState(d=>d.works[0].criteria.length===2);
 const file=path.join(base,'result.txt');await fs.writeFile(file,'QA_REQUIRED\nSynthetic data.','utf8');
 // Substitute only folder/file picker result; actual installed IPC, engine and renderer run normally.
 await app.evaluate(({dialog},f)=>{dialog.showOpenDialog=async()=>({canceled:false,filePaths:[f]});},file);
 await action('local-personal-attach').click();data=await waitState(d=>d.works[0].artifacts.length===1);w=data.works[0];const aid=w.artifacts[0].id,cid=w.criteria[1].id;
 assert.deepEqual(w.artifacts[0].requirements.map(r=>r.status),['PASS','NOT_RUN']);
 await page.locator(`#personal-review-${aid}-${cid}`).fill('Verified synthetic output');await action('local-personal-review','[data-status=PASS]').click();await waitState(d=>d.works[0].artifacts[0].requirements[1].status==='PASS');
 await fs.writeFile(file,'Changed synthetic output','utf8');await action('local-personal-recheck').click();data=await waitState(d=>d.works[0].artifacts[0].version===2);assert.deepEqual(data.works[0].artifacts[0].requirements.map(r=>r.status),['FAIL','STALE']);
 await page.locator('#personal-noteTitle').fill('Synthetic note');await page.locator('#personal-noteContent').fill('Remember the report criteria');await action('local-personal-note').click();await waitState(d=>d.knowledge.length===1);await page.locator('[data-personal-note]').first().check();await action('local-personal-brief').click();await page.locator('textarea[readonly]').waitFor();assert.match(await page.locator('textarea[readonly]').inputValue(),/Remember the report criteria/);
 await page.locator('#personal-template').fill('Reusable report');await action('local-personal-template').click();await waitState(d=>d.templates.length===1);await action('local-personal-repeat').click();data=await waitState(d=>d.works.length===2);assert.deepEqual(data.works[1].artifacts,[]);assert.equal(data.works[1].criteria.length,2);
 const report=path.join(base,'work-record.json');await app.evaluate(({dialog},f)=>{dialog.showSaveDialog=async()=>({canceled:false,filePath:f});},report);
 await action('local-personal-export').click();for(let n=0;n<40;n++){try{await fs.access(report);break;}catch{await new Promise(r=>setTimeout(r,250));}}
 const exported=JSON.parse(await fs.readFile(report,'utf8'));assert.equal(exported.schema,'voruvi-personal-work-v1');assert.equal(exported.work.id,data.works[1].id);
 await page.screenshot({path:path.join(output,'installed-workspace.png')});await app.close();app=null;
 await launch();data=await snapshot();assert.equal(data.works.length,2);assert.equal(data.knowledge.length,1);assert.equal(data.templates.length,1);assert.equal(data.works[0].artifacts[0].version,2);assert.deepEqual(errors,[]);
 await app.close();app=null;
 await fs.writeFile(path.join(output,'installed-ui-results.json'),JSON.stringify({status:'PASS',packaged:true,normalStartup:true,installedExecutable:exe,syntheticNativeDialogSelection:true,providerActionRequested:false,workCreated:true,criteria:['literal','human'],staleReview:true,knowledgeBrief:true,templateRepeat:true,export:true,restartPersistence:true,errors},null,2));
 console.log('PASS installed Voruvi: work, criteria, selected file inspection, stale review, knowledge, repeat, export, restart.');
})().catch(async e=>{console.error(e.stack);if(page)await page.screenshot({path:path.join(output,'installed-failure.png')}).catch(()=>{});process.exitCode=1;}).finally(async()=>{if(app)await app.close().catch(()=>{});});
async function appIsPackagedPath(){const resources=path.join(path.dirname(exe),'resources');try{await fs.access(path.join(resources,'app.asar'));await fs.access(path.join(resources,'engine','python','python.exe'));return true;}catch{return false;}}
