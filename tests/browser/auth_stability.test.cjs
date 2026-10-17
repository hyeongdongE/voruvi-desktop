"use strict";
const {test}=require("node:test"),assert=require("node:assert/strict");
const {spawn}=require("node:child_process"),{once}=require("node:events");
const path=require("node:path"),fs=require("node:fs");
const {chromium}=require("playwright");
const root=path.resolve(__dirname,"../..");
// One-use fixture codes travel only over private child IPC, never TAP/artifacts.
const python=`
import json,signal,sys
from datetime import timedelta
from tests.test_verification_web import ProductWebFixture
from web_control_plane import operator_auth as auth
f=ProductWebFixture();clock=auth._utcnow
signal.signal(signal.SIGTERM,lambda *_:sys.exit(0))
try:
 print(json.dumps({'id':0,'port':f.server.server_port,'pid':f.f.pid}),flush=True)
 for line in sys.stdin:
  value=json.loads(line);action=value['action'];result={}
  if action=='issue':result={'code':f.grant()['exchange_code']}
  elif action=='expire':auth._utcnow=lambda:clock()+timedelta(hours=2)
  elif action=='reset':auth._utcnow=clock
  elif action=='revoke':
   with f.auth.store._connect() as c:ids=[r[0] for r in c.execute('SELECT session_id FROM operator_sessions')]
   for sid in ids:f.auth.store.revoke_session(sid)
  print(json.dumps({'id':value['id'],**result}),flush=True)
finally:auth._utcnow=clock;f.close()
`;

