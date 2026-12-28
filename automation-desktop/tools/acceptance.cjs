'use strict';
// Optional installed Windows acceptance. Pass a legacy executable only when available.
// The desktop file picker is replaced only inside this isolated test process.
const { _electron } = require('playwright-core');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const {execFileSync} = require('node:child_process');
const manifest = require('../package.json');
const build = path.resolve(__dirname,'../../build');
const qa = path.join(build,execFileSync(process.env.VORUVI_BUILD_PYTHON || 'python',
  ['-I','-B',path.join(__dirname,'qa-fixtures.py')],{encoding:'utf8'}).trim());
const exe = path.join(build,'Voruvi-Local-'+manifest.version,'Voruvi Local.exe');
const env = {};
for(const k of ['SystemRoot','WINDIR','USERPROFILE','TEMP','TMP','LOCALAPPDATA','APPDATA','PATH','ProgramFiles','ComSpec']){
  if(process.env[k])env[k]=process.env[k];
}
const fingerprint = file => crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');
const old = process.argv[2], oldProfile = path.join(qa,'previous');
const marker = crypto.randomUUID();
const cases = JSON.parse(fs.readFileSync(path.join(qa,'expected.json'),'utf8'));
const checked = [];
async function legacy(restart) {
  const client = await _electron.launch({executablePath:old, args:['--user-data-dir='+oldProfile], env});
  try {
    const actual = await client.evaluate(({app})=>app.getPath('userData'));
    assert.equal(path.resolve(actual).toLowerCase(),oldProfile.toLowerCase());
    const page = await client.firstWindow();
    await page.waitForURL('supervisor://app/index.html');
    await page.waitForFunction(()=>Boolean(window.aiSupervisor));
    let prefs;
    for(let attempt=0;attempt<45;attempt++){
      const result=await page.evaluate(()=>window.aiSupervisor.invoke('app.preferences',{}));
      if(result?.ok && typeof result.data?.compact_layout==='boolean'){
        prefs=result.data;
        break;
      }
      await new Promise(resolve=>setTimeout(resolve,400));
    }
    assert.ok(prefs,'Legacy preferences did not load');
    if(!restart){
      await page.evaluate(value=>localStorage.setItem('automation-marker',value),marker);
      await client.evaluate(({session})=>session.defaultSession.flushStorageData());
    }
    assert.equal(await page.evaluate(()=>localStorage.getItem('automation-marker')),marker);
    return prefs;
  } finally {await client.close();}
}
async function check() {
  const before = old ? await legacy(false) : null;
  const client = await _electron.launch({executablePath:exe, args:['--automation-qa','--qa-id='+marker.replaceAll('-','')],env});
  try {
    const info = await client.evaluate(({app})=>({profile:app.getPath('userData'),packaged:app.isPackaged}));
    assert.equal(path.basename(info.profile),manifest.name+'-qa');
    assert.equal(info.packaged,true);
    const page = await client.firstWindow();
    await page.waitForSelector('#pick:enabled');
    await page.screenshot({path:path.join(qa,'new.png')});
    assert.equal(await page.evaluate(()=>localStorage.getItem('automation-marker')),null);
    for(const item of cases){
      const files = item.files.map(f=>path.join(qa,f));
      const hashes = files.map(fingerprint);
      await client.evaluate(({dialog},filePaths)=>{
        dialog.showOpenDialog=async()=>({canceled:false,filePaths});
      },files);
      await page.evaluate(()=>{delete document.body.dataset.state;document.querySelector('#pick').click();});
      await page.waitForFunction(()=>document.body.dataset.state && !document.querySelector('#pick').disabled);
      const got = await page.evaluate(()=>({state:document.body.dataset.state,
        values:[...document.querySelectorAll('.metric strong')].map(x=>x.textContent.replaceAll(',',''))}));
      assert.equal(got.state,item.state,item.id);
      assert.deepEqual(got.values,item.state==='BLOCKED'?[]:[item.total,item.candidate,item.pending],item.id);
      assert.deepEqual(files.map(fingerprint),hashes);
      checked.push(item.id);
      if(item.id==='S22')await page.screenshot({path:path.join(qa,'review.png')});
    }
  } finally {await client.close();}
  if(old)assert.deepEqual(await legacy(true),before);
  assert.equal(checked.length,30);
  console.log(JSON.stringify({directory:path.basename(qa),checked:checked.length,originalInputsUnchanged:true,
    installedLegacyRestart:!!old,version:manifest.version}));
}
check().catch(e=>{console.error(e);process.exitCode=1;});
