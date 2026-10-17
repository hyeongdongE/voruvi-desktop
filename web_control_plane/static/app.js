(function (root) {
  "use strict";
  const STATES = Object.freeze(["INITIALIZING", "LIVE", "RECONNECTING", "RESYNCING", "PARTIAL", "STALE"]);
  const STATE_KO = Object.freeze({PLANNED:"대기 중", READY:"대기 중", RUNNING:"작업 중",
    VERIFYING:"검증 중", REVIEWING:"검토 중", BLOCKED:"차단됨", FAILED:"실패", COMPLETED:"완료"});
  const ZONE_KO = Object.freeze({WORK_QUEUE:"작업 대기", PRODUCT_ANALYSIS:"제품·분석",
    DESIGN_STUDIO:"디자인", ENGINEERING_FLOOR:"엔지니어링", QUALITY_SECURITY:"품질·보안",
    OPERATIONS_DOCUMENTATION:"운영·문서", TEST_LAB:"테스트 랩", REVIEW_ROOM:"리뷰 룸",
    HUMAN_APPROVAL:"사람 승인", BLOCKED_RECOVERY:"차단·복구"});
  function stateLabel(value) { return STATE_KO[value] ? `${STATE_KO[value]} · ${value}` : String(value || "알 수 없음"); }

  function validateSnapshot(snapshot) {
    if (!snapshot || snapshot.schema_version !== 1) {
      throw new Error("Unsupported Snapshot schema; this monitor requires schema_version 1.");
    }
    if (!snapshot.meta || !snapshot.tasks || !snapshot.source_health) {
      throw new Error("Snapshot v1 is incomplete.");
    }
    return snapshot;
  }

  function validateOrganization(organization) {
    if (!organization || organization.schema_version !== 1) {
      throw new Error("Unsupported Organization schema; this monitor requires schema_version 1.");
    }
    if (!organization.departments || !organization.employees ||
        !organization.active_assignments || !organization.counts) {
      throw new Error("Organization projection is incomplete.");
    }
    return organization;
  }

  function validateOffice(office) {
    if (!office || office.schema_version !== 1) {
      throw new Error("Unsupported Office schema; this monitor requires schema_version 1.");
    }
    if (!office.meta || !office.zones || !office.tasks || !office.employees ||
        !office.anomalies || !office.counts) {
      throw new Error("Office projection is incomplete.");
    }
    return office;
  }

  function stable(value) {
    if (Array.isArray(value)) return `[${value.map(stable).join(",")}]`;
    if (value && typeof value === "object") return `{${Object.keys(value).sort().map(key => `${JSON.stringify(key)}:${stable(value[key])}`).join(",")}}`;
    return JSON.stringify(value);
  }

  function displayState(snapshot, transportConnected) {
    if (snapshot.meta.partial) return "PARTIAL";
    if (!snapshot.meta.consistent) return "STALE";
    return transportConnected ? "LIVE" : "RECONNECTING";
  }

  function monitorModel(snapshot) {
    validateSnapshot(snapshot);
    const company = snapshot.company || {};
    const session = company.session || {};
    const goal = company.goal || {};
    const project = company.selected_project || {};
    return {
      sessionId: session.company_session_id || snapshot.scope.company_session_id || "—",
      sessionState: session.status || "—",
      sessionVersion: session.state_version == null ? "—" : String(session.state_version),
      project: project.id ? `#${project.id} ${project.name} [${project.state}]` : "선택된 프로젝트 없음",
      delivery: (() => {
        const spine = company.delivery_spine;
        if (!spine) return "SI 납품 연결 없음";
        return `요청 ${spine.request_id} · Goal ${(spine.goal_ids || []).length} · Task ${(spine.work || []).length} · Artifact ${(spine.artifacts || []).length} · Rework ${(spine.rework || []).length}`;
      })(),
      goal: goal.id ? `#${goal.id} ${goal.title_preview || ""}` : "활성 목표 없음",
      activeEmployees: Number((((snapshot.agents || {}).active_assignments || {}).total || 0)),
      tasks: (snapshot.tasks.items || []).map(task => ({
        id: task.task_id, state: task.state, objective: task.instruction_preview,
        provenance: `${task.state_source} / ${task.state_confidence}`
      })),
      projects: ((snapshot.projects || {}).items || []).map(item =>
        `#${item.project_id} ${item.name} [${item.state}] — ${item.state_confidence}`),
      attention: ((snapshot.attention || {}).items || []).map(item => ({
        label: item.task_id ? `${item.type} — Task #${item.task_id}` : item.type,
        detail: `${item.reason} — ${item.source} / ${item.confidence}`
      })),
      sources: snapshot.source_health.map(item => ({name: item.source, ok: item.ok,
        detail: item.ok ? "available" : item.error_summary})),
      evidence: ((snapshot.evidence_refs || {}).items || []).slice(0, 8).map(item =>
        `${item.evidence_id} — ${item.status} — ${item.confidence}`),
      knowledge: ((snapshot.knowledge_refs || {}).items || []).slice(0, 8).map(item =>
        `${item.note_id} — ${item.title} — ${item.confidence}`),
      activity: [
        ...((((snapshot.recent_events || {}).session || {}).items) || []),
        ...((((snapshot.recent_events || {}).harness || {}).items) || [])
      ].slice(-12).reverse().map(item => ({
        label: `${item.event_type || "EVENT"} — ${item.summary || ""}`,
        detail: `${item.timestamp || ""} — ${item.source} / ${item.confidence}`
      }))
    };
  }

  function organizationModel(organization) {
    validateOrganization(organization);
    const employees = organization.employees.items || [];
    const byDepartment = new Map();
    employees.forEach(employee => {
      const values = byDepartment.get(employee.department_id) || [];
      values.push({id: employee.employee_id, name: employee.display_name,
        title: employee.job_title, status: employee.assignment_status,
        capabilities: employee.declared_capabilities || []});
      byDepartment.set(employee.department_id, values);
    });
    const departments = (organization.departments.items || []).map(department => ({
      id: department.department_id, name: department.display_name,
      humanOnly: department.human_only, employeeCount: department.employee_count,
      employees: byDepartment.get(department.department_id) || []
    }));
    const names = new Map(employees.map(employee => [employee.employee_id, employee.display_name]));
    const assignments = (organization.active_assignments.items || []).map(assignment => ({
      label: `${names.get(assignment.employee_id) || assignment.employee_id} — ${assignment.canonical_task_state || "UNKNOWN"}`,
      detail: `${assignment.task_ref || "No task reference"} · ${assignment.run_ref || "No run reference"} · Runtime: ${assignment.runtime_instance_id || "UNKNOWN"} · Provider: ${(assignment.provider_provenance || {}).provider || "UNKNOWN"} · ${assignment.runtime_source || "unknown source"} / ${assignment.runtime_confidence}`
    }));
    return {departments, assignments,
      rosterCount: organization.counts.roster_count,
      activeAssignmentCount: organization.counts.active_assignment_count};
  }

  function officeModel(office) {
    validateOffice(office);
    return {
      zones: (office.zones.items || []).map(zone => ({
        label: ZONE_KO[zone.zone_id] || zone.label,
        detail: `업무 ${zone.task_count}건 · 작업 중 ${zone.active_employee_count}명 · 확인 필요 ${zone.attention_count}건`
      })),
      tasks: (office.tasks.items || []).map(task => ({
        label: `Task #${task.task_id} — ${ZONE_KO[task.zone_id] || task.zone_id}`,
        detail: `${stateLabel(task.canonical_state)} · ${task.source} / ${task.confidence}`
      })),
      employees: (office.employees.items || []).map(employee => ({
        label: `${employee.employee_id} — ${employee.zone_id || "UNRESOLVED"}`,
        detail: `${employee.behavior} · ${employee.runtime_source} / ${employee.runtime_confidence}`
      })),
      anomalies: (office.anomalies.items || []).map(item => ({
        label: `${item.type} — ${item.severity}`,
        detail: item.explanation
      })),
      activeEmployees: office.counts.active_employee_count,
      humanApprovals: office.counts.human_approval_count
    };
  }

  function taskRefId(value) {
    if (value == null) return null;
    if (typeof value === "number") return value;
    if (typeof value === "object" && value.task_id != null) return Number(value.task_id);
    const match = String(value).match(/(?:task[:#-]?|^)(\d+)$/i);
    return match ? Number(match[1]) : null;
  }

  function officeSelectionDetail(selection, snapshot, organization, office) {
    if (!selection || !["employee", "task"].includes(selection.kind)) {
      throw new Error("Unsupported Office selection.");
    }
    validateSnapshot(snapshot); validateOrganization(organization); validateOffice(office);
    const item = selection.item || {};
    const profiles = organization.employees.items || [];
    const assignments = organization.active_assignments.items || [];
    const tasks = snapshot.tasks.items || [];
    const officeEmployees = office.employees.items || [];
    const evidence = (snapshot.evidence_refs || {}).items || [];
    if (selection.kind === "employee") {
      const employeeId = item.employee_id;
      const profile = profiles.find(value => value.employee_id === employeeId);
      if (!profile) throw new Error("Employee profile is unavailable.");
      const active = assignments.filter(value => value.employee_id === employeeId);
      const marker = officeEmployees.find(value => value.employee_id === employeeId);
      const taskIds = new Set([
        ...((marker && marker.task_ids) || []).map(Number),
        ...active.map(value => taskRefId(value.task_ref)).filter(value => value != null)
      ]);
      const states = [...new Set(active.map(value => value.canonical_task_state || "UNKNOWN"))];
      const providers = [...new Set(active.map(value =>
        (value.provider_provenance || {}).provider || "UNKNOWN"))];
      return {
      kind: "employee", title: profile.display_name,
      subtitle: `${profile.job_title} · ${profile.department_id}`,
      facts: [
          ["상태", active.length ? "작업 중" : "대기 중"],
          ["원본 업무 상태", states.length ? states.map(stateLabel).join(", ") : "현재 배정된 업무 없음"],
          ["현재 업무", taskIds.size ? [...taskIds].map(id => `#${id}`).join(", ") : "없음"],
          ["Provider 출처", providers.length ? providers.join(", ") : "해당 없음"],
          ["RuntimeAssignment", String(active.length)],
          ["원본 / 신뢰도", marker ? `${marker.runtime_source} / ${marker.runtime_confidence}` :
            "presentation_registry / runtime 배정 없음"]
        ],
        evidence: evidence.filter(value => taskIds.has(Number(value.task_id))).slice(0, 4)
          .map(value => `${value.evidence_id} · ${value.status}`)
      };
    }
    const taskId = Number(item.task_id);
    const task = tasks.find(value => Number(value.task_id) === taskId);
    if (!task) throw new Error("Canonical Task detail is unavailable.");
    const assigned = assignments.filter(value => taskRefId(value.task_ref) === taskId);
    const names = new Map(profiles.map(value => [value.employee_id, value.display_name]));
    return {
      kind: "task", title: `Task #${taskId}`,
      subtitle: `${stateLabel(task.state)} · ${ZONE_KO[item.zone_id] || item.zone_id || "활성 오피스 공간 없음"}`,
      facts: [
        ["업무 요청", task.instruction_preview || "미리보기 없음"],
        ["원본 상태", stateLabel(task.state)],
        ["우선순위", task.risk || task.priority || "알 수 없음"],
        ["시도", task.attempt_number == null ? "알 수 없음" : String(task.attempt_number)],
        ["담당 직원", assigned.length ? assigned.map(value =>
          names.get(value.employee_id) || value.employee_id).join(", ") : "현재 배정 없음"],
        ["실행", assigned.length ? assigned.map(value => value.run_ref || "알 수 없음").join(", ") : "없음"],
        ["원본 / 신뢰도", `${task.state_source} / ${task.state_confidence}`]
      ],
      evidence: evidence.filter(value => Number(value.task_id) === taskId).slice(0, 6)
        .map(value => `${value.evidence_id} · ${value.status}`)
    };
  }

  class OfficeDetailDrawer {
    constructor(options) {
      this.doc = options.document;
      this.drawer = this.doc.getElementById("office-detail-drawer");
      this.closeButton = this.doc.getElementById("office-detail-close");
      this.title = this.doc.getElementById("office-detail-title");
      this.subtitle = this.doc.getElementById("office-detail-subtitle");
      this.facts = this.doc.getElementById("office-detail-facts");
      this.evidence = this.doc.getElementById("office-detail-evidence");
      this.fetch = options.fetch || (root.fetch && root.fetch.bind(root));
      this.extended = this.doc.getElementById("task-detail-extended");
      this.request = this.doc.getElementById("task-detail-request");
      this.timeline = this.doc.getElementById("task-detail-timeline");
      this.result = this.doc.getElementById("task-detail-result");
      this.runs = this.doc.getElementById("task-detail-runs");
      this.limitations = this.doc.getElementById("task-detail-limitations");
      this.latest = null; this.selection = null; this.trigger = null;
      if (this.closeButton) this.closeButton.addEventListener("click", () => this.close());
      if (this.drawer) this.drawer.addEventListener("keydown", event => {
        if (event.key === "Escape") { event.preventDefault(); this.close(); }
      });
    }
    update(snapshot, organization, office) {
      this.latest = {snapshot, organization, office};
      if (this.selection && this.drawer && !this.drawer.hidden) this.show(this.selection);
    }
    show(selection, trigger) {
      if (!this.latest || !this.drawer) return false;
      const model = officeSelectionDetail(selection, this.latest.snapshot,
        this.latest.organization, this.latest.office);
      this.selection = selection; this.trigger = trigger || this.trigger;
      this.title.textContent = model.title; this.subtitle.textContent = model.subtitle;
      this.facts.replaceChildren();
      model.facts.forEach(([label, value]) => {
        const row = this.doc.createElement("div");
        const term = this.doc.createElement("dt"); term.textContent = label;
        const detail = this.doc.createElement("dd"); detail.textContent = value;
        row.append(term, detail); this.facts.appendChild(row);
      });
      this.evidence.replaceChildren();
      const values = model.evidence.length ? model.evidence : ["연결된 근거 자료 없음"];
      values.forEach(value => { const li = this.doc.createElement("li"); li.textContent = value;
        this.evidence.appendChild(li); });
      this.drawer.hidden = false;
      if (this.closeButton) this.closeButton.focus();
      if (this.extended) this.extended.hidden = model.kind !== "task";
      if (model.kind === "task") this.loadTaskDetail(Number((selection.item || {}).task_id));
      return true;
    }
    async loadTaskDetail(taskId) {
      if (!this.fetch || !taskId) return;
      if (this.request) this.request.textContent = "업무 상세를 불러오는 중…";
      try {
        const response = await this.fetch(`/api/tasks/${taskId}`, {cache:"no-store"});
        if (!response.ok) throw new Error("업무 상세를 불러올 수 없습니다.");
        const detail = await response.json(); const task = detail.task || {};
        if (this.request) this.request.textContent = task.original_request || "원문 요청 없음";
        if (this.timeline) {
          this.timeline.replaceChildren();
          const events = detail.timeline || [];
          (events.length ? events : [{to_state:"UNKNOWN", summary:"기록된 진행 이벤트 없음"}]).forEach(item => {
            const li = this.doc.createElement("li");
            li.textContent = item.to_state === "UNKNOWN" ? item.summary : `${stateLabel(item.to_state)} — ${item.summary || "상태 변경"}`;
            if (item.timestamp) { const time = this.doc.createElement("small"); time.textContent = item.timestamp; li.appendChild(time); }
            this.timeline.appendChild(li);
          });
        }
        if (this.result) {
          const result = detail.result || {};
          this.result.replaceChildren();
          if (result.available) {
            const current = this.doc.createElement("p");
            current.textContent = `현재 업무 상태: ${stateLabel(task.canonical_state)}`;
            this.result.appendChild(current);
          }
          const summary = this.doc.createElement("p");
          summary.textContent = result.available
            ? (result.summary || "완료되었지만 등록된 사용자용 결과 요약이 없습니다. 근거 자료를 확인하세요.")
            : "아직 최종 결과가 생성되지 않았습니다.";
          this.result.appendChild(summary);
          if (result.available) (result.sections || []).forEach(section => {
            const block = this.doc.createElement("section");
            const title = this.doc.createElement("h4"); title.textContent = section.title || "상세";
            const content = this.doc.createElement("p"); content.textContent = section.content || "";
            block.append(title, content); this.result.appendChild(block);
          });
          if (result.available && result.result_id) {
            const provenance = this.doc.createElement("small");
            provenance.textContent = `원본 결과 기록: ${result.result_id}` +
              (result.recorded_at ? ` · 기록 시각: ${result.recorded_at}` : "");
            this.result.appendChild(provenance);
            if (result.result_kind === "READ_ONLY_REPORT") {
              const context = this.doc.createElement("p");
              context.textContent = "위 회사 현황은 보고서 작성 중 조회한 상태입니다. 현재 상태와 다를 수 있습니다.";
              this.result.appendChild(context);
            }
          }
        }
        if (this.runs) {
          this.runs.replaceChildren(); const runs = detail.runs || [];
          (runs.length ? runs : [{kind:"검증", result:"기록 없음", summary:""}]).forEach(item => {
            const li = this.doc.createElement("li");
            const kind = {report:"보고서 생성", report_review:"결과 검토", test:"검증", review:"리뷰"}[item.kind] || item.kind;
            li.textContent = `${kind} · ${item.result}`;
            if (item.summary) { const small = this.doc.createElement("small"); small.textContent = item.summary; li.appendChild(small); }
            this.runs.appendChild(li);
          });
        }
        if (this.limitations) {
          this.limitations.replaceChildren();
          const findings = (detail.findings || []).filter(item => !item.resolved);
          const resultLimitations = ((detail.result || {}).limitations || []).map(item => ({
            detail: typeof item === "string" ? item : (item.detail || item.summary || JSON.stringify(item))
          }));
          const values = task.blocked_reason ? [{detail:task.blocked_reason}] : resultLimitations.concat(findings);
          (values.length ? values : [{detail:"현재 기록된 미해결 제약 없음"}]).forEach(item => {
            const li = this.doc.createElement("li"); li.textContent = item.detail; this.limitations.appendChild(li);
          });
        }
        if (this.evidence) {
          this.evidence.replaceChildren(); const refs = detail.evidence_refs || [];
          (refs.length ? refs : [{evidence_id:"연결된 근거 자료 없음"}]).forEach(item => {
            const li = this.doc.createElement("li");
            li.textContent = item.evidence_id + (item.status ? ` · ${item.status}` : "");
            if (item.artifact_ref) { const small = this.doc.createElement("small"); small.textContent = item.artifact_ref; li.appendChild(small); }
            this.evidence.appendChild(li);
          });
        }
      } catch (error) {
        if (this.request) this.request.textContent = error && error.message ? error.message : "업무 상세를 불러올 수 없습니다.";
      }
    }
    close() {
      if (!this.drawer) return;
      this.drawer.hidden = true;
      if (this.extended) this.extended.hidden = true;
      if (this.trigger && this.trigger.focus) this.trigger.focus();
      this.trigger = null;
    }
  }

  function loadOffice2DRendererScript(doc) {
    if (root.AIOffice2DRenderer) return Promise.resolve(root.AIOffice2DRenderer);
    const modules = ["localization", "visual_theme", "asset_registry", "layout_config", "flat_layout_config",
      "scene_model", "animation_planner", "renderer_contract", "interaction_adapter", "shape_registry", "flat_renderer"]
      .map(name => `/static/office-2d/${name}.js`).concat("/static/office_2d_renderer.js");
    const load = src => new Promise((resolve, reject) => {
      const existing = doc.querySelector && doc.querySelector(`script[src="${src}"]`);
      if (existing) {
        if (existing.dataset.loaded === "true") return resolve();
        existing.addEventListener("load", resolve, {once: true});
        existing.addEventListener("error", () => reject(new Error(`2D Office module failed to load: ${src}`)), {once: true});
        return;
      }
      const script = doc.createElement("script");
      script.src = src;
      script.defer = true;
      script.dataset.office2dRenderer = "true";
      script.addEventListener("load", () => { script.dataset.loaded = "true"; resolve(); }, {once: true});
      script.addEventListener("error", () => reject(new Error(`2D Office module failed to load: ${src}`)), {once: true});
      doc.head.appendChild(script);
    });
    return modules.reduce((chain, src) => chain.then(() => load(src)), Promise.resolve())
      .then(() => root.AIOffice2DRenderer || Promise.reject(new Error("2D Office renderer module is unavailable.")));
  }

  class OfficeLauncher {
    constructor(options) {
      this.doc = options.document;
      this.win = options.window || root;
      this.api2DLoader = options.api2DLoader || (() => loadOffice2DRendererScript(this.doc));
      this.renderer = null;
      this.latest = null;
      this.opened = Boolean(options.autoOpen);
      this.shellVisible = true;
      this.loading = null;
      this.toggle = this.doc.getElementById("office-toggle");
      this.closeButton = this.doc.getElementById("office-close");
      this.panel = this.doc.getElementById("office-renderer-panel");
      this.stage = this.doc.getElementById("office-stage");
      this.status = this.doc.getElementById("office-renderer-status");
      this.detail = this.doc.getElementById("office-renderer-detail");
      this.diagnosticsButton = this.doc.getElementById("office-diagnostics");
      this.onSelect = options.onSelect || null;
      if (this.toggle) this.toggle.addEventListener("click", () => this.open());
      if (this.closeButton) this.closeButton.addEventListener("click", () => this.close());
      if (this.diagnosticsButton) this.diagnosticsButton.addEventListener("click", () =>
        this.downloadDiagnostics());
      if (this.panel) this.panel.dataset.rendererMode = "2d";
      if (this.panel && this.opened) this.panel.hidden = false;
    }
    announce(message) { if (this.status) this.status.textContent = message; }
    update(office, organization) {
      this.latest = {office, organization};
      if (this.renderer && this.opened) {
        try {
          this.renderer.update(office, organization);
          this.renderer.setVisible(this.shellVisible);
        }
        catch (error) { this.fail(error); }
      } else if (this.opened && this.shellVisible && !this.loading) {
        this.open();
      }
    }
    async open() {
      this.opened = true;
      if (this.panel) this.panel.hidden = false;
      if (this.toggle) this.toggle.setAttribute("aria-expanded", "true");
      if (!this.latest) { this.announce("오피스 상태가 아직 동기화되지 않았습니다."); return; }
      if (this.renderer) {
        try {
          this.renderer.update(this.latest.office, this.latest.organization);
          this.renderer.setVisible(this.shellVisible);
          this.renderer.resize();
        } catch (error) { this.fail(error); }
        return;
      }
      if (this.loading) return this.loading;
      this.announce("2D 오피스를 불러오는 중…");
      this.loading = this.api2DLoader().then(api => {
        const Renderer = api && api.Office2DRenderer;
        if (!Renderer) throw new Error("오피스 렌더러 API를 사용할 수 없습니다.");
        this.renderer = new Renderer({container: this.stage, status: this.status,
          detail: this.detail, document: this.doc, window: this.win, quality: "BALANCED",
          onSelect: this.onSelect});
        return Promise.resolve(this.renderer.activate(this.latest.office, this.latest.organization)).then(result => {
          this.renderer.setVisible(this.shellVisible);
          if (this.panel) this.panel.dataset.rendererState = "ready";
          return result;
        });
      }).catch(error => { this.fail(error); return null; }).finally(() => { this.loading = null; });
      return this.loading;
    }
    close() {
      this.opened = false;
      if (this.renderer) this.renderer.setVisible(false);
      if (this.panel) this.panel.hidden = true;
      if (this.toggle) { this.toggle.setAttribute("aria-expanded", "false"); this.toggle.focus(); }
    }
    setShellVisible(visible) {
      this.shellVisible = Boolean(visible);
      if (this.renderer) {
        this.renderer.setVisible(this.opened && this.shellVisible);
        if (this.opened && this.shellVisible) this.renderer.resize();
      } else if (this.opened && this.shellVisible && this.latest && !this.loading) {
        this.open();
      }
    }
    async diagnostics(options) {
      if (!this.renderer || !this.opened) {
        throw new Error("오피스 렌더링이 끝난 뒤 진단을 실행하세요.");
      }
      const result = await this.renderer.measureBaseline(options || {});
      if (options && options.download) {
        const blob = new this.win.Blob([JSON.stringify(result, null, 2)], {type:"application/json"});
        const url = this.win.URL.createObjectURL(blob);
        const link = this.doc.createElement("a");
        link.href = url;
        link.download = `ai-office-baseline-${result.scenario.toLowerCase()}-${Date.now()}.json`;
        link.click();
        this.win.URL.revokeObjectURL(url);
      }
      return result;
    }
    async downloadDiagnostics() {
      if (this.diagnosticsButton) this.diagnosticsButton.disabled = true;
      this.announce("10초 동안 오피스 성능을 측정하는 중…");
      try {
        const result = await this.diagnostics({duration_ms:10000, open_close_cycles:5,
          scenario:"PRODUCTION_TRUTH", download:true});
        this.announce("오피스 진단 정보 다운로드 완료 · 렌더러는 상태 표시 전용입니다.");
        return result;
      } catch (error) {
        const message = error && error.message ? error.message : "Diagnostics unavailable.";
        this.announce(message);
        return null;
      } finally {
        if (this.diagnosticsButton) this.diagnosticsButton.disabled = false;
      }
    }
    fail(error) {
      if (this.renderer) { try { this.renderer.setVisible(false); } catch (_) {} }
      const message = error && error.message ? error.message : "오피스 렌더러를 사용할 수 없습니다.";
      this.announce(`${message} 업무와 회사 상태 정보는 계속 사용할 수 있습니다.`);
      if (this.stage) this.stage.replaceChildren();
      if (this.panel) this.panel.dataset.rendererState = "unavailable";
    }
  }

  class ShellNavigation {
    constructor(options) {
      this.doc = options.document;
      this.launcher = options.launcher;
      this.buttons = Array.from(this.doc.querySelectorAll("[data-shell-view]"));
      this.panels = Array.from(this.doc.querySelectorAll("[data-shell-panel]"));
      this.buttons.forEach(button => button.addEventListener("click", () =>
        this.activate(button.dataset.shellView)));
      this.activate("office");
    }
    activate(name) {
      if (!this.panels.some(panel => panel.dataset.shellPanel === name)) return false;
      this.buttons.forEach(button => button.setAttribute("aria-selected",
        button.dataset.shellView === name ? "true" : "false"));
      this.panels.forEach(panel => { panel.hidden = panel.dataset.shellPanel !== name; });
      if (this.doc.body) this.doc.body.dataset.productView = name;
      if (this.launcher) this.launcher.setShellVisible(name === "office");
      return true;
    }
  }

  class OperatorAuthClient {
    constructor(options) {
      this.fetch = options.fetch; this.doc = options.document;
      this.crypto = options.crypto; this.onMutation = options.onMutation || (() => {});
      this.csrfToken = null; this.session = null; this.projectId = null; this.goalId = null;
      this.gateContext = null; this.workContext = null; this.trustRootContext = null;
      this.clarificationContext = null;
      this.form = this.doc && this.doc.getElementById("operator-auth-form");
      this.input = this.doc && this.doc.getElementById("operator-exchange-code");
      this.status = this.doc && this.doc.getElementById("operator-auth-status");
      this.gateItems = this.doc && this.doc.getElementById("human-gate-items");
      this.gateSelect = this.doc && this.doc.getElementById("human-gate-subject");
      this.gateNote = this.doc && this.doc.getElementById("human-gate-note");
      this.gateStatus = this.doc && this.doc.getElementById("human-gate-status");
      this.approveButton = this.doc && this.doc.getElementById("human-gate-approve");
      this.rejectButton = this.doc && this.doc.getElementById("human-gate-reject");
      this.clarificationId = this.doc && this.doc.getElementById("project-clarification-id");
      this.clarificationPreview = this.doc && this.doc.getElementById("project-clarification-preview");
      this.clarificationQuestion = this.doc && this.doc.getElementById("project-clarification-question");
      this.clarificationAnswer = this.doc && this.doc.getElementById("project-clarification-answer");
      this.clarificationSubmit = this.doc && this.doc.getElementById("project-clarification-submit");
      this.clarificationStatus = this.doc && this.doc.getElementById("project-clarification-status");
      this.trustRootInput = this.doc && this.doc.getElementById("trust-root-candidate-id");
      this.trustRootPreview = this.doc && this.doc.getElementById("trust-root-preview");
      this.trustRootApprove = this.doc && this.doc.getElementById("trust-root-approve");
      this.trustRootDetails = this.doc && this.doc.getElementById("trust-root-details");
      this.trustRootStatus = this.doc && this.doc.getElementById("trust-root-status");
      this.workComposer = this.doc && this.doc.querySelector ? this.doc.querySelector(".work-composer") : null;
      this.workToggle = this.doc && this.doc.getElementById("work-composer-toggle");
      this.workForm = this.doc && this.doc.getElementById("work-request-form");
      this.workInput = this.doc && this.doc.getElementById("work-request-instruction");
      this.workCriteria = this.doc && this.doc.getElementById("work-request-criteria");
      this.workSubmit = this.doc && this.doc.getElementById("work-request-submit");
      this.workCancel = this.doc && this.doc.getElementById("work-request-cancel");
      this.workStatus = this.doc && this.doc.getElementById("work-request-status");
      if (this.form) this.form.addEventListener("submit", event => {
        event.preventDefault(); this.exchange();
      });
      if (this.approveButton) this.approveButton.addEventListener("click", () => this.decide("approved"));
      if (this.rejectButton) this.rejectButton.addEventListener("click", () => this.decide("rejected"));
      if (this.clarificationPreview) this.clarificationPreview.addEventListener("click", () => this.previewClarification());
      if (this.clarificationSubmit) this.clarificationSubmit.addEventListener("click", () => this.answerClarification());
      if (this.trustRootPreview) this.trustRootPreview.addEventListener("click", () => this.previewTrustRoot());
      if (this.trustRootApprove) this.trustRootApprove.addEventListener("click", () => this.approveTrustRoot());
      if (this.workToggle) this.workToggle.addEventListener("click", () => this.expandComposer(true));
      if (this.workCancel) this.workCancel.addEventListener("click", () => this.expandComposer(false));
      if (this.workForm) this.workForm.addEventListener("submit", event => {
        event.preventDefault(); this.submitWork();
      });
    }
    announce(message) { if (this.status) this.status.textContent = message; }
    async readback() {
      const response = await this.fetch("/api/auth/session", {
        cache: "no-store", credentials: "same-origin"
      });
      if (!response.ok) { this.session = null; this.announce("인증되지 않음"); this.renderWork(); return null; }
      const body = await response.json(); this.session = body.operator_session;
      const csrf = await this.fetch("/api/auth/csrf", {
        method: "POST", credentials: "same-origin", headers: {"Content-Type": "application/json"}
      });
      if (!csrf.ok) { this.session = null; this.announce("인증 갱신 실패"); this.renderWork(); return null; }
      this.csrfToken = (await csrf.json()).csrf_token;
      this.announce(`${this.session.principal.display_name} 인증됨 · ${this.session.expires_at}까지`);
      await Promise.all([this.refreshGate(), this.refreshWork()]);
      if (root.__verificationWorkspace) await root.__verificationWorkspace.enter();
      return this.session;
    }
    async exchange() {
      const code = this.input ? this.input.value : "";
      if (this.input) this.input.value = "";
      if (!code) { this.announce("일회용 교환 코드를 입력하세요."); return null; }
      this.announce("일회용 자격 증명을 교환하는 중…");
      try {
        const response = await this.fetch("/api/auth/exchange", {
          method: "POST", credentials: "same-origin",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({exchange_code: code})
        });
        if (!response.ok) throw new Error("exchange rejected");
        const body = await response.json();
        this.csrfToken = body.csrf_token; this.session = body.operator_session;
        this.announce(`${this.session.principal.display_name} 인증됨 · ${this.session.expires_at}까지`);
        await Promise.all([this.refreshGate(), this.refreshWork()]);
        if (root.__verificationWorkspace) await root.__verificationWorkspace.enter();
        return this.session;
      } catch (_) {
        this.csrfToken = null; this.session = null;
        this.announce("인증에 실패했거나 교환 코드가 만료되었습니다."); this.renderWork();
        return null;
      }
    }
    setContext(projectId, goalId) {
      const nextProject = projectId == null ? null : Number(projectId);
      if (this.projectId !== nextProject) {
        this.clarificationContext = null;
        if (this.clarificationSubmit) this.clarificationSubmit.disabled = true;
        if (this.clarificationQuestion) this.clarificationQuestion.textContent = "";
      }
      this.projectId = nextProject;
      this.goalId = goalId == null ? null : Number(goalId);
      if (this.session) Promise.all([this.refreshGate(), this.refreshWork()]);
    }
    setProject(projectId) { this.setContext(projectId, this.goalId); }
    clarificationMessage(message) {
      if (this.clarificationStatus) this.clarificationStatus.textContent = message || "";
    }
    async previewClarification() {
      this.clarificationContext = null;
      if (this.clarificationSubmit) this.clarificationSubmit.disabled = true;
      const id = this.clarificationId ? this.clarificationId.value.trim() : "";
      if (!this.session || !this.projectId || !/^[A-Za-z0-9_-]{1,80}$/.test(id)) {
        this.clarificationMessage("인증된 세션과 현재 프로젝트의 질문 ID가 필요합니다."); return null;
      }
      const response = await this.fetch(`/api/commands/company/projects/${this.projectId}/clarifications/${id}/answer-context`,
        {cache:"no-store", credentials:"same-origin"});
      if (!response.ok) {
        this.clarificationMessage("현재 열려 있는 차단 질문이 아니거나 답변 권한이 없습니다."); return null;
      }
      const context = await response.json(); this.clarificationContext = context;
      if (this.clarificationQuestion) this.clarificationQuestion.textContent =
        `질문 ${context.clarification_id} v${context.question_version}: ${context.question}`;
      const allowed = new Set(this.session.scopes || []).has("project.clarification.answer");
      if (this.clarificationSubmit) this.clarificationSubmit.disabled = !allowed;
      this.clarificationMessage(allowed ? "정확한 현재 질문을 확인한 뒤 답변하세요." : "이 세션에는 답변 권한이 없습니다.");
      return context;
    }
    async answerClarification() {
      const context = this.clarificationContext;
      const answer = this.clarificationAnswer ? this.clarificationAnswer.value.trim() : "";
      if (!context || !answer || !this.csrfToken || !this.crypto || !this.crypto.randomUUID) {
        this.clarificationMessage("현재 질문 확인과 답변이 필요합니다."); return null;
      }
      if (this.clarificationSubmit) this.clarificationSubmit.disabled = true;
      const response = await this.fetch(
        `/api/commands/company/projects/${context.project_id}/clarifications/${context.clarification_id}/answer`, {
          method:"POST", credentials:"same-origin",
          headers:{"Content-Type":"application/json", "X-CSRF-Token":this.csrfToken},
          body:JSON.stringify({idempotency_key:`clarify_${this.crypto.randomUUID()}`,
            expected_revision:context.expected_revision, answer})
        });
      const body = await response.json();
      if (!response.ok) {
        this.clarificationContext = null;
        this.clarificationMessage(`답변이 기록되지 않았습니다: ${body.error || "요청 실패"}. 현재 질문을 다시 확인하세요.`);
        return null;
      }
      if (this.clarificationAnswer) this.clarificationAnswer.value = "";
      this.clarificationContext = null;
      this.clarificationMessage(`답변 기록 완료 · Receipt ${body.receipt_id}. Plan 갱신과 독립 Review가 계속 필요합니다.`);
      this.onMutation(); return body;
    }
    workMessage(message) { if (this.workStatus) this.workStatus.textContent = message || ""; }
    expandComposer(expanded) {
      if (this.workComposer) this.workComposer.dataset.expanded = expanded ? "true" : "false";
      if (this.workToggle) this.workToggle.setAttribute("aria-expanded", expanded ? "true" : "false");
      if (expanded && this.workInput) this.workInput.focus();
    }
    renderWork() {
      const scopes = new Set((this.session && this.session.scopes) || []);
      const allowed = Boolean(this.session && this.workContext && this.workContext.allowed &&
        scopes.has("harness.task.create"));
      if (this.workSubmit) this.workSubmit.disabled = !allowed;
      if (!this.session) this.workMessage("업무 요청에는 인증된 운영자 세션이 필요합니다.");
      else if (!scopes.has("harness.task.create")) this.workMessage("현재 세션에는 업무 요청 권한이 없습니다.");
      else if (this.workContext && !this.workContext.allowed) this.workMessage("현재 Goal에는 새 업무를 추가할 수 없습니다.");
      else if (allowed) this.workMessage("요청 원문은 canonical Task에 그대로 보존됩니다.");
      if (this.doc?.getElementById("assurance-workspace")?.lang === "en") {
        if (!this.session) this.workMessage("Sign in through Access and approvals to submit. No execution is started by typing.");
        else if (!allowed) this.workMessage("Request submission is unavailable for the current session or Goal.");
        else this.workMessage("The original request will be preserved as a canonical Task. Criteria approval and verification are separate.");
      }
    }
    async refreshWork() {
      if (!this.session || !this.goalId) { this.workContext = null; this.renderWork(); return null; }
      const response = await this.fetch(`/api/commands/harness/goals/${this.goalId}/work-context`,
        {cache:"no-store", credentials:"same-origin"});
      if (!response.ok) { this.workContext = null; this.renderWork(); return null; }
      this.workContext = await response.json(); this.renderWork(); return this.workContext;
    }
    async submitWork() {
      if (root.__verificationWorkspace) return root.__verificationWorkspace.submitComposer();
      const instruction = this.workInput ? this.workInput.value : "";
      if (!instruction.trim()) { this.workMessage("업무 내용을 입력하세요."); return null; }
      if (!this.workContext || !this.csrfToken || !this.crypto || !this.crypto.randomUUID) {
        this.workMessage("현재 인증과 업무 요청 권한을 확인하세요."); return null;
      }
      const key = `work_${this.crypto.randomUUID()}`;
      const payload = {idempotency_key:key,
        expected_revision:this.workContext.expected_revision, instruction};
      const criteria = this.workCriteria ? this.workCriteria.value.split(/\r?\n/)
        .map(line => line.trim()).filter(Boolean) : [];
      if (criteria.length) payload.acceptance_criteria = criteria;
      this.workMessage("업무 요청 중…"); if (this.workSubmit) this.workSubmit.disabled = true;
      try {
        const response = await this.fetch(`/api/commands/harness/goals/${this.goalId}/work`, {
          method:"POST", credentials:"same-origin",
          headers:{"Content-Type":"application/json", "X-CSRF-Token":this.csrfToken},
          body:JSON.stringify(payload)
        });
        const body = await response.json();
        if (!response.ok) {
          const messages = {AUTHENTICATION_REQUIRED:"운영자 세션이 만료되었습니다.",
            COMMAND_SCOPE_DENIED:"업무 요청 권한 또는 대상 범위가 맞지 않습니다.",
            INVALID_COMMAND:"복잡하거나 모호한 요청에는 완료 기준을 한 줄씩 입력해 주세요.",
            CANONICAL_CONFLICT:"회사 상태가 변경되었습니다. 새 상태를 확인한 뒤 다시 요청하세요.",
            IDEMPOTENCY_CONFLICT:"중복 요청 식별자가 다른 요청에 이미 사용되었습니다."};
          this.workMessage(messages[body.error] || `업무 요청이 거절되었습니다: ${body.error || "알 수 없는 오류"}`);
          await this.refreshWork(); return null;
        }
        if (this.workInput) this.workInput.value = "";
        if (this.workCriteria) this.workCriteria.value = "";
        this.workMessage(`접수 완료 · Task #${body.task_id} 생성 · ${stateLabel(body.canonical_state)}`);
        this.expandComposer(false); await this.refreshWork(); this.onMutation(body); return body;
      } catch (_) {
        this.workMessage("네트워크 결과를 확인할 수 없습니다. 같은 요청을 다시 보내기 전에 회사 상태를 확인하세요.");
        return null;
      } finally { this.renderWork(); }
    }
    gateMessage(message) { if (this.gateStatus) this.gateStatus.textContent = message || ""; }
    renderGate() {
      const pending = (this.gateContext && this.gateContext.pending_items) || [];
      if (this.gateItems) {
        this.gateItems.replaceChildren();
        const values = pending.length ? pending : [{subject:"저장된 승인 대기 항목 없음", reasons:[]}];
        values.forEach(item => {
          const row = this.doc.createElement("p"); row.textContent = item.subject;
          if (item.to_state) row.textContent += ` · ${item.from_state} → ${item.to_state}`;
          if (item.reasons && item.reasons.length) {
            const reason = this.doc.createElement("small"); reason.textContent = item.reasons.join("; ");
            row.appendChild(reason);
          }
          this.gateItems.appendChild(row);
        });
      }
      if (this.gateSelect) {
        const previous = this.gateSelect.value;
        this.gateSelect.replaceChildren();
        if (!pending.length) {
          const option = this.doc.createElement("option");
          option.value = ""; option.textContent = "저장된 승인 대기 항목 없음";
          this.gateSelect.appendChild(option);
        } else {
          pending.forEach(item => {
            const option = this.doc.createElement("option");
            option.value = item.subject;
            option.textContent = `${item.subject} · ${item.from_state} → ${item.to_state}`;
            this.gateSelect.appendChild(option);
          });
          if (pending.some(item => item.subject === previous)) this.gateSelect.value = previous;
        }
        this.gateSelect.disabled = !pending.length;
      }
      const scopes = new Set((this.session && this.session.scopes) || []);
      if (this.approveButton) this.approveButton.disabled = !pending.length || !scopes.has("company.project.approve");
      if (this.rejectButton) this.rejectButton.disabled = !pending.length || !scopes.has("company.project.reject");
    }
    async refreshGate() {
      if (!this.session || !this.projectId) { this.gateContext = null; this.renderGate(); return null; }
      const response = await this.fetch(`/api/commands/company/projects/${this.projectId}/approval-context`,
        {cache:"no-store", credentials:"same-origin"});
      if (!response.ok) { this.gateContext = null; this.renderGate(); return null; }
      this.gateContext = await response.json(); this.renderGate(); return this.gateContext;
    }
    async decide(decision) {
      const pending = (this.gateContext && this.gateContext.pending_items) || [];
      const selected = this.gateSelect && this.gateSelect.value;
      const item = pending.find(candidate => candidate.subject === selected) ||
        (pending.length === 1 ? pending[0] : null);
      if (!item || !this.csrfToken || !this.crypto || !this.crypto.randomUUID) {
        this.gateMessage("A current authenticated pending Gate is required."); return null;
      }
      this.gateMessage(`Submitting ${decision} decision…`);
      const response = await this.fetch(`/api/commands/company/projects/${this.projectId}/approval`, {
        method:"POST", credentials:"same-origin",
        headers:{"Content-Type":"application/json", "X-CSRF-Token":this.csrfToken},
        body:JSON.stringify({idempotency_key:`gate_${this.crypto.randomUUID()}`,
          expected_revision:this.gateContext.expected_revision, subject:item.subject,
          decision, note:this.gateNote ? this.gateNote.value : ""})
      });
      const body = await response.json();
      if (!response.ok) { this.gateMessage(`Decision not applied: ${body.error || "request failed"}`); return null; }
      if (this.gateNote) this.gateNote.value = "";
      this.gateMessage(`${decision} recorded. Receipt ${body.receipt_id}.`);
      await this.refreshGate(); this.onMutation(); return body;
    }
    trustRootMessage(message) { if (this.trustRootStatus) this.trustRootStatus.textContent = message; }
    async tailnetAdoptionSession() {
      const response = await this.fetch("/api/auth/tailnet-adoption", {
        method:"POST", credentials:"same-origin", headers:{"Content-Type":"application/json"}
      });
      if (!response.ok) return false;
      const body = await response.json();
      this.session = body.operator_session;
      this.csrfToken = body.csrf_token;
      this.announce(`${this.session.principal.display_name} · Tailscale 채택 세션`);
      return true;
    }
    async previewTrustRoot() {
      this.trustRootContext = null;
      if (this.trustRootApprove) this.trustRootApprove.disabled = true;
      if (this.trustRootDetails) this.trustRootDetails.replaceChildren();
      const id = this.trustRootInput ? this.trustRootInput.value.trim() : "";
      if (!/^tra_[a-f0-9]{24}$/.test(id)) {
        this.trustRootMessage("정확한 후보 ID가 필요합니다."); return null;
      }
      if (!this.session || !new Set(this.session.scopes || []).has("trust_root.adopt")) {
        if (!await this.tailnetAdoptionSession()) {
          this.trustRootMessage("허용된 Tailscale Founder 접속이 필요합니다."); return null;
        }
      }
      const response = await this.fetch(`/api/commands/trust-root/candidates/${id}/adoption-context`,
        {cache:"no-store", credentials:"same-origin"});
      if (!response.ok) {
        this.trustRootMessage("후보가 오래되었거나 정식 독립 Review가 아직 완료되지 않았습니다.");
        return null;
      }
      const context = await response.json(); this.trustRootContext = context;
      const lines = [
        `Candidate ${context.candidate_id}`,
        `Manifest SHA-256 ${context.manifest_hash}`,
        `Source SHA-256 ${context.source.source_sha256}`,
        `Governed Review PASS · Task ${context.review.task_id} · Reviewer Assignment ${context.review.reviewer_assignment_id}`,
        `Task #187 repair: ${context.security_repair.repair}`,
        `Task #191 repair: ${context.security_repair.second_repair}`,
        `Task #192 repair: ${context.security_repair.third_repair}`,
        `Focused Evidence ${context.focused_test_evidence.evidence_id} · ${context.focused_test_evidence.pass_count} tests`,
        `Worker Isolation ${context.worker_isolation}`,
        ...context.targets.map(item => `${item.path}: ${item.current_sha256} · ${item.decision} · ${item.accepted_tradeoff}`)
      ];
      if (this.trustRootDetails) lines.forEach(line => {
        const p = this.doc.createElement("p"); p.textContent = line;
        this.trustRootDetails.appendChild(p);
      });
      const allowed = new Set(this.session.scopes || []).has("trust_root.adopt");
      if (this.trustRootApprove) this.trustRootApprove.disabled = !allowed;
      this.trustRootMessage(allowed ? "정확한 후보를 확인한 뒤 승인하세요." : "이 세션에는 채택 승인 범위가 없습니다.");
      return context;
    }
    async approveTrustRoot() {
      const context = this.trustRootContext;
      if (!context || !this.csrfToken || !this.crypto || !this.crypto.randomUUID) return null;
      if (this.trustRootApprove) this.trustRootApprove.disabled = true;
      const response = await this.fetch(
        `/api/commands/trust-root/candidates/${context.candidate_id}/adopt`, {
          method:"POST", credentials:"same-origin",
          headers:{"Content-Type":"application/json", "X-CSRF-Token":this.csrfToken},
          body:JSON.stringify({idempotency_key:`trust_${this.crypto.randomUUID()}`,
            expected_revision:context.manifest_hash})
        });
      const body = await response.json();
      if (!response.ok) {
        this.trustRootMessage(`승인되지 않았습니다: ${body.error || "request failed"}`);
        return null;
      }
      this.trustRootMessage(`정확한 후보 승인 완료 · Receipt ${body.receipt_id}. 기준선은 별도 검증 후 갱신됩니다.`);
      this.onMutation(); return body;
    }
  }

  function assuranceModel(detail) {
    if (!detail || detail.schema_version !== 1 || !detail.task ||
        !Number.isSafeInteger(detail.task.task_id) || detail.task.task_id < 1) {
      throw new Error("Unsupported task record.");
    }
    const rows = value => Array.isArray(value) ? value : [];
    const task = detail.task;
    return {id: task.task_id, state: String(task.canonical_state || "UNKNOWN"),
      request: String(task.original_request || "No original request recorded."),
      blockedReason: task.blocked_reason ? String(task.blocked_reason) : "",
      criteria: rows(task.acceptance_criteria), runs: rows(detail.runs),
      findings: rows(detail.findings), evidence: rows(detail.evidence_refs),
      timeline: rows(detail.timeline), result: detail.result || {},
      verification: "UNKNOWN",
      verificationReason: "These are recorded checks, not a fresh evaluation of the current source. Task completion alone does not mean VERIFIED."};
  }

  // Presentation labels only. Canonical requests, criteria and evidence are
  // never translated or rewritten. Language preference is not approval state.
  const WORKSPACE_LABELS = {
    en: {workspace:"WORKSPACE", workHistory:"Your work, in context", newRequest:"+ New request",
      settings:"Access and approvals", scopeNote:"Only records in this server's configured scope.",
      intro:"From a clear request to evidence you can trust.", conversation:"REQUEST AND ACTIVITY",
      headline:"What would you like to get done?", honestContext:"Your original request, followed by actual system records. Not a simulated AI conversation.",
      inspector:"WORK INSPECTOR", criteriaEvidence:"Criteria and evidence",
      composerTitle:"Describe the outcome you need", composerNote:"Creates a canonical Task through the existing authenticated command. It is not criteria approval or immediate verification.",
      requestLabel:"Request", criteriaLabel:"Proposed completion criteria (one per line)",
      submit:"Submit request", cancel:"Close", requestPlaceholder:"What should change, and how will you know it is done?",
      approvalPanel:"Requirements and approval",completionCriteria:"Completion criteria",saveVersion:"Save a new version",
      executionCap:"Maximum for this execution (USD)",projectCap:"Project spending ceiling (USD)",approveBudget:"Approve criteria and budget",runVerification:"Run verification",cancelExecution:"Cancel test execution",refreshExecution:"Refresh execution status",executionProfile:"Approved execution profile",
      testStage:"Tests",reviewStage:"Independent Review",completionStage:"Final completion",reviewPrerequisites:"Why Review cannot run",toolConnections:"AI tool connections"},
    ko: {workspace:"작업 공간", workHistory:"맥락이 이어지는 작업", newRequest:"+ 새 요청",
      settings:"접근 권한 및 승인", scopeNote:"서버에 설정된 범위의 기록만 표시합니다.",
      intro:"명확한 요청에서 신뢰할 수 있는 근거까지.", conversation:"요청 및 활동",
      headline:"어떤 일을 진행할까요?", honestContext:"원본 요청과 실제 시스템 기록입니다. AI 대화를 흉내 내지 않습니다.",
      inspector:"작업 상세", criteriaEvidence:"완료 기준과 검증 근거",
      composerTitle:"원하는 결과를 설명하세요", composerNote:"기존 인증 명령으로 정식 Task를 접수합니다. 기준 승인이나 즉시 검증을 의미하지 않습니다.",
      requestLabel:"요청", criteriaLabel:"제안할 완료 기준 (한 줄에 하나)",
      submit:"요청 접수", cancel:"닫기", requestPlaceholder:"무엇을 바꾸고, 어떤 결과로 완료를 확인할까요?",
      approvalPanel:"기준 및 승인",completionCriteria:"완료 기준",saveVersion:"새 버전 저장",
      executionCap:"이번 실행의 최대 비용 (USD)",projectCap:"프로젝트 지출 상한 (USD)",approveBudget:"기준과 예산 승인",runVerification:"검증 실행",cancelExecution:"테스트 실행 취소",refreshExecution:"실행 상태 새로고침",executionProfile:"승인된 실행 프로필",
      testStage:"테스트",reviewStage:"독립 Review",completionStage:"최종 완료",reviewPrerequisites:"Review 차단 사유와 필요한 조치",toolConnections:"AI 도구 연결"}
  };

  function usdMicros(value) {
    if (!/^\d{1,7}(?:\.\d{1,6})?$/.test(String(value))) throw new Error("Use a non-negative USD amount with at most six decimals.");
    const [whole,fraction=""]=String(value).split(".");
    const amount=Number(BigInt(whole)*1000000n+BigInt(fraction.padEnd(6,"0")));
    if(amount>1e12) throw new Error("Amount exceeds the supported limit.");
    return amount;
  }

  // Presentation of the server's current decisions, never a second Gate.
  function verificationPresentation(value, language="en") {
    const ko=language==="ko", assurance=value.assurance;
    const historical=value.status==="STALE";
    const stage=(name)=>historical ? "STALE" : assurance?.[name]?.status || "UNKNOWN";
    const test=stage("test"), review=stage("review");
    const completion=value.status==="VERIFIED" && stage("completion")==="PASS" ? "PASS" : historical ? "STALE" : "BLOCKED";
    const labels=ko ? {PASS:"통과",FAIL:"실패",NOT_RUN:"미실행",INELIGIBLE:"근거 부적격",UNKNOWN:"확인 불가",STALE:"이전 버전",BLOCKED:"미완료"} :
      {PASS:"Passed",FAIL:"Failed",NOT_RUN:"Not run",INELIGIBLE:"Ineligible evidence",UNKNOWN:"Unknown",STALE:"Historical",BLOCKED:"Not complete"};
    const text=status=>labels[status] || labels.UNKNOWN;
    const reviewBlocked=review==="NOT_RUN" && (assurance?.review?.blockers?.length || 0)>0;
    let next=historical ? (ko ? "현재 Commit과 기준으로 새 버전을 저장하고 승인한 뒤 재검증하세요." : "Save a new version for the current Commit and criteria, approve it, then request revalidation.") :
      completion==="PASS" ? (ko ? "현재 서버 Gate와 필수 완료 검사를 통과했습니다. 근거를 확인할 수 있습니다." : "The current server Gate and required completion checks passed. Inspect the evidence below.") :
      value.status==="NOT_APPROVED" ? (ko ? "이 정확한 버전을 먼저 승인하세요. 승인만으로 테스트가 시작되지 않습니다." : "Review and approve this exact version first. Approval does not start a test.") :
      value.status==="FAILED" || test==="FAIL" || review==="FAIL" ? (ko ? "검증이 실패했습니다. 근거를 확인하고 수정 후 새 버전으로 재검증하세요." : "Verification failed. Inspect the evidence, correct the issue, then approve a new version for revalidation.") :
      test==="PASS" && review!=="PASS" ? (ko ? "테스트는 통과했습니다. 독립 Review는 아직 완료되지 않았습니다. 정식 AI 도구 연결, 해당 사용량·비용 계약과 독립 실행 근거가 필요합니다." : "Tests passed. Independent Review is not complete: an authorized AI-tool connection, its usage/cost contract and governed execution provenance are still required.") :
      test==="INELIGIBLE" ? (ko ? "현재 테스트 근거의 무결성 또는 실행 연결을 확인할 수 없습니다. 완료로 인정하지 않습니다." : "Current test evidence or execution provenance cannot be verified. Completion remains blocked.") :
      value.execution_available ? (ko ? "승인된 격리 테스트를 실행할 수 있습니다. 유료 AI는 호출하지 않습니다." : "Run the approved isolated tests. No paid AI will be invoked.") :
      value.execution_state==="READY" ? (ko ? "실행 대기 중입니다. 상태를 새로고침하거나 실행 전에 취소할 수 있습니다." : "Queued for the Dispatcher. Refresh to check progress or cancel before execution.") :
      value.execution_blocker || value.reason || (ko ? "서버의 실행 상태를 확인하세요." : "Check the server execution status.");
    if(test==="PASS" && review==="PASS" && completion!=="PASS") next=ko ? "테스트와 Review는 통과했지만 필수 완료 검사 또는 비용 정산이 남아 있습니다." : "Tests and Review passed; required completion checks or cost settlement remain outstanding.";
    const reserved=value.budget_reservation;
    const charge=assurance?.budget?.settled!==false && reserved?.status==="SETTLED" && Number.isSafeInteger(reserved.actual_micros) && reserved.actual_micros>=0 ? `$${(reserved.actual_micros/1000000).toFixed(6)}` : null;
    const cost=ko ? `AI 사용료: ${charge || (reserved ? "미확정 · 예약 유지" : "아직 기록 없음")}. 서버·컴퓨팅 비용: 미측정. 전체 비용: 알 수 없음.` :
      `AI usage charge: ${charge || (reserved ? "UNKNOWN / reservation retained" : "not recorded yet")}. Hosting / compute: unmeasured. Total cost: unknown.`;
    return {test:text(test),review:reviewBlocked ? (ko ? "차단 · 미실행" : "Blocked · not run") : text(review),completion:text(completion),
      testState:test,reviewState:reviewBlocked ? "BLOCKED" : review,completionState:completion,next,cost,
      progress:historical ? (ko ? "이전 버전의 결과" : "HISTORICAL RESULTS") : value.execution_state || "UNKNOWN"};
  }

  // Explain only prerequisites actually returned by the server. These labels
  // cannot grant consent, quote a cost or authorize a Review invocation.
  function reviewPrerequisites(value, language="en") {
    if(value.status==="STALE" || value.assurance?.freshness!=="CURRENT")return [];
    const ko=language==="ko";
    const copy={
      BOUNDED_PROVIDER_CONTRACT_REQUIRED:ko ? ["AI 도구 연결 및 사용량·비용 계약 필요","고객 구독은 공식 자격·사용량 승인이, API는 강제 비용 상한·정산 승인이 필요합니다. 테스트 예산을 다시 승인해도 해결되지 않습니다. 플랫폼 API 결제로 자동 전환하지 않습니다."] :
        ["AI-tool connection and usage/cost contract needed","Customer subscriptions need verified official entitlement and usage consent; APIs need bounded cost and settlement consent. Reapproving the test budget cannot fix this. No automatic platform-funded API fallback."],
      GOVERNED_EXECUTION_CHAIN_REQUIRED:ko ? ["정식 독립 Review 실행 연결 필요","실제 독립 생산자·검토자 실행 근거가 필요합니다. 테스트 성공이나 승인 버튼으로 대체할 수 없습니다."] :
        ["Governed independent Review execution needed","Actual independent producer and reviewer execution evidence is required. Test success or an approval button cannot replace it."]
    };
    const blockers=value.assurance?.review?.blockers;
    if(!Array.isArray(blockers))return [];
    return blockers.slice(0,20).filter(b=>b && typeof b.code==="string").map(b=>{
      const [title,action]=copy[b.code] || (ko ? ["미해결 Review 선행 조건","아래 서버 사유를 운영자에게 전달하세요. 완료 여부는 현재 서버 Gate만 결정합니다."] :
        ["Unresolved Review prerequisite","Share the server reason below with your operator. Only the current server Gate decides completion."]);
      return {title,action,detail:typeof b.detail==="string" ? b.detail.slice(0,2000) : ""};
    });
  }

  function connectionPresentation(catalog, language="en") {
    if(!catalog || catalog.scope!=="CUSTOMER_PROJECT" || !Array.isArray(catalog.options))return null;
    const ko=language==="ko";
    const names={codex:"Codex",claude:"Claude Code"};
    const kinds=ko ? {CUSTOMER_SUBSCRIPTION:"고객 소유 구독",CUSTOMER_API:"고객 소유 API · 사용량 과금"} :
      {CUSTOMER_SUBSCRIPTION:"Customer subscription",CUSTOMER_API:"Customer API · metered usage"};
    const reasons=ko ? {
      COMMERCIAL_CLIENT_APPROVAL_NOT_VERIFIED:"상용 파트너 자격과 등록된 클라이언트가 확인되지 않았습니다. 연결 차단 상태입니다.",
      CUSTOMER_NATIVE_RUNTIME_AND_TERMS_NOT_VERIFIED:"원본 클라이언트의 고객 직접 인증·전용 실행 환경·이용 조건이 미검증입니다. 자체 앱의 Claude.ai 로그인은 제공하지 않습니다.",
      CUSTOMER_CREDENTIAL_BINDING_AND_BOUNDED_COST_CONTRACT_REQUIRED:"고객 자격과 API 비용 계약이 미연결입니다. 추가 사용료는 고객의 Provider 계정에 청구되며 별도 승인이 필요합니다."
    } : {
      COMMERCIAL_CLIENT_APPROVAL_NOT_VERIFIED:"Commercial partner eligibility and a registered client are not verified. Connection is blocked.",
      CUSTOMER_NATIVE_RUNTIME_AND_TERMS_NOT_VERIFIED:"Direct customer sign-in in the original client, a dedicated runtime and terms are unverified. No in-app Claude.ai login is provided.",
      CUSTOMER_CREDENTIAL_BINDING_AND_BOUNDED_COST_CONTRACT_REQUIRED:"Customer credentials and the bounded API cost contract are not connected. Usage is billed to the customer's Provider account and needs separate consent."
    };
    return {
      fee:ko ? "월 19,900원은 AI Supervisor 관리 서비스 구독료 가설입니다. 무제한 AI 모델 사용료를 포함하지 않습니다." :
        "KRW 19,900/month is a proposed AI Supervisor management fee, not unlimited model usage.",
      policy:ko ? "고객의 도구와 계정을 사용합니다. 구독 연결과 선택적 API 과금을 구분하며 플랫폼 결제를 기본으로 요구하지 않습니다. 연결 안내는 인증이나 실행 승인이 아닙니다." :
        "Use your tools and accounts. Subscription connections and optional metered APIs are separate; platform-funded API billing is not the default. Connection guidance is not authentication or execution approval.",
      deterministic:ko ? "현재 결정적 테스트 경로: AI 호출 없음. Provider 증분 사용료 0이며 서버 실행 비용은 미측정입니다." :
        "Current deterministic test path: no AI calls. Incremental Provider usage charge is zero; hosting / compute is unmeasured.",
      options:catalog.options.slice(0,10).filter(o=>names[o?.provider] && kinds[o.execution_cost_type]).map(o=>({
        title:`${names[o.provider]} · ${kinds[o.execution_cost_type]}`,
        state:ko ? "연결 차단 · 미인증" : "Blocked · not connected",
        reason:reasons[o.blocker] || (ko ? "연결 자격 및 계약을 확인할 수 없습니다." : "Connection eligibility and contract are unverified.")
      }))
    };
  }

  function snapshotChanges(previous, current) {
    if(!previous)return {added:current.length,changed:0,deleted:0};
    const old=new Map(previous.map(n=>[n.path,n.content_hash])),next=new Map(current.map(n=>[n.path,n.content_hash]));
    return {added:current.filter(n=>!old.has(n.path)).length,
      changed:current.filter(n=>old.has(n.path)&&old.get(n.path)!==n.content_hash).length,
      deleted:previous.filter(n=>!next.has(n.path)).length};
  }

  class BrainWorkspace {
    constructor({document,fetch,window}) {
      Object.assign(this,{doc:document,fetch,win:window,project:null,data:null,serverData:null,previewFiles:null,selection:new Set(),busy:false,sequence:0,language:"en",tab:"list",camera:[0,0,900,600]});
      this.n=id=>document.getElementById(`brain-${id}`);
      const logo=document.getElementById("assurance-logo").cloneNode(false);
      logo.id="brain-logo";logo.width=64;logo.height=64;document.querySelector(".brain-heading > div").prepend(logo);
      this.n("open").addEventListener("click",()=>this.enter());
      this.n("refresh").addEventListener("click",()=>this.load());
      this.n("project").addEventListener("change",()=>{this.project=Number(this.n("project").value)||null;this.clear();this.load();});
      this.n("account").addEventListener("click",()=>window.__shellNavigation?.activate("system"));
      this.n("language").addEventListener("change",()=>{this.language=this.n("language").value;this.translate();this.render();});
      for(const id of ["search","filter","edge-filter"])this.n(id).addEventListener("input",()=>this.render());
      for(const name of ["list","graph","evolution"])this.n(`${name}-tab`).addEventListener("click",()=>{this.tab=name;this.render();});
      this.n("folder").addEventListener("change",()=>this.preview());
      this.n("import-consent").addEventListener("change",()=>this.importAvailability());
      this.n("import").addEventListener("click",()=>this.manage("import"));
      this.contextTaskId=null;this.contextData=null;this.referenceSelection=new Set();this.contextSequence=0;
      this.n("context-task").addEventListener("change",()=>{this.contextTaskId=Number(this.n("context-task").value);this.loadTaskContext();});
      for(const id of ["context-consent","context-canonical"])this.n(id).addEventListener("change",()=>this.contextAvailability());
      this.n("context-prepare").addEventListener("click",()=>this.prepareTaskContext());
      this.n("context-open-task").addEventListener("click",()=>this.openContextTask(this.contextTaskId));
      this.runnerData=null;this.pairingCode=null;this.runnerReadUnknown=false;
      this.runnerTimer=window.setInterval(()=>{
        if(this.project&&!this.n("workspace").hidden&&!this.busy&&!this.n("runner-status").contains(document.activeElement))this.loadRunners(this.sequence);
      },5000);
      this.n("managed-disconnect").addEventListener("click",()=>this.manage("disconnect"));
      this.n("managed-reconnect").addEventListener("click",()=>this.manage("reconnect"));
      this.accessTimer=window.setInterval(()=>this.checkAccess(),15000);
      document.addEventListener("visibilitychange",()=>{if(document.hidden)this.clear();else if(this.project&&!this.n("workspace").hidden)this.load();});
      this.n("disconnect").addEventListener("click",()=>{this.clear();this.message(this.t("Snapshot cleared. No source files were changed.","미리보기를 해제했습니다. 원본 파일은 변경하지 않았습니다."));this.load();});
      this.n("zoom-in").addEventListener("click",()=>this.zoom(.8));
      this.n("zoom-out").addEventListener("click",()=>this.zoom(1.25));
      this.n("reset").addEventListener("click",()=>{this.camera=[...(this.baseCamera||[0,0,900,600])];this.cameraView();});
      window.addEventListener("resize",()=>{if(this.tab==="graph"&&!this.n("workspace").hidden)this.graph();});
      const svg=this.n("graph");let drag=null;
      svg.addEventListener("pointerdown",e=>{if(e.target===svg){drag=[e.clientX,e.clientY,...this.camera];svg.setPointerCapture(e.pointerId);}});
      svg.addEventListener("pointermove",e=>{if(drag){const rect=svg.getBoundingClientRect();this.camera=[drag[2]-(e.clientX-drag[0])*drag[4]/rect.width,drag[3]-(e.clientY-drag[1])*drag[5]/rect.height,drag[4],drag[5]];this.cameraView();}});
      svg.addEventListener("pointerup",()=>drag=null);svg.addEventListener("pointercancel",()=>drag=null);
      this.translate();
    }
    t(en,ko){return this.language==="ko"?ko:en;}
    message(value){this.n("status").textContent=value;}
    translate(){
      this.n("workspace").lang=this.language;
      const labels={subtitle:["Explore your sources. Keep knowledge separate from proof.","나의 지식을 연결하고 탐색하세요. 지식과 검증 근거는 구분합니다."],
       "project-label":["Project","프로젝트"],refresh:["Refresh knowledge","지식 새로고침"],account:["Account access","계정 인증"],
       "notes-label":["Knowledge & sources","지식 및 원본"],"links-label":["Recorded relationships","기록된 관계"],"growth-label":["Verified improvement","검증된 개선"],
       "connection-title":["Read a local Markdown folder","로컬 Markdown 폴더 읽기"],
       privacy:["Read-only snapshot, not continuous sync. Selected text is processed by this server only after consent. No AI calls. Hidden/config files and detected secrets are excluded; review sensitive files before choosing.","지속 동기화가 아닌 읽기 전용 미리보기입니다. 동의한 파일의 텍스트만 이 서버에서 일시 처리하며 AI를 호출하지 않습니다. 숨김·설정 파일과 탐지한 비밀정보를 제외합니다. 선택 전 민감한 자료를 확인하세요."],
       "consent-label":["Allow transient processing of the selected Markdown files. Nothing is saved or promoted.","선택한 Markdown 파일의 일시 처리에 동의합니다. 저장·승격하지 않습니다."],
       "folder-label":["Choose a folder","폴더 선택"],"folder-limit":["Up to 20 Markdown files / 10 KB text per preview. Reselect to compare changes. Persistent Local Runner is not available.","미리보기당 Markdown 20개·텍스트 10KB까지 지원합니다. 다시 선택하면 변경을 비교합니다. 지속 Local Runner는 미구현입니다."],
       disconnect:["Clear snapshot","미리보기 해제"],"search-label":["Search knowledge","지식 검색"],"filter-label":["Type","유형"],"edge-filter-label":["Relationship","관계"],
       "list-tab":["Explorer","탐색"],"graph-tab":["Graph","그래프"],"evolution-tab":["Evolution","개선 이력"],reset:["Reset view","보기 초기화"],"issues-title":["Source issues","원본 오류"],
       "drag-hint":["Drag to pan · select a node","드래그로 이동 · 노드 선택"],"graph-legend":["Links reflect recorded relationships, not validation or causality.","선은 기록된 관계이며 검증 또는 인과관계를 의미하지 않습니다."]};
      Object.assign(labels,{
        "task-context-title":["Knowledge for a Task","Task에 연결할 지식"],"context-task-label":["Task","Task"],"context-open-task":["Open Task & verification","Task·검증 결과 열기"],
        "task-context-policy":["Prepare bounded reference excerpts for one approved Task. Raw references need explicit selection; preparation does not run an Agent or grant execution permission.","승인된 Task 하나의 참고자료를 구성합니다. Raw는 직접 선택해야 하며 Context 구성으로 Agent를 실행하거나 실행 권한을 부여하지 않습니다."],
        "context-canonical-label":["Also search permitted current Canonical knowledge. Never auto-select Raw or Superseded notes.","허용된 현재 Canonical 지식도 검색합니다. Raw·Superseded 지식은 자동 선택하지 않습니다."],
        "context-consent-label":["Allow selected excerpts (up to 2,000 characters each / 6 KB total) as untrusted references for this exact Task contract. This does not approve AI execution or change requirements.","선택한 발췌문(각 2,000자·합계 6KB까지)을 이 정확한 Task 계약의 신뢰하지 않는 참고자료로 허용합니다. AI 실행 승인이나 요구사항 변경이 아닙니다."],
        "context-prepare":["Prepare Task context","Task Context 구성"],
        "storage-kicker":["YOUR PROJECT LIBRARY","나의 프로젝트 라이브러리"],"managed-title":["Managed Knowledge","관리형 지식"],
        "managed-disconnect":["Disconnect managed access","관리형 접근 해제"],"managed-reconnect":["Reconnect retained library","보관한 라이브러리 재연결"],
        "source-boundary":["Linked Source: read-only connection. Preview: temporary text only. Managed Knowledge: explicitly approved server copy, not verified knowledge.","연결된 Source: 읽기 전용 연결. Preview: 일시적인 텍스트. 관리형 지식: 명시적으로 승인한 서버 사본이며 검증된 지식이 아닙니다."],
        "import-kicker":["PREVIEW → MANAGED COPY","미리보기 → 관리형 사본"],"import-title":["Choose what to keep","보관할 파일 선택"],
        retention:["Only checked files will be stored as plaintext copies on this service, in a private owner-and-Project folder. Archive marks a copy inactive; history stays readable while connected. Disconnect revokes further access but does not erase data. Permanent erasure is not available yet. Local changes and deletions never overwrite or delete these copies automatically. Do not import secrets or sensitive personal data.","체크한 파일만 이 서비스의 소유자·Project별 비공개 폴더에 평문 사본으로 저장합니다. 보관 처리(Archive)는 비활성 표시이며 연결 중에는 이력을 읽을 수 있습니다. 연결 해제는 이후 접근을 차단하지만 삭제하지 않습니다. 영구 삭제는 아직 지원하지 않습니다. 로컬 변경·삭제로 서버 사본이 자동 변경·삭제되지 않습니다. 비밀정보·민감한 개인정보는 가져오지 마세요."],
        "import-consent-label":["I approve storing these selected raw copies and retaining their version history. This is not validation, promotion or permission to send them to an Agent.","선택한 원문 사본의 저장 및 버전 이력 보관에 동의합니다. 검증·승격이나 Agent 전달에 대한 동의가 아닙니다."],
        import:["Import selected files","선택 파일 가져오기"]});
      for(const [id,pair] of Object.entries(labels))this.n(id).textContent=pair[this.language==="ko"?1:0];
      this.n("search").placeholder=this.t("Search notes, lessons, and sources","노트·경험·원본 검색");
    }
    clear(){this.runnerData=null;this.pairingCode=null;this.sequence++;this.contextSequence++;this.contextData=null;this.contextTaskId=null;this.referenceSelection.clear();this.data=null;this.serverData=null;this.previewFiles=null;this.selection.clear();this.snapshot=null;this.graphColumns=null;this.n("import-consent").checked=false;this.n("folder").value="";this.n("consent").checked=false;this.n("search").value="";this.n("detail").replaceChildren();this.render();}
    async json(path,options={}){
      const response=await this.fetch(path,{credentials:"same-origin",cache:"no-store",...options});
      if(!response.ok){if(response.status===401||response.status===403)this.clear();throw new Error(response.status===401||response.status===403?this.t("Project access is required. Sign in again.","프로젝트 접근 권한이 필요합니다. 다시 인증하세요."):this.t("Knowledge changed or is unavailable. Refresh and review before approving again. No local source was changed.","지식이 변경되었거나 접근할 수 없습니다. 새로고침 후 다시 확인·승인하세요. 로컬 원본은 변경하지 않았습니다."));}
      return response.json();
    }
    async enter(){
      const seq=++this.sequence;this.message(this.t("Loading your projects…","프로젝트를 불러오는 중…"));
      try{
        const list=await this.json("/api/verification");if(seq!==this.sequence)return;
        this.n("project").replaceChildren();
        for(const p of list.projects){const o=this.doc.createElement("option");o.value=p.id;o.textContent=p.name;this.n("project").append(o);}
        const project=list.projects.find(p=>p.id===this.project)||list.projects[0];
        if(!project){this.project=null;this.clear();this.message(this.t("No authorized projects yet.","접근 가능한 프로젝트가 없습니다."));return;}
        if(project.id!==this.project){this.clear();this.project=project.id;}
        this.n("project").value=String(this.project);await this.load();
      }catch(e){if(seq===this.sequence){this.clear();this.message(e.message);}}
    }
    async load(){
      if(!this.project){this.message(this.t("Choose an authorized Project first.","먼저 권한이 있는 프로젝트를 선택하세요."));return;}
      this.pairingCode=null;this.runnerData=null;
      const seq=++this.sequence;this.contextSequence++;this.contextData=null;this.referenceSelection.clear();this.data=null;this.serverData=null;this.previewFiles=null;this.selection.clear();this.n("import-consent").checked=false;this.snapshot=null;this.n("folder").value="";this.n("detail").replaceChildren();this.render();
      this.message(this.t("Reading your Knowledge Gateway…","Knowledge Gateway를 읽는 중…"));
      try{
        const data=await this.json(`/api/verification/projects/${this.project}/knowledge`);
        if(seq!==this.sequence)return;this.data=data;this.serverData=data;this.render();await this.loadRunners(seq);
        const picker=this.n("context-task");picker.replaceChildren();
        for(const task of data.tasks||[]){const o=this.doc.createElement("option");o.value=task.id;o.textContent=`#${task.id} · ${task.objective}`;picker.append(o);}
        this.contextTaskId=(data.tasks||[]).some(t=>t.id===this.contextTaskId)?this.contextTaskId:data.tasks?.[0]?.id||null;
        picker.value=this.contextTaskId||"";
        if(data.managed?.write_authorized&&data.managed?.active&&this.contextTaskId)await this.loadTaskContext();
        this.message(data.managed?.initialized?this.t(`Managed library · ${data.managed.entry_count} retained items. ${data.errors.length} source issues. Raw copies are not validated.`,`관리형 라이브러리 · 보관 항목 ${data.managed.entry_count}개. 원본 오류 ${data.errors.length}개. 원문 사본은 미검증입니다.`):data.store_status==="NOT_CONNECTED"?this.t("No Project knowledge store connected. You can preview a local folder without Obsidian or an AI subscription.","연결된 프로젝트 지식 저장소가 없습니다. Obsidian·AI 구독 없이 로컬 폴더를 미리 볼 수 있습니다."):this.t(`Store: ${data.store_status}. ${data.errors.length} source issues. Agent improvement is not measured.`,`저장소: ${data.store_status}. 원본 오류 ${data.errors.length}개. Agent 개선은 미측정입니다.`));
      }catch(e){if(seq===this.sequence){this.clear();this.message(e.message);}}
    }
    async preview(){
      if(!this.project||!this.n("consent").checked){this.n("folder").value="";this.message(this.t("Choose a Project and consent before reading local files.","로컬 파일을 읽기 전 프로젝트와 처리 동의를 확인하세요."));return;}
      const seq=++this.sequence,previous=this.snapshot;
      this.data=null;this.previewFiles=null;this.selection.clear();this.n("import-consent").checked=false;this.n("detail").replaceChildren();this.render();
      try{
        const server=await this.json(`/api/verification/projects/${this.project}/knowledge`);if(seq!==this.sequence)return;this.serverData=server;
        const files=[];let total=0,excluded=0;
        for(const f of this.n("folder").files){
          const path=f.webkitRelativePath.split("/").slice(1).join("/")||f.name;
          if(!/\.(?:md|markdown)$/i.test(path)||path.split("/").some(p=>p.startsWith(".")||["node_modules","credentials","secrets","private","config"].includes(p.toLowerCase())||p.includes(".sync-conflict-"))){excluded++;continue;}
          if(files.length>=20||f.size>10000||(total+=f.size)>10000)throw new Error(this.t("Preview limit: 20 Markdown files / 10 KB. Select a smaller folder.","미리보기 한도는 Markdown 20개·10KB입니다. 더 작은 폴더를 선택하세요."));
          files.push({path,content:await f.text()});if(seq!==this.sequence)return;
        }
        const payload=JSON.stringify({files,consent:true});
        if(new TextEncoder().encode(payload).length>15000)throw new Error(this.t("Encoded snapshot exceeds the request limit. Choose a smaller folder.","인코딩된 자료가 요청 한도를 넘습니다. 더 작은 폴더를 선택하세요."));
        const data=await this.json(`/api/verification/projects/${this.project}/knowledge/preview`,{method:"POST",headers:{"Content-Type":"application/json","X-CSRF-Token":this.win.__operatorAuth?.csrfToken||""},body:payload});
        if(seq!==this.sequence)return;
        const changes=snapshotChanges(previous,data.notes);this.snapshot=data.notes;this.data=data;this.previewFiles=files;this.n("connection").open=false;this.render();
        this.message(this.t(`Preview only · ${changes.added} added / ${changes.changed} changed / ${changes.deleted} removed · ${data.errors.length+excluded} excluded. Not saved, validated, or sent to an Agent.`,`미리보기만 제공 · 추가 ${changes.added} / 변경 ${changes.changed} / 삭제 ${changes.deleted} · 제외 ${data.errors.length+excluded}. 저장·검증·Agent 전달 안 함.`));
      }catch(e){if(seq===this.sequence){this.data=null;this.render();this.message(e.message);}}
    }
    text(tag,value,parent,cls){const n=this.doc.createElement(tag);n.textContent=value;if(cls)n.className=cls;parent.append(n);return n;}
    async checkAccess(){
      if(!this.project||!this.data||this.busy)return;
      const seq=this.sequence;
      try{const next=await this.json(`/api/verification/projects/${this.project}/knowledge/managed-context`);
        if(seq!==this.sequence)return;
        if(this.serverData?.managed?.revision!==next.revision||this.serverData?.managed?.enabled!==next.enabled||this.serverData?.managed?.write_authorized!==next.write_authorized){this.clear();this.message(this.t("Library access or version changed. Refresh before continuing.","라이브러리 권한 또는 버전이 변경됐습니다. 새로고침 후 진행하세요."));}
      }catch(e){this.clear();this.message(e.message);}
    }
    renderManaged(){
      const managed=this.serverData?.managed,enabled=managed?.enabled,canWrite=managed?.write_authorized;
      this.n("managed-status").textContent=!managed?this.t("Select a Project to check storage access.","프로젝트를 선택하면 저장 권한을 확인합니다."):!enabled?this.t("Managed import is not enabled for this Project. Preview remains available; nothing is saved.","이 프로젝트의 관리형 가져오기가 활성화되지 않았습니다. 미리보기는 가능하며 저장하지 않습니다."):!managed.active?this.t("Disconnected · retained copies are inaccessible until you explicitly reconnect.","연결 해제됨 · 명시적으로 재연결하기 전에는 보관한 사본을 읽을 수 없습니다."):this.t(`${managed.entry_count} retained items · Raw, unvalidated · ${canWrite?"Import permission active":"Read-only access"}`,`보관 항목 ${managed.entry_count}개 · 미검증 원문 · ${canWrite?"가져오기 권한 있음":"읽기 전용 권한"}`);
      this.n("managed-disconnect").hidden=!(canWrite&&managed.initialized&&managed.active);
      this.n("managed-reconnect").hidden=!(canWrite&&managed.initialized&&!managed.active);
      this.n("managed-disconnect").disabled=this.busy;this.n("managed-reconnect").disabled=this.busy;
      this.n("import-panel").hidden=!this.previewFiles;
      const list=this.n("import-files");list.replaceChildren();
      const retained=this.serverData?.managed?.notes||[];
      for(const note of this.previewFiles?this.data?.notes||[]:[]){
        const base=retained.find(n=>n.path===note.path),same=base?.content_hash===note.content_hash&&base?.status!=="archived";
        const row=this.text("label","",list,"brain-import-file"),input=this.doc.createElement("input");input.type="checkbox";input.value=note.path;input.checked=this.selection.has(note.path);input.disabled=!canWrite||!managed.active||this.busy;
        input.addEventListener("change",()=>{if(input.checked)this.selection.add(note.path);else this.selection.delete(note.path);this.importAvailability();});row.append(input);
        this.text("span",`${note.path} · ${base?this.t(same?"unchanged":"new revision",same?"변경 없음":"새 버전"):this.t("new raw copy","새 원문 사본")}`,row);
      }
      const missing=retained.filter(n=>!this.previewFiles?.some(f=>f.path===n.path)).length;
      this.n("import-diff").textContent=this.t(`Nothing is selected by default. ${missing} retained items absent from this snapshot will be kept. Storage policy: managed-raw-copy-v1.`,`기본 선택 항목은 없습니다. 이번 미리보기에 없는 보관 항목 ${missing}개도 그대로 유지합니다. 저장 정책: managed-raw-copy-v1.`);
      this.importAvailability();
    }
    importAvailability(){
      const managed=this.serverData?.managed;
      this.n("import").disabled=this.busy||!managed?.write_authorized||!managed.active||!this.selection.size||!this.n("import-consent").checked;
      this.n("import-summary").textContent=this.busy?this.t("Saving approved copies…","승인한 사본 저장 중…"):this.t(`${this.selection.size} files selected · No AI calls`,`${this.selection.size}개 파일 선택 · AI 호출 없음`);
    }
    async manage(action,extra={}){
      const managed=this.serverData?.managed;if(this.busy||!managed?.write_authorized)return;
      if(action==="import"&&this.n("import").disabled)return;
      if(action!=="import"&&!this.win.confirm(this.t(`${action}: history is retained, local files are never changed. Continue?`,`${action}: 이력은 보존하며 로컬 파일은 변경하지 않습니다. 진행할까요?`)))return;
      const project=this.project,seq=this.sequence;
      const payload={idempotency_key:`knowledge_${action}_${this.win.crypto.randomUUID()}`,expected_revision:managed.revision,consent:true,storage_policy:"managed-raw-copy-v1",...extra};
      if(action==="import")payload.files=this.data.notes.filter(n=>this.selection.has(n.path)).map(n=>{const base=(managed.notes||[]).find(b=>b.path===n.path);return {path:n.path,content:this.previewFiles.find(f=>f.path===n.path).content,content_hash:n.content_hash,base_version:base?.version||0,base_hash:base?.content_hash||""};});
      const body=JSON.stringify(payload);
      if(new TextEncoder().encode(body).length>15000){this.message(this.t("Import request is too large. Select fewer files.","가져오기 요청이 너무 큽니다. 파일 수를 줄이세요."));return;}
      this.busy=true;this.renderManaged();
      try{await this.json(`/api/verification/projects/${project}/knowledge/${action}`,{method:"POST",headers:{"Content-Type":"application/json","X-CSRF-Token":this.win.__operatorAuth?.csrfToken||""},body});
        if(seq!==this.sequence||project!==this.project)return;
        await this.load();this.message(this.t("Saved action confirmed by the Gateway. Refreshed actual library; raw copies are not validated or applied to an Agent.","Gateway에서 저장 작업을 확인하고 실제 라이브러리를 다시 조회했습니다. 원문 사본은 미검증이며 Agent에 적용하지 않았습니다."));
      }catch(e){if(project===this.project)this.message(e.message);}
      finally{this.busy=false;this.renderManaged();}
    }
    async openContextTask(taskId){
      if(!taskId)return;this.win.__shellNavigation?.activate("assurance");
      const workspace=this.win.__verificationWorkspace;if(workspace){await workspace.enter();await workspace.openTask(taskId);}
    }
    async loadTaskContext(){
      const taskId=this.contextTaskId,project=this.project,seq=++this.contextSequence;
      this.contextData=null;this.referenceSelection.clear();this.n("context-consent").checked=false;this.n("context-canonical").checked=false;this.renderTaskContext();
      if(!taskId)return;
      try{const [data,detail]=await Promise.all([
        this.json(`/api/verification/projects/${project}/knowledge/tasks/${taskId}/context`),
        this.json(`/api/verification/projects/${project}/tasks/${taskId}`)]);
        if(seq!==this.contextSequence||project!==this.project)return;
        this.contextData={...data,verification:detail.verification};this.renderTaskContext();
      }catch(e){if(seq===this.contextSequence){this.contextData=null;this.n("context-status").textContent=e.message;}}
    }
    async loadRunners(seq){
      const scopes=this.win.__operatorAuth?.session?.scopes||[];
      if(!this.project||!scopes.includes("harness.task.start")||!scopes.includes("knowledge.manage"))return;
      const project=this.project;
      try{const value=await this.json(`/api/verification/projects/${project}/runners`);
        if(seq!==this.sequence||project!==this.project)return;
        if(this.runnerReadUnknown)this.renderedPairingSubject=null;
        this.runnerReadUnknown=false;this.runnerData=value;this.renderRunners();
      }catch(e){if(seq===this.sequence){
        this.runnerReadUnknown=true;
        for(const check of this.n("runner-status").querySelectorAll('input[type="checkbox"]'))check.checked=false;
        for(const button of this.n("runner-status").querySelectorAll("button"))button.disabled=true;
        this.message(e.message+this.t(" Current device state is unknown. Refresh and review again; no command was replayed."," 현재 기기 상태를 확인할 수 없습니다. 다시 읽고 확인하세요. 명령을 자동 재전송하지 않았습니다."));
      }}
    }
    async runnerCommand(action,values){
      if(this.runnerReadUnknown){this.message(this.t("Refresh the current device state before approving again.","현재 기기 상태를 다시 읽은 뒤 확인하세요."));return;}
      const project=this.project;
      const payload={idempotency_key:`runner_${this.win.crypto.randomUUID()}`,
        expected_revision:action==="request"?this.contextData?.contract_hash:this.runnerData?.expected_revision,...values};
      this.busy=true;
      try{const result=await this.json(`/api/verification/projects/${project}/runners/${action}`,{
        method:"POST",headers:{"Content-Type":"application/json","X-CSRF-Token":this.win.__operatorAuth?.csrfToken||""},body:JSON.stringify(payload)});
        if(project!==this.project)return;await this.load();
        if(action==="pair"&&result.exchange_code){this.pairingCode=result.exchange_code;this.pairingDeadline=Date.parse(result.expires_at);this.renderRunners();}
        this.message(action==="pair"?this.t("Pairing authorized. Enter the one-use code in your local Runner; the device is not connected yet.","페어링을 허용했습니다. 로컬 Runner에 일회성 코드를 입력하세요. 아직 기기가 연결된 것은 아닙니다."):
          action==="request"?this.t("Delegated to your device. A reported test PASS will not imply VERIFIED.","기기에 위임했습니다. 테스트 PASS 보고는 VERIFIED를 의미하지 않습니다."):
          this.t("Runner credentials revoked. In-flight teardown may remain UNKNOWN until evidence is reconciled.","Runner 자격을 철회했습니다. 실행 종료 증거를 확인하기 전에는 UNKNOWN이 유지될 수 있습니다."));
      }catch(e){if(project===this.project)this.message(e.message);}
      finally{this.busy=false;}
    }
    renderRunners(){
      const panel=this.n("runner-status"),state=this.runnerData;
      const pairingSubject=JSON.stringify([this.project,state?.expected_revision,state?.pairing_available]);
      const editingPairing=["brain-runner-request","brain-runner-consent","brain-runner-pair"].includes(this.doc.activeElement?.id);
      // Both Runner reads and Task Context reads can render this panel. Preserve
      // an active pairing form only for the exact same Project and revision.
      if(!this.busy&&editingPairing&&this.renderedPairingSubject===pairingSubject)return;
      this.renderedPairingSubject=pairingSubject;panel.replaceChildren();
      if(!this.serverData){panel.hidden=true;return;}panel.hidden=false;
      const connected=(state?.runners||[]).filter(r=>r.connected);
      this.text("h3",connected.length?this.t("Local Runner · Connected","Local Runner · 연결됨"):this.t("Local Runner · Not connected","Local Runner · 연결되지 않음"),panel);
      this.text("p",this.t("Your device connects outbound. Only explicitly approved Project tasks and selected Context are sent; no Vault-wide access or inbound local service.","기기에서 서버로 연결합니다. 명시 승인된 Project 작업과 선택 Context만 전달하며 Vault 전체 접근이나 로컬 수신 서버는 없습니다."),panel);
      this.text("p",this.t("No AI calls · Model usage charge: 0 · Infrastructure: not measured. Claude Code / Codex LIVE: BLOCKED. No automatic paid API fallback.","AI 호출 없음 · 모델 사용료: 0 · 인프라 비용: 미측정. Claude Code·Codex LIVE: BLOCKED. 유료 API 자동 전환 없음."),panel,"assurance-meta");
      const server=state?.server_provider_readiness;
      if(server){
        const environment=this.text("section","",panel,"brain-server-readiness");
        environment.id="brain-server-provider-readiness";
        this.text("h4",this.t("Server AI environment · Not ready","서버 AI 실행 환경 · 준비되지 않음"),environment);
        this.text("p",this.t("Operator view of this server, not your connected device. Installed files, Launcher tests, customer authentication and independent Review are separate requirements.","운영자 전용 서버 진단이며 연결된 고객 기기의 상태가 아닙니다. 설치 파일·Launcher 시험·고객 인증·독립 Review는 각각 별도의 조건입니다."),environment);
        const label=value=>({MISSING:this.t("Not installed","미설치"),UNSAFE_FOR_WORKER:this.t("Security check failed","보안 진단 실패"),
          NOT_INSPECTABLE:this.t("Cannot inspect","진단 불가"),PRESENT_UNVERIFIED:this.t("Installed · not verified","설치됨 · 검증 전"),
          REJECTED_IDENTITY:this.t("Unsafe account · rejected","안전하지 않은 계정 · 거부")}[value]||this.t("Unknown","미확인"));
        this.text("p",`${this.t("Dedicated Worker","전용 Worker")}: ${label(server.worker)} · ${this.t("Launcher","실행기")}: ${label(server.launcher)}`,environment);
        this.text("p",server.worker==="MISSING"&&server.workspace==="PRESENT_UNVERIFIED"?
          this.t("OS preparation: restricted workspace only; account setup requires administrator execution.","OS 준비: 제한된 작업 공간만 구성됐습니다. 계정 구성에는 관리자 실행이 필요합니다."):
          this.t("OS preparation is not execution approval. Worker-UID access checks and execution containment are still required.","OS 준비는 실행 승인이 아닙니다. 실제 Worker UID 접근 시험과 실행 격리 검증이 필요합니다."),environment);
        for(const provider of server.providers||[]){
          this.text("p",`${provider.provider==="claude"?"Claude Code":"Codex"} — ${this.t("Operator installation","운영자 설치")}: ${label(provider.operator_installation)}; ${this.t("Worker installation","Worker 설치")}: ${label(provider.worker_installation)}`,environment);
        }
        const phases=this.text("ul","",environment,"brain-server-phases");phases.id="brain-server-validation-phases";
        this.text("li",server.os_preparation==="FILES_PRESENT_ACCESS_PROOF_SEPARATE"?
          this.t("Worker account & CLI files: present. Access-test evidence is separate.","Worker 계정·CLI 파일: 확인됨. 접근 시험 증거는 별도입니다."):
          this.t("Worker account & CLI files: incomplete or unsafe.","Worker 계정·CLI 파일: 미완료 또는 안전 조건 미충족."),phases);
        this.text("li",server.launcher_validation==="BLOCKED_NOT_INSTALLED"?
          this.t("Launcher: not installed. Canonical Task-to-Worker integration needs an administrator one-time test, not another CLI installation.","Launcher: 미설치. Task→Worker 연결은 CLI 재설치가 아니라 관리자 일회성 종단 시험이 필요합니다."):
          this.t("Launcher: installation is not a passed execution test.","Launcher: 설치 여부가 실행 시험 통과를 뜻하지 않습니다."),phases);
        this.text("li",this.t("Provider authentication: not checked. No AI execution authorized.","Provider 인증: 확인하지 않음. AI 실행은 승인되지 않았습니다."),phases);
        this.text("li",this.t("Independent Review: blocked. Final verification remains unavailable.","독립 Review: 차단. 최종 검증은 아직 불가능합니다."),phases);
        this.text("p",this.t("Customer authentication required · AI execution not approved or run · Independent Review blocked · Final verification unavailable. Installation metadata cannot authorize execution.","고객 인증 필요 · AI 실행 미승인·미실행 · 독립 Review 차단 · 최종 검증 미완료. 설치 정보는 실행 권한이 아닙니다."),environment,"assurance-meta");
        const details=this.doc.createElement("details");environment.append(details);
        this.text("summary",this.t("Required safety checks","필요한 안전 조건"),details);
        const integration=this.text("p",this.t("Task → Claim → Knowledge Context → Worker: development transport staged, production not enabled. UID 996 canonical end-to-end test: NOT_RUN. Separate cancellation diagnostics do not prove this integration.","Task → Claim → Knowledge Context → Worker: 개발용 전송 경계 준비, 운영 미활성화. UID 996 canonical 종단 시험: NOT_RUN. 별도 취소 진단은 이 연결의 증명이 아닙니다."),details);integration.id="brain-canonical-worker-status";
        this.text("p",this.t("Current Task/Claim/Context admission, OS resource limits and cross-user process cleanup still need proof. Do not copy an operator login, relax CLI permissions or run as root. LIVE remains blocked regardless of device reports.","현재 Task·Claim·Context 실행 허가, OS 자원 제한과 UID 간 프로세스 종료 증명이 남아 있습니다. 운영자 로그인 복사·CLI 권한 완화·root 실행으로 우회하지 마세요. 기기 보고와 무관하게 LIVE는 차단됩니다."),details);
        this.text("p",this.t("Do not put customer authentication files in a shared execution account. Code running under the same UID can read its private files; a private home alone is not credential isolation.","공유 실행 계정에 고객 인증 파일을 저장하지 마세요. 같은 UID의 코드는 해당 계정의 private 파일을 읽을 수 있으므로 개인 홈만으로 인증정보가 격리되지 않습니다."),details);
      }
      const providerDetails=this.doc.createElement("details");providerDetails.id="brain-runner-provider-details";panel.append(providerDetails);
      this.text("summary",this.t("AI tools & verification boundaries","AI 도구·검증 경계"),providerDetails);
      this.text("p",this.t("Execution received is not independently verified. A device report, a trusted test, an independent Review and final Gate completion are separate steps.","실행 보고 수신은 독립 검증 완료가 아닙니다. 기기 보고·신뢰된 테스트·독립 Review·최종 Gate 완료는 각각 다른 단계입니다."),providerDetails);
      for(const option of state?.provider_connections||[]){
        if(option.execution_cost_type!=="CUSTOMER_SUBSCRIPTION")continue;
        const contract=option.native_execution_contract;if(!contract)continue;
        this.text("h4",`${option.provider==="claude"?"Claude Code":"Codex"} · ${option.connection_status}`,providerDetails);
        this.text("p",option.provider==="claude"?this.t("Use only the original client with your own direct authentication. Product terms, usage consent and an isolated Provider profile are not yet verified.","원본 클라이언트에서 고객이 직접 인증해야 합니다. 제품 이용 조건·사용량 동의·격리된 Provider 프로필은 아직 확인되지 않았습니다."):
          this.t("Your own CLI login and commercial Sign in with ChatGPT integration are different. Commercial client eligibility remains unverified; no subscription tokens are collected.","개인의 CLI 로그인과 상용 Sign in with ChatGPT 연동은 다릅니다. 상용 client 자격은 미확인이며 구독 토큰은 수집하지 않습니다."),providerDetails);
        this.text("p",this.t("Authentication: not checked. Installation or a matching binary hash is not vendor authenticity or account access. Limits and charges come from the selected Provider account, not a zero-cost claim.","인증 상태: 확인하지 않음. 설치·바이너리 hash 일치는 원본 인증이나 계정 이용 자격을 증명하지 않습니다. 사용량과 요금은 선택한 Provider 계정 기준이며 비용 0으로 가정하지 않습니다."),providerDetails,"assurance-meta");
        this.text("pre",`python -m harness.customer_runner inspect-provider --state <private-state-folder> --provider ${option.provider} --binary <absolute-client-executable>`,providerDetails);
        const diagnostic=this.doc.createElement("details");diagnostic.className="brain-native-diagnostic";providerDetails.append(diagnostic);
        this.text("summary",this.t("Check authentication on your device","내 기기에서 인증 확인"),diagnostic);
        this.text("p",this.t("Optional local-only diagnostic: first inspect and trust the original executable, then explicitly allow version and authentication status commands. These commands may access your native account configuration or network. They do not request an AI task. Do not paste credentials or diagnostic output into the pairing form.","선택적인 로컬 전용 진단입니다. 원본 실행 파일을 먼저 확인하고 신뢰한 뒤 버전·인증 상태 명령에 명시적으로 동의하세요. 명령은 로컬 계정 설정이나 네트워크에 접근할 수 있지만 AI 작업을 요청하지 않습니다. 인증정보나 진단 출력을 페어링 양식에 붙이지 마세요."),diagnostic);
        this.text("pre",`python -m harness.customer_runner diagnose-provider --state <private-state-folder> --provider ${option.provider} --binary <absolute-client-executable> --expected-sha256 <inspected-sha256> --consent-local-probe`,diagnostic);
        this.text("p",this.t("REAUTHENTICATION_REQUIRED: sign in directly in the original CLI on your device, then diagnose again. UNKNOWN: inspect the native client locally; do not assume access. By default, a local authentication report is not uploaded here and cannot unlock execution, prove commercial eligibility or guarantee a spending limit.","REAUTHENTICATION_REQUIRED라면 기기의 원본 CLI에서 직접 로그인하고 다시 진단하세요. UNKNOWN이면 로컬 클라이언트에서 확인하고 이용 가능하다고 가정하지 마세요. 기본적으로 진단은 서버에 업로드되지 않으며 실행 허용·상용 자격·비용 상한을 증명하지 않습니다."),diagnostic,"assurance-meta");
        this.text("p",this.t("To optionally show a minimal device status here, add --remember-local-status to the diagnostic, then --share-provider-status when starting your Runner. This shares only version, binary hash, authentication method/status and observation time, never account identity or credentials. Reports expire after 5 minutes and do not authorize AI execution.","기기 상태를 여기에 선택적으로 표시하려면 진단에 --remember-local-status를, Runner 시작에 --share-provider-status를 추가하세요. 버전·파일 hash·인증 방식/상태·관측 시각만 공유하고 계정 식별정보나 인증정보는 보내지 않습니다. 보고는 5분 후 오래된 상태로 표시되며 AI 실행을 허용하지 않습니다."),diagnostic);
      }
      this.text("p",this.t("Expired or revoked? Authenticate your account again, initialize a fresh local pairing request and revoke the old device. Unfinished work is never automatically replayed. Existing source adoption and Project configuration must be completed first.","만료·철회 상태라면 계정을 다시 인증하고 새 로컬 페어링 요청을 초기화한 뒤 이전 기기를 철회하세요. 미완료 작업은 자동 재실행하지 않습니다. 기존 보호 소스 채택과 Project 설정이 먼저 필요합니다."),providerDetails);
      for(const row of state?.runners||[]){const card=this.text("section","",panel,"brain-runner-device");
        this.text("h4",`${row.label} · ${row.connection_state}`,card);this.text("p",`Project #${row.project_id} · ${row.session_expires_at||row.expires_at}`,card,"assurance-meta");
        for(const observed of row.provider_observations||[]){
          const item=this.text("section","",card,"brain-provider-observation");
          this.text("h4",`${observed.provider==="claude"?"Claude Code":"Codex"} · ${observed.version||this.t("Version unknown","버전 미확인")}${observed.test_only?" · TEST CLI":""}`,item);
          this.text("p",`${this.t("Reported by this device · Unverified","이 기기의 보고 · 미검증")} · ${observed.validity}`,item,"assurance-meta");
          this.text("p",observed.authentication==="REAUTHENTICATION_REQUIRED"?this.t("Sign in directly in your native CLI, then check again.","원본 CLI에서 직접 로그인한 뒤 다시 확인하세요."):
            observed.authentication==="AUTHENTICATED_REPORTED"?this.t("The device reports a native login. This does not authorize AI work or verify your commercial entitlement.","기기에서 원본 CLI 로그인을 보고했습니다. AI 작업 허용이나 상용 이용 자격 확인은 아닙니다."):
            this.t("Authentication is not confirmed. Check the native client on this device.","인증을 확인하지 못했습니다. 이 기기의 원본 클라이언트에서 확인하세요."),item);
          this.text("p",this.t("Actual Provider execution: not recorded · Usage: not measured · LIVE: blocked","실제 Provider 실행: 기록 없음 · 사용량: 미측정 · LIVE: 차단"),item,"assurance-meta");
          const meta=this.doc.createElement("details");item.append(meta);this.text("summary",this.t("Status provenance","상태 출처"),meta);
          this.text("p",`${observed.authentication} · ${observed.auth_method} · ${observed.observed_at} · ${observed.binary_sha256||"UNKNOWN"}`,meta,"assurance-meta");
        }
        const detail=this.doc.createElement("details");card.append(detail);this.text("summary",this.t("Device identity","기기 식별 정보"),detail);this.text("p",`${row.runner_id} · ${row.device_hash}`,detail,"assurance-meta");
        if(!["REVOKED","REAUTH_REQUIRED","PAIRING_EXPIRED"].includes(row.status)){
          const button=this.text("button",this.t("Disconnect device","기기 연결 해제"),card);button.type="button";
          button.addEventListener("click",()=>this.runnerCommand("disconnect",{runner_id:row.runner_id}));}
      }
      const instructions=this.doc.createElement("details");panel.append(instructions);
      this.text("summary",this.t("Connect your Linux device","Linux 기기 연결 방법"),instructions);
      this.text("p",this.t("Source CLI only; no download installer exists. On a trusted source installation, open a terminal on your own Linux computer. Python 3.12, Bubblewrap and delegated systemd cgroups are required. macOS/Windows execution is not supported.","현재 소스 CLI만 제공하며 설치 파일은 없습니다. 신뢰하는 소스를 설치한 Linux 컴퓨터의 터미널을 사용하세요. Python 3.12·Bubblewrap·위임된 systemd cgroup이 필요합니다. macOS·Windows 실행은 미지원입니다."),instructions);
      const owner=this.win.__operatorAuth?.session;
      this.text("pre",`python -m harness.customer_runner init --state <private-state-folder> --server <this-HTTPS-origin> --owner ${owner?.company_id||"<company>"}/${owner?.principal?.principal_id||"<account>"} --project ${this.project} --project-root <your-Git-project>\npython -m harness.customer_runner pair --state <private-state-folder>\npython -m harness.customer_runner run --state <private-state-folder>`,instructions);
      this.text("p",this.t("Copy the init command's public device request below, approve this Project, then enter the one-use code into the local pair command. Never paste provider credentials here. Expired/revoked sessions need a new local init request; saved ambiguous executions are never replayed.","init의 공개 기기 요청을 아래에 붙이고 이 Project 연결에 동의한 뒤 일회성 코드를 로컬 pair 명령에 입력하세요. Provider 인증정보를 붙이지 마세요. 만료·철회 시 새 init 요청이 필요하며 시작 여부가 불명확한 실행은 재실행하지 않습니다."),instructions);
      if(state?.pairing_available){
        const label=this.text("label",this.t("Public device request (JSON)","공개 기기 요청 (JSON)"),instructions);label.htmlFor="brain-runner-request";
        const input=this.doc.createElement("textarea");input.id="brain-runner-request";input.rows=3;input.maxLength=1200;input.spellcheck=false;instructions.append(input);
        const consent=this.text("label","",instructions,"brain-consent"),check=this.doc.createElement("input");check.type="checkbox";check.id="brain-runner-consent";consent.append(check);
        this.text("span",this.t(`Allow this device to receive my approved Project #${this.project} deterministic tasks and explicitly selected Context. No AI subscription use or approval authority is granted.`,`이 기기에 Project #${this.project}의 승인된 결정적 작업과 명시 선택한 Context 수신을 허용합니다. AI 구독 사용이나 승인 권한을 부여하지 않습니다.`),consent);
        const pair=this.text("button",this.t("Authorize pairing","페어링 허용"),instructions);pair.id="brain-runner-pair";pair.type="button";pair.disabled=true;
        const ready=()=>pair.disabled=this.busy||this.runnerReadUnknown||!check.checked||!input.value.trim();input.addEventListener("input",ready);check.addEventListener("change",ready);
        pair.addEventListener("click",()=>{try{this.runnerCommand("pair",{consent:true,runner_request:JSON.parse(input.value)});}catch(e){this.message(this.t("Paste the public init JSON, not a secret or command.","비밀정보·명령이 아닌 init의 공개 JSON을 입력하세요."));}});
      }else this.text("p",state?.blocker||this.t("Project execution permissions and sanctioned configuration are required.","프로젝트 실행 권한과 정식 설정이 필요합니다."),instructions,"assurance-meta");
      if(this.pairingCode&&Date.now()<this.pairingDeadline){
        this.text("h4",this.t("One-use code · valid for up to 5 minutes","일회성 코드 · 최대 5분 유효"),panel);
        this.text("p",this.pairingCode,panel,"brain-pairing-code");this.text("p",this.t("Shown in memory only. Copy into your local pair command; it is not a long-term credential.","메모리에만 표시합니다. 로컬 pair 명령에 입력하세요. 장기 인증정보가 아닙니다."),panel,"assurance-meta");
      }else this.pairingCode=null;
      const current=this.contextData?.contexts?.[0];
      if(connected.length&&current?.validity==="CURRENT"&&this.contextData?.task?.status==="READY"){
        const label=this.text("label","",panel,"brain-consent"),check=this.doc.createElement("input");check.type="checkbox";check.id="brain-runner-task-consent";label.append(check);
        this.text("span",this.t(`Run Task #${this.contextTaskId} on ${connected[0].label} using this exact Context and read-only deterministic profile.`,`이 정확한 Context·읽기 전용 결정적 프로필로 ${connected[0].label}에서 Task #${this.contextTaskId}를 실행합니다.`),label);
        const run=this.text("button",this.t("Run on my device","내 기기에서 실행"),panel);run.id="brain-runner-run";run.type="button";run.disabled=true;
        check.addEventListener("change",()=>run.disabled=!check.checked||this.busy||this.runnerReadUnknown);
        run.addEventListener("click",()=>this.runnerCommand("request",{consent:true,task_id:this.contextTaskId,runner_id:connected[0].runner_id,context_id:current.context_id}));
      }
      for(const job of state?.jobs||[]){const box=this.text("section","",panel,"brain-runner-device");
        const status=job.outcome==="TEST_PASS"?this.t("Device reported PASS · untrusted","기기 보고 PASS · 미검증"):
          !job.finished?this.t(job.started?"Running on your device":"Preparing approved execution",job.started?"기기에서 실행 중":"승인된 실행 준비 중"):
          this.t("Execution ended · inspect result","실행 종료 · 결과 확인 필요");
        this.text("h4",`Task #${job.task_id} · ${status}`,box);
        this.text("p",this.t("Device assertions are untrusted. Independent Review and existing Gate checks are still required.","기기 결과는 신뢰되지 않은 보고입니다. 독립 Review와 기존 Gate 검사가 계속 필요합니다."),box,"assurance-meta");
        const details=this.doc.createElement("details");box.append(details);this.text("summary",this.t("Execution & Evidence details","실행·Evidence 상세"),details);
        this.text("p",`${job.outcome} · ${job.request_id}`,details,"assurance-meta");
        if(job.evidence_id)this.text("p",`Evidence: ${job.evidence_id}`,details,"assurance-meta");
        const open=this.text("button",this.t("Task & verification","Task·검증 결과"),box);open.type="button";open.addEventListener("click",()=>this.openContextTask(job.task_id));
        if(!job.finished){const cancel=this.text("button",this.t("Cancel execution","실행 취소"),box);cancel.type="button";
          cancel.addEventListener("click",async()=>{try{const detail=await this.json(`/api/verification/projects/${this.project}/tasks/${job.task_id}`);
            await this.json(`/api/verification/projects/${this.project}/tasks/${job.task_id}/cancel`,{method:"POST",headers:{"Content-Type":"application/json","X-CSRF-Token":this.win.__operatorAuth?.csrfToken||""},
            body:JSON.stringify({idempotency_key:`cancel_${this.win.crypto.randomUUID()}`,expected_revision:detail.verification.contract.contract_hash})});this.message(this.t("Cancellation requested; waiting for teardown evidence.","취소를 요청했습니다. 종료 증거를 확인 중입니다."));}catch(e){this.message(e.message);}});}
      }
    }
    contextAvailability(){
      this.n("context-prepare").disabled=this.busy||!this.contextData?.approved||
        !["PENDING","READY","BLOCKED"].includes(this.contextData?.task?.status)||
        !this.n("context-consent").checked||(!this.referenceSelection.size&&!this.n("context-canonical").checked);
    }
    renderTaskContext(){
      const managed=this.serverData?.managed,data=this.contextData;
      this.n("task-context-panel").hidden=!(managed?.write_authorized&&managed?.active&&!this.previewFiles);
      this.n("context-open-task").disabled=!this.contextTaskId;
      this.n("context-status").textContent=!data?this.t("Choose a Task to inspect approved criteria and reference access.","Task를 선택하면 승인된 기준과 참고자료 권한을 확인합니다."):
        !data.approved?this.t(`Blocked: ${data.blocker}. Approve criteria in the Task workspace first.`,`차단: ${data.blocker}. 먼저 Task 작업 공간에서 기준을 승인하세요.`):
        this.t(`Exact criteria approved · Task verification: ${data.verification?.status||"UNKNOWN"}. Agent delivery is blocked: customer Provider and runtime reauthorization are not configured.`,`정확한 기준 승인됨 · Task 검증: ${data.verification?.status||"UNKNOWN"}. 고객 Provider·런타임 재인증 경로가 미연결이므로 실제 Agent 전달은 차단됩니다.`);
      const criteria=this.n("context-criteria");criteria.replaceChildren();
      for(const criterion of data?.task?.criteria||[])this.text("p",criterion,criteria,"assurance-meta");
      const choices=this.n("context-choices");choices.replaceChildren();
      for(const note of data?.raw_options||[]){const row=this.text("label","",choices,"brain-import-file"),input=this.doc.createElement("input");
        input.type="checkbox";input.value=note.id;input.checked=this.referenceSelection.has(note.id);input.disabled=!data.approved||this.busy;
        input.addEventListener("change",()=>{if(input.checked)this.referenceSelection.add(note.id);else this.referenceSelection.delete(note.id);this.contextAvailability();});row.append(input);
        this.text("span",`${note.title} · v${note.version} · Raw reference`,row);}
      const history=this.n("context-history");history.replaceChildren();
      this.renderRunners();
      for(const use of data?.contexts||[]){const card=this.text("section","",history,"brain-context-record");
        this.text("h4",this.t(`Preparation snapshot: ${use.validity} · CONTEXT_PREPARED`,`준비 시점: ${use.validity} · CONTEXT_PREPARED`),card);this.text("p",`Task #${use.task_id} · ${use.created_at}`,card,"assurance-meta");
        for(const ref of use.references)this.text("p",`${this.serverData?.notes.find(n=>n.id===ref.id)?.title||ref.id} · v${ref.version} · ${ref.trust}`,card);
        const identity=this.doc.createElement("details");card.append(identity);this.text("summary",this.t("Context identity & source provenance","Context identity·원본 출처"),identity);
        this.text("p",use.context_id,identity,"assurance-meta");
        for(const ref of use.references)this.text("p",`${ref.selection} · ${ref.id} · v${ref.version} · ${ref.content_hash} · ${ref.source_refs.join(", ")}`,identity,"assurance-meta");
        const deliveries=(data.deliveries||[]).filter(d=>d.context_id===use.context_id);
        this.text("p",this.t(`Agent delivery: NOT_RUN · Context-linked evidence: ${deliveries.length?"RECORDED":"UNKNOWN"} · Improvement: NOT_MEASURED`,`Agent 전달: NOT_RUN · Context 결속 근거: ${deliveries.length?"기록됨":"UNKNOWN"} · 개선 효과: NOT_MEASURED`),card,"assurance-meta");
        if(deliveries.length&&use.reasons.includes("CANONICAL_SESSION_CHANGED"))this.text("p",this.t("The preparation snapshot predates newer session records. Executed input freshness is checked separately below.","준비 이후 세션 기록이 추가되었습니다. 아래 실행의 입력 유효성은 별도로 확인합니다."),card,"assurance-meta");
        for(const delivery of deliveries){
          const remote=delivery.runner_kind==="CUSTOMER_DEVICE_DETERMINISTIC_UNATTESTED";
          this.text("h4",remote?this.t(`Device reported ${delivery.status} · untrusted`,`기기 보고 ${delivery.status} · 신뢰 미검증`):this.t(`Deterministic execution · ${delivery.status}`,`결정적 실행 · ${delivery.status}`),card);
          this.text("p",this.t(`Execution inputs: ${delivery.freshness} · Final verification pending`,`실행 입력: ${delivery.freshness} · 최종 검증 대기`),card,"assurance-meta");
          this.text("p",remote?this.t("Authenticated device assertion, not a trusted control-plane test or AI Review. Final verification remains blocked.","인증된 기기의 보고이며 신뢰된 서버 테스트나 AI Review가 아닙니다. 최종 검증은 차단됩니다."):
            this.t("Received by an isolated test worker, not an AI Agent. Test completion is not final verification or measured improvement.","AI Agent가 아닌 격리된 테스트 worker의 수신 기록입니다. 테스트 종료는 최종 검증이나 측정된 개선이 아닙니다."),card,"assurance-meta");
          const provenance=this.doc.createElement("details");card.append(provenance);
          this.text("summary",this.t("Execution & Evidence references","실행·Evidence 참조"),provenance);
          this.text("p",delivery.phases.join(" → "),provenance,"assurance-meta");
          for(const key of ["runner_id","claim_id","execution_unit_id","test_run_id","evidence_id","evidence_sha256","package_sha256","target_commit","tool_version"])
            this.text("p",`${key}: ${delivery[key]??"UNKNOWN"}`,provenance,"assurance-meta");
        }
        if(use.reasons.length)this.text("p",use.reasons.join(" · "),identity,"assurance-meta");}
      this.contextAvailability();
    }
    async prepareTaskContext(){
      if(this.n("context-prepare").disabled)return;
      const project=this.project,task=this.contextTaskId,seq=this.sequence;
      const payload={idempotency_key:`context_${this.win.crypto.randomUUID()}`,expected_revision:this.contextData.expected_revision,
        consent:true,include_canonical:this.n("context-canonical").checked,
        selected_raw:this.contextData.raw_options.filter(n=>this.referenceSelection.has(n.id)).map(n=>({id:n.id,version:n.version,content_hash:n.content_hash}))};
      this.busy=true;this.contextAvailability();
      try{await this.json(`/api/verification/projects/${project}/knowledge/tasks/${task}/context`,{method:"POST",headers:{"Content-Type":"application/json","X-CSRF-Token":this.win.__operatorAuth?.csrfToken||""},body:JSON.stringify(payload)});
        if(seq!==this.sequence||project!==this.project)return;await this.load();this.n("task-context-panel").open=true;
        this.message(this.t("Task context prepared and recorded. No Agent was invoked; requirements and execution approval were unchanged.","Task Context를 구성·기록했습니다. Agent를 호출하지 않았으며 요구사항과 실행 승인은 변경하지 않았습니다."));
      }catch(e){if(project===this.project)this.message(e.message);}
      finally{this.busy=false;this.contextAvailability();}
    }
    render(){
      this.renderManaged();
      this.renderTaskContext();
      const notes=this.data?.notes||[],query=this.n("search").value.toLocaleLowerCase(),type=this.n("filter").value;
      this.visible=notes.filter(n=>(type==="all"||type===n.type)&&`${n.title} ${n.path} ${n.content}`.toLocaleLowerCase().includes(query));
      this.n("note-count").textContent=notes.length;this.n("edge-count").textContent=(this.data?.edges||[]).length;
      this.n("improvement").textContent=this.t("NOT MEASURED","미측정");
      const issues=this.n("issues-list");issues.replaceChildren();this.n("issues").hidden=!(this.data?.errors||[]).length;
      for(const issue of this.data?.errors||[])this.text("li",`${issue.path||issue.id||"Source"} · ${issue.code}`,issues);
      for(const name of ["list","graph","evolution"]){this.n(name==="graph"?"graph-panel":name).hidden=this.tab!==name;this.n(`${name}-tab`).setAttribute("aria-pressed",String(this.tab===name));}
      const list=this.n("list");list.replaceChildren();
      if(!this.visible.length)this.text("p",this.t("Your knowledge starts here. Connect a store or preview a Markdown folder.","지식을 연결해 보세요. 저장소를 연결하거나 Markdown 폴더를 미리 볼 수 있습니다."),list,"brain-empty");
      for(const note of this.visible){const button=this.text("button","",list,"brain-note");button.type="button";this.text("span",`${note.origin_kind||"PREVIEW"} · ${note.status}`,button,"assurance-kicker");this.text("strong",note.title,button);this.text("span",note.path,button,"assurance-meta");button.addEventListener("click",()=>this.select(note.id));}
      if(this.tab==="graph")this.graph();
      const evolution=this.n("evolution");evolution.replaceChildren();
      this.text("h3",this.t("Evidence before evolution","개선 판단보다 근거가 먼저입니다"),evolution);
      this.text("p",this.t("NOT_MEASURED. More notes or retrievals do not prove improvement. Agent / model / Skill version comparison is not available in this view.","NOT_MEASURED. 노트·검색 횟수는 개선 증거가 아닙니다. 이 화면의 Agent·모델·Skill 버전별 비교는 미구현입니다."),evolution);
      for(const use of this.data?.evolution?.applications||[])this.text("p",`${use.stage} · Task #${use.task_id} · ${use.note_id} · ${use.revision_version?`v${use.revision_version}`:"revision NOT_RECORDED"} ${use.historical_revision?"(historical)":""} · ${use.created_at}`,evolution);
      if(!(this.data?.evolution?.applications||[]).length)this.text("p",this.t("No scoped knowledge application/outcome records.","이 프로젝트 범위의 지식 적용·결과 기록이 없습니다."),evolution,"brain-empty");
    }
    select(id){
      const detail=this.n("detail");detail.replaceChildren();const note=this.data?.notes.find(n=>n.id===id);
      if(!note){this.text("h3",id,detail);this.text("p",this.t("Recorded source reference. Open the original Task/Evidence in the verification workspace.","기록된 출처 참조입니다. 검증 작업 공간에서 원본 Task·Evidence를 확인하세요."),detail);return;}
      this.text("p",`${note.type} · ${note.status} · ${note.trust}`,detail,"assurance-kicker");this.text("h3",note.title,detail);
      this.text("p",`${note.path} · ${note.version===null?this.t("unvalidated snapshot","미검증 snapshot"):`v${note.version}`}`,detail,"assurance-meta");
      const body=this.doc.createElement("div");body.className="brain-markdown";detail.append(body);
      if(note.content.split("\n").length>28){body.classList.add("brain-long-note");body.tabIndex=0;body.setAttribute("role","region");body.setAttribute("aria-label",this.t("Full note text, scroll to read","노트 전체 내용, 스크롤하여 읽기"));const hint=this.doc.createElement("p");hint.className="assurance-meta";hint.textContent=this.t("Long note · scroll inside the text to read all content.","긴 노트 · 본문 안을 스크롤하면 전체 내용을 읽을 수 있습니다.");detail.insertBefore(hint,body);}
      for(const line of note.content.split("\n")){const h=/^(#{1,6}) (.*)/.exec(line);this.text(h?"h4":"p",h?h[2]:line,body);}
      this.text("h4",this.t("Recorded relationships","기록된 관계"),detail);
      for(const edge of this.data.edges.filter(e=>e.source===id||e.target===id)){
        const other=edge.source===id?edge.target:edge.source,button=this.text("button",`${edge.type} → ${this.data.notes.find(n=>n.id===other)?.title||other}`,detail,"brain-relation");button.type="button";button.addEventListener("click",()=>this.select(other));
      }
      for(const ref of note.sources||[])this.text("p",ref,detail,"assurance-meta");
      for(const rev of note.revisions||[]){this.text("p",`v${rev.version} · ${rev.operation} · ${rev.created_at}`,detail,"assurance-meta");
        if(note.origin_kind==="MANAGED_COPY"&&rev.version!==note.version&&this.serverData?.managed?.write_authorized){const restore=this.text("button",this.t(`Restore v${rev.version} as new revision`,`v${rev.version}을 새 버전으로 복원`),detail,"brain-relation");restore.type="button";restore.disabled=this.busy;restore.addEventListener("click",()=>this.manage("restore",{note_id:note.id,version:rev.version}));}}
      if(note.origin_kind==="MANAGED_COPY"&&note.status==="MANAGED_RAW"&&this.serverData?.managed?.write_authorized){const archive=this.text("button",this.t("Archive copy (retain history)","사본 보관 처리 (이력 유지)"),detail,"brain-relation");archive.type="button";archive.disabled=this.busy;archive.addEventListener("click",()=>this.manage("archive",{note_id:note.id}));}
      for(const candidate of note.candidates||[])this.text("p",`${candidate.status} · ${candidate.kind} · ${candidate.candidate_id}`,detail,"assurance-meta");
      this.text("h4",this.t("Task context & use","Task Context·사용 이력"),detail);
      let uses=0;
      for(const use of this.serverData?.context_usage||[]){const ref=use.references.find(r=>r.id===note.id);if(!ref)continue;uses++;
        this.text("p",`Task #${use.task_id} · v${ref.version} · ${use.validity} · CONTEXT_PREPARED`,detail,"assurance-meta");
        this.text("p",this.t("Agent delivery: NOT_RUN · Improvement: NOT_MEASURED","Agent 전달: NOT_RUN · 개선 효과: NOT_MEASURED"),detail,"assurance-meta");
        const button=this.text("button",this.t("Open Task and actual evidence","Task와 실제 근거 열기"),detail,"brain-relation");button.type="button";button.addEventListener("click",()=>this.openContextTask(use.task_id));}
      if(!uses)this.text("p",this.t("No scoped Context inclusion recorded. Agent use UNKNOWN; improvement NOT_MEASURED.","이 범위에 기록된 Context 포함 이력이 없습니다. Agent 활용 UNKNOWN · 개선 NOT_MEASURED."),detail,"assurance-meta");
      const raw=this.doc.createElement("details");detail.append(raw);this.text("summary",this.t("Source identity","출처 identity"),raw);this.text("code",note.content_hash,raw);
    }
    cameraView(){this.n("graph").setAttribute("viewBox",this.camera.join(" "));}
    zoom(factor){const [x,y,w,h]=this.camera;if(w*factor<250||w*factor>2000)return;this.camera=[x+w*(1-factor)/2,y+h*(1-factor)/2,w*factor,h*factor];this.cameraView();}
    graph(){
      const svg=this.n("graph");svg.replaceChildren();const ns="http://www.w3.org/2000/svg",ids=new Set(this.visible.map(n=>n.id)),filter=this.n("edge-filter").value;
      const edges=(this.data?.edges||[]).filter(e=>(ids.has(e.source)||ids.has(e.target))&&(filter==="all"||filter===e.type)).slice(0,150);
      const nodes=new Map(this.visible.map(n=>[n.id,n.title]));
      for(const e of edges){if(e.source.startsWith("task:"))nodes.set(e.source,e.source);if(e.target.startsWith("evidence:"))nodes.set(e.target,e.target);}
      const columns=this.win.innerWidth<800||nodes.size<=2?2:4;
      this.baseCamera=[0,0,columns*215,Math.max(320,Math.ceil(nodes.size/columns)*100+60)];
      if(this.graphColumns!==columns){this.camera=[...this.baseCamera];this.graphColumns=columns;}
      const positions=new Map([...nodes].map(([id,title],i)=>[id,{x:105+(i%columns)*215,y:85+Math.floor(i/columns)*100,title}]));
      const make=(tag,attrs)=>{const n=this.doc.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);svg.append(n);return n;};
      for(const edge of edges){const a=positions.get(edge.source),b=positions.get(edge.target);if(a&&b){const line=make("line",{x1:a.x,y1:a.y,x2:b.x,y2:b.y,"class":"brain-graph-edge"});const title=this.doc.createElementNS(ns,"title");title.textContent=`${edge.type} ${edge.validity||""} ${edge.version?`v${edge.version}`:""}`;line.append(title);}}
      for(const [id,p] of positions){const g=make("g",{role:"button",tabindex:0,"aria-label":p.title,"class":"brain-graph-node",transform:`translate(${p.x},${p.y})`});const circle=this.doc.createElementNS(ns,"circle");circle.setAttribute("r",20);g.append(circle);const text=this.doc.createElementNS(ns,"text");text.setAttribute("y",40);text.setAttribute("text-anchor","middle");text.textContent=p.title.length>24?p.title.slice(0,22)+"…":p.title;g.append(text);g.addEventListener("click",()=>this.select(id));g.addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();this.select(id);}});}
      if(!nodes.size){const t=make("text",{x:40,y:80});t.textContent=this.t("No relationships to display.","표시할 관계가 없습니다.");}
      this.cameraView();
    }
  }

  class VerificationWorkspace {
    constructor({document,fetch,operator,workspace,window}) {
      Object.assign(this,{doc:document,fetch,operator,workspace,win:window,projectId:null,context:null,detail:null,sequence:0});
      this.node=id=>document.getElementById(`verification-${id}`);
      document.body.dataset.customerWorkspace="true";
      document.getElementById("operator-auth-title").textContent="Account access";
      document.querySelector(".operator-auth .meta").textContent="Use your existing project access credential. Project permissions are enforced by the server.";
      document.getElementById("assurance-recorded-details").open=false;
      this.node("project-picker").hidden=false;
      this.node("project").addEventListener("change",()=>{this.projectId=Number(this.node("project").value);this.detail=null;this.enter();});
      this.node("save").addEventListener("click",()=>this.saveVersion());
      this.node("approve").addEventListener("click",()=>this.approve());
      this.node("run").disabled=true;
      this.node("run").addEventListener("click",()=>this.executionAction("request"));
      this.node("cancel").addEventListener("click",()=>this.executionAction("cancel"));
      this.node("refresh").addEventListener("click",()=>{if(this.detail)this.openTask(this.detail.task.task_id);});
      this.node("revalidate").addEventListener("click",()=>this.saveVersion());
      document.getElementById("assurance-language").addEventListener("change",()=>{this.renderExecution();this.renderConnections();});
    }
    message(text) {this.node("status").textContent=text;}
    renderConnections() {
      const value=connectionPresentation(this.context?.provider_connections,this.workspace.node("workspace").lang);
      this.node("connections").hidden=!value;
      const list=this.node("connection-options");list.replaceChildren();
      if(!value)return;
      this.node("connection-fee").textContent=value.fee;this.node("connection-policy").textContent=value.policy;
      this.node("deterministic-path").textContent=value.deterministic;
      for(const option of value.options){
        const row=this.doc.createElement("li"),title=this.doc.createElement("strong"),state=this.doc.createElement("p"),reason=this.doc.createElement("p");
        title.textContent=option.title;state.textContent=option.state;state.className="connection-state";reason.textContent=option.reason;
        row.append(title,state,reason);list.append(row);
      }
    }
    renderExecution() {
      if(!this.detail)return;
      const language=this.workspace.node("workspace").lang;
      const value=verificationPresentation(this.detail.verification,language);
      for(const name of ["test","review","completion"]) {
        this.node(`stage-${name}`).textContent=value[name];
        this.node(`stage-${name}`).dataset.state=value[`${name}State`];
      }
      for(const name of ["progress","next","cost"])this.node(name).textContent=value[name];
      const list=this.node("review-blockers");list.replaceChildren();
      const prerequisites=reviewPrerequisites(this.detail.verification,language);
      this.node("review-prerequisites").hidden=!prerequisites.length;
      for(const item of prerequisites){
        const row=this.doc.createElement("li");
        const title=this.doc.createElement("strong");title.textContent=item.title;
        const action=this.doc.createElement("p");action.textContent=item.action;
        row.append(title,action);
        if(item.detail){
          const raw=this.doc.createElement("details"),summary=this.doc.createElement("summary"),detail=this.doc.createElement("p");
          summary.textContent=language==="ko" ? "서버의 상세 사유" : "Recorded server reason";detail.textContent=item.detail;
          raw.append(summary,detail);row.append(raw);
        }
        list.append(row);
      }
      this.message(value.next);
    }
    async json(path,options={}) {
      const response=await this.fetch(path,{cache:"no-store",credentials:"same-origin",...options});
      const body=await response.json();
      if(!response.ok) throw new Error(body.detail || (response.status===401 ? "Sign in to access your projects." : "This project or action is unavailable for your session."));
      return body;
    }
    async enter() {
      const sequence=++this.sequence;
      this.workspace.error("");
      try {
        const projects=await this.json("/api/verification");
        if(sequence!==this.sequence)return;
        const picker=this.node("project");picker.replaceChildren();
        for(const project of projects.projects){const option=this.doc.createElement("option");option.value=project.id;option.textContent=project.name;picker.append(option);}
        if(!projects.projects.some(p=>p.id===this.projectId))this.projectId=projects.projects[0]?.id || null;
        if(!this.projectId)throw new Error("No project access has been granted. Ask your operator to connect an existing project.");
        picker.value=String(this.projectId);
        const context=await this.json(`/api/verification/projects/${this.projectId}`);
        if(sequence!==this.sequence)return;
        this.context=context;
        this.renderConnections();
        this.node("limit").readOnly=Boolean(context.budget);
        if(context.budget)this.node("limit").value=(context.budget.limit_micros/1000000).toFixed(6);
        this.workspace.text("project",context.project.name);
        const select=this.workspace.node("task");select.replaceChildren();
        const empty=this.doc.createElement("option");empty.value="";empty.textContent="New request";select.append(empty);
        const recent=this.workspace.node("recent");recent.replaceChildren();
        for(const task of context.tasks){
          const option=this.doc.createElement("option");option.value=task.id;option.textContent=`#${task.id} ${task.objective.slice(0,75)}`;select.append(option);
          const button=this.doc.createElement("button");button.type="button";button.textContent=task.objective.slice(0,80);button.dataset.taskId=task.id;
          button.addEventListener("click",()=>this.openTask(task.id));recent.append(button);
        }
        const match=this.win.location.hash.match(/^#workspace\/project\/(\d+)\/task\/(\d+)$/);
        const id=match && Number(match[1])===this.projectId ? Number(match[2]) : null;
        if(id)await this.openTask(id);
        else {this.workspace.clear();this.detail=null;this.node("controls").hidden=true;this.workspace.text("sync","Ready for your request. Saving does not approve or execute it.");}
        this.operator.workSubmit.disabled=!this.operator.session?.scopes?.includes("harness.task.create");
        this.operator.workMessage("Save a request and explicit criteria first. Approval and verification are separate steps.");
      } catch(error) {
        if(sequence!==this.sequence)return;
        this.context=null;this.detail=null;this.workspace.detail=null;this.workspace.clear();
        this.renderConnections();
        this.node("controls").hidden=true;this.operator.workSubmit.disabled=true;this.workspace.error(error.message);
      }
    }
    async openTask(id) {
      const sequence=++this.sequence;
      this.detail=null;this.workspace.detail=null;this.workspace.clear();this.node("controls").hidden=true;
      try {
        const detail=await this.json(`/api/verification/projects/${this.projectId}/tasks/${id}`);
        if(sequence!==this.sequence)return;
        const model=assuranceModel(detail);
        if(model.id!==id)throw new Error("Task identity changed. Reload this project.");
        const states=new Set(["VERIFIED","NOT_VERIFIED","NOT_APPROVED","STALE","FAILED"]);
        if(!states.has(detail.verification.status))throw new Error("Unsupported verification status.");
        model.verification=detail.verification.status;model.verificationReason=detail.verification.reason;
        this.detail=detail;this.workspace.detail=model;this.workspace.selectedId=id;this.workspace.render(model);
        const labels={VERIFIED:"Verified",NOT_VERIFIED:"Not yet verified",NOT_APPROVED:"Approval needed",STALE:"Needs revalidation",FAILED:"Verification failed"};
        this.workspace.node("verdict").querySelector("strong").textContent=labels[model.verification];
        this.workspace.node("verdict").querySelector(".assurance-meta").textContent="Tests and independent Review are separate. Only the server Gate can verify completion.";
        const messages=this.workspace.node("thread").querySelectorAll(".assurance-message");
        messages[0].querySelector(".assurance-kicker").textContent="YOUR REQUEST";
        messages[1].querySelector(".assurance-kicker").textContent="WORK STATUS";
        for(const previous of [...(detail.verification.previous_requests || [])].reverse()) {
          const message=this.workspace.element("article","","assurance-message");
          message.append(this.workspace.element("p",`Earlier request / version ${previous.version}`,"assurance-kicker"),this.workspace.element("p",previous.objective));
          this.workspace.node("thread").prepend(message);
        }
        this.workspace.node("task").value=String(id);
        this.win.history.replaceState(null,"",`#workspace/project/${this.projectId}/task/${id}`);
        this.node("controls").hidden=false;this.node("criteria").value=model.criteria.join("\n");
        const item=detail.verification.contract;
        const approved=detail.verification.approved_max_micros;
        this.node("budget").open=approved===null;
        this.node("cap").readOnly=approved!==null;
        if(approved!==null)this.node("cap").value=(approved/1000000).toFixed(6);
        this.node("version").textContent=item ? `Version ${item.version}. Saved requirements are immutable; edits create a new Task version.` : "Historical work. Save a version to use exact requirements and Commit approval.";
        this.node("target").textContent=item?.target_commit || this.context?.target_commit || "Unavailable";
        this.node("approve").disabled=!item || !this.operator.session?.scopes?.includes("harness.task.start") || ["STALE","NOT_VERIFIED","VERIFIED","FAILED"].includes(model.verification);
        this.node("revalidate").hidden=!["STALE","FAILED"].includes(model.verification);
        const verification=detail.verification;
        const profile=detail.task.validation_requirements?.verification_profile || this.context?.verification_profile;
        this.node("profile").textContent=profile ? `${profile.id} / ${profile.sha256}. Read-only committed source, no network or credentials. ${profile.limits.wall_seconds}s, ${profile.limits.memory_bytes/1048576} MiB, ${profile.limits.tasks} processes. No package installation or paid AI.` : "No sanctioned profile connected. Ask the operator to configure a supported isolated profile; arbitrary commands are not accepted.";
        this.node("run").disabled=!verification.execution_available || !this.operator.session?.scopes?.includes("harness.task.start");
        this.node("run").setAttribute("aria-describedby","verification-next");
        this.node("cancel").hidden=!["READY","RUNNING","VERIFYING"].includes(verification.execution_state);
        this.renderExecution();
        this.workspace.text("sync",`Work #${id} / ${labels[model.verification]}`);
      } catch(error){if(sequence===this.sequence)this.workspace.error(error.message);}
    }
    async post(action,body,taskId=null) {
      if(!this.operator.csrfToken || !this.win.crypto?.randomUUID)throw new Error("Sign in before changing work.");
      const path=`/api/verification/projects/${this.projectId}/`+(action==="draft" ? "drafts" : `tasks/${taskId}/${action}`);
      return this.json(path,{method:"POST",headers:{"Content-Type":"application/json","X-CSRF-Token":this.operator.csrfToken},
        body:JSON.stringify({...body,idempotency_key:`verify_${this.win.crypto.randomUUID()}`})});
    }
    async submitComposer() {
      if(!this.context)return;
      this.operator.workSubmit.disabled=true;
      try {
        const result=await this.post("draft",{expected_revision:this.context.expected_revision,instruction:this.operator.workInput.value,
          criteria:this.operator.workCriteria.value.split(/\r?\n/).map(x=>x.trim()).filter(Boolean),target_commit:this.context.target_commit,
          parent_task_id:this.detail?.verification.contract ? this.detail.task.task_id : null});
        this.operator.workMessage("Request saved. Review the criteria before approving.");
        await this.openTask(result.task_id);
        await this.enter();
      } catch(error){this.operator.workMessage(error.message);}
      finally{this.operator.workSubmit.disabled=!this.operator.session?.scopes?.includes("harness.task.create");}
    }
    async saveVersion() {
      if(!this.context || !this.detail)return;
      this.node("save").disabled=true;
      try {
        this.context=await this.json(`/api/verification/projects/${this.projectId}`);
        const result=await this.post("draft",{expected_revision:this.context.expected_revision,instruction:this.detail.task.original_request,
          criteria:this.node("criteria").value.split(/\r?\n/).map(x=>x.trim()).filter(Boolean),target_commit:this.context.target_commit,
          parent_task_id:this.detail.verification.contract ? this.detail.task.task_id : null});
        await this.openTask(result.task_id);this.message("New version saved. Previous approval and verification do not approve this version.");
      }catch(error){this.message(error.message);}finally{this.node("save").disabled=false;}
    }
    async approve() {
      if(!this.detail?.verification.contract)return;
      this.node("approve").disabled=true;
      try {
        const edited=this.node("criteria").value.split(/\r?\n/).map(x=>x.trim()).filter(Boolean);
        if(JSON.stringify(edited)!==JSON.stringify(this.detail.task.acceptance_criteria))throw new Error("Save the edited criteria as a new version before approving.");
        await this.post("approve",{expected_revision:this.detail.verification.contract.contract_hash,
          max_micros:usdMicros(this.node("cap").value),project_limit_micros:usdMicros(this.node("limit").value)},this.detail.task.task_id);
        await this.openTask(this.detail.task.task_id);this.message("Exact version and budget approved. No execution has started. AI-tool connection needs separate authorization; optional API billing remains blocked.");
      }catch(error){this.message(error.message);this.node("approve").disabled=false;}
    }
    async executionAction(action) {
      if(!this.detail?.verification.contract)return;
      const id=this.detail.task.task_id;
      this.node("run").disabled=true;this.node("cancel").disabled=true;
      try {
        const edited=this.node("criteria").value.split(/\r?\n/).map(x=>x.trim()).filter(Boolean);
        if(action==="request" && JSON.stringify(edited)!==JSON.stringify(this.detail.task.acceptance_criteria))throw new Error("Save and approve edited criteria as a new version before running.");
        const result=await this.post(action,{expected_revision:this.detail.verification.contract.contract_hash},id);
        await this.openTask(id);this.message(result.detail || result.status);
      }catch(error){this.message(error.message);}finally{this.node("cancel").disabled=false;}
    }
  }

  class AssuranceWorkspace {
    constructor(options) {
      this.doc = options.document; this.fetch = options.fetch; this.win = options.window;
      this.customerMode = Boolean(options.customerMode);
      this.selectedId = null; this.detail = null; this.detailSequence = 0; this.listSequence = 0;
      this.node = id => this.doc.getElementById(`assurance-${id}`);
      if (!this.node("workspace")) return;
      this.node("workspace").dataset.empty="true";
      this.node("browse").addEventListener("click",()=>{
        const open=this.node("browse").getAttribute("aria-expanded")!=="true";
        this.node("browse").setAttribute("aria-expanded",String(open));
        this.node("workspace").dataset.navigationOpen=String(open);
      });
      const composer = this.doc.querySelector(".work-composer");
      if (composer) this.node("composer-slot").appendChild(composer);
      this.node("new").addEventListener("click", () => {
        this.detailSequence += 1; this.listSequence += 1;
        this.selectedId = null; this.detail = null; this.clear(); this.error("");
        this.node("task").value = ""; this.win.location.hash = "workspace";
        this.node("request-tab").click();
        this.win.__operatorAuth?.expandComposer(true);
      });
      this.node("settings").addEventListener("click", () => this.win.__shellNavigation?.activate("system"));
      this.node("language").addEventListener("change", () => this.setLanguage(this.node("language").value));
      this.setLanguage("en");
      this.node("open").addEventListener("click", () => this.enter());
      this.node("task").addEventListener("change", () => {
        const value = Number(this.node("task").value);
        if (Number.isSafeInteger(value) && value > 0) this.openTask(value, true);
        else {
          this.listSequence += 1; this.detailSequence += 1;
          this.selectedId = null; this.detail = null; this.clear();
          this.win.location.hash = "workspace";
        }
      });
      this.node("refresh").addEventListener("click", () => this.enter());
      this.node("search-form").addEventListener("submit", event => {
        event.preventDefault(); this.search();
      });
      for (const pane of ["request", "evidence"]) {
        this.node(`${pane}-tab`).addEventListener("click", () => {
          this.node("layout").dataset.mobilePane = pane;
          for (const name of ["request", "evidence"]) {
            this.node(`${name}-tab`).setAttribute("aria-pressed", String(name === pane));
          }
        });
      }
    }
    setLanguage(language) {
      const labels = WORKSPACE_LABELS[language] || WORKSPACE_LABELS.en;
      this.node("workspace").lang = language === "ko" ? "ko" : "en";
      for (const element of this.node("workspace").querySelectorAll("[data-ui]")) {
        if (labels[element.dataset.ui]) element.textContent = labels[element.dataset.ui];
      }
      const text = (id, value) => { const node=this.doc.getElementById(id); if(node) node.textContent=value; };
      text("work-composer-title", labels.composerTitle);
      const copy=this.node("composer-slot").querySelector(".composer-copy p");
      if(copy) copy.textContent=labels.composerNote;
      text("work-request-submit",labels.submit); text("work-request-cancel",labels.cancel);
      text("work-composer-toggle",labels.newRequest);
      for(const [id,key] of [["work-request-instruction","requestLabel"],["work-request-criteria","criteriaLabel"]]) {
        const label=this.doc.querySelector(`label[for="${id}"]`); if(label) label.textContent=labels[key];
      }
      this.doc.getElementById("work-request-instruction").placeholder=labels.requestPlaceholder;
      this.doc.getElementById("work-request-criteria").placeholder=language==="ko" ? "검증할 결과를 한 줄씩 입력하세요." : "Observable outcomes, one per line.";
      const navigation={en:{assurance:"Workspace",brain:"Second Brain",office:"Office",tasks:"Tasks",system:"System"},ko:{assurance:"작업 공간",brain:"Second Brain",office:"오피스",tasks:"업무",system:"시스템"}};
      for(const button of this.doc.querySelectorAll("[data-shell-view]")) button.textContent=navigation[language==="ko"?"ko":"en"][button.dataset.shellView];
      this.win.__operatorAuth?.renderWork();
    }
    text(id, value) { this.node(id).textContent = String(value == null ? "Not recorded" : value); }
    element(tag, text, className) {
      const node = this.doc.createElement(tag); node.textContent = String(text);
      if (className) node.className = className;
      return node;
    }
    list(id, values, empty) {
      this.node(id).replaceChildren(...(values.length ? values : [empty]).map(value =>
        this.element("li", value)));
    }
    error(message) {
      this.text("error", message); this.node("error").hidden = !message;
    }
    hashTask() {
      const match = (this.win.location.hash || "").match(/^#workspace\/task\/([1-9]\d{0,9})$/);
      return match ? Number(match[1]) : null;
    }
    async enter() {
      if (this.customerMode) return this.win.__verificationWorkspace?.enter();
      const sequence = ++this.listSequence;
      this.doc.title = "AI Supervisor — Work records";
      this.error(""); this.text("sync", "Reading canonical task records…");
      try {
        const response = await this.fetch("/api/snapshot", {cache: "no-store"});
        if (!response.ok) throw new Error("unavailable");
        const snapshot = validateSnapshot(await response.json());
        if (sequence !== this.listSequence) return;
        // Work intake does not depend on the optional Office projection.
        // These IDs select a server-authenticated command context, not authority.
        this.win.__operatorAuth?.setContext(snapshot.company?.selected_project?.id,
          snapshot.company?.goal?.id);
        const select = this.node("task");
        const project = snapshot.company && snapshot.company.selected_project;
        this.text("project", project ? `Project / ${project.name || project.project_id || project.id || "Configured scope"}` : "Configured work scope");
        const recent = this.node("recent"); recent.replaceChildren();
        select.replaceChildren(this.element("option", "Select a task"));
        select.firstChild.value = "";
        for (const task of snapshot.tasks.items || []) {
          if (!Number.isSafeInteger(task.task_id) || task.task_id < 1) continue;
          const option = this.element("option", `#${task.task_id} — ${task.state} — ${String(task.instruction_preview || "").slice(0, 100)}`);
          option.value = String(task.task_id); select.appendChild(option);
          const button=this.element("button", `#${task.task_id} ${String(task.instruction_preview || "Untitled work").slice(0,65)}`);
          button.type="button"; button.dataset.taskId=String(task.task_id);
          button.addEventListener("click",()=>{select.value=String(task.task_id);this.openTask(task.task_id,true);});
          recent.appendChild(button);
        }
        const id = this.hashTask() || this.selectedId;
        this.scopeWarning = snapshot.meta.partial || !snapshot.meta.consistent ?
          "Some source records are unavailable or changed during this read. No current verification is claimed." : "";
        this.error(this.scopeWarning);
        if (id) {
          if (![...select.options].some(option => option.value === String(id))) {
            const option = this.element("option", `#${id} — opened by task ID, outside the visible list`);
            option.value = String(id); select.appendChild(option);
          }
          select.value = String(id); await this.openTask(id, false);
        } else {
          this.text("sync", (snapshot.tasks.items || []).length ? "Choose a recorded task. Reading records never starts execution." : "No tasks in the configured scope.");
        }
      } catch (_) {
        if (sequence !== this.listSequence) return;
        this.detailSequence += 1; this.detail = null;
        this.clear();
        this.error("Task list unavailable. Records were not changed. Use Refresh records to read again.");
        this.text("sync", "Source unavailable. Current verification: UNKNOWN.");
      }
    }
    clear() {
      if (this.doc) this.node("workspace").dataset.empty="true";
      if (this.customerMode && this.win.__verificationWorkspace) {
        this.win.__verificationWorkspace.detail=null;
        this.doc.getElementById("verification-controls").hidden=true;
      }
      this.node("thread").replaceChildren(this.element("p", "No current task record loaded.", "assurance-empty"));
      for (const id of ["criteria", "runs", "findings", "evidence-refs", "history"]) {
        this.list(id, [], "No current task record loaded.");
      }
      this.node("search-results").replaceChildren();
      this.node("verdict").replaceChildren(this.element("strong", "UNKNOWN"),
        this.element("p", "Task details have not been loaded. No approval or verification is implied."));
    }
    async openTask(id, updateHash) {
      if (this.customerMode) return this.win.__verificationWorkspace?.openTask(id);
      if (!Number.isSafeInteger(id) || id < 1) return;
      if (updateHash) this.listSequence += 1;
      const sequence = ++this.detailSequence;
      this.selectedId = id; this.detail = null; this.clear(); this.error(this.scopeWarning || "");
      this.text("sync", `Reading Task #${id}…`);
      if (updateHash) this.win.location.hash = `workspace/task/${id}`;
      try {
        const response = await this.fetch(`/api/tasks/${id}`, {cache: "no-store"});
        if (!response.ok) throw new Error("unavailable");
        const detail = assuranceModel(await response.json());
        if (sequence !== this.detailSequence) return;
        if (detail.id !== id) throw new Error("wrong target");
        this.detail = detail; this.render(detail);
        this.text("sync", `Task #${id} / ${detail.state} / Current verification: ${detail.verification} / Read at ${new Date().toLocaleTimeString()}. No current-source Gate evaluation.`);
      } catch (_) {
        if (sequence !== this.detailSequence) return;
        this.error(`Task #${id} is unavailable in this server's scope. No records were changed.`);
        this.text("sync", "Source unavailable. Current verification: UNKNOWN.");
      }
    }
    render(model) {
      if (this.doc) this.node("workspace").dataset.empty="false";
      if (this.doc) for (const item of this.node("recent").querySelectorAll("button")) {
        if(Number(item.dataset.taskId)===model.id) item.setAttribute("aria-current","true");
        else item.removeAttribute("aria-current");
      }
      const thread = this.node("thread");
      const request = this.element("article", "", "assurance-message assurance-original");
      request.append(this.element("p", "ORIGINAL REQUEST / harness.task", "assurance-kicker"),
        this.element("p", model.request, "assurance-request-text"));
      const context = this.element("article", "", "assurance-message");
      context.append(this.element("p", `RECORDED STATE / ${model.state}`, "assurance-kicker"),
        this.element("p", model.blockedReason || "No blocking reason recorded. This does not establish that every acceptance criterion passed."));
      thread.replaceChildren(request, context);
      if (model.result.available && model.result.summary) {
        const result = this.element("article", "", "assurance-message");
        result.append(this.element("p", "RECORDED RESULT / NOT A NEW AI ANSWER", "assurance-kicker"),
          this.element("p", model.result.summary),
          this.element("p", model.result.summary_source || "Source not recorded", "assurance-meta"));
        thread.appendChild(result);
      }
      this.node("verdict").replaceChildren(this.element("strong", model.verification),
        this.element("p", model.verificationReason), this.element("p", "Provider cost: NOT_AVAILABLE. This page does not invoke a model.", "assurance-meta"));
      this.list("criteria", model.criteria, "No acceptance criteria recorded. Empty criteria do not mean PASS.");
      this.list("runs", model.runs.map(row =>
        `${row.kind} / ${row.result} / attempt ${row.attempt_number} / ${row.created_at}\n${row.summary || "No summary recorded"}\nSource: ${row.fingerprint || "NOT_RECORDED"}`), "No checks recorded. NOT_RUN is not PASS.");
      this.list("findings", model.findings.map(row =>
        `#${row.finding_id} / ${row.resolved ? "RESOLVED" : "OPEN"} / ${row.severity}\n${row.detail || "No detail recorded"}`), "No findings recorded. This is not proof of defect-free work.");
      this.list("evidence-refs", model.evidence.map(row =>
        `${row.evidence_id} / recorded status: ${row.status}\n${row.artifact_ref || "No artifact reference"}\nSHA256: ${row.artifact_hash || "NOT_RECORDED"}\n${row.created_at || ""}`), "No evidence references recorded. Current verification remains UNKNOWN.");
      this.list("history", model.timeline.map(row =>
        `${row.from_state || "START"} → ${row.to_state} / ${row.timestamp}\n${row.note || ""}`), "No state transitions recorded.");
      if (this.node("query").value.trim()) this.search();
    }
    search() {
      const query = this.node("query").value.trim().toLocaleLowerCase();
      if (!this.detail || !query) {
        this.list("search-results", [], this.detail ? "Enter text to search these records." : "Select and load a task before searching.");
        return;
      }
      const model = this.detail;
      const records = [model.request, model.blockedReason, ...model.criteria,
        ...model.runs.map(row => `${row.kind} ${row.result} ${row.summary || ""}`),
        ...model.findings.map(row => `Finding #${row.finding_id}: ${row.detail || ""}`),
        ...model.evidence.map(row => `${row.evidence_id}: ${row.status} ${row.artifact_ref || ""}`)];
      const matches = records.map(String).filter(value => value.toLocaleLowerCase().includes(query));
      this.list("search-results", matches, "No matching recorded evidence. No AI answer or new verification was generated.");
    }
  }

  class View {
    constructor(doc) { this.doc = doc; }
    node(id) { return this.doc.getElementById(id); }
    text(id, value) { const node = this.node(id); if (node) node.textContent = String(value); }
    status(state, message) {
      this.text("connection-status", state); const node = this.node("connection-status");
      if (node) node.dataset.state = state; this.text("monitor-message", message || "");
    }
    list(id, items, empty) {
      const node = this.node(id); if (!node) return; node.replaceChildren();
      const values = items.length ? items : [{label: empty, detail: ""}];
      values.forEach(value => { const item = this.doc.createElement("li");
        const label = this.doc.createElement("span"); label.textContent = value.label || value;
        item.appendChild(label); if (value.detail) { const detail = this.doc.createElement("small");
          detail.textContent = value.detail; item.appendChild(detail); } node.appendChild(item); });
    }
    render(snapshot, organization, office, syncedAt) {
      const model = monitorModel(snapshot);
      const org = organizationModel(organization);
      const officeView = officeModel(office);
      this.text("session-id", model.sessionId); this.text("session-state", model.sessionState);
      this.text("session-version", model.sessionVersion);
      this.text("project-summary", `${model.project} · ${model.delivery}`);
      const planning = (((snapshot.company || {}).delivery_spine || {}).planning || {});
      this.list("project-clarification-items", (planning.questions || [])
        .filter(question => question && question.severity === "BLOCKING" && question.status === "OPEN")
        .map(question => ({label:`${question.id} v${question.version}`,
          detail:question.question || "질문 내용 없음"})), "열린 차단 질문 없음");
      this.text("goal-summary", model.goal); this.text("roster-count", org.rosterCount);
      this.text("active-employees", org.activeAssignmentCount);
      this.text("header-working", org.activeAssignmentCount);
      this.text("header-available", Math.max(0, org.rosterCount - org.activeAssignmentCount));
      this.text("header-blocked", model.tasks.filter(task => task.state === "BLOCKED").length);
      this.text("header-attention", Math.max(model.attention.length, officeView.humanApprovals) +
        officeView.anomalies.length);
      this.text("last-sync", `최근 동기화 ${syncedAt}`);
      this.text("tasks-active-count", model.tasks.filter(task => ["RUNNING","VERIFYING","REVIEWING"].includes(task.state)).length);
      this.text("tasks-attention-count", model.tasks.filter(task => ["VERIFYING","REVIEWING","FAILED"].includes(task.state)).length);
      this.text("tasks-blocked-count", model.tasks.filter(task => task.state === "BLOCKED").length);
      this.text("tasks-completed-count", model.tasks.filter(task => task.state === "COMPLETED").length);
      const body = this.node("tasks-body"); if (body) { body.replaceChildren();
        model.tasks.forEach(task => { const row = this.doc.createElement("tr"); row.dataset.state = task.state;
          row.tabIndex = 0; row.setAttribute("role", "button");
          row.setAttribute("aria-label", `Task #${task.id} 상세보기`);
          const open = () => root.__officeDetailDrawer && root.__officeDetailDrawer.show(
            {kind:"task", item:{task_id:task.id, zone_id:null}}, row);
          row.addEventListener("click", open); row.addEventListener("keydown", event => {
            if (event.key === "Enter" || event.key === " ") { event.preventDefault(); open(); }
          });
          [task.id, stateLabel(task.state), task.objective, task.provenance].forEach(value => {
            const cell = this.doc.createElement("td"); cell.textContent = String(value); row.appendChild(cell); });
          body.appendChild(row); }); }
      this.list("attention-list", model.attention, "현재 확인할 항목 없음");
      this.list("sources-list", model.sources.map(x => ({label: `${x.name}: ${x.ok ? "정상" : "저하"}`, detail: x.detail})), "원본 상태 정보 없음");
      this.list("projects-list", model.projects, "프로젝트 없음");
      const departments = this.node("departments-list");
      if (departments) { departments.replaceChildren(); org.departments.forEach(department => {
        const card = this.doc.createElement("article"); card.className = "department";
        const title = this.doc.createElement("h3"); title.textContent = department.name;
        card.appendChild(title);
        if (department.humanOnly) { const boundary = this.doc.createElement("p");
          boundary.className = "meta"; boundary.textContent = "사람 전용 권한 영역 · AI 직원 0명";
          card.appendChild(boundary); }
        department.employees.forEach(employee => { const item = this.doc.createElement("div");
          item.className = "employee"; const name = this.doc.createElement("strong");
          name.textContent = employee.name; const titleNode = this.doc.createElement("span");
          titleNode.textContent = employee.title; const status = this.doc.createElement("small");
          status.textContent = employee.status === "ASSIGNED" ? "활성 업무 배정" : "대기 중";
          item.append(name, titleNode, status); card.appendChild(item); });
        departments.appendChild(card); }); }
      this.list("assignments-list", org.assignments, "현재 활성 배정 없음");
      this.text("office-active-employees", officeView.activeEmployees);
      this.text("office-human-approvals", officeView.humanApprovals);
      this.list("office-zones-list", officeView.zones, "오피스 공간 없음");
      this.list("office-employees-list", officeView.employees, "현재 작업 중 직원 없음");
      this.list("office-anomalies-list", officeView.anomalies, "상태 표시 이상 없음");
      if (root.__officeDetailDrawer) root.__officeDetailDrawer.update(snapshot, organization, office);
      if (root.__officeLauncher) root.__officeLauncher.update(office, organization);
      if (root.__operatorAuth) root.__operatorAuth.setContext(
        ((snapshot.company || {}).selected_project || {}).id,
        ((snapshot.company || {}).goal || {}).id);
    }
  }

  class LiveMonitor {
    constructor(options) {
      this.fetch = options.fetch; this.EventSource = options.EventSource;
      this.view = options.view; this.now = options.now || (() => new Date().toISOString());
      this.snapshot = null; this.organization = null; this.office = null;
      this.transportConnected = false; this.resyncPromise = null;
      this.pendingInvalidation = false; this.eventSource = null; this.fetchCount = 0;
    }
    setState(state, message) { if (!STATES.includes(state)) throw new Error("Invalid monitor state"); this.view.status(state, message); }
    async start() {
      this.setState("INITIALIZING", "회사 원본 상태를 불러오는 중");
      await this.requestResync("initial_load"); this.connect();
    }
    connect() {
      this.eventSource = new this.EventSource("/api/events");
      this.eventSource.onopen = () => { this.transportConnected = true; this.setState("RESYNCING", "실시간 연결 완료 · 원본 상태 확인 중"); };
      this.eventSource.onerror = () => { this.transportConnected = false; this.setState("RECONNECTING", "실시간 연결이 끊겼습니다 · 표시 정보가 오래됐을 수 있습니다"); };
      this.eventSource.addEventListener("connected", () => this.requestResync("sse_connected"));
      this.eventSource.addEventListener("snapshot_invalidated", () => this.requestResync("snapshot_invalidated"));
    }
    requestResync(reason) {
      if (this.resyncPromise) { this.pendingInvalidation = true; return this.resyncPromise; }
      this.setState(reason === "initial_load" ? "INITIALIZING" : "RESYNCING", "최신 회사 원본 상태를 불러오는 중");
      this.resyncPromise = this.fetchSnapshot().finally(async () => {
        this.resyncPromise = null;
        if (this.pendingInvalidation) { this.pendingInvalidation = false; await this.requestResync("coalesced_invalidation"); }
      });
      return this.resyncPromise;
    }
    async fetchSnapshot() {
      this.fetchCount += 1;
      try {
        const response = await this.fetch("/api/snapshot", {cache: "no-store"});
        if (!response.ok) throw new Error("Snapshot request failed");
        const snapshot = validateSnapshot(await response.json());
        const organizationResponse = await this.fetch("/api/organization", {cache: "no-store"});
        if (!organizationResponse.ok) throw new Error("Organization request failed");
        const organization = validateOrganization(await organizationResponse.json());
        const officeResponse = await this.fetch("/api/office", {cache: "no-store"});
        if (!officeResponse.ok) throw new Error("Office projection request failed");
        const office = validateOffice(await officeResponse.json());
        if (stable(snapshot.watermark) !== stable(organization.canonical_watermark)) {
          throw new Error("Snapshot and Organization observations do not share a watermark");
        }
        if (stable(snapshot.watermark) !== stable(office.canonical_watermark)) {
          throw new Error("Snapshot and Office observations do not share a watermark");
        }
        if (!office.meta.consistent) throw new Error("Office projection inputs are inconsistent");
        this.snapshot = snapshot; this.organization = organization; this.office = office;
        this.view.render(snapshot, organization, office, this.now());
        const combined = {...snapshot, meta: {...snapshot.meta,
          partial: snapshot.meta.partial || office.meta.partial,
          consistent: snapshot.meta.consistent && office.meta.consistent}};
        const state = displayState(combined, this.transportConnected);
        const reason = !combined.meta.consistent ? `상태 투영 불일치: ${snapshot.meta.consistency_reason || office.meta.consistency_reason}` :
          combined.meta.partial ? `일부 원본 상태를 사용할 수 없습니다` : "회사 상태 동기화 완료";
        this.setState(state, reason);
      } catch (error) {
        this.setState("STALE", error && error.message ? error.message : "회사 상태를 불러올 수 없습니다");
      }
    }
  }

  const api = {STATES, STATE_KO, ZONE_KO, stateLabel, validateSnapshot, validateOrganization, validateOffice, displayState,
    monitorModel, organizationModel, officeModel, officeSelectionDetail,
    loadOffice2DRendererScript,
    OfficeDetailDrawer, OfficeLauncher, ShellNavigation, OperatorAuthClient, assuranceModel, AssuranceWorkspace, VerificationWorkspace, BrainWorkspace, snapshotChanges, usdMicros, verificationPresentation, reviewPrerequisites, connectionPresentation, View, LiveMonitor};
  root.LiveMonitorApp = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (root.document && root.fetch && root.EventSource) {
    root.addEventListener("DOMContentLoaded", async () => {
      let customerMode=false;
      try{customerMode=(await (await root.fetch("/api/health",{cache:"no-store"})).json()).customer_workspace===true;}catch(_){}
      root.__officeDetailDrawer = new OfficeDetailDrawer({document: root.document,
        fetch: root.fetch.bind(root)});
      root.__officeLauncher = new OfficeLauncher({document: root.document, window: root, autoOpen: !customerMode,
        onSelect: selection => root.__officeDetailDrawer.show(selection)});
      root.__shellNavigation = new ShellNavigation({document: root.document,
        launcher: root.__officeLauncher});
      root.__assuranceWorkspace = new AssuranceWorkspace({document: root.document,
        fetch: root.fetch.bind(root), window: root, customerMode});
      const openWorkspaceHash = () => {
        if (!/^#workspace(?:\/|$)/.test(root.location.hash)) return;
        root.__shellNavigation.activate("assurance");
        const id = root.__assuranceWorkspace.hashTask();
        if (id === null || id !== root.__assuranceWorkspace.selectedId) {
          root.__assuranceWorkspace.enter();
        }
      };
      root.addEventListener("hashchange", openWorkspaceHash);
      if (!root.location.hash) root.location.hash = "workspace";
      openWorkspaceHash();
      root.__operatorAuth = new OperatorAuthClient({document: root.document,
        fetch: root.fetch.bind(root), crypto: root.crypto,
        onMutation: result => {
          if (root.__liveMonitor) root.__liveMonitor.requestResync("command_applied");
          if (result && Number.isSafeInteger(result.task_id)) {
            root.__shellNavigation.activate("assurance");
            root.__assuranceWorkspace.openTask(result.task_id, true);
          }
        }});
      if(customerMode)root.__verificationWorkspace=new VerificationWorkspace({document:root.document,
        fetch:root.fetch.bind(root),operator:root.__operatorAuth,workspace:root.__assuranceWorkspace,window:root});
      root.__brainWorkspace=new BrainWorkspace({document:root.document,fetch:root.fetch.bind(root),window:root});
      await root.__operatorAuth.readback();
      if(customerMode){await root.__verificationWorkspace.enter();return;}
      root.__officeDiagnostics = options => root.__officeLauncher.diagnostics(options || {});
      const monitor = new LiveMonitor({fetch: root.fetch.bind(root), EventSource: root.EventSource,
        view: new View(root.document)}); monitor.start(); root.__liveMonitor = monitor;
    });
  }
})(typeof globalThis !== "undefined" ? globalThis : this);