test("real shared-cookie tabs distinguish CSRF401, expiry, revocation, host and network UX",{timeout:90000},async()=>{
 const child=spawn("python",["-u","-c",python],{cwd:root,stdio:["pipe","pipe","ignore"]});
 let browser,buffer="",counter=0;const pending=new Map();
 const wait=id=>new Promise((resolve,reject)=>{
  const timer=setTimeout(()=>{pending.delete(id);reject(Error("fixture IPC timeout"));},15000);
  pending.set(id,value=>{clearTimeout(timer);resolve(value);});
 });
 const readyPromise=wait(0);
 child.stdout.on("data",data=>{
  buffer+=data;
  while(buffer.includes("\n")){
   const end=buffer.indexOf("\n"),line=buffer.slice(0,end);buffer=buffer.slice(end+1);
   const value=JSON.parse(line),done=pending.get(value.id);pending.delete(value.id);if(done)done(value);
  }
 });
 const rpc=async action=>{const id=++counter,promise=wait(id);child.stdin.write(JSON.stringify({id,action})+"\n");return promise;};
 try{
  const ready=await readyPromise,base=`http://127.0.0.1:${ready.port}`;
  browser=await chromium.launch({headless:true});const context=await browser.newContext();
  const requests=new WeakMap(),events=[];let requestSequence=0,responseMode="REAL_HTTP";
  context.on("request",request=>{
   const url=new URL(request.url());if(!url.pathname.startsWith("/api/"))return;
   const id="browser-request-"+(++requestSequence);requests.set(request,id);
   events.push({request_id:id,event:"request",method:request.method(),endpoint:url.pathname,
    fixture_id:"browser-fixture-1",process_id:child.pid,time_utc:new Date().toISOString()});
  });
  context.on("response",response=>{
   const request=response.request(),id=requests.get(request);if(!id)return;
   events.push({request_id:id,event:"response",method:request.method(),endpoint:new URL(request.url()).pathname,
    status:response.status(),response_mode:responseMode,fixture_id:"browser-fixture-1",process_id:child.pid,time_utc:new Date().toISOString()});
  });
  const a=await context.newPage();await a.goto(base);await a.waitForFunction(()=>window.__operatorAuth);
  const login=async page=>{
   const issued=await rpc("issue");
   await page.evaluate(()=>{window.__previousTestAuth=window.__operatorAuth.session;});
   await page.locator('[data-shell-view="system"]').click();
   await page.locator("#operator-exchange-code").fill(issued.code);
   await page.locator("#operator-auth-form button").click();
   await page.waitForFunction(()=>window.__operatorAuth.session && window.__operatorAuth.session!==window.__previousTestAuth && window.__verificationWorkspace?.context);
  };
  const read=page=>page.evaluate(async()=> (await fetch("/api/auth/session")).status);
  const write=page=>page.evaluate(async pid=>(await fetch(`/api/verification/projects/${pid}/drafts`,{
   method:"POST",headers:{"Content-Type":"application/json","X-CSRF-Token":window.__operatorAuth.csrfToken},body:"{}"})).status,ready.pid);
  await login(a);assert.equal(await read(a),200);console.log("auth-fixture phase: initial-login");
  const cookies=await context.cookies(base+"/api/auth/session"),cookie=cookies.find(c=>c.name==="aicp_operator");
  assert.ok(cookie.httpOnly);assert.equal(cookie.sameSite,"Strict");assert.equal(cookie.path,"/api");assert.equal(cookie.secure,false);
  const b=await context.newPage();await b.goto(base);await b.waitForFunction(()=>window.__operatorAuth?.session && window.__verificationWorkspace?.context);
  await a.locator("#assurance-open").click();
  const draft="TEST authentication recovery draft";
  await a.locator("#work-request-instruction").fill(draft);await a.locator("#work-request-criteria").fill("VALUE equals 1");
  assert.equal(await read(a),200);assert.equal(await write(a),401);
  const rejected=a.waitForResponse(r=>r.url().endsWith("/drafts") && r.request().method()==="POST");
  await a.locator("#work-request-submit").click();assert.equal((await rejected).status(),401);
  assert.equal(await a.locator("#work-request-instruction").inputValue(),draft);
  assert.equal(await a.evaluate(()=>Boolean(window.__operatorAuth.session)),true);
  await a.evaluate(()=>window.__operatorAuth.readback());assert.equal(await write(a),400);console.log("auth-fixture phase: explicit-csrf-recovery");
  // A second login replaces the shared cookie but not the other tab's memory.
  await login(b);assert.equal(await read(a),200);assert.equal(await write(a),401);console.log("auth-fixture phase: shared-cookie-relogin");
  await a.evaluate(()=>window.__operatorAuth.readback());assert.equal(await write(a),400);console.log("auth-fixture phase: explicit-csrf-recovery");
  await a.reload();await a.waitForFunction(()=>window.__operatorAuth?.session);assert.equal(await read(a),200);
  const restored=await browser.newContext({storageState:await context.storageState()});
  const restoredPage=await restored.newPage();await restoredPage.goto(base);
  await restoredPage.waitForFunction(()=>window.__operatorAuth?.session);assert.equal(await read(restoredPage),200);
  const localhost=await context.newPage();await localhost.goto(`http://localhost:${ready.port}`);
  assert.equal(await read(localhost),401);await localhost.close();
  await rpc("expire");assert.equal(await read(a),401);await rpc("reset");
  await login(a);await rpc("revoke");assert.equal(await read(a),401);
  await login(a);await context.clearCookies();assert.equal(await read(a),401);
  // No server logout route exists: clear-cookie and canonical revoke are separate.
  await login(a);await a.locator('[data-shell-view="assurance"]').click();await a.locator("#work-request-instruction").fill(draft);
  await a.route("**/api/auth/session",route=>route.abort("failed"));
  assert.equal(await a.evaluate(()=>window.__operatorAuth.readback().then(()=>"ok",()=>"network-error")),"network-error");
  assert.equal(await a.evaluate(()=>Boolean(window.__operatorAuth.session)),true);
  assert.equal(await a.locator("#work-request-instruction").inputValue(),draft);
  await a.unroute("**/api/auth/session");
  const observations={historical_cause:"NOT_DETERMINED_BY_THIS_BROWSER_SCENARIO",shared_tab_csrf401:true,
   shared_cookie_relogin_csrf401:true,authenticated_get_after_csrf401:200,
   explicit_readback_recovers_csrf:true,rejected_write_keeps_draft:true,network_error_keeps_draft:true,
   cookie_host_only:true,session_restore_from_saved_browser_state:true,server_logout_route:false,
   limitations:[]};
  for(const status of [403,503]){
   await a.evaluate(()=>window.__operatorAuth.readback());
   responseMode="BROWSER_INTERCEPT_"+status;
   await a.route("**/api/auth/session",route=>route.fulfill({status,contentType:"application/json",body:'{"ok":false}'}));
   await a.evaluate(()=>window.__operatorAuth.readback());
   const cleared=await a.evaluate(()=>window.__operatorAuth.session===null);
   observations.limitations.push({status,clears_client_session:cleared,message:await a.locator("#operator-auth-status").innerText()});
   assert.equal(await a.locator("#work-request-instruction").inputValue(),draft);
   await a.unroute("**/api/auth/session");responseMode="REAL_HTTP";
  }
  const output=path.join(root,"_workspace/auth-stability/browser");fs.mkdirSync(output,{recursive:true});
  fs.writeFileSync(path.join(output,"observations.json"),JSON.stringify(observations,null,2));
  fs.writeFileSync(path.join(output,"requests.json"),JSON.stringify(events,null,2));
  await restored.close();await context.close();console.log("auth-fixture phase: all-observations-recorded");
 }finally{
  if(browser)await browser.close();
  if(child.exitCode===null && child.signalCode===null){const exited=once(child,"exit");child.kill("SIGTERM");await exited;}
 }
});
