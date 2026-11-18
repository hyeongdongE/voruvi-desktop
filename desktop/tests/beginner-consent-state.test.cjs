const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const {fixture,checks}=require('./final-report-fixture.cjs');
function load(){const root={markdownit:require('markdown-it'),setTimeout:()=>0,clearTimeout(){}};for(const name of ['model.js','local-readable.js','local-conversations.js','local-final-report.js','local-markdown.js','local-team.js','local-task.js','local-verification.js','local-view.js','local-workflow.js','local.js'])vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../renderer',name),'utf8'),{globalThis:root,URL,console,structuredClone});return root;}
function setup(){const root=load(),s={localProjectId:'p',local:{projects:[{id:'p',name:'Project',path:'C:/TEST'},{id:'q',name:'Other',path:'C:/OTHER'}],sessions:[],plans:[],providers:[{provider:'codex',available:true,authenticated:true}]}},calls=[];
 const call=async(a,b)=>{calls.push({a,b});return a==='local.workflow.inspect'?{testCandidates:[{source:'test',command:'node --test',argv:['node','--test']}]}:{};};
 return {root,s,calls,w:root.SupervisorWorkflow.wire(s,{render(){},call,refresh:async()=>{}}),local:root.SupervisorLocal.wire({state:s,call},{},()=>{})};}
async function prepare(x){await x.w.handlers['workflow-setup-open']();await new Promise(setImmediate);x.w.handlers['workflow-test-candidate']({dataset:{value:'0'}});}
function agree(x){x.w.input({dataset:{workflowInput:'consentSend'},checked:true});x.w.input({dataset:{workflowInput:'consentChange'},checked:true});}
const saveButton=x=>x.root.SupervisorWorkflow.page(x.s).match(/<button[^>]*data-testid="workflow-configure"[^>]*>/)?.[0];

test('project round trips clear both ephemeral consents and keep drafts and saved project records',async()=>{
 const x=setup();await prepare(x);agree(x);x.s.workflowInputs.p.text='Keep my request';const projects=JSON.stringify(x.s.local.projects);
 await x.local.selectProject('q');await x.local.selectProject('p');
 const ui=x.s.workflowInputs.p;assert.equal(ui.consent,false);assert.equal(ui.consentSend,false);assert.equal(ui.consentChange,false);
 assert.match(saveButton(x),/disabled/);assert.equal(ui.text,'Keep my request');assert.equal(JSON.stringify(x.s.local.projects),projects);
 await assert.rejects(x.w.handlers['workflow-configure']());assert.equal(x.calls.some(c=>c.a==='local.workflow.configure'),false);
});
test('save stays disabled when combined consent is invalid even if old checkbox flags survived',async()=>{
 const x=setup();await prepare(x);agree(x);x.s.workflowInputs.p.consent=false;assert.match(saveButton(x),/disabled/);
});
test('empty command arrays require the explicit no-check choice, regardless of JSON whitespace',async()=>{
 for(const value of ['[]','[ ]',' [] ','[\n\t]']){const x=setup();await prepare(x);x.w.input({dataset:{workflowInput:'argv'},value});agree(x);
  assert.match(saveButton(x),/disabled/,value);await assert.rejects(x.w.handlers['workflow-configure'](),undefined,value);assert.equal(x.calls.some(c=>c.a==='local.workflow.configure'),false,value);
 }
 const x=setup();await prepare(x);x.w.handlers['workflow-no-check']();agree(x);assert.doesNotMatch(saveButton(x),/disabled/);
 await x.w.handlers['workflow-configure']();assert.equal(JSON.stringify(x.calls.find(c=>c.a==='local.workflow.configure').b.testArgv),'[]');
});
test('malformed, non-array and invalid command entries cannot enable setup save',async()=>{
 for(const value of ['{','{}','null','[1]','[""]','[" "]']){const x=setup();await prepare(x);x.w.input({dataset:{workflowInput:'argv'},value});agree(x);
  assert.match(saveButton(x),/disabled/,value);await assert.rejects(x.w.handlers['workflow-configure'](),undefined,value);assert.equal(x.calls.some(c=>c.a==='local.workflow.configure'),false,value);
 }
});
test('formatting a real command remains valid and changing it clears prior consent',async()=>{
 const x=setup();await prepare(x);agree(x);x.w.input({dataset:{workflowInput:'argv'},value:' [ "node", "--test" ] '});
 assert.equal(x.s.workflowInputs.p.consentSend,false);assert.equal(x.s.workflowInputs.p.consentChange,false);agree(x);assert.doesNotMatch(saveButton(x),/disabled/);
 await x.w.handlers['workflow-configure']();assert.equal(JSON.stringify(x.calls.find(c=>c.a==='local.workflow.configure').b.testArgv),'["node","--test"]');
});
test('ready checklist accepts only a consented grant for the current root and supported provider',()=>{
 const grant={version:1,root:'C:/TEST',provider:'codex',consent:true,permission:'MANUAL',testArgv:[]};
 const valid=setup();valid.s.local.projects[0].workflow=grant;const before=JSON.stringify(grant);assert.doesNotMatch(valid.root.SupervisorWorkflow.page(valid.s),/data-testid="workflow-ready"/);assert.equal(JSON.stringify(grant),before);
 for(const patch of [{consent:false},{consent:undefined},{root:'C:/OTHER'},{root:''},{provider:'other'},{revokedAt:'2026-10-27'}]){const x=setup();x.s.local.projects[0].workflow={...grant,...patch};assert.match(x.root.SupervisorWorkflow.page(x.s),/data-testid="workflow-ready"/,JSON.stringify(patch));}
 const windows=setup();windows.s.local.projects[0].workflow={...grant,root:'c:\\test\\'};assert.doesNotMatch(windows.root.SupervisorWorkflow.page(windows.s),/data-testid="workflow-ready"/);
});

function result(status,scoped=false){const root=load(),{p}=fixture();checks(p,status);p.checks.contract.policy={enabled:true,maxRework:1};p.checks.contract.budget={codex:0,claude:0};if(scoped){for(const t of p.tasks){const id='scope-'+t.id,e={id:'scope-ev-'+t.id,criterionId:id,planId:p.id,taskId:t.id,verificationId:'v-'+t.id};p.checks.contract.criteria.push({id,taskId:t.id,kind:'change_scope',required:true,label:'파일 범위'});p.checks.tasks[t.id].current.evidence.push(e);p.checks.tasks[t.id].current.assessment.rows.push({criterionId:id,status:'PASS',evidenceId:e.id});}}
 const sessions=p.tasks.map(t=>({id:t.sessionId,provider:t.provider,projectId:p.projectId,planId:p.id,planTaskId:t.id,runId:t.runId,state:'COMPLETED',messages:[{id:'m-'+t.id,role:'assistant',runId:t.runId,text:t.result.summary}],logs:[]})),s={localProjectId:p.projectId,composition:{planId:p.id},local:{projects:[{id:p.projectId,name:'Synthetic',path:'C:/TEST'}],sessions,plans:[p],providers:[]}};
 const html=root.SupervisorWorkflow.page(s,p),card=html.match(/<section class="final-verification[\s\S]*?<\/section>/)?.[0];assert.ok(card);return {root,p,s,card};}
const basic=html=>html.replace(/<details\b[\s\S]*?<\/details>/g,'');
test('unexecuted checks never claim an actual check happened or imply zero passed means failed',()=>{
 const {card}=result('NOT_RUN');assert.doesNotMatch(basic(card),/직접 확인한 결과|\d+개 중 0개 통과/);assert.match(card,/확인하지 않았어요|실행하지 않았어요|검사 결과가 없어요/);
});
test('command-only PASS is qualified and never uses the full-completion green card',()=>{
 const {card}=result('PASS');assert.doesNotMatch(card,/tone-pass/);assert.match(basic(card),/파일.*(미확인|확인하지|확인하지 않)/);assert.doesNotMatch(basic(card),/Voruvi 확인 · 확인 완료/);
});
test('full scoped PASS keeps success styling and check evidence remains available behind disclosure',()=>{
 const {card}=result('PASS',true);assert.match(card,/tone-pass/);assert.match(card,/확인 완료/);assert.match(card,/<details[^>]*class="final-check-list"/);assert.match(card,/data-action="workflow-insights"/);
 assert.doesNotMatch(basic(card),/직접 확인한 결과|현재 파일 기준|\d+개 중 \d+개 통과/);
});
test('verification summary uses the same qualified scope wording and never counts unexecuted checks as failures',()=>{
 const partial=result('PASS'),summary=partial.root.SupervisorVerification.summary(partial.p,undefined,partial.s.localFreshness);
 assert.doesNotMatch(basic(summary),/Voruvi 확인 · 확인 완료/);assert.match(basic(summary),/파일.*(미확인|확인하지|확인하지 않)/);
 const unrun=result('NOT_RUN');assert.doesNotMatch(basic(unrun.root.SupervisorVerification.summary(unrun.p)),/\d+개 중 0개 통과/);
});
test('a scope check that cannot conclude is not described as an unexecuted scope check',()=>{
 const x=result('PASS',true);x.p.checks.status='INCONCLUSIVE';
 for(const t of x.p.tasks){x.p.checks.tasks[t.id].status='INCONCLUSIVE';x.p.checks.tasks[t.id].current.assessment.rows.find(row=>row.criterionId==='scope-'+t.id).status='INCONCLUSIVE';}
 const card=x.root.SupervisorWorkflow.page(x.s,x.p).match(/<section class="final-verification[\s\S]*?<\/section>/)[0];assert.match(basic(card),/파일 범위는 추가 확인/);assert.doesNotMatch(basic(card),/파일 범위는 확인하지 않았/);
});
test('expanded agent and check records keep command-only PASS distinct from scoped completion',()=>{
 const x=result('PASS');const html=x.root.SupervisorWorkflow.page(x.s,x.p),details=x.root.SupervisorVerification.details(x.s,x.s.local.sessions[0]);
 assert.doesNotMatch(html,/확인 완료/);assert.doesNotMatch(details,/확인 완료/);assert.match(details,/고른 검사만 통과/);
});
test('unsealed raw PASS cannot leak a success claim through folded process or detailed record headings',()=>{
 const x=result('PASS');x.p.checks.approval.planHash='old-plan';assert.equal(x.root.SupervisorFinalReport.facts(x.p).status,'NOT_RUN');
 const html=x.root.SupervisorWorkflow.page(x.s,x.p);assert.doesNotMatch(html,/설정된 검사 통과|확인 완료|고른 검사만 통과/);
});

test('new conversations and navigation clear transient reuse references and pending replacement without touching saved records',async()=>{const x=setup(),records=JSON.stringify(x.s.local.projects);for(const action of [()=>x.local.handlers['local-new'](),()=>x.local.selectProject('q')]){x.s.workflowMemoryReference={projectId:'p',sourceName:'old'};x.s.reusablePending={request:{projectId:'p',text:'old'},draft:'current'};x.s.reusableMessage='old notification';await action();assert.equal(x.s.workflowMemoryReference,undefined);assert.equal(x.s.reusablePending,null);assert.equal(x.s.reusableMessage,'');}assert.equal(JSON.stringify(x.s.local.projects),records);});
