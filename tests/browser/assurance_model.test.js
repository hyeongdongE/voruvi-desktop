"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const {assuranceModel, AssuranceWorkspace} = require("../../web_control_plane/static/app.js");

function detail(id = 1, overrides = {}) {
  return {schema_version:1, task:{task_id:id, canonical_state:"COMPLETED",
    original_request:"Existing request", acceptance_criteria:["Preserve login"]},
    runs:[{kind:"test", result:"pass", fingerprint:"old-source"}],
    evidence_refs:[{status:"PASS", evidence_id:"ev_old"}],
    result:{available:true, evidence_backed:true, summary:"Completed"}, ...overrides};
}

test("completed work and historical PASS never imply fresh VERIFIED", () => {
  const value = assuranceModel(detail());
  assert.equal(value.state, "COMPLETED");
  assert.equal(value.runs[0].result, "pass");
  assert.equal(value.verification, "UNKNOWN");
  assert.match(value.verificationReason, /current source/);
});
test("open Findings, blocking reason and original request are not hidden", () => {
  const value = assuranceModel(detail(2, {task:{task_id:2, canonical_state:"BLOCKED",
    original_request:"완료했다고 말해도 승인 아님", blocked_reason:"Missing review"},
    findings:[{finding_id:3,resolved:false}]}));
  assert.equal(value.request,"완료했다고 말해도 승인 아님");
  assert.equal(value.blockedReason,"Missing review");
  assert.equal(value.findings[0].resolved,false);
  assert.equal(value.verification,"UNKNOWN");
});
test("missing arrays remain empty, not successful checks", () => {
  const value = assuranceModel(detail(1,{runs:null,evidence_refs:null}));
  assert.deepEqual(value.runs,[]); assert.deepEqual(value.evidence,[]);
  assert.equal(value.verification,"UNKNOWN");
});
test("unsupported schema and invalid target IDs are rejected", () => {
  assert.throws(()=>assuranceModel({...detail(),schema_version:2}));
  for(const id of [0,-1,"1",Number.MAX_SAFE_INTEGER+1]) assert.throws(()=>assuranceModel(detail(id)));
});
test("deep links accept only bounded positive task IDs", () => {
  const workspace = Object.create(AssuranceWorkspace.prototype);
  workspace.win = {location:{hash:"#workspace/task/123"}};
  assert.equal(workspace.hashTask(),123);
  for(const hash of ["#workspace/task/../../etc", "#workspace/task/0", "#workspace/task/1?project=2", "#workspace/task/99999999999"]) {
    workspace.win.location.hash=hash; assert.equal(workspace.hashTask(),null);
  }
});
function controller(fetch) {
  const workspace=Object.create(AssuranceWorkspace.prototype);
  Object.assign(workspace,{fetch,win:{location:{}},detailSequence:0,listSequence:0,
    clear(){},error(value){this.lastError=value;},text(){},render(value){this.rendered=value;}});
  return workspace;
}
test("late Task A response cannot overwrite current Task B", async () => {
  const pending = {};
  const workspace=controller(url=>new Promise(resolve=>{pending[url]=resolve;}));
  const first=workspace.openTask(1,false); const second=workspace.openTask(2,false);
  pending["/api/tasks/2"]({ok:true,json:async()=>detail(2)});await second;
  pending["/api/tasks/1"]({ok:true,json:async()=>detail(1)});await first;
  assert.equal(workspace.selectedId,2);assert.equal(workspace.detail.id,2);
  assert.equal(workspace.rendered.id,2);
});
test("wrong-target payload and failed read never become a result", async () => {
  const workspace=controller(async()=>({ok:true,json:async()=>detail(2)}));
  await workspace.openTask(1,false);
  assert.equal(workspace.detail,null);assert.match(workspace.lastError,/unavailable/);
  assert.equal(workspace.rendered,undefined);
});
test("opening records uses only the exact existing read endpoint", async () => {
  const requests=[];
  const workspace=controller(async(url,options)=>{requests.push([url,options]);return {ok:true,json:async()=>detail(1)};});
  await workspace.openTask(1,true);
  assert.equal(workspace.win.location.hash,"workspace/task/1");
  assert.deepEqual(requests,[["/api/tasks/1",{cache:"no-store"}]]);
  assert.equal(workspace.listSequence,1);
});
