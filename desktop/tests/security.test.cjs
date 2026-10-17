const test=require('node:test');const assert=require('node:assert/strict');
const {validateAction, trustedSender, assetPath}=require('../security.cjs');
const {CompanyClient}=require('../company-client.cjs');
test('IPC denies unknown operation, path injection and untrusted frames',()=>{
 assert.throws(()=>validateAction('shell.execute',{}));
 assert.throws(()=>validateAction('knowledge.import',{path:'C:/private.txt',consent:true}));
 assert.throws(()=>validateAction('knowledge.read',{source_id:'x',path:'ignored'}));
 assert.throws(()=>validateAction('files.pick',{path:'arbitrary'}));
 assert.throws(()=>validateAction('files.select',{paths:['C:/private.txt']}));
 assert.throws(()=>validateAction('draft.save',{instruction:42}));
 assert.doesNotThrow(()=>validateAction('knowledge.import',{selection_ids:['ticket'],consent:true}));
 const frame={url:'supervisor://app/index.html'};const wc={mainFrame:frame};
 assert.equal(trustedSender({sender:wc,senderFrame:frame},wc),true);
 assert.equal(trustedSender({sender:wc,senderFrame:{url:frame.url}},wc),false);
 frame.url='https://example.invalid';assert.equal(trustedSender({sender:wc,senderFrame:frame},wc),false);
});
test('asset protocol rejects traversal, secrets and non-app origins',()=>{
 assert.equal(assetPath('supervisor://app/index.html','/bundle'),require('node:path').join('/bundle','renderer','index.html'));
 for(const url of ['supervisor://evil/index.html','supervisor://app/../package.json','supervisor://app/%2e%2e/package.json','supervisor://app/settings.json','supervisor://app/index.html?q=1']) assert.throws(()=>assetPath(url,'/bundle'));
});
test('Company transport does not accept a production or remote endpoint',()=>{
 for(const url of ['https://example.com','http://127.0.0.1:123/x','http://user:pass@localhost:123','http://127.0.0.1:123/']){
  assert.throws(()=>new CompanyClient({baseURL:url,fixtureId:'test',fixtureMode:false}));
 }
 assert.throws(()=>new CompanyClient({baseURL:'http://100.75.54.117:22',fixtureId:'test',fixtureMode:true}));
});
test('fixture identity is required before any request that can mutate authentication',async()=>{
 let calls=[];const client=new CompanyClient({baseURL:'http://127.0.0.1:1234',fixtureId:'TEST-instance',fixtureMode:true,
 transport:async(url,options)=>{calls.push({url,options});return {status:200,headers:new Headers(),json:async()=>({ok:true})};}});
 await assert.rejects(()=>client.invoke('auth.exchange',{exchange_code:'synthetic'}),/Fixture/);
 assert.equal(calls.length,1);assert.ok(calls[0].url.endsWith('/api/health'));
});
test('Company cookies and CSRF stay private, request routes and revision are exact',async()=>{
 let calls=[];
 const transport=async(url,options)=>{
  calls.push({url,options});
  if(url.endsWith('/api/health'))return {status:200,headers:new Headers(),json:async()=>({development_fixture_id:'TEST-instance'})};
  if(url.endsWith('/api/auth/exchange'))return {status:200,headers:new Headers({'set-cookie':'aicp_operator=PRIVATE_VALUE; HttpOnly; SameSite=Strict; Path=/'}),json:async()=>({ok:true,csrf_token:'PRIVATE_CSRF',operator_session:{operator_id:'TEST-operator',scopes:['harness.task.create']}})};
  return {status:201,headers:new Headers(),json:async()=>({ok:true,task_id:7})};
 };
 const c=new CompanyClient({baseURL:'http://127.0.0.1:1234',fixtureId:'TEST-instance',fixtureMode:true,transport});
 const login=await c.invoke('auth.exchange',{exchange_code:'TEST-exchange'});
 assert.equal(login.authenticated,true);assert.doesNotMatch(JSON.stringify(login),/PRIVATE_|csrf|cookie/i);
 await c.invoke('company.draft',{project_id:3,body:{idempotency_key:'TEST-idem',expected_revision:'TEST-rev',instruction:'TEST original',criteria:['TEST exact'],target_commit:'a'.repeat(40),parent_task_id:null}});
 const last=calls.at(-1);assert.ok(last.url.endsWith('/api/verification/projects/3/drafts'));
 assert.equal(last.options.headers.Origin,'http://127.0.0.1:1234');
 assert.equal(last.options.headers['X-CSRF-Token'],'PRIVATE_CSRF');
 assert.equal(JSON.parse(last.options.body).expected_revision,'TEST-rev');
 assert.equal(last.options.redirect,'error');
});
test('Company 403 keeps auth, 401 keeps draft external state, no automatic retry',async()=>{
 let calls=0;const c=new CompanyClient({baseURL:'http://127.0.0.1:1234',fixtureId:'TEST',fixtureMode:true,
 transport:async(url)=>{calls++;return {status:url.endsWith('/api/health')?200:403,headers:new Headers(),json:async()=>url.endsWith('/api/health')?{development_fixture_id:'TEST'}:{error:'denied'}};}});
 c.session={operator_id:'TEST'};c.cookie='private';c.csrf='private';
 await assert.rejects(()=>c.invoke('company.projects',{}),e=>e.status===403);
 assert.equal(c.session.operator_id,'TEST');assert.equal(calls,2);
});

