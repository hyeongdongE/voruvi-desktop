"use strict";
const {test}=require("node:test");
const assert=require("node:assert/strict");
const {spawn}=require("node:child_process");
const {once}=require("node:events");
const path=require("node:path");
const fs=require("node:fs");
const {chromium}=require("playwright");
const {default:AxeBuilder}=require("@axe-core/playwright");
const root=path.resolve(__dirname,"../..");
async function refreshUntilTestPass(page) {
 const deadline=Date.now()+25000;
 while(Date.now()<deadline){
  await page.locator("#verification-refresh").click();
  await page.waitForFunction(()=>window.__verificationWorkspace.detail!==null);
  const value=await page.evaluate(()=>window.__verificationWorkspace.detail?.verification||null);
  // The request's own readback may clear detail between separate browser
  // evaluations. Keep polling the real UI; never substitute a PASS.
  if(!value){await page.waitForTimeout(100);continue;}
  if(value.execution_result?.status==="PASS")return;
  if(["FAILED","STALE"].includes(value.status))assert.fail(JSON.stringify(value));
  await page.waitForTimeout(300);
 }
 assert.fail(JSON.stringify(await page.evaluate(()=>window.__verificationWorkspace.detail?.verification)));
}
const python=`
import json,signal,sys,threading,time
from unittest.mock import patch
from tests.test_verification_web import ProductWebFixture
from harness.dispatcher import ReadyTaskDispatcher
f=ProductWebFixture(isolated=True)
stop=threading.Event()
def worker():
 with patch('harness.dispatcher._invoke_supervisor',side_effect=AssertionError('Provider forbidden in TEST')):
  dispatcher=ReadyTaskDispatcher(f.f.root)
  while not stop.wait(.2): dispatcher.dispatch_once()
thread=threading.Thread(target=worker);thread.start()
try:
 grant=f.grant()
 print(json.dumps({'port':f.server.server_port,'code':grant['exchange_code']}),flush=True)
 signal.signal(signal.SIGTERM,lambda *_:sys.exit(0))
 signal.pause()
finally:stop.set();thread.join(timeout=40);f.close()
`;
test("GUI runs actual isolated tests, preserves Review block after reload, and revalidates a new version",{timeout:60000},async()=>{
 const child=spawn("python",["-u","-c",python],{cwd:root,stdio:["ignore","pipe","pipe"]});let browser;
 try {
  const ready=await new Promise((resolve,reject)=>{
   let stdout="",stderr="";const timer=setTimeout(()=>reject(Error(stderr || "TEST server startup timeout")),15000);
   child.stderr.on("data",data=>stderr+=data);
   child.once("exit",code=>{clearTimeout(timer);reject(Error(`TEST fixture exit ${code}: ${stderr}`));});
   child.stdout.on("data",data=>{stdout+=data;if(stdout.includes("\n")){clearTimeout(timer);resolve(JSON.parse(stdout.split("\n")[0]));}});
  });
  browser=await chromium.launch({headless:true});const context=await browser.newContext({viewport:{width:1440,height:1000}});const page=await context.newPage();
  await page.goto(`http://127.0.0.1:${ready.port}`,{waitUntil:"domcontentloaded"});
  await page.waitForFunction(()=>window.__verificationWorkspace);
  await page.locator("#assurance-settings").click();await page.locator("#operator-exchange-code").fill(ready.code);await page.locator("#operator-auth-form button").click();
  await page.waitForFunction(()=>window.__verificationWorkspace.context!==null);
  await page.locator("#assurance-open").click();
  await page.locator("#verification-connections > summary").click();
  assert.equal(await page.locator("#verification-connection-options > li").count(),4);
  assert.match(await page.locator("#verification-connection-fee").innerText(),/proposed.*not unlimited/);
  assert.match(await page.locator("#verification-connection-policy").innerText(),/not the default/);
  assert.equal(await page.locator("#verification-connection-options button").count(),0);
  await page.locator("#work-request-instruction").fill("TEST-only: verify the committed application");
  await page.locator("#work-request-criteria").fill("VALUE equals 1");await page.locator("#work-request-submit").click();
  await page.waitForFunction(()=>window.__verificationWorkspace.detail?.verification?.contract?.version===1);
  assert.equal(await page.locator("#verification-run").isDisabled(),true);
  await page.locator("#verification-approve").click();await page.waitForFunction(()=>window.__verificationWorkspace.detail?.verification.status==="NOT_VERIFIED");
  assert.equal(await page.locator("#verification-run").isEnabled(),true);
  await page.locator("#verification-run").click();
  await page.waitForFunction(()=>window.__verificationWorkspace.detail?.verification.execution_state!=="NOT_REQUESTED");
  await refreshUntilTestPass(page);
  assert.equal(await page.locator("#assurance-verdict strong").innerText(),"Not yet verified");
  assert.match(await page.locator("#verification-next").innerText(),/Independent Review/);
  assert.match(await page.locator("#verification-cost").innerText(),/\$0\.000000/);
  assert.equal(await page.locator("#verification-stage-test").innerText(),"Passed");
  assert.equal(await page.locator("#verification-stage-review").innerText(),"Blocked · not run");
  assert.equal(await page.locator("#verification-stage-completion").innerText(),"Not complete");
  assert.match(await page.locator("#verification-cost").innerText(),/Total cost: unknown/);
  assert.equal(await page.evaluate(()=>window.__verificationWorkspace.detail.verification.execution_result.execution_cost_type),"DETERMINISTIC");
  await page.locator("#verification-review-prerequisites > summary").click();
  assert.equal(await page.locator("#verification-review-blockers > li").count(),2);
  assert.match(await page.locator("#verification-review-blockers").innerText(),/Reapproving the test budget cannot fix this/);
  assert.equal(await page.locator("#verification-run").isDisabled(),true);
  await page.reload({waitUntil:"domcontentloaded"});await page.waitForFunction(()=>window.__verificationWorkspace?.detail?.verification.execution_result?.status==="PASS");
  await page.locator("#verification-review-prerequisites > summary").click();
  await page.locator("#verification-connections > summary").click();
  const out=path.join(root,"_workspace/mvp-task-context",`execution-regression-${Date.now()}-${process.pid}`);fs.mkdirSync(out,{recursive:true});
  for(const [width,height] of [[1440,1100],[390,844]]){
   await page.setViewportSize({width,height});if(width<800)await page.locator("#assurance-evidence-tab").click();
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),true);
   const axe=await new AxeBuilder({page}).include("#assurance-workspace").withTags(["wcag2a","wcag2aa","wcag21aa"]).analyze();
   assert.deepEqual(axe.violations.map(item=>({id:item.id,targets:item.nodes.map(n=>n.target)})),[]);
   await page.screenshot({path:path.join(out,`test-pass-review-blocked-${width}.png`),fullPage:true});
  }
  await page.locator("#assurance-browse").click();
  await page.locator("#assurance-language").selectOption("ko");
  assert.equal(await page.locator("#verification-stage-test").innerText(),"통과");
  assert.equal(await page.locator("#verification-stage-review").innerText(),"차단 · 미실행");
  assert.match(await page.locator("#verification-review-blockers").innerText(),/테스트 예산을 다시 승인해도 해결되지 않습니다/);
  assert.match(await page.locator("#verification-cost").innerText(),/전체 비용: 알 수 없음/);
  assert.match(await page.locator("#verification-connection-fee").textContent(),/관리 서비스 구독료 가설/);
  await page.locator("#assurance-language").selectOption("en");
  await page.locator("#assurance-browse").click();
  await page.locator("#verification-criteria").fill("VALUE equals 1\nSource remains unchanged");await page.locator("#verification-save").click();
  await page.waitForFunction(()=>window.__verificationWorkspace.detail?.verification.contract?.version===2);
  await page.locator("#verification-approve").click();await page.waitForFunction(()=>window.__verificationWorkspace.detail?.verification.status==="NOT_VERIFIED");
  await page.locator("#verification-run").click();await refreshUntilTestPass(page);
  assert.equal(await page.locator("#assurance-verdict strong").innerText(),"Not yet verified");
 } finally {
  if(browser)await browser.close();
  if(child.exitCode===null){const stopped=once(child,"exit");child.kill("SIGTERM");await stopped;}
 }
});
