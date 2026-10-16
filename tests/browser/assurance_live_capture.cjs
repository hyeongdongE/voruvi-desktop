"use strict";
// Read-only development inspection of the existing Company records, not a
// customer verification run or an Authority/Gate approval.
const {chromium} = require("playwright");
const {default:AxeBuilder} = require("@axe-core/playwright");
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const assert = require("node:assert/strict");
const root = path.resolve(__dirname,"../..");
const out = path.join(root,"_workspace/audit-first-v5-workspace");
const hash = file => crypto.createHash("sha256").update(fs.readFileSync(file)).digest("hex");
const files=["web_control_plane/static/index.html","web_control_plane/static/app.js","web_control_plane/static/styles.css"];
const sources=()=>Object.fromEntries(files.map(file=>[file,hash(path.join(root,file))]));
const base="http://127.0.0.1:8876";
(async()=>{
  const sourceBefore=sources();const database=path.join(root,"_workspace/harness.db");
  const dbBefore=hash(database);fs.mkdirSync(out,{recursive:true});
  const browser=await chromium.launch({headless:true});
  try{
    const context=await browser.newContext({viewport:{width:1440,height:1000}});
    const page=await context.newPage();
    const mutations=[];page.on("request",request=>{if(request.method()!=="GET")mutations.push(request.method());});
    await page.goto(`${base}/#workspace/task/373`,{waitUntil:"domcontentloaded"});
    const health=await (await page.request.get(`${base}/api/health`)).json();
    assert.equal(health.command_plane,"disabled");
    await page.waitForFunction(()=>window.__assuranceWorkspace?.detail?.id===373);
    const state=await page.evaluate(()=>window.__assuranceWorkspace.detail.state);
    assert.equal(state,"BLOCKED");
    const captures=[];
    for(const [width,height] of [[1440,1000],[1024,768],[768,1024],[390,844],[320,640]]){
      await page.setViewportSize({width,height});
      if(width<=800)await page.locator("#assurance-evidence-tab").click();
      assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),true);
      const file=`canonical-task373-${width}.png`;
      await page.screenshot({path:path.join(out,file)});
      captures.push({file,sha256:hash(path.join(out,file)),viewport:{width,height},state});
    }
    await page.setViewportSize({width:1440,height:1000});
    const accessibility=await new AxeBuilder({page}).include("#assurance-workspace").withTags(["wcag2a","wcag2aa","wcag21aa"]).analyze();
    assert.deepEqual(accessibility.violations.map(item=>item.id),[]);
    assert.deepEqual(mutations,[]);assert.equal(hash(database),dbBefore);
    assert.deepEqual(sources(),sourceBefore);
    const report={schema_version:1,data_mode:"REAL_CANONICAL_READ_ONLY",route:"/#workspace/task/373",
      inspected_at:new Date().toISOString(),task_id:373,canonical_state:state,current_verification:"UNKNOWN",
      source_hashes:sourceBefore,stable_ui_source:true,database_unchanged:true,mutation_requests:mutations,
      command_plane:"disabled",captures,accessibility:{scope:"#assurance-workspace",violations:accessibility.violations.length,
        incomplete:accessibility.incomplete.map(item=>item.id)},
      limits:["No Provider invocation, customer journey validation, approval or Gate transition was performed.",
        "Axe checks one panel; this is not an accessibility certification or full-product QA PASS."]};
    fs.writeFileSync(path.join(out,"canonical-inspection.json"),JSON.stringify(report,null,2)+"\n");
    console.log(JSON.stringify(report));
  }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
