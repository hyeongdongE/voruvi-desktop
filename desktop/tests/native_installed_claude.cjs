'use strict';
// Exercise the installed archive's worker runtime, without a provider, credentials, or app-data writes.
const {execFileSync}=require('node:child_process');
const path=require('node:path');
const assert=require('node:assert/strict');
async function probe(){
 const root=path.join(path.dirname(process.execPath),'resources','app.asar');
 const worker=require('node:module').createRequire(path.join(root,'claude-cli-mcp.cjs'));
 for(const name of ['@modelcontextprotocol/sdk/server/mcp.js','@modelcontextprotocol/sdk/server/streamableHttp.js','zod']){
  try{
   const resolved=worker.resolve(name);
   assert.ok(resolved.startsWith(root+path.sep),'A dependency was resolved outside the installed archive');
   console.log('Installed Claude dependency OK',name);
  }catch(e){console.error('Installed Claude dependency missing',name,e.code);if(process.argv[2]!=='baseline')throw e;}
 }
 let requests=0;
 const {createBridge}=worker('./claude-cli-mcp.cjs');
 const bridge=await createBridge({permission:async({tool_name})=>{
  requests++;assert.equal(tool_name,'Write');
  return {behavior:'deny',message:'Synthetic denial'};
 }});
 try{
  const request={jsonrpc:'2.0',method:'tools/call',id:1,params:{name:'permission',arguments:{tool_name:'Write',input:{file_path:'synthetic.txt'}}}};
  const r=await fetch(bridge.config.url,{method:'POST',headers:{...bridge.config.headers,'content-type':'application/json',accept:'application/json, text/event-stream'},body:JSON.stringify(request),signal:AbortSignal.timeout(10000)});
  assert.equal(r.status,200);assert.equal(requests,1);
  const result=await r.json();
  assert.equal(JSON.parse(result.result.content[0].text).behavior,'deny');
  console.log('PASS packaged Claude MCP approval bridge: one request, denied. No model invoked.');
 }finally{await bridge.close();}
}
if(process.versions.electron){
 probe().catch(e=>{
  if(process.argv[2]==='baseline'&&['ERR_MODULE_NOT_FOUND','MODULE_NOT_FOUND'].includes(e.code)&&/modelcontextprotocol|zod/.test(e.message)){
   console.log('Reproduced missing Claude dependency before CLI spawn:',e.code,e.message.split('\n')[0]);return;
  }
  console.error(e.code,e.message);process.exitCode=1;
 });
}else{
 const exe=process.env.VORUVI_INSTALLED_EXE;
 assert.ok(exe&&path.isAbsolute(exe));
 const env={...process.env,ELECTRON_RUN_AS_NODE:'1'};
 for(const k of ['ELECTRON_NO_ASAR','NODE_PATH','NODE_OPTIONS'])delete env[k];
 execFileSync(exe,[__filename,process.argv[2]||'verify'],{env,cwd:path.dirname(exe),timeout:30000,stdio:'inherit',windowsHide:true});
}
