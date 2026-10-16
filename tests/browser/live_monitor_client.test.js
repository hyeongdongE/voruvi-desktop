"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const {validateSnapshot, validateOrganization, validateOffice, displayState, monitorModel,
  organizationModel, officeModel, officeSelectionDetail, OfficeLauncher, ShellNavigation,
  OperatorAuthClient, OfficeDetailDrawer, LiveMonitor} =
  require("../../web_control_plane/static/app.js");

function snapshot(overrides = {}) {
  const value = {
    schema_version: 1,
    watermark: {session:{kind:"state_version", value:7}},
    meta: {partial: false, consistent: true, unavailable_sources: []},
    scope: {company_session_id: "cs_1"},
    company: {session: {company_session_id: "cs_1", status: "ACTIVE", state_version: 7},
      goal: {id: 35, title_preview: "Goal"},
      selected_project: {id: 9, name: "Product", state: "VALIDATION"}},
    tasks: {items: [{task_id: 173, state: "BLOCKED", instruction_preview: "Wait",
      state_source: "harness.task", state_confidence: "DIRECT"}]},
    projects: {items: []}, attention: {items: []}, evidence_refs: {items: []},
    knowledge_refs: {items: []}, recent_events: {session: {items: []}, harness: {items: []}},
    agents: {active_assignments: {total: 0}},
    source_health: [{source: "harness", ok: true, error_summary: null}]
  };
  return Object.assign(value, overrides);
}

function organization(overrides = {}) {
  const value = {
    schema_version: 1,
    meta: {partial: false, consistent: true},
    canonical_watermark: {session:{kind:"state_version", value:7}},
    departments: {items: [
      {department_id:"engineering", display_name:"Engineering", human_only:false, employee_count:1},
      {department_id:"human-governance", display_name:"Human Governance", human_only:true, employee_count:0}
    ]},
    employees: {items: [{employee_id:"emp_backend", display_name:"Rowan",
      department_id:"engineering", job_title:"Backend Engineer",
      assignment_status:"NO_ACTIVE_ASSIGNMENT", declared_capabilities:["backend.implement"]}]},
    active_assignments: {items: []},
    counts: {roster_count:1, active_assignment_count:0}
  };
  return Object.assign(value, overrides);
}

function office(overrides = {}) {
  const value = {
    schema_version: 1,
    meta: {partial: false, consistent: true},
    canonical_watermark: {session:{kind:"state_version", value:7}},
    zones: {items: [{zone_id:"BLOCKED_RECOVERY", label:"Blocked / Recovery",
      task_count:1, active_employee_count:0, attention_count:0}]},
    tasks: {items: [{task_id:173, canonical_state:"BLOCKED", zone_id:"BLOCKED_RECOVERY",
      source:"harness.task", confidence:"DIRECT"}]},
    employees: {items: []}, anomalies: {items: []},
    human_approval: {items:[]}, attention:{items:[]},
    counts: {active_employee_count:0, human_approval_count:0}
  };
  return Object.assign(value, overrides);
}

class FakeView {
  constructor() { this.states = []; this.rendered = []; }
  status(state, message) { this.states.push([state, message]); }
  render(value) { this.rendered.push(value); }
}
class FakeEventSource {
  constructor(url) { this.url = url; this.listeners = {}; FakeEventSource.last = this; }
  addEventListener(name, fn) { this.listeners[name] = fn; }
  emit(name, value = {}) { if (name === "open") this.onopen(value); else if (name === "error") this.onerror(value); else this.listeners[name](value); }
}
function response(value, ok = true) { return {ok, json: async () => value}; }
function projectionFetch(snapshots, organizations = [organization()], offices = [office()]) {
  let snapshotCalls = 0, organizationCalls = 0, officeCalls = 0;
  const fn = async url => {
    if (url === "/api/snapshot") return response(snapshots[Math.min(snapshotCalls++, snapshots.length - 1)]);
    if (url === "/api/organization") return response(organizations[Math.min(organizationCalls++, organizations.length - 1)]);
    if (url === "/api/office") return response(offices[Math.min(officeCalls++, offices.length - 1)]);
    return response({}, false);
  };
  fn.snapshotCalls = () => snapshotCalls; fn.organizationCalls = () => organizationCalls;
  fn.officeCalls = () => officeCalls;
  return fn;
}

