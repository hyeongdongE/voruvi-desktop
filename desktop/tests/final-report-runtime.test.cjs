const test=require('node:test'),assert=require('node:assert/strict'),{fixture}=require('./workflow-fixture.cjs'),report=require('../renderer/local-final-report.js'),{executions}=require('../renderer/local-conversations.js');
async function finish(f,i,text){f.workers[i].emit('message',{kind:'text',text});f.workers[i].emit('message',{kind:'terminal',status:'COMPLETED'});f.workers[i].emit('exit',0);await f.r.idle();await f.r.composition.idle();}
async function settle(f,p){await f.wait(()=>p.tasks.every(t=>t.result));await f.wait(()=>!f.r.composition.verifier.busyWorkspace(f.dir));}
function text(p,taskId){return report.OPEN+JSON.stringify({planId:p.id,planVersion:p.version,reporterTaskId:taskId,coveredTaskIds:p.tasks.map(t=>t.id),summary:'전체 요청을 정리했어요.',changes:p.tasks.map(t=>({taskId:t.id,text:t.id+'의 결과 반영'})),remaining:[]})+report.CLOSE;}
test('a new seamless workflow uses its last existing teammate to summarize all earlier results within the same request allowance',async t=>{const f=await fixture(t),original=f.r.store;f.r.store=async(a,p)=>{const v=await original(a,p);if(a==='composition.preview')v.tasks.push({...v.tasks[0],id:'two',dependsOn:[]});return v;};await f.configure({maxInitialRequests:2,maxRework:0});const initialGrant=structuredClone(f.r.project(f.project.id).workflow),created=await f.start(),p=f.r.composition.plan(created.id);assert.equal(p.reporting.taskId,'two');assert.deepEqual(p.tasks[1].dependsOn,[]);assert.deepEqual(p.reporting.sourceTaskIds,['one']);await f.wait(()=>f.workers.length===1);assert.doesNotMatch(f.workers[0].sent[0].text,/VORUVI_FINAL_REPORT_V1/);await finish(f,0,'API result from first teammate');await f.wait(()=>f.workers.length===2);assert.match(f.workers[1].sent[0].text,/API result from first teammate/);assert.match(f.workers[1].sent[0].text,/VORUVI_FINAL_REPORT_V1/);await finish(f,1,text(p,'two'));await settle(f,p);assert.ok(report.select(p,executions(f.r.data,p)));assert.equal(f.workers.length,2);assert.deepEqual(f.r.project(f.project.id).workflow,initialGrant);assert.notEqual(report.facts(p).status,'PASS');});
test('a malformed final reply never triggers another Worker and its literal output is retained',async t=>{const f=await fixture(t);await f.configure({maxInitialRequests:1,maxRework:0});const p=f.r.composition.plan((await f.start()).id);await f.wait(()=>f.workers.length===1);await finish(f,0,'not an envelope');await settle(f,p);assert.equal(report.select(p,executions(f.r.data,p)),null);assert.equal(p.tasks[0].result.summary,'not an envelope');assert.equal(f.workers.length,1);});
test('reporting metadata is sealed before dispatch and cannot be forged through IPC',async t=>{const {validateAction}=require('../security.cjs');assert.throws(()=>validateAction('local.workflow.start',{projectId:'p',text:'x',reporting:{taskId:'fake'}}));const f=await fixture(t),original=f.r.store;f.r.store=async(a,p)=>{const v=await original(a,p);if(a==='composition.preview')v.tasks.push({...v.tasks[0],id:'two',dependsOn:[]});return v;};await f.configure({maxInitialRequests:2,maxRework:0});const p=f.r.composition.plan((await f.start()).id);await f.wait(()=>f.workers.length===1);p.reporting.taskId='one';await finish(f,0,'source');await f.wait(()=>p.state==='FAILED');assert.equal(f.workers.length,1);});

