const test=require('node:test'),assert=require('node:assert/strict');
const {lineage,groups,executions}=require('../renderer/local-conversations.js');
const root=()=>({id:'root',projectId:'p',goal:'동일한 제목',tasks:[{id:'a',sessionId:'s1'},{id:'b',sessionId:'s2'}]});
test('handoffs keep one conversation and retain the provider-local sessions',()=>{
 const source={id:'a',projectId:'p',provider:'codex',cwd:'C:/test',state:'COMPLETED'},target={id:'b',projectId:'p',provider:'claude',cwd:'C:/test',handoff:{sessionId:'a'}};
 const before=structuredClone([source,target]),rows=groups({sessions:[source,target]},'p');
 assert.equal(rows.length,1);assert.equal(rows[0].id,'a');assert.equal(rows[0].session.id,'b');assert.deepEqual(rows[0].handoffSessions.map(s=>s.id),['a','b']);assert.deepEqual([source,target],before);
 for(const bad of [{...target,cwd:'C:/other'},{...target,provider:'codex'},{...target,projectId:'other'}])assert.equal(groups({sessions:[source,bad]},'p').find(g=>g.id==='a').session.id,'a');
 const cycle={...source,handoff:{sessionId:'b'}};
 assert.equal(groups({sessions:[cycle,target]},'p').length,2);
});
test('one legacy plan groups its actual agent sessions without altering any original data',()=>{
 const p=root(),data={plans:[p],sessions:[{id:'s1',projectId:'p',planId:'root',planTaskId:'a'},{id:'s2',projectId:'p',planId:'root',planTaskId:'b'},{id:'direct',projectId:'p'}]};const before=JSON.stringify(data),rows=groups(data,'p');assert.equal(rows.length,2);assert.equal(rows[0].kind,'plan');assert.equal(rows[0].root.id,'root');assert.equal(rows[1].session.id,'direct');assert.equal(JSON.stringify(data),before);
});
test('follow-up plans stay in a single ordered conversation and same-title unrelated plans remain separate',()=>{
 const a=root(),b={...root(),id:'second',conversation:{rootPlanId:'root',previousPlanId:'root'}},c={...root(),id:'third',conversation:{rootPlanId:'root',previousPlanId:'second'}},other={...root(),id:'other'};const data={plans:[c,other,a,b],sessions:[]};assert.deepEqual(lineage(data.plans,c).map(p=>p.id),['root','second','third']);assert.equal(groups(data,'p').length,2);assert.equal(groups(data,'p').find(g=>g.root.id==='root').plans.length,3);
});
test('foreign project, cycles, missing roots and forked links cannot merge a conversation',()=>{
 const a=root();for(const b of [{...root(),id:'b',projectId:'other',conversation:{rootPlanId:'root',previousPlanId:'root'}},{...root(),id:'b',conversation:{rootPlanId:'missing',previousPlanId:'root'}},{...root(),id:'b',conversation:{rootPlanId:'root',previousPlanId:'b'}}])assert.deepEqual(lineage([a,b],b),[]);
 const b={...root(),id:'b',conversation:{rootPlanId:'root',previousPlanId:'root'}},c={...b,id:'c'};assert.deepEqual(lineage([a,b,c],b),[]);
});
test('orphaned or ambiguous historical sessions are retained and projects stay isolated',()=>{
 const a=root(),data={plans:[a],sessions:[{id:'orphan',projectId:'p',planId:'missing'},{id:'s1',projectId:'p',planId:'root',planTaskId:'wrong'},{id:'foreign',projectId:'other'}]};const rows=groups(data,'p');assert.equal(rows.length,3);assert.ok(rows.every(r=>r.session?.id!=='foreign'));
});
test('retry and rework executions remain inside their conversation with strict historical run binding',()=>{
 const p=root();p.tasks=[{id:'a',sessionId:'new',runId:'new-run',attempts:[{sessionId:'old',runId:'old-run'},{sessionId:'new',runId:'repair-source'}]}];
 const data={plans:[p],sessions:[{id:'old',projectId:'p',planId:'root',planTaskId:'a',runId:'old-run',messages:[]},{id:'new',projectId:'p',planId:'root',planTaskId:'a',runId:'new-run',messages:[{runId:'repair-source',role:'assistant',text:'old repair response'}]}]};
 assert.equal(groups(data,'p').length,1);assert.deepEqual(executions(data,p).map(r=>r.runId),['old-run','repair-source','new-run']);data.sessions[0].projectId='foreign';assert.deepEqual(executions(data,p).map(r=>r.runId),['repair-source','new-run']);
});
test('quarantined sibling links never poison a later valid conversation chain',()=>{
 const a=root(),quarantine={...root(),id:'bad',conversationQuarantined:true,conversation:{rootPlanId:a.id,previousPlanId:a.id}},b={...root(),id:'b',conversation:{rootPlanId:a.id,previousPlanId:a.id}},c={...root(),id:'c',conversation:{rootPlanId:a.id,previousPlanId:b.id}};assert.deepEqual(lineage([a,quarantine,b,c],c).map(p=>p.id),['root','b','c']);assert.deepEqual(lineage([a,quarantine,b,c],quarantine),[]);
});

test('a long conversation retains every turn without becoming new sidebar entries at turn 200',()=>{
 const plans=[root()];for(let i=1;i<205;i++)plans.push({id:'turn-'+i,projectId:'p',tasks:[],conversation:{rootPlanId:'root',previousPlanId:plans.at(-1).id}});assert.equal(lineage(plans,plans.at(-1)).length,205);assert.equal(groups({plans,sessions:[]},'p').length,1);
});