function launcherDocument() {
  function node() {
    return {hidden:false, dataset:{}, textContent:"", attributes:{}, children:[],
      addEventListener(name, fn) { this[`on_${name}`] = fn; },
      setAttribute(name, value) { this.attributes[name] = value; },
      replaceChildren(...values) { this.children = values; },
      focus() { this.focused = true; }};
  }
  const nodes = Object.fromEntries(["office-toggle", "office-close", "office-diagnostics", "office-renderer-panel",
    "office-stage", "office-renderer-status", "office-renderer-detail"].map(id => [id, node()]));
  return {nodes, getElementById(id) { return nodes[id] || null; }};
}

function shellDocument() {
  function node(kind, name) {
    return {hidden:false, dataset:{[kind]:name}, attributes:{},
      addEventListener(event, fn) { this[`on_${event}`] = fn; },
      setAttribute(key, value) { this.attributes[key] = value; }};
  }
  const buttons = ["office", "tasks", "system"].map(name =>
    node("shellView", name));
  const panels = ["office", "tasks", "system"].map(name =>
    node("shellPanel", name));
  return {buttons, panels, querySelectorAll(selector) {
    if (selector === "[data-shell-view]") return buttons;
    if (selector === "[data-shell-panel]") return panels;
    return [];
  }};
}

function authDocument() {
  const input = {value:"", addEventListener(){}};
  const status = {textContent:""};
  const form = {addEventListener(name, fn) { this[`on_${name}`] = fn; }};
  const nodes = {"operator-exchange-code":input, "operator-auth-status":status,
    "operator-auth-form":form};
  return {nodes, getElementById(id) { return nodes[id] || null; }};
}

test("operator auth exchange is one-time input and credentials stay memory-only", async () => {
  const doc = authDocument(); doc.nodes["operator-exchange-code"].value = "one-time-secret";
  const calls = [];
  const client = new OperatorAuthClient({document:doc, fetch:async (url, options) => {
    calls.push([url, options]); return response({csrf_token:"csrf-memory-only",
      operator_session:{principal:{display_name:"Founder"}, expires_at:"soon"}});
  }});
  await client.exchange();
  assert.equal(doc.nodes["operator-exchange-code"].value, "");
  assert.equal(client.csrfToken, "csrf-memory-only");
  assert.equal(calls[0][0], "/api/auth/exchange");
  assert.equal(calls[0][1].credentials, "same-origin");
  assert.match(doc.nodes["operator-auth-status"].textContent, /Founder/);
});

test("operator auth readback relies on HttpOnly cookie, not browser storage", async () => {
  const doc = authDocument(); const calls = [];
  const client = new OperatorAuthClient({document:doc, fetch:async (url, value) => {
    calls.push([url, value]);
    return url === "/api/auth/csrf" ? response({csrf_token:"fresh-csrf"}) :
      response({operator_session:{principal:{display_name:"Founder"}, expires_at:"soon"}});
  }});
  await client.readback();
  assert.equal(calls[0][1].credentials, "same-origin");
  assert.equal(calls[1][0], "/api/auth/csrf"); assert.equal(client.csrfToken, "fresh-csrf");
});

