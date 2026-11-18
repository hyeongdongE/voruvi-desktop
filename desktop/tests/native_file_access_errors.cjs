// Native permission-error UI regression. Historical file is read-only evidence;
// deterministic fixtures retain coverage after that file is eventually repaired.
const {_electron:electron}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict');let app;
(async()=>{
 const base=path.resolve(process.env.FINAL_STABILIZATION_BASE),desktop=path.resolve(__dirname,'..'),out=path.join(base,'work/final-stabilization');
 const env={...process.env,AI_SUPERVISOR_TEST_STATE:path.join(out,'ui-profile')};delete env.ELECTRON_RUN_AS_NODE;
 app=await electron.launch({executablePath:process.env.SUPERVISOR_TEST_EXE||path.join(desktop,'node_modules/electron/dist/electron.exe'),args:[...(process.env.SUPERVISOR_TEST_EXE?[]:[desktop]),'--development-fixture','--user-data-dir='+path.join(out,process.env.SUPERVISOR_TEST_EXE?'ui-browser-packaged':'ui-browser')],env});
 const page=await app.firstWindow(),errors=[];page.setDefaultTimeout(12000);page.on('pageerror',e=>errors.push(e.message));await page.getByTestId('local-message').waitFor();
 const invoke=async(action,payload={})=>page.evaluate(p=>window.aiSupervisor.invoke(p.action,p.payload),{action,payload});
 const pick=async file=>app.evaluate(({dialog},file)=>{dialog.showOpenDialog=async()=>({canceled:false,filePaths:[file]});},file);
 const before=(await invoke('local.snapshot')).data,selected=await page.getByTestId('local-conversation').getAttribute('data-session-id');await page.getByTestId('local-message').fill('TEST unsent draft preserved');
 await page.locator('[data-action="navigate"][data-value="knowledge"]').click();
 const ledger=JSON.parse(await fs.readFile(path.join(base,'work/p0-live/ledger.json'),'utf8')),denied=path.join(ledger.sessions.codex.cwd,'codex.txt'),good=path.join(ledger.sessions.claude.cwd,'claude.txt');
 await pick(denied);const historical=await invoke('files.pick');
 if(!historical.ok){
  assert.equal(historical.error.code,'EPERM');assert.equal(historical.error.status,400);await page.getByTestId('files-pick').first().click();await page.getByTestId('error-banner').waitFor();
  const banner=await page.getByTestId('error-banner').innerText();assert.match(banner,/파일.*EPERM/);assert.doesNotMatch(banner,/서버가 준비|503/);await page.screenshot({path:path.join(base,'outputs/final-stabilization-file-error.png')});await page.getByTestId('error-dismiss').click();
 }
 const fixtures=[];
 for(const code of ['EPERM','EACCES','EIO']){
  await pick(good);await app.evaluate((_,p)=>{const fs=process.getBuiltinModule('fs/promises');globalThis.TEST_originalOpen=fs.open;fs.open=async function(target,...rest){if(target===p.file)throw Object.assign(Error('TEST scoped '+p.code+' fixture'),{code:p.code});return globalThis.TEST_originalOpen.call(this,target,...rest);};},{file:good,code});
  const result=await invoke('files.pick');assert.equal(result.ok,false);assert.equal(result.error.code,code);assert.equal(result.error.status,code==='EIO'?503:400);
  if(code!=='EIO'){await page.getByTestId('files-pick').first().click();await page.getByTestId('error-banner').waitFor();const text=await page.getByTestId('error-banner').innerText();assert.match(text,new RegExp('파일.*'+code));assert.doesNotMatch(text,/서버가 준비|503/);await page.getByTestId('error-dismiss').click();}
  await app.evaluate(()=>{process.getBuiltinModule('fs/promises').open=globalThis.TEST_originalOpen;});fixtures.push({code,status:result.error.status,kind:'TEST injection on one path only'});
 }
 await pick(good);await page.getByTestId('files-pick').first().click();await page.getByTestId('dialog').waitFor();await page.locator('[data-action="dialog-close"]').first().click();await page.getByTestId('nav-requests').click();
 assert.equal(await page.getByTestId('local-conversation').getAttribute('data-session-id'),selected);assert.equal(await page.getByTestId('local-message').inputValue(),'TEST unsent draft preserved');const after=(await invoke('local.snapshot')).data;assert.deepEqual(after.sessions,before.sessions);assert.equal((await invoke('app.status')).data.engine.state,'RUNNING');assert.deepEqual(errors,[]);
 const evidence={executable:process.env.SUPERVISOR_TEST_EXE||'source Electron',historical,fixtures,pageErrors:errors,modelCalls:0,checks:['exact local file permission error','generic operational 503 unchanged','normal file picker recovers','sessions and unsent draft unchanged','native app remains RUNNING']};
 await fs.writeFile(path.join(out,process.env.SUPERVISOR_TEST_EXE?'ui-error-packaged.json':'ui-error-source.json'),JSON.stringify(evidence,null,2));await page.screenshot({path:path.join(base,'outputs/final-stabilization-ui.png')});await app.close();app=null;console.log('PASS: historical read + deterministic EPERM/EACCES/EIO, healthy picker, sessions/draft and usable app; model calls 0');
})().catch(async e=>{console.error(e.stack);if(app)await app.evaluate(({app})=>app.exit(1)).catch(()=>{});process.exitCode=1;});
