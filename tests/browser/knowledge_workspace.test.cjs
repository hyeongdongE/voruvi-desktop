"use strict";
const {test}=require("node:test");
const assert=require("node:assert/strict");
const {spawn}=require("node:child_process");
const {once}=require("node:events");
const fs=require("node:fs"),os=require("node:os"),path=require("node:path");
const {chromium}=require("playwright");
const {default:AxeBuilder}=require("@axe-core/playwright");
const root=path.resolve(__dirname,"../..");
const python=`
import json,signal,sys
from tests.test_knowledge_workspace import KnowledgeWebTests
t=KnowledgeWebTests();t.setUp();t.seed_store()
try:
 g=t.fixture.grant()
 print(json.dumps({'port':t.fixture.server.server_port,'code':g['exchange_code']}),flush=True)
 signal.signal(signal.SIGTERM,lambda *_:sys.exit(0));signal.pause()
finally:t.doCleanups()
`;
test("Second Brain reads scoped Gateway notes and real folder snapshots in desktop/mobile Chromium",{timeout:60000},async()=>{
 const child=spawn("python",["-u","-c",python],{cwd:root,stdio:["ignore","pipe","pipe"]});
 const selected=fs.mkdtempSync(path.join(os.tmpdir(),"brain-browser-"));let browser;
 try{
  const ready=await new Promise((resolve,reject)=>{let out="",err="";const timer=setTimeout(()=>reject(Error(err||"startup timeout")),15000);
   child.stderr.on("data",d=>err+=d);child.once("exit",c=>{clearTimeout(timer);reject(Error(`fixture ${c}: ${err}`));});
   child.stdout.on("data",d=>{out+=d;if(out.includes("\n")){clearTimeout(timer);resolve(JSON.parse(out.split("\n")[0]));}});});
  browser=await chromium.launch({headless:true});const context=await browser.newContext({viewport:{width:1440,height:1000}});const page=await context.newPage();
  await page.goto(`http://127.0.0.1:${ready.port}`,{waitUntil:"domcontentloaded"});await page.waitForFunction(()=>window.__brainWorkspace);
  await page.locator("#assurance-settings").click();await page.locator("#operator-exchange-code").fill(ready.code);await page.locator("#operator-auth-form button").click();
  await page.waitForFunction(()=>window.__operatorAuth.session!==null);
  await page.locator("#brain-open").click();await page.waitForFunction(()=>window.__brainWorkspace.data?.store_status==="CONNECTED_READ_ONLY");
  assert.equal(await page.locator("#brain-note-count").innerText(),"1");
  assert.doesNotMatch(await page.locator("#brain-workspace").innerText(),/company-private/);
  await page.locator(".brain-note").click();assert.match(await page.locator("#brain-detail").innerText(),/customer-alpha/);
  assert.match(await page.locator("#brain-detail").innerText(),/v1/);
  await page.locator("#brain-connection > summary").click();
  fs.writeFileSync(path.join(selected,"planning.md"),"# Student project notes\n[[recovery]]\nSmall scope before implementation.");
  fs.writeFileSync(path.join(selected,"recovery.md"),"# Persistence recovery\nOnly selected fields change.\n<img src=x onerror=window.brainInjected=true>");
  fs.mkdirSync(path.join(selected,".obsidian"));fs.writeFileSync(path.join(selected,".obsidian","hidden.md"),"DO NOT UPLOAD");
  await page.locator("#brain-consent").check();await page.locator("#brain-folder").setInputFiles(selected);
  await page.waitForFunction(()=>window.__brainWorkspace.data?.mode==="TRANSIENT_BROWSER_SNAPSHOT");
  assert.equal(await page.locator("#brain-note-count").innerText(),"2");assert.equal(await page.locator("#brain-edge-count").innerText(),"1");
  assert.match(await page.locator("#brain-status").innerText(),/Not saved/);
  await page.locator("#brain-search").fill("Persistence");assert.equal(await page.locator(".brain-note").count(),1);
  await page.locator(".brain-note").click();assert.equal(await page.locator("#brain-detail img").count(),0);assert.equal(await page.evaluate(()=>window.brainInjected),undefined);
  await page.locator("#brain-search").fill("");await page.locator("#brain-graph-tab").click();
  assert.equal(await page.locator(".brain-graph-node").count(),2);assert.equal(await page.locator(".brain-graph-edge").count(),1);
  await page.locator(".brain-graph-node").first().focus();await page.keyboard.press("Enter");assert.match(await page.locator("#brain-detail").innerText(),/Student project/);
  const view=await page.locator("#brain-graph").getAttribute("viewBox");await page.locator("#brain-zoom-in").click();assert.notEqual(await page.locator("#brain-graph").getAttribute("viewBox"),view);
  await page.locator("#brain-reset").click();
  // Never overwrite images referenced by a prior immutable milestone report.
  const out=path.join(root,"_workspace/mvp-task-context",`readonly-regression-${Date.now()}-${process.pid}`);fs.mkdirSync(out,{recursive:true});
  for(const [width,height] of [[1440,1100],[390,844]]){
   await page.setViewportSize({width,height});
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),true);
   const axe=await new AxeBuilder({page}).include("#brain-workspace").withTags(["wcag2a","wcag2aa","wcag21aa"]).analyze();
   assert.deepEqual(axe.violations.map(x=>({id:x.id,targets:x.nodes.map(n=>n.target)})),[]);
   await page.screenshot({path:path.join(out,`knowledge-graph-${width}.png`),fullPage:true});
   if(width<800){
    await page.locator("#brain-list-tab").click();
    const listAxe=await new AxeBuilder({page}).include("#brain-workspace").withTags(["wcag2a","wcag2aa","wcag21aa"]).analyze();
    assert.deepEqual(listAxe.violations.map(x=>({id:x.id,targets:x.nodes.map(n=>n.target)})),[]);
    assert.equal(await page.locator("#brain-list-tab").evaluate(n=>getComputedStyle(n).backgroundColor),"rgb(31, 79, 61)");
    await page.screenshot({path:path.join(out,"knowledge-list-390.png"),fullPage:true});await page.locator("#brain-graph-tab").click();
   }
  }
  await page.locator("#brain-language").selectOption("ko");assert.equal(await page.locator("#brain-growth-label").innerText(),"검증된 개선");
  await page.locator("#brain-list-tab").click();assert.equal(await page.locator(".brain-note").count(),2);
  await page.locator("#brain-evolution-tab").click();assert.match(await page.locator("#brain-evolution").innerText(),/NOT_MEASURED/);
  fs.unlinkSync(path.join(selected,"recovery.md"));await page.locator("#brain-connection > summary").click();await page.locator("#brain-folder").setInputFiles(selected);
  await page.waitForFunction(()=>window.__brainWorkspace.data?.notes.length===1);assert.match(await page.locator("#brain-status").innerText(),/삭제 1/);
  await page.locator("#brain-connection > summary").click();await page.locator("#brain-disconnect").click();await page.waitForFunction(()=>window.__brainWorkspace.data?.mode==="SCOPED_GATEWAY_READ_ONLY");
  assert.equal(await page.evaluate(()=>window.__brainWorkspace.snapshot),null);assert.equal(await page.locator("#brain-consent").isChecked(),false);
  await page.reload({waitUntil:"domcontentloaded"});await page.waitForFunction(()=>window.__brainWorkspace);await page.locator("#brain-open").click();
  await page.waitForFunction(()=>window.__brainWorkspace.data?.store_status==="CONNECTED_READ_ONLY");
  assert.equal(await page.locator("#brain-note-count").innerText(),"1");
  await context.close();
 }finally{
  if(browser)await browser.close();child.kill("SIGTERM");await once(child,"exit").catch(()=>{});
  fs.rmSync(selected,{recursive:true,force:true});
 }
});