test("authenticated work request uses canonical Goal context and never sends identity or provider", async () => {
  function node() { return {value:"", disabled:false, textContent:"", dataset:{}, attributes:{},
    addEventListener(name, fn) { this[`on_${name}`] = fn; },
    setAttribute(name, value) { this.attributes[name] = value; }, focus() {}}; }
  const ids = ["operator-auth-form","operator-exchange-code","operator-auth-status",
    "work-composer-toggle","work-request-form","work-request-instruction",
    "work-request-submit","work-request-cancel","work-request-status"];
  const nodes = Object.fromEntries(ids.map(id => [id,node()]));
  const composer = node(); const calls = []; let invalidated = 0;
  const doc = {getElementById:id => nodes[id] || null,
    querySelector:selector => selector === ".work-composer" ? composer : null};
  const client = new OperatorAuthClient({document:doc, fetch:async (url, options={}) => {
    calls.push([url, options]);
    if (url.endsWith("work-context")) return response({goal_id:35, allowed:true,
      expected_revision:"a".repeat(64)});
    if (url.endsWith("/work")) return response({ok:true, task_id:181,
      canonical_state:"READY", receipt_id:"wcr_1"});
    return response({}, false);
  }, crypto:{randomUUID:()=>"12345678-1234-1234-1234-123456789012"},
  onMutation:()=>{ invalidated++; }});
  client.session = {scopes:["harness.task.create"], principal:{display_name:"Founder"}};
  client.csrfToken = "csrf"; client.goalId = 35; client.projectId = 9;
  await client.refreshWork(); nodes["work-request-instruction"].value = "테스트용 업무 요청";
  await client.submitWork();
  const request = calls.find(([url]) => url.endsWith("/work"));
  const payload = JSON.parse(request[1].body);
  assert.equal(payload.instruction, "테스트용 업무 요청");
  assert.equal(Object.hasOwn(payload, "principal_id"), false);
  assert.equal(Object.hasOwn(payload, "provider"), false);
  assert.equal(request[1].headers["X-CSRF-Token"], "csrf");
  assert.equal(invalidated, 1);
});

test("primary shell is Korean-first and work intake has no direct Provider execution", () => {
  const fs = require("node:fs"); const path = require("node:path");
  const html = fs.readFileSync(path.join(__dirname,
    "../../web_control_plane/static/index.html"), "utf8");
  const source = fs.readFileSync(path.join(__dirname,
    "../../web_control_plane/static/app.js"), "utf8");
  for (const value of ["AI 오피스", "업무 지시하기", "사람 승인", "차단됨"])
    assert.match(html, new RegExp(value));
  assert.doesNotMatch(html, /data-shell-(?:view|panel)="(?:knowledge|activity)"/);
  const officeStart = html.indexOf('data-shell-panel="office"');
  const tasksStart = html.indexOf('data-shell-panel="tasks"');
  const composer = html.indexOf('class="work-composer"');
  assert.ok(officeStart < composer && composer < tasksStart);
  assert.doesNotMatch(html.slice(composer, tasksStart), /context-strip|office-tasks-list/);
  assert.doesNotMatch(source, /codex\.run|claude\.run|\/api\/provider|\/api\/shell/);
});

test("Human Gate submits only a persisted pending item without client identity", async () => {
  function node() { return {value:"", disabled:true, textContent:"", children:[],
    addEventListener(name, fn) { this[`on_${name}`] = fn; },
    replaceChildren(...items) { this.children = items; }, appendChild(item) { this.children.push(item); }}; }
  const ids = ["operator-auth-form","operator-exchange-code","operator-auth-status",
    "human-gate-items","human-gate-note","human-gate-status","human-gate-approve",
    "human-gate-reject","human-gate-subject"];
  const nodes = Object.fromEntries(ids.map(id => [id,node()])); let mutated = 0;
  const doc = {getElementById:id => nodes[id] || null, createElement:() => node()};
  const calls = [];
  const fetch = async (url, options = {}) => {
    calls.push([url, options]);
    if (url.endsWith("approval-context")) return response({project_id:1,
      expected_revision:"a".repeat(64), pending_items:[{subject:"product experiment",
        from_state:"VALIDATION",to_state:"EXPERIMENT",reasons:["approval required"]}]});
    if (url.endsWith("/approval")) return response({ok:true,receipt_id:"wcr_1"});
    return response({}, false);
  };
  const client = new OperatorAuthClient({document:doc, fetch,
    crypto:{randomUUID:()=>"12345678-1234-1234-1234-123456789012"},
    onMutation:()=>{ mutated++; }});
  client.session = {scopes:["company.project.approve"], principal:{display_name:"Founder"}};
  client.csrfToken = "csrf"; client.projectId = 1; await client.refreshGate();
  assert.equal(nodes["human-gate-approve"].disabled, false);
  await client.decide("approved");
  const submitted = JSON.parse(calls.find(([url]) => url.endsWith("/approval"))[1].body);
  assert.equal(submitted.subject, "product experiment"); assert.equal(submitted.decision, "approved");
  assert.equal(Object.hasOwn(submitted, "decided_by"), false);
  assert.equal(mutated, 1);
});

