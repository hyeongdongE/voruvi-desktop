"use strict";
// Real Web command/API and canonical Task persistence in a disposable TEST
// store. No Dispatcher, Provider, external API or production DB is started.
const {test}=require("node:test");
const assert=require("node:assert/strict");
const {spawn,execFileSync}=require("node:child_process");
const {once}=require("node:events");
const path=require("node:path");
const {chromium}=require("playwright");
const root=path.resolve(__dirname,"../..");
const fixture=`
import json, signal, sys
from tests.test_web_operator_auth import WorkIntakeHTTPTests
from web_control_plane.organization import OrganizationBuilder
from web_control_plane.office_projection import OfficeBuilder
f=WorkIntakeHTTPTests()
f.setUp()
try:
 f._start()
 f.server.organization_builder=OrganizationBuilder(f.server.builder)
 f.server.office_builder=OfficeBuilder(f.server.builder,f.server.organization_builder)
 grant=f.auth_fixture.issue(scopes=['harness.task.create'],project_ids=[1],task_ids=[])
 print(json.dumps({'port':f.server.server_port,'code':grant['exchange_code'],'db':str(f.web_fixture.harness)}),flush=True)
 signal.signal(signal.SIGTERM,lambda *_:sys.exit(0))
 signal.pause()
finally:
 f.tearDown()
`;
test("redesigned GUI submits one authenticated canonical request and reads it after reload",{timeout:45000},async()=>{
  let browser;
  const child=spawn("python",["-u","-c",fixture],{cwd:root,stdio:["ignore","pipe","pipe"]});
  try {
    const ready=await new Promise((resolve,reject)=>{
      let output="",errors="";
      const timer=setTimeout(()=>reject(Error(`fixture startup failed: ${errors}`)),15000);
      child.stderr.on("data",data=>errors+=data);
      child.once("exit",code=>{clearTimeout(timer);reject(Error(`fixture exit ${code}: ${errors}`));});
      child.stdout.on("data",data=>{
        output+=data;
        if(output.includes("\n")){clearTimeout(timer);resolve(JSON.parse(output.split("\n")[0]));}
      });
    });
    browser=await chromium.launch({headless:true});
    const context=await browser.newContext({viewport:{width:1440,height:1000}});
    const page=await context.newPage();
    const base=`http://127.0.0.1:${ready.port}`;
    await page.goto(base,{waitUntil:"domcontentloaded"});
    await page.locator("#assurance-settings").click();
    await page.locator("#operator-exchange-code").fill(ready.code);
    await page.locator("#operator-auth-form button").click();
    await page.waitForFunction(()=>window.__operatorAuth?.workContext?.allowed===true);
    await page.locator("#assurance-open").click();
    const request="TEST browser request: inspect existing work without changes";
    const criteria="Preserve the exact original request\nDo not infer verification from task completion";
    await page.locator("#work-request-instruction").fill(request);
    await page.locator("#work-request-criteria").fill(criteria);
    assert.equal(await page.locator("#work-request-submit").isEnabled(),true);
    const response=page.waitForResponse(response=>response.url().endsWith("/goals/1/work") && response.request().method()==="POST");
    await page.locator("#work-request-submit").click();
    const applied=await response;
    assert.equal(applied.status(),201);
    const result=await applied.json();
    assert.equal(result.canonical_state,"READY");
    assert.ok(result.receipt_id);
    await page.waitForFunction(id=>window.__assuranceWorkspace?.detail?.id===id,result.task_id);
    assert.match(await page.locator("#assurance-thread").innerText(),/TEST browser request/);
    assert.match(await page.locator("#assurance-criteria").innerText(),/Preserve the exact original request/);
    await page.reload({waitUntil:"domcontentloaded"});
    await page.waitForFunction(id=>window.__assuranceWorkspace?.detail?.id===id,result.task_id);
    assert.equal(await page.locator("#assurance-verdict strong").innerText(),"UNKNOWN");
    const stored=JSON.parse(execFileSync("python",["-c",`
import sqlite3,json,sys
with sqlite3.connect('file:'+sys.argv[1]+'?mode=ro',uri=True) as c:
 print(json.dumps(c.execute('SELECT objective,status,acceptance_criteria FROM tasks WHERE id=?',(int(sys.argv[2]),)).fetchone()))
`,ready.db,String(result.task_id)],{encoding:"utf8"}));
    assert.equal(stored[0],request);assert.equal(stored[1],"READY");
    assert.deepEqual(JSON.parse(stored[2]),criteria.split("\n"));
  } finally {
    if(browser)await browser.close();
    if(child.exitCode===null){const stopped=once(child,"exit");child.kill("SIGTERM");await stopped;}
  }
});
