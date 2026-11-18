"""Bounded browser evidence for existing Project/Task/Artifact workflows.

This module does not decide delivery or create a second QA lifecycle. It runs
one test-owned application and Chromium session, then freezes the observed
render, interaction, responsive, and accessibility evidence for canonical
Company/Harness consumers.
"""
from __future__ import annotations

try:
    import fcntl
except ImportError:
    fcntl = None
import hashlib
import json
import os
import re
import signal
import socket
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path


class BrowserQAError(ValueError):
    pass


VIEWPORTS = {
    "DESKTOP": (1440, 900),
    "LAPTOP": (1280, 800),
    "MOBILE": (390, 844),
    "SMALL_MOBILE": (360, 800),
}
STATES = frozenset({
    "NORMAL", "LOADING", "EMPTY", "ERROR", "VALIDATION_ERROR",
    "DISABLED", "MODAL", "MENU", "SUCCESS",
})
DIMENSIONS = frozenset({
    "FUNCTIONAL", "VISUAL", "UX", "RESPONSIVE", "ACCESSIBILITY",
})


def _canonical(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _within(path: Path, parent: Path) -> bool:
    return path.resolve().is_relative_to(parent.resolve())


def validate_plan(plan: dict) -> dict:
    """Validate bounded, exact-version browser instructions before execution."""
    if not isinstance(plan, dict) or set(plan) != {
            "project_id", "implementation_link_id", "implementation_sha256",
            "design_link_id", "required_dimensions", "captures"}:
        raise BrowserQAError("BROWSER_PLAN_INVALID_FIELDS")
    if not isinstance(plan["project_id"], int) or plan["project_id"] < 1:
        raise BrowserQAError("BROWSER_PLAN_PROJECT_REQUIRED")
    for key in ("implementation_link_id", "implementation_sha256", "design_link_id"):
        if not isinstance(plan[key], str) or not plan[key].strip():
            raise BrowserQAError(f"BROWSER_PLAN_{key.upper()}_REQUIRED")
    if (not isinstance(plan["required_dimensions"], list) or
            not plan["required_dimensions"] or
            len(set(plan["required_dimensions"])) != len(plan["required_dimensions"]) or
            not set(plan["required_dimensions"]) <= DIMENSIONS):
        raise BrowserQAError("BROWSER_PLAN_DIMENSIONS_INVALID")
    captures = plan["captures"]
    if not isinstance(captures, list) or not 1 <= len(captures) <= 32:
        raise BrowserQAError("BROWSER_PLAN_CAPTURE_COUNT_INVALID")
    normalized = []
    keys = set()
    for item in captures:
        required_fields = {"route", "screen", "state", "viewport", "ready_selector",
                           "required_visible", "actions"}
        if (not isinstance(item, dict) or not required_fields <= set(item) or
                not set(item) <= required_fields | {"focus_selector", "expected_http_errors"}):
            raise BrowserQAError("BROWSER_CAPTURE_INVALID_FIELDS")
        route = item["route"]
        if (not isinstance(route, str) or not route.startswith("/") or
                route.startswith("//") or len(route) > 500 or "\\" in route):
            raise BrowserQAError("BROWSER_CAPTURE_ROUTE_INVALID")
        if (not isinstance(item["screen"], str) or not item["screen"].strip() or
                len(item["screen"]) > 100 or item["state"] not in STATES):
            raise BrowserQAError("BROWSER_CAPTURE_TARGET_INVALID")
        viewport = item["viewport"]
        if viewport not in VIEWPORTS:
            raise BrowserQAError("BROWSER_CAPTURE_VIEWPORT_INVALID")
        target = (item["screen"], item["state"], viewport)
        if target in keys:
            raise BrowserQAError("BROWSER_CAPTURE_DUPLICATE_TARGET")
        keys.add(target)
        ready = item["ready_selector"]
        if ready is not None and (not isinstance(ready, str) or not ready or len(ready) > 200):
            raise BrowserQAError("BROWSER_CAPTURE_READY_SELECTOR_INVALID")
        visible = item["required_visible"]
        if (not isinstance(visible, list) or len(visible) > 30 or
                any(not isinstance(selector, str) or not selector or len(selector) > 200
                    for selector in visible)):
            raise BrowserQAError("BROWSER_CAPTURE_VISIBLE_INVALID")
        focus_selector = item.get("focus_selector")
        if focus_selector is not None and (
                not isinstance(focus_selector, str) or not focus_selector or
                len(focus_selector) > 200):
            raise BrowserQAError("BROWSER_CAPTURE_FOCUS_SELECTOR_INVALID")
        actions = item["actions"]
        if not isinstance(actions, list) or len(actions) > 20:
            raise BrowserQAError("BROWSER_CAPTURE_ACTIONS_INVALID")
        for action in actions:
            if (not isinstance(action, dict) or
                    action.get("kind") not in {"click", "fill", "press"} or
                    not isinstance(action.get("selector"), str) or
                    not action["selector"] or len(action["selector"]) > 200 or
                    set(action) != ({"kind", "selector"} if action["kind"] == "click"
                                    else {"kind", "selector", "value"}) or
                    (action["kind"] != "click" and
                     (not isinstance(action["value"], str) or len(action["value"]) > 1000))):
                raise BrowserQAError("BROWSER_CAPTURE_ACTION_INVALID")
        expected_errors = item.get("expected_http_errors", [])
        if (not isinstance(expected_errors, list) or len(expected_errors) > 3 or
                (expected_errors and item["state"] not in {"ERROR", "VALIDATION_ERROR"})):
            raise BrowserQAError("BROWSER_EXPECTED_HTTP_ERRORS_INVALID")
        identities = set()
        for error in expected_errors:
            if (not isinstance(error, dict) or set(error) != {"method", "path", "status", "count"} or
                    error["method"] not in {"GET", "POST", "PATCH"} or
                    not isinstance(error["path"], str) or
                    not re.fullmatch(r"/[A-Za-z0-9_/-]{1,180}", error["path"]) or
                    "//" in error["path"] or
                    type(error["status"]) is not int or error["status"] not in {400, 401, 403, 404, 409, 422, 503} or
                    type(error["count"]) is not int or not 1 <= error["count"] <= 3):
                raise BrowserQAError("BROWSER_EXPECTED_HTTP_ERRORS_INVALID")
            identity = (error["method"], error["path"], error["status"])
            if identity in identities:
                raise BrowserQAError("BROWSER_EXPECTED_HTTP_ERRORS_INVALID")
            identities.add(identity)
        normalized.append({**item, "focus_selector": focus_selector,
                           "viewport": {"name": viewport,
                         "width": VIEWPORTS[viewport][0],
                         "height": VIEWPORTS[viewport][1]}})
    return {**plan, "captures": normalized}


def _port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _app_ready(base_url: str, process: subprocess.Popen, *, timeout: float = 20) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process.poll() is not None:
            return False
        try:
            with urllib.request.urlopen(base_url, timeout=1) as response:
                if response.status < 400:
                    return True
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            pass
        time.sleep(0.1)
    return False


def _stop(process: subprocess.Popen) -> None:
    try:
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait(timeout=5)
    except ProcessLookupError:
        pass


def _capture_process(argv: list[str], *, root: Path, env: dict) -> subprocess.CompletedProcess:
    """Bound the Node/Chromium process group, including timeout cleanup."""
    try:
        process = subprocess.Popen(
            argv, cwd=root, env=env, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            start_new_session=True)
    except OSError as exc:
        raise BrowserQAError("BROWSER_RUNTIME_START_FAILED") from exc
    try:
        stdout, stderr = process.communicate(timeout=180)
    except subprocess.TimeoutExpired as exc:
        _stop(process)
        process.communicate()
        raise BrowserQAError("BROWSER_CAPTURE_TIMEOUT") from exc
    return subprocess.CompletedProcess(argv, process.returncode, stdout, stderr)


def _project_qa_assignment(root: Path, app_root: Path, *, project_id: int,
                           qa_task_id: int, assignment_id: str,
                           fingerprint: str, active_required: bool) -> dict:
    """Resolve a browser producer from canonical Task/Unit/Assignment state."""
    from .adapters.engineering import (
        harness_db, harness_durable as durable,
        harness_execution_authority as execution_authority,
        harness_source_root as source_root, harness_tasks as tasks)

    with harness_db.connect_readonly(root) as conn:
        task = tasks.resolve_task(conn, qa_task_id)
        binding = tasks.validation(task)
        if (binding.get("project_id") != project_id or
                source_root.for_task(conn, root, qa_task_id) != app_root):
            raise BrowserQAError("BROWSER_QA_TASK_SOURCE_MISMATCH")
        assignment = next((item for item in durable.list_runtime_assignments(root=root)
                           if item.get("assignment_id") == assignment_id), None)
        if (assignment is None or assignment.get("task_id") != qa_task_id or
                assignment.get("role") not in {"WORKER", "ROOT"} or
                (assignment.get("role") == "ROOT" and
                 assignment.get("agent_manifest_id") != "test-engineer") or
                assignment.get("project_source_root") != str(app_root) or
                assignment.get("project_source_start_fingerprint") != fingerprint):
            raise BrowserQAError("BROWSER_QA_PRODUCER_MISMATCH")
        unit = durable.load_unit(assignment["execution_unit_id"], root=root)
        if (int(unit.get("task_id", -1)) != qa_task_id or
                unit.get("id") != assignment["execution_unit_id"]):
            raise BrowserQAError("BROWSER_QA_PRODUCER_MISMATCH")
        if active_required:
            claim = execution_authority.claim(conn, unit["claim_id"])
            if (claim["released_at"] is not None or
                    assignment.get("lifecycle") != durable.RUNTIME_ACTIVE or
                    durable.runtime_assignment_liveness(assignment).verdict != durable.ALIVE):
                raise BrowserQAError("BROWSER_QA_PRODUCER_NOT_ACTIVE")
        elif assignment.get("lifecycle") == durable.RUNTIME_ENDED:
            if (assignment.get("terminal_status") != "COMPLETED" or
                    assignment.get("project_source_end_fingerprint") != fingerprint):
                raise BrowserQAError("BROWSER_QA_PRODUCER_STALE")
        elif (assignment.get("lifecycle") != durable.RUNTIME_ACTIVE or
              durable.runtime_assignment_liveness(assignment).verdict != durable.ALIVE):
            raise BrowserQAError("BROWSER_QA_PRODUCER_NOT_ACTIVE")
        return assignment


def capture_browser(root: Path, *, app_root: Path, start_argv: list[str],
                    plan: dict, node: str = "node",
                    qa_task_id: int | None = None,
                    producer_assignment_id: str | None = None,
                    startup_timeout: float = 20) -> dict:
    """Start a local app, capture all planned screens in one Chromium, stop it.

    Mutable output is unique and test-owned under ``_workspace/browser-qa``.
    The source/app itself is never rewritten. A host-wide advisory lock keeps
    the mini PC at one browser QA execution by default.
    """
    if fcntl is None:
        raise BrowserQAError('POSIX_BROWSER_QA_LOCK_UNAVAILABLE')
    root, app_root = Path(root).resolve(), Path(app_root).resolve()
    if not app_root.is_dir():
        raise BrowserQAError("BROWSER_APP_ROOT_OUTSIDE_WORKSPACE")
    if (not isinstance(start_argv, list) or not 1 <= len(start_argv) <= 20 or
            not all(isinstance(arg, str) and arg and len(arg) < 1000
                    for arg in start_argv) or
            not any("{port}" in arg for arg in start_argv)):
        raise BrowserQAError("BROWSER_START_COMMAND_INVALID")
    normalized = validate_plan(plan)
    from . import db as company_db
    from .project_source import source_identity, ProjectSourceError
    with company_db.connect(root) as company_conn:
        source_bound = company_conn.execute(
            "SELECT 1 FROM project_source_bindings WHERE project_id=?",
            (normalized["project_id"],),
        ).fetchone() is not None
        if source_bound or app_root != root:
            try:
                bound = source_identity(company_conn, root, normalized["project_id"])
            except ProjectSourceError as exc:
                raise BrowserQAError("BROWSER_PROJECT_SOURCE_UNAVAILABLE") from exc
            if bound["source_root"] != str(app_root):
                raise BrowserQAError("BROWSER_PROJECT_SOURCE_MISMATCH")
    if not 0 < startup_timeout <= 60:
        raise BrowserQAError("BROWSER_STARTUP_TIMEOUT_INVALID")
    if app_root != root:
        if (not isinstance(qa_task_id, int) or qa_task_id < 1 or
                not isinstance(producer_assignment_id, str)):
            raise BrowserQAError("BROWSER_QA_PRODUCER_REQUIRED")
        from .adapters.engineering import harness_fingerprint
        _project_qa_assignment(
            root, app_root, project_id=normalized["project_id"],
            qa_task_id=qa_task_id, assignment_id=producer_assignment_id,
            fingerprint=harness_fingerprint.worktree_fingerprint(
                app_root, project_source=True), active_required=True)
    store = root / "_workspace" / "browser-qa"
    store.mkdir(parents=True, exist_ok=True)
    lock_path = store / "execution.lock"
    script = root / "tests" / "browser" / "quality_capture.cjs"
    if not script.is_file():
        raise BrowserQAError("BROWSER_RUNNER_MISSING")
    with lock_path.open("a+b") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise BrowserQAError("BROWSER_QA_BUSY") from exc
        from .adapters.engineering import harness_fingerprint
        source_before = harness_fingerprint.worktree_fingerprint(
            app_root, project_source=app_root != root)
        port = _port()
        run_id = "bqa_" + uuid.uuid4().hex
        run_dir = store / "runs" / run_id
        run_dir.mkdir(parents=True, mode=0o700)
        runtime_plan = {**normalized, "base_url": f"http://127.0.0.1:{port}"}
        plan_path = run_dir / "browser-plan.json"
        plan_path.write_bytes(_canonical(runtime_plan))
        app_log_path = run_dir / "app.log"
        args = [arg.replace("{port}", str(port)) for arg in start_argv]
        app_env = {key: value for key, value in os.environ.items()
                   if key in {"PATH", "HOME", "LANG", "LC_ALL", "PYTHONPATH", "NODE_PATH"}}
        app_env["PORT"] = str(port)
        with app_log_path.open("wb") as app_log:
            try:
                app = subprocess.Popen(args, cwd=app_root, env=app_env,
                                       stdin=subprocess.DEVNULL,
                                       stdout=app_log, stderr=subprocess.STDOUT,
                                       start_new_session=True)
            except OSError as exc:
                raise BrowserQAError("BROWSER_APP_START_FAILED") from exc
            try:
                if not _app_ready(runtime_plan["base_url"], app,
                                  timeout=startup_timeout):
                    raise BrowserQAError("BROWSER_APP_START_TIMEOUT")
                browser_env = {key: value for key, value in os.environ.items()
                               if key in {"PATH", "HOME", "LANG", "LC_ALL",
                                          "PLAYWRIGHT_BROWSERS_PATH"}}
                completed = _capture_process(
                    [node, str(script), str(plan_path), str(run_dir)],
                    root=root, env=browser_env)
                if completed.returncode != 0:
                    raise BrowserQAError("BROWSER_CAPTURE_FAILED: "
                                         + completed.stderr[-600:])
            finally:
                _stop(app)
        source_after = harness_fingerprint.worktree_fingerprint(
            app_root, project_source=app_root != root)
        if source_after != source_before:
            raise BrowserQAError("BROWSER_APP_SOURCE_CHANGED_DURING_CAPTURE")
        result_path = run_dir / "browser-result.json"
        if not result_path.is_file():
            raise BrowserQAError("BROWSER_RESULT_MISSING")
        evidence = {
            "schema_version": 1, "run_id": run_id,
            "project_id": plan["project_id"],
            "implementation_link_id": plan["implementation_link_id"],
            "implementation_sha256": plan["implementation_sha256"],
            "design_link_id": plan["design_link_id"],
            "app_source_fingerprint": source_before,
            "app_source_root": str(app_root),
            "plan_sha256": _sha(plan_path.read_bytes()),
            "result_sha256": _sha(result_path.read_bytes()),
        }
        if app_root != root:
            evidence["qa_task_id"] = qa_task_id
            evidence["producer_assignment_id"] = producer_assignment_id
        evidence_path = run_dir / "evidence.json"
        evidence_path.write_bytes(_canonical(evidence))
        verified = verify_browser_evidence(root, evidence_path,
                                           project_id=plan["project_id"],
                                           implementation_link_id=plan["implementation_link_id"],
                                           implementation_sha256=plan["implementation_sha256"])
        return {"evidence_path": str(evidence_path), **verified}


def verify_browser_evidence(root: Path, evidence_path: Path, *,
                            project_id: int,
                            implementation_link_id: str,
                            implementation_sha256: str,
                            require_current_source: bool = False) -> dict:
    """Fail closed if any screenshot, result, plan, or target identity changed."""
    root, path = Path(root).resolve(), Path(evidence_path)
    runs = root / "_workspace" / "browser-qa" / "runs"
    if (path.is_symlink() or not _within(path, runs) or
            path.name != "evidence.json" or not path.is_file()):
        raise BrowserQAError("BROWSER_EVIDENCE_PATH_INVALID")
    try:
        evidence = json.loads(path.read_bytes())
        run_dir = path.parent
        plan_path = run_dir / "browser-plan.json"
        result_path = run_dir / "browser-result.json"
        if any(item.is_symlink() for item in (plan_path, result_path)):
            raise BrowserQAError("BROWSER_EVIDENCE_SYMLINK")
        plan_bytes, result_bytes = plan_path.read_bytes(), result_path.read_bytes()
        plan, result = json.loads(plan_bytes), json.loads(result_bytes)
        if (evidence["project_id"] != project_id or
                plan["project_id"] != project_id or
                evidence["implementation_link_id"] != implementation_link_id or
                evidence["implementation_sha256"] != implementation_sha256 or
                not isinstance(evidence.get("app_source_fingerprint"), str) or
                len(evidence["app_source_fingerprint"]) != 64 or
                evidence["plan_sha256"] != _sha(plan_bytes) or
                evidence["result_sha256"] != _sha(result_bytes) or
                result["plan_sha256"] != evidence["plan_sha256"] or
                evidence["run_id"] != run_dir.name or
                plan["implementation_link_id"] != implementation_link_id or
                plan["implementation_sha256"] != implementation_sha256 or
                len(result["captures"]) != len(plan["captures"])):
            raise BrowserQAError("BROWSER_EVIDENCE_TARGET_OR_HASH_MISMATCH")
        if require_current_source:
            from .adapters.engineering import harness_fingerprint
            app_source = Path(evidence.get("app_source_root") or root).resolve()
            from . import db as company_db
            from .project_source import source_identity, ProjectSourceError
            with company_db.connect(root) as company_conn:
                source_bound = company_conn.execute(
                    "SELECT 1 FROM project_source_bindings WHERE project_id=?",
                    (project_id,),
                ).fetchone() is not None
                if source_bound or app_source != root:
                    try:
                        binding = source_identity(company_conn, root, project_id)
                    except ProjectSourceError as exc:
                        raise BrowserQAError("BROWSER_PROJECT_SOURCE_UNAVAILABLE") from exc
                    if binding["source_root"] != str(app_source):
                        raise BrowserQAError("BROWSER_PROJECT_SOURCE_MISMATCH")
            if (harness_fingerprint.worktree_fingerprint(
                    app_source, project_source=app_source != root) !=
                    evidence["app_source_fingerprint"]):
                raise BrowserQAError("BROWSER_APP_SOURCE_STALE")
        for expected, capture in zip(plan["captures"], result["captures"]):
            if (capture["route"] != expected["route"] or
                    capture["screen"] != expected["screen"] or
                    capture["state"] != expected["state"] or
                    capture["viewport"] != expected["viewport"]):
                raise BrowserQAError("BROWSER_CAPTURE_TARGET_MISMATCH")
            if "screenshot" not in capture:
                continue
            screenshot = run_dir / capture["screenshot"]
            if (screenshot.is_symlink() or screenshot.parent != run_dir or
                    not screenshot.is_file() or
                    _sha(screenshot.read_bytes()) != capture["screenshot_sha256"]):
                raise BrowserQAError("BROWSER_SCREENSHOT_HASH_MISMATCH")
        return {"evidence": evidence, "plan": plan, "result": result,
                "evidence_sha256": _sha(path.read_bytes())}
    except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
        if isinstance(exc, BrowserQAError):
            raise
        raise BrowserQAError("BROWSER_EVIDENCE_UNREADABLE") from exc


def register_browser_report(conn, harness_conn, root: Path, *,
                            project_id: int, qa_task_id: int,
                            evidence_path: Path) -> dict:
    """Version one real browser run via the existing Company Artifact index.

    A BrowserQAReport can record a failed run; it is evidence, never a PASS.
    The QA Task must declare the exact implementation and design inputs.
    """
    from . import contracts
    from .delivery_spine import (DeliverySpineError, artifact_link,
                                 link_artifact, project_request)
    from .orchestrator import Orchestrator
    from .adapters.engineering import harness_tasks as tasks

    request = project_request(conn, project_id)
    verified = verify_browser_evidence_header(Path(root), Path(evidence_path))
    header = verified["evidence"]
    if header["project_id"] != project_id:
        raise BrowserQAError("BROWSER_REPORT_CROSS_PROJECT")
    implementation = artifact_link(conn, root, header["implementation_link_id"])
    plan = verified["plan"]
    if set(plan["required_dimensions"]) != set(
            request["contract"].get("required_quality_dimensions", [])):
        raise BrowserQAError("BROWSER_REPORT_QUALITY_CONTRACT_MISMATCH")
    design = artifact_link(conn, root, plan["design_link_id"])
    if (implementation["project_id"] != project_id or
            design["project_id"] != project_id or
            implementation["artifact_sha256"] != header["implementation_sha256"]):
        raise BrowserQAError("BROWSER_REPORT_INPUT_MISMATCH")
    # A caller's plan cannot merely *name* an implementation version while
    # serving unrelated bytes. The existing EngineeringResult fingerprint is
    # the canonical source identity; bind it to the independently measured
    # worktree that launched the real app.
    implementation_row = conn.execute(
        "SELECT payload FROM artifacts WHERE artifact_id=? AND project_id=?",
        (implementation["artifact_id"], project_id),
    ).fetchone()
    if (implementation["logical_kind"] != contracts.ENGINEERING_RESULT or
            implementation_row is None or
            json.loads(implementation_row["payload"]).get("fingerprint") !=
            header.get("app_source_fingerprint")):
        raise BrowserQAError("BROWSER_APP_SOURCE_ARTIFACT_MISMATCH")
    verified = verify_browser_evidence(
        root, evidence_path, project_id=project_id,
        implementation_link_id=implementation["link_id"],
        implementation_sha256=implementation["artifact_sha256"],
        require_current_source=True)
    work = conn.execute(
        "SELECT required_capability,expected_artifact_kind FROM"
        " project_work_requests WHERE task_id=? AND project_id=?",
        (qa_task_id, project_id),
    ).fetchone()
    task = harness_conn.execute("SELECT * FROM tasks WHERE id=?",
                                (qa_task_id,)).fetchone()
    if (work is None or task is None or
            work["required_capability"] != "test.run" or
            work["expected_artifact_kind"] != contracts.BROWSER_QA_REPORT or
            not {implementation["link_id"], design["link_id"]} <=
            set(tasks.validation(task).get("artifact_refs", []))):
        raise BrowserQAError("BROWSER_REPORT_QA_TASK_BINDING_MISMATCH")
    producer_assignment_id = None
    if header["app_source_root"] != str(Path(root).resolve()):
        if header.get("qa_task_id") != qa_task_id:
            raise BrowserQAError("BROWSER_QA_PRODUCER_MISMATCH")
        producer_assignment_id = header.get("producer_assignment_id")
        if not isinstance(producer_assignment_id, str):
            raise BrowserQAError("BROWSER_QA_PRODUCER_REQUIRED")
        _project_qa_assignment(
            Path(root).resolve(), Path(header["app_source_root"]).resolve(),
            project_id=project_id, qa_task_id=qa_task_id,
            assignment_id=producer_assignment_id,
            fingerprint=header["app_source_fingerprint"], active_required=False)
    payload = Orchestrator(conn).save_artifact(
        project_id, contracts.BROWSER_QA_REPORT,
        implementation_link_id=implementation["link_id"],
        implementation_sha256=implementation["artifact_sha256"],
        design_link_id=design["link_id"],
        evidence_path=str(Path(evidence_path).resolve()),
        evidence_sha256=verified["evidence_sha256"],
        required_dimensions=plan["required_dimensions"],
    )
    try:
        linked = link_artifact(
            conn, harness_conn, root, project_id=project_id,
            logical_kind=contracts.BROWSER_QA_REPORT, origin="COMPANY",
            artifact_id=payload["artifact_id"], producer_task_id=qa_task_id,
            producer_assignment_id=producer_assignment_id)
    except DeliverySpineError as exc:
        raise BrowserQAError("BROWSER_REPORT_LINK_FAILED") from exc
    # Deterministic browser failures are real QA findings, independent of
    # whether the later subjective Reviewer agrees. Only required dimensions
    # create delivery-blocking Findings; the report still retains every raw
    # observation for future review.
    for capture in verified["result"]["captures"]:
        label = (f"{capture['screen']} / {capture['viewport']['name']} / "
                 f"{capture['state']}")
        checks = (
            ("FUNCTIONAL", "functional_pass", capture.get("errors", [])),
            ("RESPONSIVE", "responsive_pass", capture.get("layout", {})),
            ("ACCESSIBILITY", "accessibility_pass",
             capture.get("accessibility", {}).get("violations", [])),
        )
        for dimension, field, detail in checks:
            if dimension not in plan["required_dimensions"] or capture.get(field) is True:
                continue
            reason = f"{dimension} browser QA failed: {label}"
            evidence = _canonical({
                "kind": "BROWSER_DETERMINISTIC_QA_FAIL",
                "dimension": dimension,
                "implementation_link_id": implementation["link_id"],
                "report_link_id": linked["link_id"],
                "evidence_sha256": verified["evidence_sha256"],
                "screenshot_sha256": capture.get("screenshot_sha256"),
                "screen": capture["screen"], "viewport": capture["viewport"],
                "state": capture["state"], "observed": detail,
            }).decode("utf-8")
            existing = harness_conn.execute(
                "SELECT id FROM findings WHERE task_id=? AND evidence=?",
                (implementation["producer_task_id"], evidence),
            ).fetchone()
            if existing is None:
                tasks.add_finding(harness_conn,
                                  int(implementation["producer_task_id"]),
                                  "acceptance", "major", reason,
                                  evidence=evidence)
    return linked


def verify_browser_evidence_header(root: Path, evidence_path: Path) -> dict:
    """Read only identity fields before the full expected-target verification."""
    root, path = Path(root).resolve(), Path(evidence_path)
    runs = root / "_workspace" / "browser-qa" / "runs"
    if (path.is_symlink() or not _within(path, runs) or
            path.name != "evidence.json" or not path.is_file()):
        raise BrowserQAError("BROWSER_EVIDENCE_PATH_INVALID")
    try:
        evidence = json.loads(path.read_bytes())
        plan = json.loads((path.parent / "browser-plan.json").read_bytes())
        return {"evidence": evidence, "plan": plan}
    except (OSError, ValueError, TypeError) as exc:
        raise BrowserQAError("BROWSER_EVIDENCE_UNREADABLE") from exc


def browser_report(conn, root: Path, link_id: str, *,
                   require_current_source: bool = False) -> dict:
    """Read and revalidate the exact linked BrowserQAReport and PNG bytes."""
    from . import contracts
    from .delivery_spine import artifact_link

    link = artifact_link(conn, root, link_id)
    if link["logical_kind"] != contracts.BROWSER_QA_REPORT or link["origin"] != "COMPANY":
        raise BrowserQAError("BROWSER_REPORT_KIND_INVALID")
    row = conn.execute("SELECT payload FROM artifacts WHERE artifact_id=?"
                       " AND project_id=?", (link["artifact_id"],
                                              link["project_id"])).fetchone()
    if row is None:
        raise BrowserQAError("BROWSER_REPORT_MISSING")
    payload = json.loads(row["payload"])
    verified = verify_browser_evidence(
        root, Path(payload["evidence_path"]), project_id=link["project_id"],
        implementation_link_id=payload["implementation_link_id"],
        implementation_sha256=payload["implementation_sha256"],
        require_current_source=require_current_source)
    if (verified["evidence_sha256"] != payload["evidence_sha256"] or
            verified["plan"]["design_link_id"] != payload["design_link_id"] or
            verified["plan"]["required_dimensions"] !=
            payload["required_dimensions"]):
        raise BrowserQAError("BROWSER_REPORT_EVIDENCE_STALE")
    return {"link": link, "payload": payload, **verified}


def quality_delivery_reasons(conn, harness_conn, root: Path,
                             project_id: int) -> list[str]:
    """Additional Phase 2 predicates consumed by the existing Company Gate.

    This is read-only. The current report, screenshot bytes, implementation,
    DesignSpec, deterministic checks, and separately governed perspectives
    must all still match at the transition boundary.
    """
    from . import contracts
    from .delivery_spine import (DeliverySpineError, _review_current,
                                 artifact_link, project_request)
    from .adapters.engineering import harness_gate
    from .adapters.engineering import harness_tasks as tasks

    required = project_request(conn, project_id)["contract"].get(
        "required_quality_dimensions", [])
    if not required:
        return []
    row = conn.execute(
        "SELECT link_id FROM project_artifact_links WHERE project_id=?"
        " AND logical_kind=? ORDER BY version DESC LIMIT 1",
        (project_id, contracts.BROWSER_QA_REPORT),
    ).fetchone()
    if row is None:
        return ["BROWSER_QA_REPORT_MISSING"]
    try:
        report = browser_report(conn, root, row["link_id"],
                                require_current_source=True)
        payload, plan, captures = (report["payload"], report["plan"],
                                   report["result"]["captures"])
        implementation = artifact_link(conn, root,
                                       payload["implementation_link_id"])
        design = artifact_link(conn, root, payload["design_link_id"])
    except (BrowserQAError, DeliverySpineError, KeyError, IndexError,
            TypeError, ValueError) as exc:
        return [f"BROWSER_QA_REPORT_STALE: {exc}"]
    reasons = []
    if set(required) != set(plan["required_dimensions"]):
        reasons.append("BROWSER_QA_DIMENSIONS_MISMATCH")
    if (implementation["project_id"] != project_id or
            design["project_id"] != project_id or
            implementation["artifact_sha256"] !=
            payload["implementation_sha256"] or
            "".join(c for c in design["logical_kind"].upper() if c.isalnum()) !=
            "".join(c for c in contracts.DESIGN_SPEC.upper() if c.isalnum())):
        reasons.append("BROWSER_QA_INPUT_IDENTITY_MISMATCH")
    for linked in (implementation, design):
        latest = conn.execute(
            "SELECT link_id FROM project_artifact_links WHERE project_id=?"
            " AND logical_kind=? ORDER BY version DESC LIMIT 1",
            (project_id, linked["logical_kind"]),
        ).fetchone()
        if latest is None or latest["link_id"] != linked["link_id"]:
            reasons.append(f"BROWSER_QA_INPUT_VERSION_STALE: {linked['logical_kind']}")
    if ("DESKTOP" not in {item["viewport"]["name"] for item in captures} or
            "MOBILE" not in {item["viewport"]["name"] for item in captures}):
        reasons.append("BROWSER_QA_DESKTOP_OR_MOBILE_MISSING")
    design_row = conn.execute(
        "SELECT payload FROM artifacts WHERE project_id=? AND artifact_id=?",
        (project_id, design["artifact_id"]),
    ).fetchone()
    if design_row is None and design["origin"] == "SUPERVISOR_HANDOFF":
        # artifact_link above verified the exact handoff content digest and
        # producer provenance. DesignSpec v3 is a Supervisor handoff, not a
        # Company artifacts row; use that verified body's screen contract.
        try:
            handoff = json.loads(Path(design["handoff_path"]).read_text(encoding="utf-8"))
            matches = [item for item in handoff.get("artifacts", [])
                       if item.get("artifact_id") == design["artifact_id"]]
            design_body = matches[0]["body"] if len(matches) == 1 else None
        except (OSError, ValueError, KeyError, TypeError):
            design_body = None
    elif design_row is not None:
        design_body = json.loads(design_row["payload"])
    else:
        design_body = None
    if design_body is None:
        reasons.append("BROWSER_QA_DESIGN_SPEC_MISSING")
    else:
        required_screens = {item for item in design_body.get("screens", [])
                            if isinstance(item, str)}
        required_screens |= {item["screen_id"] for item in
                            design_body.get("screen_specs", [])
                            if isinstance(item, dict) and "screen_id" in item}
        rendered = {item["screen"] for item in captures}
        for screen in sorted(required_screens - rendered):
            reasons.append(f"BROWSER_QA_SCREEN_NOT_RENDERED: {screen}")
        state_map = {"default": "NORMAL", "loading": "LOADING",
                     "empty": "EMPTY", "error": "ERROR", "success": "SUCCESS"}
        rendered_states = {(item["screen"], item["state"]) for item in captures}
        for spec in design_body.get("screen_specs", []):
            if not isinstance(spec, dict):
                continue
            for state in spec.get("states", []):
                target = (spec.get("screen_id"), state_map.get(str(state).lower(),
                                                                 str(state).upper()))
                if target not in rendered_states:
                    reasons.append(f"BROWSER_QA_STATE_NOT_RENDERED: "
                                   f"{target[0]} / {target[1]}")
    for capture in captures:
        label = (f"{capture['screen']} / {capture['viewport']['name']} / "
                 f"{capture['state']}")
        if "screenshot_sha256" not in capture:
            reasons.append(f"BROWSER_QA_RENDER_FAILED: {label}")
            continue
        for dimension, field in (("FUNCTIONAL", "functional_pass"),
                                 ("RESPONSIVE", "responsive_pass"),
                                 ("ACCESSIBILITY", "accessibility_pass")):
            if dimension in required and capture.get(field) is not True:
                reasons.append(f"{dimension}_QA_FAILED: {label}")
    reviews = conn.execute(
        "SELECT review_task_id FROM project_artifact_reviews WHERE link_id=?",
        (row["link_id"],),
    ).fetchall()
    for dimension in required:
        if dimension == "FUNCTIONAL":
            continue
        current = False
        for review in reviews:
            review_task_id = review["review_task_id"]
            review_task = harness_conn.execute(
                "SELECT * FROM tasks WHERE id=?", (review_task_id,)).fetchone()
            if (review_task is not None and
                    tasks.validation(review_task).get("quality_review_target", {}).get(
                        "dimension") == dimension and
                    _review_current(conn, harness_conn, harness_gate, Path(root),
                                    review_task_id, row["link_id"])):
                current = True
                break
        if not current:
            reasons.append(f"{dimension}_REVIEW_MISSING_OR_STALE")
    return reasons


def resolve_duplicate_browser_finding(
    conn, harness_conn, root: Path, *, finding_id: int,
    resolved_finding_id: int, report_link_id: str, review_task_id: int,
    reason: str,
) -> int:
    """Reuse a proven correction for an exact duplicate, without fake rework.

    This records a resolution provenance check, not a Test/Review PASS. The
    original failure and the original correction remain immutable.
    """
    from .delivery_spine import _review_current
    from .adapters.engineering import (harness_gate, harness_tasks as tasks,
                                      harness_source_root, harness_fingerprint)

    finding = harness_conn.execute("SELECT * FROM findings WHERE id=?",
                                   (finding_id,)).fetchone()
    corrected = harness_conn.execute("SELECT * FROM findings WHERE id=?",
                                     (resolved_finding_id,)).fetchone()
    resolution = harness_conn.execute(
        "SELECT * FROM finding_resolutions WHERE finding_id=?",
        (resolved_finding_id,)).fetchone()
    if (finding is None or corrected is None or finding["resolved"] or
            not corrected["resolved"] or resolution is None or
            finding_id == resolved_finding_id or not reason.strip()):
        raise BrowserQAError("duplicate Finding needs a canonical resolved correction")
    try:
        original = json.loads(finding["evidence"])
        fixed = json.loads(corrected["evidence"])
    except (ValueError, TypeError):
        raise BrowserQAError("duplicate Finding evidence is invalid") from None
    keys = ("dimension", "report_link_id", "evidence_sha256",
            "implementation_link_id", "review_task_id", "supervisor_run_id")
    if (finding["detail"] != corrected["detail"] or
            any(not original.get(key) or original.get(key) != fixed.get(key)
                for key in keys) or original["dimension"] not in DIMENSIONS):
        raise BrowserQAError("Findings are not the same exact browser failure")
    report = browser_report(conn, root, report_link_id, require_current_source=True)
    project_id = report["payload"]["project_id"]
    for owner in (finding["task_id"], corrected["task_id"]):
        if tasks.validation(tasks.resolve_task(harness_conn, owner)).get(
                "project_id") != project_id:
            raise BrowserQAError("cross-project duplicate Finding")
    reviewer = tasks.resolve_task(harness_conn, review_task_id)
    target = tasks.validation(reviewer).get("quality_review_target") or {}
    if (target.get("dimension") != original["dimension"] or
            target.get("report_link_id") != report_link_id or
            target.get("evidence_sha256") != report["evidence_sha256"] or
            not _review_current(conn, harness_conn, harness_gate, root,
                                review_task_id, report_link_id)):
        raise BrowserQAError("duplicate correction lacks fresh relevant independent Review")
    source = harness_source_root.for_task(harness_conn, root, finding["task_id"])
    current = harness_fingerprint.worktree_fingerprint(
        source, project_source=source != Path(root).resolve())
    proof = {"finding_id": finding_id, "resolved_finding_id": resolved_finding_id,
             "original_resolution_run": resolution["evidence_run"],
             "current_report_link_id": report_link_id,
             "current_evidence_sha256": report["evidence_sha256"],
             "current_independent_review_task_id": review_task_id}
    run = tasks.record_run(harness_conn, finding["task_id"],
                           "browser_finding_resolution", "pass", source,
                           "verify-exact-duplicate-browser-correction",
                           json.dumps(proof, sort_keys=True))
    tasks.resolve_finding(harness_conn, finding["task_id"], finding_id,
                          reason=reason, evidence_run=run, fingerprint=current)
    return run


def resolve_recaptured_browser_finding(
    conn, harness_conn, root: Path, *, finding_id: int,
    report_link_id: str, review_task_id: int, reason: str,
) -> int:
    """Resolve a missing-capture failure using real same-source recapture.

    This is a provenance verification, not a new Test or Review verdict. It
    cannot resolve an observed product defect or a source-changing correction.
    """
    from .delivery_spine import _review_current
    from .adapters.engineering import (harness_gate, harness_tasks as tasks,
                                      harness_source_root, harness_fingerprint)
    finding = harness_conn.execute("SELECT * FROM findings WHERE id=?",
                                   (finding_id,)).fetchone()
    if finding is None or finding["resolved"] or not reason.strip():
        raise BrowserQAError("recapture needs an open Finding and resolution reason")
    try:
        original = json.loads(finding["evidence"])
        dimension = original["dimension"]
        field = {"FUNCTIONAL": "functional_pass", "RESPONSIVE": "responsive_pass",
                 "ACCESSIBILITY": "accessibility_pass"}[dimension]
        if original["kind"] != "BROWSER_DETERMINISTIC_QA_FAIL":
            raise ValueError()
    except (ValueError, TypeError, KeyError):
        raise BrowserQAError("Finding is not a deterministic recapture failure") from None
    old = browser_report(conn, root, original["report_link_id"])
    new = browser_report(conn, root, report_link_id, require_current_source=True)
    keys = ("project_id", "implementation_link_id", "implementation_sha256",
            "design_link_id", "app_source_root", "app_source_fingerprint")
    if (any(not old["evidence"].get(k) or old["evidence"].get(k) != new["evidence"].get(k)
            for k in keys) or old["evidence_sha256"] != original["evidence_sha256"]
            or original["implementation_link_id"] != new["payload"]["implementation_link_id"]
            or new["link"]["version"] <= old["link"]["version"]):
        raise BrowserQAError("recapture does not preserve exact original source lineage")
    implementation = conn.execute("SELECT producer_task_id FROM project_artifact_links WHERE link_id=?",
        (original["implementation_link_id"],)).fetchone()
    latest = conn.execute("SELECT link_id FROM project_artifact_links WHERE project_id=?"
        " AND logical_kind='BrowserQAReport' ORDER BY version DESC LIMIT 1",
        (new["payload"]["project_id"],)).fetchone()
    producer = tasks.resolve_task(harness_conn, new["link"]["producer_task_id"])
    if (implementation is None or implementation["producer_task_id"] != finding["task_id"]
            or latest is None or latest["link_id"] != report_link_id
            or tasks.validation(tasks.resolve_task(harness_conn, finding["task_id"])).get("project_id")
                != new["payload"]["project_id"]
            or producer["status"] != "COMPLETED"
            or not harness_gate.evaluate(harness_conn, producer["id"], root).ok):
        raise BrowserQAError("recapture lacks current completed same-Project producer")
    def matches(capture):
        return all(capture.get(k) == original.get(k) for k in ("screen", "state", "viewport"))
    before = [x for x in old["result"]["captures"] if matches(x)]
    after = [x for x in new["result"]["captures"] if matches(x)]
    if (len(before) != 1 or len(after) != 1 or not before[0].get("capture_error")
            or before[0].get("screenshot_sha256") or original.get("screenshot_sha256")
            or original.get("observed") or before[0].get(field) is not False
            or not after[0].get("screenshot_sha256") or after[0].get("capture_error")
            or after[0].get(field) is not True):
        raise BrowserQAError("recapture cannot resolve an observed product defect or missing correction")
    review = tasks.resolve_task(harness_conn, review_task_id)
    validation = tasks.validation(review)
    if dimension == "FUNCTIONAL":
        perspective = validation.get("engineering_review_perspective") or {}
        relevant = isinstance(perspective, dict) and perspective.get("name") == "CODE"
    else:
        target = validation.get("quality_review_target") or {}
        relevant = (target.get("dimension") == dimension
                    and target.get("report_link_id") == report_link_id
                    and target.get("evidence_sha256") == new["evidence_sha256"])
    if not relevant or not _review_current(conn, harness_conn, harness_gate, root,
                                          review_task_id, report_link_id):
        raise BrowserQAError("recapture lacks fresh exact relevant independent Review")
    source = harness_source_root.for_task(harness_conn, root, finding["task_id"])
    current = harness_fingerprint.worktree_fingerprint(source, project_source=source != Path(root).resolve())
    if current != new["evidence"]["app_source_fingerprint"]:
        raise BrowserQAError("recapture source changed before resolution")
    proof = {"finding_id": finding_id, "original_report": original["report_link_id"],
             "current_report": report_link_id, "current_evidence_sha256": new["evidence_sha256"],
             "corrected_screenshot_sha256": after[0]["screenshot_sha256"],
             "dimension": dimension, "independent_review_task_id": review_task_id}
    run = tasks.record_run(harness_conn, finding["task_id"], "browser_finding_resolution", "pass",
                           source, "verify-exact-same-source-recapture", json.dumps(proof, sort_keys=True))
    tasks.resolve_finding(harness_conn, finding["task_id"], finding_id, reason=reason,
                          evidence_run=run, fingerprint=current)
    return run


def governed_image_review_package(root: Path, task) -> dict | None:
    """Resolve a review Task's exact current images from canonical Company state.

    This is called by the existing Dispatcher immediately before Supervisor
    execution. A stale or substituted screenshot fails before Provider start.
    """
    import sqlite3
    from . import db as company_db
    from .delivery_spine import DeliverySpineError, artifact_link, project_request
    from .adapters.engineering import harness_tasks as tasks

    validation = tasks.validation(task)
    target = validation.get("quality_review_target")
    if target is None:
        return None
    if not isinstance(target, dict):
        raise BrowserQAError("BROWSER_REVIEW_TARGET_INVALID")
    path = company_db.db_path(root)
    try:
        with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as conn:
            conn.row_factory = sqlite3.Row
            report = browser_report(conn, root, target["report_link_id"],
                                    require_current_source=True)
            link = report["link"]
            if (link["project_id"] != validation["project_id"] or
                    validation.get("artifact_review_target") != {
                        "link_id": link["link_id"],
                        "artifact_sha256": link["artifact_sha256"]} or
                    target.get("evidence_sha256") !=
                    report["evidence_sha256"] or
                    target.get("implementation_link_id") !=
                    report["payload"]["implementation_link_id"] or
                    target.get("screenshots") != [item.get("screenshot_sha256")
                                                  for item in report["result"]["captures"]]):
                raise BrowserQAError("BROWSER_REVIEW_TARGET_STALE")
            implementation = artifact_link(
                conn, root, report["payload"]["implementation_link_id"])
            design = artifact_link(conn, root,
                                   report["payload"]["design_link_id"])
            for linked in (implementation, design):
                latest = conn.execute(
                    "SELECT link_id FROM project_artifact_links WHERE project_id=?"
                    " AND logical_kind=? ORDER BY version DESC LIMIT 1",
                    (link["project_id"], linked["logical_kind"]),
                ).fetchone()
                if latest is None or latest["link_id"] != linked["link_id"]:
                    raise BrowserQAError("BROWSER_REVIEW_INPUT_VERSION_STALE")
            images = tuple(Path(report["payload"]["evidence_path"]).parent /
                           item["screenshot"] for item in
                           report["result"]["captures"])
            captures = report["result"]["captures"]
            if not images or len(images) > 12 or any(not path.is_file()
                                                     for path in images):
                raise BrowserQAError("BROWSER_REVIEW_IMAGES_UNAVAILABLE")
            summary = {
                "project_id": link["project_id"],
                "project_request": project_request(
                    conn, link["project_id"])["contract"],
                "dimension": target["dimension"],
                "report_link_id": link["link_id"],
                "implementation_link_id": target["implementation_link_id"],
                "app_source_fingerprint": report["evidence"]["app_source_fingerprint"],
                "evidence_sha256": target["evidence_sha256"],
                "route_semantics": ("route is the entry path; final_route and url "
                                    "are the actual page location after interactions"),
                "captures": [{key: item.get(key) for key in (
                    "screen", "route", "entry_url", "final_route", "url",
                    "state", "viewport", "errors",
                    "layout", "accessibility", "screenshot_sha256")}
                             for item in captures],
            }
            design_row = conn.execute(
                "SELECT payload FROM artifacts WHERE project_id=? AND artifact_id=?",
                (link["project_id"], design["artifact_id"]),
            ).fetchone()
            if design_row is not None:
                design_body = json.loads(design_row["payload"])
            elif design["origin"] == "SUPERVISOR_HANDOFF":
                # artifact_link verified this exact handoff and its digest.
                handoff = json.loads(Path(design["handoff_path"]).read_text(
                    encoding="utf-8"))
                matches = [item for item in handoff.get("artifacts", [])
                           if item.get("artifact_id") == design["artifact_id"]]
                design_body = matches[0].get("body") if len(matches) == 1 else None
            else:
                design_body = None
            if not isinstance(design_body, dict):
                raise BrowserQAError("BROWSER_REVIEW_DESIGN_SPEC_MISSING")
            summary["design_spec"] = design_body
            return {"images": images, "binding": target,
                    "context": "[Actual browser QA evidence]\n" +
                    json.dumps(summary, ensure_ascii=False, sort_keys=True)}
    except (OSError, sqlite3.Error, KeyError, TypeError, ValueError,
            DeliverySpineError) as exc:
        if isinstance(exc, BrowserQAError):
            raise
        raise BrowserQAError("BROWSER_REVIEW_PACKAGE_UNAVAILABLE") from exc


def record_failed_browser_review(harness_conn, root: Path, *, task_id: int,
                                 telemetry_path: Path,
                                 handoff_path: Path) -> list[int]:
    """Turn a real governed image Review FAIL into canonical Harness Findings.

    The failed Review cannot become a PASS TaskResult. Its hashed Supervisor
    handoff and separate ended RuntimeAssignments still provide auditable
    negative evidence. No free-form caller verdict is accepted.
    """
    import sqlite3
    from .adapters.engineering import (harness_fingerprint, harness_source_root,
                                       harness_read_only_results as read_only_results)
    from . import db as company_db
    from .adapters.engineering import harness_tasks as tasks
    from .delivery_spine import artifact_link

    root = Path(root).resolve()
    task = tasks.resolve_task(harness_conn, task_id)
    validation = tasks.validation(task)
    target = validation.get("quality_review_target")
    if not isinstance(target, dict):
        return []
    package = governed_image_review_package(root, task)
    try:
        telemetry_raw = Path(telemetry_path).read_bytes()
        handoff_raw = Path(handoff_path).read_bytes()
        telemetry = json.loads(telemetry_raw)
        handoff = json.loads(handoff_raw)
        source_root = harness_source_root.for_task(harness_conn, root, task_id)
        if (telemetry.get("task_id") != task_id or
                telemetry.get("handoff_sha256") != _sha(handoff_raw) or
                telemetry.get("repository_fingerprint") !=
                harness_fingerprint.worktree_fingerprint(
                    source_root, project_source=source_root != root) or
                telemetry.get("final_result") == "complete"):
            raise BrowserQAError("BROWSER_FAIL_REVIEW_TELEMETRY_INVALID")
        results = [item["body"] for item in handoff.get("artifacts", [])
                   if isinstance(item, dict) and item.get("kind") == "TaskResult"]
        reviews = [item["body"] for item in handoff.get("artifacts", [])
                   if isinstance(item, dict) and item.get("kind") == "ResultReview"]
        if len(results) != 1 or len(reviews) != 1:
            raise BrowserQAError("BROWSER_FAIL_REVIEW_ARTIFACTS_MISSING")
        review = reviews[0]
        reasons = review.get("blocking_reasons")
        if (review.get("verdict") != "FAIL" or
                not isinstance(reasons, list) or not 1 <= len(reasons) <= 20 or
                any(not isinstance(reason, str) or not reason.strip() or
                    len(reason) > 2000 for reason in reasons) or
                review.get("quality_dimension") != target["dimension"] or
                review.get("report_link_id") != target["report_link_id"] or
                review.get("evidence_sha256") != target["evidence_sha256"] or
                review.get("screenshot_sha256s") != target["screenshots"]):
            raise BrowserQAError("BROWSER_FAIL_REVIEW_TARGET_INVALID")
        attached = (review.get("_execution") or {}).get("attached_images")
        if (not isinstance(attached, list) or
                [item.get("sha256") for item in attached] != target["screenshots"] or
                [item.get("repo_path") for item in attached] !=
                [str(path.resolve().relative_to(root)) for path in
                 package["images"]]):
            raise BrowserQAError("BROWSER_FAIL_REVIEW_IMAGES_INVALID")
        read_only_results._verify_review_lineage(
            root=root, task=task,
            unit_id=str(telemetry["execution_unit_id"]),
            run_id=str(telemetry["run_id"]),
            current_fingerprint=telemetry["repository_fingerprint"],
            result=results[0], review=review)
        with sqlite3.connect(
                f"file:{company_db.db_path(root)}?mode=ro", uri=True) as company_conn:
            company_conn.row_factory = sqlite3.Row
            report = browser_report(company_conn, root, target["report_link_id"])
            implementation = artifact_link(
                company_conn, root,
                report["payload"]["implementation_link_id"])
            responsible = implementation
            if (target["dimension"] in {"VISUAL", "UX", "RESPONSIVE",
                                         "ACCESSIBILITY"} and
                    implementation["logical_kind"] == "EngineeringResult"):
                frontend = company_conn.execute(
                    "SELECT link_id FROM project_artifact_links WHERE project_id=?"
                    " AND logical_kind='FRONTEND_IMPLEMENTATION'"
                    " ORDER BY version DESC LIMIT 1",
                    (implementation["project_id"],),
                ).fetchone()
                if frontend is not None:
                    candidate = artifact_link(company_conn, root,
                                              frontend["link_id"],
                                              require_current_source=True)
                    if (candidate["project_source_fingerprint"] ==
                            report["evidence"]["app_source_fingerprint"]):
                        responsible = candidate
        if implementation["project_id"] != validation["project_id"]:
            raise BrowserQAError("BROWSER_FAIL_REVIEW_CROSS_PROJECT")
        created = []
        for reason in reasons:
            evidence = _canonical({
                "kind": "BROWSER_REVIEW_FAIL",
                "telemetry_path": str(Path(telemetry_path).resolve()),
                "handoff_path": str(Path(handoff_path).resolve()),
                "supervisor_run_id": telemetry["run_id"],
                "review_task_id": task_id,
                "report_link_id": target["report_link_id"],
                "implementation_link_id": implementation["link_id"],
                "responsible_link_id": responsible["link_id"],
                "dimension": target["dimension"],
                "evidence_sha256": target["evidence_sha256"],
                "reason": reason,
            }).decode("utf-8")
            existing = harness_conn.execute(
                "SELECT id FROM findings WHERE task_id=? AND evidence=?",
                (responsible["producer_task_id"], evidence),
            ).fetchone()
            if existing is not None:
                created.append(int(existing["id"]))
                continue
            created.append(tasks.add_finding(
                harness_conn, int(responsible["producer_task_id"]),
                "acceptance", "major", reason, evidence=evidence))
        return created
    except (OSError, ValueError, TypeError, KeyError, IndexError,
            sqlite3.Error, read_only_results.ResultRejected) as exc:
        if isinstance(exc, BrowserQAError):
            raise
        raise BrowserQAError("BROWSER_FAIL_REVIEW_UNVERIFIABLE") from exc
