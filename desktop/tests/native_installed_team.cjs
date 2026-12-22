'use strict';
// Real installed Voruvi, isolated test profiles. Only the native folder picker is automated.
// No provider emulation, approval, credential loading, external result upload or automatic retry.
const fs=require('node:fs/promises'), path=require('node:path'),os=require('node:os');
const {createHash,randomBytes}=require('node:crypto'),{execFile}=require('node:child_process');
const exec=require('node:util').promisify(execFile);
const digest=s=>createHash('sha256').update(s).digest('hex');

const nonce=()=>randomBytes(5).toString('hex');
const iso=()=>new Date().toISOString();

const labels=['API','WEB','DEVICE','QA','STORE','OPS'];
const samples=[599,600,601,0,899,300];
const safeError=e=>e?.qaCode||'UNEXPECTED';
function requireOK(test,code){if(!test)throw Object.assign(Error(code),{qaCode:code});}
const git=async(cwd,...args)=>(await exec('git',['-c','core.hooksPath='+(process.platform==='win32'?'NUL':'/dev/null'),'-c','core.fsmonitor=false',...args],{cwd,windowsHide:true,timeout:30000})).stdout;
async function prepare(root){
 const remote=path.join(root,'team.git'),seed=path.join(root,'seed');
 await git(root,'init','--bare','--initial-branch=main',remote);
 await git(root,'init','--initial-branch=main',seed);
 const tasks=labels.map((id,i)=>({id,who:id,requirement:'R1',api:'A1',scope:'Role token '+nonce()+'; seconds since last reading = '+samples[i]+'.',files:[id+'.js'],done:'Use the agreed threshold. Answer with my role only.',checks:id+'.js | + | measuredAt'}));
 for(const t of tasks)await fs.writeFile(path.join(seed,t.files[0]),'function status(measuredAt, now) { return now-measuredAt >= 600 ? "STALE" : "FRESH"; }\n');
 await git(seed,'add','--',...tasks.map(t=>t.files[0]));
 await git(seed,'-c','user.name=VoruviQA','-c','user.email=qa@example.invalid','-c','commit.gpgSign=false','commit','-m','Synthetic measurement boundary');
 await git(seed,'push',remote,'HEAD:refs/heads/main');
 const board={requirements:[{id:'R1',description:'Classify by measurement age.',acceptance:'Use the approved threshold.'}],
  apis:[{id:'A1',method:'GET',path:'/sensor/status',request:'age in seconds',response:'200 STALE or FRESH'}],goal:'Synthetic aquarium sensor state. Team marker '+nonce(),rules:'No files, tools or commands. Answer in one line.',why:'Late upload must not make a stale sample look recent.',contract:'STALE if age >= 900 seconds. Otherwise FRESH.',tasks};
 const clients=[];
 for(const [i,t] of tasks.entries()){

  const cwd=path.join(root,'work-'+t.id);
  await git(root,'clone','--no-hardlinks',remote,cwd);
  clients.push({cwd,profile:path.join(root,'profile-'+t.id),provider:i%2?'claude':'codex',t,i,record:{role:t.id,provider:i%2?'claude':'codex',liveRequest:false}});
 }
 board.tasks=clients.map(c=>c.t);return {clients,board,remote};
}
async function launch(c,exe){
 const {_electron}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
 const env={...process.env};
 for(const key of ['ELECTRON_RUN_AS_NODE','AI_SUPERVISOR_TEST_STATE','AI_SUPERVISOR_FIXTURE_URL','AI_SUPERVISOR_FIXTURE_ID','ANTHROPIC_API_KEY','ANTHROPIC_AUTH_TOKEN','OPENAI_API_KEY','CODEX_API_KEY'])delete env[key];
 c.app=await _electron.launch({executablePath:exe,args:['--user-data-dir='+c.profile],env,timeout:45000});
 const info=await c.app.evaluate(({app})=>({packed:app.isPackaged,dir:app.getPath('userData')}));
 requireOK(info.packed&&path.resolve(info.dir).toLowerCase()===c.profile.toLowerCase(),'PROFILE_NOT_ISOLATED');
 c.page=await c.app.firstWindow({timeout:30000});
 await c.page.getByTestId('local-personal-open').waitFor({timeout:60000});
 c.invoke=async (action,payload={})=>{
  requireOK(['local.providers','local.project.pick','local.session.create','local.room'].includes(action),'UNEXPECTED_IPC');
  const reply=await c.page.evaluate(([a,p])=>window.aiSupervisor.invoke(a,p),[action,payload]);
  requireOK(reply?.ok,action+'_'+String(reply?.error?.code||'ERROR').replace(/[^A-Z_0-9]/g,'').slice(0,50));return reply.data;
 };
 const snapshot=await c.invoke('local.providers');
 requireOK(snapshot.projects.length===0&&snapshot.sessions.length===0,'PROFILE_NOT_EMPTY');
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
 requireOK(project.id&&project.path,'PROJECT_NOT_SELECTED');
 const [actual,expected]=await Promise.all([fs.realpath(project.path),fs.realpath(c.cwd)]);
 requireOK(actual.toLowerCase()===expected.toLowerCase(),'WRONG_FOLDER');
 c.projectId=project.id;
 const session=await c.invoke('local.session.create',{projectId:c.projectId,provider:c.provider});
 c.sid=session.id;c.record.session=digest(c.sid).slice(0,16);
}
async function room(c,op,body={}){
 const r=await c.invoke('local.room',{projectId:c.projectId,op,body,revision:c.room?.revision||''});
 if(!['origin','join','preview'].includes(op))c.room=r;
 return r;
}
async function link(c){
 const task=c.room.tasks.find(t=>t.id===c.t.id);
 await room(c,'bind',{target:c.sid,task:task.id,stamp:task.stamp});
}
async function sync({clients,board}){
 const lead=clients[0];
 await room(lead,'workspace',{name:'Synthetic Aquarium',lead:lead.t.id});
 await room(lead,'publish',{remote:(await room(lead,'origin')).id});
 await room(lead,'invite',{names:clients.slice(1).map(c=>c.t.id).join('\n')});
 for(const c of clients.slice(1)){
   const remote=(await room(c,'origin')).id;
   const code=lead.room.workspace.people.find(p=>p.name===c.t.id).code;
   const preview=await room(c,'preview',{remote,code});
   requireOK(preview.display===c.t.id&&preview.lead===lead.t.id,'WRONG_INVITATION');
   await room(c,'redeem',{remote,code});
   requireOK(!c.room.workspace.people.some(p=>p.code),'INVITE_EXPOSURE');
   c.record.invited=true;
 }
 await room(lead,'refresh');
 requireOK(lead.room.workspace.people.filter(p=>p.joined).length===clients.length,'ROSTER_MISMATCH');
 await room(lead,'save',{board:{...board,tasks:[]}});
 await room(lead,'save',{board});
 for(const c of clients){await room(c,'refresh');await link(c);}
 const v2={...board,requirements:[...board.requirements,{id:'R2',description:'Classify the exact edge.',acceptance:'At 600 seconds classify as STALE.'}],apis:[...board.apis,{id:'A2',method:'GET',path:'/sensor/health',request:'none',response:'200'}],goal:'Synthetic aquarium sensor state. Team marker '+nonce(),contract:'STALE if age >= 600 seconds. Otherwise FRESH.'};
 const author=clients[1];await room(author,'refresh');
 await room(author,'propose',{board:v2,author:'WEB tester'});
 await room(lead,'refresh');
 requireOK(lead.room.proposals.length===1,'PROPOSAL_NOT_SEEN');
 await room(lead,'accept',{id:lead.room.proposals[0].id});
 for(const c of clients){
  await room(c,'refresh');
  const view=c.room.tasks.find(t=>t.id===c.t.id);
  requireOK(c.room.version===4&&view.stamp!==c.room.bindings[0].stamp,'STALE_NOT_DETECTED');
  requireOK(view.text.includes(v2.goal)&&view.text.includes('/sensor/health')&&view.text.includes('exact edge')&&!board.tasks.some(t=>t.id!==c.t.id&&view.text.includes(t.scope)),'CROSS_ROLE_CONTEXT');
  await link(c);
  c.record.updated=true;
  c.expected=[v2.goal.split(' ').at(-1),c.t.id,c.t.scope.split(' ')[2].replace(';',''),samples[c.i]>=600?'STALE':'FRESH'].join('|');
 }
 await room(lead,'refresh');
 for(const c of clients){
  const p=lead.room.workspace.people.find(p=>p.name===c.t.id);
  requireOK(p.links.some(l=>l.task===c.t.id&&l.provider===c.provider&&l.stamp===c.room.bindings[0].stamp),'ROSTER_LINK_MISMATCH');
 }
 return v2;
}
async function review(c){
 await room(c,'refresh');
 const inspected=await room(c,'inspect',{task:c.t.id});
 const evidence=inspected.tasks.find(t=>t.id===c.t.id)?.evidence;
 requireOK(evidence?.current&&evidence?.rows.length===1&&evidence.rows[0].pass,'INSPECTION_FAILURE');
 await room(c,'contribute',{task:c.t.id,work:'Checked synthetic measurement time at boundary.'});
 const attempt=await room(c,'learn',{task:c.t.id,head:evidence.head,role:'Synthetic '+c.t.id+' role',decision:'Use sensor measurement time',alternative:'Use upload time',proof:'Boundary case on the assigned reading'});
 requireOK(attempt.practice[0].question.includes('Late upload'),'MISSING_INTERVIEW');
 await room(c,'answer',{task:c.t.id,attempt:attempt.practice[0].id,text:'QA_PRIVATE_ANSWER_'+c.i});
 requireOK(c.room.practice[0].question.includes(c.t.files[0]),'WRONG_INTERVIEW_SOURCE');
 c.record.review=true;
}
async function run(){
 const result={schema:1,created:iso(),status:'INCOMPLETE',phase:'preflight',sessions:[]};
 const file=path.join(process.env.VORUVI_INSTALL_QA_DIR,'installed-team-results.json');
 let clients=[],root;
 const save=async()=>fs.writeFile(file,JSON.stringify(result,null,2)+'\n');
 try{
  requireOK(process.platform==='win32','WINDOWS_ONLY');
  requireOK(Number(process.versions.node.split('.')[0])>=20,'NODE_20_REQUIRED');
  await exec('git',['--version'],{windowsHide:true}).catch(()=>requireOK(false,'GIT_REQUIRED'));
  const exe=process.env.VORUVI_INSTALLED_EXE;
  requireOK(path.isAbsolute(exe),'INSTALLED_EXE_REQUIRED');
  // Windows may expose TEMP with an 8.3 alias. Compare canonical paths, as addProject does.
  root=await fs.realpath(await fs.mkdtemp(path.join(await fs.realpath(os.tmpdir()),'Voruvi-6-')));
  const pilot=await prepare(root);clients=pilot.clients;
  result.sessions=clients.map(c=>c.record);
  for(const c of clients){result.phase='launch_'+c.t.id;console.log(result.phase);await launch(c,exe);}
  result.phase='team_sync';await sync(pilot);
  result.profiles=clients.length;result.invitesChecked=true;result.rosterChecked=true;result.specUpdateChecked=true;
  console.log('팀원 참여와 명세 변경, 세션 재연결을 확인했습니다.');
  result.phase='checks_interviews';
   for(const c of clients){console.log('Review '+c.t.id);await review(c);}
   const shared=await git(pilot.remote,'show','refs/heads/voruvi/team-v1:team.json');
   const doc=JSON.parse(shared);
   requireOK(new Set(doc.reports.map(r=>r.task)).size===clients.length&&doc.reports.every(r=>r.result==='TEXT_PASS'&&r.task===r.who&&r.requirement==='R1'&&r.api==='A1'),'SHARED_REPORT_FAILURE');
   requireOK(!shared.includes('VOR1-')&&!shared.includes('QA_PRIVATE_ANSWER_')&&!shared.includes('PRIVATE KEY'),'PRIVATE_DATA_CHECK_FAILED');
   result.sharedSummaryChecked=true;result.interviews=clients.filter(c=>c.record.review).length;
   requireOK(result.interviews===6,'INCOMPLETE_INTERVIEWS');
   result.phase='finished';result.status='PASS_WORKSPACE_ONLY';
   console.log('PASS installed 6 profiles, 5 invitations, API/requirement update, 6 contributions and private interviews. No model requests.');
 }catch(e){
  result.error=safeError(e);
  console.log(result.phase,result.error);
  if(e.qaCode==='NEED_MATCHING_QA_BUILD')console.error('Matching Voruvi build not found.');
  else if(!e.qaCode)console.error('Local diagnostic (not saved):',String(e.message).split('\n')[0].slice(0,170));
 }finally{
  result.finished=iso();
  const closed=await Promise.allSettled(clients.filter(c=>c.app).map(c=>c.app.close()));
  if(root&&closed.every(r=>r.status==='fulfilled')){
   try{await fs.rm(root,{recursive:true,force:true,maxRetries:4,retryDelay:500});}catch{result.tempCleanup='INCOMPLETE';}
  }else if(root)result.tempCleanup='INCOMPLETE';

  await save();
  console.log('RESULT',result.status,'\n'+file);
  if(!result.status.startsWith('PASS'))process.exitCode=1;
 }
}

if(require.main===module)run().catch(()=>{console.error('Cannot write report. Extract to a writable folder and try again.');process.exitCode=1;});