test('actual deterministic host PASS or FAIL is appended independently from the same structured AI report',async t=>{
 for(const code of [0,1]){
  const f=await fixture(t);await f.configure({maxInitialRequests:1,maxRework:0,testArgv:[process.execPath,'-e','process.exit('+code+')']});
  const grant=structuredClone(f.r.project(f.project.id).workflow),criteria=['기존 로그인 상태가 유지된다'];
  const p=f.r.composition.plan((await f.start({allowedChanges:[],completionCriteria:criteria})).id);await f.wait(()=>f.workers.length===1);
  assert.match(f.workers[0].sent[0].text,/USER_COMPLETION_CRITERIA[\s\S]+기존 로그인 상태가 유지된다/);
  await finish(f,0,text(p,'one'));await f.wait(()=>p.checks.status===(code?'FAIL':'PASS'));
  assert.ok(report.select(p,executions(f.r.data,p)));const facts=report.facts(p);
  assert.equal(facts.status,code?'FAIL':'PASS');assert.equal(facts.scope,'PASS');assert.deepEqual(facts.checks.find(row=>row.kind==='command').proof,{command:'Node.js',exitCode:code});
  assert.deepEqual(facts.completion,[{label:criteria[0],status:'NOT_RUN'}]);assert.deepEqual(f.r.project(f.project.id).workflow,grant);assert.equal(f.workers.length,1);
  await f.wait(()=>f.durable().plans?.some(v=>v.id===p.id&&v.checks?.status===facts.status));
  assert.deepEqual(f.durable().plans.find(v=>v.id===p.id).workflow.completionCriteria,criteria);
 }
});
test('completion criteria accept labels only and invalid IPC or internal requests cannot start a worker',async t=>{
 const validate=require('../security.cjs').validateAction,f=await fixture(t);
 for(const completionCriteria of [null,Array(1),[{label:'check',status:'PASS'}],['check','check'],['a','b','c','d'],['a\nb'],['x'.repeat(161)]]){
  assert.throws(()=>validate('local.workflow.start',{projectId:f.project.id,text:'test',preferred:'codex',expectedGrantId:'grant',completionCriteria}));
  await assert.rejects(f.start({completionCriteria}),/완료 기준/);
 }
 assert.equal(f.workers.length,0);assert.equal(f.r.composition.list().length,0);
 assert.doesNotThrow(()=>validate('local.workflow.start',{projectId:f.project.id,text:'test',preferred:'codex',expectedGrantId:'grant',completionCriteria:['check']}));
});
test('completion links reuse the approved contract and cannot authorize or fabricate a check',async t=>{
 const f=await fixture(t),validate=require('../security.cjs').validateAction;
 const completionCriteria=['Check command','Review manually','Verify file scope'];
 for(const completionChecks of [['command'],['command',null,{status:'PASS'}],['command',null,'remote'],[,'command','change_scope']]){
  assert.throws(()=>validate('local.workflow.start',{projectId:f.project.id,text:'test',preferred:'codex',expectedGrantId:'grant',completionCriteria,completionChecks}));
  await assert.rejects(f.start({completionCriteria,completionChecks}),/검사 연결/);
 }
 await f.configure({maxInitialRequests:1,maxRework:0,testArgv:[process.execPath,'-e','process.exit(1)']});
 const grant=structuredClone(f.r.project(f.project.id).workflow),completionChecks=['command',null,'change_scope'];
 const p=f.r.composition.plan((await f.start({completionCriteria,completionChecks,allowedChanges:[]})).id);
 await f.wait(()=>f.workers.length===1);await finish(f,0,text(p,'one'));await f.wait(()=>p.checks.status==='FAIL');
 const view=()=>f.r.view().plans.find(v=>v.id===p.id),facts=()=>report.facts(view());
 assert.deepEqual(facts().completion.map(r=>r.status),['FAIL','NOT_RUN','PASS']);
 assert.deepEqual(facts().completion[2].checks[0].proof,{changed:0,violations:0});
 assert.deepEqual(p.checks.contract.criteria.map(c=>c.kind),['command','change_scope']);
 assert.equal(p.workflow.completionCheckBinding.contractHash,p.checks.approval.contractHash);
 assert.deepEqual(f.r.project(f.project.id).workflow,grant);assert.equal(f.workers.length,1);
 await f.wait(()=>f.durable().plans?.find(v=>v.id===p.id)?.checks?.status==='FAIL');
 assert.deepEqual(f.durable().plans.find(v=>v.id===p.id).workflow.completionCheckBinding,p.workflow.completionCheckBinding);
 assert.equal(Object.hasOwn(f.durable().plans.find(v=>v.id===p.id),'completionCheckApproval'),false);
 p.workflow.completionCriteria[2]='Altered after approval';
 p.completionCheckApproval=report.completionCheckStamp(p);
 assert.equal(facts().completion[2].status,'NOT_RUN');
});
test('a requested link without a configured check leaves the criterion unchecked and grants untouched',async t=>{
 const f=await fixture(t);await f.configure({maxInitialRequests:1,maxRework:0});
 const grant=structuredClone(f.r.project(f.project.id).workflow);
 const p=f.r.composition.plan((await f.start({completionCriteria:['Check data'],completionChecks:['command']})).id);
 await f.wait(()=>f.workers.length===1);await finish(f,0,text(p,'one'));await settle(f,p);
 assert.equal(p.workflow.completionCheckBinding,undefined);
 assert.deepEqual(report.facts(p).completion,[{label:'Check data',status:'NOT_RUN'}]);
 assert.deepEqual(p.checks.contract.criteria.map(c=>c.kind),['manual']);
 assert.deepEqual(f.r.project(f.project.id).workflow,grant);assert.equal(f.workers.length,1);
});
test('the existing allowed rework keeps the final report format and only its new bound response becomes current',async t=>{
 const fs=require('node:fs/promises'),f=await fixture(t);await f.configure({maxInitialRequests:1,maxRework:1,testArgv:[process.execPath,'-e','if(!require("fs").existsSync("ready.txt"))process.exit(1)']});const p=f.r.composition.plan((await f.start({allowedChanges:['ready.txt']})).id);await f.wait(()=>f.workers.length===1);await finish(f,0,text(p,'one'));await f.wait(()=>f.workers.length===2);assert.equal(report.select(p,executions(f.r.data,p)),null);assert.match(f.workers[1].sent[0].text,/VORUVI_FINAL_REPORT_V1/);await fs.writeFile(f.dir+'/ready.txt','SYNTHETIC ready');await finish(f,1,text(p,'one').replace('전체 요청을 정리했어요.','수정 후 전체 결과를 정리했어요.'));await f.wait(()=>p.checks.status==='PASS'&&p.tasks[0].result);const current=report.select(p,executions(f.r.data,p));assert.match(current.content.summary,/수정 후/);assert.equal(p.tasks[0].attempts.length,1);assert.equal(f.workers.length,2);
});

