const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
function fixture(){
 const root={};for(const name of ['model.js','local-conversations.js','local-view.js'])vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../renderer',name),'utf8'),{globalThis:root});
 const make=(id,state='COMPLETED',extra={})=>({id,projectId:'p',provider:'codex',state,runId:'run-'+id,title:id,messages:[],createdAt:'2026-11-16T00:00:00Z',...extra});
 const sessions=[make('normal'),make('failed','FAILED'),make('restored','RECOVERABLE'),make('stopped','INTERRUPTED'),make('foreign','FAILED',{projectId:'q'}),make('waiting','WAITING_APPROVAL',{approval:{requestId:'approval',runId:'run-waiting',title:'파일 수정 허용'}}),make('stale','WAITING_APPROVAL',{approval:{requestId:'old',runId:'old-run'}})];
 const s={route:'requests',preferences:{},localProjectId:'p',localSessionId:'normal',localSearch:'NO_MATCH',local:{projects:[{id:'p',name:'Project'}],sessions,plans:[]}};return {root,s,make};
}
test('attention is a pure project-scoped projection, prioritizes current approvals and omits stale or intentionally stopped work',()=>{
 const {root,s}=fixture(),before=JSON.stringify(s),items=root.SupervisorLocalView.attentionItems(s);
 assert.deepEqual(Array.from(items,x=>x.session.id),['waiting','failed','restored']);
 assert.equal(items[0].action,'local-approval-open');assert.equal(items[1].action,'local-session-select');assert.equal(JSON.stringify(s),before);
 assert.equal(root.SupervisorLocalView.attentionItems({...s,localProjectId:null}).length,0);
});
test('attention includes current-run verification problems but never turns completed responses into verification success',()=>{
 const {root,s,make}=fixture();s.local.sessions=[make('checked','COMPLETED',{planId:'plan',planTaskId:'task'})];
 s.local.plans=[{id:'plan',projectId:'p',tasks:[{id:'task',sessionId:'checked',runId:'run-checked'}],checks:{tasks:{task:{status:'FAIL',phase:'IDLE'}}}}];
 assert.equal(root.SupervisorLocalView.attentionItems(s)[0].kind,'검사 확인');
 s.local.sessions[0].runId='new-run';assert.equal(root.SupervisorLocalView.attentionItems(s).length,0);
 s.local.sessions[0].runId='run-checked';s.local.plans[0].checks.tasks.task.status='PASS';assert.equal(root.SupervisorLocalView.attentionItems(s).length,0);
});
test('attention markup preserves exact read-only navigation, escapes untrusted text and hides private foreign-project titles',()=>{
 const {root,s}=fixture();s.local.sessions.find(x=>x.id==='failed').title='<img src=x onerror=alert(1)>';
 const html=root.SupervisorLocalView.sidebar(s);assert.match(html,/data-testid="local-attention"/);assert.match(html,/확인할 일/);assert.match(html,/data-testid="local-pending-approvals"/);
 assert.match(html,/&lt;img src=x onerror=alert\(1\)&gt;/);assert.doesNotMatch(html,/<img src=x|data-action="local-approve"|data-action="local-retry"/);assert.doesNotMatch(html,/data-value="foreign"|data-value="stale"/);
});

test('successful retry and later conversation turns do not keep superseded failures in attention',()=>{
 const {root,s,make}=fixture();s.local.sessions=[make('old','FAILED',{planId:'first',planTaskId:'task'}),make('current','COMPLETED',{planId:'first',planTaskId:'task'})];
 const first={id:'first',projectId:'p',tasks:[{id:'task',sessionId:'current',runId:'run-current',attempts:[{sessionId:'old',runId:'run-old'}]}]};s.local.plans=[first];assert.equal(root.SupervisorLocalView.attentionItems(s).length,0);
 s.local.sessions[1].state='RECOVERABLE';assert.equal(root.SupervisorLocalView.attentionItems(s).length,1);
 s.local.plans.push({id:'second',projectId:'p',conversation:{rootPlanId:'first',previousPlanId:'first'},tasks:[{id:'next',sessionId:'next',runId:'run-next'}]});s.local.sessions.push(make('next','COMPLETED',{planId:'second',planTaskId:'next'}));assert.equal(root.SupervisorLocalView.attentionItems(s).length,0);
 s.local.sessions[0].previousProcessAlive=true;assert.equal(root.SupervisorLocalView.attentionItems(s)[0].kind,'실행 확인');
});

test('current independent reviewer approval remains reachable while archived reviewer requests stay out',()=>{
 const {root,s,make}=fixture();s.local.sessions=[make('worker','COMPLETED',{planId:'plan',planTaskId:'task'}),make('reviewer','WAITING_APPROVAL',{planId:'plan',planTaskId:'task',approval:{requestId:'review-approval',runId:'run-reviewer'}})];
 s.local.plans=[{id:'plan',projectId:'p',tasks:[{id:'task',sessionId:'worker',runId:'run-worker'}],checks:{tasks:{task:{reviewSessionId:'reviewer'}},calls:[{kind:'review',taskId:'task',sessionId:'reviewer',runId:'run-reviewer',provider:'codex'}]}}];
 assert.deepEqual(Array.from(root.SupervisorLocalView.attentionItems(s),x=>x.session.id),['reviewer']);
 s.local.plans[0].checks.tasks.task.reviewSessionId=null;assert.equal(root.SupervisorLocalView.attentionItems(s).length,0);
});

test('all-project attention is opt-in, labels projects and retains exact execution bindings',()=>{
 const {root,s}=fixture();s.local.projects.push({id:'q',name:'Other project'});
 assert.equal(root.SupervisorLocalView.attentionItems(s).some(x=>x.session.id==='foreign'),false);
 s.localAttentionScope='all';const before=JSON.stringify(s),items=root.SupervisorLocalView.attentionItems(s);
 assert.equal(items.some(x=>x.session.id==='foreign'),true);assert.equal(JSON.stringify(s),before);
 const html=root.SupervisorLocalView.sidebar(s);assert.match(html,/Other project/);assert.match(html,/data-action="local-attention-open"/);assert.match(html,/data-project-id="q"/);assert.match(html,/data-run-id="run-waiting"/);assert.match(html,/data-request-id="approval"/);assert.doesNotMatch(html,/data-action="local-approve"/);
 s.local.projects=s.local.projects.filter(p=>p.id!=='q');assert.equal(root.SupervisorLocalView.attentionItems(s).some(x=>x.session.id==='foreign'),false);
});
