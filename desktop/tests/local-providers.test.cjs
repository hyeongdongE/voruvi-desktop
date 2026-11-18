const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs/promises'),path=require('node:path'),os=require('node:os'),{fork}=require('node:child_process');
test('existing native executable override is resolved without a shell shim',async()=>{
 const previous=process.env.CODEX_BIN;process.env.CODEX_BIN=process.execPath;
 try{const {resolveBinary}=require('../local-providers.cjs');assert.equal(await resolveBinary('codex'),await fs.realpath(process.execPath));}
 finally{if(previous===undefined)delete process.env.CODEX_BIN;else process.env.CODEX_BIN=previous;}
});
test('Codex streamed visible text is distinct from reasoning and terminal failures',()=>{
 const {codexFrame}=require('../local-providers.cjs');
 assert.deepEqual(codexFrame({method:'item/agentMessage/delta',params:{delta:'한글'}}),{kind:'text',text:'한글'});
 assert.equal(codexFrame({method:'item/reasoning/textDelta',params:{delta:'PRIVATE'}}),null);
 assert.deepEqual(codexFrame({method:'turn/completed',params:{turn:{id:'t',status:'interrupted'}}}),{kind:'terminal',status:'INTERRUPTED',error:null});
});
async function nativeFixture(t){const folder=await fs.mkdtemp(path.join(os.tmpdir(),'Provider 한글 space '));t.after(()=>fs.rm(folder,{recursive:true,force:true}));await fs.writeFile(path.join(folder,'app-server'),`
const fs=require('node:fs');fs.writeFileSync('provider.pid',String(process.pid));
require('node:readline').createInterface({input:process.stdin}).on('line',line=>{const m=JSON.parse(line);fs.appendFileSync('frames.jsonl',line+'\\n');const send=o=>process.stdout.write(JSON.stringify(o)+'\\n');
if(m.method==='initialize')send({id:m.id,result:{}});
if(m.method==='thread/start'||m.method==='thread/resume')send({id:m.id,result:{thread:{id:'TEST-thread'},model:'TEST-configured-model'}});
if(m.method==='turn/start'){send({id:m.id,result:{turn:{id:'TEST-turn'}}});send({method:'item/agentMessage/delta',params:{delta:'visible reply'}});if(m.params.input[0].text==='WAIT')return;send({id:90,method:'item/commandExecution/requestApproval',params:{threadId:'TEST-thread',turnId:'TEST-turn',itemId:'TEST-item',command:'echo TEST'}});}
if(m.id===90&&m.result)setTimeout(()=>{const d={method:'item/completed',params:{threadId:'TEST-thread',turnId:'TEST-turn',item:{id:'query-item',type:'commandExecution',command:'TEST query',cwd:process.cwd(),aggregatedOutput:'PRIVATE-result',exitCode:0,status:'completed'}}};send({...d,params:{...d.params,threadId:'FOREIGN'}});send(d);send(d);const u={method:'thread/tokenUsage/updated',params:{threadId:'TEST-thread',turnId:'TEST-turn',tokenUsage:{total:{inputTokens:80,cachedInputTokens:30,outputTokens:10}}}};send({...u,params:{...u.params,threadId:'FOREIGN'}});send({...u,params:{...u.params,turnId:'FOREIGN'}});send(u);send(u);send({method:'turn/completed',params:{turn:{status:'completed'}}});},50);
if(m.method==='turn/interrupt'){send({id:m.id,result:{}});send({method:'turn/completed',params:{turn:{status:'interrupted'}}});}
});`);return folder;}
test('real native subprocess preserves stdio protocol, approval and terminal lifetime',async t=>{
 const folder=await nativeFixture(t),events=[];const {startCodex}=require('../local-providers.cjs');let approvals=0;
 const c=await startCodex({binary:process.execPath,cwd:folder,text:'TEST prompt'},e=>events.push(e),async r=>{approvals++;assert.equal(r.requestId,'90');return {allow:false};});await c.ready;await c.close();
 assert.equal(approvals,1);assert.ok(events.some(e=>e.kind==='text'&&e.text==='visible reply'));assert.equal(events.at(-1).status,'COMPLETED');
 assert.equal(events.filter(e=>e.kind==='usage').length,2);assert.equal(events.find(e=>e.kind==='usage').models[0].tokens.inputTokens,80);assert.ok(events.some(e=>e.kind==='provider-meta'&&e.model==='TEST-configured-model'));
 const diagnostics=events.filter(e=>e.kind==='diagnostic');assert.equal(diagnostics.length,2);assert.equal(diagnostics[0].eventId,diagnostics[1].eventId);assert.equal(diagnostics[0].resultBytes,14);assert.doesNotMatch(JSON.stringify(diagnostics),/PRIVATE|TEST query/);
 const frames=(await fs.readFile(path.join(folder,'frames.jsonl'),'utf8')).trim().split('\n').map(JSON.parse);assert.equal(frames.find(f=>f.method==='thread/start').params.approvalPolicy,'untrusted');assert.equal(frames.find(f=>f.id===90&&f.result).result.decision,'decline');
 assert.equal(frames.find(f=>f.method==='turn/start').params.input[0].text,'TEST prompt');
});
test('parent IPC loss stops the provider process owned by the per-run worker',async t=>{
 const folder=await nativeFixture(t);const child=fork(path.join(__dirname,'../local-provider-worker.cjs'),[],{stdio:['ignore','ignore','pipe','ipc'],windowsHide:true});child.stderr.resume();
 child.send({type:'start',provider:'codex',binary:process.execPath,cwd:folder,text:'WAIT'});
 await new Promise((resolve,reject)=>{const timer=setTimeout(()=>reject(Error('identity timeout')),5000);child.on('message',m=>{if(m.kind==='identity'){clearTimeout(timer);resolve();}});});
 const pid=Number(await fs.readFile(path.join(folder,'provider.pid'),'utf8'));const exited=new Promise((resolve,reject)=>{const timer=setTimeout(()=>reject(Error('worker cleanup timeout')),6000);child.once('exit',()=>{clearTimeout(timer);resolve();});});child.disconnect();await exited;
 assert.throws(()=>process.kill(pid,0),{code:'ESRCH'});
});
test('Claude message chunks never store thinking and result errors are failures',()=>{
 const {claudeFrame}=require('../local-providers.cjs');
 assert.equal(claudeFrame({type:'stream_event',event:{type:'content_block_delta',delta:{type:'thinking_delta',thinking:'PRIVATE'}}}),null);
 assert.deepEqual(claudeFrame({type:'stream_event',event:{type:'content_block_delta',delta:{type:'text_delta',text:'hello'}}}),{kind:'text',text:'hello'});
 assert.equal(claudeFrame({type:'result',is_error:true,subtype:'error_during_execution',errors:['denied']}).status,'FAILED');
});
