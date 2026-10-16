"use strict";
const {test}=require("node:test"),assert=require("node:assert/strict");
const {spawn}=require("node:child_process"),{once}=require("node:events");
const fs=require("node:fs"),path=require("node:path"),crypto=require("node:crypto");
const {chromium}=require("playwright"),{default:AxeBuilder}=require("@axe-core/playwright");
const root=path.resolve(__dirname,"../..");
const python=`
import json,signal,sys,threading
from tests.test_local_context_delivery import LocalContextDeliveryTests
t=LocalContextDeliveryTests();t.setUp()
try:
 g=t.fixture.grant(scopes=['auth.read','knowledge.manage','harness.task.start'])
 print(json.dumps({'port':t.fixture.server.server_port,'code':g['exchange_code'],'task':t.tid}),flush=True)
 def control():
  for line in sys.stdin:
   if line.strip()=='execute-test-adapter':
    result=t.dispatch(t.delivery())
    print(json.dumps({'outcome':result.outcome,'report':t.report(),
     'delivery':t.context()['deliveries'][0],
     'verification':t.fixture.adapter.detail(t.auth,t.pid,t.tid)['verification']}),flush=True)
 threading.Thread(target=control,daemon=True).start()
 signal.signal(signal.SIGTERM,lambda *_:sys.exit(0));signal.pause()
finally:t.doCleanups()
`;
test("Actual isolated Context receipt and Evidence, disconnected-device truth, bilingual desktop/mobile",{timeout:90000},async()=>{
 const child=spawn("python",["-u","-c",python],{cwd:root,stdio:["pipe","pipe","pipe"]});let browser,buffer="",waiting=[],lines=[],errors="";
 child.stderr.on("data",d=>errors+=d);
 child.stdout.on("data",d=>{buffer+=d;while(buffer.includes("\n")){const i=buffer.indexOf("\n"),line=buffer.slice(0,i);buffer=buffer.slice(i+1);const value=JSON.parse(line);if(waiting.length)waiting.shift()(value);else lines.push(value);}});
 const next=()=>new Promise((resolve,reject)=>{if(lines.length)return resolve(lines.shift());const timer=setTimeout(()=>reject(Error(errors||"fixture timeout")),25000);waiting.push(v=>{clearTimeout(timer);resolve(v);});});
 try{
  const ready=await next();browser=await chromium.launch({headless:true});const context=await browser.newContext({viewport:{width:1440,height:1050}});const page=await context.newPage();
  const pageErrors=[];page.on("pageerror",e=>pageErrors.push(e.message));
  await page.goto(`http://127.0.0.1:${ready.port}`,{waitUntil:"domcontentloaded"});await page.waitForFunction(()=>window.__brainWorkspace);
  await page.locator("#assurance-settings").click();await page.locator("#operator-exchange-code").fill(ready.code);await page.locator("#operator-auth-form button").click();
  await page.waitForFunction(()=>window.__operatorAuth.session);await page.locator("#brain-open").click();
  await page.waitForFunction(()=>window.__brainWorkspace.contextData?.contexts.length);
  await page.locator("#brain-task-context-panel > summary").click();
  assert.match(await page.locator("#brain-runner-status").innerText(),/Not connected/);
  assert.match(await page.locator("#brain-runner-status").innerText(),/Infrastructure: not measured/);
  assert.equal(await page.locator("#brain-runner-status button").count(),0,"no fake pairing or execution button");
  const result=next();child.stdin.write("execute-test-adapter\n");const trace=await result;
  assert.equal(trace.outcome,"TEST_PASS");assert.equal(trace.report.context_delivery.agent_delivery,"NOT_RUN");
  assert.ok(trace.delivery.evidence_id.startsWith("ev_"));assert.equal(trace.verification.status,"NOT_VERIFIED");
  assert.equal(trace.verification.assurance.gate.ok,false);assert.equal(trace.verification.assurance.test.status,"PASS");
  await page.locator("#brain-refresh").click();await page.waitForFunction(()=>window.__brainWorkspace.contextData?.deliveries[0]?.status==="PASS");
  if(!await page.locator("#brain-task-context-panel").evaluate(n=>n.open))await page.locator("#brain-task-context-panel > summary").click();
  await page.getByText("Execution & Evidence references",{exact:true}).click();
  assert.match(await page.locator("#brain-context-history").innerText(),/CONTEXT_DELIVERED/);
  await page.getByText("Execution & Evidence references",{exact:true}).click();
  assert.match(await page.locator("#brain-context-status").innerText(),/NOT_VERIFIED/);
  const out=path.join(root,"_workspace/mvp-local-runner",`task-${ready.task}-${Date.now()}-${crypto.randomUUID()}`);fs.mkdirSync(out,{recursive:true});
  fs.writeFileSync(path.join(out,"isolated-test-trace.json"),JSON.stringify({kind:"DISPOSABLE_TEST_NOT_LIVE_CUSTOMER",...trace},null,2),{flag:"wx"});
  for(const [width,height] of [[1440,1050],[390,844]]){
   await page.setViewportSize({width,height});
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),true);
   const axe=await new AxeBuilder({page}).include("#brain-workspace").withTags(["wcag2a","wcag2aa","wcag21aa"]).analyze();
   assert.deepEqual(axe.violations.map(v=>v.id),[]);
   await page.screenshot({path:path.join(out,`runner-context-${width}.png`),fullPage:true});
  }
  await page.locator("#brain-language").selectOption("ko");
  assert.match(await page.locator("#brain-runner-status").innerText(),/연결되지 않음/);
  assert.match(await page.locator("#brain-context-history").innerText(),/결정적 실행/);
  await page.screenshot({path:path.join(out,"runner-context-ko-390.png"),fullPage:true});
  await page.reload({waitUntil:"domcontentloaded"});await page.waitForFunction(()=>window.__brainWorkspace);await page.locator("#brain-open").click();
  await page.waitForFunction(()=>window.__brainWorkspace.contextData?.deliveries.length===1);
  assert.equal(await page.evaluate(()=>window.__brainWorkspace.contextData.local_runner.connected),false);
  assert.deepEqual(pageErrors,[]);console.log(`Local Runner screenshots: ${out}`);
 }finally{if(browser)await browser.close();child.kill("SIGTERM");await once(child,"exit").catch(()=>{});}
});
