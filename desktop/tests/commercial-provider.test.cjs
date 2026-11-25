const test=require('node:test'),assert=require('node:assert/strict');
const policy=()=>require('../local-provider-policy.cjs');
test('CLI status becomes only bounded authentication enums, not identities or credentials',()=>{
 const {authentication}=policy();
 assert.deepEqual(authentication('claude','{"loggedIn":true,"authMethod":"api_key_helper","apiKeySource":"PRIVATE-helper-output"}'),{authenticated:true,method:'API_KEY'});
 assert.deepEqual(authentication('codex','Logged in using ChatGPT\nuser@example.test'),{authenticated:true,method:'SUBSCRIPTION'});
 assert.deepEqual(authentication('codex','Logged in using an API key - sk-PRIVATE'),{authenticated:true,method:'API_KEY'});
 assert.deepEqual(authentication('claude',JSON.stringify({loggedIn:true,authMethod:'api_key',email:'PRIVATE',apiKey:'sk-PRIVATE'})),{authenticated:true,method:'API_KEY'});
 assert.deepEqual(authentication('claude','{"loggedIn":true,"authMethod":"claude.ai"}'),{authenticated:true,method:'SUBSCRIPTION'});
 for(const method of ['bedrock','vertex','foundry'])assert.equal(authentication('claude',JSON.stringify({loggedIn:true,authMethod:method})).method,'CLOUD_PROVIDER');
 assert.doesNotMatch(JSON.stringify(authentication('claude','{"loggedIn":true,"authMethod":"sk-PRIVATE"}')),/PRIVATE/);
});
test('unknown, conflicting and malformed status cannot certify an authentication method',()=>{
 const {authentication,review}=policy();
 assert.deepEqual(authentication('codex','Logged in using future method'),{authenticated:true,method:'UNKNOWN'});
 assert.equal(authentication('codex','Logged in using ChatGPT\nLogged in using an API key').method,'UNKNOWN');
 for(const text of ['null','[]','{"loggedIn":"true","authMethod":"api_key"}','not-json','{"loggedIn":false,"authMethod":"api_key"}'])assert.deepEqual(authentication('claude',text),{authenticated:false,method:'UNKNOWN'});
 assert.deepEqual(authentication('unknown','Logged in using ChatGPT'),{authenticated:false,method:'UNKNOWN'});
 assert.equal(authentication('codex','x'.repeat(70000)).method,'UNKNOWN');
 for(const provider of ['codex','claude'])for(const method of ['API_KEY','SUBSCRIPTION','CLOUD_PROVIDER','UNKNOWN','sk-PRIVATE']){const r=review(provider,method);assert.equal(r.commercial,'NOT_CONFIRMED');assert.equal(r.providerCostsIncluded,false);assert.doesNotMatch(JSON.stringify(r),/sk-PRIVATE/);}
});
test('discovery reads only CLI status through existing commands and carries safe method metadata',async()=>{
 const calls=[],{detectProviders}=require('../local-providers.cjs');
 const providers=await detectProviders({resolveBinary:async p=>p,run:async(file,args)=>{calls.push({file,args});return args[0]==='--version'?{stdout:'version 1.2.3',stderr:''}:file==='codex'?{stdout:'',stderr:'Logged in using an API key - sk-PRIVATE'}:{stdout:'{"loggedIn":true,"authMethod":"claude.ai","email":"PRIVATE"}',stderr:''};}});
 assert.equal(calls.length,4);assert.ok(calls.every(c=>c.args[0]==='--version'||c.args.join(' ')==='login status'||c.args.join(' ')==='auth status --json'));
 assert.equal(providers.find(p=>p.provider==='codex').authMethod,'API_KEY');assert.equal(providers.find(p=>p.provider==='claude').authMethod,'SUBSCRIPTION');assert.ok(providers.every(p=>p.authenticated));assert.doesNotMatch(JSON.stringify(providers),/PRIVATE/);
 assert.equal(providers.find(p=>p.provider==='claude').hostSupported,false);
});
test('connection guidance and explicit private support action do not change authentication or execution',async()=>{
 const vm=require('node:vm'),fs=require('node:fs'),path=require('node:path'),root={};for(const file of ['model.js','local-view.js','local-product.js'])vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../renderer',file),'utf8'),{globalThis:root});
 const s={local:{providers:[{provider:'codex',available:true,authenticated:true,authMethod:'API_KEY'},{provider:'claude',available:true,authenticated:true,authMethod:'SUBSCRIPTION'}]}},html=root.SupervisorLocalView.connections(s),calls=[];
 assert.match(html,/API 키/);assert.match(html,/개인 구독/);assert.match(html,/AI 사용료·서비스 연동 안내/);assert.match(html,/자동 전송하지 않아요/);assert.match(html,/data-action="product-support"/);assert.doesNotMatch(html,/<details open|type="password"/);
 assert.match(html,/설치된 공식 AI 도구/);assert.doesNotMatch(html,/지원되는 연동 방식 확인 필요|SDK 연동은 API 키/);
 const ui=root.SupervisorProduct.wire(s,{call:async(a,p)=>calls.push({a,p}),render:()=>{}});assert.equal(calls.length,0);await ui.handlers['product-support']();assert.deepEqual(JSON.parse(JSON.stringify(calls)),[{a:'local.support.export',p:{}}]);
});

test('private support outcome is visible in Settings after cancel/save/collision',async()=>{
 const vm=require('node:vm'),fs=require('node:fs'),path=require('node:path'),root={};for(const file of ['model.js','local-view.js','local-product.js'])vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../renderer',file),'utf8'),{globalThis:root});
 const s={local:{providers:[]}};let result={saved:false,reason:'EXISTS'},renders=0;const ui=root.SupervisorProduct.wire(s,{call:async()=>result,render:()=>renders++});await ui.handlers['product-support']();assert.match(root.SupervisorLocalView.connections(s),/role="status"[^>]*>[^<]*다른 이름/);result={saved:true};await ui.handlers['product-support']();assert.match(root.SupervisorLocalView.connections(s),/저장했어요/);result={saved:false};await ui.handlers['product-support']();assert.match(root.SupervisorLocalView.connections(s),/취소했어요/);assert.equal(renders,3);
});
