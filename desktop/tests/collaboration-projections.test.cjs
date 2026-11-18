const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
function load(){const root={};for(const name of ['model.js','local-conversations.js','local-team.js','local-final-report.js','local-readable.js','local-brain.js','local-workflow.js'])vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../renderer',name),'utf8'),{globalThis:root});return root;}
function state(p){return {localProjectId:'project',local:{projects:[{id:'project',path:'C:/TEST'}],plans:[p],sessions:p.tasks.map(t=>({id:t.sessionId,projectId:'project',planId:p.id,planTaskId:t.id,runId:t.runId,state:'COMPLETED',messages:[],logs:[]}))},composition:{planId:p.id},localFreshness:{phase:'READY'}};}

test('completion shows named actual checks outside disclosure without promoting unchecked work',()=>{
 const root=load(),{p}=require('./final-report-fixture.cjs').fixture();require('./final-report-fixture.cjs').checks(p,'NOT_RUN');p.workflow={};const s=state(p),before=JSON.stringify(s.local),html=root.SupervisorWorkflow.page(s,p);
 assert.match(html,/data-testid="completion-check-preview"/);assert.ok(html.indexOf('a 공개 검사')<html.indexOf('<details class="final-check-list"'));assert.match(html,/data-host-check-state="NOT_RUN"/);assert.equal(JSON.stringify(s.local),before);
});
test('named checks downgrade passing evidence when current file freshness is unavailable',()=>{
 const root=load(),{p}=require('./final-report-fixture.cjs').fixture();require('./final-report-fixture.cjs').checks(p,'PASS');p.workflow={};const s=state(p);s.localFreshness={phase:'CHECKING'};const html=root.SupervisorWorkflow.page(s,p);assert.match(html,/data-host-check-state="CHECKING"/);assert.match(html,/data-check-preview-state="CHECKING"/);assert.doesNotMatch(html,/<li[^>]*data-check-preview-state="PASS"/);
});
function knowledge(){const root=load(),{p}=require('./final-report-fixture.cjs').fixture(),s=state(p),v=s.local.sessions[0],t=p.tasks[0];t.brain={selectionId:'selected',phase:'initial',items:[{candidateId:'k',title:'Original rule <script>',revisionHash:'hash',knowledgeStatus:'USER_PROVIDED'}],inclusion:{selectionId:'selected',runId:v.runId,phase:'initial',candidateIds:['k']}};return {root,s,v,t};}
test('knowledge summary confirms only exact-run inclusion and offers an exact source link',()=>{
 const {root,s,v}=knowledge(),before=JSON.stringify(s.local),html=root.SupervisorBrain.summary(s,v);assert.match(html,/전달 확인된 지식 1개/);assert.match(html,/data-action="brain-source-open"/);assert.match(html,/data-value="k"/);assert.match(html,/Original rule &lt;script&gt;/);assert.equal(JSON.stringify(s.local),before);
});
test('missing or mismatched knowledge receipts cannot claim transmission or offer a stale source action',()=>{
 for(const mutate of [t=>delete t.brain.inclusion,t=>t.brain.inclusion.runId='old',t=>t.brain.inclusion.selectionId='old',t=>t.brain.inclusion.phase='rework',t=>t.brain.inclusion.candidateIds=['unknown'],t=>t.runId='new']){const {root,s,v,t}=knowledge();mutate(t);const html=root.SupervisorBrain.summary(s,v);assert.doesNotMatch(html,/전달 확인된 지식 1개|data-action="brain-source-open"/);assert.match(html,/전달 확인 안 됨/);}
});
test('companion prioritizes pending work before truncating the read-only preview',()=>{
 const {projectCompanion}=require('../companion-projection.cjs'),snapshot={projects:[{id:'p',name:'P'}],plans:[],sessions:Array.from({length:21},(_,i)=>({id:String(i),projectId:'p',state:i===20?'FAILED':'COMPLETED'}))},before=JSON.stringify(snapshot),out=projectCompanion(snapshot,{projectIds:['p']});assert.equal(out.items[0].id,'20');assert.equal(out.items[0].needsAttention,true);assert.equal(out.items.length,20);assert.equal(out.remaining,1);assert.equal(out.transport,'NOT_CONNECTED');assert.deepEqual(out.actions,[]);assert.equal(JSON.stringify(snapshot),before);
});
