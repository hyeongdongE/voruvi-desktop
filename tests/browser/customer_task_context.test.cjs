"use strict";
const {test}=require("node:test"),assert=require("node:assert/strict");
const {spawn}=require("node:child_process"),{once}=require("node:events");
const fs=require("node:fs"),path=require("node:path"),crypto=require("node:crypto");
const {chromium}=require("playwright"),{default:AxeBuilder}=require("@axe-core/playwright");
const root=path.resolve(__dirname,"../..");
const python=`
import json,signal,sys,threading
from tests.test_customer_task_context import CustomerTaskContextTests
from tests.test_managed_knowledge import selected
t=CustomerTaskContextTests();t.setUp()
try:
 g=t.fixture.grant(scopes=['auth.read','knowledge.manage','harness.task.create','harness.task.start'])
 print(json.dumps({'port':t.fixture.server.server_port,'code':g['exchange_code'],'task':t.tid}),flush=True)
 def control():
  for line in sys.stdin:
   if line.strip()=='update-source':
    old=t.store.view()['notes'][0];t.write([selected(content='# TEST revised reference\\nUpdated approved raw source',base=old)])
    print(json.dumps({'updated':True}),flush=True)
 threading.Thread(target=control,daemon=True).start()
 signal.signal(signal.SIGTERM,lambda *_:sys.exit(0));signal.pause()
finally:t.doCleanups()
`;
test("Task-specific raw consent, real Context history, current/stale graph and bilingual mobile UI",{timeout:90000},async()=>{
 const child=spawn("python",["-u","-c",python],{cwd:root,stdio:["pipe","pipe","pipe"]});let browser;
 try{
  const ready=await new Promise((resolve,reject)=>{let out="",err="";const timer=setTimeout(()=>reject(Error(err||"startup timeout")),20000);
   child.stderr.on("data",d=>err+=d);child.once("exit",c=>{clearTimeout(timer);reject(Error(`fixture ${c}: ${err}`));});
   child.stdout.on("data",d=>{out+=d;if(out.includes("\n")){clearTimeout(timer);resolve(JSON.parse(out.split("\n")[0]));}});});
  browser=await chromium.launch({headless:true});const context=await browser.newContext({viewport:{width:1440,height:1050}});const page=await context.newPage();
  const errors=[];page.on("pageerror",e=>errors.push(e.message));
  await page.goto(`http://127.0.0.1:${ready.port}`,{waitUntil:"domcontentloaded"});await page.waitForFunction(()=>window.__brainWorkspace);
  await page.locator("#assurance-settings").click();await page.locator("#operator-exchange-code").fill(ready.code);await page.locator("#operator-auth-form button").click();
  await page.waitForFunction(()=>window.__operatorAuth.session!==null);await page.locator("#brain-open").click();
  await page.waitForFunction(()=>window.__brainWorkspace.contextData?.approved);
  await page.locator("#brain-task-context-panel > summary").click();
  assert.equal(await page.locator("#brain-context-task").inputValue(),String(ready.task));
  assert.match(await page.locator("#brain-context-criteria").innerText(),/Value equals 1/);
  assert.equal(await page.locator("#brain-context-prepare").isDisabled(),true);
  await page.locator("#brain-context-choices input").check();assert.equal(await page.locator("#brain-context-prepare").isDisabled(),true);
  await page.locator("#brain-context-consent").check();await page.locator("#brain-context-prepare").click();
  await page.waitForFunction(()=>window.__brainWorkspace.contextData?.contexts[0]?.validity==="CURRENT"&&!window.__brainWorkspace.busy);
  assert.match(await page.locator("#brain-context-history").innerText(),/CONTEXT_PREPARED/);
  assert.match(await page.locator("#brain-context-history").innerText(),/NOT_RUN/);
  assert.match(await page.locator("#brain-context-status").innerText(),/NOT_VERIFIED/);
  await page.locator(".brain-note").click();assert.match(await page.locator("#brain-detail").innerText(),new RegExp(`Task #${ready.task}.*v1`));
  const out=path.join(root,"_workspace/mvp-task-context",`task-${ready.task}-${Date.now()}-${crypto.randomUUID()}`);fs.mkdirSync(out,{recursive:true});
  for(const [width,height] of [[1440,1050],[390,844]]){
   await page.setViewportSize({width,height});await page.locator("#brain-graph-tab").click();
   assert.equal(await page.locator(".brain-graph-edge").count(),1);assert.equal(await page.locator(".brain-graph-node").count(),2);
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),true);
   const axe=await new AxeBuilder({page}).include("#brain-workspace").withTags(["wcag2a","wcag2aa","wcag21aa"]).analyze();
   assert.deepEqual(axe.violations.map(x=>({id:x.id,targets:x.nodes.map(n=>n.target)})),[]);
   await page.screenshot({path:path.join(out,`task-context-${width}.png`),fullPage:true});
  }
  await page.reload({waitUntil:"domcontentloaded"});await page.waitForFunction(()=>window.__brainWorkspace);await page.locator("#brain-open").click();
  await page.waitForFunction(()=>window.__brainWorkspace.contextData?.contexts[0]?.validity==="CURRENT");
  const updated=new Promise(resolve=>child.stdout.once("data",resolve));child.stdin.write("update-source\n");await updated;
  await page.locator("#brain-refresh").click();await page.waitForFunction(()=>window.__brainWorkspace.contextData?.contexts[0]?.validity==="STALE");
  await page.locator("#brain-language").selectOption("ko");
  await page.locator("#brain-task-context-panel > summary").click();
  assert.match(await page.locator("#brain-context-history").innerText(),/STALE/);
  assert.match(await page.locator("#brain-context-history").innerText(),/NOT_MEASURED/);
  await page.screenshot({path:path.join(out,"task-context-stale-ko-390.png"),fullPage:true});
  await page.locator("#brain-list-tab").click();await page.locator(".brain-note").click();
  await page.locator("#brain-detail").getByRole("button",{name:"Task와 실제 근거 열기",exact:true}).click();
  await page.waitForFunction(task=>window.__verificationWorkspace.detail?.task.task_id===task,ready.task);
  assert.equal(await page.locator("#assurance-workspace").isVisible(),true);
  assert.equal(await page.evaluate(()=>window.__verificationWorkspace.detail.verification.status),"NOT_VERIFIED");
  assert.deepEqual(errors,[]);console.log(`Context screenshots: ${out}`);
  await context.close();
 }finally{if(browser)await browser.close();child.kill("SIGTERM");await once(child,"exit").catch(()=>{});}
});
