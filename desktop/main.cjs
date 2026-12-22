const {app,BrowserWindow,protocol,ipcMain,dialog,net,session,clipboard,shell,Tray,Menu,nativeTheme}=require('electron');
const path=require('node:path');const fs=require('node:fs/promises');const {pathToFileURL}=require('node:url');const {randomUUID,createHash}=require('node:crypto');
const {validateAction,trustedSender,assetPath,BoundaryError}=require('./security.cjs');
const {OperationJournal}=require('./operation-journal.cjs');
const {EngineClient}=require('./engine-client.cjs');const {RuntimeHost}=require('./lifecycle.cjs');const {CompanyClient}=require('./company-client.cjs');
const {LocalRuntime}=require('./local-runtime.cjs');
protocol.registerSchemesAsPrivileged([{scheme:'supervisor',privileges:{standard:true,secure:true,supportFetchAPI:true}}]);
if(!app.requestSingleInstanceLock()){app.quit();return;}
let window,host,company,localHost,presence,localResetNeeded=false;let diagnosticWrite=Promise.resolve();const selections=new Map();let lastArtifactReport=null;
let nativeTray,nativeTrayActions;const windowTitle=()=>app.isPackaged&&!fixtureMode?'Voruvi':nativeLanguage.text('Voruvi — 로컬 개발');const nativeLanguage=new(require('./native-language.cjs').NativeLanguage)(()=>{if(window&&!window.isDestroyed())window.setTitle(windowTitle());if(nativeTray&&!nativeTray.isDestroyed())updateNativeTray();});
function updateNativeTray(){nativeTray.setToolTip(nativeLanguage.text('Voruvi — 백그라운드 실행'));nativeTray.setContextMenu(Menu.buildFromTemplate([{label:nativeLanguage.text('Voruvi 열기'),click:nativeTrayActions.show},{type:'separator'},{label:nativeLanguage.text('작업을 중단하고 종료'),click:nativeTrayActions.quit}]));}
const fixtureMode=process.argv.includes('--development-fixture');
// Activated only by the isolated launch path until the lifecycle gate is verified.
let independentExecution=process.argv.includes('--independent-execution'),executionAttachOnly=false,executionModeReady,executionLease;
const stateDir=process.env.AI_SUPERVISOR_TEST_STATE&&fixtureMode?path.resolve(process.env.AI_SUPERVISOR_TEST_STATE):path.join(app.getPath('userData'),'local-profile');
async function resolveExecutionMode(){if(!executionModeReady)executionModeReady=require('./execution-connection.cjs').executionMode(stateDir,independentExecution).then(mode=>{independentExecution=mode.independent;executionAttachOnly=mode.attachOnly;executionLease=mode.lease;}).catch(error=>{executionModeReady=null;throw error;});await executionModeReady;}
if(fixtureMode&&process.env.AI_SUPERVISOR_FIXTURE_URL)company=new CompanyClient({baseURL:process.env.AI_SUPERVISOR_FIXTURE_URL,fixtureId:process.env.AI_SUPERVISOR_FIXTURE_ID,fixtureMode});
const operations=new OperationJournal(stateDir);
const rooms=new(require('./team-room.cjs').TeamRoom)(stateDir);
const fileTools=new(require('./local-playground.cjs').PlaygroundHost)({root:path.join(stateDir,'file-work'),enabled:fixtureMode&&!!process.env.AI_SUPERVISOR_TEST_STATE&&process.env.VORUVI_PLAYGROUND_LOCAL==='1'});
async function ticket(paths){
 for(const [id,s] of selections)if(Date.now()-s.created>10*60*1000)selections.delete(id);
 if(selections.size+paths.length>100)throw new BoundaryError('파일 선택 한도에 도달했습니다. 앱을 다시 열어 주세요.',409);
 const pending=[];for(const filename of paths){const p=path.resolve(filename);const s=await fs.lstat(p);if(!s.isFile()||s.isSymbolicLink()||s.nlink!==1||s.size<=0||s.size>4*1024*1024)throw new BoundaryError('최대 4 MB 일반 텍스트 파일만 선택할 수 있습니다.');
  const handle=await fs.open(p,'r');let bytes;try{const opened=await handle.stat();if(opened.dev!==s.dev||opened.ino!==s.ino||opened.size!==s.size||opened.mtimeMs!==s.mtimeMs)throw new BoundaryError('선택한 파일이 변경되었습니다.',409);bytes=Buffer.alloc(s.size+1);const read=await handle.read(bytes,0,bytes.length,0);if(read.bytesRead!==s.size)throw new BoundaryError('선택한 파일이 변경되었습니다.',409);bytes=bytes.subarray(0,read.bytesRead);const after=await handle.stat();if(after.mtimeMs!==s.mtimeMs||after.size!==s.size)throw new BoundaryError('선택한 파일이 변경되었습니다.',409);}finally{await handle.close();}
  pending.push({digest:createHash('sha256').update(bytes).digest('hex'),dev:s.dev,ino:s.ino,selection_id:randomUUID(),path:p,name:path.basename(p),size_bytes:s.size,mtime:s.mtimeMs,created:Date.now()});}
 for(const s of pending)selections.set(s.selection_id,{path:s.path,name:s.name,size:s.size_bytes,mtime:s.mtime,created:s.created,digest:s.digest,dev:s.dev,ino:s.ino});
 return {files:pending.map(({selection_id,name,size_bytes})=>({selection_id,name,size_bytes}))};
}
async function call(action,payload){require('./execution-dispatch.cjs').guardUIStore(action,independentExecution);const r=await host.invoke(action,payload);if(!r.ok){const e=new Error(r.error.message);Object.assign(e,r.error);throw e;}return r.data;}
function localSnapshot(value){return {...value,executionHost:independentExecution?{mode:'INDEPENDENT',pid:localHost?.client?.hostPid||null,instance:localHost?.client?.instance||null}:{mode:'EMBEDDED',pid:process.pid}};}
async function invoke(action,payload){
 validateAction(action,payload);
 if(action.startsWith('personal.')){
  if(company||host?.state!=='RUNNING')throw new BoundaryError('로컬 엔진 준비 상태를 확인하세요.',503);
  const workspace=(op,body)=>call('personal.workspace',{op,body});
  if(action==='personal.list')return workspace('list',{});
  if(action==='personal.change')return workspace(payload.op,payload.body);
  if(action==='personal.brief')return workspace('brief',payload);
  if(action==='personal.attach'){
   const chosen=await dialog.showOpenDialog(window,{properties:['openFile'],filters:[{name:nativeLanguage.text('문서 및 데이터'),extensions:['docx','xlsx','pptx','pdf','png','csv','tsv','json','txt','md']}]});
   if(chosen.canceled||chosen.filePaths.length!==1)return {canceled:true};
   return workspace('attach',{...payload,path:chosen.filePaths[0]});
  }
  if(action==='personal.export'){
   const data=await workspace('list',{}), work=data.works.find(w=>w.id===payload.workId);
   if(!work)throw new BoundaryError('업무 기록을 확인하세요.',409);
   const chosen=await dialog.showSaveDialog(window,{defaultPath:'voruvi-work-record.json',filters:[{name:'JSON',extensions:['json']}]});
   if(chosen.canceled||!chosen.filePath)return {saved:false};
   await fs.writeFile(chosen.filePath,JSON.stringify({schema:'voruvi-personal-work-v1',scope:'HISTORICAL_SNAPSHOTS_NOT_CURRENT_FILE_VERIFICATION',work},null,2),{encoding:'utf8',flag:'wx'});return {saved:true};
  }
 }
 if(action==='artifact.pick'){
  if(company||host?.state!=='RUNNING')throw new BoundaryError('로컬 엔진 준비 상태를 확인하세요.',503);
  const chosen=await dialog.showOpenDialog(window,{properties:['openFile'],filters:[{name:nativeLanguage.text('문서 및 데이터'),extensions:['docx','xlsx','pptx','pdf','png','csv','tsv','json','txt','md']}]});
  if(chosen.canceled||chosen.filePaths.length!==1)return {canceled:true};
  lastArtifactReport=null;
  const report=await call('artifact.inspect',{path:chosen.filePaths[0]});lastArtifactReport=report;return report;
 }
 if(action==='artifact.export'){
  const report=lastArtifactReport;
  if(!report||payload.sha256!==report.sha256||payload.inspectedAt!==report.inspectedAt)throw new BoundaryError('현재 검사 결과를 다시 확인하세요.',409);
  const chosen=await dialog.showSaveDialog(window,{title:nativeLanguage.text('새 결과 파일 저장 · 기존 파일 보존'),defaultPath:'voruvi-file-check.json',filters:[{name:'JSON',extensions:['json']}]});
  if(chosen.canceled||!chosen.filePath)return {saved:false};
  if(lastArtifactReport!==report)throw new BoundaryError('현재 검사 결과를 다시 확인하세요.',409);
  await fs.writeFile(chosen.filePath,JSON.stringify({schema:'voruvi-file-check-v1',scope:'SELECTED_FILE_SNAPSHOT_ONLY',report},null,2),{encoding:'utf8',flag:'wx'});return {saved:true};
 }
 if(action==='app.language')return nativeLanguage.set(payload.language);
 if(action==='app.preferences.save'&&presence)return presence.save(payload,value=>call(action,value));
 if(action.startsWith('playground.')){
  if(action==='playground.status')return fileTools.snapshot();
  fileTools.guard();
  if(action==='playground.pick'){const selected=await dialog.showOpenDialog(window,{title:nativeLanguage.text("로컬에서 처리할 파일 선택 · 외부 전송 없음"),properties:['openFile','multiSelections'],filters:[{name:nativeLanguage.text("파일 도구 지원 형식"),extensions:['pdf','png','txt','md','csv','tsv']}]});return selected.canceled?{files:[]}:fileTools.pick(selected.filePaths);}
  if(action==='playground.run')return fileTools.run(payload);
  if(action==='playground.save'){await fileTools.load();const job=fileTools.jobs.find(j=>j.id===payload.id&&j.status==='SUCCEEDED');if(!job)throw new BoundaryError('저장할 결과를 다시 선택해 주세요.');const selected=await dialog.showSaveDialog(window,{title:nativeLanguage.text("새 결과 파일 저장 · 기존 파일 보존"),defaultPath:'voruvi-result.'+job.extension,filters:[{name:job.extension.toUpperCase(),extensions:[job.extension]}]});return fileTools.save(job.id,selected);}
 }
 if(action.startsWith('local.')){
  await resolveExecutionMode();
  if(company||(!independentExecution&&host.state!=='RUNNING'))throw new BoundaryError('로컬 엔진 준비 상태를 확인하세요.',503);
  if(action==='local.storage.inspect')return require('./recovery-storage.cjs').inspectRecovery(stateDir);
  if(action==='local.clipboard.write'){clipboard.writeText(payload.text);return {copied:true};}
  if(action==='local.link.open'){await shell.openExternal(new URL(payload.url).href);return {opened:true};}
  if(localResetNeeded&&!independentExecution){const previous=localHost;await previous?.shutdown();if(localHost===previous){localHost=null;localResetNeeded=false;}}
  if(!localHost){const resources=app.isPackaged?path.join(process.resourcesPath,'engine'):path.join(__dirname,'resources','engine');const runtime=independentExecution?new(require('./execution-connection.cjs').ExecutionConnection)({stateDir,attachOnly:executionAttachOnly,allowIdleUpgrade:true,python:path.join(resources,'python','python.exe'),backend:path.join(resources,'backend'),build:await require('./execution-connection.cjs').buildIdentity({resources})}):new LocalRuntime({store:call,stateDir,developmentMembership:fixtureMode&&!!process.env.AI_SUPERVISOR_TEST_STATE&&process.argv.includes('--plus-development-fixture')});localHost=runtime;runtime.on('changed',snapshot=>{if(localHost===runtime&&window&&!window.isDestroyed())window.webContents.send('supervisor:local',localSnapshot(snapshot));});}
  await localHost.init();
  if(action==='local.companion.preview')return require('./companion-projection.cjs').projectCompanion(localHost.view(),payload);
  if(action==='local.reusable.save')return localHost.saveReusable(payload);
  if(action==='local.reusable.use')return localHost.useReusable(payload);
  if(action==='local.reusable.prepare')return localHost.prepareReusable(payload);
  if(action==='local.schedule.pickInputs'){const p=localHost.project(payload.projectId),selected=await dialog.showOpenDialog(window,{title:nativeLanguage.text('반복할 CSV 선택'),defaultPath:p.path,properties:['openFile','multiSelections'],filters:[{name:'CSV',extensions:['csv']}]});return selected.canceled?{canceled:true}:localHost.schedules.selectInputs(payload,selected.filePaths);}
  if(action==='local.schedule.prepare')return localHost.schedules.prepare(payload);
  if(action==='local.schedule.create')return localHost.schedules.create(payload);
  if(action==='local.schedule.pause')return localHost.schedules.pause(payload);
  if(action==='local.schedule.resume')return localHost.schedules.resume(payload);
  if(action==='local.schedule.archive')return localHost.schedules.archive(payload);
  if(action==='local.schedule.unarchive')return localHost.schedules.unarchive(payload);
  if(action==='local.review.prepare')return localHost.prepareReview(payload);
  if(action==='local.outcome.report')return independentExecution?localHost.request(action,payload):require('./local-outcomes.cjs').report(localHost.data,payload.planId);
  if(action==='local.support.export'){
   const support=require('./local-support.cjs'),data=support.report(localHost.view(),{version:app.getVersion(),platform:process.platform,arch:process.arch});
   const selected=await dialog.showSaveDialog(window,{title:nativeLanguage.text("문제 신고 요약을 새 파일로 저장 · 기존 파일 보존"),defaultPath:support.filename(),filters:[{name:'JSON',extensions:['json']}]});
   return support.save(data,selected);
  }
  if(action==='local.outcome.export'||action==='local.records.export'){
   const full=action==='local.records.export';
   const data=full?{format:'voruvi-local-records-v1',exportedAt:new Date().toISOString(),value:independentExecution?await localHost.records():structuredClone(localHost.data)}:{format:'voruvi-outcome-v1',report:independentExecution?await localHost.request('local.outcome.report',{planId:payload.planId}):require('./local-outcomes.cjs').report(localHost.data,payload.planId)};
   const selected=await dialog.showSaveDialog(window,{title:nativeLanguage.text(full?'전체 로컬 기록 내보내기 · 프롬프트와 대화 포함':'작업 성과 요약 내보내기 · 코드와 대화 제외'),defaultPath:full?'voruvi-local-records.json':'voruvi-outcome.json',filters:[{name:'JSON',extensions:['json']}]});
   if(selected.canceled||!selected.filePath)return {saved:false};
   await fs.writeFile(selected.filePath,JSON.stringify(data,null,2),{encoding:'utf8',flag:'wx'});return {saved:true};
  }
  if(action==='local.brain.obsidian'){await localHost.init();const project=localHost.project(payload.projectId);const installed=!!app.getApplicationNameForProtocol('obsidian://open');const vaultPath=path.join(stateDir,'obsidian-knowledge',createHash('sha256').update(String(project.id)).digest('hex').slice(0,24));let connected=false;try{const config=JSON.parse(await fs.readFile(path.join(app.getPath('appData'),'obsidian','obsidian.json'),'utf8'));connected=Object.values(config.vaults||{}).some(v=>typeof v.path==='string'&&path.resolve(v.path).toLowerCase()===vaultPath.toLowerCase());}catch{}if(!payload.open||!installed)return {installed,connected};const snapshot=await localHost.composition.brain.action('list',{projectId:project.id});const result=await require('./local-obsidian.cjs').exportVault(stateDir,project,snapshot.items||[]);if(!connected){clipboard.writeText(result.path);await shell.openExternal('obsidian://open');return {installed:true,opened:false,path:result.path};}await shell.openExternal(result.uri);return {installed:true,opened:true,count:result.count};}
  if(action.startsWith('local.brain.'))return localHost.composition.brain.action(action.slice(12),payload);
  if(action==='local.verify.configure')return localHost.composition.verifier.configure(payload);
  if(action==='local.verify.run')return localHost.composition.verifier.run(payload);
  if(action==='local.verify.stop')return localHost.composition.verifier.stop(payload);
  if(action==='local.plan.catalog')return localHost.composition.catalog();
  if(action==='local.workflow.inspect')return localHost.composition.inspect(payload.projectId);
  if(action==='local.workflow.configure')return localHost.configureWorkflow(payload);
  if(action==='local.batch.prepare')return localHost.batches.prepare(payload);
  if(action==='local.batch.start')return localHost.batches.start(payload);
  if(action==='local.batch.stop')return localHost.batches.stop(payload);
  if(action==='local.batch.resume')return localHost.batches.resume(payload);
  if(action==='local.room')return rooms.action(localHost,payload);
  if(action==='local.workflow.start')return rooms.dispatch(localHost,payload,true,value=>{validateAction(action,value);return localHost.composition.start(value);});
  if(action==='local.plan.preview')return localHost.composition.preview(payload);
  if(action==='local.plan.save')return localHost.composition.save(payload);
  if(action==='local.plan.approve')return localHost.composition.approve(payload);
  if(action==='local.plan.stop')return localHost.composition.stop(payload);
  if(action==='local.plan.retry')return localHost.composition.retry(payload);
  if(action==='local.snapshot')return localSnapshot(await localHost.snapshot(false,{freshnessOnly:payload?.freshnessOnly===true}));
  if(action==='local.providers')return localSnapshot(await localHost.snapshot(true));
  if(action==='local.project.select')return localHost.selectProject(payload.projectId);
  if(action==='local.project.pick'){const chosen=await dialog.showOpenDialog(window,{title:nativeLanguage.text("프로젝트 폴더 선택"),properties:['openDirectory']});if(chosen.canceled)return {canceled:true};return localHost.addProject(chosen.filePaths[0]);}
  if(action==='local.session.create')return localHost.createSession(payload);
  if(action==='local.session.send')return rooms.dispatch(localHost,payload,false,value=>{validateAction(action,value);return localHost.send(value);});
  if(action==='local.session.stop')return localHost.stop(payload.sessionId);
  if(action==='local.session.approve')return localHost.approve(payload);
  if(action==='local.verify.commands')return localHost.composition.verifier.runCommands(payload);
  if(action==='local.editor.open')return localHost.editor.open(payload);
  if(action==='local.editor.save')return localHost.editor.save(payload);
  if(action==='local.git')return localHost.gitView(payload.projectId,payload.cwd,payload.file,payload.includeHistory);
  if(action==='local.worktree.create')return localHost.createWorktree(payload.projectId);
  if(action==='local.worktree.remove')return localHost.removeWorktree(payload);
 }
 if((action.startsWith('company.')||action==='files.pick')&&host.state!=='RUNNING')throw new BoundaryError('로컬 엔진 준비 상태를 확인하세요.',503);
 if(action==='files.pick'){const result=await dialog.showOpenDialog(window,{title:nativeLanguage.text("참고 자료 선택"),properties:['openFile','multiSelections'],filters:[{name:nativeLanguage.text("UTF-8 참고 자료"),extensions:['md','markdown','txt','rst','json','jsonl','yaml','yml','csv','tsv','py','sql','sh','toml','ini','cfg','log']}]});return result.canceled?{files:[]}:ticket(result.filePaths);}
 if(action.startsWith('auth.')||action.startsWith('company.')){
  if(company)return company.invoke(action,payload);
  if(action==='auth.session'||action==='auth.clear')return {authenticated:false,state:'LOCAL_OS_PROFILE'};
  throw new BoundaryError('인증된 Company 연결이 없습니다. 개발 Fixture 연결만 지원합니다.',403);
 }
 if(action.startsWith('operation.')){if(host.state!=='RUNNING')throw new BoundaryError('로컬 엔진 준비 상태를 확인하세요.',503);return action==='operation.load'?operations.load():action==='operation.save'?operations.save(payload.attempt):operations.clear();}
 if(action==='app.diagnostics')return host.diagnostics();
 if(action==='app.retry'){await host.retry();return host.snapshot();}
 if(action==='app.status'&&host.state!=='RUNNING')return {version:app.getVersion(),mode:'WINDOWS_LOCAL_DEVELOPMENT',engine:host.snapshot(),capabilities:{company:false,execution:false,local_knowledge:false},workspace:{name:'로컬 작업 공간'},account:{status:'LOCAL_OS_PROFILE'},development_fixture:false};
 if(host.state!=='RUNNING')throw new BoundaryError('Voruvi 준비 상태를 확인해 주세요.',503);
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
  const selected=await dialog.showSaveDialog(window,{title:nativeLanguage.text("Raw 출처 기록 내보내기"),defaultPath:'source-'+result.source.source_id+'.json',filters:[{name:nativeLanguage.text("출처 기록 JSON"),extensions:['json']}]});
  if(selected.canceled||!selected.filePath)return {saved:false};
  await fs.writeFile(selected.filePath,JSON.stringify({format:'ai-supervisor-local-source-receipt-v1',workspace_id:(await call('app.status',{})).workspace.id,...result.source,integrity:result.integrity,company_evidence:false},null,2),{encoding:'utf8',flag:'wx'});
  return {saved:true};
 }
 const data=await call(action,payload);
 if(action==='app.preferences'&&presence){try{presence.restore(data);}catch{presence.failInitialization();data.background_on_close=false;}}
 if(action==='app.status'){data.version=app.getVersion();data.capabilities.playground_local=fileTools.enabled;data.capabilities.operation_recovery=true;data.capabilities.local_trusted=!company;data.engine={...data.engine,...host.snapshot()};}
 if(action==='app.status'&&company){data.development_fixture=true;data.mode='ISOLATED_DEVELOPMENT_FIXTURE';data.capabilities.company=true;data.capabilities.test_fixture=true;}
 return data;
}
app.on('second-instance',()=>presence?.show());app.on('activate',()=>presence?.show());
app.whenReady().then(async()=>{
 app.setAppUserModelId('local.ai-supervisor.desktop');
 session.defaultSession.setPermissionRequestHandler((_wc,_permission,callback)=>callback(false));
 protocol.handle('supervisor',async request=>{
  try{const file=assetPath(request.url,__dirname);const response=await net.fetch(pathToFileURL(file).href);const headers=new Headers(response.headers);
   headers.set('Content-Security-Policy',"default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data:; connect-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'");
   return new Response(response.body,{status:response.status,headers});
  }catch{return new Response('Not found',{status:404});}
 });
 window=new BrowserWindow({width:1440,height:1000,minWidth:1024,minHeight:680,backgroundColor:nativeTheme.shouldUseDarkColors?'#141414':'#F8F8F8',icon:path.join(__dirname,'renderer','assets','brand','app-icon-windows.ico'),title:windowTitle(),webPreferences:{preload:path.join(__dirname,'preload.cjs'),contextIsolation:true,sandbox:true,nodeIntegration:false,webSecurity:true,spellcheck:false}});
 require('./windows-branding.cjs').apply(window,{platform:process.platform,isPackaged:app.isPackaged,iconPath:path.join(__dirname,'renderer','assets','brand','app-icon-windows.ico'),argv:[process.execPath,...process.argv.slice(1)]});
 presence=new(require('./background-window.cjs').BackgroundWindow)({window,isQuitting:()=>quitting,quit:()=>app.quit(),createTray:actions=>{
  const tray=new Tray(path.join(__dirname,'renderer','assets','brand','app-icon-windows.ico'));try{nativeTray=tray;nativeTrayActions=actions;updateNativeTray();tray.on('double-click',actions.show);return tray;}catch(error){tray.destroy();throw error;}
 }});
 window.on('close',event=>presence.close(event));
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
  }catch(error){const fileDenied=action==='files.pick'&&['EPERM','EACCES'].includes(error.code);return {ok:false,error:{code:error.code||'LOCAL_OPERATION_FAILED',message:fileDenied?`선택한 파일을 읽을 권한이 없어요 (${error.code}). 파일 권한을 확인한 뒤 다시 선택해 주세요.`:error.code?error.message:'로컬 작업을 완료하지 못했습니다. 상태를 확인해 주세요.',status:fileDenied?400:error.status||503,retryable:false}};}
 });
 const resources=app.isPackaged?path.join(process.resourcesPath,'engine'):path.join(__dirname,'resources','engine');
 host=new RuntimeHost({createEngine:()=>{const client=new EngineClient({python:path.join(resources,'python','python.exe'),backend:path.join(resources,'backend'),stateDir});client.on('state',snapshot=>{if(snapshot.state==='FAILED'&&localHost&&!independentExecution){localResetNeeded=true;localHost.shutdown().catch(()=>{});}});return client;},record:event=>{
  if(window&&!window.isDestroyed())window.webContents.send('supervisor:runtime',host.snapshot());
  diagnosticWrite=diagnosticWrite.then(async()=>{const folder=path.join(app.getPath('userData'),'diagnostics');await fs.mkdir(folder,{recursive:true});const file=path.join(folder,'runtime.jsonl');const info=await fs.stat(file).catch(()=>null);if(info?.size>1024*1024)await fs.writeFile(file,'');await fs.appendFile(file,JSON.stringify(event)+'\n');}).catch(()=>{});return diagnosticWrite;
 }});
 const starting=host.start().catch(()=>{});
 await window.loadURL('supervisor://app/index.html');
 await starting;
 if(host.state==='RUNNING'){try{presence.restore(await call('app.preferences',{}));}catch{presence.failInitialization();}}else presence.failInitialization();
});
let quitting=false;app.on('window-all-closed',()=>app.quit());app.on('before-quit',event=>{event.preventDefault();if(quitting)return;quitting=true;selections.clear();(async()=>{try{await fileTools.close();await localHost?.shutdown();await host?.stop();await executionLease?.close();await diagnosticWrite;presence?.dispose();app.exit();}catch(error){quitting=false;presence?.show();await dialog.showMessageBox({type:'error',title:nativeLanguage.text("실행 종료 확인 필요"),message:nativeLanguage.text('AI 프로세스 종료를 확인하지 못했습니다. 앱을 열어 두고 실행 상태를 확인해 주세요.'),detail:String(error.message).slice(0,1000)});}})();});
