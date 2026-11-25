const test=require('node:test'),assert=require('node:assert/strict'),{execFile}=require('node:child_process'),{promisify}=require('node:util'),fs=require('node:fs/promises'),path=require('node:path'),os=require('node:os'),{pathToFileURL}=require('node:url');
test('real Claude adapter forwards allowlisted SDK usage before terminal without a CLI or model',async t=>{
 const dir=await fs.mkdtemp(path.join(os.tmpdir(),'Claude usage fixture '));t.after(()=>fs.rm(dir,{recursive:true,force:true}));
 const sdk=path.join(dir,'sdk.mjs');await fs.writeFile(sdk,`
 export function query(){const q=(async function*(){
 yield {type:'system',subtype:'init',session_id:'SYNTHETIC-session',model:'configured',claude_code_version:'2.1.277'};
 yield {type:'assistant',session_id:'SYNTHETIC-session',message:{content:[{type:'tool_use',id:'synthetic-tool',name:'Read',input:{file_path:'PRIVATE-file.txt'}}]}};
 yield {type:'user',session_id:'SYNTHETIC-session',message:{content:[{type:'tool_result',tool_use_id:'synthetic-tool',content:'PRIVATE-result'}]}};
 yield {type:'stream_event',event:{type:'content_block_delta',delta:{type:'thinking_delta',thinking:'PRIVATE-THINKING'}}};
 yield {type:'result',session_id:'SYNTHETIC-session',uuid:'SYNTHETIC-result',num_turns:2,total_cost_usd:.1,modelUsage:{'claude-synthetic':{inputTokens:10,cacheReadInputTokens:20,cacheCreationInputTokens:30,outputTokens:5,costUSD:.1}},usage:{input_tokens:999},result:'PRIVATE-RAW-RESULT',is_error:false};
 })();q.interrupt=async()=>{};q.close=()=>{};return q;}
 `);
 const script=path.join(dir,'probe.cjs');await fs.writeFile(script,`
 const {registerHooks}=require('node:module');registerHooks({resolve(specifier,context,next){if(specifier==='@anthropic-ai/claude-agent-sdk')return {url:${JSON.stringify(pathToFileURL(sdk).href)},shortCircuit:true};return next(specifier,context);}});
 const {startClaudeSDK:startClaude}=require(${JSON.stringify(path.resolve(__dirname,'../local-providers.cjs'))});
 (async()=>{const events=[];const c=await startClaude({cwd:__dirname,binary:'NO-REAL-CLI',text:'SYNTHETIC'},e=>events.push(e),()=>{throw Error('No tool calls allowed');},null,{authenticate:async()=>({authenticated:true,method:'API_KEY'})});await c.ready;await c.close();console.log(JSON.stringify(events));})().catch(e=>{console.error(e);process.exitCode=1;});
 `);
 const {stdout}=await promisify(execFile)(process.execPath,[script],{windowsHide:true,timeout:10000});const events=JSON.parse(stdout),usage=events.find(e=>e.kind==='usage');assert.equal(usage.scope,'SESSION');assert.equal(usage.executionId,'SYNTHETIC-result');assert.equal(usage.models[0].tokens.inputTokens,10);assert.equal(usage.internalModelRequests,2);assert.equal(events.at(-1).kind,'terminal');assert.ok(events.findIndex(e=>e.kind==='usage')<events.findIndex(e=>e.kind==='terminal'));assert.doesNotMatch(stdout,/PRIVATE|999/);
 const diagnostics=events.filter(e=>e.kind==='diagnostic');assert.equal(diagnostics.length,2);assert.equal(diagnostics[0].itemIdHash,diagnostics[1].itemIdHash);assert.equal(diagnostics[1].resultBytes,14);
});
