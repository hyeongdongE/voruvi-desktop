const finalReport=require('./renderer/local-final-report.js');
const {EventEmitter}=require('node:events'),{createHash,randomUUID}=require('node:crypto'),{fork,execFile}=require('node:child_process'),{promisify}=require('node:util'),fs=require('node:fs/promises'),path=require('node:path');
const usage=require('./local-usage.cjs');
const outcomes=require('./local-outcomes.cjs'),membership=require('./local-membership.cjs'),workflowMemory=require('./local-workflow-memory.cjs');
const previews=require('./local-approval.cjs');
const permissions=require('./local-permissions.cjs');
const conversations=require('./renderer/local-conversations.js');
const modes=require('./local-modes.cjs');
const diagnostics=require('./local-diagnostics.cjs');
const {detectProviders,safeError,terminateTree}=require('./local-providers.cjs');const {LocalComposition}=require('./local-composition.cjs');const exec=promisify(execFile),now=()=>new Date().toISOString(),activeStates=new Set(['STARTING','RUNNING','WAITING_APPROVAL','INTERRUPTING']);
const alive=pid=>{if(!Number.isSafeInteger(pid)||pid<1)return false;try{process.kill(pid,0);return true;}catch{return false;}};
const key=p=>process.platform==='win32'?path.resolve(p).toLowerCase():path.resolve(p);
function listedWorktrees(raw){
 const trees=[];
 let current;
 for(const field of raw.split('\0')){
  if(!field){current=null;continue;}
  if(field.startsWith('worktree ')){current={path:path.resolve(field.slice(9)),branch:null,prunable:false};trees.push(current);}
  else if(current&&field.startsWith('branch '))current.branch=field.slice(7).replace(/^refs\/heads\//,'');
  else if(current&&(field==='prunable'||field.startsWith('prunable ')))current.prunable=true;
 }
 return trees;
}
const matchesWorktree=(listed,record)=>!listed.prunable&&!!record.branch&&listed.branch===record.branch;
const fail=message=>Object.assign(new Error(message),{code:'LOCAL_TRUSTED_ERROR',status:409});
async function prepareWorktree(folder){
 // Python 3.13's private profile inherits OWNER RIGHTS, which follows the file
 // creator. Sandbox-created files need the desktop user's concrete SID too.
 // Only touch this new, empty worktree; never the profile or existing files.
 await fs.mkdir(folder);
 if(process.platform!=='win32')return;
 const script="$ErrorActionPreference='Stop'; $dir=[IO.DirectoryInfo]::new($env:AI_SUPERVISOR_NEW_WORKTREE); $acl=$dir.GetAccessControl(); $sid=[Security.Principal.WindowsIdentity]::GetCurrent().User; $inherit=[Security.AccessControl.InheritanceFlags]::ContainerInherit -bor [Security.AccessControl.InheritanceFlags]::ObjectInherit; $rule=[Security.AccessControl.FileSystemAccessRule]::new($sid,[Security.AccessControl.FileSystemRights]::Modify,$inherit,[Security.AccessControl.PropagationFlags]::None,[Security.AccessControl.AccessControlType]::Allow); $acl.AddAccessRule($rule); $dir.SetAccessControl($acl)";
 await exec(path.join(process.env.SystemRoot||'C:/Windows','System32/WindowsPowerShell/v1.0/powershell.exe'),['-NoProfile','-NonInteractive','-Command',script],{windowsHide:true,timeout:15000,maxBuffer:65536,env:{...process.env,AI_SUPERVISOR_NEW_WORKTREE:folder}});
}
class LocalRuntime extends EventEmitter{
 constructor({store,stateDir,createWorker,providers=detectProviders,maxConcurrent=4,usageEvidence='PROVIDER_REPORTED',developmentMembership=false,prFollowupsEnabled=false}){super();this.store=store;this.stateDir=stateDir;this.providerReader=providers;this.createWorker=createWorker||(()=>fork(path.join(__dirname,'local-provider-worker.cjs'),[],{execPath:process.execPath,env:{...process.env,ELECTRON_RUN_AS_NODE:'1'},windowsHide:true,stdio:['ignore','ignore','pipe','ipc']}));this.developmentMembership=developmentMembership===true;this.maxConcurrent=maxConcurrent;this.usageEvidence=usageEvidence;this.stopTimeoutMs=7000;this.terminateWorker=terminateTree;this.active=new Map();this.removing=new Set();this.workspaceEdits=new Set();this.editor=new (require('./local-editor.cjs').LocalEditor)(this);this.events=Promise.resolve();this.writes=Promise.resolve();this.closed=false;this.composition=new LocalComposition(this);this.batches=new (require('./local-batches.cjs').LocalBatches)(this);this.followups=new (require('./local-pr-followups.cjs').LocalPRFollowups)(this,prFollowupsEnabled);this.schedules=new (require('./local-schedules.cjs').LocalSchedules)(this);}
 async init(){if(this.initializing)return this.initializing;this.initializing=(async()=>{const saved=await this.store('local.state.read');this.revision=saved.revision;this.data=saved.value;if(Array.isArray(this.data.reusableRequests))this.data.reusableRequests=workflowMemory.restore(this.data.reusableRequests);for(const s of this.data.sessions){if(activeStates.has(s.state)){s.previousProcessAlive=alive(s.workerPid);s.state=s.providerSessionId?'RECOVERABLE':'INTERRUPTED';s.error=s.previousProcessAlive?'이전 실행 프로세스가 아직 생존해요. 재연결하지 않으며 종료 확인 전에는 다시 실행하지 않아요.':'앱 연결이 종료됐습니다. 이전 프로세스에 재연결하지 않습니다. 직접 이어가기를 선택하세요.';s.endedAt=now();usage.finishUsage(s);}outcomes.closeApprovals(s,s.endedAt||now());s.approval=null;s.approvals=[];if(s.permission){s.permission.ended=true;s.permission.endedAt=s.endedAt||now();usage.finishUsage(s);}}this.reconcileRecovered();this.composition.restore();this.batches.restore();this.followups.restore();this.schedules.restore();this.durable=structuredClone(this.data);await this.reconcileWorktrees();await this.persist();this.scheduleMembership();this.schedules.arm();return this;})();return this.initializing;}
 persist(){const snapshot=structuredClone(this.data);const next=this.writes.then(async()=>{const result=await this.store('local.state.write',{revision:this.revision,value:snapshot});this.revision=result.revision;this.durable=structuredClone(snapshot);}).catch(error=>{this.storageError=safeError(error.message);this.closed=true;this.composition.verifier.abort();if(this.durable)this.data=structuredClone(this.durable);for(const run of this.active.values())try{run.worker?.send({type:'stop'});}catch{}this.broadcast();throw error;});this.writes=next;return next;}
 broadcast(){this.emit('changed',this.view());}
 view(){const value=structuredClone(this.data);for(const p of value.plans||[]){if(Object.hasOwn(p,'executionLimits'))p.executionBudget=require('./local-execution-limits.cjs').state(this.data,p);delete p.finalReportSources;if(p.reporting)p.finalReportSources=finalReport.sourceState(p);delete p.completionCheckApproval;if(p.workflow?.completionCheckBinding&&this.composition.verifier.approved(p))p.completionCheckApproval=finalReport.completionCheckStamp(p);}if(this.storageError)for(const s of value.sessions)if(activeStates.has(s.state)){s.state=this.active.has(s.id)?'INTERRUPTING':s.providerSessionId?'RECOVERABLE':'INTERRUPTED';s.error='기록 저장 실패로 실행 중단을 요청했습니다. 앱을 다시 열어 기록과 상태를 확인하세요.';}return {...value,batches:this.batches.view(),followups:this.followups.view(),schedules:this.schedules.view(),membership:membership.view(value.membership,{development:this.developmentMembership}),outcomes:Object.fromEntries((value.plans||[]).map(p=>[p.id,outcomes.report(value,p.id)])),usage:usage.summarize(value.sessions),providers:this.providers||[],maxConcurrent:this.maxConcurrent,storageError:this.storageError||null,mode:'LOCAL_TRUSTED',editorState:this.editorStopPending?'STOP_CONFIRMATION_PENDING':this.workspaceEdits.size?'SAVING':'IDLE',sourceFreshness:this.composition.verifier.freshness||null};}
 scheduleMembership(){clearTimeout(this.membershipTimer);const expiry=membership.view(this.data.membership,{development:this.developmentMembership}).expiresAt;if(!expiry||this.closed)return;const delay=membership.expiryDelay(expiry);if(delay>0){this.membershipTimer=setTimeout(()=>{this.broadcast();this.scheduleMembership();},delay);this.membershipTimer.unref?.();}}
 reconcileRecovered(){let changed=false;for(const s of this.data?.sessions||[]){if(!s.previousProcessAlive||this.active.has(s.id)||!['RECOVERABLE','INTERRUPTED','FAILED'].includes(s.state)||alive(s.workerPid))continue;s.previousProcessAlive=false;s.workerPid=null;s.recoveryCheckedAt=now();changed=true;}return changed;}
 async refreshRecovered(){if(this.reconcileRecovered())await this.persist();}
 async snapshot(refresh=false,{freshnessOnly=false}={}){await this.init();await this.refreshRecovered();if(!freshnessOnly&&(!this.providers||refresh)){if(!this.providerSnapshotFlight)this.providerSnapshotFlight=Promise.resolve().then(()=>this.providerReader()).then(value=>{this.providers=value;}).finally(()=>{this.providerSnapshotFlight=null;});await this.providerSnapshotFlight;}await this.composition.verifier.refresh();return this.view();}
 async idle(){await this.events;await this.writes;}
 project(id){const p=this.data.projects.find(x=>x.id===id);if(!p)throw fail('프로젝트를 다시 선택하세요.');return p;}
 session(id){const s=this.data.sessions.find(x=>x.id===id);if(!s)throw fail('세션을 다시 선택하세요.');return s;}
 async setDevelopmentMembership({enabled}){if(typeof enabled!=='boolean')throw fail('개발용 테스트 선택을 확인하세요.');await this.init();const record=membership.developmentGrant(enabled,{development:this.developmentMembership});return this.composition.serial(async()=>{this.data.membership=record;await this.persist();this.scheduleMembership();this.broadcast();return membership.view(record,{development:this.developmentMembership});});}
 async saveReusable({planId,name}){await this.init();return this.composition.serial(async()=>{const p=this.composition.plan(planId);if(!outcomes.report(this.data,p.id).execution.verifiedSuccess)throw fail('검증된 완료 기록에서만 반복 요청을 저장하세요.');const list=this.data.reusableRequests||[];if(list.length>=50)throw fail('반복 요청 보관 한도에 도달했어요. 기존 기록은 보존돼요.');if(typeof name!=='string'||!name.trim()||name.length>100)throw fail('반복 요청의 이름을 확인하세요.');const item={id:'workflow_'+randomUUID(),projectId:p.projectId,name:name.trim(),text:p.goal,executionMode:p.executionMode||'AUTO',sourcePlanId:p.id,memoryReference:workflowMemory.capture(p),experimental:true,createdAt:now()};this.data.reusableRequests=[...list,item];await this.persist();this.broadcast();return structuredClone(item);});}
 async prepareReview(payload){return require('./local-review.cjs').prepare(this,payload);}
 async prepareReusable(payload){return require('./local-repeat.cjs').prepare(this,payload);}
 async useReusable({workflowId,projectId}){await this.init();this.project(projectId);const item=this.data.reusableRequests?.find(w=>w.id===workflowId&&w.projectId===projectId);if(!item)throw fail('현재 프로젝트의 반복 요청을 선택하세요.');const inspection=await this.composition.inspect(projectId),project=this.project(projectId);let g;try{g=this.composition.workflowGrant(projectId,item.memoryReference?.provider||project.workflow?.provider);}catch{}const memoryReference=workflowMemory.compare(item.memoryReference,{versions:inspection.versions,grantId:g?.id||null,provider:g?.provider||null,testArgv:g?.testArgv||[]});return {projectId,name:item.name,text:item.text,executionMode:item.executionMode,sourceWorkflowId:item.id,memoryReference};}
 async addProject(folder){await this.init();const real=await fs.realpath(folder);if(!(await fs.stat(real)).isDirectory())throw fail('프로젝트 폴더를 선택하세요.');let project=this.data.projects.find(p=>key(p.path)===key(real));if(!project)project={id:'project_'+randomUUID(),name:path.basename(real),path:real,lastSeen:now()};project.lastSeen=now();this.data.projects=this.data.projects.filter(p=>p.id!==project.id).concat(project);await this.persist();this.broadcast();return project;}
 async selectProject(id){await this.init();const project=this.project(id);project.lastSeen=now();this.data.projects=this.data.projects.filter(p=>p!==project).concat(project);await this.persist();this.broadcast();return project;}
 configureWorkflow(payload){return this.composition.serial(async()=>{await this.init();if(this.closed||this.storageError)throw fail('저장소 상태를 확인하세요.');const p=this.project(payload.projectId);
  const activePlans=this.composition.list().filter(v=>v.projectId===p.id&&v.workflow&&(['RUNNING','STOPPING'].includes(v.state)||v.tasks.some(t=>t.sessionId&&this.active.has(t.sessionId))||Object.values(v.checks?.tasks||{}).some(r=>r.phase!=='IDLE')));
  if(payload.revoke===true){
   const provider=payload.provider;
   if(provider!==undefined&&!['codex','claude'].includes(provider))throw fail('실행 허용을 철회할 AI를 확인하세요.');
   const selected=provider&&(p.workflow?.provider===provider?p.workflow:p.workflowByProvider?.[provider]);
   if(!p.workflow||provider&&!selected)return structuredClone(p);
   const revokedAt=now();
   if(!provider||p.workflow.provider===provider)p.workflow={...p.workflow,revokedAt};
   for(const id of provider?[provider]:['codex','claude'])if(p.workflowByProvider?.[id])p.workflowByProvider[id]={...p.workflowByProvider[id],revokedAt};
   for(const plan of activePlans.filter(plan=>!provider||plan.preferred===provider)){await this.composition.verifier.stopPlan(plan);for(const t of plan.tasks)if(t.sessionId&&this.active.has(t.sessionId))await this.stop(t.sessionId);if(['RUNNING','STOPPING'].includes(plan.state)){plan.state='STOPPED';plan.error='프로젝트 실행 허용을 철회해 작업을 중단했어요.';}}
   await this.persist();this.broadcast();return structuredClone(p);
  }
  if(activePlans.length)throw fail('진행 중인 작업을 중단하거나 완료한 뒤 실행 범위를 변경하세요.');
  const {provider,permission,consent,maxInitialRequests=3,maxRework=1,testArgv=[],protectedPaths=[]}=payload;
  if(consent!==true)throw fail('프로젝트 자료 전송·실행 범위를 명시적으로 허용해 주세요.');
  if(!['MANUAL','PROJECT_AUTO'].includes(permission))throw fail('전체 허용(FULL_ACCESS)은 프로젝트 설정에 저장하지 않아요. 이번 작업에서만 선택하세요.');
  if(!['codex','claude'].includes(provider)||!Number.isSafeInteger(maxInitialRequests)||maxInitialRequests<1||maxInitialRequests>12||![0,1].includes(maxRework)||!Array.isArray(testArgv)||!Array.isArray(protectedPaths))throw fail('Provider·호출 한도·검사 설정을 확인하세요.');
  const root=await fs.realpath(p.path);if(key(root)!==key(p.path))throw fail('프로젝트 경로가 바뀌었어요. 다시 연결하세요.');
  const contract=await this.store('verification.contract',{value:{criteria:[{id:'setup',taskId:'setup',label:'프로젝트 검사',kind:testArgv.length?'command':'manual',required:true,...(testArgv.length?{argv:testArgv,protectedPaths}: {})}],policy:{enabled:true,maxRework},budget:{codex:0,claude:0}},taskIds:['setup'],planVersion:1,version:1});
  const previous=p.workflow;
  p.workflow={version:1,id:randomUUID(),provider,permission,root,consent:true,maxInitialRequests,maxRework,testArgv:contract.criteria[0].argv||[],protectedPaths:contract.criteria[0].protectedPaths||[],workspacePolicy:'PROJECT_AND_MANAGED_WORKTREES',at:now()};
  if(previous&&['codex','claude'].includes(previous.provider)){
   p.workflowByProvider={...p.workflowByProvider,[previous.provider]:previous,[provider]:p.workflow};
  }
  await this.persist();this.broadcast();return structuredClone(p);
 });}
 handoffWorkspace(projectId,provider,handoff){
  const current=conversations.handoffSource(this.data,projectId,handoff,this.composition.verifier.freshness);
  if(!current||current.stamp!==handoff.stamp||current.provider===provider)throw fail('인계할 작업이 바뀌었어요. 최신 대화에서 다시 확인해 주세요.');
  const workspace=key(current.cwd);
  if(this.closed||this.upgradeQuiescing||this.storageError||this.composition.starting.has(projectId)||this.removing.has(workspace)||this.workspaceEdits.has(workspace)||this.composition.verifier.busyWorkspace(current.cwd)||this.data.sessions.some(s=>typeof s.cwd==='string'&&key(s.cwd)===workspace&&(s.previousProcessAlive||this.active.has(s.id))))throw fail('현재 작업이 끝난 뒤 인계할 수 있어요.');
  return current.cwd;
 }
 createSession(payload){return payload.handoff?this.composition.serial(()=>this.createLocalSession(payload)):this.createLocalSession(payload);}
 async createLocalSession({projectId,provider,worktreePath,assignment,reviewAssignment,handoff}){await this.init();if(!['codex','claude'].includes(provider))throw fail('Provider를 선택하세요.');const project=this.project(projectId);let cwd=project.path;
  if(handoff){
   if(worktreePath||assignment||reviewAssignment)throw fail('인계할 작업 공간은 원래 대화에서 결정돼요.');
   worktreePath=this.handoffWorkspace(projectId,provider,handoff);
   if(handoff.planId)await this.composition.verifier.refresh();
  }
  if(worktreePath&&key(worktreePath)!==key(project.path)){const trees=await this.worktreeList(projectId);const tree=trees.find(t=>key(t.path)===key(worktreePath));if(!tree)throw fail('등록된 Worktree를 선택하세요.');cwd=tree.path;}
  if(handoff){
   if(key(await fs.realpath(project.path))!==key(project.path)||key(await fs.realpath(cwd))!==key(cwd)||key(this.handoffWorkspace(projectId,provider,handoff))!==key(cwd))throw fail('작업 공간이 바뀌었어요. 최신 대화에서 다시 확인해 주세요.');
  }
  const s={id:'local_'+randomUUID(),projectId,provider,cwd,providerSessionId:null,state:'CREATED',createdAt:now(),updatedAt:now(),startedAt:null,endedAt:null,runId:null,messages:[],logs:[],approvals:[],approval:null,error:null};if(handoff)s.handoff=handoff.sessionId?{sessionId:handoff.sessionId}:{planId:handoff.planId};if(assignment){const p=this.composition.plan(assignment.planId),t=p.tasks.find(t=>t.id===assignment.taskId);if(p.projectId!==projectId||p.state!=='RUNNING'||!t||t.provider!==provider||t.sessionId||key(p.bindings[t.workspace])!==key(cwd))throw fail('현재 계획의 팀원 연결을 확인하세요.');this.composition.permissionFor(p);t.sessionId=s.id;Object.assign(s,{planId:p.id,planTaskId:t.id,planVersion:p.version,planTaskLabel:t.role,planGoal:p.goal.slice(0,500)});}if(reviewAssignment){const p=this.composition.plan(reviewAssignment.planId),t=p.tasks.find(t=>t.id===reviewAssignment.taskId),c=p.checks,record=c?.tasks?.[t?.id],call=c?.calls?.find(call=>call.id===reviewAssignment.callId),criterion=c?.contract?.criteria.find(c=>c.id===reviewAssignment.criterionId&&c.taskId===t?.id&&c.kind==='review'&&c.provider===provider);if(assignment||p.projectId!==projectId||!t||!record||!call||call.sessionId||call.taskId!==t.id||call.kind!=='review'||call.provider!==provider||call.status!=='RESERVED'||!criterion||!this.composition.verifier.approved(p)||c.stopped||!c.approval.additionalConsent||key(this.session(t.sessionId).cwd)!==key(cwd))throw fail('독립 검토의 기존 실행 연결을 확인하세요.');Object.assign(s,{planId:p.id,planTaskId:t.id,planVersion:p.version,planTaskLabel:'Independent Reviewer',reviewCallId:call.id,reviewCriterionId:criterion.id});call.sessionId=s.id;call.criterionId=criterion.id;record.reviewSessionId=s.id;record.lastReviewSessionId=s.id;record.reviewCriterionId=criterion.id;record.phase='REVIEWING';}this.data.sessions.push(s);await this.persist();this.broadcast();return s;
 }
 async send({sessionId,text,consent,verificationLease,verificationRepairPermit,diagnosticContext,permission='MANUAL',permissionConfirmed=false,executionMode,permissionScope}){await this.init();if(this.closed||this.upgradeQuiescing||this.storageError)throw fail('앱 또는 저장소 상태를 확인하세요.');if(consent!==true)throw fail('로컬 실행 범위와 외부 전송을 먼저 확인하세요.');if(typeof text!=='string'||!text.trim()||text.length>100000)throw fail('요청을 100,000자 이내로 입력하세요.');
  const s=this.session(sessionId);this.followups.requirePlanEnabled(this.data.plans?.find(p=>p.id===s.planId));if(this.workspaceEdits.has(key(s.cwd)))throw fail('파일 저장이 끝난 뒤 작업을 시작해 주세요.');if(s.planTaskLabel==='Independent Reviewer'){const p=this.composition.plan(s.planId),record=p.checks?.tasks?.[s.planTaskId],call=p.checks?.calls?.find(c=>c.id===s.reviewCallId&&c.sessionId===s.id&&c.taskId===s.planTaskId&&c.kind==='review'&&c.provider===s.provider);if(verificationLease!==this.composition.verifier.dispatchLease||!call||call.status!=='RESERVED'||record?.reviewSessionId!==s.id||p.checks.stopped||!this.composition.verifier.approved(p))throw fail('독립 검토 기록은 읽기 전용이에요. 추가 요청은 원래 대화에서 보내 주세요.');}let presentationOrigin=null,teamEnabled=false;if(permissionScope){const p=this.composition.plan(s.planId),approved=this.composition.permissionFor(p);if(JSON.stringify(approved.permissionScope)!==JSON.stringify(permissionScope)||approved.permission!==permission)throw fail('계획 권한 연결이 바뀌었어요.');const assignment=p.tasks?.find(t=>t.id===s.planTaskId&&t.sessionId===s.id);if(assignment&&p.projectId===s.projectId&&typeof p.goal==='string'){presentationOrigin={kind:'HOST_TASK',request:p.goal,planId:p.id,taskId:assignment.id,version:p.version};teamEnabled=p.tasks.length>1;}}const grant=permissions.request(s.provider,permission,s.cwd,permissionConfirmed),mode=modes.mode(executionMode??s.executionMode??'AUTO'),outgoing=modes.prompt(text,mode);if(this.composition.verifier.busyWorkspace(s.cwd,verificationLease))throw fail('같은 작업 공간에서 검사가 진행 중입니다. 검증 종료를 기다려 주세요.');if((this.removing.has(key(s.cwd))||this.workspaceEdits.has(key(s.cwd))))throw fail('Worktree 정리 중입니다.');if(s.previousProcessAlive&&alive(s.workerPid))throw fail('이전 실행 프로세스의 종료를 먼저 확인하세요.');s.previousProcessAlive=false;if(this.active.has(s.id))throw fail('이미 실행 중인 세션입니다.');if(this.active.size>=this.maxConcurrent)throw fail('동시 실행 한도에 도달했습니다.');if([...this.active.keys()].some(id=>key(this.session(id).cwd)===key(s.cwd)))throw fail('같은 작업 폴더에서 실행 중입니다. 독립 Worktree를 선택하세요.');
  if(outgoing.length>100000)throw fail('Mode 지침을 포함한 요청이 전송 한도를 넘었어요. 요청을 줄여 주세요.');
  const sessionPrepared=!s.planId&&(!s.handoff||s.messages.length)?await this.composition.brain.prepareSession({...s,executionMode:mode},outgoing,text):null,delivered=sessionPrepared?.text||outgoing,deliveryContext=diagnosticContext||sessionPrepared?.diagnostics;
  this.providers=await this.providerReader();const provider=this.providers.find(p=>p.provider===s.provider);if(!provider?.available||!provider.authenticated)throw fail('Provider가 설치되지 않았거나 로그인되지 않았습니다. 연결 상태를 확인하세요.');
  if(s.provider==='claude'&&provider.hostSupported===false)throw fail('Claude Code를 2.1.207 이상으로 업데이트해 주세요. 안전한 승인 연결에 필요한 버전이에요.');
  if(!permissions.supported(s.provider,provider.version).includes(permission))throw fail('설치된 Provider에서 이 실행 권한을 확인할 수 없습니다. 매번 확인을 사용하세요.');
  const repairRecord=this.data.plans?.find(p=>p.id===s.planId)?.checks?.tasks?.[s.planTaskId];if(verificationRepairPermit&&verificationLease!==this.composition.verifier.dispatchLease||verificationLease===this.composition.verifier.dispatchLease&&repairRecord?.phase==='REWORKING'&&!verificationRepairPermit)throw fail('자동 수정의 현재 실행 확인이 필요해요.');
  // Reserve synchronously after discovery: two concurrent UI requests cannot pass.
  if(!s.planId&&conversations.groups(this.data,s.projectId).some(g=>g.handoffSessions?.slice(0,-1).includes(s)))throw fail('인계가 끝났어요. 같은 대화의 최신 AI에서 이어서 요청해 주세요.');
  if((this.removing.has(key(s.cwd))||this.workspaceEdits.has(key(s.cwd))))throw fail('Worktree 정리 중입니다.');
  if(this.active.has(s.id)||this.active.size>=this.maxConcurrent||[...this.active.keys()].some(id=>key(this.session(id).cwd)===key(s.cwd)))throw fail('세션 또는 작업 폴더가 이미 실행 중입니다.');
  if(this.composition.verifier.busyWorkspace(s.cwd,verificationLease))throw fail('작업 공간 검사가 진행 중입니다.');const authorityPlan=this.data.plans?.find(p=>p.id===s.planId);if(authorityPlan&&(permissionScope||s.planTaskLabel==='Independent Reviewer'))this.composition.permissionFor(authorityPlan);if(authorityPlan?.workflow?.schedule?.inputFiles){await this.schedules.beforeDispatch(s);if(this.active.has(s.id)||this.active.size>=this.maxConcurrent||[...this.active.keys()].some(id=>key(this.session(id).cwd)===key(s.cwd))||(this.removing.has(key(s.cwd))||this.workspaceEdits.has(key(s.cwd)))||this.closed||this.upgradeQuiescing||this.storageError||this.composition.verifier.busyWorkspace(s.cwd,verificationLease))throw fail('실행 직전 상태가 바뀌었어요. 다시 보내지 않고 멈춥니다.');}if(authorityPlan?.followup){await this.followups.beforeDispatch(s);if(this.active.has(s.id)||this.active.size>=this.maxConcurrent||[...this.active.keys()].some(id=>key(this.session(id).cwd)===key(s.cwd))||(this.removing.has(key(s.cwd))||this.workspaceEdits.has(key(s.cwd)))||this.closed||this.upgradeQuiescing||this.storageError||this.composition.verifier.busyWorkspace(s.cwd,verificationLease))throw fail('실행 직전 상태가 바뀌었어요. 다시 보내지 않고 멈춥니다.');}if(verificationRepairPermit){await this.composition.verifier.prepareRepairDispatch(verificationRepairPermit,s,{requestText:text});if(this.active.has(s.id)||this.active.size>=this.maxConcurrent||[...this.active.keys()].some(id=>key(this.session(id).cwd)===key(s.cwd))||(this.removing.has(key(s.cwd))||this.workspaceEdits.has(key(s.cwd)))||this.closed||this.upgradeQuiescing||this.storageError)throw fail('작업 상태가 바뀌어 자동 수정을 멈췄어요. 현재 결과를 다시 확인해 주세요.');}require('./local-execution-limits.cjs').assertDispatch(this.data,authorityPlan);this.batches.assertDispatch(s);this.followups.assertDispatch(s);this.schedules.assertDispatch(s);if(s.planTaskLabel!=='Independent Reviewer')this.composition.verifier.invalidateWorkspace(s.cwd,s.planId);const runId=randomUUID();const run={runId,worker:null};this.active.set(s.id,run);s.runId=runId;if(sessionPrepared)s.brain=sessionPrepared.brain;s.executionMode=mode;s.permission={...grant,...permissionScope,runId,startedAt:now()};s.state='STARTING';s.startedAt=now();s.endedAt=null;s.error=null;s.approvals=[];s.approval=null;s.messages.push({id:randomUUID(),role:'user',text,at:now(),runId,executionMode:mode,...(presentationOrigin?{presentation:{...presentationOrigin,runId}}:{})});if(s.planTaskLabel!=='Independent Reviewer')this.composition.verifier.noteExecution(s);usage.beginUsage(s,this.data.sessions,this.usageEvidence);outcomes.begin(s);
  usage.metadata(s,{cliVersion:provider.version});diagnostics.begin(s,delivered,deliveryContext,[...(this.data.plans?.find(p=>p.id===s.planId)?.diagnostics?.events||[]),...(s.usageRuns||[]).filter(v=>v.runId!==s.runId).slice(-8).flatMap(v=>v.diagnostics?.events||[])]);
  try{const repairEnvelope=verificationRepairPermit?this.composition.verifier.sealRepairDelivery(verificationRepairPermit,s,{runId,executionMode:mode,message:{type:'start',provider:s.provider,binary:provider.path,cwd:s.cwd,providerSessionId:s.providerSessionId,text:delivered,permission:structuredClone(s.permission),...(teamEnabled?{collaboration:true}:{})}}):null;await this.persist();await this.schedules.beforeDispatch(s);if(this.followups.cancelled(s))throw fail('후속 작업의 중단·최신 상태 확인이 필요해 AI 호출을 보내지 않았어요.');if(this.active.get(s.id)!==run||run.stopRequested||this.closed||this.upgradeQuiescing||this.storageError){if(verificationRepairPermit)throw fail('작업 상태가 바뀌어 자동 수정을 멈췄어요. 현재 결과를 다시 확인해 주세요.');return s;}const authorizeRepair=verificationRepairPermit?await this.composition.verifier.prepareRepairDispatch(verificationRepairPermit,s,{run,requestText:text,envelope:repairEnvelope}):null;if(verificationRepairPermit&&(this.active.get(s.id)!==run||run.stopRequested||this.closed||this.upgradeQuiescing||this.storageError||(this.removing.has(key(s.cwd))||this.workspaceEdits.has(key(s.cwd)))))throw fail('작업 상태가 바뀌어 자동 수정을 멈췄어요. 현재 결과를 다시 확인해 주세요.');authorizeRepair?.();const worker=this.createWorker();run.worker=worker;s.workerPid=worker.pid||null;worker.stderr?.resume();worker.on('message',event=>this.enqueue(s,run,event));worker.on('error',error=>this.enqueue(s,run,{kind:'terminal',status:'FAILED',error:safeError(error.message)}));worker.on('exit',()=>this.enqueue(s,run,{kind:'worker-exit'}));
   s.state='RUNNING';usage.finishUsage(s);worker.send(repairEnvelope?repairEnvelope.message:{type:'start',provider:s.provider,binary:provider.path,cwd:s.cwd,providerSessionId:s.providerSessionId,text:delivered,permission:structuredClone(s.permission),...(teamEnabled?{collaboration:true}:{})});diagnostics.attach(s,diagnostics.delivery(delivered,deliveryContext));run.timer=setTimeout(()=>this.stop(s.id,'작업 시간이 30분을 초과했습니다.').catch(()=>{}),30*60*1000);run.timer.unref?.();await this.persist();await this.composition.brain.includedSession(s,sessionPrepared);this.broadcast();return s;
  }catch(error){clearTimeout(run.timer);if(!run.worker)this.active.delete(s.id);else run.stopRequested=true;s.state=run.worker?'INTERRUPTING':'FAILED';s.endedAt=now();usage.finishUsage(s);s.error=safeError(error.message);try{run.worker?.send({type:'stop'});}catch{}this.broadcast();throw error;}
 }
 enqueue(s,run,event){this.events=this.events.then(()=>this.event(s,run,event)).catch(error=>{this.storageError=safeError(error.message);try{run.worker?.send({type:'stop'});}catch{}s.state='FAILED';s.error='기록 저장에 실패해 실행을 중단했습니다. 기존 기록을 보존하고 앱을 다시 열어 주세요.';this.broadcast();});}
 previewData(value,exclude=null){const preview=previews.stored(value);if(!preview)return {};const bytes=this.data.sessions.flatMap(s=>s.approvals||[]).filter(a=>a!==exclude&&a.preview).reduce((n,a)=>n+Buffer.byteLength(JSON.stringify(a.preview)),0);return bytes+Buffer.byteLength(JSON.stringify(preview))<=512*1024?{preview,previewId:preview.id,previewUnavailable:false}:{preview:null,previewId:preview.id,previewUnavailable:true};}
 async event(s,run,event){if(this.active.get(s.id)!==run||s.runId!==run.runId||(s.state==='INTERRUPTING'&&!['worker-exit','usage','provider-meta','usage-reset'].includes(event?.kind)))return;
  if(!event||typeof event!=='object'||run.finalReceived&&!['worker-exit','usage','provider-meta','usage-reset'].includes(event.kind))return;if(this.storageError){if(event.kind==='worker-exit')this.active.delete(s.id);return;}
  if(event.kind==='collaboration'){
   if(typeof event.requestId!=='string'||event.requestId.length>100)return;let value;
   try{value=await this.composition.serial(async()=>{let result,dirty=true;try{result=this.composition.team.handle(s,run,event.input);}catch(error){if(error.code!=='TEAM_UNAVAILABLE')throw error;dirty=error.teamDirty===true;result={error:safeError(error.message),code:'TEAM_UNAVAILABLE'};}if(dirty){await this.persist();this.broadcast();}return result;});}
   catch(error){if(this.storageError)throw error;value={error:safeError(error.message),code:'TEAM_UNAVAILABLE'};}
   if(this.active.get(s.id)===run&&!run.stopRequested&&!run.finalReceived)try{run.worker?.send({type:'collaboration-result',requestId:event.requestId,value});}catch{/* Saved question/reply is idempotent; never dispatch a replacement Worker. */}return;
  }
  if(event.kind==='usage'){if(!usage.receiveUsage(s,event))return;if(s.usageRuns.at(-1).providerSessionId!=='UNKNOWN')s.providerSessionId=s.usageRuns.at(-1).providerSessionId;}
  else if(event.kind==='usage-reset'){if(!usage.resetUsage(s,event))return;}
  else if(event.kind==='permission'){if(!s.permission)return;s.permission.effective=event.effective;s.permission.status=['APPLIED','UNKNOWN','MISMATCH','REJECTED'].includes(event.status)?event.status:'UNKNOWN';if(event.status==='MISMATCH'){s.error='요청한 권한과 Provider 적용 권한이 달라 중단합니다.';run.stopRequested=true;run.worker?.send({type:'stop'});}}
  else if(event.kind==='provider-meta'){if(!usage.metadata(s,event))return;}
  else if(event.kind==='identity'&&typeof event.providerSessionId==='string'){if(!usage.metadata(s,event))return;s.providerSessionId=event.providerSessionId;}
  else if(event.kind==='diagnostic'){const history=this.data.sessions.filter(x=>x.projectId===s.projectId).slice(-32).flatMap(x=>(x.usageRuns||[]).filter(v=>v.runId!==s.runId).slice(-8).flatMap(v=>v.diagnostics?.events||[]));if(!diagnostics.attach(s,event,history))return;}
  else if(event.kind==='text'&&typeof event.text==='string'){let m=s.messages.at(-1);if(m?.role!=='assistant'||m.runId!==run.runId){m={id:randomUUID(),role:'assistant',text:'',at:now(),runId:run.runId};s.messages.push(m);}if(m.text.length+event.text.length>2*1024*1024)throw fail('응답 저장 한도에 도달했습니다.');m.text+=event.text;}
  else if(event.kind==='log'){s.logs.push({at:now(),text:safeError(event.text),runId:run.runId});if(s.logs.length>500){s.logs.shift();s.omittedLogCount=(s.omittedLogCount||0)+1;}}
  else if(event.kind==='approval'){if(s.approvals.some(a=>a.requestId===String(event.requestId)))return;outcomes.requestApproval(s,event.requestId,now());const display=this.previewData(event.preview);s.approvals.push({...display,requestId:String(event.requestId),runId:run.runId,title:safeError(event.title),detail:safeError(event.detail),questions:event.questions||[],createdAt:now()});s.approval=s.approvals[0];s.state='WAITING_APPROVAL';}
  else if(event.kind==='approval-update'){const pending=s.approvals.find(a=>a.requestId===String(event.requestId));if(!pending)return;const display=this.previewData(event.preview,pending);Object.assign(pending,{preview:null,previewUnavailable:false,...display,previewId:display.previewId||randomUUID()});}
  else if(event.kind==='approval-resolved'){outcomes.resolveApproval(s,event.requestId,'PROVIDER_RESOLVED',now());s.approvals=s.approvals.filter(a=>a.requestId!==event.requestId);s.approval=s.approvals[0]||null;s.state=s.approval?'WAITING_APPROVAL':'RUNNING';}
  else if(event.kind==='terminal'){clearTimeout(run.timer);run.finalReceived=true;s.state=['COMPLETED','INTERRUPTED','FAILED'].includes(event.status)?event.status:'FAILED';if(event.providerSessionId&&usage.metadata(s,{providerSessionId:event.providerSessionId}))s.providerSessionId=event.providerSessionId;s.error=event.error?safeError(event.error):null;s.endedAt=now();outcomes.closeApprovals(s,s.endedAt);s.approvals=[];s.approval=null;try{run.worker?.send({type:'stop'});}catch{}}
  else if(event.kind==='worker-exit'){clearTimeout(run.timer);this.active.delete(s.id);s.workerPid=null;if(!run.finalReceived){s.state=run.stopRequested?'INTERRUPTED':'FAILED';s.error=run.stopRequested?null:'Provider worker가 결과 없이 종료됐습니다.';s.endedAt=now();outcomes.closeApprovals(s,s.endedAt);s.approvals=[];s.approval=null;}}
  else return;if(s.permission&&['COMPLETED','INTERRUPTED','FAILED'].includes(s.state)){s.permission.ended=true;s.permission.endedAt=s.endedAt||now();}usage.finishUsage(s);diagnostics.bind(s);s.updatedAt=now();await this.persist();this.broadcast();
 }
 async approve({sessionId,runId,requestId,previewId,allow,answers={}}){await this.idle();const s=this.session(sessionId),run=this.active.get(s.id);const pending=s.approvals.find(a=>a.requestId===requestId);if(!run||run.runId!==runId||!pending||pending.runId!==runId||pending.previewId&&pending.previewId!==previewId)throw fail('승인 요청이 만료됐거나 이미 처리됐습니다.');
  outcomes.resolveApproval(s,requestId,allow?'ALLOW':'DENY',now());s.approvals=s.approvals.filter(a=>a!==pending);s.approval=s.approvals[0]||null;s.state=s.approval?'WAITING_APPROVAL':'RUNNING';s.logs.push({at:now(),runId,requestId,text:'사용자 결정 '+(allow?'허용':'거부')+': '+pending.title});await this.persist();if(this.active.get(s.id)!==run)throw fail('실행이 종료됐습니다.');try{run.worker.send({type:'approval',requestId,allow:allow===true,answers,...(pending.previewId?{previewId}:{} )});}catch{await this.stop(s.id,'승인 응답 전달을 확인하지 못해 작업을 중단했어요. 결정을 다시 전송하지 않았습니다.');throw fail('승인 응답 전달을 확인하지 못했습니다. 중단된 작업 기록을 확인하세요.');}this.broadcast();return s;
 }
 async stop(id,reason=null){
  await this.init();const s=this.session(id),run=this.active.get(id);if(!run)return s;if(run.stopPromise)return run.stopPromise;
  const completed=run.finalReceived&&s.state==='COMPLETED';run.stopRequested=true;if(!completed)s.state='INTERRUPTING';s.approvals=[];s.approval=null;this.broadcast();clearTimeout(run.timer);
  run.stopPromise=(async()=>{try{
   if(run.worker)await new Promise((resolve,reject)=>{let timer;const done=()=>{clearTimeout(timer);resolve();};const force=()=>{clearTimeout(timer);return Promise.resolve().then(()=>this.terminateWorker(run.worker)).then(()=>{if(run.worker.exitCode===null&&!run.worker.signalCode)reject(fail('프로세스 종료를 확인하지 못했습니다.'));else done();},()=>reject(fail('프로세스 종료를 확인하지 못했습니다. 기존 실행을 보존하고 다시 실행하지 않습니다.'))).finally(()=>clearTimeout(timer));};timer=setTimeout(force,this.stopTimeoutMs);run.worker.once('exit',done);try{run.worker.send({type:'stop'});}catch{force();}});
   this.active.delete(id);s.workerPid=null;if(!completed){s.state='INTERRUPTED';s.endedAt=now();s.error=reason;}outcomes.closeApprovals(s,s.endedAt||now());if(s.permission){s.permission.ended=true;s.permission.endedAt=now();}usage.finishUsage(s);await this.persist();this.broadcast();return s;
  }catch(error){s.error=safeError(error.message);run.stopPromise=null;this.broadcast();throw error;}})();return run.stopPromise;
 }
 async shutdown(){if(this.workspaceEdits.size)throw fail('파일 저장이 진행 중이에요. 결과를 확인한 뒤 앱을 종료해 주세요.');this.closed=true;clearTimeout(this.membershipTimer);await this.schedules.halt();await this.followups.halt();await this.composition.halt();await this.composition.verifier.drain();await Promise.allSettled([...this.active.keys()].map(id=>this.stop(id)));await this.idle().catch(()=>{});if(this.active.size){if(!this.storageError){this.closed=false;this.schedules.resumeService();}throw fail('AI 프로세스 종료를 확인하지 못해 앱을 열어 둡니다. 실행 상태를 확인하고 다시 중단하세요.');}}
 async git(cwd,args,{readOnly=false,raw=false}={}){
  const argv=['-c','core.quotepath=false',...(readOnly?['-c','core.fsmonitor=false']:[]),'-C',cwd,...args];
  const env=readOnly?{...process.env,GIT_OPTIONAL_LOCKS:'0',GIT_NO_LAZY_FETCH:'1',GIT_ALLOW_PROTOCOL:'',LC_ALL:'C'}:undefined;
  return (await exec('git',argv,{windowsHide:true,timeout:30000,maxBuffer:4*1024*1024,encoding:raw?'buffer':'utf8',env})).stdout;
 }
 async worktreeList(projectId){
  const p=this.project(projectId);
  try{
   const raw=await this.git(p.path,['worktree','list','--porcelain','-z']);
   return listedWorktrees(raw).map(tree=>{
    const record=this.data.worktrees.find(v=>v.projectId===projectId&&key(v.path)===key(tree.path));
    return {path:tree.path,branch:tree.branch,managed:!!record,...(record?{status:matchesWorktree(tree,record)?record.status:'NEEDS_REVIEW'}:{})};
   });
  }catch{return [];}
 }
 async gitHistory(cwd,baseCommit){
  try{
   const raw=await this.git(cwd,['log','-z','--no-show-signature','--max-count=12','--format=%h%x00%aI%x00%s',baseCommit,'--','.'],{readOnly:true});
   const fields=raw.split('\0'),history=[];
   for(let i=0;i+2<fields.length&&history.length<12;i+=3){
    const [shortHash,date,subject]=fields.slice(i,i+3);
    if(/^[0-9a-f]+$/.test(shortHash)&&Number.isFinite(Date.parse(date)))history.push({shortHash,date,subject:subject.slice(0,240)});
   }
   return {history};
  }catch{return {history:null};}
 }
 async gitView(projectId,cwd,file,includeHistory=false){if(file!==undefined)require('./local-file-review.cjs').reviewPath(file);await this.init();const p=this.project(projectId);cwd=cwd||p.path;if(key(await fs.realpath(p.path))!==key(p.path))throw fail('프로젝트 경로가 바뀌었어요. 원래 작업 공간을 다시 선택해 주세요.');const trees=await this.worktreeList(projectId);if(key(cwd)!==key(p.path)&&!trees.some(t=>key(t.path)===key(cwd)))throw fail('프로젝트의 작업 공간을 선택하세요.');if(key(await fs.realpath(cwd))!==key(cwd))throw fail('프로젝트 경로가 바뀌었어요. 원래 작업 공간을 다시 선택해 주세요.');
  try{
   const read=(args,raw=false)=>this.git(cwd,args,{readOnly:true,raw});
   const prefix=(await read(['rev-parse','--show-prefix'])).replace(/\r?\n$/,'');
   const head=async()=>(await read(['rev-parse','--verify','HEAD'])).trim();
   const baseCommit=await head();
   if(!/^(?:[0-9a-f]{40}|[0-9a-f]{64})$/.test(baseCommit))throw fail('Git 비교 기준을 확인하지 못했어요.');
   const status=await read(['status','--porcelain=v1','-z','--untracked-files=all','--','.']);
   const fields=status.split('\0'),files=[];
   for(let i=0;i<fields.length;i++){
    if(!fields[i])continue;
    const row=fields[i],name=row.slice(3);
    if(name.startsWith(prefix)&&name.length>prefix.length)files.push({status:row.slice(0,2),path:name.slice(prefix.length)});
    if(/[RC]/.test(row.slice(0,2)))i++;
   }
   const branch=(await read(['branch','--show-current'])).trim(),selected=files.find(f=>f.path===file);
   if(file!==undefined&&!selected)throw fail('변경 목록이 달라졌어요. 파일 목록을 새로고침해 주세요.');
   let raw,patch='',diffLimit=null;
   try{raw=await read(['--literal-pathspecs','diff','--no-color','--no-ext-diff','--no-textconv',baseCommit,'--',file??'.'],true);}
   catch(error){if(error.code!=='ERR_CHILD_PROCESS_STDIO_MAXBUFFER')throw error;diffLimit='TOO_LARGE';}
   if(raw){
    try{patch=new TextDecoder('utf-8',{fatal:true}).decode(raw);}
    catch{diffLimit='INVALID_UTF8';}
    if(/^Binary files .+ differ\r?$/m.test(patch)||/^GIT binary patch\r?$/m.test(patch))diffLimit='BINARY';
   }
   const history=includeHistory===true?await this.gitHistory(cwd,baseCommit):{};
   if(await head()!==baseCommit)throw fail('Git 비교 기준이 바뀌었어요. 파일 변경을 다시 열어 주세요.');
   return {git:true,branch,files,diff:patch.slice(0,500000),baseCommit,diffLimit,diffFingerprint:diffLimit===null?createHash('sha256').update(raw).digest('hex'):null,
    worktrees:trees,selectedFile:file||null,diffKind:selected?.status==='??'?'UNTRACKED':'TRACKED',diffTruncated:diffLimit==='TOO_LARGE'||patch.length>500000,...history};
  }catch(error){if(file!==undefined||trees.length)throw fail('Git 상태를 읽지 못했습니다: '+safeError(error.message));return {git:false,branch:null,files:[],diff:'',worktrees:[]};}
 }
 async reconcileWorktrees(){
  const remove=new Set(),cache=new Map();
  for(const tree of this.data.worktrees){if(!['CREATING','REMOVING'].includes(tree.status))continue;
   try{if(!cache.has(tree.projectId))cache.set(tree.projectId,listedWorktrees(await this.git(this.project(tree.projectId).path,['worktree','list','--porcelain','-z'])));const listed=cache.get(tree.projectId).find(v=>key(v.path)===key(tree.path));
    if(listed){const same=matchesWorktree(listed,tree);tree.status=same?'READY':'NEEDS_REVIEW';tree.error=same?null:'기록된 브랜치와 현재 작업 공간을 확인해 주세요.';}
    else if(tree.status==='REMOVING'){try{await fs.stat(tree.path);tree.status='NEEDS_REVIEW';tree.error='Git 등록은 없지만 폴더가 남아 있어요. 자동 삭제하지 않습니다.';}catch(error){if(error.code==='ENOENT')remove.add(tree);else throw error;}}
    else{tree.status='CREATE_FAILED';tree.error='작업 공간 생성이 완료되지 않았어요. 남은 폴더와 브랜치는 자동 삭제하지 않습니다.';}
   }catch(error){tree.status='NEEDS_REVIEW';tree.error=safeError(error.message);}
  }
  this.data.worktrees=this.data.worktrees.filter(t=>!remove.has(t));
 }
 async createWorktree(projectId,{startRef}={}){
  if(startRef!==undefined&&!/^[a-f0-9]{40}$/.test(startRef))throw fail('작업 공간 기준 Commit을 확인하세요.');
  await this.init();const p=this.project(projectId),id=randomUUID(),folder=path.join(this.stateDir,'worktrees',id);
  const tree={projectId,path:folder,branch:'ai-supervisor/'+id,createdAt:now(),status:'CREATING'};this.data.worktrees.push(tree);await this.persist();
  try{await fs.mkdir(path.dirname(folder),{recursive:true});await prepareWorktree(folder);await this.git(p.path,['worktree','add','-b',tree.branch,'--',folder,...(startRef?[startRef]:[])]);tree.status='READY';await this.persist();this.broadcast();return tree;}
  catch(error){if(!this.storageError){await this.reconcileWorktrees();await this.persist();this.broadcast();}throw error;}
 }
 async removeWorktree({projectId,path:folder,confirm}){
  await this.init();if(confirm!==true)throw fail('Worktree 정리를 먼저 승인하세요.');const p=this.project(projectId),tree=this.data.worktrees.find(t=>t.projectId===projectId&&key(t.path)===key(folder));if(!tree)throw fail('앱이 만든 Worktree만 정리할 수 있습니다.');
  if(this.removing.has(key(folder))||[...this.active.keys()].some(id=>key(this.session(id).cwd)===key(folder)))throw fail('실행 중이거나 정리 중인 Worktree는 정리할 수 없습니다.');this.removing.add(key(folder));
  const previousStatus=tree.status;let attempted=false;try{tree.status='REMOVING';await this.persist();const view=await this.gitView(projectId,folder);if(!view.git||view.files.length)throw fail('변경 파일이 있는 Worktree는 보존합니다.');if(!view.worktrees.some(t=>key(t.path)===key(folder)&&t.managed&&t.status==='REMOVING'))throw fail('기록된 브랜치와 현재 작업 공간이 달라 정리하지 않았어요.');attempted=true;await this.git(p.path,['worktree','remove','--',folder]);this.data.worktrees=this.data.worktrees.filter(t=>t!==tree);await this.persist();this.broadcast();return {removed:true,branchPreserved:true};}
  catch(error){if(!this.storageError){if(attempted)await this.reconcileWorktrees();else tree.status=previousStatus;await this.persist();this.broadcast();}throw error;}
  finally{this.removing.delete(key(folder));}
 }
}
module.exports={LocalRuntime};
