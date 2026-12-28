'use strict';
const {app, BrowserWindow, session, ipcMain, dialog} = require('electron');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const {configure} = require('./profile.cjs');
const {readInputs, workspace} = require('./bridge.cjs');
const smoke = process.argv.includes('--automation-smoke');
const profile = configure(app, smoke || process.argv.includes('--automation-qa'));
const testId=process.argv.includes('--automation-qa') && process.argv.find(x=>/^--qa-id=[0-9a-f]{32}$/.test(x));
const db = path.join(profile.userData, testId ? 'qa-'+testId.slice(8)+'.sqlite3' : 'automation.sqlite3');
if (!app.requestSingleInstanceLock()) { app.quit(); return; }

let win, busy = false;
const engine = path.join(process.resourcesPath, 'engine');
const home = pathToFileURL(path.join(__dirname, 'index.html')).href;
const sample = ['온유,001,1,10000\n별빛,002,1,20000\n', '별빛,002,1,20000\n'].map((rows,i) => ({
  name: '예제 ' + (i+1) + '.csv', bytes: Buffer.from('거래처,주문번호,주문행,금액\n' + rows)
}));

const allowed = new Set(['list','get','create','edit','archive','ack','undo','import','example','pick']);
ipcMain.handle('automation:invoke', async (event, action, body) => {
  if (!win || event.sender !== win.webContents || event.senderFrame !== win.webContents.mainFrame ||
      event.senderFrame.url !== home || !allowed.has(action) || busy) throw Error('DENIED');
  busy = true;
  try {
    if (action==='import') {
      const chosen = await dialog.showOpenDialog(win,{properties:['openFile'],
        title:'이전 Voruvi의 업무 기록 선택',filters:[{name:'Voruvi JSON',extensions:['json']}]});
      if (chosen.canceled) return null;
      if (chosen.filePaths.length!==1) throw Error('IMPORT');
      const [source]=await readInputs(chosen.filePaths,'.json');
      let record;
      try {record=JSON.parse(source.bytes.toString('utf8').replace(/^\uFEFF/,''));}
      catch {throw Error('IMPORT');}
      if (record?.schema!=='voruvi-personal-work-v1' || !record.work) throw Error('IMPORT');
      const {id,title,goal}=record.work;
      return await workspace(engine,db,'import',{record:{schema:record.schema,work:{id,title,goal}}});
    }
    if (!['pick','example'].includes(action)) return await workspace(engine,db,action,body);
    let files = sample;
    if (action === 'pick') {
      const chosen = await dialog.showOpenDialog(win, {properties: ['openFile','multiSelections'],
        filters: [{name: '매출 파일', extensions: ['csv']}]});
      if (chosen.canceled) return null;
      files = await readInputs(chosen.filePaths);
    }
    const result = await workspace(engine,db,'inspect',{
      files:files.map(f=>f.bytes.toString('base64')),task:action==='example'?null:body
    });
    return {...result,names:files.map(f=>f.name)};
  } catch (e) {
    const codes=['FORMAT','LIMIT','CHANGED','ENGINE','INVALID','STALE','DUPLICATE','IMPORT','USED','VERSION','STORAGE','MISSING'];
    return {error:codes.includes(e.message) ? e.message : 'READ'};
  } finally { busy = false; }
});

app.on('second-instance', () => { if (win) {win.show();win.focus();} });
app.on('window-all-closed', () => app.quit());
app.whenReady().then(async () => {
  session.defaultSession.setPermissionRequestHandler((_w,_p,cb) => cb(false));
  session.defaultSession.setPermissionCheckHandler(() => false);
  session.defaultSession.webRequest.onBeforeRequest({urls:['http://*/*','https://*/*','ws://*/*','wss://*/*']},
    (_details, cb) => cb({cancel:true}));
  win = new BrowserWindow({width:1160,height:825,minWidth:880,minHeight:660,show:false,
    backgroundColor:'#f4f6f6',autoHideMenuBar:true,
    webPreferences:{preload:path.join(__dirname,'preload.cjs'),sandbox:true,contextIsolation:true,
      nodeIntegration:false,backgroundThrottling:!smoke}});
  win.webContents.setWindowOpenHandler(() => ({action:'deny'}));
  win.webContents.on('will-navigate', e => e.preventDefault());
  win.on('closed', () => {win=null;});
  await win.loadURL(home);
  await win.webContents.executeJavaScript('window.workspaceReady');
  if (!smoke) {win.show();return;}
  // Only bundled content and a fixed synthetic input. Never open a real picker in QA.
  const test = await win.webContents.executeJavaScript(
    "(async()=>{document.getElementById('example').click();" +
    "for(let i=0;i<200;i++){await new Promise(r=>setTimeout(r,80));" +
    "if(!document.getElementById('example').disabled)break;}" +
    "const prev=localStorage.getItem('qa-run');localStorage.setItem('qa-run','yes');" +
    "return {prev,state:document.body.dataset.state,text:document.getElementById('report').innerText}})()");
  await session.defaultSession.flushStorageData();
  const fs = require('node:fs/promises');
  await fs.writeFile(path.join(profile.userData,'smoke.json'), JSON.stringify({...test,profile,
    name:app.getName(),version:app.getVersion(),packaged:app.isPackaged}));
  const image = await win.webContents.capturePage();
  await fs.writeFile(path.join(profile.userData,'smoke.png'), image.toPNG());
  app.exit(test.state==='REVIEW' ? 0 : 1);
}).catch(() => {console.error('Voruvi Local startup failed');app.exit(1);});
