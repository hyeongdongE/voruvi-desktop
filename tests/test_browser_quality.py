"""Actual headless Chromium QA, always against a disposable local app root."""
from __future__ import annotations

import fcntl
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest
import uuid
import urllib.error
import urllib.request
from pathlib import Path

from company.browser_quality import (
    BrowserQAError, browser_report, capture_browser,
    governed_image_review_package, quality_delivery_reasons,
    record_failed_browser_review, register_browser_report, validate_plan,
    verify_browser_evidence,
)


SOURCE = Path(__file__).resolve().parents[1]
START = ["python", "-u", "-m", "http.server", "{port}", "--bind", "127.0.0.1"]


class DuplicateBrowserFindingTest(unittest.TestCase):
    def test_exact_duplicate_resolution_and_negative_provenance(self):
        from unittest.mock import patch
        from harness import db, fingerprint, tasks
        from company.browser_quality import resolve_duplicate_browser_finding
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            subprocess.run(["git", "init", "-q", str(root)], check=True)
            (root / ".gitignore").write_text("_workspace/\n")
            with db.connect(root) as conn:
                goal = tasks.create_goal(conn, "duplicate browser Finding fixture")
                owner = tasks.create_task(conn, goal, "original QA", ["focus"],
                                          validation={"project_id": 9})
                other = tasks.create_task(conn, goal, "implementation", ["focus"],
                                          validation={"project_id": 9})
                review = tasks.create_task(conn, goal, "review", ["focus"], validation={
                    "project_id": 9, "quality_review_target": {
                        "dimension": "ACCESSIBILITY", "report_link_id": "new",
                        "evidence_sha256": "new-hash"}})
                evidence = {"dimension": "ACCESSIBILITY", "report_link_id": "old",
                            "evidence_sha256": "old-hash", "implementation_link_id": "impl",
                            "review_task_id": 7, "supervisor_run_id": "old-review"}
                fixed = tasks.add_finding(conn, other, "acceptance", "major", "route focus",
                                          evidence=json.dumps(evidence))
                duplicate = tasks.add_finding(conn, owner, "acceptance", "major", "route focus",
                                              evidence=json.dumps(evidence))
                different = tasks.add_finding(conn, owner, "acceptance", "major", "route focus",
                                              evidence=json.dumps({**evidence, "evidence_sha256": "other"}))
                report = {"payload": {"project_id": 9}, "evidence_sha256": "new-hash"}
                def resolve(number):
                    return resolve_duplicate_browser_finding(
                        None, conn, root, finding_id=number, resolved_finding_id=fixed,
                        report_link_id="new", review_task_id=review,
                        reason="same original failure, current independent correction Review")
                with patch("company.browser_quality.browser_report", return_value=report), patch(
                        "company.delivery_spine._review_current", return_value=True):
                    with self.assertRaisesRegex(BrowserQAError, "canonical resolved"):
                        resolve(duplicate)
                    run = tasks.record_run(conn, other, "test", "pass", root, "fixture-focus-check")
                    tasks.resolve_finding(conn, other, fixed, reason="fixture correction",
                                          evidence_run=run, fingerprint=fingerprint.worktree_fingerprint(root))
                    with self.assertRaisesRegex(BrowserQAError, "same exact"):
                        resolve(different)
                    with patch("company.delivery_spine._review_current", return_value=False):
                        with self.assertRaisesRegex(BrowserQAError, "fresh relevant"):
                            resolve(duplicate)
                    with patch("company.browser_quality.browser_report", return_value={
                            **report, "payload": {"project_id": 10}}):
                        with self.assertRaisesRegex(BrowserQAError, "cross-project"):
                            resolve(duplicate)
                    resolution_run = resolve(duplicate)
                    row = conn.execute("SELECT * FROM runs WHERE id=?", (resolution_run,)).fetchone()
                    self.assertEqual(row["kind"], "browser_finding_resolution")
                    self.assertEqual(conn.execute("SELECT resolved FROM findings WHERE id=?",
                                                   (duplicate,)).fetchone()[0], 1)
                    self.assertEqual(conn.execute("SELECT resolved FROM findings WHERE id=?",
                                                   (different,)).fetchone()[0], 0)


