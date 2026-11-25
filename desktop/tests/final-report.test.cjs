const test=require('node:test'),assert=require('node:assert/strict'),report=require('../renderer/local-final-report.js');
const {fixture,checks}=require('./final-report-fixture.cjs');
test('a deferred setup placeholder is not shown as a project check or evidence',()=>{
 const {p}=fixture();checks(p,'INCONCLUSIVE');p.workflow={verificationDeferred:true,completionCriteria:['Manual review']};
 p.checks.contract.criteria.forEach((criterion,i)=>{
  criterion.id='auto-'+(i+1);criterion.kind='manual';
  const {assessment,evidence}=p.checks.tasks[criterion.taskId].current;
  assessment.rows[0].criterionId=criterion.id;
  Object.assign(evidence[0],{criterionId:criterion.id,evidenceType:'manual',status:'INCONCLUSIVE',result:{reason:'No check configured'}});
 });
 const facts=report.facts(p);
 assert.equal(facts.status,'NOT_RUN');
 assert.deepEqual(facts.checks,[]);
 assert.deepEqual(facts.completion,[{label:'Manual review',status:'NOT_RUN'}]);
 assert.ok(p.checks.tasks.a.current.evidence.length,'stored record is retained');
});
test('a linked criterion uses current evidence for its sealed checks only',()=>{
 const {p}=fixture();checks(p);
 p.workflow={completionCriteria:['Check login','Needs manual review'],completionCheckBinding:{contractHash:'contract',checks:['command',null]}};
 p.completionCheckApproval=report.completionCheckStamp(p);
 for(const record of Object.values(p.checks.tasks))Object.assign(record.current.evidence[0],{evidenceType:'command',status:'PASS',result:{exitCode:0}});
 const result=()=>report.facts(p).completion[0];
 assert.equal(result().status,'PASS');
 assert.deepEqual(result().checks.map(row=>row.proof.exitCode),[0,0]);
 assert.equal(report.facts(p).completion[1].status,'NOT_RUN');
 const a=p.checks.tasks.a,b=p.checks.tasks.b;
 b.current.assessment.rows[0].status='FAIL';Object.assign(b.current.evidence[0],{status:'FAIL',result:{exitCode:1}});
 assert.equal(result().status,'FAIL');assert.equal(result().checks[1].proof.exitCode,1);
 assert.equal(report.facts(p,{phase:'CHECKING'}).completion[0].status,'CHECKING');
 b.current.assessment.rows[0].status='PASS';Object.assign(b.current.evidence[0],{status:'PASS',result:{exitCode:0}});
 a.checkedRunId='outdated';assert.equal(result().status,'STALE');assert.equal(result().checks[0].proof,null);
 a.checkedRunId='ra';delete b.current.evidence[0].result;assert.equal(result().status,'INCONCLUSIVE');
 p.workflow.completionCriteria[0]='Another criterion';assert.equal(result().status,'NOT_RUN');
 p.workflow.completionCriteria[0]='Check login';
 p.workflow.completionCheckBinding.contractHash='another-contract';assert.deepEqual(result(),{label:'Check login',status:'NOT_RUN'});
});
test('criteria expose only current host evidence and keep user outcomes unchecked',()=>{
 const {p}=fixture();checks(p);p.workflow={completionCriteria:['기존 로그인 유지']};
 const r=p.checks.tasks.a;r.current.sourceFingerprint='file-state';Object.assign(r.current.evidence[0],{evidenceType:'command',status:'PASS',sourceFingerprint:'file-state',result:{exitCode:0,stdout:'private output',argv:['private argument']}});
 const current=report.facts(p);assert.deepEqual(current.completion,[{label:'기존 로그인 유지',status:'NOT_RUN'}]);assert.deepEqual(current.checks[0].proof,{exitCode:0});
 assert.equal(report.facts(p,{phase:'CHECKING'}).checks[0].proof,null);
 r.status='BLOCKED';assert.equal(report.facts(p).checks[0].proof,null);r.status='PASS';
 r.current.evidence[0].sourceFingerprint='old';assert.equal(report.facts(p).checks[0].status,'INCONCLUSIVE');assert.equal(report.facts(p).checks[0].proof,null);
 p.checks.approval.planVersion=1;assert.ok(report.facts(p).checks.every(row=>row.status==='NOT_RUN'));
});
test('contradictory change-scope evidence cannot satisfy a linked criterion',()=>{
 const {p}=fixture();checks(p);
 p.workflow={completionCriteria:['Keep changes within scope'],completionCheckBinding:{contractHash:'contract',checks:['change_scope']}};
 p.completionCheckApproval=report.completionCheckStamp(p);
 for(const check of p.checks.contract.criteria)check.kind='change_scope';
 for(const r of Object.values(p.checks.tasks))Object.assign(r.current.evidence[0],{evidenceType:'change_scope',status:'PASS',result:{code:'IN_SCOPE',changes:[],violations:[]}});
 assert.equal(report.facts(p).completion[0].status,'PASS');
 p.checks.tasks.a.current.evidence[0].result.code='OUTSIDE_TASK_SCOPE';
 assert.equal(report.facts(p).completion[0].status,'INCONCLUSIVE');
});
test('check display names never expose arbitrary program paths or args',()=>{
 assert.equal(report.checkName(['C:\\private\\node.exe','--test','SECRET_FILE']),'node --test');
 assert.equal(report.checkName(['C:\\private\\npm.cmd','test']),'npm test');
 assert.equal(report.checkName(['secret-cli','--token=SECRET']),null);
});
test('the last existing terminal role consolidates all roles without adding Agents, changing workspaces or touching input tasks',()=>{const tasks=[{id:'a',provider:'codex',workspace:'one',dependsOn:['b']},{id:'b',provider:'codex',workspace:'two',dependsOn:[]},{id:'c',provider:'claude',workspace:'three',dependsOn:[]}],before=JSON.stringify(tasks),out=report.arrange(tasks);assert.equal(out.tasks.length,3);assert.equal(out.reporting.taskId,'c');assert.deepEqual(out.tasks[2].dependsOn,[]);assert.deepEqual(out.reporting.sourceTaskIds,['a','b']);assert.deepEqual(report.dependencies(out,out.tasks[2]),['a','b']);assert.equal(out.tasks[0].workspace,'one');assert.equal(JSON.stringify(tasks),before);assert.throws(()=>report.arrange([{id:'a',dependsOn:['b']},{id:'b',dependsOn:['a']}]),/구성|순환/);});
test('the bounded source handoff includes every earlier role as data and never truncates JSON midway',()=>{const {p}=fixture();p.tasks=Array.from({length:12},(_,i)=>({id:'t'+i,role:'role',dependsOn:[],result:{summary:'quote"\\\n'.repeat(9000),files:['x'.repeat(2000)]}}));Object.assign(p,report.arrange(p.tasks));const text=report.sources(p),data=JSON.parse(text);assert.ok(text.length<=16000);assert.equal(data.length,11);assert.ok(data.every(d=>d.truncated));assert.deepEqual(data.map(d=>d.taskId),p.tasks.slice(0,-1).map(t=>t.id));});
test('only one bounded valid source-bound envelope is accepted and verification authority cannot come from model JSON',()=>{const {p,body,text}=fixture();assert.deepEqual(report.parse(text,p),body);assert.deepEqual(report.parse('Earlier commentary\n'+text,p),body);for(const source of [text+text,report.OPEN+'{}'+report.CLOSE,report.OPEN+JSON.stringify({...body,verification:'PASS'})+report.CLOSE,report.OPEN+JSON.stringify({...body,planId:'foreign'})+report.CLOSE,report.OPEN+JSON.stringify({...body,planVersion:1})+report.CLOSE,report.OPEN+JSON.stringify({...body,coveredTaskIds:['a']})+report.CLOSE,report.OPEN+JSON.stringify({...body,summary:'x'.repeat(9000)})+report.CLOSE])assert.equal(report.parse(source,p),null);});
test('a final report is selected only from the current declared reporter run and survives JSON restoration',()=>{const {p}=fixture(),t=p.tasks[1],v={id:'sb',projectId:'project',planId:'p',planTaskId:'b',runId:'rb',state:'COMPLETED'};const rows=[{task:t,session:v,runId:'rb',result:t.result,historical:false}];assert.ok(report.select(p,rows));assert.ok(report.select(JSON.parse(JSON.stringify(p)),JSON.parse(JSON.stringify(rows))));v.runId='new';assert.equal(report.select(p,rows),null);v.runId='rb';rows[0].historical=true;assert.equal(report.select(p,rows),null);});
test('model reports cannot create independent PASS; fresh host evidence is required and scope absence stays explicit',()=>{const {p}=fixture();assert.equal(report.facts(p).status,'NOT_RUN');checks(p);assert.equal(report.facts(p).status,'PASS');assert.equal(report.facts(p).scope,'NOT_RUN');p.checks.tasks.a.checkedRunId='old';assert.equal(report.facts(p).status,'STALE');checks(p);p.checks.tasks.b.current.evidence=[];assert.equal(report.facts(p).status,'INCONCLUSIVE');checks(p,'FAIL');assert.equal(report.facts(p).status,'FAIL');delete p.tasks[1].runId;assert.equal(report.facts(p).checks.find(r=>r.taskId==='b').status,'NOT_RUN');p.tasks[1].runId='rb';p.checks.tasks.b.phase='VERIFYING';assert.equal(report.facts(p).status,'VERIFYING');});


test('a final summary is invalid after an upstream result changes, but independent verification updates do not rewrite its inputs',()=>{const {p}=fixture(),t=p.tasks[1],row={task:t,session:{id:t.sessionId,projectId:p.projectId,planId:p.id,planTaskId:t.id,runId:t.runId,state:'COMPLETED'},runId:t.runId,result:t.result};assert.ok(report.select(p,[row]));p.tasks[0].result.verification='STALE';assert.ok(report.select(p,[row]));p.tasks[0].result.summary='changed in same run';assert.equal(report.select(p,[row]),null);});
