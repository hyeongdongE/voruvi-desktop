const {app,BrowserWindow,protocol,ipcMain,dialog,net,session}=require('electron');
const path=require('node:path');const fs=require('node:fs/promises');const {pathToFileURL}=require('node:url');const {randomUUID,createHash}=require('node:crypto');
const {validateAction,trustedSender,assetPath,BoundaryError}=require('./security.cjs');
const {OperationJournal}=require('./operation-journal.cjs');
const {EngineClient}=require('./engine-client.cjs');const {RuntimeHost}=require('./lifecycle.cjs');const {CompanyClient}=require('./company-client.cjs');
protocol.registerSchemesAsPrivileged([{scheme:'supervisor',privileges:{standard:true,secure:true,supportFetchAPI:true}}]);
if(!app.requestSingleInstanceLock()){app.quit();return;}
let window,host,company;let diagnosticWrite=Promise.resolve();const selections=new Map();
const fixtureMode=process.argv.includes('--development-fixture');
const stateDir=process.env.AI_SUPERVISOR_TEST_STATE&&fixtureMode?path.resolve(process.env.AI_SUPERVISOR_TEST_STATE):path.join(app.getPath('userData'),'local-profile');
if(fixtureMode&&process.env.AI_SUPERVISOR_FIXTURE_URL)company=new CompanyClient({baseURL:process.env.AI_SUPERVISOR_FIXTURE_URL,fixtureId:process.env.AI_SUPERVISOR_FIXTURE_ID,fixtureMode});
const operations=new OperationJournal(stateDir);
async function ticket(paths){
 for(const [id,s] of selections)if(Date.now()-s.created>10*60*1000)selections.delete(id);
 if(selections.size+paths.length>100)throw new BoundaryError('파일 선택 한도에 도달했습니다. 앱을 다시 열어 주세요.',409);
 const pending=[];for(const filename of paths){const p=path.resolve(filename);const s=await fs.lstat(p);if(!s.isFile()||s.isSymbolicLink()||s.nlink!==1||s.size<=0||s.size>4*1024*1024)throw new BoundaryError('최대 4 MB 일반 텍스트 파일만 선택할 수 있습니다.');
  const handle=await fs.open(p,'r');let bytes;try{const opened=await handle.stat();if(opened.dev!==s.dev||opened.ino!==s.ino||opened.size!==s.size||opened.mtimeMs!==s.mtimeMs)throw new BoundaryError('선택한 파일이 변경되었습니다.',409);bytes=Buffer.alloc(s.size+1);const read=await handle.read(bytes,0,bytes.length,0);if(read.bytesRead!==s.size)throw new BoundaryError('선택한 파일이 변경되었습니다.',409);bytes=bytes.subarray(0,read.bytesRead);const after=await handle.stat();if(after.mtimeMs!==s.mtimeMs||after.size!==s.size)throw new BoundaryError('선택한 파일이 변경되었습니다.',409);}finally{await handle.close();}
  pending.push({digest:createHash('sha256').update(bytes).digest('hex'),dev:s.dev,ino:s.ino,selection_id:randomUUID(),path:p,name:path.basename(p),size_bytes:s.size,mtime:s.mtimeMs,created:Date.now()});}
 for(const s of pending)selections.set(s.selection_id,{path:s.path,name:s.name,size:s.size_bytes,mtime:s.mtime,created:s.created,digest:s.digest,dev:s.dev,ino:s.ino});
 return {files:pending.map(({selection_id,name,size_bytes})=>({selection_id,name,size_bytes}))};
}
async function call(action,payload){const r=await host.invoke(action,payload);if(!r.ok){const e=new Error(r.error.message);Object.assign(e,r.error);throw e;}return r.data;}
async function invoke(action,payload){
 validateAction(action,payload);
 if((action.startsWith('company.')||action==='files.pick')&&host.state!=='RUNNING')throw new BoundaryError('로컬 엔진 준비 상태를 확인하세요.',503);
 if(action==='files.pick'){const result=await dialog.showOpenDialog(window,{title:'참고 자료 선택',properties:['openFile','multiSelections'],filters:[{name:'UTF-8 참고 자료',extensions:['md','markdown','txt','rst','json','jsonl','yaml','yml','csv','tsv','py','sql','sh','toml','ini','cfg','log']}]});return result.canceled?{files:[]}:ticket(result.filePaths);}
 if(action.startsWith('auth.')||action.startsWith('company.')){
  if(company)return company.invoke(action,payload);
  if(action==='auth.session'||action==='auth.clear')return {authenticated:false,state:'LOCAL_OS_PROFILE'};
  throw new BoundaryError('인증된 Company 연결이 없습니다. 개발 Fixture 연결만 지원합니다.',403);
 }
 if(action.startsWith('operation.')){if(host.state!=='RUNNING')throw new BoundaryError('로컬 엔진 준비 상태를 확인하세요.',503);return action==='operation.load'?operations.load():action==='operation.save'?operations.save(payload.attempt):operations.clear();}
 if(action==='app.diagnostics')return host.diagnostics();
 if(action==='app.retry'){await host.retry();return host.snapshot();}
 if(action==='app.status'&&host.state!=='RUNNING')return {version:app.getVersion(),mode:'WINDOWS_LOCAL_DEVELOPMENT',engine:host.snapshot(),capabilities:{company:false,execution:false,local_knowledge:false},workspace:{name:'로컬 작업 공간'},account:{status:'LOCAL_OS_PROFILE'},development_fixture:false};
 if(host.state!=='RUNNING')throw new BoundaryError('AI Supervisor 준비 상태를 확인해 주세요.',503);
 if(action==='knowledge.import'){
  if(new Set(payload.selection_ids).size!==payload.selection_ids.length||payload.selection_ids.some(id=>!selections.has(id)))throw new BoundaryError('유효한 파일 선택을 다시 확인해 주세요.');
  const sources=[],errors=[];
  for(const id of payload.selection_ids){const s=selections.get(id);
   try{
    if(Date.now()-s.created>10*60*1000)throw new BoundaryError('파일을 다시 선택해 주세요.');
    const current=await fs.lstat(s.path);if(current.size!==s.size||current.mtimeMs!==s.mtime||current.dev!==s.dev||current.ino!==s.ino)throw new BoundaryError('선택한 파일이 변경되었습니다. 다시 선택해 주세요.',409);
    const result=await call(action,{path:s.path,consent:true,expected_hash:s.digest});sources.push(...result.sources);selections.delete(id);
   }catch(error){errors.push({selection_id:id,name:s.name,code:error.code||'IMPORT_FAILED',message:error.code?error.message:'파일을 가져오지 못했습니다.'});}
  }
  return {sources,errors,partial:sources.length>0&&errors.length>0};
 }
 if(action==='knowledge.export'){
  const result=await call('knowledge.read',{source_id:payload.source_id});
  const selected=await dialog.showSaveDialog(window,{title:'Raw 출처 기록 내보내기',defaultPath:'source-'+result.source.source_id+'.json',filters:[{name:'출처 기록 JSON',extensions:['json']}]});
  if(selected.canceled||!selected.filePath)return {saved:false};
  await fs.writeFile(selected.filePath,JSON.stringify({format:'ai-supervisor-local-source-receipt-v1',workspace_id:(await call('app.status',{})).workspace.id,...result.source,integrity:result.integrity,company_evidence:false},null,2),{encoding:'utf8',flag:'wx'});
  return {saved:true};
 }
 const data=await call(action,payload);
 if(action==='app.status'){data.version=app.getVersion();data.capabilities.operation_recovery=true;data.engine={...data.engine,...host.snapshot()};}
 if(action==='app.status'&&company){data.development_fixture=true;data.mode='ISOLATED_DEVELOPMENT_FIXTURE';data.capabilities.company=true;data.capabilities.test_fixture=true;}
 return data;
}
app.on('second-instance',()=>{if(window){if(window.isMinimized())window.restore();window.focus();}});
app.whenReady().then(async()=>{
 app.setAppUserModelId('local.ai-supervisor.desktop');
 session.defaultSession.setPermissionRequestHandler((_wc,_permission,callback)=>callback(false));
 protocol.handle('supervisor',async request=>{
  try{const file=assetPath(request.url,__dirname);const response=await net.fetch(pathToFileURL(file).href);const headers=new Headers(response.headers);
   headers.set('Content-Security-Policy',"default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data:; connect-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'");
   return new Response(response.body,{status:response.status,headers});
  }catch{return new Response('Not found',{status:404});}
 });
 window=new BrowserWindow({width:1440,height:1000,minWidth:1024,minHeight:680,backgroundColor:'#F6F7F8',title:'AI Supervisor — 로컬 개발',webPreferences:{preload:path.join(__dirname,'preload.cjs'),contextIsolation:true,sandbox:true,nodeIntegration:false,webSecurity:true,spellcheck:false}});
 window.setMenuBarVisibility(false);window.webContents.setWindowOpenHandler(()=>({action:'deny'}));window.webContents.on('will-navigate',event=>event.preventDefault());
 ipcMain.handle('supervisor:drop',async(event,payload)=>{
  try{
   if(!trustedSender(event,window.webContents)||!payload||Object.keys(payload).join()!=='paths'||!Array.isArray(payload.paths)||!payload.paths.length||payload.paths.length>20||payload.paths.some(p=>typeof p!=='string'||!path.isAbsolute(p)))throw new BoundaryError();
   return {ok:true,data:await ticket(payload.paths)};
  }catch{return {ok:false,error:{code:'UNSAFE_FILE',message:'선택한 파일을 확인해 주세요.',status:400,retryable:false}};}
 });
 ipcMain.handle('supervisor:invoke',async(event,action,payload={})=>{
  try{if(!trustedSender(event,window.webContents))throw new BoundaryError('요청 출처가 허용되지 않습니다.',403);
   return {ok:true,data:await invoke(action,payload)};
  }catch(error){return {ok:false,error:{code:error.code||'LOCAL_OPERATION_FAILED',message:error.code?error.message:'로컬 작업을 완료하지 못했습니다. 상태를 확인해 주세요.',status:error.status||503,retryable:false}};}
 });
 const resources=app.isPackaged?path.join(process.resourcesPath,'engine'):path.join(__dirname,'resources','engine');
 host=new RuntimeHost({createEngine:()=>new EngineClient({python:path.join(resources,'python','python.exe'),backend:path.join(resources,'backend'),stateDir}),record:event=>{
  if(window&&!window.isDestroyed())window.webContents.send('supervisor:runtime',host.snapshot());
  diagnosticWrite=diagnosticWrite.then(async()=>{const folder=path.join(app.getPath('userData'),'diagnostics');await fs.mkdir(folder,{recursive:true});const file=path.join(folder,'runtime.jsonl');const info=await fs.stat(file).catch(()=>null);if(info?.size>1024*1024)await fs.writeFile(file,'');await fs.appendFile(file,JSON.stringify(event)+'\n');}).catch(()=>{});return diagnosticWrite;
 }});
 const starting=host.start().catch(()=>{});
 await window.loadURL('supervisor://app/index.html');
 await starting;
});
let quitting=false;app.on('window-all-closed',()=>app.quit());app.on('before-quit',event=>{if(quitting)return;event.preventDefault();quitting=true;selections.clear();Promise.resolve(host?.stop()).catch(()=>{}).finally(async()=>{await diagnosticWrite;app.exit();});});