class SameSourceRecaptureFindingTest(unittest.TestCase):
    def test_missing_capture_resolution_is_exact_and_never_hides_product_defects(self):
        import copy
        import sqlite3
        from unittest.mock import patch
        from types import SimpleNamespace
        from harness import db, tasks, fingerprint
        from company.browser_quality import resolve_recaptured_browser_finding
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            subprocess.run(['git', 'init', '-q', str(root)], check=True)
            (root / '.gitignore').write_text('_workspace/\n')
            with db.connect(root) as h, sqlite3.connect(':memory:') as c:
                c.row_factory = sqlite3.Row
                c.execute('CREATE TABLE project_artifact_links(link_id TEXT, producer_task_id INTEGER, '
                          'project_id INTEGER, logical_kind TEXT, version INTEGER)')
                goal = tasks.create_goal(h, 'test-owned recapture proof')
                owner = tasks.create_task(h, goal, 'engineering', ['functional'], validation={'project_id': 9})
                producer = tasks.create_task(h, goal, 'current QA', ['actual capture'], validation={'project_id': 9})
                review = tasks.create_task(h, goal, 'exact current code review', ['functional'], validation={
                    'project_id': 9, 'engineering_review_perspective': {'name': 'CODE', 'version': 1}})
                # Fixture-only state, not a production completion path.
                h.execute("UPDATE tasks SET status='COMPLETED' WHERE id=?", (producer,))
                for row in [('impl', owner, 9, 'EngineeringResult', 1),
                            ('new', producer, 9, 'BrowserQAReport', 2)]:
                    c.execute('INSERT INTO project_artifact_links VALUES(?,?,?,?,?)', row)
                source = fingerprint.worktree_fingerprint(root)
                evidence = {'project_id': 9, 'implementation_link_id': 'impl', 'implementation_sha256': 'i',
                            'design_link_id': 'design', 'app_source_root': str(root), 'app_source_fingerprint': source}
                location = {'screen': 'join', 'state': 'VALIDATION_ERROR', 'viewport': {'name': 'MOBILE'}}
                before = {**location, 'capture_error': 'timeout', 'functional_pass': False}
                after = {**location, 'screenshot_sha256': 'png', 'functional_pass': True}
                old = {'evidence': evidence, 'evidence_sha256': 'old-sha', 'result': {'captures': [before]},
                       'link': {'version': 1}}
                new = {'evidence': dict(evidence), 'evidence_sha256': 'new-sha', 'result': {'captures': [after]},
                       'link': {'version': 2, 'producer_task_id': producer},
                       'payload': {'project_id': 9, 'implementation_link_id': 'impl'}}
                finding = tasks.add_finding(h, owner, 'acceptance', 'major', 'capture missing', evidence=json.dumps({
                    **location, 'kind': 'BROWSER_DETERMINISTIC_QA_FAIL', 'dimension': 'FUNCTIONAL',
                    'report_link_id': 'old', 'evidence_sha256': 'old-sha', 'implementation_link_id': 'impl',
                    'screenshot_sha256': None, 'observed': []}))
                def resolve():
                    return resolve_recaptured_browser_finding(c, h, root, finding_id=finding,
                        report_link_id='new', review_task_id=review, reason='actual same-source capture and exact review')
                def reports(conn, path, link, **kwargs):
                    return old if link == 'old' else new
                with patch('company.browser_quality.browser_report', side_effect=reports), patch(
                        'company.delivery_spine._review_current', return_value=True), patch(
                        'harness.gate.evaluate', return_value=SimpleNamespace(ok=True)):
                    for key, value in [('project_id', 10), ('app_source_fingerprint', 'changed'),
                                       ('design_link_id', 'other'), ('implementation_sha256', 'other')]:
                        original = new['evidence'][key]
                        new['evidence'][key] = value
                        with self.assertRaises(BrowserQAError): resolve()
                        new['evidence'][key] = original
                    for bad in [{**after, 'functional_pass': False}, {**after, 'viewport': {'name': 'DESKTOP'}},
                                {**after, 'capture_error': 'still missing'}]:
                        new['result']['captures'] = [bad]
                        with self.assertRaises(BrowserQAError): resolve()
                    new['result']['captures'] = [after]
                    old['result']['captures'][0]['screenshot_sha256'] = 'old-product-defect-png'
                    with self.assertRaisesRegex(BrowserQAError, 'observed product defect'): resolve()
                    del old['result']['captures'][0]['screenshot_sha256']
                    with patch('company.delivery_spine._review_current', return_value=False):
                        with self.assertRaisesRegex(BrowserQAError, 'independent Review'): resolve()
                    with patch('harness.gate.evaluate', return_value=SimpleNamespace(ok=False)):
                        with self.assertRaisesRegex(BrowserQAError, 'completed same-Project'): resolve()
                    run = resolve()
                    self.assertEqual(h.execute('SELECT kind FROM runs WHERE id=?', (run,)).fetchone()[0],
                                     'browser_finding_resolution')
                    self.assertEqual(h.execute('SELECT resolved FROM findings WHERE id=?', (finding,)).fetchone()[0], 1)
                    with self.assertRaisesRegex(BrowserQAError, 'open Finding'): resolve()


class ExpectedHttpPlanTests(unittest.TestCase):
    def test_expected_rejection_is_bounded_and_only_allowed_for_error_journeys(self):
        import copy
        expected = {"method": "POST", "path": "/auth/login", "status": 401, "count": 1}
        item = capture("v2", "MOBILE", state="ERROR")
        item["expected_http_errors"] = [expected]
        good = plan("v2", [item])
        self.assertEqual(validate_plan(good)["captures"][0]["expected_http_errors"], [expected])
        for wrong in ({"status": 500}, {"status": True}, {"count": 0}, {"count": True},
                      {"method": "DELETE"}, {"path": "//evil.example/auth/login"},
                      {"path": "/auth/*"}, {"path": "/../auth/login"}):
            bad = copy.deepcopy(good)
            bad["captures"][0]["expected_http_errors"] = [{**expected, **wrong}]
            with self.assertRaisesRegex(BrowserQAError, "BROWSER_EXPECTED_HTTP_ERRORS_INVALID"):
                validate_plan(bad)
        normal = copy.deepcopy(good)
        normal["captures"][0]["state"] = "NORMAL"
        with self.assertRaisesRegex(BrowserQAError, "BROWSER_EXPECTED_HTTP_ERRORS_INVALID"):
            validate_plan(normal)
        duplicate = copy.deepcopy(good)
        duplicate["captures"][0]["expected_http_errors"] = [expected, expected]
        with self.assertRaisesRegex(BrowserQAError, "BROWSER_EXPECTED_HTTP_ERRORS_INVALID"):
            validate_plan(duplicate)
        legacy = plan("v2", [capture("v2", "MOBILE")])
        self.assertNotIn("expected_http_errors", validate_plan(legacy)["captures"][0])