test("Human Gate requires an explicit subject selection when several decisions are pending", async () => {
  function node() { return {value:"", disabled:true, textContent:"", children:[],
    addEventListener(name, fn) { this[`on_${name}`] = fn; },
    replaceChildren(...items) { this.children = items; }, appendChild(item) { this.children.push(item); }}; }
  const ids = ["operator-auth-form","operator-exchange-code","operator-auth-status",
    "human-gate-items","human-gate-note","human-gate-status","human-gate-approve",
    "human-gate-reject","human-gate-subject"];
  const nodes = Object.fromEntries(ids.map(id => [id,node()])); const calls = [];
  const doc = {getElementById:id => nodes[id] || null, createElement:() => node()};
  const pending = [
    {subject:"product experiment",from_state:"VALIDATION",to_state:"EXPERIMENT",reasons:[]},
    {subject:"scale plan",from_state:"MEASURING",to_state:"SCALE",reasons:[]}
  ];
  const client = new OperatorAuthClient({document:doc, fetch:async (url, options={}) => {
    calls.push([url, options]);
    return url.endsWith("approval-context") ? response({project_id:1,
      expected_revision:"a".repeat(64),pending_items:pending}) :
      response({ok:true,receipt_id:"wcr_2"});
  }, crypto:{randomUUID:()=>"12345678-1234-1234-1234-123456789012"}});
  client.session = {scopes:["company.project.approve"], principal:{display_name:"Founder"}};
  client.csrfToken = "csrf"; client.projectId = 1; await client.refreshGate();
  nodes["human-gate-subject"].value = "scale plan";
  await client.decide("approved");
  const submitted = JSON.parse(calls.find(([url]) => url.endsWith("/approval"))[1].body);
  assert.equal(submitted.subject, "scale plan");
});

test("C1 initial Snapshot v1 renders canonical data", async () => {
  const view = new FakeView(), fetch = projectionFetch([snapshot()]);
  const monitor = new LiveMonitor({fetch, EventSource: FakeEventSource, view, now: () => "now"});
  await monitor.start(); assert.equal(view.rendered.length, 1);
  assert.equal(monitorModel(view.rendered[0]).tasks[0].state, "BLOCKED");
});
test("C2 unknown schema is safely rejected", () => assert.throws(() => validateSnapshot({schema_version: 2}), /requires schema_version 1/));
test("B organization schema mismatch is safely rejected", () => assert.throws(() => validateOrganization({schema_version: 2}), /Organization schema/));
test("Office schema mismatch is safely rejected", () => assert.throws(() => validateOffice({schema_version: 2}), /Office schema/));
test("C3 LIVE requires a usable Snapshot and connected transport", () => {
  assert.equal(displayState(snapshot(), false), "RECONNECTING"); assert.equal(displayState(snapshot(), true), "LIVE");
});
test("C4-C6 disconnect reconnect resync and fresh Snapshot converge", async () => {
  const a = snapshot(), b = snapshot(), c = snapshot(); c.tasks.items[0] = {...c.tasks.items[0], state: "COMPLETED"};
  const view = new FakeView(), fetch = projectionFetch([a, b, c], [organization(), organization(), organization()]);
  const monitor = new LiveMonitor({fetch, EventSource: FakeEventSource, view}); await monitor.start();
  const events = FakeEventSource.last; events.emit("open"); events.emit("connected"); await monitor.resyncPromise;
  assert.equal(view.states.at(-1)[0], "LIVE"); events.emit("error"); assert.equal(view.states.at(-1)[0], "RECONNECTING");
  events.emit("open"); events.emit("connected"); await monitor.resyncPromise;
  assert.equal(monitor.snapshot.tasks.items[0].state, "COMPLETED"); assert.equal(view.states.at(-1)[0], "LIVE");
});
test("C7 partial Snapshot is visibly PARTIAL", () => assert.equal(displayState(snapshot({meta:{partial:true, consistent:true, unavailable_sources:["knowledge"]}}), true), "PARTIAL"));
test("C8 inconsistent Snapshot is visibly STALE", () => assert.equal(displayState(snapshot({meta:{partial:false, consistent:false, consistency_reason:"changed"}}), true), "STALE"));

