'use strict';
const {app, BrowserWindow, session, ipcMain, dialog} = require('electron');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const {configure} = require('./profile.cjs');
const {readInputs, inspect} = require('./bridge.cjs');
const smoke = process.argv.includes('--automation-smoke');
const profile = configure(app, smoke || process.argv.includes('--automation-qa'));
if (!app.requestSingleInstanceLock()) { app.quit(); return; }

let win, busy = false;
const engine = path.join(process.resourcesPath, 'engine');
const home = pathToFileURL(path.join(__dirname, 'index.html')).href;
const sample = ['온유,001,1,10000\n별빛,002,1,20000\n', '별빛,002,1,20000\n'].map((rows,i) => ({
  name: '예제 ' + (i+1) + '.csv', bytes: Buffer.from('거래처,주문번호,주문행,금액\n' + rows)
}));

ipcMain.handle('sales:inspect', async (event, action) => {
  if (!win || event.sender !== win.webContents || event.senderFrame !== win.webContents.mainFrame ||
      event.senderFrame.url !== home || !['example','pick'].includes(action) || busy) throw Error('DENIED');
  busy = true;
  try {
    let files = sample;
    if (action === 'pick') {
      const chosen = await dialog.showOpenDialog(win, {properties: ['openFile','multiSelections'],
        filters: [{name: '매출 파일', extensions: ['csv']}]});
      if (chosen.canceled) return null;
      files = await readInputs(chosen.filePaths);
    }
    return await inspect(engine, files);
  } catch (e) {
    return {state:'BLOCKED', reason:['FORMAT','LIMIT','CHANGED','ENGINE'].includes(e.message) ? e.message : 'READ'};
  } finally { busy = false; }
});

app.on('second-instance', () => { if (win) {win.show();win.focus();} });
app.on('window-all-closed', () => app.quit());
app.whenReady().then(async () => {
  session.defaultSession.setPermissionRequestHandler((_w,_p,cb) => cb(false));
  session.defaultSession.setPermissionCheckHandler(() => false);
  session.defaultSession.webRequest.onBeforeRequest({urls:['http://*/*','https://*/*','ws://*/*','wss://*/*']},
    (_details, cb) => cb({cancel:true}));
  win = new BrowserWindow({width:1030,height:760,minWidth:790,minHeight:610,show:false,
    backgroundColor:'#f4f6f6',autoHideMenuBar:true,
    webPreferences:{preload:path.join(__dirname,'preload.cjs'),sandbox:true,contextIsolation:true,
      nodeIntegration:false,backgroundThrottling:!smoke}});
  win.webContents.setWindowOpenHandler(() => ({action:'deny'}));
  win.webContents.on('will-navigate', e => e.preventDefault());
  win.on('closed', () => {win=null;});
  await win.loadURL(home);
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
