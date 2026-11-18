const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const {fixture,checks}=require('./final-report-fixture.cjs');
function setup(){
 const root={markdownit:require('markdown-it')};for(const name of ['model.js','local-conversations.js','local-final-report.js','local-markdown.js','local-team.js','local-product.js','local-task.js','local-view.js','local-workflow.js'])vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../renderer',name),'utf8'),{globalThis:root,URL,console});
 const {p}=fixture();checks(p,'NOT_RUN');const sessions=p.tasks.map(t=>({id:t.sessionId,projectId:p.projectId,provider:t.provider,planId:p.id,planTaskId:t.id,runId:t.runId,state:'COMPLETED',messages:[{id:'m-'+t.id,role:'assistant',runId:t.runId,text:t.result?.summary||''}],logs:[]}));
 return {root,p,s:{localProjectId:p.projectId,local:{plans:[p],sessions,projects:[{id:p.projectId,name:'Synthetic',path:'C:/SYNTHETIC'}],providers:[]}}};
}
test('closed process previews only assigned teammates and retains their complete attributed history',()=>{
 const {root,p,s}=setup(),before=JSON.stringify(s.local),html=root.SupervisorWorkflow.page(s,p),summary=html.match(/<details class="workflow-process"[^>]*><summary>([\s\S]*?)<\/summary>/);
 assert.ok(summary);assert.doesNotMatch(summary[0],/<details[^>]*\sopen/);assert.match(summary[1],/workflow-team-preview/);assert.match(summary[1],/Ari/);assert.match(summary[1],/Lumi/);assert.doesNotMatch(summary[1],/Noa|Kai|Ria/);
 assert.equal((summary[1].match(/class="team-avatar"/g)||[]).length,2);assert.match(html,/agent-process/);assert.equal(JSON.stringify(s.local),before);
});
test('process summary separates completed responses from verification and follows current verification transitions',()=>{
 const {root,p,s}=setup();let html=root.SupervisorWorkflow.page(s,p);assert.match(html,/data-process-check="NOT_RUN"/);assert.doesNotMatch(html.match(/class="workflow-process-state"[^>]*>(.*?)<\/span>/)?.[1]||'',/검사 통과|검증 통과/);
 checks(p,'FAIL');html=root.SupervisorWorkflow.page(s,p);assert.match(html,/data-process-check="FAIL"/);
 checks(p);s.localFreshness={phase:'CHECKING'};html=root.SupervisorWorkflow.page(s,p);assert.match(html,/data-process-check="CHECKING"/);
});
test('many assigned teammates get a bounded visual preview with all names still accessible',()=>{
 const {root,p,s}=setup();for(let i=0;i<6;i++)p.tasks.push({...p.tasks[0],id:'extra-'+i,sessionId:null,runId:null,agentId:'test-engineer',status:'WAITING'});
 const html=root.SupervisorWorkflow.page(s,p),summary=html.match(/<details class="workflow-process"[^>]*><summary>([\s\S]*?)<\/summary>/)[1];
 assert.equal((summary.match(/class="team-avatar"/g)||[]).length,3);assert.match(summary,/\+5/);assert.match(summary,/Noa 6/);assert.match(summary,/8명/);
});
