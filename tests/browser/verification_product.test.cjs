"use strict";
const {test}=require("node:test");
const assert=require("node:assert/strict");
const {spawn}=require("node:child_process");
const {once}=require("node:events");
const path=require("node:path");
const fs=require("node:fs");
const {chromium}=require("playwright");
const {default:AxeBuilder}=require("@axe-core/playwright");
const {usdMicros}=require("../../web_control_plane/static/app.js");
const root=path.resolve(__dirname,"../..");
test("USD input is exact integer money, not floating point",()=>{
  assert.equal(usdMicros("0.100001"),100001);assert.equal(usdMicros("1"),1000000);
  for(const value of ["-1","0.0000001","1e6","NaN","1,000"] )assert.throws(()=>usdMicros(value));
});
const python=`
import json,signal,sys
from tests.test_verification_web import ProductWebFixture
f=ProductWebFixture()
try:
 grant=f.grant()
 print(json.dumps({'port':f.server.server_port,'code':grant['exchange_code']}),flush=True)
 signal.signal(signal.SIGTERM,lambda *_:sys.exit(0))
 signal.pause()
finally:f.close()
`;
test("customer GUI persists requirements and consent, shows no fake verification, and versions changes",{timeout:45000},async()=>{
  const child=spawn("python",["-u","-c",python],{cwd:root,stdio:["ignore","pipe","pipe"]});
  let browser;
  try {
    const ready=await new Promise((resolve,reject)=>{
      let stdout="",stderr="";const timer=setTimeout(()=>reject(Error(stderr || "startup timeout")),15000);
      child.stderr.on("data",data=>stderr+=data);
      child.once("exit",code=>{clearTimeout(timer);reject(Error(`fixture exit ${code}: ${stderr}`));});
      child.stdout.on("data",data=>{stdout+=data;if(stdout.includes("\n")){clearTimeout(timer);resolve(JSON.parse(stdout.split("\n")[0]));}});
    });
    browser=await chromium.launch({headless:true});const context=await browser.newContext({viewport:{width:1440,height:1000}});const page=await context.newPage();
    const safeTrace=[];page.on("response",response=>{const url=new URL(response.url());if(url.pathname.startsWith("/api/"))safeTrace.push({method:response.request().method(),endpoint:url.pathname,status:response.status()});});
    const base=`http://127.0.0.1:${ready.port}`;await page.goto(base,{waitUntil:"domcontentloaded"});
    await page.waitForFunction(()=>window.__verificationWorkspace);
    await page.locator("#assurance-settings").click();await page.locator("#operator-exchange-code").fill(ready.code);await page.locator("#operator-auth-form button").click();
    await page.waitForFunction(()=>window.__verificationWorkspace.context!==null);
    await page.locator("#assurance-open").click();
    await page.locator("#work-request-instruction").fill("Verify the existing app without changing source");
    await page.locator("#work-request-criteria").fill("VALUE equals 1");
    await page.locator("#work-request-submit").click();
    await page.waitForFunction(()=>window.__verificationWorkspace.detail?.verification?.contract?.version===1);
    const first=await page.evaluate(()=>window.__verificationWorkspace.detail.task.task_id);
    assert.equal(await page.locator("#assurance-verdict strong").innerText(),"Approval needed");
    await page.locator("#verification-approve").click();
    await page.waitForFunction(()=>window.__verificationWorkspace.detail?.verification.status==="NOT_VERIFIED").catch(async error=>{console.error("SAFE_APPROVAL_TRACE "+JSON.stringify({requests:safeTrace.slice(-20),state:await page.evaluate(()=>({context:!!window.__verificationWorkspace?.context,task:window.__verificationWorkspace?.detail?.task?.task_id??null,status:window.__verificationWorkspace?.detail?.verification?.status??null}))}));throw error;});
    assert.equal(await page.locator("#verification-run").isDisabled(),true);
    assert.match(await page.locator("#verification-status").innerText(),/billing/i);
    await page.reload({waitUntil:"domcontentloaded"});
    await page.waitForFunction(()=>window.__verificationWorkspace?.detail?.verification?.status==="NOT_VERIFIED").catch(async error=>{console.error("SAFE_RELOAD_TRACE "+JSON.stringify({requests:safeTrace.slice(-20),state:await page.evaluate(()=>({authenticated:!!window.__operatorAuth?.session,context:!!window.__verificationWorkspace?.context,task:window.__verificationWorkspace?.detail?.task?.task_id??null,status:window.__verificationWorkspace?.detail?.verification?.status??null}))}));throw error;});
    const out=path.join(root,"_workspace/mvp-task-context",`verification-regression-${Date.now()}-${process.pid}`);fs.mkdirSync(out,{recursive:true});
    for(const [width,height] of [[1440,1000],[390,844]]){
      await page.setViewportSize({width,height});if(width<800)await page.locator("#assurance-evidence-tab").click();
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),true);
      const axe=await new AxeBuilder({page}).include("#assurance-workspace").withTags(["wcag2a","wcag2aa","wcag21aa"]).analyze();
      assert.deepEqual(axe.violations.map(item=>({id:item.id,targets:item.nodes.map(node=>node.target)})),[]);
      await page.screenshot({path:path.join(out,`approved-${width}.png`),fullPage:true});
    }
    await page.locator("#verification-criteria").fill("VALUE equals 1\nRequest remains unchanged");
    await page.locator("#verification-save").click();
    await page.waitForFunction(()=>window.__verificationWorkspace.detail?.verification.contract?.version===2);
    assert.equal(await page.locator("#assurance-verdict strong").innerText(),"Approval needed");
    const old=await (await page.request.get(`${base}/api/verification/projects/1/tasks/${first}`)).json();
    assert.equal(old.verification.status,"STALE");
    assert.equal((await page.request.get(`${base}/api/tasks/${first}`)).status(),403);
    await page.locator("#assurance-browse").click();
    assert.equal(await page.locator("#verification-project").isVisible(),true);
    await page.locator("#assurance-new").click();assert.equal(await page.locator("#verification-controls").isVisible(),false);
  } finally {
    if(browser)await browser.close();
    if(child.exitCode===null){const stopped=once(child,"exit");child.kill("SIGTERM");await stopped;}
  }
});