def capture(version: str, viewport: str, *, state: str = "NORMAL",
            suffix: str = "", actions: list[dict] | None = None) -> dict:
    return {
        "route": f"/tests/browser/taskboard_quality_fixture.html?version={version}{suffix}",
        "screen": "task-list", "state": state, "viewport": viewport,
        "ready_selector": "#task-form", "required_visible": ["#add-task"],
        "actions": actions or [],
    }


def plan(version: str, captures: list[dict]) -> dict:
    return {
        "project_id": 101,
        "implementation_link_id": f"implementation-{version}",
        "implementation_sha256": f"content-{version}",
        "design_link_id": "design-v1",
        "required_dimensions": ["FUNCTIONAL", "VISUAL", "UX", "RESPONSIVE", "ACCESSIBILITY"],
        "captures": captures,
    }


def complete_governed_quality_fixture(company, harness, root: Path, *,
                                      project: int, goal: int, report_link: dict,
                                      dimension: str = "VISUAL",
                                      ambient_task_churn: bool = False) -> int:
    """T1-only exact Stage C result; actual AI review is separate dogfood."""
    from company.delivery_spine import record_artifact_review, request_work
    from harness import durable, execution_authority, fingerprint
    from harness import read_only_results, states, tasks

    review_task_id = request_work(
        company, harness, root, project_id=project, goal_id=goal,
        objective=f"Independent {dimension} re-review of browser render",
        acceptance_criteria=["actual attached screenshots inspected"],
        required_capability="quality.review",
        expected_artifact_kind="ARTIFACT_REVIEW_REPORT",
        artifact_refs=[report_link["link_id"]], required_for_delivery=False,
        quality_dimension=dimension)
    tasks.refresh_ready(harness, goal)
    claim = execution_authority.claim_task(
        harness, review_task_id, owner_id="quality-pass-fixture",
        project_id=project)
    unit = execution_authority.materialize_execution_unit(
        harness, claim["claim_id"], root=root)
    run_id = "browser-review-pass-" + uuid.uuid4().hex[:12]
    package = read_only_results.build_fact_package(
        harness, root=root, task_id=review_task_id)
    task = tasks.resolve_task(harness, review_task_id)
    images = governed_image_review_package(root, task)["images"]
    assignments = {}
    for manifest, role in (("repo-analyst", "root"),
                           ("code-reviewer", "internal_reviewer")):
        active = durable.begin_runtime_assignment(
            review_task_id, agent_manifest_id=manifest, root=root,
            run_id=run_id, provider="codex", role=role)
        ended = durable.end_runtime_assignment(
            unit["id"], active["assignment_id"], root=root,
            terminal_status="COMPLETED", provider_session_ref=str(uuid.uuid4()))
        assignments[role] = {key: ended.get(key) for key in (
            "assignment_id", "runtime_instance_id", "task_id",
            "attempt_number", "execution_unit_id", "run_id",
            "agent_manifest_id", "provider", "role", "provider_session_ref")}
    target = package["facts"]["browser_quality"]["target"]
    current_fp = fingerprint.worktree_fingerprint(root)
    result = {"summary": "Reviewed actual browser evidence",
              "sections": [{"title": "Browser QA", "content": "two captures",
                            "fact_refs": ["browser_quality"]}],
              "fact_refs": ["browser_quality"], "limitations": [],
              "next_actions": [], "_execution": {
                  "runtime_assignment": assignments["root"]}}
    review = {"checked": ["actual desktop and mobile PNG"],
              "fact_coverage": {"browser_quality": "supported",
                                "tasks": "not_applicable", "runtime": "not_applicable"},
              "unsupported_claims": [], "verdict": "PASS",
              "quality_dimension": dimension,
              "report_link_id": report_link["link_id"],
              "evidence_sha256": target["evidence_sha256"],
              "screenshot_sha256s": target["screenshots"],
              "blocking_reasons": [], "_execution": {
                  "runtime_assignment": assignments["internal_reviewer"],
                  "review_target": {"before_fingerprint": current_fp,
                                    "after_fingerprint": current_fp},
                  "attached_images": [
                      {"repo_path": str(image.relative_to(root)),
                       "sha256": digest}
                      for image, digest in zip(images, target["screenshots"])]}}
    handoff = {"artifacts": [
        {"kind": "CanonicalFactPackage", "producer": "harness.read_only_results",
         "artifact_id": "facts", "stands_on": [], "body": package},
        {"kind": "TaskResult", "producer": "repo-analyst",
         "artifact_id": "result", "stands_on": ["facts"], "body": result},
        {"kind": "ResultReview", "producer": "code-reviewer",
         "artifact_id": "review", "stands_on": ["facts", "result"],
         "body": review}], "findings": []}
    out = root / "_workspace" / (run_id + "-handoff.json")
    telemetry = root / "_workspace" / (run_id + ".json")
    raw = json.dumps(handoff, sort_keys=True).encode()
    out.write_bytes(raw)
    telemetry.write_text(json.dumps({
        "run_id": run_id, "task_id": review_task_id,
        "claim_id": claim["claim_id"], "execution_unit_id": unit["id"],
        "repository_fingerprint": current_fp,
        "handoff_sha256": hashlib.sha256(raw).hexdigest(),
        "final_result": "complete"}))
    if ambient_task_churn:
        tasks.create_task(harness, goal, "unrelated parallel Task", ["unrelated work"])
    read_only_results.promote(
        harness, root=root, claim_id=claim["claim_id"],
        execution_unit_id=unit["id"], run_id=run_id,
        telemetry_path=telemetry, handoff_path=out)
    from harness import validate
    report = validate.evaluate(harness, review_task_id, root)
    if not report.ok:
        raise AssertionError(report.render())
    tasks.transition(harness, review_task_id, states.COMPLETED, "gate",
                     "test-owned governed quality fixture PASS")
    record_artifact_review(company, harness, root,
                           link_id=report_link["link_id"],
                           review_task_id=review_task_id)
    return review_task_id


class BrowserQualityCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="ai-company-browser-qa-")
        cls.root = Path(cls.temporary.name)
        subprocess.run(["git", "init", "-q", str(cls.root)], check=True)
        (cls.root / ".gitignore").write_text("_workspace/\n")
        browser = cls.root / "tests" / "browser"
        browser.mkdir(parents=True)
        for name in ("quality_capture.cjs", "taskboard_quality_fixture.html"):
            shutil.copy2(SOURCE / "tests" / "browser" / name, browser / name)
        (browser / "node_modules").symlink_to(
            SOURCE / "tests" / "browser" / "node_modules", target_is_directory=True)
        cls.bad = capture_browser(cls.root, app_root=cls.root,
                                  start_argv=START,
                                  plan=plan("v1", [capture("v1", "MOBILE")]))
        interacted = capture("v2", "MOBILE", actions=[
            {"kind": "fill", "selector": "#task-title", "value": "Ship the app"},
            {"kind": "click", "selector": "#add-task"},
        ])
        interacted["required_visible"].append('li.task:has-text("Ship the app")')
        cls.good = capture_browser(cls.root, app_root=cls.root,
                                   start_argv=START,
                                   plan=plan("v2", [capture("v2", "DESKTOP"),
                                                    interacted]))

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def test_actual_mobile_render_detects_v1_responsive_and_a11y_defects(self):
        item = self.bad["result"]["captures"][0]
        self.assertEqual(item["viewport"]["width"], 390)
        self.assertGreater(item["layout"]["document_width"], 390)
        self.assertTrue(item["layout"]["horizontal_overflow"])
        self.assertFalse(item["responsive_pass"])
        self.assertIn("label", {issue["id"] for issue in
                                item["accessibility"]["violations"]})
        self.assertFalse(item["accessibility_pass"])
        self.assertTrue((Path(self.bad["evidence_path"]).parent /
                         item["screenshot"]).is_file())

    def test_v2_desktop_mobile_and_real_interaction_pass(self):
        desktop, mobile = self.good["result"]["captures"]
        self.assertEqual((desktop["viewport"]["name"],
                          mobile["viewport"]["name"]), ("DESKTOP", "MOBILE"))
        for item in (desktop, mobile):
            self.assertTrue(item["functional_pass"], item["errors"])
            self.assertTrue(item["responsive_pass"])
            self.assertTrue(item["accessibility_pass"],
                            item["accessibility"]["violations"])
        self.assertNotEqual(desktop["screenshot_sha256"],
                            mobile["screenshot_sha256"])
        self.assertTrue(mobile["interaction_state"]["live_status_announced"])

    def test_error_retry_preserves_keyboard_focus_and_announces_recovery(self):
        retry = capture("v2", "MOBILE", state="SUCCESS",
                        suffix="&state=error", actions=[
                            {"kind": "click", "selector": "#retry-load"}])
        retry["required_visible"] = ['li.task:has-text("Review project brief")']
        result = capture_browser(self.root, app_root=self.root,
                                 start_argv=START, plan=plan("v2", [retry]))
        item = result["result"]["captures"][0]
        self.assertTrue(item["functional_pass"], item["errors"])
        self.assertEqual(item["interaction_state"]["active_element_id"],
                         "task-title")
        self.assertTrue(item["interaction_state"]["live_status_announced"])

    def test_old_render_cannot_authorize_new_implementation(self):
        with self.assertRaisesRegex(BrowserQAError,
                                    "BROWSER_EVIDENCE_TARGET_OR_HASH_MISMATCH"):
            verify_browser_evidence(self.root, Path(self.bad["evidence_path"]),
                                    project_id=101,
                                    implementation_link_id="implementation-v2",
                                    implementation_sha256="content-v2")

    def test_other_project_cannot_reuse_screenshot(self):
        with self.assertRaisesRegex(BrowserQAError,
                                    "BROWSER_EVIDENCE_TARGET_OR_HASH_MISMATCH"):
            verify_browser_evidence(self.root, Path(self.good["evidence_path"]),
                                    project_id=202,
                                    implementation_link_id="implementation-v2",
                                    implementation_sha256="content-v2")

    def test_source_change_after_render_makes_current_evidence_stale(self):
        changed = self.root / "untracked-source-change.py"
        changed.write_text("print('changed after browser capture')\n")
        try:
            with self.assertRaisesRegex(BrowserQAError,
                                        "BROWSER_APP_SOURCE_STALE"):
                verify_browser_evidence(
                    self.root, Path(self.good["evidence_path"]),
                    project_id=101,
                    implementation_link_id="implementation-v2",
                    implementation_sha256="content-v2",
                    require_current_source=True)
            # Historical pixels remain auditable even though they are no
            # longer eligible to prove the current source's visual quality.
            verify_browser_evidence(
                self.root, Path(self.good["evidence_path"]),
                project_id=101,
                implementation_link_id="implementation-v2",
                implementation_sha256="content-v2")
        finally:
            changed.unlink()

    def test_tampered_screenshot_is_rejected(self):
        source = Path(self.good["evidence_path"]).parent
        with tempfile.TemporaryDirectory(dir=self.root / "_workspace" / "browser-qa" / "runs",
                                         prefix="bqa_tamper_") as temporary:
            target = Path(temporary)
            for item in source.iterdir():
                if item.is_file():
                    shutil.copy2(item, target / item.name)
            evidence = json.loads((target / "evidence.json").read_text())
            evidence["run_id"] = target.name
            (target / "evidence.json").write_text(json.dumps(evidence))
            screenshot = target / self.good["result"]["captures"][0]["screenshot"]
            screenshot.write_bytes(screenshot.read_bytes() + b"tampered")
            with self.assertRaisesRegex(BrowserQAError,
                                        "BROWSER_SCREENSHOT_HASH_MISMATCH"):
                verify_browser_evidence(self.root, target / "evidence.json",
                                        project_id=101,
                                        implementation_link_id="implementation-v2",
                                        implementation_sha256="content-v2")

    def test_app_process_is_stopped_after_capture(self):
        path = Path(self.good["evidence_path"]).parent / "browser-plan.json"
        url = json.loads(path.read_text())["base_url"]
        with self.assertRaises(urllib.error.URLError):
            urllib.request.urlopen(url, timeout=1)

    def test_startup_failure_is_not_pass(self):
        with self.assertRaisesRegex(BrowserQAError, "BROWSER_APP_START_FAILED"):
            capture_browser(self.root, app_root=self.root,
                            start_argv=["nonexistent-browser-app-command", "{port}"],
                            plan=plan("v2", [capture("v2", "MOBILE")]))

    def test_console_error_is_functional_failure(self):
        result = capture_browser(self.root, app_root=self.root,
                                 start_argv=START,
                                 plan=plan("v2", [capture(
                                     "v2", "MOBILE", suffix="&console_error=1")]))
        item = result["result"]["captures"][0]
        self.assertFalse(item["functional_pass"])
        self.assertIn("CONSOLE_ERROR", {error["type"] for error in item["errors"]})

    def test_real_empty_error_and_loading_states_are_distinct(self):
        captures = []
        for state in ("EMPTY", "ERROR", "LOADING"):
            item = capture("v2", "MOBILE", state=state,
                           suffix=f"&state={state.lower()}")
            item["required_visible"] = ["#state-message"]
            captures.append(item)
        result = capture_browser(self.root, app_root=self.root,
                                 start_argv=START, plan=plan("v2", captures))
        images = [item["screenshot_sha256"] for item in
                  result["result"]["captures"]]
        self.assertEqual(len(set(images)), 3)
        self.assertTrue(all(item["functional_pass"] for item in
                            result["result"]["captures"]))

    def test_one_browser_session_at_a_time(self):
        lock_path = self.root / "_workspace" / "browser-qa" / "execution.lock"
        with lock_path.open("a+b") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                with self.assertRaisesRegex(BrowserQAError, "BROWSER_QA_BUSY"):
                    capture_browser(self.root, app_root=self.root,
                                    start_argv=START,
                                    plan=plan("v2", [capture("v2", "MOBILE")]))
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)

    def test_external_route_and_missing_capture_are_rejected(self):
        bad = plan("v2", [capture("v2", "MOBILE")])
        bad["captures"][0]["route"] = "//evil.example/path"
        with self.assertRaisesRegex(BrowserQAError, "BROWSER_CAPTURE_ROUTE_INVALID"):
            validate_plan(bad)
        bad = plan("v2", [])
        with self.assertRaisesRegex(BrowserQAError, "BROWSER_PLAN_CAPTURE_COUNT_INVALID"):
            validate_plan(bad)

    def test_real_capture_becomes_versioned_project_artifact(self):
        from company import contracts, db as company_db
        from company.delivery_spine import (create_goal, create_project,
                                            link_artifact, request_work)
        from company.orchestrator import Orchestrator
        from harness import db as harness_db

        with company_db.connect(self.root) as company, harness_db.connect(self.root) as harness:
            project = create_project(company, "TaskBoard", {
                "original_request": "Build a responsive task board",
                "business_goal": "Manage tasks on mobile",
                "target_users": ["small teams"],
                "scope": ["task board"], "constraints": ["test-owned"],
                "references": [], "quality_expectations": ["responsive"],
                "delivery_expectations": ["working app"],
                "project_acceptance_criteria": ["create a task"],
                "required_artifacts": ["BrowserQAReport"],
                "required_quality_dimensions": ["FUNCTIONAL", "VISUAL", "UX",
                                                "RESPONSIVE", "ACCESSIBILITY"],
            })
            goal = create_goal(company, harness, project, "TaskBoard delivery")
            design_task = request_work(
                company, harness, self.root, project_id=project, goal_id=goal,
                objective="Design TaskBoard", acceptance_criteria=["mobile design"],
                required_capability="ux.design", expected_artifact_kind="DesignSpec")
            implementation_task = request_work(
                company, harness, self.root, project_id=project, goal_id=goal,
                objective="Implement TaskBoard", acceptance_criteria=["working app"],
                required_capability="frontend.implement",
                expected_artifact_kind="EngineeringResult")
            design = Orchestrator(company).save_artifact(
                project, contracts.DESIGN_SPEC, flows=["create task"],
                screens=["task-list"], constraints=["responsive"],
                screen_specs=[{
                    "screen_id": "task-list", "purpose": "Manage tasks",
                    "related_features": ["create task"], "layout": "responsive cards",
                    "components": ["task form", "task list"],
                    "primary_action": "Add task", "secondary_actions": [],
                    "states": ["default", "empty"],
                    "responsive_behavior": "stack cards on mobile",
                }])
            design_link = link_artifact(
                company, harness, self.root, project_id=project,
                logical_kind=contracts.DESIGN_SPEC, origin="COMPANY",
                artifact_id=design["artifact_id"], producer_task_id=design_task)
            implementation = Orchestrator(company).save_artifact(
                project, contracts.ENGINEERING_RESULT, goal_ref="TaskBoard",
                tasks_completed=1, tests_passed=True,
                fingerprint=self.good["evidence"]["app_source_fingerprint"])
            implementation_link = link_artifact(
                company, harness, self.root, project_id=project,
                logical_kind=contracts.ENGINEERING_RESULT, origin="COMPANY",
                artifact_id=implementation["artifact_id"],
                producer_task_id=implementation_task)
            qa_task = request_work(
                company, harness, self.root, project_id=project, goal_id=goal,
                objective="Browser QA", acceptance_criteria=["render actual app"],
                required_capability="test.run",
                expected_artifact_kind=contracts.BROWSER_QA_REPORT,
                artifact_refs=[implementation_link["link_id"],
                               design_link["link_id"]])
            actual_plan = plan("v2", [capture("v2", "DESKTOP"),
                                      capture("v2", "MOBILE")])
            actual_plan.update(project_id=project,
                               implementation_link_id=implementation_link["link_id"],
                               implementation_sha256=implementation_link["artifact_sha256"],
                               design_link_id=design_link["link_id"])
            run = capture_browser(self.root, app_root=self.root,
                                  start_argv=START, plan=actual_plan)
            report_link = register_browser_report(
                company, harness, self.root, project_id=project,
                qa_task_id=qa_task, evidence_path=Path(run["evidence_path"]))
            report = browser_report(company, self.root, report_link["link_id"])
            self.assertEqual(report_link["version"], 1)
            self.assertEqual(report["payload"]["implementation_link_id"],
                             implementation_link["link_id"])
            self.assertEqual(len(report["result"]["captures"]), 2)
            reasons = quality_delivery_reasons(company, harness, self.root,
                                               project)
            self.assertIn("VISUAL_REVIEW_MISSING_OR_STALE", reasons)
            self.assertIn("UX_REVIEW_MISSING_OR_STALE", reasons)
            self.assertIn("RESPONSIVE_REVIEW_MISSING_OR_STALE", reasons)
            self.assertIn("ACCESSIBILITY_REVIEW_MISSING_OR_STALE", reasons)
            self.assertIn("BROWSER_QA_STATE_NOT_RENDERED: task-list / EMPTY",
                          reasons)
            review_task_id = request_work(
                company, harness, self.root, project_id=project, goal_id=goal,
                objective="Inspect rendered TaskBoard mobile and desktop",
                acceptance_criteria=["actual screenshots inspected"],
                required_capability="quality.review",
                expected_artifact_kind="ARTIFACT_REVIEW_REPORT",
                artifact_refs=[report_link["link_id"]],
                required_for_delivery=False,
                quality_dimension="VISUAL")
            review_task = harness.execute("SELECT * FROM tasks WHERE id=?",
                                          (review_task_id,)).fetchone()
            package = governed_image_review_package(self.root, review_task)
            self.assertEqual(len(package["images"]), 2)
            self.assertTrue(all(path.is_file() for path in package["images"]))
            self.assertEqual(package["binding"]["dimension"], "VISUAL")
            from harness import read_only_results
            facts = read_only_results.build_fact_package(
                harness, root=self.root, task_id=review_task_id)
            self.assertEqual(facts["facts"]["browser_quality"]["target"],
                             package["binding"])
            from supervisor.read_only_report import browser_review_output_schema
            schema = browser_review_output_schema(facts)
            self.assertIn("screenshot_sha256s", schema["required"])
            result_payload = {
                "summary": "Observed the rendered TaskBoard",
                "sections": [{"title": "Browser evidence", "content": "Two screens",
                              "fact_refs": ["browser_quality"]}],
                "fact_refs": ["browser_quality"],
            }
            review_payload = {
                "checked": ["desktop and mobile renders"],
                "fact_coverage": {"browser_quality": "supported"},
                "unsupported_claims": [], "verdict": "PASS",
                "quality_dimension": "VISUAL",
                "report_link_id": report_link["link_id"],
                "evidence_sha256": package["binding"]["evidence_sha256"],
                "screenshot_sha256s": package["binding"]["screenshots"],
                "blocking_reasons": [],
                "_execution": {"attached_images": [
                    {"sha256": digest} for digest in
                    package["binding"]["screenshots"]]},
            }
            read_only_results.validate_payloads(facts, result_payload,
                                                review_payload)
            missing_image = {**review_payload, "_execution": {"attached_images": []}}
            with self.assertRaisesRegex(read_only_results.ResultRejected,
                                        "exact image target"):
                read_only_results.validate_payloads(facts, result_payload,
                                                    missing_image)
            from harness import durable, execution_authority, fingerprint
            from harness import tasks as harness_tasks
            harness_tasks.refresh_ready(harness, goal)
            claim = execution_authority.claim_task(
                harness, review_task_id, owner_id="browser-review-fixture",
                project_id=project)
            unit = execution_authority.materialize_execution_unit(
                harness, claim["claim_id"], root=self.root)
            run_id = "browser-review-fail-fixture"
            assignments = {}
            for manifest, role in (("repo-analyst", "root"),
                                   ("code-reviewer", "internal_reviewer")):
                active = durable.begin_runtime_assignment(
                    review_task_id, agent_manifest_id=manifest, root=self.root,
                    run_id=run_id, provider="codex", role=role)
                ended = durable.end_runtime_assignment(
                    unit["id"], active["assignment_id"], root=self.root,
                    terminal_status="COMPLETED",
                    provider_session_ref=str(uuid.uuid4()))
                assignments[role] = {key: ended.get(key) for key in (
                    "assignment_id", "runtime_instance_id", "task_id",
                    "attempt_number", "execution_unit_id", "run_id",
                    "agent_manifest_id", "provider", "role",
                    "provider_session_ref")}
            current_fp = fingerprint.worktree_fingerprint(self.root)
            failed_review = {**review_payload,
                             "verdict": "FAIL",
                             "blocking_reasons": [
                                 "MOBILE task CTA is visually buried below secondary content"],
                             "_execution": {
                                 "runtime_assignment": assignments["internal_reviewer"],
                                 "review_target": {
                                     "before_fingerprint": current_fp,
                                     "after_fingerprint": current_fp},
                                 "attached_images": [
                                     {"repo_path": str(path.relative_to(self.root)),
                                      "sha256": digest}
                                     for path, digest in zip(
                                         package["images"],
                                         package["binding"]["screenshots"])],
                             }}
            producer_result = {**result_payload,
                               "_execution": {
                                   "runtime_assignment": assignments["root"]}}
            handoff = {"artifacts": [
                {"kind": "TaskResult", "body": producer_result},
                {"kind": "ResultReview", "body": failed_review},
            ]}
            handoff_path = self.root / "_workspace" / "failed-browser-review.json"
            telemetry_path = self.root / "_workspace" / "failed-browser-telemetry.json"
            handoff_raw = json.dumps(handoff, sort_keys=True).encode()
            handoff_path.write_bytes(handoff_raw)
            telemetry_path.write_text(json.dumps({
                "run_id": run_id, "task_id": review_task_id,
                "execution_unit_id": unit["id"],
                "repository_fingerprint": current_fp,
                "handoff_sha256": hashlib.sha256(handoff_raw).hexdigest(),
                "final_result": "blocked",
            }))
            tampered = json.loads(handoff_raw)
            tampered["artifacts"][1]["body"]["_execution"]["attached_images"] = []
            tampered_raw = json.dumps(tampered, sort_keys=True).encode()
            handoff_path.write_bytes(tampered_raw)
            telemetry = json.loads(telemetry_path.read_text())
            telemetry["handoff_sha256"] = hashlib.sha256(tampered_raw).hexdigest()
            telemetry_path.write_text(json.dumps(telemetry))
            with self.assertRaisesRegex(BrowserQAError,
                                        "BROWSER_FAIL_REVIEW_IMAGES_INVALID"):
                record_failed_browser_review(
                    harness, self.root, task_id=review_task_id,
                    telemetry_path=telemetry_path, handoff_path=handoff_path)
            self.assertEqual(harness_tasks.open_findings(
                harness, implementation_task), [])
            handoff_path.write_bytes(handoff_raw)
            telemetry["handoff_sha256"] = hashlib.sha256(handoff_raw).hexdigest()
            telemetry_path.write_text(json.dumps(telemetry))
            findings = record_failed_browser_review(
                harness, self.root, task_id=review_task_id,
                telemetry_path=telemetry_path, handoff_path=handoff_path)
            self.assertEqual(len(findings), 1)
            self.assertEqual(harness_tasks.open_findings(
                harness, implementation_task)[0]["id"], findings[0])
            self.assertEqual(findings, record_failed_browser_review(
                harness, self.root, task_id=review_task_id,
                telemetry_path=telemetry_path, handoff_path=handoff_path))
            passing_review = complete_governed_quality_fixture(
                company, harness, self.root, project=project, goal=goal,
                report_link=report_link, ambient_task_churn=True)
            self.assertGreater(passing_review, review_task_id)
            self.assertNotIn("VISUAL_REVIEW_MISSING_OR_STALE",
                             quality_delivery_reasons(company, harness,
                                                      self.root, project))
            from company.delivery_spine import delivery_conditions
            self.assertTrue(any(f"Finding #{findings[0]} remains unresolved" in reason
                                for reason in delivery_conditions(
                                    company, harness, self.root, project)))
            from company.delivery_spine import record_artifact_review, DeliverySpineError
            with self.assertRaisesRegex(DeliverySpineError, "not complete"):
                record_artifact_review(company, harness, self.root,
                                       link_id=report_link["link_id"],
                                       review_task_id=review_task_id)
            replacement_task = request_work(
                company, harness, self.root, project_id=project, goal_id=goal,
                objective="Rework TaskBoard v3", acceptance_criteria=["revised UI"],
                required_capability="frontend.implement",
                expected_artifact_kind="EngineeringResult")
            replacement = Orchestrator(company).save_artifact(
                project, contracts.ENGINEERING_RESULT, goal_ref="TaskBoard",
                tasks_completed=2, tests_passed=True, fingerprint="fixture-v3")
            link_artifact(company, harness, self.root, project_id=project,
                          logical_kind=contracts.ENGINEERING_RESULT,
                          origin="COMPANY", artifact_id=replacement["artifact_id"],
                          producer_task_id=replacement_task)
            with self.assertRaisesRegex(BrowserQAError,
                                        "BROWSER_REVIEW_INPUT_VERSION_STALE"):
                governed_image_review_package(self.root, review_task)
            self.assertTrue(any("BROWSER_QA_INPUT_VERSION_STALE" in reason
                                for reason in quality_delivery_reasons(
                                    company, harness, self.root, project)))
            other = create_project(company, "Other project", {
                "original_request": "Build another app",
                "business_goal": "Different product",
                "target_users": ["another team"], "scope": ["different work"],
                "constraints": ["test-owned"], "references": [],
                "quality_expectations": ["responsive"],
                "delivery_expectations": ["working app"],
                "project_acceptance_criteria": ["open the app"],
                "required_artifacts": ["BrowserQAReport"],
                "required_quality_dimensions": ["FUNCTIONAL", "VISUAL", "UX",
                                                "RESPONSIVE", "ACCESSIBILITY"],
            })
            with self.assertRaisesRegex(BrowserQAError, "CROSS_PROJECT"):
                register_browser_report(company, harness, self.root,
                                        project_id=other, qa_task_id=qa_task,
                                        evidence_path=Path(run["evidence_path"]))

    def test_required_deterministic_failures_become_findings_and_source_is_bound(self):
        from company import contracts, db as company_db
        from company.delivery_spine import (create_goal, create_project,
                                            link_artifact, request_work)
        from company.orchestrator import Orchestrator
        from harness import db as harness_db, tasks as harness_tasks

        with company_db.connect(self.root) as company, harness_db.connect(self.root) as harness:
            project = create_project(company, "TaskBoard deterministic QA", {
                "original_request": "Build a responsive task board",
                "business_goal": "Work on mobile", "target_users": ["teams"],
                "scope": ["tasks"], "constraints": ["test-owned"],
                "references": [], "quality_expectations": ["responsive, accessible"],
                "delivery_expectations": ["working app"],
                "project_acceptance_criteria": ["create task"],
                "required_artifacts": ["BrowserQAReport"],
                "required_quality_dimensions": ["FUNCTIONAL", "RESPONSIVE",
                                                "ACCESSIBILITY"],
            })
            goal = create_goal(company, harness, project, "QA real TaskBoard")
            design_task = request_work(
                company, harness, self.root, project_id=project, goal_id=goal,
                objective="Design TaskBoard", acceptance_criteria=["responsive"],
                required_capability="ux.design", expected_artifact_kind="DesignSpec")
            producer = request_work(
                company, harness, self.root, project_id=project, goal_id=goal,
                objective="Build TaskBoard", acceptance_criteria=["works"],
                required_capability="frontend.implement",
                expected_artifact_kind="EngineeringResult")
            design = Orchestrator(company).save_artifact(
                project, contracts.DESIGN_SPEC, flows=["create task"],
                screens=["task-list"], constraints=["responsive"])
            design_link = link_artifact(
                company, harness, self.root, project_id=project,
                logical_kind=contracts.DESIGN_SPEC, origin="COMPANY",
                artifact_id=design["artifact_id"], producer_task_id=design_task)
            impl = Orchestrator(company).save_artifact(
                project, contracts.ENGINEERING_RESULT, goal_ref="TaskBoard",
                tasks_completed=1, tests_passed=True,
                fingerprint=self.good["evidence"]["app_source_fingerprint"])
            impl_link = link_artifact(
                company, harness, self.root, project_id=project,
                logical_kind=contracts.ENGINEERING_RESULT, origin="COMPANY",
                artifact_id=impl["artifact_id"], producer_task_id=producer)
            qa = request_work(
                company, harness, self.root, project_id=project, goal_id=goal,
                objective="Inspect real v1 render", acceptance_criteria=["QA"],
                required_capability="test.run",
                expected_artifact_kind=contracts.BROWSER_QA_REPORT,
                artifact_refs=[impl_link["link_id"], design_link["link_id"]])
            bad_plan = plan("v1", [capture("v1", "DESKTOP"),
                                   capture("v1", "MOBILE")])
            bad_plan.update(
                project_id=project, implementation_link_id=impl_link["link_id"],
                implementation_sha256=impl_link["artifact_sha256"],
                design_link_id=design_link["link_id"],
                required_dimensions=["FUNCTIONAL", "RESPONSIVE", "ACCESSIBILITY"])
            run = capture_browser(self.root, app_root=self.root,
                                  start_argv=START, plan=bad_plan)
            register_browser_report(company, harness, self.root,
                                    project_id=project, qa_task_id=qa,
                                    evidence_path=Path(run["evidence_path"]))
            findings = harness_tasks.open_findings(harness, producer)
            dimensions = {json.loads(row["evidence"])["dimension"]
                          for row in findings}
            self.assertIn("RESPONSIVE", dimensions)
            self.assertIn("ACCESSIBILITY", dimensions)
            self.assertNotIn("FUNCTIONAL", dimensions)

            wrong = Orchestrator(company).save_artifact(
                project, contracts.ENGINEERING_RESULT, goal_ref="wrong source",
                tasks_completed=1, tests_passed=True, fingerprint="not-app-source")
            wrong_link = link_artifact(
                company, harness, self.root, project_id=project,
                logical_kind=contracts.ENGINEERING_RESULT, origin="COMPANY",
                artifact_id=wrong["artifact_id"], producer_task_id=producer)
            wrong_qa = request_work(
                company, harness, self.root, project_id=project, goal_id=goal,
                objective="Cannot spoof app source", acceptance_criteria=["QA"],
                required_capability="test.run",
                expected_artifact_kind=contracts.BROWSER_QA_REPORT,
                artifact_refs=[wrong_link["link_id"], design_link["link_id"]])
            bad_plan.update(implementation_link_id=wrong_link["link_id"],
                            implementation_sha256=wrong_link["artifact_sha256"])
            wrong_run = capture_browser(self.root, app_root=self.root,
                                        start_argv=START, plan=bad_plan)
            with self.assertRaisesRegex(BrowserQAError,
                                        "BROWSER_APP_SOURCE_ARTIFACT_MISMATCH"):
                register_browser_report(company, harness, self.root,
                                        project_id=project, qa_task_id=wrong_qa,
                                        evidence_path=Path(wrong_run["evidence_path"]))


if __name__ == "__main__":
    unittest.main()
