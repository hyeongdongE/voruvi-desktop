const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path'),{fixture,checks}=require('./final-report-fixture.cjs');
const FILES=['model.js','local-readable.js','local-conversations.js','local-final-report.js','local-markdown.js','local-team.js','local-product.js','local-task.js','local-verification.js','local-view.js','local-workflow.js'];
function load(){const root={markdownit:require('markdown-it'),setTimeout,clearTimeout};for(const name of FILES)vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../renderer',name),'utf8'),{globalThis:root,URL,console,structuredClone});return root;}
function plan(status){const root=load(),{p}=fixture(),sessions=p.tasks.map(t=>({id:t.sessionId,projectId:p.projectId,provider:t.provider,planId:p.id,planTaskId:t.id,runId:t.runId,state:'COMPLETED',messages:[{id:'m-'+t.id,role:'assistant',runId:t.runId,text:t.result?.summary||''}],logs:[]}));checks(p,status);p.checks.contract.policy||={enabled:true,maxRework:1};p.checks.contract.budget||={codex:0,claude:0};const s={localProjectId:p.projectId,composition:{planId:p.id},local:{plans:[p],sessions,projects:[{id:p.projectId,name:'Synthetic',path:'C:/SYNTHETIC'}],providers:[]}};return {root,p,s};}
// Visible default text: drop closed technical disclosures, tags and attributes.
const visible=html=>html.replace(/<details class="(?:tech-record|workflow-process|workflow-insights)[\s\S]*?<\/details>/g,'').replace(/<[^>]+>/g,' ');
const INTERNAL=/\b(?:STALE|CHECKING|UNAVAILABLE|INCONCLUSIVE|NOT_RUN|COMPLETE|UNKNOWN|PASS|FAIL)\b|Verification Contract|Governed Gate|Local Trusted|ev_[0-9a-f]/;

test('one status vocabulary: every internal check state maps to plain words and only PASS is a pass tone',()=>{
 const root=load(),R=root.SupervisorReadable;
 for(const status of ['PASS','FAIL','STALE','CHECKING','VERIFYING','REVIEWING','REWORKING','UNAVAILABLE','NOT_RUN','INCONCLUSIVE','BLOCKED','PARTIAL','UNKNOWN','SOMETHING_NEW']){
  const v=R.checkState(status);assert.ok(v.title&&v.text,status);assert.doesNotMatch(v.title+v.text,INTERNAL,status);
  assert.equal(v.tone==='pass',status==='PASS',status);assert.equal(/확인 완료/.test(v.title),status==='PASS',status);
 }
 assert.equal(R.value(undefined),'알 수 없음');assert.equal(R.value('COMPLETE'),'전체');
 assert.equal(R.plain('소스 또는 산출물이 바뀌어 이전 Evidence는 STALE입니다.').includes('STALE'),false);
});

test('Voruvi check card is visually separate, plain by default and keeps raw values in a technical record',()=>{
 for(const status of ['FAIL','STALE','NOT_RUN','PASS']){
  const {root,p,s}=plan(status),html=root.SupervisorWorkflow.page(s,p),card=html.match(/<section class="final-verification voruvi-check[\s\S]*?<\/section>/)?.[0];
  assert.ok(card,status);assert.match(card,/Voruvi 확인 · /);assert.match(card,/AI 팀원의 보고와 구분한/);
  assert.doesNotMatch(visible(card),INTERNAL,status);
  assert.equal(/tone-pass/.test(card),false,'these fixtures do not include a verified file scope');
  const summary=root.SupervisorVerification.summary(p,undefined,s.localFreshness);
  assert.doesNotMatch(visible(summary),INTERNAL,status);assert.match(summary,/<details class="tech-record">/);
  assert.match(summary,new RegExp('data-verification-state="'+(status==='PASS'?'(PASS|INCONCLUSIVE)':status)+'"'));
 }
});

test('each state offers at most one main action, and the failure action only drafts a request',async()=>{
 const {root,p,s}=plan('FAIL'),html=root.SupervisorWorkflow.page(s,p),card=html.match(/<section class="final-verification[\s\S]*?<\/section>/)[0];
 assert.equal((card.match(/class="btn primary"/g)||[]).length,1);assert.match(card,/data-action="workflow-fix-draft"/);
 const calls=[],ui=root.SupervisorWorkflow.wire(s,{render(){},call:async(a,b)=>{calls.push({a,b});return {};},refresh:async()=>{}});
 const before=JSON.stringify(s.local);
 ui.handlers['workflow-fix-draft']({dataset:{value:p.id}});
 assert.match(s.workflowInputs[p.projectId].text,/고쳐줘/);assert.equal(calls.length,0,'nothing is sent, granted or verified');
 assert.equal(JSON.stringify(s.local),before);
 s.workflowInputs[p.projectId].text='내가 적던 내용';ui.handlers['workflow-fix-draft']({dataset:{value:p.id}});
 assert.match(s.workflowInputs[p.projectId].text,/^내가 적던 내용\n\n/,'existing draft is kept');
 for(const status of ['PASS','NOT_RUN','STALE']){const x=plan(status),c=x.root.SupervisorWorkflow.page(x.s,x.p).match(/<section class="final-verification[\s\S]*?<\/section>/)[0];assert.ok((c.match(/class="btn primary"/g)||[]).length<=1,status);}
});

test('first setup: no check is preselected, combined consent is required and a new choice clears it',async()=>{
 const root=load(),s={localProjectId:'p',local:{projects:[{id:'p',name:'Sample',path:'C:/TEST'}],providers:[{provider:'codex',available:true,authenticated:true}],sessions:[],plans:[]}},calls=[];
 const ui=root.SupervisorWorkflow.wire(s,{render(){},call:async(a,b)=>{calls.push({a,b});return a==='local.workflow.inspect'?{testCandidates:[{source:'package.json scripts.test',command:'node --test',argv:['node','--test']}]}:{};},refresh:async()=>{}});
 const entry=root.SupervisorWorkflow.page(s);assert.match(entry,/data-testid="workflow-ready"/);assert.match(entry,/허용 범위 정하기/);
 await ui.handlers['workflow-setup-open']();await new Promise(r=>setTimeout(r,0));
 let html=root.SupervisorWorkflow.page(s);assert.match(html,/검사하지 않은 결과로 표시/);assert.equal(s.workflowInputs.p.noCheck,true);assert.match(html,/data-testid="workflow-consent"(?![^>]*checked)/);assert.doesNotMatch(html,/workflow-consent-send|workflow-consent-change/);
 assert.match(html,/data-testid="workflow-configure"[^>]*disabled/);
 ui.input({dataset:{workflowInput:'consent'},checked:true});
 assert.doesNotMatch(root.SupervisorWorkflow.page(s),/data-testid="workflow-configure"[^>]*disabled/,'unchecked mode is explicitly disclosed by default');assert.equal(calls.some(c=>c.a==='local.workflow.configure'),false);
 ui.handlers['workflow-test-candidate']({dataset:{value:'0'}});const w=s.workflowInputs.p;
 assert.equal(w.consentSend||w.consentChange||w.consent,false,'choosing a check clears earlier consent');
 ui.input({dataset:{workflowInput:'consentSend'},checked:true});assert.match(root.SupervisorWorkflow.page(s),/data-testid="workflow-configure"[^>]*disabled/,'an obsolete partial-consent event cannot authorize the unified control');
 ui.input({dataset:{workflowInput:'consent'},checked:true});assert.doesNotMatch(root.SupervisorWorkflow.page(s),/data-testid="workflow-configure"[^>]*disabled/);
 await ui.handlers['workflow-configure']();const c=calls.find(x=>x.a==='local.workflow.configure');
 assert.equal(c.b.consent,true);assert.equal(JSON.stringify(c.b.testArgv),'["node","--test"]');assert.equal(Object.hasOwn(c.b,'consentSend'),false,'stored grant format is unchanged');
});

test('default navigation words: conversation instead of session, no contradictory restore copy',()=>{
 const root=load(),src=fs.readFileSync(path.join(__dirname,'../renderer/local-view.js'),'utf8');
 assert.doesNotMatch(src,/세션 검색|아직 세션이 없어요|첫 메시지를 적어주세요/);assert.match(src,/대화 검색/);
});
