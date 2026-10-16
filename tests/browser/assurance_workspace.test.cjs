"use strict";
const {test, before, after} = require("node:test");
const assert = require("node:assert/strict");
const {spawn} = require("node:child_process");
const {once} = require("node:events");
const fs = require("node:fs");
const path = require("node:path");
const {chromium} = require("playwright");
const {default:AxeBuilder} = require("@axe-core/playwright");

// Test-owned canonical stores; never seed or mutate the operator's databases.
const python = `
import tempfile, threading, signal, sys, json, hashlib
from pathlib import Path
from tests.test_web_read_model import Fixture, SID
from web_control_plane.server import serve
from web_control_plane.organization import OrganizationBuilder
from web_control_plane.office_projection import OfficeBuilder
from web_control_plane.task_detail import TaskDetailBuilder
import sqlite3
with tempfile.TemporaryDirectory(prefix='supervisor-workspace-test-') as directory:
 f=Fixture(Path(directory))
 with sqlite3.connect(f.harness) as c:
  c.execute('UPDATE tasks SET objective=?, acceptance_criteria=? WHERE id=1',('TEST fixture: preserve existing email login', json.dumps(['Email login still works','User data remains isolated'])))
  c.execute('UPDATE tasks SET objective=?, acceptance_criteria=? WHERE id=2',('TEST fixture: 한국어 요청 <img src=x onerror="window.WORKSPACE_XSS=1"> '+('긴 원본 요청과 실제 근거를 보존한다. '*100),json.dumps(['Do not infer PASS from completion','Long criterion ' * 40])))
  c.execute("INSERT INTO findings(task_id,run_id,attempt,category,severity,detail,evidence,resolved,created_at) VALUES(2,NULL,3,'review','blocker','TEST fixture: independent Review missing','current target',0,'t2')")
 builder=f.builder(); organization=OrganizationBuilder(builder)
 office=OfficeBuilder(builder,organization)
 server=serve(builder=builder,organization_builder=organization,office_builder=office,task_detail_builder=TaskDetailBuilder(f.root,company_session_id=SID,goal_id=1),host='127.0.0.1',port=0,poll_interval=0.5)
 signal.signal(signal.SIGTERM,lambda *_:sys.exit(0))
 print(json.dumps({'port':server.server_port,'database':str(f.harness),'mode':'TEST'}),flush=True)
 try: server.serve_forever()
 finally: server.server_close()
`;
let processHandle, browser, base, database, page, databaseHash;
const requests=[];
const screenshotDirectory = path.resolve(__dirname,`../../_workspace/mvp-task-context/assurance-regression-${Date.now()}-${process.pid}`);
const digest = file => require("node:crypto").createHash("sha256").update(fs.readFileSync(file)).digest("hex");

before(async () => {
  processHandle=spawn("python",["-u","-c",python],{cwd:path.resolve(__dirname,"../.."),stdio:["ignore","pipe","pipe"]});
  const ready=await new Promise((resolve,reject)=>{
    let stdout="",stderr="";
    const timer=setTimeout(()=>reject(Error(`Test server startup timeout: ${stderr}`)),15000);
    processHandle.stderr.on("data",data=>{stderr+=data;});
    processHandle.once("exit",code=>{clearTimeout(timer);reject(Error(`Test server exited ${code}: ${stderr}`));});
    processHandle.stdout.on("data",data=>{
      stdout+=data;
      if(stdout.includes("\n")){
        clearTimeout(timer);
        try{resolve(JSON.parse(stdout.split("\n")[0]));}catch(error){reject(error);}
      }
    });
  });
  base=`http://127.0.0.1:${ready.port}`;database=ready.database;databaseHash=digest(database);
  fs.mkdirSync(screenshotDirectory,{recursive:true});
  browser=await chromium.launch({headless:true});
  const context=await browser.newContext({viewport:{width:1440,height:1000}});
  page=await context.newPage();
  page.on("request",request=>requests.push({method:request.method(),url:new URL(request.url()).pathname}));
  await page.goto(`${base}/#workspace/task/2`,{waitUntil:"domcontentloaded"});
  await page.waitForFunction(()=>window.__assuranceWorkspace?.detail?.id===2);
});
after(async () => {
  if(browser) await browser.close();
  if(processHandle && processHandle.exitCode===null){const stopped=once(processHandle,"exit");processHandle.kill("SIGTERM");await stopped;}
});