test("renderer diagnostics remain an explicit read-only browser action", async () => {
  const doc = launcherDocument();
  const launcher = new OfficeLauncher({document:doc, window:{}});
  await assert.rejects(launcher.diagnostics(), /렌더링이 끝난 뒤/);
  launcher.opened = true;
  launcher.renderer = {measureBaseline:async options => ({schema_version:1,
    scenario:options.scenario, marker:"read-only"})};
  assert.deepEqual(await launcher.diagnostics({scenario:"PRODUCTION_TRUTH"}), {
    schema_version:1, scenario:"PRODUCTION_TRUTH", marker:"read-only"});
});
test("visible diagnostics control downloads the production baseline without a console", async () => {
  const doc = launcherDocument(); const launcher = new OfficeLauncher({document:doc, window:{}});
  let settings = null;
  launcher.diagnostics = async options => { settings = options; return {schema_version:1}; };
  assert.deepEqual(await launcher.downloadDiagnostics(), {schema_version:1});
  assert.deepEqual(settings, {duration_ms:10000, open_close_cycles:5,
    scenario:"PRODUCTION_TRUTH", download:true});
  assert.equal(doc.nodes["office-diagnostics"].disabled, false);
  assert.match(doc.nodes["office-renderer-status"].textContent, /다운로드 완료/);
});
test("C9 invalidation triggers refetch", async () => {
  const view = new FakeView(), fetch = projectionFetch([snapshot(), snapshot(), snapshot()]);
  const monitor = new LiveMonitor({fetch, EventSource: FakeEventSource, view}); await monitor.start();
  FakeEventSource.last.emit("open"); FakeEventSource.last.emit("snapshot_invalidated"); await monitor.resyncPromise;
  assert.equal(fetch.snapshotCalls(), 2); assert.equal(fetch.organizationCalls(), 2);
  assert.equal(fetch.officeCalls(), 2);
});
test("C10 concurrent invalidations coalesce to one trailing fetch", async () => {
  let release; const first = new Promise(resolve => { release = resolve; });
  let snapshotCalls = 0; const fetch = url => {
    if (url === "/api/snapshot") { snapshotCalls++; return snapshotCalls === 1 ? first : Promise.resolve(response(snapshot())); }
    if (url === "/api/organization") return Promise.resolve(response(organization()));
    return Promise.resolve(response(office())); };
  const monitor = new LiveMonitor({fetch, EventSource: FakeEventSource, view: new FakeView()});
  const pending = monitor.requestResync("x"); monitor.requestResync("x"); monitor.requestResync("x");
  release(response(snapshot())); await pending; assert.equal(monitor.fetchCount, 2);
});
test("C11 failed resync is STALE, never LIVE", async () => {
  const view = new FakeView(); const monitor = new LiveMonitor({fetch: async () => { throw new Error("offline"); }, EventSource: FakeEventSource, view});
  await monitor.requestResync("x"); assert.equal(view.states.at(-1)[0], "STALE");
});
test("C12 source degradation remains visible", () => {
  const value = snapshot(); value.source_health = [{source:"knowledge", ok:false, error_summary:"unavailable"}];
  assert.deepEqual(monitorModel(value).sources[0], {name:"knowledge", ok:false, detail:"unavailable"});
});
test("C13 BLOCKED stays BLOCKED", () => assert.equal(monitorModel(snapshot()).tasks[0].state, "BLOCKED"));
test("C14 RUNNING is not rewritten as IMPLEMENTING", () => {
  const value = snapshot(); value.tasks.items[0].state = "RUNNING";
  assert.equal(monitorModel(value).tasks[0].state, "RUNNING");
});
test("C15 catalog does not generate employees", () => {
  const value = snapshot(); value.agents.catalog = {total:15, items:[{agent_id:"worker"}]};
  assert.equal(monitorModel(value).activeEmployees, 0);
});
test("B1-B4 departments names titles and no-assignment state render", () => {
  const model = organizationModel(organization());
  assert.equal(model.departments[0].name, "Engineering");
  assert.deepEqual(model.departments[0].employees[0], {id:"emp_backend", name:"Rowan",
    title:"Backend Engineer", status:"NO_ACTIVE_ASSIGNMENT", capabilities:["backend.implement"]});
  assert.equal(model.activeAssignmentCount, 0);
});
test("B5-B6 explicit assignment shows provider as provenance", () => {
  const value = organization();
  value.employees.items[0].assignment_status = "ASSIGNED";
  value.active_assignments.items = [{employee_id:"emp_backend", canonical_task_state:"RUNNING",
    task_ref:"harness-task:2", provider_provenance:{provider:"claude"},
    runtime_source:"supervisor.assignment", runtime_confidence:"JOINED"}];
  value.counts.active_assignment_count = 1;
  const model = organizationModel(value);
  assert.equal(model.assignments[0].label, "Rowan — RUNNING");
  assert.match(model.assignments[0].detail, /Provider: claude/);
  assert.equal(model.departments[0].employees[0].name, "Rowan");
});
test("B7-B8 identity survives resync while assignment changes", async () => {
  const first = organization(), second = organization();
  second.employees.items[0].assignment_status = "ASSIGNED";
  second.active_assignments.items = [{employee_id:"emp_backend", canonical_task_state:"BLOCKED",
    task_ref:"harness-task:173", provider_provenance:{provider:"codex"},
    runtime_source:"canonical.assignment", runtime_confidence:"JOINED"}];
  second.counts.active_assignment_count = 1;
  const view = new FakeView(), fetch = projectionFetch([snapshot(), snapshot()], [first, second]);
  const monitor = new LiveMonitor({fetch, EventSource: FakeEventSource, view}); await monitor.start();
  const before = organizationModel(monitor.organization).departments[0].employees[0];
  FakeEventSource.last.emit("open"); FakeEventSource.last.emit("snapshot_invalidated"); await monitor.resyncPromise;
  const after = organizationModel(monitor.organization).departments[0].employees[0];
  assert.equal(before.id, after.id); assert.equal(before.name, after.name);
  assert.equal(after.status, "ASSIGNED");
});
test("B9-B10 production semantics keep active zero and Human Governance empty", () => {
  const model = organizationModel(organization());
  assert.equal(model.activeAssignmentCount, 0);
  const human = model.departments.find(item => item.id === "human-governance");
  assert.equal(human.humanOnly, true); assert.equal(human.employees.length, 0);
});
test("Office projection renders truth without animation semantics", () => {
  const model = officeModel(office());
  assert.equal(model.tasks[0].label, "Task #173 — 차단·복구");
  assert.equal(model.activeEmployees, 0);
  assert.equal(model.employees.length, 0);
});
test("employee detail keeps roster availability separate from runtime work", () => {
  const detail = officeSelectionDetail({kind:"employee", item:{employee_id:"emp_backend"}},
    snapshot(), organization(), office());
  assert.equal(detail.title, "Rowan");
  assert.deepEqual(detail.facts.find(value => value[0] === "상태"),
    ["상태", "대기 중"]);
  assert.deepEqual(detail.facts.find(value => value[0] === "Provider 출처"),
    ["Provider 출처", "해당 없음"]);
});
test("task detail uses canonical Task state and explicitly linked Evidence", () => {
  const snap = snapshot();
  snap.evidence_refs.items = [{evidence_id:"ev_1", task_id:173, status:"VERIFIED"},
    {evidence_id:"ev_other", task_id:99, status:"VERIFIED"}];
  const detail = officeSelectionDetail({kind:"task", item:{task_id:173,
    zone_id:"BLOCKED_RECOVERY"}}, snap, organization(), office());
  assert.equal(detail.title, "Task #173");
  assert.match(detail.subtitle, /^차단됨 · BLOCKED/);
  assert.deepEqual(detail.evidence, ["ev_1 · VERIFIED"]);
  assert.deepEqual(detail.facts.find(value => value[0] === "담당 직원"),
    ["담당 직원", "현재 배정 없음"]);
});
test("read-only report separates current state, recorded result, and registered Evidence", async () => {
  function node() {
    return {textContent:"", children:[], addEventListener(){}, replaceChildren(...items) { this.children = items; },
      appendChild(item) { this.children.push(item); }, append(...items) { this.children.push(...items); }};
  }
  const nodes = Object.fromEntries(["office-detail-evidence", "task-detail-request",
    "task-detail-timeline", "task-detail-result", "task-detail-runs",
    "task-detail-limitations"].map(id => [id, node()]));
  const doc = {getElementById:id => nodes[id] || null, createElement:() => node()};
  const detail = {task:{canonical_state:"COMPLETED", original_request:"상태 점검"},
    result:{available:true, result_id:"tr_fixture", result_kind:"READ_ONLY_REPORT",
      recorded_at:"2026-09-26T08:43:08+00:00", summary:"RUNNING 1건",
      sections:[], fact_refs:["goal:35"]},
    runs:[{kind:"report_review", result:"pass", summary:"검토 통과"}], evidence_refs:[]};
  const drawer = new OfficeDetailDrawer({document:doc, fetch:async () => response(detail)});
  await drawer.loadTaskDetail(186);
  const resultText = nodes["task-detail-result"].children.map(item => item.textContent).join(" ");
  assert.match(resultText, /현재 업무 상태: 완료/);
  assert.match(resultText, /기록 시각: 2026-09-26T08:43:08/);
  assert.match(resultText, /현재 상태와 다를 수 있습니다/);
  assert.deepEqual(nodes["office-detail-evidence"].children.map(item => item.textContent),
    ["연결된 근거 자료 없음"]);
  assert.equal(nodes["task-detail-runs"].children[0].textContent, "결과 검토 · pass");
});
test("employee detail shows provider only as explicit assignment provenance", () => {
  const org = organization();
  org.active_assignments.items = [{employee_id:"emp_backend", task_ref:"harness-task:173",
    canonical_task_state:"RUNNING", run_ref:"run_1",
    provider_provenance:{provider:"codex"}}];
  org.counts.active_assignment_count = 1;
  const projected = office({employees:{items:[{employee_id:"emp_backend", task_ids:[173],
    runtime_source:"runtime_assignment", runtime_confidence:"JOINED"}]}});
  const detail = officeSelectionDetail({kind:"employee", item:{employee_id:"emp_backend"}},
    snapshot(), org, projected);
  assert.deepEqual(detail.facts.find(value => value[0] === "상태"),
    ["상태", "작업 중"]);
  assert.deepEqual(detail.facts.find(value => value[0] === "Provider 출처"),
    ["Provider 출처", "codex"]);
});
test("Office watermark mismatch becomes STALE instead of mixed rendering", async () => {
  const mismatch = office({canonical_watermark:{session:{kind:"state_version", value:8}}});
  const view = new FakeView();
  const monitor = new LiveMonitor({fetch:projectionFetch([snapshot()], [organization()], [mismatch]),
    EventSource:FakeEventSource, view});
  await monitor.start();
  assert.equal(view.states.at(-1)[0], "STALE");
  assert.equal(view.rendered.length, 0);
});
test("SSE resync replaces Office projection from the matching fresh set", async () => {
  const next = office();
  next.employees.items = [{employee_id:"emp_backend", zone_id:"ENGINEERING_FLOOR",
    behavior:"GENERIC_WORK", runtime_source:"organization.active_assignments",
    runtime_confidence:"JOINED"}];
  next.counts.active_employee_count = 1;
  const monitor = new LiveMonitor({
    fetch:projectionFetch([snapshot(), snapshot()], [organization(), organization()], [office(), next]),
    EventSource:FakeEventSource, view:new FakeView()});
  await monitor.start();
  FakeEventSource.last.emit("open");
  FakeEventSource.last.emit("snapshot_invalidated");
  await monitor.resyncPromise;
  assert.equal(monitor.office.counts.active_employee_count, 1);
});

