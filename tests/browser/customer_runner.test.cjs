"use strict";
const {test}=require("node:test"),assert=require("node:assert/strict");
const {spawn}=require("node:child_process"),{once}=require("node:events");
const fs=require("node:fs"),path=require("node:path"),crypto=require("node:crypto");
const {chromium}=require("playwright"),{default:AxeBuilder}=require("@axe-core/playwright");
const root=path.resolve(__dirname,"../..");
const python=`
import json,signal,sys,threading,time
from datetime import datetime,timezone
from harness.customer_runner import State
from tests.test_customer_runner import CustomerRunnerTests
t=CustomerRunnerTests();t.setUp();client=None
try:
 g=t.fixture.grant(scopes=['auth.read','knowledge.manage','harness.task.start'])
 print(json.dumps({'port':t.fixture.server.server_port,'code':g['exchange_code'],'task':t.tid,'request':t.request_value}),flush=True)
 def control():
  global client
  for line in sys.stdin:
   message=json.loads(line)
   if message['action']=='pair':
    t.cli('pair',input=message['code']+'\\n')
    State(t.state).write('provider-observations.json',[{'provider':p,'version':v,'binary_sha256':'a'*64,
     'authentication':'REAUTHENTICATION_REQUIRED','auth_method':'none','observed_at':datetime.now(timezone.utc).isoformat(),
     'test_only':True} for p,v in [('claude','2.1.284'),('codex','0.160.1')]])
    client=t.cli('run','--share-provider-status',wait=False)
    print(json.dumps({'paired':True}),flush=True)
   elif message['action']=='trace':
    job=t.finished()
    print(json.dumps({'kind':'SEPARATE_DEV_PROCESS_NOT_LIVE_CUSTOMER_OR_PROVIDER','job':job,'report':t.report(),
     'verification':t.fixture.adapter.detail(t.auth,t.pid,t.tid)['verification'],
     'delivery':t.context()['deliveries'][0]}),flush=True)
 threading.Thread(target=control,daemon=True).start()
 signal.signal(signal.SIGTERM,lambda *_:sys.exit(0));signal.pause()
finally:
 if client and client.poll() is None:
  client.terminate()
  try:client.communicate(timeout=8)
  except Exception:client.kill();client.communicate()
 t.doCleanups()
`;
test("GUI pairing, actual outbound DEV process, scoped Context test, untrusted Evidence and revoke",{timeout:120000},async()=>{
 const child=spawn("python",["-u","-c",python],{cwd:root,stdio:["pipe","pipe","pipe"]});let browser,buffer="",lines=[],waiting=[],errors="";
 child.stderr.on("data",d=>errors+=d);child.stdout.on("data",d=>{buffer+=d;while(buffer.includes("\n")){const i=buffer.indexOf("\n"),row=JSON.parse(buffer.slice(0,i));buffer=buffer.slice(i+1);if(waiting.length)waiting.shift()(row);else lines.push(row);}});
 const next=()=>new Promise((resolve,reject)=>{if(lines.length)return resolve(lines.shift());const timer=setTimeout(()=>reject(Error(errors||"DEV Runner fixture timed out")),30000);waiting.push(v=>{clearTimeout(timer);resolve(v);});});
 try{
  const ready=await next();browser=await chromium.launch({headless:true});const context=await browser.newContext({viewport:{width:1440,height:1050}}),page=await context.newPage(),pageErrors=[];
  page.on("pageerror",e=>pageErrors.push(e.message));await page.goto(`http://127.0.0.1:${ready.port}`,{waitUntil:"domcontentloaded"});
  await page.waitForFunction(()=>window.__brainWorkspace);await page.locator("#assurance-settings").click();await page.locator("#operator-exchange-code").fill(ready.code);await page.locator("#operator-auth-form button").click();
  await page.waitForFunction(()=>window.__operatorAuth.session);await page.locator("#brain-open").click();await page.waitForFunction(()=>window.__brainWorkspace.runnerData?.pairing_available);
  assert.match(await page.locator("#brain-server-provider-readiness").innerText(),/Server AI environment · Not ready/);
  assert.match(await page.locator("#brain-server-provider-readiness").innerText(),/not your connected device/);
  assert.match(await page.locator("#brain-server-provider-readiness").innerText(),/AI execution not approved or run/);
  const readiness=await page.evaluate(()=>window.__brainWorkspace.runnerData.server_provider_readiness);
  if(readiness.worker==="MISSING"&&readiness.workspace==="PRESENT_UNVERIFIED")assert.match(await page.locator("#brain-server-provider-readiness").innerText(),/restricted workspace only/);
  assert.equal(readiness.launch_allowed,false);assert.equal(readiness.actual_provider_execution,"NOT_RUN");
  assert.equal(await page.locator("#brain-server-validation-phases li").count(),4);
  assert.match(await page.locator("#brain-server-validation-phases").innerText(),/Provider authentication: not checked/);
  assert.match(await page.locator("#brain-server-validation-phases").innerText(),/Independent Review: blocked/);
  assert.equal(readiness.dedicated_uid_test,"NOT_RUN");
  assert.equal(readiness.canonical_task_worker.uid996_e2e,"NOT_RUN");
  assert.equal(readiness.canonical_task_worker.production_activation,"NOT_ENABLED");
  await page.locator("#brain-server-provider-readiness details summary").click();
  assert.match(await page.locator("#brain-canonical-worker-status").innerText(),/production not enabled/);
  if(readiness.os_preparation==="FILES_PRESENT_ACCESS_PROOF_SEPARATE")assert.match(await page.locator("#brain-server-validation-phases").innerText(),/Worker account & CLI files: present/);
  if(readiness.launcher_validation==="BLOCKED_NOT_INSTALLED")assert.match(await page.locator("#brain-server-validation-phases").innerText(),/Canonical Task-to-Worker integration needs an administrator one-time test/);
  if(readiness.worker==="MISSING")assert.match(await page.locator("#brain-server-provider-readiness").innerText(),/Dedicated Worker: Not installed/);
  if(readiness.providers.find(p=>p.provider==="codex").operator_installation==="UNSAFE_FOR_WORKER")assert.match(await page.locator("#brain-server-provider-readiness").innerText(),/Codex — Operator installation: Security check failed/);
  await page.getByText("Connect your Linux device",{exact:true}).click();
  // Deterministic response-time race: a read started before form focus must not
  // replace the newly entered public request or its explicit consent.
  let releaseRead,readQueued;
  const heldRead=new Promise(resolve=>{releaseRead=resolve;}),queuedRead=new Promise(resolve=>{readQueued=resolve;});
  const runnerRoute="**/api/verification/projects/*/runners";
  await page.route(runnerRoute,async route=>{const response=await route.fetch();readQueued();await heldRead;await route.fulfill({response});});
  await page.evaluate(()=>{const workspace=window.__brainWorkspace;window.__testPendingRunnerRead=workspace.loadRunners(workspace.sequence);});
  await queuedRead;
  await page.locator("#brain-runner-request").fill(JSON.stringify(ready.request));assert.equal(await page.locator("#brain-runner-pair").isDisabled(),true);
  await page.locator("#brain-runner-consent").check();releaseRead();await page.evaluate(()=>window.__testPendingRunnerRead);
  assert.equal(await page.locator("#brain-runner-consent").isChecked(),true,"in-flight refresh must preserve explicit consent while the form is focused");
  assert.equal(await page.locator("#brain-runner-request").inputValue(),JSON.stringify(ready.request));
  await page.unroute(runnerRoute);
  await page.route(runnerRoute,route=>route.fulfill({status:503,contentType:"application/json",body:JSON.stringify({error:"TEST unavailable"})}));
  await page.evaluate(()=>window.__brainWorkspace.loadRunners(window.__brainWorkspace.sequence));
  assert.equal(await page.locator("#brain-runner-consent").isChecked(),false,"failed refresh withdraws consent until status is read again");
  assert.equal(await page.locator("#brain-runner-request").inputValue(),JSON.stringify(ready.request),"failed refresh keeps the public device request");
  assert.equal(await page.locator("#brain-runner-pair").isDisabled(),true);
  await page.locator("#brain-runner-consent").check();assert.equal(await page.locator("#brain-runner-pair").isDisabled(),true,"new checkbox input cannot override unknown status");
  await page.unroute(runnerRoute);await page.evaluate(()=>window.__brainWorkspace.loadRunners(window.__brainWorkspace.sequence));
  await page.getByText("Connect your Linux device",{exact:true}).click();
  await page.locator("#brain-runner-request").fill(JSON.stringify(ready.request));await page.locator("#brain-runner-consent").check();
  assert.equal(await page.locator("#brain-runner-pair").isDisabled(),false);
  const priorRevision=await page.evaluate(()=>{const w=window.__brainWorkspace,revision=w.runnerData.expected_revision;w.runnerData={...w.runnerData,expected_revision:"TEST-changed-subject"};w.renderRunners();return revision;});
  assert.equal(await page.locator("#brain-runner-consent").isChecked(),false,"changed revision must invalidate pairing consent");
  assert.equal(await page.locator("#brain-runner-request").inputValue(),"");
  await page.evaluate(revision=>{const w=window.__brainWorkspace;w.runnerData={...w.runnerData,expected_revision:revision};w.renderRunners();},priorRevision);
  await page.getByText("Connect your Linux device",{exact:true}).click();
  await page.locator("#brain-runner-request").fill(JSON.stringify(ready.request));await page.locator("#brain-runner-consent").check();await page.locator("#brain-runner-pair").click();await page.waitForFunction(()=>window.__brainWorkspace.pairingCode&&!window.__brainWorkspace.busy);
  const code=await page.locator(".brain-pairing-code").innerText();
  assert.equal(await page.evaluate(value=>JSON.stringify(localStorage).includes(value),code),false);
  const response=next();child.stdin.write(JSON.stringify({action:"pair",code})+"\n");assert.equal((await response).paired,true);
  await page.waitForFunction(()=>window.__brainWorkspace.runnerData?.runners[0]?.connected);
  await page.waitForFunction(()=>window.__brainWorkspace.runnerData?.runners[0]?.provider_observations.length===2);
  assert.equal(await page.locator('.brain-provider-observation').count(),2);
  assert.match(await page.locator('.brain-provider-observation').first().innerText(),/TEST CLI/);
  assert.match(await page.locator('.brain-provider-observation').first().innerText(),/Unverified/);
  assert.match(await page.locator('.brain-provider-observation').first().innerText(),/Sign in directly/);
  await page.locator("#brain-refresh").click();await page.waitForFunction(()=>window.__brainWorkspace.contextData?.approved&&!window.__brainWorkspace.busy);
  if(!await page.locator("#brain-task-context-panel").evaluate(n=>n.open))await page.locator("#brain-task-context-panel > summary").click();
  await page.locator("#brain-context-choices input").check();await page.locator("#brain-context-consent").check();await page.locator("#brain-context-prepare").click();
  await page.waitForFunction(()=>window.__brainWorkspace.contextData?.contexts[0]?.validity==="CURRENT"&&!window.__brainWorkspace.busy);
  assert.equal(await page.locator("#brain-runner-run").isDisabled(),true);await page.locator("#brain-runner-task-consent").check();await page.locator("#brain-runner-run").click();
  await page.waitForFunction(()=>window.__brainWorkspace.runnerData?.jobs[0]?.finished);
  const traced=next();child.stdin.write(JSON.stringify({action:"trace"})+"\n");const trace=await traced;
  assert.equal(trace.report.status,"PASS");assert.equal(trace.report.execution_trust,"UNATTESTED_CUSTOMER_RUNNER");assert.equal(trace.verification.assurance.gate.ok,false);
  assert.equal(trace.verification.assurance.test.status,"INELIGIBLE");assert.notEqual(trace.verification.status,"VERIFIED");
  await page.locator("#brain-refresh").click();await page.waitForFunction(()=>window.__brainWorkspace.contextData?.deliveries.length===1);
  if(!await page.locator("#brain-task-context-panel").evaluate(n=>n.open))await page.locator("#brain-task-context-panel > summary").click();
  assert.match(await page.locator("#brain-context-history").innerText(),/Device reported PASS · untrusted/);
  await page.locator("#brain-runner-provider-details > summary").click();
  const tools=await page.locator("#brain-runner-provider-details").innerText();
  assert.match(tools,/Claude Code/);assert.match(tools,/Codex/);assert.match(tools,/Authentication: not checked/);
  assert.match(tools,/inspect-provider/);assert.equal(await page.locator("#brain-runner-provider-details button").count(),0);
  await page.locator(".brain-native-diagnostic > summary").first().click();
  assert.match(await page.locator(".brain-native-diagnostic").first().innerText(),/diagnose-provider/);
  assert.match(await page.locator(".brain-native-diagnostic").first().innerText(),/not uploaded here/);
  assert.match(await page.locator(".brain-native-diagnostic").first().innerText(),/REAUTHENTICATION_REQUIRED/);
  const out=path.join(root,"_workspace/mvp-customer-runner",`task-${ready.task}-${Date.now()}-${crypto.randomUUID()}`);fs.mkdirSync(out,{recursive:true});
  fs.writeFileSync(path.join(out,"dev-runner-trace.json"),JSON.stringify(trace,null,2),{flag:"wx"});
  for(const [width,height] of [[1440,1050],[390,844]]){
   await page.setViewportSize({width,height});assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),true);
   const axe=await new AxeBuilder({page}).include("#brain-workspace").withTags(["wcag2a","wcag2aa","wcag21aa"]).analyze();assert.deepEqual(axe.violations.map(v=>({id:v.id,targets:v.nodes.map(n=>n.target)})),[]);
   await page.screenshot({path:path.join(out,`device-connected-${width}.png`),fullPage:true});
  }
  await page.locator("#brain-runner-provider-details > summary").click();
  await page.locator("#brain-task-context-panel > summary").click();
  for(const [width,height] of [[1440,1050],[390,844]]){
   await page.setViewportSize({width,height});
   await page.screenshot({path:path.join(out,`device-overview-${width}.png`),fullPage:true});
  }
  await page.locator("#brain-language").selectOption("ko");
  if(!await page.locator("#brain-runner-provider-details").evaluate(n=>n.open))await page.locator("#brain-runner-provider-details > summary").click();
  assert.match(await page.locator("#brain-runner-provider-details").innerText(),/인증 상태: 확인하지 않음/);
  assert.match(await page.locator("#brain-server-provider-readiness").innerText(),/서버 AI 실행 환경 · 준비되지 않음/);
  assert.match(await page.locator("#brain-server-provider-readiness").innerText(),/고객 인증 필요/);
  assert.equal(await page.locator("#brain-server-provider-readiness button").count(),0);
  await page.locator(".brain-native-diagnostic > summary").first().click();
  assert.match(await page.locator(".brain-native-diagnostic").first().innerText(),/서버에 업로드되지 않으며/);
  await page.screenshot({path:path.join(out,"device-result-ko-390.png"),fullPage:true});
  await page.getByRole("button",{name:"기기 연결 해제",exact:true}).click();await page.waitForFunction(()=>window.__brainWorkspace.runnerData?.runners[0]?.status==="REVOKED");
  assert.equal(await page.locator('.brain-provider-observation').count(),0);
  assert.match(await page.locator("#brain-runner-status").innerText(),/연결되지 않음/);
  await page.reload({waitUntil:"domcontentloaded"});await page.waitForFunction(()=>window.__brainWorkspace);await page.locator("#brain-open").click();
  await page.waitForFunction(()=>window.__brainWorkspace.runnerData?.runners[0]?.status==="REVOKED");
  assert.equal(await page.evaluate(()=>window.__brainWorkspace.runnerData.runners[0].connected),false);
  assert.deepEqual(pageErrors,[]);console.log(`Customer DEV Runner screenshots: ${out}`);
 }finally{if(browser)await browser.close();child.kill("SIGTERM");await once(child,"exit").catch(()=>{});}
});
