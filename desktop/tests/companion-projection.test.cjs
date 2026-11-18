const test=require('node:test'),assert=require('node:assert/strict');
const {projectCompanion}=require('../companion-projection.cjs');
const {validateAction}=require('../security.cjs');
function fixture(){return {projects:[{id:'p',name:'내 프로젝트',path:'C:/PRIVATE'},{id:'q',name:'PRIVATE_PROJECT'}],plans:[],sessions:[{id:'a',projectId:'p',title:'현재 요청',state:'WAITING_APPROVAL',runId:'r',approval:{requestId:'permission',runId:'r',detail:'SECRET_AUTH'},messages:[{text:'SECRET_PROMPT'}],logs:[{text:'SECRET_LOG'}],cwd:'C:/PRIVATE',permission:{paths:['C:/PRIVATE']}},{id:'other',projectId:'q',title:'PRIVATE_OTHER',state:'FAILED',runId:'q'}],providers:[{authenticated:true,path:'C:/PRIVATE_CLI'}],membership:{paid:true}};}
test('no project selection means no shared data or activation; explicit scope projects only bounded read-only metadata',()=>{
 const value=fixture();value.sessions[0].title='SECRET_TITLE_FROM_PROMPT';const before=JSON.stringify(value);assert.equal(projectCompanion(value,{projectIds:[]}).items.length,0);
 const out=projectCompanion(value,{projectIds:['p']});assert.equal(out.status,'PREPARATION_ONLY');assert.equal(out.transport,'NOT_CONNECTED');assert.equal(out.readOnly,true);assert.deepEqual(out.actions,[]);assert.equal(out.items.length,1);assert.equal(out.items[0].needsAttention,true);
 const json=JSON.stringify(out);for(const privateValue of ['PRIVATE_PROJECT','PRIVATE_OTHER','PRIVATE_CLI','SECRET_AUTH','SECRET_PROMPT','SECRET_LOG','SECRET_TITLE_FROM_PROMPT','C:/PRIVATE','authenticated','permission','membership'])assert.equal(json.includes(privateValue),false,privateValue);assert.equal(JSON.stringify(value),before);
});
test('archived failures do not replace the latest conversation and completion never implies current verification',()=>{
 const value=fixture();value.sessions=[{id:'old',projectId:'p',planId:'first',planTaskId:'a',state:'FAILED',runId:'old'},{id:'new',projectId:'p',planId:'next',planTaskId:'b',state:'COMPLETED',runId:'new'}];
 value.plans=[{id:'first',projectId:'p',goal:'이전 요청',state:'FAILED',tasks:[{id:'a',sessionId:'old',runId:'old'}]},{id:'next',projectId:'p',goal:'SECRET_GOAL_FROM_PROMPT',state:'COMPLETED',conversation:{rootPlanId:'first',previousPlanId:'first'},tasks:[{id:'b',sessionId:'new',runId:'new',agentId:'test-engineer'}],checks:{status:'PASS'}}];
 let out=projectCompanion(value,{projectIds:['p']});assert.equal(out.items.length,1);assert.equal(out.items[0].execution,'COMPLETED');assert.equal(out.items[0].recordedVerification,'PASS');assert.equal(out.items[0].currentVerification,'NOT_CHECKED');assert.equal(out.items[0].needsAttention,false);assert.equal(JSON.stringify(out).includes('SECRET_GOAL_FROM_PROMPT'),false);
 value.sessions[1].runId='changed';out=projectCompanion(value,{projectIds:['p']});assert.equal(out.items[0].team[0].execution,'UNKNOWN');assert.equal(out.items[0].execution,'UNKNOWN');
});
test('projection rejects invalid scopes and stays bounded with unknown states and many sessions',()=>{
 const value=fixture();assert.throws(()=>projectCompanion(value,{projectIds:['missing']}));assert.throws(()=>projectCompanion(value,{projectIds:'p'}));
 value.sessions=Array.from({length:100},(_,i)=>({id:String(i),projectId:'p',title:'한글'.repeat(500),state:'SOMETHING_UNTRUSTED',runId:'r'}));
 const out=projectCompanion(value,{projectIds:['p']});assert.equal(out.items.length,20);assert.equal(out.remaining,80);assert.equal(out.items[0].execution,'UNKNOWN');assert.ok(Array.from(out.items[0].title).length<=160);
});
test('companion preview IPC accepts only a bounded explicit read scope and cannot request transport or actions',()=>{
 assert.doesNotThrow(()=>validateAction('local.companion.preview',{projectIds:['p']}));
 for(const payload of [{projectIds:'p'},{projectIds:[1]},{projectIds:Array(11).fill('p')},{projectIds:['p'],execute:true},{projectIds:['p'],host:'0.0.0.0'}])assert.throws(()=>validateAction('local.companion.preview',payload));
});