test('nested server provenance paths and secrets cannot cross renderer IPC',()=>{
 const {publicDTO}=require('../company-client.cjs');
 const raw={task:{instruction:'TEST original'},evidence:[{artifact_ref:'/tmp/private',hash:'a'.repeat(64),detail:{csrf_token:'private'}}],result:{artifact_refs:['C:\\private\\test.txt']}};
 const out=publicDTO(raw);assert.equal(out.task.instruction,'TEST original');assert.equal(out.evidence[0].hash,'a'.repeat(64));assert.doesNotMatch(JSON.stringify(out),/private|csrf_token/);
});

test('Company DTO does not disclose evolved credential keys or credential values',()=>{
 const {publicDTO}=require('../company-client.cjs');
 const out=publicDTO({authorization:'Bearer private', 'set-cookie':'private',api_key:'private',private_key:'private',summary:'sk-proj-'+'X'.repeat(40),title:'Safe TEST title'});
 assert.doesNotMatch(JSON.stringify(out),/private|sk-proj-|XXXXXXXX/);assert.equal(out.title,'Safe TEST title');
});

test('camelCase and existing Gateway credential formats stay private',()=>{
 const {publicDTO}=require('../company-client.cjs');
 for(const value of ['AKIA0123456789ABCDEF','github_pat_'+'X'.repeat(32),'password = '+ 'X'.repeat(12)]){
  const out=publicDTO({csrfToken:'PRIVATE',apiKey:'PRIVATE',privateKey:'PRIVATE',sessionToken:'PRIVATE',exchangeCode:'PRIVATE',summary:value,title:'Safe'});
  assert.deepEqual(out,{summary:'[비공개 값]',title:'Safe'});
 }
});

test('Company response framing caps bytes and object depth before recursive projection',async()=>{
 const {readJSON}=require('../company-client.cjs');
 await assert.rejects(()=>readJSON(new Response('x'.repeat(2*1024*1024+1))),/응답/);
 let deep={};for(let n=0;n<30;n++)deep={child:deep};
 await assert.rejects(()=>readJSON(new Response(JSON.stringify(deep))),/응답/);
 assert.deepEqual(await readJSON(new Response('{"ok":true}')),{ok:true});
});

test('embedded operational artifact paths are redacted without changing array DTO types',()=>{
 const {publicDTO}=require('../company-client.cjs');const out=publicDTO({runs:[{summary:'PASS; evidence=_workspace/verification/TEST.json; Review required'}],artifact_refs:['_workspace/verification/TEST.json']});
 assert.doesNotMatch(JSON.stringify(out),/_workspace/);assert.ok(Array.isArray(out.artifact_refs));assert.match(out.runs[0].summary,/PASS/);
});

test('auth changes during health preflight cancel the unsent Company mutation',async()=>{let release,writes=0;const health=new Promise(r=>release=r);const c=new CompanyClient({baseURL:'http://127.0.0.1:1234',fixtureId:'TEST',fixtureMode:true,transport:async url=>{if(url.endsWith('/api/health')){await health;return {status:200,headers:new Headers(),json:async()=>({development_fixture_id:'TEST'})};}writes++;return {status:200,headers:new Headers(),json:async()=>({task_id:7})};}});c.cookie='TEST-private';c.csrf='TEST-private';const pending=c.invoke('company.approve',{project_id:1,task_id:7,body:{idempotency_key:'TEST-key',expected_revision:'a'.repeat(64),max_micros:0,project_limit_micros:0}});await c.invoke('auth.clear');release();await assert.rejects(()=>pending,e=>e.code==='AUTH_CONTEXT_CHANGED');assert.equal(writes,0);});
test('safe Company 409 discriminator preserves indeterminate versus definite stale',async()=>{for(const code of ['COMMAND_OUTCOME_INDETERMINATE','CANONICAL_CONFLICT']){const c=new CompanyClient({baseURL:'http://127.0.0.1:1234',fixtureId:'TEST',fixtureMode:true,transport:async url=>({status:url.endsWith('/api/health')?200:409,headers:new Headers(),json:async()=>url.endsWith('/api/health')?{development_fixture_id:'TEST'}:{error:code,detail:'PRIVATE_NOT_ECHOED'}})});await assert.rejects(()=>c.invoke('company.projects'),e=>e.code===code&&!e.message.includes('PRIVATE'));}});

test('late authentication response body cannot revive a logged-out private session',async()=>{let release,started;const body=new Promise(r=>release=r),entered=new Promise(r=>started=r);const c=new CompanyClient({baseURL:'http://127.0.0.1:1234',fixtureId:'TEST',fixtureMode:true,transport:async url=>({status:200,headers:new Headers(),json:async()=>{if(url.endsWith('/api/health'))return {development_fixture_id:'TEST'};started();await body;return {csrf_token:'TEST-private',operator_session:{principal_id:'TEST-old'}};}})});c.cookie='TEST-private';const pending=c.invoke('auth.session');await entered;await c.invoke('auth.clear');release();await assert.rejects(()=>pending,e=>e.code==='AUTH_RESPONSE_STALE');assert.equal(c.session,null);assert.equal(c.csrf,null);assert.equal(c.cookie,null);});