test('capability-gap workflow drafts are preserved and gain a reporter after a valid role is saved',async t=>{const f=await fixture(t),original=f.r.store;f.r.store=async(a,p)=>{const v=await original(a,p);if(a==='composition.preview'){v.tasks=[];v.gaps=['missing role'];}return v;};await f.configure();const p=f.r.composition.plan((await f.start()).id);assert.equal(p.state,'DRAFT');assert.equal(p.reporting,undefined);assert.equal(f.workers.length,0);const sample=(await original('composition.preview',{instruction:'scoped fix'})).tasks;await f.r.composition.save({planId:p.id,version:p.version,tasks:sample});assert.equal(p.reporting.taskId,'one');});
test('parallel workspaces retain merge isolation while the existing last role waits for recorded result data',async t=>{const f=await fixture(t),original=f.r.store;f.r.store=async(a,p)=>{const v=await original(a,p);if(a==='composition.preview'){v.tasks[0].workspace='isolated-1';v.tasks.push({...v.tasks[0],id:'two',workspace:'isolated-2',dependsOn:[]});}if(a==='composition.validate'){const {execFileSync}=require('node:child_process'),path=require('node:path'),roles=(await original('composition.catalog',{})).roles;const validate=tasks=>JSON.parse(execFileSync(path.resolve(__dirname,'../../.venv/Scripts/python.exe'),['-B','-c','import json,sys;from supervisor.local_composition import validate_tasks;print(json.dumps(validate_tasks(*json.load(sys.stdin))))'],{cwd:path.resolve(__dirname,'../..'),input:JSON.stringify([tasks,p.required,roles,p.providers]),encoding:'utf8',windowsHide:true}));v.tasks=validate(p.tasks);if(p.tasks.length===2)assert.throws(()=>validate(p.tasks.map((task,i)=>({...task,dependsOn:i?[p.tasks[0].id]:[]}))));}return v;};await f.configure({maxInitialRequests:2,maxRework:0});const git=f.r.git.bind(f.r);f.r.git=async(cwd,args)=>args.includes('rev-parse')?'SYNTHETIC-HEAD':git(cwd,args);const binding=f.r.composition.binding;f.r.composition.binding=async(p,workspace)=>{p.bindings[workspace]=f.dir;return f.dir;};const preview=f.r.composition.preview.bind(f.r.composition);f.r.composition.preview=async p=>({...await preview(p),git:true,head:'SYNTHETIC-HEAD'});const p=f.r.composition.plan((await f.start()).id);await f.wait(()=>f.workers.length===1);await finish(f,0,'recorded backend work');await f.wait(()=>f.workers.length===2);assert.match(f.workers[1].sent[0].text,/recorded backend work/);assert.equal(p.tasks[1].workspace,'isolated-2');assert.deepEqual(p.tasks[1].dependsOn,[]);await finish(f,1,text(p,'two'));await settle(f,p);assert.ok(report.select(p,executions(f.r.data,p)));const state=f.r.view();assert.equal(state.plans.find(x=>x.id===p.id).finalReportSources.valid,true);p.tasks[0].result.summary='later changed source';assert.equal(f.r.view().plans.find(x=>x.id===p.id).finalReportSources.valid,false);assert.equal(report.select(p,executions(f.r.data,p)),null);});