test("existing API populates original request, canonical BLOCKED and real finding", async () => {
  assert.match(await page.locator("#assurance-thread").innerText(),/한국어 요청/);
  assert.match(await page.locator("#assurance-thread").innerText(),/RECORDED STATE \/ BLOCKED/);
  assert.match(await page.locator("#assurance-sync").innerText(),/Current verification: UNKNOWN/);
  assert.match(await page.locator("#assurance-findings").innerText(),/OPEN/);
  assert.match(await page.locator("#assurance-evidence-refs").innerText(),/ev_1/);
  assert.match(await page.locator("#assurance-criteria").innerText(),/Do not infer PASS/);
  const response=await page.request.get(`${base}/api/tasks/2`);
  assert.equal((await response.json()).task.canonical_state,"BLOCKED");
});
test("untrusted request and evidence render only as text", async () => {
  assert.equal(await page.evaluate(()=>window.WORKSPACE_XSS),undefined);
  assert.equal(await page.locator("#assurance-thread img").count(),0);
  assert.match(await page.locator("#assurance-thread").innerText(),/<img src=x/);
  assert.equal(await page.locator("#assurance-logo").evaluate(image=>image.complete && image.naturalWidth===512),true);
});
test("long original requests remain keyboard-scrollable", async () => {
  const thread=page.locator("#assurance-thread");
  assert.equal(await thread.getAttribute("tabindex"),"0");
  assert.equal(await thread.evaluate(node=>node.scrollHeight>node.clientHeight),true);
  await thread.focus();await thread.press("End");
  await page.waitForFunction(()=>document.querySelector("#assurance-thread").scrollTop>0);
});
test("read-only work panels fit five supported viewport sizes", async () => {
  for(const [width,height] of [[1440,1000],[1024,768],[768,1024],[390,844],[320,640]]){
    await page.setViewportSize({width,height});
    if(width<=800) await page.locator("#assurance-evidence-tab").click();
    assert.equal(await page.locator("#assurance-verdict").isVisible(),true);
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),true,`overflow at ${width}`);
    await page.screenshot({path:path.join(screenshotDirectory,`test-blocked-${width}.png`),fullPage:true});
  }
});
test("mobile panels preserve task identity and recorded criteria", async () => {
  await page.locator("#assurance-request-tab").click();
  assert.equal(await page.locator("#assurance-thread").isVisible(),true);
  assert.equal(await page.locator("#assurance-evidence-tab").getAttribute("aria-pressed"),"false");
  await page.locator("#assurance-evidence-tab").click();
  assert.match(await page.locator("#assurance-criteria").innerText(),/Do not infer PASS/);
  assert.equal(await page.evaluate(()=>window.__assuranceWorkspace.detail.id),2);
});
test("local evidence search performs no network or Provider request", async () => {
  await page.setViewportSize({width:1440,height:1000});
  await page.locator("#assurance-query").fill("ev_1");
  const count=requests.length;
  await page.locator("#assurance-search-form button").click();
  assert.match(await page.locator("#assurance-search-results").innerText(),/ev_1/);
  assert.equal(requests.length,count);
  await page.locator("#assurance-query").fill("unrecorded-claim");
  await page.locator("#assurance-search-form button").click();
  assert.match(await page.locator("#assurance-search-results").innerText(),/No matching recorded evidence/);
});
test("completed task and recorded test pass remain current UNKNOWN", async () => {
  await page.locator("#assurance-task").selectOption("1");
  await page.waitForFunction(()=>window.__assuranceWorkspace?.detail?.id===1);
  assert.match(await page.locator("#assurance-runs").innerText(),/test \/ pass/);
  assert.equal(await page.locator("#assurance-verdict strong").innerText(),"UNKNOWN");
  assert.match(await page.locator("#assurance-thread").innerText(),/RECORDED STATE \/ COMPLETED/);
});
test("URL survives reload and no browser-local state becomes canonical", async () => {
  assert.match(page.url(),/#workspace\/task\/1$/);
  await page.reload({waitUntil:"domcontentloaded"});
  await page.waitForFunction(()=>window.__assuranceWorkspace?.detail?.id===1);
  assert.equal(await page.locator("#assurance-task").inputValue(),"1");
  assert.equal(await page.locator("#assurance-verdict strong").innerText(),"UNKNOWN");
});
test("failed detail read clears the previous task instead of showing stale success", async () => {
  await page.route("**/api/tasks/2",route=>route.fulfill({status:503,contentType:"application/json",body:'{"error":"unavailable"}'}));
  await page.locator("#assurance-task").selectOption("2");
  await page.waitForFunction(()=>document.querySelector("#assurance-error").textContent.includes("unavailable"));
  assert.equal(await page.evaluate(()=>window.__assuranceWorkspace.detail),null);
  assert.doesNotMatch(await page.locator("#assurance-thread").innerText(),/preserve existing email login/);
  assert.equal(await page.locator("#assurance-verdict strong").innerText(),"UNKNOWN");
  await page.unroute("**/api/tasks/2");
  await page.locator("#assurance-refresh").click();
  await page.waitForFunction(()=>window.__assuranceWorkspace.detail?.id===2);
});
test("out-of-scope task is rejected by the existing scoped server", async () => {
  const response=await page.request.get(`${base}/api/tasks/9999`);
  assert.equal(response.status(),404);
  await page.goto(`${base}/#workspace/task/9999`,{waitUntil:"domcontentloaded"});
  await page.waitForFunction(()=>document.querySelector("#assurance-error").textContent.includes("unavailable"));
  assert.equal(await page.evaluate(()=>window.__assuranceWorkspace.detail),null);
});
test("workspace has no mutation requests and canonical stores are byte-identical", async () => {
  assert.deepEqual(requests.filter(request=>request.method!=="GET"),[]);
  assert.equal(digest(database),databaseHash);
});

test("product home integrates the original authenticated composer without duplicating it", async () => {
  await page.goto(base,{waitUntil:"domcontentloaded"});
  await page.waitForFunction(()=>document.body.dataset.productView==="assurance");
  assert.equal(await page.locator("#work-request-form").count(),1);
  assert.equal(await page.locator("#assurance-composer-slot #work-request-form").count(),1);
  assert.equal(await page.locator("#work-request-submit").isDisabled(),true);
  await page.locator("#work-request-instruction").fill("Do not execute this unsent browser draft");
  assert.equal(await page.locator("#assurance-verdict strong").innerText(),"UNKNOWN");
  await page.locator("#assurance-settings").click();
  assert.equal(await page.locator('[data-shell-panel="system"]').isVisible(),true);
  await page.locator("#assurance-open").click();
});

test("sidebar uses actual tasks, language switches labels only and mobile retains language access", async () => {
  await page.setViewportSize({width:1440,height:1000});
  await page.locator('#assurance-recent button[data-task-id="1"]').click();
  await page.waitForFunction(()=>window.__assuranceWorkspace.detail?.id===1);
  const original=await page.locator("#assurance-thread").innerText();
  await page.locator("#assurance-language").selectOption("ko");
  assert.equal(await page.locator("#assurance-workspace").getAttribute("lang"),"ko");
  assert.equal(await page.locator("#assurance-new").innerText(),"+ 새 요청");
  assert.equal(await page.locator("#assurance-thread").innerText(),original);
  await page.setViewportSize({width:390,height:844});
  await page.locator("#assurance-browse").click();
  assert.equal(await page.locator("#assurance-language").isVisible(),true);
  await page.locator("#assurance-language").selectOption("en");
});

test("representative desktop and mobile screens pass scoped automated accessibility checks", async () => {
  for(const [width,height] of [[1440,1000],[390,844]]) {
    await page.setViewportSize({width,height});
    if(await page.locator("#assurance-request-tab").isVisible()) await page.locator("#assurance-request-tab").click();
    const result=await new AxeBuilder({page}).include("#assurance-workspace").withTags(["wcag2a","wcag2aa","wcag21aa"]).analyze();
    assert.deepEqual(result.violations.map(item=>({id:item.id,nodes:item.nodes.map(node=>node.target)})),[]);
    await page.screenshot({path:path.join(screenshotDirectory,`product-task-${width}.png`),fullPage:true});
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),true);
  }
  await page.locator("#assurance-new").click();
  await page.waitForFunction(()=>window.__assuranceWorkspace.detail===null);
  assert.equal(await page.locator("#work-request-instruction").evaluate(node=>node===document.activeElement),true);
  assert.equal(await page.locator("#work-request-submit").isDisabled(),true);
  await page.screenshot({path:path.join(screenshotDirectory,"product-new-390.png"),fullPage:true});
  assert.deepEqual(requests.filter(request=>request.method!=="GET"),[]);
  assert.equal(digest(database),databaseHash);
});
