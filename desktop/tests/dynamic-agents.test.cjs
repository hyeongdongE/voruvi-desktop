const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const {validateAction}=require('../security.cjs');
function setup(invoke){const c={globalThis:{},setTimeout,clearTimeout};for(const n of ['model','experience','runtime','components'])vm.runInNewContext(fs.readFileSync(path.join(__dirname,`../renderer/${n}.js`),'utf8'),c);const app=new c.globalThis.SupervisorRuntime({invoke,changed:()=>{},uuid:()=> 'fixed'});app.state.startupPending=false;app.state.status={engine:{state:'RUNNING'}};return {c,app};}
test('typed IPC admits scoped Registry and plan projection without arbitrary path/provider fields',()=>{
 assert.doesNotThrow(()=>validateAction('agents.list',{}));
 assert.doesNotThrow(()=>validateAction('company.agents',{project_id:1}));
 assert.doesNotThrow(()=>validateAction('company.plan',{project_id:1,body:{instruction:'Read repository',replacements:{}}}));
 assert.throws(()=>validateAction('company.plan',{project_id:1,body:{instruction:'Read',provider:'LIVE'}}));
 assert.throws(()=>validateAction('agents.list',{path:'/other/workspace'}));
});
test('MOCK IPC: dynamic selected helpers render exact backend reason, no fixed team or success claim',()=>{
 const {c,app}=setup(()=>{});app.state.startupPending=false;app.state.route='new-request';app.state.agentPlan={selected:[{agent_id:'new-local-manifest',version:'2.1',display_name:'새 도우미',reason:'등록된 실제 능력',required_permissions:['Read']}],gaps:[],required_capabilities:['repo.analyze'],execution_kind:'TEST'};
 const h=c.globalThis.SupervisorExperience.helperSummary(app.state);assert.equal(h.selected[0].agent_id,'new-local-manifest');assert.match(h.title,/1/);
 const html=c.globalThis.SupervisorComponents.page(app.state);assert.match(html,/새 도우미/);assert.match(html,/등록된 실제 능력/);assert.doesNotMatch(html,/LIVE 성공/);
});
test('MOCK IPC: late plan response cannot overwrite edited draft; replacement never writes a Task',async()=>{
 let release;const pending=new Promise(r=>release=r);const calls=[];const {app}=setup(async(a,p)=>{calls.push(a);return {ok:true,data:a==='plan.preview'?{criteria:p.criteria}:a==='company.plan'?await pending:{}};});
 app.state.status={engine:{state:'RUNNING'},capabilities:{company:true,dynamic_agents:true}};app.state.session={authenticated:true};app.state.projectId=1;app.state.draft.instruction='Read repository';app.state.draft.criteria='actual files';
 const read=app.preview();await new Promise(r=>setTimeout(r,10));app.state.draft.instruction='changed';release({agent_plan:{request:'Read repository',selected:[{agent_id:'old'}]}});await read;
 assert.equal(app.state.agentPlan,null);assert.equal(calls.includes('company.draft'),false);
});
test('MOCK IPC: changed Agent selection invalidates a pending consent binding',()=>{
 const {app}=setup(()=>{});app.state.projectId=1;app.state.agentPlan={plan_hash:'one'};const first=app.reviewBinding('draft',{});app.state.agentPlan={plan_hash:'two'};assert.notEqual(app.reviewBinding('draft',{}),first);
});

test('MOCK IPC: editing during local preview prevents any subsequent Company transfer',async()=>{
 let release;const local=new Promise(r=>release=r),calls=[];
 const {app}=setup(async(a,p)=>{calls.push([a,p]);return {ok:true,data:a==='plan.preview'?await local:{}};});
 app.state.status={engine:{state:'RUNNING'},capabilities:{company:true,dynamic_agents:true}};app.state.session={authenticated:true};app.state.projectId=1;
 app.state.draft.instruction='original reviewed text';app.state.draft.criteria='one';
 const pending=app.preview();app.state.draft.instruction='new private text';app.invalidatePlan();release({criteria:['one']});await pending;
 assert.equal(calls.filter(([a])=>a==='company.plan').length,0);
});
