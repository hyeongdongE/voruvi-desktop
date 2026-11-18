const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
function fixture(){
 const root={markdownit:require('markdown-it')};
 for(const name of ['model.js','local-conversations.js','local-markdown.js','local-team.js','local-view.js','local-workflow.js'])vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../renderer',name),'utf8'),{globalThis:root,URL});
 const p={id:'plan',projectId:'project',version:1,approval:{hash:'approved'},goal:'API와 화면 연결',state:'COMPLETED',tasks:[
  {id:'backend',agentId:'backend-implementer',scope:'API 응답 수정',sessionId:'sa',runId:'ra',status:'COMPLETED',dependsOn:[]},
  {id:'frontend',agentId:'frontend-implementer',scope:'화면 연결',sessionId:'sb',runId:'rb',status:'COMPLETED',dependsOn:['backend']}
 ],collaboration:{questions:[{id:'question',planVersion:1,approvalHash:'approved',fromTaskId:'frontend',fromSessionId:'sb',fromRunId:'rb',toTaskId:'backend',toSessionId:'sa',toRunId:'ra',question:'오류 문구는 어떤 필드인가요?',answer:'error.message를 사용해 주세요.',status:'ANSWERED',createdAt:'2026-10-25T00:00:01Z'}]}};
 const sessions=p.tasks.map(t=>({id:t.sessionId,projectId:p.projectId,planId:p.id,planTaskId:t.id,provider:t.id==='backend'?'codex':'claude',runId:t.runId,state:'COMPLETED',cwd:'C:/TEST',messages:[{id:'u'+t.id,role:'user',text:p.goal},{id:'a'+t.id,role:'assistant',text:'구현 응답'}],logs:[]}));
 const s={localProjectId:p.projectId,localSessionId:'sb',local:{projects:[{id:p.projectId,name:'테스트',path:'C:/TEST'}],providers:[],sessions,plans:[p]}};
 return {root,p,s,team:root.SupervisorTeam};
}
test('ordinary conversation shows observed peer question and answer without navigating to a plan',()=>{
 const {root,s}=fixture(),html=root.SupervisorLocalView.page(s);
 assert.match(html,/class="team-chat"/);assert.match(html,/Lumi → Ari/);assert.match(html,/오류 문구는 어떤 필드인가요/);assert.match(html,/Ari → Lumi/);assert.match(html,/error.message/);
 assert.ok(html.indexOf('class="team-chat"')>html.indexOf('data-testid="local-messages"'));assert.ok(html.indexOf('class="team-chat"')<html.indexOf('class="local-composer"'));
});
test('workflow conversation lists each coordination record once outside teammate cards',()=>{
 const {root,s,p}=fixture();p.workflow={};const html=root.SupervisorWorkflow.page(s,p);
 assert.equal((html.match(/data-team-record="question"/g)||[]).length,1);assert.doesNotMatch(html,/class="team-coordination"/);
});
test('long plain-text excerpts stay short while full text and execution provenance are folded and escaped',()=>{
 const {team,s,p}=fixture(),q=p.collaboration.questions[0];q.question='<script>bad()</script> '+'규칙 '.repeat(300);q.answer='답변 '.repeat(500);
 const before=JSON.stringify({s,p}),html=team.conversation(s,p);
 assert.match(html,/…/);assert.match(html,/&lt;script&gt;/);assert.doesNotMatch(html,/<script>|<details[^>]*\sopen(?:\s|>)/);assert.match(html,/data-disclosure=/);assert.match(html,/approved|ra/);
 assert.equal(JSON.stringify({s,p}),before);
});
test('waiting, closed and recorded-context messages never invent a peer reply',()=>{
 const {team,s,p}=fixture(),q=p.collaboration.questions[0];delete q.answer;
 for(const [status,label] of [['QUEUED','답변 대기'],['CLOSED','답변 없이 종료'],['EXPIRED','응답 기한 만료'],['CONTEXT_PROVIDED','저장된 결과 참고']]){q.status=status;const html=team.conversation(s,p);assert.match(html,new RegExp(label));assert.doesNotMatch(html,/Ari → Lumi/);}
});
test('conversation records require matching project plan approval and both task-session-runs',()=>{
 for(const mutate of [({s})=>s.localProjectId='other',({p})=>p.approval.hash='other',({p})=>p.version++,({s})=>s.local.sessions[0].projectId='other',({s})=>s.local.sessions[0].planId='other',({s})=>s.local.sessions[0].runId='other',({p})=>p.tasks[0].runId='other']){const f=fixture();mutate(f);assert.equal(f.team.conversation(f.s,f.p),'');}
 const {root,s}=fixture();s.local.sessions[1].runId='continuation';assert.doesNotMatch(root.SupervisorLocalView.page(s),/class="team-chat"/);
});
test('handoff is attributed to a run-bound source receipt, never to a dependency alone or a later result',()=>{
 const {team,s,p}=fixture();p.collaboration.questions=[];const target=p.tasks[1],source=p.tasks[0];
 assert.equal(team.conversation(s,p),'');target.handoff={runId:'rb',sourceTaskIds:['backend'],sources:[{taskId:'backend',sessionId:'sa',runId:'ra',resultHash:'original-hash',verification:'NOT_RUN'}],sentAt:'2026-10-25T00:00:00Z'};
 source.result={runId:'new-result',summary:'LATER_RESULT_NOT_TRANSFERRED'};let html=team.conversation(s,p);
 assert.match(html,/Ari → Lumi/);assert.match(html,/作業|작업 인계/);assert.match(html,/API 응답 수정/);assert.doesNotMatch(html,/LATER_RESULT_NOT_TRANSFERRED/);assert.match(html,/original-hash/);
 target.handoff.sources[0].runId='stale';assert.equal(team.conversation(s,p),'');
});
test('session conversation filters unrelated assignments and rendering is stable after JSON restoration',()=>{
 const {team,s,p}=fixture();const third={id:'test',agentId:'test-engineer',sessionId:'sc',runId:'rc'};p.tasks.push(third);s.local.sessions.push({id:'sc',projectId:'project',planId:'plan',planTaskId:'test',runId:'rc'});
 assert.equal(team.conversation(s,p,{sessionId:'sc'}),'');const html=team.conversation(s,p,{sessionId:'sb'}),copy=JSON.parse(JSON.stringify({s,p}));assert.equal(team.conversation(copy.s,copy.p,{sessionId:'sb'}),html);
});
test('archived conversation retains a recorded old answer and handoff after a bound rework, without replaying it as a current reply',()=>{
 const {team,s,p}=fixture(),task=p.tasks[0],v=s.local.sessions[0],q=p.collaboration.questions[0];task.attempts=[{sessionId:'sa',runId:'ra'}];task.runId=v.runId='repair';v.messages.push({id:'old-proof',runId:'ra',role:'assistant',text:'recorded response'});q.status='STALE';q.answeredAt='2026-10-25T00:00:02Z';p.tasks[1].handoff={runId:'rb',sourceTaskIds:['backend'],sources:[{taskId:'backend',sessionId:'sa',runId:'ra',resultHash:'original-result'}],sentAt:'2026-10-25T00:00:03Z'};
 assert.equal(team.conversation(s,p),'');const html=team.conversation(s,p,{archive:true});assert.match(html,/이전 답변/);assert.match(html,/error.message/);assert.match(html,/작업 인계/);v.messages=[];assert.equal(team.conversation(s,p,{archive:true}),'');
});

