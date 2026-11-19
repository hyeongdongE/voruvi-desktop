const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
function fixture(){
 const root={},s={localProjectId:'p',localProvider:'codex',local:{projects:[{id:'p',name:'Project',path:'C:/TEST'},{id:'q',name:'Other',path:'C:/OTHER'}],sessions:[],plans:[],providers:[]}},calls=[];
 for(const file of ['model.js','local-workflow.js'])vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../renderer',file),'utf8'),{globalThis:root,structuredClone});
 let hold;const ui=root.SupervisorWorkflow.wire(s,{render(){},onStarted:p=>{s.started=p;},refresh:async()=>{if(hold)await hold;},call:async(action,payload)=>{calls.push({action,payload});if(action==='local.workflow.inspect')return {testCandidates:[{command:'node --test',argv:['node','--test'],source:'package.json'}]};if(action==='local.workflow.configure'){s.local.projects.find(p=>p.id===payload.projectId).workflow={...payload,id:'grant',version:1,root:'C:/TEST'};return structuredClone(s.local.projects[0]);}if(action==='local.workflow.start')return {id:'started',projectId:payload.projectId,state:'RUNNING'};return {};}});
 const input=(text)=>ui.input({dataset:{workflowInput:'text'},value:text}),agree=()=>ui.input({dataset:{workflowInput:'consent'},checked:true});
 return {root,s,calls,ui,input,agree,hold:value=>{hold=value;},html:()=>root.SupervisorWorkflow.page(s)};
}
test('first request needs one consent; optional checks stay unselected and unchecked results are explicit',async()=>{
 const f=fixture();f.input('Explain the current project');await f.ui.handlers['workflow-send']();await new Promise(setImmediate);
 assert.equal(f.s.workflowInputs.p.argv,'[]');assert.equal(f.s.workflowInputs.p.noCheck,true);assert.equal(f.s.workflowInputs.p.consent,false);
 assert.match(f.html(),/class="workflow-check-options"/);assert.match(f.html(),/검사하지 않은 결과로 표시/);
 assert.equal(f.calls.some(c=>c.action==='local.workflow.configure'||c.action==='local.workflow.start'),false);
 f.agree();await f.ui.handlers['workflow-configure']();
 assert.equal(f.calls.filter(c=>c.action==='local.workflow.configure').length,1);assert.equal(f.calls.filter(c=>c.action==='local.workflow.start').length,1);
 const configured=f.calls.find(c=>c.action==='local.workflow.configure').payload;assert.equal(configured.permission,'MANUAL');assert.equal(configured.consent,true);assert.equal(JSON.stringify(configured.testArgv),'[]');
 assert.equal(f.calls.find(c=>c.action==='local.workflow.start').payload.text,'Explain the current project');assert.equal(f.s.started.id,'started');
});
test('opening settings directly can save permission but never starts a typed request',async()=>{
 const f=fixture();f.input('Only a draft');f.ui.handlers['workflow-setup-open']();f.agree();await f.ui.handlers['workflow-configure']();assert.equal(f.calls.some(c=>c.action==='local.workflow.start'),false);assert.equal(f.s.workflowInputs.p.text,'Only a draft');
});
for(const mutation of ['text','project','mode','scope','new-conversation','call-limit','rework-limit','grant'])test(`pending send cannot start after ${mutation} changes during permission save`,async()=>{
 const f=fixture();f.input('Original request');await f.ui.handlers['workflow-send']();f.agree();let release;f.hold(new Promise(r=>release=r));const saving=f.ui.handlers['workflow-configure']();await new Promise(setImmediate);
 if(mutation==='text')f.input('Changed request');if(mutation==='project')f.s.localProjectId='q';if(mutation==='mode')f.ui.change({dataset:{workflowChange:'mode'},value:'DOCUMENTATION'});if(mutation==='scope')f.ui.input({dataset:{workflowInput:'allowedChanges'},value:'[]'});if(mutation==='new-conversation')f.ui.handlers['workflow-new']();if(mutation==='call-limit')f.ui.input({dataset:{workflowInput:'callLimit'},value:'3'});if(mutation==='rework-limit')f.ui.change({dataset:{workflowChange:'reworkLimit'},value:'1'});if(mutation==='grant')f.s.local.projects[0].workflow={...f.s.local.projects[0].workflow,id:'replacement',permission:'PROJECT_AUTO',testArgv:['node','new-command.cjs']};release();await saving;
 assert.equal(f.calls.some(c=>c.action==='local.workflow.start'),false);if(mutation==='text')assert.equal(f.s.workflowInputs.p.text,'Changed request');
});
test('double confirmation starts the exact pending request once and does not select discovered commands',async()=>{
 const f=fixture();f.input('One request');await f.ui.handlers['workflow-send']();f.agree();let release;f.hold(new Promise(r=>release=r));const a=f.ui.handlers['workflow-configure'](),b=f.ui.handlers['workflow-configure']();release();await Promise.all([a,b]);assert.equal(f.calls.filter(c=>c.action==='local.workflow.configure').length,1);assert.equal(f.calls.filter(c=>c.action==='local.workflow.start').length,1);assert.equal(JSON.stringify(f.s.local.projects[0].workflow.testArgv),'[]');
});
test('closing permission setup cancels its pending send without deleting the draft',async()=>{
 const f=fixture();f.input('Keep this draft');await f.ui.handlers['workflow-send']();f.ui.handlers['workflow-settings']();f.ui.handlers['workflow-setup-open']();f.agree();await f.ui.handlers['workflow-configure']();assert.equal(f.calls.some(c=>c.action==='local.workflow.start'),false);assert.equal(f.s.workflowInputs.p.text,'Keep this draft');
});
