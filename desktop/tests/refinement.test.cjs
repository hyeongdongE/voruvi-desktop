const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
function fixture(){const root={markdownit:require('markdown-it'),document:{querySelector:()=>null}};for(const file of ['model.js','local-markdown.js','local-view.js','local.js'])vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../renderer',file),'utf8'),{globalThis:root,URL});const session={id:'s',projectId:'p',provider:'codex',state:'COMPLETED',cwd:'C:/TEST/p',messages:[],logs:[],approval:null};const state={route:'requests',preferences:{sidebar_collapsed:false},status:{engine:{state:'RUNNING'}},localProjectId:'p',localSessionId:'s',localInputs:{s:'Do the task'},localConsents:{},local:{projects:[{id:'p',name:'TEST project',path:'C:/TEST/p'}],sessions:[session],providers:[{provider:'codex',available:true,authenticated:true}],plans:[],maxConcurrent:4}};return {root,ui:root.SupervisorLocal,state,session};}
test('completed Provider response never substitutes for session-bound independent verification',()=>{
 const {ui,state:s,session:v}=fixture();assert.equal(ui.verificationStatus(s,v),'NOT_RUN');
 const p={id:'plan',projectId:'p',state:'COMPLETED',tasks:[{id:'task',sessionId:'s',runId:'verified'}],checks:{status:'PASS',tasks:{task:{status:'FAIL',phase:'IDLE'}}}};s.local.plans=[p];v.planId='plan';v.planTaskId='task';v.runId='verified';
 s.localDetails=true;s.localDetailTab='summary';for(const status of ['PASS','FAIL','BLOCKED','NOT_RUN','PARTIAL','STALE','INCONCLUSIVE']){p.checks.tasks.task.status=status;assert.equal(ui.verificationStatus(s,v),status);assert.match(ui.page(s),new RegExp('data-check-status="'+status+'"'));}
 p.checks.tasks.task.phase='REWORKING';assert.equal(ui.verificationStatus(s,v),'REWORKING');p.checks.tasks.task.phase='IDLE';p.tasks[0].sessionId='another';assert.equal(ui.verificationStatus(s,v),'NOT_RUN');p.tasks[0].sessionId='s';p.projectId='other';assert.equal(ui.verificationStatus(s,v),'NOT_RUN');
 delete v.planId;s.localDetails=true;s.localDetailTab='summary';assert.match(ui.page(s),/data-check-status="NOT_RUN"/);assert.match(ui.page(s),/AI 실행이 끝났어요/);
});
test('composer gives the next action without changing existing send guards or consent',()=>{
 const {ui,state:s,session:v}=fixture(),p=s.local.providers[0];
 p.available=false;assert.equal(ui.sendGuidance(s,v).action,'local-connect');assert(ui.sendReason(s,v));p.available=true;p.authenticated=false;assert.equal(ui.sendGuidance(s,v).action,'local-connect');p.authenticated=true;
 s.localInputs.s='';assert.equal(ui.sendGuidance(s,v).action,'local-message-focus');s.localInputs.s='Task';assert.equal(ui.sendGuidance(s,v).action,'local-consent-focus');assert.equal(s.localConsents.s,undefined);s.localConsents.s=true;assert.equal(ui.sendReason(s,v),'');assert.equal(ui.sendGuidance(s,v).action,null);
 s.local.sessions.push({...v,id:'parallel',state:'RUNNING'});assert.equal(ui.sendGuidance(s,v).action,'local-workspace-info');s.local.sessions.pop();v.state='WAITING_APPROVAL';v.approval={requestId:'request',runId:'run'};assert.equal(ui.sendGuidance(s,v).action,'local-approval-open');assert(ui.sendReason(s,v));assert.doesNotMatch(ui.page(s),/class="local-send-checks"/);assert.match(ui.page(s),/id="local-consent"[^>]*disabled/);assert.match(ui.sendGuidance(s,v).reason,/승인을 기다려요/);
});
test('pending approval navigation stays visible outside search, isolated to current project, and never approves',async()=>{
 const {ui,root,state:s,session:v}=fixture();s.localSearch='no match';s.localGroups={codex:true};v.state='WAITING_APPROVAL';v.runId='run';v.approval={requestId:'request',runId:'run',title:'TEST approval',detail:'TEST file operation'};s.local.projects.push({id:'other',name:'Private project',path:'C:/TEST/private'});s.local.sessions.push({...v,id:'foreign',projectId:'other',title:'SECRET_OTHER_PROJECT'});
 const html=ui.sidebar(s);assert.match(html,/data-action="local-attention-open"/);assert.match(html,/data-project-id="p"/);assert.match(html,/data-run-id="run"/);assert.match(html,/data-request-id="request"/);assert.match(html,/승인 대기 1/);assert.doesNotMatch(html,/SECRET_OTHER_PROJECT|data-action="local-approve"/);
 const calls=[];let focused=0;s.localSessionId=null;const originalDraft=s.localInputs.s;const controller=ui.wire({state:s,call:async(action,payload)=>{calls.push({action,payload});return {git:false,files:[],worktrees:[]};}},{},()=>{});
 root.document.querySelector=()=>({scrollIntoView(){},focus(){focused++;}});
 const data={value:'s',projectId:'p',runId:'run',requestId:'request'},before=JSON.stringify(s.local);
 await controller.handlers['local-attention-open']({dataset:data});assert.equal(focused,1);assert.equal(s.localSessionId,'s');assert.equal(s.localInputs.s,originalDraft);assert.equal(s.localConsents.s,undefined);assert.equal(JSON.stringify(s.local),before);
 for(const patch of [{value:'foreign',projectId:'other'},{projectId:'other'},{runId:'old-run'},{requestId:'old-request'},{runId:undefined},{requestId:undefined}]){
  s.localSessionId=null;await assert.rejects(()=>controller.handlers['local-attention-open']({dataset:{...data,...patch}}));assert.equal(s.localSessionId,null);assert.equal(focused,1);assert.equal(s.localInputs.s,originalDraft);assert.equal(JSON.stringify(s.local),before);
 }
 assert.equal(calls.filter(c=>/^local\.(session\.(approve|send|create|stop)|workflow\.(start|configure)|plan\.(approve|retry))$/.test(c.action)).length,0);
});
test('readiness rejects oversized input and explains global capacity without changing the draft',()=>{
 const {ui,state:s,session:v}=fixture();s.localInputs.s='x'.repeat(100001);assert.equal(ui.sendGuidance(s,v).action,'local-message-focus');assert.match(ui.page(s),/요청을 100,000자 이내로 입력/);assert.equal(s.localInputs.s.length,100001);
 s.localInputs.s='Valid request';for(let i=0;i<4;i++)s.local.sessions.push({...v,id:'busy-'+i,cwd:'C:/TEST/other-'+i,state:'RUNNING'});assert.equal(ui.sendGuidance(s,v).action,'local-refresh');assert.match(ui.sendGuidance(s,v).reason,/다른 세션/);
});
