// Public method metadata only. Never reads credential files or grants commercial rights.
const methods=new Set(['API_KEY','SUBSCRIPTION','CLOUD_PROVIDER','UNKNOWN']);
function authentication(provider,output){
 const unknown={authenticated:false,method:'UNKNOWN'};
 if(typeof output!=='string'||output.length>65536)return unknown;
 if(provider==='codex'){
  const authenticated=/\blogged in\b/i.test(output),api=/^\s*logged in using (?:an? )?api key\b/im.test(output),subscription=/^\s*logged in using chatgpt\b/im.test(output);
  return {authenticated,method:authenticated&&api!==subscription?(api?'API_KEY':'SUBSCRIPTION'):'UNKNOWN'};
 }
 if(provider==='claude')try{const v=JSON.parse(output);if(!v||Array.isArray(v)||v.loggedIn!==true)return unknown;return {authenticated:true,method:['api_key','api_key_helper'].includes(v.authMethod)?'API_KEY':v.authMethod==='claude.ai'?'SUBSCRIPTION':['bedrock','vertex','foundry'].includes(v.authMethod)?'CLOUD_PROVIDER':'UNKNOWN'};}catch{return unknown;}
 return unknown;
}
function review(provider,method){return {method:methods.has(method)?method:'UNKNOWN',commercial:'NOT_CONFIRMED',providerCostsIncluded:false,documentation:provider==='codex'?'https://developers.openai.com/siwc/token-sharing-open-source':provider==='claude'?'https://code.claude.com/docs/en/legal-and-compliance':null};}
module.exports={authentication,review};
