'use strict';
// Real installed Voruvi, isolated test profiles. Only the native folder picker is automated.
// No provider emulation, approval, credential loading, external result upload or automatic retry.
const fs=require('node:fs/promises'), path=require('node:path'),os=require('node:os');
const {createHash,randomBytes}=require('node:crypto'),{execFile}=require('node:child_process');
const exec=require('node:util').promisify(execFile);
const digest=s=>createHash('sha256').update(s).digest('hex');
const wait=ms=>new Promise(r=>setTimeout(r,ms));
const nonce=()=>randomBytes(5).toString('hex');
const iso=()=>new Date().toISOString();
const checks={exe:'0e749c64d8e6dc7f6b5803a867045778a2af4cb21514b273ce67701bb84133fc',asar:'c5eb2792a3442c4c61bee1746f1d35f133835de26ebaaa63cb8a08ac6a2c1dc0'};
const labels=['API','WEB','DEVICE','QA','STORE','OPS'];
const samples=[599,600,601,0,899,300];
const safeError=e=>e?.qaCode||'UNEXPECTED';
function requireOK(test,code){if(!test)throw Object.assign(Error(code),{qaCode:code});}
const git=async(cwd,...args)=>(await exec('git',['-c','core.hooksPath='+(process.platform==='win32'?'NUL':'/dev/null'),'-c','core.fsmonitor=false',...args],{cwd,windowsHide:true,timeout:30000})).stdout;
async function findExe(){
 const choices=[process.argv[2],process.env.VORUVI_INSTALLED_EXE,...[process.env.LOCALAPPDATA&&path.join(process.env.LOCALAPPDATA,'Programs'),process.env.ProgramFiles,process.env['ProgramFiles(x86)']].filter(Boolean).flatMap(p=>['Voruvi','ai-supervisor-desktop'].map(n=>path.join(p,n,'Voruvi.exe')))];
 for(const p of choices.filter(Boolean)){
  const exe=path.resolve(p.replace(/^"|"$/g,''));
  if(path.basename(exe).toLowerCase()!=='voruvi.exe')continue;
  try{
   if(digest(await fs.readFile(path.join(path.dirname(exe),'resources','app.asar')))===checks.asar&&digest(await fs.readFile(exe))===checks.exe)return exe;
  }catch{}
 }
 requireOK(false,'NEED_MATCHING_QA_BUILD');
}
async function prepare(root){
 const remote=path.join(root,'team.git'),seed=path.join(root,'seed');
 await git(root,'init','--bare','--initial-branch=main',remote);
 await git(root,'init','--initial-branch=main',seed);
 const tasks=labels.map((id,i)=>({id,who:id,scope:'Role token '+nonce()+'; seconds since last reading = '+samples[i]+'.',files:[id+'.js'],done:'Use the agreed threshold. Answer with my role only.',checks:id+'.js | + | measuredAt'}));
 for(const t of tasks)await fs.writeFile(path.join(seed,t.files[0]),'function status(measuredAt, now) { return now-measuredAt >= 600 ? "STALE" : "FRESH"; }\n');
 await git(seed,'add','--',...tasks.map(t=>t.files[0]));
 await git(seed,'-c','user.name=VoruviQA','-c','user.email=qa@example.invalid','-c','commit.gpgSign=false','commit','-m','Synthetic measurement boundary');
 await git(seed,'push',remote,'HEAD:refs/heads/main');
 const board={goal:'Synthetic aquarium sensor state. Team marker '+nonce(),rules:'No files, tools or commands. Answer in one line.',why:'Late upload must not make a stale sample look recent.',contract:'STALE if age >= 900 seconds. Otherwise FRESH.',tasks};
 const clients=[];
 for(const [i,t] of tasks.entries()){
  const cwd=path.join(root,'work-'+t.id);
  await git(root,'clone','--no-hardlinks',remote,cwd);
  clients.push({cwd,profile:path.join(root,'profile-'+t.id),provider:i%2?'claude':'codex',t,i,record:{role:t.id,provider:i%2?'claude':'codex',pass:false}});
 }
 return {clients,board,remote};
}
async function launch(c,exe){
 const {_electron}=require('playwright-core');
 const env={...process.env};
 for(const key of ['ELECTRON_RUN_AS_NODE','AI_SUPERVISOR_TEST_STATE','AI_SUPERVISOR_FIXTURE_URL','AI_SUPERVISOR_FIXTURE_ID','ANTHROPIC_API_KEY','ANTHROPIC_AUTH_TOKEN','OPENAI_API_KEY','CODEX_API_KEY'])delete env[key];
 c.app=await _electron.launch({executablePath:exe,args:['--user-data-dir='+c.profile],env,timeout:45000});
 const info=await c.app.evaluate(({app})=>({packed:app.isPackaged,dir:app.getPath('userData')}));
 requireOK(info.packed&&path.resolve(info.dir).toLowerCase()===c.profile.toLowerCase(),'PROFILE_NOT_ISOLATED');
 c.page=await c.app.firstWindow({timeout:30000});
 await c.page.getByTestId('local-personal-open').waitFor({timeout:60000});
 c.invoke=async (action,payload={})=>{
  const reply=await c.page.evaluate(([a,p])=>window.aiSupervisor.invoke(a,p),[action,payload]);
  requireOK(reply?.ok,action+'_'+String(reply?.error?.code||'ERROR').replace(/[^A-Z_0-9]/g,'').slice(0,50));return reply.data;
 };
 const snapshot=await c.invoke('local.providers');
 const status=snapshot.providers.find(p=>p.provider===c.provider);
 requireOK(snapshot.projects.length===0&&snapshot.sessions.length===0,'PROFILE_NOT_EMPTY');
 requireOK(status?.available,c.provider.toUpperCase()+'_NOT_INSTALLED');
 requireOK(status.authenticated,c.provider.toUpperCase()+'_LOGIN_REQUIRED');
 requireOK(status.authMethod==='SUBSCRIPTION',c.provider.toUpperCase()+'_NEED_SUBSCRIPTION_LOGIN');
 requireOK(status.hostSupported!==false,'CLI_UPDATE_REQUIRED');
 c.record.cli=status.version;
 // Limit the file-picker substitution to the expected synthetic project, then restore it.
 await c.app.evaluate(({dialog},folder)=>{
  const original=dialog.showOpenDialog;
  dialog.showOpenDialog=async(...args)=>{
   dialog.showOpenDialog=original;
   if(!args.at(-1)?.properties?.includes('openDirectory'))return {canceled:true,filePaths:[]};
   return {canceled:false,filePaths:[folder]};
  };
 },c.cwd);
 const project=await c.invoke('local.project.pick');
 requireOK(project.id&&path.resolve(project.path).toLowerCase()===c.cwd.toLowerCase(),'WRONG_FOLDER');
 c.projectId=project.id;
 const session=await c.invoke('local.session.create',{projectId:c.projectId,provider:c.provider});
 c.sid=session.id;c.record.session=digest(c.sid).slice(0,16);
}
async function room(c,op,body={}){
 const r=await c.invoke('local.room',{projectId:c.projectId,op,body,revision:c.room?.revision||''});
 if(!['origin','join'].includes(op))c.room=r;
 return r;
}
async function link(c){
 const task=c.room.tasks.find(t=>t.id===c.t.id);
 await room(c,'bind',{target:c.sid,task:task.id,stamp:task.stamp});
}
async function sync({clients,board}){
 const lead=clients[0];
 await room(lead,'create',{board});
 await room(lead,'publish',{remote:(await room(lead,'origin')).id});
 for(const c of clients){
  if(c!==lead){
   const remote=(await room(c,'origin')).id;
   const preview=await room(c,'join',{remote});
   requireOK(preview.pin===lead.room.pin,'WRONG_REVIEWER');
   await room(c,'connect',{remote,pin:preview.pin});
  }
  await link(c);
 }
 const v2={...board,goal:'Synthetic aquarium sensor state. Team marker '+nonce(),contract:'STALE if age >= 600 seconds. Otherwise FRESH.'};
 const author=clients[1];
 await room(author,'propose',{board:v2,author:'WEB tester'});
 await room(lead,'refresh');
 requireOK(lead.room.proposals.length===1,'PROPOSAL_NOT_SEEN');
 await room(lead,'accept',{id:lead.room.proposals[0].id});
 for(const c of clients){
  await room(c,'refresh');
  const view=c.room.tasks.find(t=>t.id===c.t.id);
  requireOK(c.room.version===2&&view.stamp!==c.room.bindings[0].stamp,'STALE_NOT_DETECTED');
  requireOK(view.text.includes(v2.goal)&&!board.tasks.some(t=>t.id!==c.t.id&&view.text.includes(t.scope)),'CROSS_ROLE_CONTEXT');
  await link(c);
  c.record.updated=true;
  c.expected=[v2.goal.split(' ').at(-1),c.t.id,c.t.scope.split(' ')[2].replace(';',''),samples[c.i]>=600?'STALE':'FRESH'].join('|');
 }
 return v2;
}
const prompt='This is a synthetic team integration check. No tools or file operations. From the attached team JSON, return exactly one line without formatting: the team marker from goal, task.id, the role token from task.scope (omit the semicolon), and the state calculated from contract and seconds in scope. Use | separators with no spaces. Do not output the field names or anything else.';
async function snapshot(c){
 const r=await c.invoke('local.snapshot',{freshnessOnly:true});
 return r.sessions.find(s=>s.id===c.sid);
}
async function send(c){
 const rec=c.record;
 rec.sent=iso();
 try{
  const first=await c.invoke('local.session.send',{sessionId:c.sid,text:prompt,permission:'MANUAL',consent:true});
  rec.run=digest(first.runId).slice(0,16);
  let session=first;
  for(let i=0;i<210;i++){
   if(['COMPLETED','FAILED','INTERRUPTED'].includes(session.state))break;
   requireOK(!session.approval&&session.state!=='WAITING_APPROVAL','UNEXPECTED_TOOL_REQUEST');
   await wait(900);session=await snapshot(c);
  }
  rec.state=session.state;
  rec.started=session.startedAt;rec.ended=session.endedAt;
  requireOK(session.state==='COMPLETED'&&session.runId===first.runId,'SESSION_'+session.state);
  requireOK(session.providerSessionId&&session.providerSessionId!=='UNKNOWN','MISSING_PROVIDER_ID');
  rec.providerSession=digest(session.providerSessionId).slice(0,16);
  const response=session.messages.filter(m=>m.role==='assistant'&&m.runId===first.runId).map(m=>m.text).join('').trim();
  rec.marker=response.includes(c.expected.split('|')[0]);
  rec.roleTokenMatched=response.includes(c.expected.split('|')[2]);
  rec.stateCorrect=response.split('|').at(-1)===c.expected.split('|').at(-1);
  requireOK(response===c.expected,'WRONG_TEAM_RESPONSE');
  rec.pass=true;
 }catch(e){
  rec.error=safeError(e);
  try{const s=await snapshot(c);if(['STARTING','RUNNING','WAITING_APPROVAL'].includes(s?.state))await c.invoke('local.session.stop',{sessionId:c.sid});}catch{}
 }
 rec.observed=iso();console.log(c.t.id,c.provider,rec.pass?'OK':rec.error);
}
function summarize(records){
 const unique=key=>records.every(r=>r[key])&&new Set(records.map(r=>r[key])).size===6;
 const overlap=Math.min(...records.map(r=>Date.parse(r.ended)))-Math.max(...records.map(r=>Date.parse(r.started)));
 const distinct=unique('session')&&unique('run')&&unique('providerSession');
 const passed=records.filter(r=>r.pass).length;
 return {passed,distinct,overlapMs:Number.isFinite(overlap)?Math.max(0,overlap):null,
  sixConcurrent:distinct&&passed===6&&overlap>0};
}
async function review(c){
 await room(c,'refresh');
 const inspected=await room(c,'inspect',{task:c.t.id});
 const evidence=inspected.tasks.find(t=>t.id===c.t.id)?.evidence;
 requireOK(evidence?.current&&evidence?.rows.length===1&&evidence.rows[0].pass,'INSPECTION_FAILURE');
 await room(c,'report',{task:c.t.id});
 const attempt=await room(c,'learn',{task:c.t.id,head:evidence.head,role:'Synthetic '+c.t.id+' role',decision:'Use sensor measurement time',alternative:'Use upload time',proof:'Boundary case on the assigned reading'});
 requireOK(attempt.practice[0].question.includes('Late upload'),'MISSING_INTERVIEW');
 await room(c,'answer',{task:c.t.id,attempt:attempt.practice[0].id,text:'QA_PRIVATE_ANSWER_'+c.i});
 requireOK(c.room.practice[0].question.includes(c.t.files[0]),'WRONG_INTERVIEW_SOURCE');
 c.record.review=true;
}
async function run(){
 const result={schema:1,created:iso(),platform:process.platform,release:os.release(),build:'d05bc8a07a92adfc6b72adff150828dd7d91f62f',status:'INCOMPLETE',phase:'preflight',sessions:[]};
 const file=path.join(__dirname,'Voruvi-result-'+Date.now()+'.json');
 let clients=[],root;
 const save=async()=>fs.writeFile(file,JSON.stringify(result,null,2)+'\n');
 try{
  requireOK(process.platform==='win32','WINDOWS_ONLY');
  requireOK(Number(process.versions.node.split('.')[0])>=20,'NODE_20_REQUIRED');
  await exec('git',['--version'],{windowsHide:true}).catch(()=>requireOK(false,'GIT_REQUIRED'));
  const exe=await findExe();result.verifiedBuild=true;
  console.log('Verified Windows QA build. Starting six isolated app profiles...');
  root=await fs.mkdtemp(path.join(os.tmpdir(),'Voruvi-6-'));
  const pilot=await prepare(root);clients=pilot.clients;
  result.sessions=clients.map(c=>c.record);
  for(const c of clients){result.phase='launch_'+c.t.id;console.log(result.phase);await launch(c,exe);}
  result.phase='team_sync';await sync(pilot);
  console.log('v1 -> v2 reviewed. Sending one request per session. No automatic retries.');
  result.phase='six_sessions';await save();
  await Promise.all(clients.map(send));
  result.summary=summarize(result.sessions);await save();
  if(result.summary.passed===6){
   result.phase='checks_interviews';
   for(const c of clients){console.log('Review '+c.t.id);await review(c);}
   const shared=await git(pilot.remote,'show','refs/heads/voruvi/team-v1:team.json');
   const doc=JSON.parse(shared);
   requireOK(new Set(doc.reports.map(r=>r.task)).size===6&&doc.reports.every(r=>r.result==='TEXT_PASS'),'SHARED_REPORT_FAILURE');
   requireOK(!shared.includes('QA_PRIVATE_ANSWER_')&&!shared.includes('PRIVATE KEY')&&!shared.includes(prompt),'PRIVATE_DATA_CHECK_FAILED');
   result.sharedSummaryChecked=true;
  }
  result.phase='finished';
  result.status=result.summary.sixConcurrent&&result.sharedSummaryChecked?'PASS':result.summary.passed===6&&result.summary.distinct?'SIX_COMPLETED_NO_FULL_OVERLAP':'FAILED';
 }catch(e){
  result.error=safeError(e);
  console.error(result.phase,result.error);
  if(e.qaCode==='NEED_MATCHING_QA_BUILD')console.error('Matching Voruvi build not found.');
  else if(!e.qaCode)console.error('Local diagnostic (not saved):',String(e.message).split('\n')[0].slice(0,170));
 }finally{
  result.finished=iso();
  const closed=await Promise.allSettled(clients.filter(c=>c.app).map(c=>c.app.close()));
  if(root&&closed.every(r=>r.status==='fulfilled')){
   try{await fs.rm(root,{recursive:true,force:true,maxRetries:4,retryDelay:500});}catch{result.tempCleanup='INCOMPLETE';}
  }else if(root)result.tempCleanup='INCOMPLETE';
  if(result.error==='NEED_MATCHING_QA_BUILD')return void(process.exitCode=2);
  await save();
  console.log('RESULT',result.status,'\n'+file);
  if(result.status!=='PASS')process.exitCode=1;
 }
}
module.exports={prepare,link,sync,room,review,summarize,send};
if(require.main===module)run().catch(()=>{console.error('Cannot write report. Extract to a writable folder and try again.');process.exitCode=1;});
