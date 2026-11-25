const test=require('node:test'),assert=require('node:assert/strict');
async function bridge(t,options={}){const value=await require('../claude-cli-mcp.cjs').createBridge({permission:async()=>({behavior:'deny',message:'declined'}),...options});t.after(()=>value.close());return value;}
function request(b,message,headers={}){return fetch(b.config.url,{method:'POST',headers:{...b.config.headers,'content-type':'application/json',accept:'application/json, text/event-stream',...headers},body:typeof message==='string'?message:JSON.stringify(message)});}
const call=(id,name='permission',args={tool_name:'Bash',input:{command:'DO_NOT_EXECUTE'}})=>({jsonrpc:'2.0',id,method:'tools/call',params:{name,arguments:args}});
test('CLI MCP bridge interoperates with the existing official MCP client over loopback HTTP',async t=>{
 const [{Client},{StreamableHTTPClientTransport}]=await Promise.all([import('@modelcontextprotocol/sdk/client/index.js'),import('@modelcontextprotocol/sdk/client/streamableHttp.js')]);
 let calls=0;const b=await bridge(t,{permission:async()=>{calls++;return {behavior:'deny',message:'user declined'};}}),client=new Client({name:'synthetic-cli',version:'1'});t.after(()=>client.close());
 await client.connect(new StreamableHTTPClientTransport(new URL(b.config.url),{requestInit:{headers:b.config.headers}}));
 assert.deepEqual((await client.listTools()).tools.map(x=>x.name),['permission']);const result=await client.callTool({name:'permission',arguments:{tool_name:'Write',input:{file_path:'DO_NOT_WRITE'}}});assert.equal(JSON.parse(result.content[0].text).behavior,'deny');assert.equal(calls,1);
});
test('bridge rejects missing/wrong authentication, browser origins, wrong paths and invalid bodies before approvals',async t=>{
 let calls=0;const b=await bridge(t,{permission:async()=>{calls++;return {behavior:'allow'};}});
 for(const headers of [{Authorization:''},{Authorization:'Bearer wrong'},{Authorization:'Bearer '+'é'.repeat(64)},{Origin:'https://untrusted.invalid'}])assert.equal((await request(b,call(1),headers)).status,403);
 assert.equal((await fetch(b.config.url+'/foreign',{method:'POST',headers:b.config.headers})).status,405);
 assert.equal((await request(b,'malformed')).status,400);assert.equal((await request(b,[])).status,400);assert.equal(calls,0);
});
test('duplicate permission IDs and ended executions cannot gain another approval',async t=>{
 let calls=0,active=true;const b=await bridge(t,{active:()=>active,permission:async()=>{calls++;return {behavior:'allow'};}});
 assert.equal((await request(b,call('one'))).status,200);assert.equal((await request(b,call('one'))).status,409);active=false;assert.equal((await request(b,call('two'))).status,409);assert.equal(calls,1);
});
test('interaction-required questions, unknown tools and invalid team operations do not bypass the host',async t=>{
 let approvals=0,teamCalls=0;const b=await bridge(t,{permission:async()=>{approvals++;return {behavior:'allow'};},coordinate:async()=>{teamCalls++;return {};}});
 const q=await (await request(b,call(1,'permission',{tool_name:'AskUserQuestion',input:{questions:[]}}))).json();assert.equal(JSON.parse(q.result.content[0].text).behavior,'deny');
 for(const [id,name,args] of [[2,'execute',{command:'DO_NOT_RUN'}],[3,'coordinate',{op:'grant'}]]){const result=await (await request(b,call(id,name,args))).json();assert.ok(result.error||result.result?.isError);}
 assert.equal(approvals,0);assert.equal(teamCalls,0);
});
test('ending a run aborts pending approval and closes its authenticated endpoint',async t=>{
 let signal,started;const pending=new Promise(r=>{started=r;}),b=await bridge(t,{permission:async(_,s)=>{signal=s;started();return new Promise(resolve=>s.addEventListener('abort',()=>resolve({behavior:'deny'}),{once:true}));}});
 const result=request(b,call(1)).catch(()=>null);await pending;await b.close();await result;assert.equal(signal.aborted,true);await assert.rejects(fetch(b.config.url));
});
test('late approval cannot become allow after its execution is ended, and duplicate in-flight IDs cannot prompt twice',async t=>{
 let active=true,calls=0,resolveApproval,started;const ready=new Promise(resolve=>{started=resolve;}),b=await bridge(t,{active:()=>active,permission:async()=>{calls++;started();return new Promise(resolve=>{resolveApproval=resolve;});}});
 const first=request(b,call('same'));await ready;assert.equal((await request(b,call('same'))).status,409);active=false;resolveApproval({behavior:'allow'});const result=await (await first).json();assert.equal(JSON.parse(result.result.content[0].text).behavior,'deny');assert.equal(calls,1);
});
test('large authenticated requests are bounded before any approval is created',async t=>{
 let calls=0;const b=await bridge(t,{permission:async()=>{calls++;return {behavior:'allow'};}});const response=await request(b,call(1,'permission',{tool_name:'Write',input:{content:'x'.repeat(1024*1024+1)}})).catch(()=>null);assert.ok(!response||response.status===413);assert.equal(calls,0);
});
