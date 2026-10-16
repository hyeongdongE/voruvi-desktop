"use strict";
const {test}=require("node:test"),assert=require("node:assert/strict");
const {spawn}=require("node:child_process"),{once}=require("node:events");
const fs=require("node:fs"),os=require("node:os"),path=require("node:path"),crypto=require("node:crypto");
const {chromium}=require("playwright"),{default:AxeBuilder}=require("@axe-core/playwright");
const root=path.resolve(__dirname,"../..");
const python=`
import json,signal,sys,threading
from tests.test_managed_knowledge import ManagedWebTests
t=ManagedWebTests();t.setUp()
try:
 g=t.fixture.grant(scopes=['auth.read','knowledge.manage'])
 print(json.dumps({'port':t.fixture.server.server_port,'code':g['exchange_code']}),flush=True)
 def control():
  for line in sys.stdin:
   if line.strip()=='disable-store':
    t.config.write_text(json.dumps({'schema_version':1,'projects':{},'managed_project_ids':[]}))
    print(json.dumps({'revoked':True}),flush=True)
 threading.Thread(target=control,daemon=True).start()
 signal.signal(signal.SIGTERM,lambda *_:sys.exit(0));signal.pause()
finally:t.doCleanups()
`;
test("explicit customer import persists through reload, versions, restore, graph and disconnect in real Chromium",{timeout:90000},async()=>{
 const child=spawn("python",["-u","-c",python],{cwd:root,stdio:["pipe","pipe","pipe"]});
 const vault=fs.mkdtempSync(path.join(os.tmpdir(),"managed-brain-browser-"));let browser;
 const hash=file=>crypto.createHash("sha256").update(fs.readFileSync(file)).digest("hex");
 try{
  const ready=await new Promise((resolve,reject)=>{let out="",err="";const timer=setTimeout(()=>reject(Error(err||"startup timeout")),15000);
   child.stderr.on("data",d=>err+=d);child.once("exit",c=>{clearTimeout(timer);reject(Error(`fixture ${c}: ${err}`));});
   child.stdout.on("data",d=>{out+=d;if(out.includes("\n")){clearTimeout(timer);resolve(JSON.parse(out.split("\n")[0]));}});});
  browser=await chromium.launch({headless:true});const context=await browser.newContext({viewport:{width:1440,height:1000}});const page=await context.newPage();
  const errors=[];page.on("pageerror",error=>errors.push(error.message));page.on("dialog",dialog=>dialog.accept());
  await page.goto(`http://127.0.0.1:${ready.port}`,{waitUntil:"domcontentloaded"});await page.waitForFunction(()=>window.__brainWorkspace);
  await page.locator("#assurance-settings").click();await page.locator("#operator-exchange-code").fill(ready.code);await page.locator("#operator-auth-form button").click();
  await page.waitForFunction(()=>window.__operatorAuth.session!==null);await page.locator("#brain-open").click();
  await page.waitForFunction(()=>window.__brainWorkspace.serverData?.managed?.write_authorized);
  fs.writeFileSync(path.join(vault,"planning.md"),"# TEST project decisions\n[[recovery]]\nSmall scope before implementation.");
  fs.writeFileSync(path.join(vault,"recovery.md"),"# TEST recovery notes\nOnly selected fields change.\n<img src=x onerror=window.managedInjected=true>\n"+"A deliberately long note for readability.\n".repeat(45));
  fs.writeFileSync(path.join(vault,"excluded.md"),"# TEST not selected\nThis must remain preview-only.");
  const original=hash(path.join(vault,"planning.md"));
  const preview=async()=>{if(!await page.locator("#brain-connection").evaluate(e=>e.open))await page.locator("#brain-connection > summary").click();
   await page.locator("#brain-consent").check();await page.locator("#brain-folder").setInputFiles(vault);
   await page.waitForFunction(()=>window.__brainWorkspace.previewFiles?.length===3&&window.__brainWorkspace.data?.mode==="TRANSIENT_BROWSER_SNAPSHOT");};
  await preview();assert.equal(await page.locator("#brain-import-panel").isVisible(),true);
  assert.equal(await page.locator("#brain-import-files input:checked").count(),0);
  assert.equal(await page.locator("#brain-import").isDisabled(),true);
  await page.locator('#brain-import-files input[value="planning.md"]').check();
  await page.locator('#brain-import-files input[value="recovery.md"]').check();
  assert.equal(await page.locator("#brain-import").isDisabled(),true);
  const out=path.join(root,"_workspace/mvp-task-context",`managed-regression-${Date.now()}-${crypto.randomUUID()}`);fs.mkdirSync(out,{recursive:true});
  await page.screenshot({path:path.join(out,"import-consent-1440.png"),fullPage:true});
  await page.locator("#brain-import-consent").check();await page.locator("#brain-import").click();
  await page.waitForFunction(()=>window.__brainWorkspace.data?.managed?.entry_count===2&&!window.__brainWorkspace.busy);
  assert.equal(hash(path.join(vault,"planning.md")),original);
  assert.equal(await page.locator(".brain-note").count(),2);
  assert.equal(await page.locator("#brain-import-panel").isVisible(),false);
  const managed=await page.evaluate(()=>window.__brainWorkspace.data);
  assert.equal(managed.edges.length,1);assert.ok(managed.notes.every(n=>n.status==="MANAGED_RAW"&&n.version===1));
  assert.equal(managed.notes.some(n=>n.path==="excluded.md"),false);
  await page.reload({waitUntil:"domcontentloaded"});await page.waitForFunction(()=>window.__brainWorkspace);await page.locator("#brain-open").click();
  await page.waitForFunction(()=>window.__brainWorkspace.data?.managed?.entry_count===2);
  assert.equal(await page.evaluate(()=>window.__brainWorkspace.previewFiles),null);
  await page.locator("#brain-search").fill("recovery notes");await page.locator(".brain-note").click();
  assert.equal(await page.locator("#brain-detail img").count(),0);assert.equal(await page.evaluate(()=>window.managedInjected),undefined);
  await page.locator(".brain-long-note").focus();await page.keyboard.press("End");
  await page.waitForFunction(()=>document.querySelector('.brain-long-note').scrollTop>0);
  assert.equal(await page.locator(".brain-long-note").evaluate(e=>e.scrollHeight>e.clientHeight&&e.scrollTop>0),true);
  await page.locator("#brain-search").fill("");
  for(const [width,height] of [[1440,1050],[390,844]]){
   await page.setViewportSize({width,height});await page.locator("#brain-graph-tab").click();
   assert.equal(await page.locator(".brain-graph-edge").count(),1);
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),true);
   await page.locator("#brain-detail").evaluate(e=>e.scrollTop=0);
   const axe=await new AxeBuilder({page}).include("#brain-workspace").withTags(["wcag2a","wcag2aa","wcag21aa"]).analyze();
   assert.deepEqual(axe.violations.map(x=>({id:x.id,targets:x.nodes.map(n=>n.target)})),[]);
   await page.screenshot({path:path.join(out,`managed-library-${width}.png`),fullPage:true});
   await page.locator("#brain-list-tab").click();
  }
  await page.setViewportSize({width:1440,height:1050});
  fs.writeFileSync(path.join(vault,"planning.md"),"# TEST updated decisions\n[[recovery]]\nExplicit revised scope.");
  await preview();assert.match(await page.locator("#brain-import-files").innerText(),/new revision/);
  await page.locator('#brain-import-files input[value="planning.md"]').check();await page.locator("#brain-import-consent").check();await page.locator("#brain-import").click();
  await page.waitForFunction(()=>window.__brainWorkspace.data?.notes.some(n=>n.path==="planning.md"&&n.version===2));
  await page.locator("#brain-search").fill("updated decisions");await page.locator(".brain-note").click();
  await page.getByRole("button",{name:"Restore v1 as new revision",exact:true}).click();
  await page.waitForFunction(()=>window.__brainWorkspace.data?.notes.some(n=>n.path==="planning.md"&&n.version===3));
  assert.ok((await page.evaluate(()=>window.__brainWorkspace.data.notes)).some(n=>n.title==="TEST project decisions"));
  await page.locator("#brain-search").fill("");
  fs.unlinkSync(path.join(vault,"recovery.md"));
  await page.locator("#brain-refresh").click();await page.waitForFunction(()=>window.__brainWorkspace.data?.notes.length===2);
  await page.locator("#brain-managed-disconnect").click();
  await page.waitForFunction(()=>window.__brainWorkspace.data?.managed?.active===false);
  assert.equal(await page.locator(".brain-note").count(),0);assert.equal(await page.locator("#brain-detail").innerText(),"");
  assert.match(await page.locator("#brain-managed-status").innerText(),/Disconnected/);
  await page.reload({waitUntil:"domcontentloaded"});await page.waitForFunction(()=>window.__brainWorkspace);await page.locator("#brain-open").click();
  await page.waitForFunction(()=>window.__brainWorkspace.data?.managed?.active===false);assert.equal(await page.locator(".brain-note").count(),0);
  await page.locator("#brain-managed-reconnect").click();await page.waitForFunction(()=>window.__brainWorkspace.data?.notes.length===2);
  await page.locator("#brain-language").selectOption("ko");assert.equal(await page.locator("#brain-managed-title").innerText(),"관리형 지식");
  assert.match(await page.locator("#brain-managed-status").innerText(),/미검증 원문/);
  const revoked=new Promise(resolve=>child.stdout.once("data",resolve));child.stdin.write("disable-store\n");await revoked;
  await page.evaluate(()=>window.__brainWorkspace.checkAccess());
  assert.equal(await page.locator(".brain-note").count(),0);assert.equal(await page.locator("#brain-detail").innerText(),"");
  assert.equal(await page.evaluate(()=>window.__brainWorkspace.previewFiles),null);
  assert.deepEqual(errors,[]);await page.close();
 }finally{if(browser)await browser.close();child.kill("SIGTERM");await once(child,"exit").catch(()=>{});fs.rmSync(vault,{recursive:true,force:true});}
});