test("2D Office renderer stays unloaded until explicit activation", async () => {
  const doc = launcherDocument(); let loads = 0;
  const renderer = {activate: async () => {}, update() {}, setVisible() {}, resize() {}};
  const launcher = new OfficeLauncher({document:doc, window:{}, api2DLoader:async () => {
    loads += 1; return {Office2DRenderer:class { constructor() { return renderer; }}};
  }});
  launcher.update(office(), organization());
  assert.equal(loads, 0);
  await launcher.open();
  assert.equal(loads, 1);
  assert.equal(doc.nodes["office-renderer-panel"].hidden, false);
});

test("Office-first default loads the 2D renderer after canonical projections", async () => {
  const doc = launcherDocument(); let loads = 0; const activations = [];
  const renderer = {activate: async (o, g) => activations.push([o, g]), update() {},
    setVisible() {}, resize() {}};
  const launcher = new OfficeLauncher({document:doc, window:{}, autoOpen:true,
    api2DLoader:async () => { loads += 1;
      return {Office2DRenderer:class { constructor() { return renderer; }}}; }});
  assert.equal(loads, 0);
  assert.equal(launcher.mode, undefined);
  launcher.update(office(), organization());
  await launcher.loading;
  assert.equal(loads, 1);
  assert.equal(activations.length, 1);
  assert.equal(doc.nodes["office-renderer-panel"].dataset.rendererState, "ready");
});

