const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
function local(){const root={markdownit:require('markdown-it')};for(const name of ['model.js','local-markdown.js','local-view.js','local.js'])vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../renderer',name),'utf8'),{globalThis:root,URL});return root.SupervisorLocal;}
test('existing work view separates local provider result from governed verification and escapes output',()=>{
 const ui=local();const s={route:'requests',local:{projects:[{id:'p',name:'project',path:'C:/test'}],sessions:[{id:'s',projectId:'p',provider:'codex',state:'WAITING_APPROVAL',cwd:'C:/test',messages:[{role:'assistant',text:'<script>secret</script>'}],logs:[],approval:{requestId:'a',runId:'r',title:'command',detail:'echo hello',questions:[]}}],providers:[]},localProjectId:'p',localSessionId:'s',localInputs:{}};
 const html=ui.page(s);assert.ok(html.includes('&lt;script&gt;'));assert.ok(html.includes('local-approve'));assert.equal(ui.verificationStatus(s,s.local.sessions[0]),'NOT_RUN');assert.doesNotMatch(html.match(/<header[\s\S]*?<\/header>/)?.[0]||'',/Local Trusted|Governed/);assert.ok(html.includes('local-stop'));
});
test('saved project can create a session without serializing an undefined optional cwd',async()=>{
 const ui=local(),{validateAction}=require('../security.cjs');const state={draft:{instruction:''}};const value={projects:[{id:'p',path:'C:/TEST'}],sessions:[],providers:[]};
 const runtime={state,call:async(action,payload)=>{validateAction(action,payload);if(action==='local.snapshot')return value;if(action==='local.git')return {git:false,files:[],worktrees:[]};if(action==='local.session.create'){const session={id:'session-test',projectId:payload.projectId,provider:payload.provider,cwd:'C:/TEST',state:'CREATED',messages:[],logs:[]};value.sessions.push(session);return session;}}};
 const controller=ui.wire(runtime,{},()=>{});await controller.refresh();await controller.handlers['local-create']();assert.equal(state.localSessionId,'session-test');
});


test('persisted timeout is distinct from human interruption and Provider completion remains unverified',()=>{const root={};for(const name of ['model.js','local-view.js'])vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../renderer',name),'utf8'),{globalThis:root,URL});const v=root.SupervisorLocalView;assert.equal(v.progress({state:'INTERRUPTED',error:'작업 시간이 30분을 초과했습니다.'}),'시간 초과');assert.equal(v.progress({state:'INTERRUPTED',error:null}),'중단됨');assert.equal(v.progress({state:'WAITING_APPROVAL'}),'승인 대기');assert.equal(v.verificationStatus({local:{plans:[]}},{state:'COMPLETED'}),'NOT_RUN');});
