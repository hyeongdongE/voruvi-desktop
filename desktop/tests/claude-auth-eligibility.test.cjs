const test=require('node:test'),assert=require('node:assert/strict');
test('Claude SDK refuses subscription/unknown credentials before importing SDK or submitting a model request',async()=>{
 const {startClaudeSDK:startClaude}=require('../local-providers.cjs');
 for(const method of ['SUBSCRIPTION','UNKNOWN',undefined]){
  let probes=0;
  await assert.rejects(()=>startClaude({binary:'NO-REAL-CLI',cwd:__dirname,text:'DO_NOT_SEND'},()=>{throw Error('No Provider events allowed');},()=>{throw Error('No approval');},null,{authenticate:async()=>{probes++;return {authenticated:true,method};}}),e=>e.code==='PROVIDER_AUTH_UNSUPPORTED');
  assert.equal(probes,1);
 }
});
test('failed authentication is not sufficient for Claude SDK execution even with an API method label',async()=>{
 const {startClaudeSDK:startClaude}=require('../local-providers.cjs');
 await assert.rejects(()=>startClaude({binary:'NO-REAL-CLI',cwd:__dirname,text:'DO_NOT_SEND'},()=>{},()=>{},null,{authenticate:async()=>({authenticated:false,method:'API_KEY'})}),e=>e.code==='PROVIDER_AUTH_UNSUPPORTED');
});
test('experimental proposal entry stays API/cloud-only even though normal workspaces host the CLI',async()=>{
 const {startClaude}=require('../local-providers.cjs');await assert.rejects(()=>startClaude({proposalOnly:true,binary:'NO-REAL-CLI',cwd:__dirname,text:'DO_NOT_SEND'},()=>{},()=>{},null,{authenticate:async()=>({authenticated:true,method:'SUBSCRIPTION'})}),e=>e.code==='PROVIDER_AUTH_UNSUPPORTED');
});