// Agent-specific work history is closed above the actual primary response.
test('completed workflow shows only its real final sink response while profiles and original replies are folded above it',()=>{
 const {root,s,p}=fixture();s.local.sessions[0].messages.at(-1).text='BACKEND_ORIGINAL';s.local.sessions[1].messages.at(-1).text='FINAL_SCREEN_REPLY';const html=root.SupervisorWorkflow.page(s,p),answer=html.match(/<article class="local-message local-agent workflow-answer"[\s\S]*?<\/article>/)?.[0];
 assert.ok(answer);assert.match(answer,/FINAL_SCREEN_REPLY/);assert.doesNotMatch(answer,/BACKEND_ORIGINAL/);assert.match(html,/BACKEND_ORIGINAL/);assert.equal((html.match(/class="agent-process"/g)||[]).length,2);assert.ok(html.indexOf('class="workflow-process"')<html.indexOf('class="local-message local-agent workflow-answer"'));assert.doesNotMatch(html,/<details class="workflow-process"[^>]*\sopen/);assert.match(html,/data-check-code="NOT_RUN">Voruvi 독립 검증 · /);assert.equal((html.match(/data-team-record="question"/g)||[]).length,1);
});
test('running work stays in the closed profile timeline and never shows an intermediate response as final',()=>{
 const {root,s,p}=fixture();p.state='RUNNING';p.tasks[1].status='RUNNING';s.local.sessions[1].state='RUNNING';const html=root.SupervisorWorkflow.page(s,p);assert.doesNotMatch(html,/data-primary-response/);assert.match(html,/class="workflow-process"/);assert.match(html,/class="agent-process"/);assert.doesNotMatch(html,/<details class="workflow-process"[^>]*\sopen/);
});
test('each profile only renders its bound run logs and tool status; long raw output remains escaped in a step disclosure',()=>{
 const {root,s,p}=fixture(),v=s.local.sessions[0];v.logs=[{runId:'ra',at:'2026-10-26T01:00:00Z',text:'commandExecution: node --test\n<script>unsafe</script>\n'+('output line\n'.repeat(40))},{runId:'foreign-run',text:'FOREIGN_SECRET'}];v.usageRuns=[{runId:'ra',diagnostics:{events:[{stage:'TOOL',boundary:'COMPLETED',operation:'COMMAND',status:'failed',exitCode:1,sessionId:'sa',taskId:'backend',projectId:'project',at:'2026-10-26T01:00:01Z'}]}}];const html=root.SupervisorWorkflow.page(s,p);assert.match(html,/commandExecution: node --test/);assert.match(html,/&lt;script&gt;unsafe/);assert.doesNotMatch(html,/<script>|FOREIGN_SECRET/);assert.match(html,/종료 코드 1/);assert.match(html,/class="agent-step"/);assert.match(html,/43줄/);assert.doesNotMatch(html,/도구.*PASS/);
});
test('parallel completion uses an attributed recent reply, never an invented integrated final answer',()=>{
 const {root,s,p}=fixture();p.tasks[1].dependsOn=[];s.local.sessions[0].endedAt='2026-10-26T01:00:03Z';s.local.sessions[1].endedAt='2026-10-26T01:00:02Z';s.local.sessions[0].messages.at(-1).text='LATEST_BACKEND';const html=root.SupervisorWorkflow.page(s,p),answer=html.match(/<article class="local-message local-agent workflow-answer"[\s\S]*?<\/article>/)[0];assert.match(answer,/LATEST_BACKEND/);assert.match(answer,/최근 팀원 응답/);assert.doesNotMatch(answer,/종합|검증 완료/);
});
test('foreign diagnostics and ambiguous unbound legacy logs cannot appear inside a profile',()=>{
 const {root,s,p}=fixture(),v=s.local.sessions[0];v.logs=[{text:'UNBOUND_PRIVATE'}];v.usageRuns=[{runId:'ra',diagnostics:{events:[{stage:'TOOL',boundary:'COMPLETED',status:'failed',operation:'SECRET_FOREIGN',sessionId:'other',projectId:'foreign',taskId:'backend'}]}}];const before=JSON.stringify(s.local),html=root.SupervisorWorkflow.page(s,p);assert.doesNotMatch(html,/UNBOUND_PRIVATE|SECRET_FOREIGN/);assert.equal(JSON.stringify(s.local),before);
});

test('reused-session legacy replies without run identity stay accessible but cannot become the new final reply',()=>{
 const {root,s,p}=fixture(),v=s.local.sessions[1];v.usageRuns=[{runId:'older'},{runId:'rb'}];v.messages=[{id:'old-unbound',role:'assistant',text:'LEGACY_UNBOUND_REPLY'}];const html=root.SupervisorWorkflow.page(s,p),answer=html.match(/<article class="local-message local-agent workflow-answer"[\s\S]*?<\/article>/)?.[0]||'';assert.doesNotMatch(answer,/LEGACY_UNBOUND_REPLY/);assert.match(html,/LEGACY_UNBOUND_REPLY/);assert.match(html,/실행 회차 미확인/);
});
test('rework in progress cannot display a previous answer as the current final reply',()=>{
 const {root,s,p}=fixture();p.checks={tasks:{frontend:{phase:'REWORKING'}},status:'INCONCLUSIVE'};const html=root.SupervisorWorkflow.page(s,p);assert.doesNotMatch(html,/data-primary-response/);assert.match(html,/자동 재작업 중/);
});
