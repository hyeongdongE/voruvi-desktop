// Separate experimental entry. The normal Voruvi app, profile and grants are never opened.
const {app,BrowserWindow,ipcMain,dialog,protocol,net,session}=require('electron');
const fs=require('node:fs/promises'),path=require('node:path'),{pathToFileURL}=require('node:url');
const {EngineClient}=require('./engine-client.cjs');
const {trustedSender,assetPath}=require('./security.cjs');
const {validatePersonalAction}=require('./personal-policy.cjs');
const state=process.env.VORUVI_PERSONAL_STATE;
if(!process.argv.includes('--personal-software-preview')||!state||!path.isAbsolute(state)){app.exit(2);}
else{
app.setPath('userData',path.join(path.resolve(state),'browser'));
app.setName('Voruvi Next Preview');
protocol.registerSchemesAsPrivileged([{scheme:'supervisor',privileges:{standard:true,secure:true,supportFetchAPI:true}}]);
let window,engine,selection,picking=false,closing=false;
async function ask(action,payload){const r=await engine.invoke(action,payload);if(!r.ok){const e=Error(r.error.message);e.code=r.error.code;throw e;}return r.data;}
async function readSelected(file){
 const h=await fs.open(file,'r');try{const before=await h.stat();if(!before.isFile()||before.size>2*1024*1024||before.size===0)throw Error('비어 있지 않은 2MB 이하 파일을 선택해 주세요.');const bytes=await h.readFile();const after=await h.stat();if(bytes.length!==before.size||after.size!==before.size||after.mtimeMs!==before.mtimeMs)throw Error('선택한 파일이 바뀌었습니다. 다시 선택해 주세요.');return bytes;}finally{await h.close();}
}
app.whenReady().then(async()=>{
 app.setAppUserModelId('local.ai-supervisor.desktop.personal-preview');
 session.defaultSession.setPermissionRequestHandler((_wc,_p,callback)=>callback(false));
 const files={'/index.html':'index.html','/app.js':'app.js','/styles.css':'styles.css'};
 protocol.handle('supervisor',async request=>{try{
  const u=new URL(request.url);if(u.hostname!=='app'||u.search||u.hash||/%|\\|\.\./.test(u.pathname))throw Error('asset');
  const file=files[u.pathname]?path.join(__dirname,'renderer/personal',files[u.pathname]):assetPath(request.url,__dirname);
  const response=await net.fetch(pathToFileURL(file).href),headers=new Headers(response.headers);
  headers.set('Content-Security-Policy',"default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; font-src 'self'; connect-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'");
  return new Response(response.body,{status:response.status,headers});
 }catch{return new Response('Not found',{status:404});}});
 const resource=app.isPackaged?path.join(process.resourcesPath,'engine'):path.join(__dirname,'resources/engine');
 engine=new EngineClient({python:path.join(resource,'python/python.exe'),backend:path.join(resource,'backend'),stateDir:path.join(state,'tools'),backendModule:'personal_tools'});
 window=new BrowserWindow({width:1440,height:900,minWidth:700,minHeight:550,title:'Voruvi Next — 개인 도구 실험',icon:path.join(__dirname,'renderer/assets/brand/app-icon-windows.ico'),backgroundColor:'#F6F2EA',webPreferences:{preload:path.join(__dirname,'personal-preload.cjs'),contextIsolation:true,sandbox:true,nodeIntegration:false,webSecurity:true,spellcheck:false}});
 window.setMenuBarVisibility(false);window.webContents.setWindowOpenHandler(()=>({action:'deny'}));window.webContents.on('will-navigate',e=>e.preventDefault());
 ipcMain.handle('personal:invoke',async(event,action,payload={})=>{
  try{
   if(!trustedSender(event,window.webContents))throw Error('허용하지 않은 요청 출처입니다.');validatePersonalAction(action,payload);
   if(action==='import.pick'){
    if(picking)throw Error('파일 선택 창이 이미 열려 있어요.');picking=true;
    try{const pick=await dialog.showOpenDialog(window,{title:'내 자료 가져오기',properties:['openFile'],filters:[{name:'표 자료',extensions:['csv','xlsx']}]});if(pick.canceled)return {ok:true,data:{canceled:true}};
     const file=pick.filePaths[0];if(!['.csv','.xlsx'].includes(path.extname(file).toLowerCase()))throw Error('CSV 또는 XLSX를 선택해 주세요.');
     const data=await readSelected(file);selection={name:path.basename(file),data:data.toString('base64')};return {ok:true,data:await ask('import.preview',selection)};
    }finally{picking=false;}
   }
   if(action==='import.sheet'){if(!selection)throw Error('먼저 파일을 선택해 주세요.');return {ok:true,data:await ask('import.preview',{...selection,sheet:payload.sheet})};}
   if(action==='tool.save'){
    const output=await ask('tool.export',{toolId:payload.toolId});
    const pick=await dialog.showSaveDialog(window,{title:'내 자료 내보내기',defaultPath:'Voruvi 내 자료.json',filters:[{name:'자료와 원본 값',extensions:['json']}]});
    if(pick.canceled)return {ok:true,data:{saved:false}};
    await fs.writeFile(pick.filePath,JSON.stringify(output,null,2),{encoding:'utf8',flag:'wx'});return {ok:true,data:{saved:true}};
   }
   return {ok:true,data:await ask(action,payload)};
  }catch(error){return {ok:false,error:{code:error.code||'LOCAL_OPERATION_FAILED',message:error.code==='EEXIST'?'같은 이름의 파일이 있어요. 다른 이름으로 저장해 주세요.':error.message||'작업을 완료하지 못했습니다.',retryable:false}};}
 });
 try{await engine.start();await window.loadURL('supervisor://app/index.html');}
 catch{await dialog.showMessageBox(window,{type:'error',message:'개인 도구 엔진을 시작하지 못했습니다. 기존 Voruvi 자료는 변경하지 않았습니다.'});app.quit();}
});
app.on('window-all-closed',()=>app.quit());
app.on('before-quit',event=>{if(closing)return;event.preventDefault();closing=true;(async()=>{try{await engine?.stop();app.exit();}catch{closing=false;await dialog.showMessageBox({type:'error',message:'저장 엔진 종료를 확인하지 못했습니다. 잠시 후 다시 닫아 주세요.'});}})();});
}
