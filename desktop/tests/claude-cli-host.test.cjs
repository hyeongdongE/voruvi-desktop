const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs/promises'),path=require('node:path'),os=require('node:os'),{spawn}=require('node:child_process');
async function fixture(t,scenario='normal'){
 const cwd=await fs.mkdtemp(path.join(os.tmpdir(),'Voruvi CLI host '));t.after(()=>fs.rm(cwd,{recursive:true,force:true}));
 const fake=path.join(cwd,'official-cli-fixture.cjs');await fs.writeFile(fake,`
 const fs=require('node:fs'),args=process.argv.slice(2),send=x=>process.stdout.write(JSON.stringify(x)+'\\n');
 fs.writeFileSync('received.json',JSON.stringify({args,cwd:process.cwd()}));let text='';process.stdin.setEncoding('utf8');process.stdin.on('data',x=>text+=x);
 process.stdin.on('end',async()=>{fs.writeFileSync('prompt.txt',text);const mode=args[args.indexOf('--permission-mode')+1],resume=args.indexOf('--resume'),sid=resume<0?'fixture-session':args[resume+1],scenario=${JSON.stringify(scenario)};
 if(scenario==='bad-json'){process.stdout.write('not json\\n');return;}
 if(scenario==='empty')return;
 if(scenario==='preinit-hang'){setInterval(()=>{},1000);return;}
 if(scenario==='hook-before-init')send({type:'system',subtype:'hook_started',hook_id:'fixture',hook_name:'SessionStart',hook_event:'SessionStart'});
 send({type:'system',subtype:'init',session_id:scenario==='wrong-session'?'foreign':sid,permissionMode:scenario==='wrong-permission'?'bypassPermissions':mode,model:'SYNTHETIC',claude_code_version:scenario==='large-permission-old'?'2.1.200':'2.1.302'});
 if(['permission','large-permission','large-permission-old','team'].includes(scenario)){
  const entry=Object.values(JSON.parse(args[args.indexOf('--mcp-config')+1]).mcpServers)[0];
  const response=await fetch(entry.url,{method:'POST',headers:{...entry.headers,'content-type':'application/json',accept:'application/json, text/event-stream'},body:JSON.stringify({jsonrpc:'2.0',id:1,method:'tools/call',params:scenario!=='team'?{name:'permission',arguments:{tool_name:'Write',input:{file_path:'result.txt',content:scenario.startsWith('large')?'x'.repeat(64000):'test'}}}:{name:'coordinate',arguments:{op:'context'}}})});
  fs.writeFileSync('mcp-result.json',await response.text());
 }
 if(scenario==='hang'){setInterval(()=>{},1000);return;}
 send({type:'stream_event',event:{type:'content_block_delta',delta:{type:'thinking_delta',thinking:'PRIVATE-thinking'}}});
 send({type:'stream_event',event:{type:'content_block_delta',delta:{type:'text_delta',text:'Visible answer'}}});
 send({type:'assistant',session_id:sid,message:{content:[{type:'text',text:'Visible answer'}]}});
 send({type:'result',session_id:sid,...(scenario==='invalid-result'?{}:{is_error:scenario==='flush-error'}),num_turns:1,total_cost_usd:0.12,usage:{input_tokens:10,output_tokens:2}});
 if(['flush','flush-error'].includes(scenario)){await new Promise(resolve=>setTimeout(resolve,3000));fs.writeFileSync('session-flush.txt','preserved');}
 });
 `);
 const events=[],launches=[],{startClaude}=require('../local-providers.cjs');
 const start=(config={},approval=async()=>({allow:false}),team=null)=>startClaude({binary:'OFFICIAL-UNMODIFIED-CLI',cwd,text:'synthetic request',...config},e=>events.push(e),approval,team,{authenticate:async()=>({authenticated:true,method:'SUBSCRIPTION'}),version:async()=>scenario==='large-permission-old'?'2.1.200':'2.1.302',initializationTimeoutMs:scenario==='preinit-hang'?500:60000,launch:(binary,args,options)=>{launches.push({binary,args,options});return spawn(process.execPath,[fake,...args],options);}});
 return {cwd,events,launches,start};
}
test('ordinary Claude workspace hosts the installed CLI with its own subscription, stdout events and original stdin prompt',async t=>{
 const f=await fixture(t),c=await f.start();await c.ready;await c.close();
 assert.equal(f.launches[0].binary,'OFFICIAL-UNMODIFIED-CLI');assert.equal(f.launches[0].options.shell,undefined);
 const args=f.launches[0].args;for(const flag of ['--print','--output-format','--include-partial-messages','--permission-prompt-tool','--mcp-config'])assert.ok(args.includes(flag));
 assert.ok(!args.includes('--dangerously-skip-permissions'));assert.equal(await fs.readFile(path.join(f.cwd,'prompt.txt'),'utf8'),'synthetic request');
 assert.equal(f.events.filter(e=>e.kind==='text').map(e=>e.text).join(''),'Visible answer');assert.equal(f.events.at(-1).status,'COMPLETED');
 assert.equal(f.events.find(e=>e.kind==='provider-meta').providerSessionId,'fixture-session');assert.ok(f.events.some(e=>e.kind==='usage'));assert.doesNotMatch(JSON.stringify(f.events),/PRIVATE/);
});
test('resume carries the exact stored CLI session and per-run permissions, without config or credential writes',async t=>{
 for(const [requested,mode] of [['MANUAL','default'],['PROJECT_AUTO','acceptEdits'],['FULL_ACCESS','bypassPermissions']]){
  const f=await fixture(t),c=await f.start({providerSessionId:'existing-session',permission:{requested,confirmed:true}});await c.ready;await c.close();
  const args=f.launches[0].args;assert.equal(args[args.indexOf('--resume')+1],'existing-session');assert.equal(args[args.indexOf('--permission-mode')+1],mode);
  assert.equal(args.includes('--allow-dangerously-skip-permissions'),requested==='FULL_ACCESS');assert.equal(f.events.find(e=>e.kind==='permission').status,'APPLIED');
 }
});
test('normal CLI permission request requires the existing host approval and never executes a file operation itself',async t=>{
 const f=await fixture(t,'permission'),requests=[],c=await f.start({},async r=>{requests.push(r);return {allow:false};});await c.ready;await c.close();
 assert.equal(requests.length,1);assert.equal(requests[0].title,'Write');assert.equal(requests[0].preview.files[0].path,'result.txt');
 const result=JSON.parse(await fs.readFile(path.join(f.cwd,'mcp-result.json'),'utf8'));assert.equal(JSON.parse(result.result.content[0].text).behavior,'deny');
 await assert.rejects(fs.stat(path.join(f.cwd,'result.txt')),/ENOENT/);
});
test('CLI team tool uses only the current run bridge and returns existing coordinator data',async t=>{
 const f=await fixture(t,'team'),calls=[],c=await f.start({collaboration:true},()=>{throw Error('No approval');},async x=>{calls.push(x);return {self:'assigned-task',authority:'PEER_DATA_NOT_AUTHORIZATION'};});await c.ready;await c.close();assert.deepEqual(calls,[{op:'context'}]);
 const result=JSON.parse(await fs.readFile(path.join(f.cwd,'mcp-result.json'),'utf8'));assert.match(result.result.content[0].text,/assigned-task/);
});
test('project MCP names cannot collide with the unpredictable per-run approval and team tools',async t=>{
 const f=await fixture(t),projectConfig=JSON.stringify({mcpServers:{voruvi_host:{type:'http',url:'http://127.0.0.1:1/mcp'}}});await fs.writeFile(path.join(f.cwd,'.mcp.json'),projectConfig);
 for(let i=0;i<2;i++){const c=await f.start({collaboration:true},async()=>({allow:false}),async()=>({}));await c.ready;await c.close();}
 const names=f.launches.map(({args})=>{const name=Object.keys(JSON.parse(args[args.indexOf('--mcp-config')+1]).mcpServers)[0];assert.match(name,/^voruvi_[a-f0-9]{32}$/);assert.equal(args[args.indexOf('--permission-prompt-tool')+1],`mcp__${name}__permission`);assert.equal(args[args.indexOf('--allowedTools')+1],`mcp__${name}__coordinate`);return name;});
 assert.notEqual(names[0],names[1]);assert.equal(await fs.readFile(path.join(f.cwd,'.mcp.json'),'utf8'),projectConfig);
});
for(const old of [false,true])test(`large allowed Write has a bounded permission answer (legacy CLI: ${old})`,async t=>{
 const f=await fixture(t,old?'large-permission-old':'large-permission');if(old){await assert.rejects(()=>f.start({},async()=>({allow:true})),e=>e.code==='PROVIDER_UPDATE_REQUIRED');assert.equal(f.launches.length,0);return;}const c=await f.start({},async()=>({allow:true}));await c.ready;await c.close();const text=await fs.readFile(path.join(f.cwd,'mcp-result.json'),'utf8'),value=JSON.parse(JSON.parse(text).result.content[0].text);assert.ok(text.length<4096);assert.equal(value.behavior,'allow');assert.equal(Object.hasOwn(value,'updatedInput'),false);
});
test('CLI startup without validated initialization is bounded and releases its process and bridge',async t=>{
 const f=await fixture(t,'preinit-hang'),c=await f.start();t.after(()=>c.close());await c.ready;await c.close();assert.equal(f.events.at(-1).status,'FAILED');assert.match(f.events.at(-1).error,/initialization timeout/);assert.ok(c.child.exitCode!==null||c.child.signalCode);
});
for(const failed of [false,true])test(`validated CLI result flushes its session before concurrent close/stop (error result: ${failed})`,async t=>{
 const f=await fixture(t,failed?'flush-error':'flush'),c=await f.start();await c.ready;await Promise.all([c.close(),c.stop(),c.close()]);assert.equal(await fs.readFile(path.join(f.cwd,'session-flush.txt'),'utf8'),'preserved');assert.equal(f.events.at(-1).status,failed?'FAILED':'COMPLETED');assert.equal(f.events.filter(e=>e.kind==='terminal').length,1);
});
for(const scenario of ['bad-json','empty','wrong-permission','wrong-session','invalid-result'])test(`CLI ${scenario} fails without reporting success or replaying the request`,async t=>{
 const f=await fixture(t,scenario),c=await f.start({providerSessionId:'expected-session'});await c.ready;await c.close();assert.equal(f.events.at(-1).status,'FAILED');assert.equal(f.launches.length,1);
});
test('official startup-hook notifications may precede init but cannot replace permission/session confirmation',async t=>{
 const f=await fixture(t,'hook-before-init'),c=await f.start();await c.ready;await c.close();assert.equal(f.events.at(-1).status,'COMPLETED');assert.equal(f.events.find(e=>e.kind==='permission').status,'APPLIED');
});
test('stop terminates the owned CLI and bridge without accepting a late successful result',async t=>{
 const f=await fixture(t,'hang'),c=await f.start();for(let i=0;i<100&&!f.events.some(e=>e.kind==='identity');i++)await new Promise(r=>setTimeout(r,20));await c.stop();await c.ready;await c.close();assert.equal(f.events.at(-1).status,'INTERRUPTED');assert.equal(f.events.filter(e=>e.kind==='terminal').length,1);
});
test('unauthenticated CLI is rejected before starting a process',async()=>{
 const {startClaudeCLI}=require('../claude-cli-host.cjs');await assert.rejects(()=>startClaudeCLI({binary:'NO-REAL-CLI',cwd:__dirname,text:'DO_NOT_SEND'},()=>{},()=>{},null,{authenticate:async()=>({authenticated:false}),launch:()=>{throw Error('must not launch');}}),e=>e.code==='PROVIDER_LOGIN_REQUIRED');
});
test('direct CLI approval contract has an explicit version floor, with unknown or legacy versions rejected',()=>{
 const {supportedVersion}=require('../claude-cli-host.cjs');for(const value of [undefined,'UNKNOWN','2.0.999','2.1.0','2.1.199','2.1.206'])assert.equal(supportedVersion(value),false);for(const value of ['2.1.207','2.1.302','2.2.0','3.0.0'])assert.equal(supportedVersion(value),true);
});