test("Office-first shell defaults to Office and pauses renderer outside that view", () => {
  const doc = shellDocument(); const visible = [];
  const navigation = new ShellNavigation({document:doc,
    launcher:{setShellVisible:value => visible.push(value)}});
  assert.equal(doc.panels[0].hidden, false);
  assert.equal(doc.panels[1].hidden, true);
  assert.equal(doc.buttons[0].attributes["aria-selected"], "true");
  assert.equal(visible.at(-1), true);
  assert.equal(navigation.activate("system"), true);
  assert.equal(doc.panels[0].hidden, true);
  assert.equal(doc.panels[2].hidden, false);
  assert.equal(visible.at(-1), false);
  assert.equal(navigation.activate("unknown"), false);
});

test("F1 renderer load failure leaves structural Office view available", async () => {
  const doc = launcherDocument();
  const launcher = new OfficeLauncher({document:doc, window:{},
    api2DLoader:async () => { throw new Error("2D module unavailable"); }});
  launcher.update(office(), organization());
  await launcher.open();
  assert.match(doc.nodes["office-renderer-status"].textContent, /업무와 회사 상태 정보는 계속 사용할 수 있습니다/);
  assert.equal(doc.nodes["office-renderer-panel"].dataset.rendererState, "unavailable");
});

test("S1-S3 live projection updates one renderer and close pauses it", async () => {
  const doc = launcherDocument(); const updates = [], visible = [];
  const renderer = {activate:async (o, g) => updates.push([o, g]),
    update:(o, g) => updates.push([o, g]), setVisible:value => visible.push(value), resize() {}};
  const launcher = new OfficeLauncher({document:doc, window:{},
    api2DLoader:async () => ({Office2DRenderer:class { constructor() { return renderer; }}})});
  launcher.update(office(), organization()); await launcher.open();
  const next = office({counts:{active_employee_count:1, human_approval_count:0}});
  launcher.update(next, organization());
  assert.equal(updates.length, 2);
  launcher.close();
  assert.equal(visible.at(-1), false);
  assert.equal(doc.nodes["office-renderer-panel"].hidden, true);
  await launcher.open();
  assert.equal(updates.at(-1)[0], next);
  assert.equal(visible.at(-1), true);
});
