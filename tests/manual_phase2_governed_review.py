"""Disposable real-Provider browser Review smoke; run manually, not in unit T1.

The app, Company/Harness DBs, screenshots and Supervisor runs live under
_workspace/phase2-dogfood. It reuses the installed verified Registry manifests
without changing production projects.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

from company import contracts, db as company_db, gates, state
from company.browser_quality import capture_browser, register_browser_report
from company.delivery_spine import (
    attach_revised_artifact, create_goal, create_project, create_rework,
    link_artifact, record_artifact_review, request_work, resolve_rework_finding,
)
from company.orchestrator import Orchestrator
from company_session.store import SessionStore
from harness import (db as harness_db, dispatcher, fingerprint,
                     states as task_states, tasks, validate)
from registry.store import registry_home
from registry.integrity import key_path
from tests.company_fixtures import engineering_lineage
from tests.governed_review_fixture import promote_governed_review
from tests.test_company_contracts import sample


SOURCE = Path(__file__).resolve().parents[1]

VALIDATION = {
    "build_command": "python -m compileall -q tests/browser tests/test_taskboard_contract.py",
    "test_command": "python -m unittest discover -s tests -p test_taskboard_contract.py -q",
    "regression_command": "python -m unittest discover -s tests -p test_taskboard_contract.py -q",
}


def _complete_fixture(root: Path, harness, task_id: int, goal_id: int, *,
                      on_producer=None, artifact_target: dict | None = None,
                      producer_agent_id: str = "fixture-producer") -> None:
    """Exercise canonical execution/Review/Gate for non-image fixture Tasks.

    This is test-owned deterministic Provider output, not an AI quality verdict.
    Actual Visual Review still runs separately through the real Dispatcher.
    """
    tasks.refresh_ready(harness, goal_id)
    promote_governed_review(root, task_id, on_producer=on_producer,
                            artifact_review_target=artifact_target,
                            producer_agent_id=producer_agent_id)
    report = validate.evaluate(harness, task_id, root)
    if not report.ok:
        validate.collect(harness, task_id, root)
        report = validate.evaluate(harness, task_id, root)
    if not report.ok:
        raise RuntimeError(f"fixture Task #{task_id} Gate: {report.render()}")
    tasks.transition(harness, task_id, task_states.COMPLETED, "gate",
                     "disposable dogfood governed fixture Gate PASS")
    tasks.refresh_ready(harness, goal_id)


def _review_fixture(company, harness, root: Path, project: int,
                    goal: int, link: dict) -> int:
    review_task = request_work(
        company, harness, root, project_id=project, goal_id=goal,
        objective=f"Review exact {link['logical_kind']} v{link['version']}",
        acceptance_criteria=["exact Artifact version checked"],
        required_capability="quality.review",
        expected_artifact_kind="ARTIFACT_REVIEW_REPORT",
        artifact_refs=[link["link_id"]], required_for_delivery=False,
        validation_commands=VALIDATION)
    _complete_fixture(root, harness, review_task, goal, artifact_target=link)
    record_artifact_review(company, harness, root, link_id=link["link_id"],
                           review_task_id=review_task)
    return review_task


def _save_sample(orchestrator: Orchestrator, project: int,
                 artifact_type: str) -> None:
    overrides = (engineering_lineage(orchestrator, project)
                 if artifact_type == contracts.ENGINEERING_RESULT else {})
    payload = sample(artifact_type, project, **overrides)
    body = {key: value for key, value in payload.items()
            if key not in {"artifact_id", "project_id", "schema_version",
                           "artifact_type", "created_at"}}
    orchestrator.save_artifact(project, artifact_type, **body)


def _enter_build_ready(orchestrator: Orchestrator, project: int) -> None:
    for target in (state.DISCOVERY, state.VALIDATION, state.PRODUCT_READY,
                   state.DESIGNING, state.DESIGN_READY, state.BUILDING,
                   state.BUILD_READY):
        for artifact_type in orchestrator.required_for(target):
            if orchestrator.artifact(project, artifact_type) is None:
                _save_sample(orchestrator, project, artifact_type)
        orchestrator.transition(project, target)


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "v1"
    if mode not in {"v1", "v2", "full"}:
        raise ValueError("mode must be v1, v2, or full")
    version = "v1" if mode == "full" else mode
    root = SOURCE / "_workspace" / "phase2-dogfood" / ("smoke-" + uuid.uuid4().hex[:12])
    root.mkdir(parents=True)
    (root / ".claude").mkdir()
    (root / ".gitignore").write_text(
        "_workspace/\ntests/browser/node_modules/\n__pycache__/\n*.pyc\n")
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    browser = root / "tests" / "browser"
    browser.mkdir(parents=True)
    for name in ("quality_capture.cjs", "taskboard_quality_fixture.html"):
        shutil.copy2(SOURCE / "tests" / "browser" / name, browser / name)
    if mode == "full":
        (root / "tests" / "test_taskboard_contract.py").write_text(
            "import unittest\nfrom pathlib import Path\n"
            "class TaskBoardContract(unittest.TestCase):\n"
            "    def test_real_form_exists(self):\n"
            "        html = Path('tests/browser/taskboard_quality_fixture.html').read_text()\n"
            "        self.assertIn('id=\"task-form\"', html)\n"
            "    def test_task_add_logic_exists(self):\n"
            "        html = Path('tests/browser/taskboard_quality_fixture.html').read_text()\n"
            "        self.assertIn('addEventListener', html)\n")
    (browser / "node_modules").symlink_to(
        SOURCE / "tests" / "browser" / "node_modules", target_is_directory=True)
    tracked = [".gitignore", "tests/browser/quality_capture.cjs",
               "tests/browser/taskboard_quality_fixture.html"]
    if mode == "full":
        tracked.append("tests/test_taskboard_contract.py")
    subprocess.run(["git", "add", *tracked],
                   cwd=root, check=True)
    subprocess.run(["git", "-c", "user.name=AI Company Fixture",
                    "-c", "user.email=fixture@example.invalid", "commit", "-qm",
                    "Disposable TaskBoard browser fixture"], cwd=root, check=True)
    registry_source = registry_home()
    registry_key = key_path()
    os.environ["SUPERVISOR_HOME"] = str(root / "_workspace" / "supervisor-home")
    # Verification is bound to the installed manifest bytes. Reuse the
    # machine's already-verified Registry read-only; copying manifests can
    # invalidate signatures and trigger expensive re-verification.
    os.environ["REGISTRY_HOME"] = str(registry_source)
    # A disposable Supervisor workspace must not silently rotate the
    # machine-bound Registry verification key. Reuse its existing path; never
    # copy or print the key material.
    os.environ["REGISTRY_KEY_FILE"] = str(registry_key)

    company = company_db.connect(root)
    harness = harness_db.connect(root)
    try:
        project = create_project(company, "TaskBoard visual QA", {
            "original_request": "Build a responsive TaskBoard web app.",
            "business_goal": "Manage tasks clearly on mobile",
            "target_users": ["small teams"],
            "scope": ["create and list tasks"],
            "constraints": ["private pilot", "test-owned runtime"],
            "references": [],
            "quality_expectations": ["clear mobile CTA", "responsive layout"],
            "delivery_expectations": ["working app and browser QA"],
            "project_acceptance_criteria": ["user can add a task"],
            "required_artifacts": ["BrowserQAReport"],
            "required_quality_dimensions": (
                ["FUNCTIONAL", "VISUAL", "UX", "RESPONSIVE", "ACCESSIBILITY"]
                if mode == "full" else ["VISUAL"]),
        })
        orchestrator = Orchestrator(company)
        if mode == "full":
            _enter_build_ready(orchestrator, project)
        goal = create_goal(company, harness, project, "Deliver TaskBoard")
        SessionStore(root).create("TaskBoard visual QA", provider="codex",
                                  goal_id=goal)
        design_task = request_work(
            company, harness, root, project_id=project, goal_id=goal,
            objective="Design responsive TaskBoard", acceptance_criteria=[
                "primary CTA visible on mobile"],
            required_capability="ux.design", expected_artifact_kind="DesignSpec",
            required_for_delivery=False,
            validation_commands=VALIDATION if mode == "full" else None)
        implementation_task = request_work(
            company, harness, root, project_id=project, goal_id=goal,
            objective="Implement TaskBoard", acceptance_criteria=["task add works"],
            required_capability="frontend.implement",
            expected_artifact_kind="EngineeringResult",
            covers_project_criteria=["user can add a task"],
            validation_commands=VALIDATION if mode == "full" else None)
        design = orchestrator.save_artifact(
            project, contracts.DESIGN_SPEC, flows=["add task"],
            screens=["task-list"], constraints=["mobile CTA visible"])
        design_link = link_artifact(
            company, harness, root, project_id=project,
            logical_kind=contracts.DESIGN_SPEC, origin="COMPANY",
            artifact_id=design["artifact_id"], producer_task_id=design_task)
        implementation = orchestrator.save_artifact(
            project, contracts.ENGINEERING_RESULT, goal_ref="TaskBoard",
            tasks_completed=1, tests_passed=True,
            fingerprint=fingerprint.worktree_fingerprint(root),
            **(engineering_lineage(orchestrator, project)
               if mode == "full" else {}))
        implementation_link = link_artifact(
            company, harness, root, project_id=project,
            logical_kind=contracts.ENGINEERING_RESULT, origin="COMPANY",
            artifact_id=implementation["artifact_id"],
            producer_task_id=implementation_task)
        if mode == "full":
            _complete_fixture(root, harness, design_task, goal,
                              producer_agent_id="ux-designer")
            _complete_fixture(root, harness, implementation_task, goal,
                              producer_agent_id="frontend-implementer")
            _review_fixture(company, harness, root, project, goal,
                            implementation_link)
        qa_task = request_work(
            company, harness, root, project_id=project, goal_id=goal,
            objective="Capture actual TaskBoard browser render",
            acceptance_criteria=["Desktop and mobile screenshots exist"],
            required_capability="test.run",
            expected_artifact_kind=contracts.BROWSER_QA_REPORT,
            artifact_refs=[implementation_link["link_id"], design_link["link_id"]],
            required_for_delivery=False,
            validation_commands=VALIDATION if mode == "full" else None)
        planned_captures = [{
            "route": f"/tests/browser/taskboard_quality_fixture.html?version={version}",
            "screen": "task-list", "state": "NORMAL", "viewport": viewport,
            "ready_selector": "#task-form", "required_visible": ["#add-task"],
            "actions": [],
        } for viewport in ("DESKTOP", "MOBILE")]
        if mode == "full":
            planned_captures[0]["actions"] = [
                {"kind": "fill", "selector": "#task-title", "value": "Ship Phase 2"},
                {"kind": "click", "selector": "#add-task"},
            ]
            planned_captures[0]["required_visible"].append(
                'li.task:has-text("Ship Phase 2")')
            planned_captures.extend({
                "route": (f"/tests/browser/taskboard_quality_fixture.html"
                          f"?version={version}&state={state.lower()}"),
                "screen": "task-list", "state": state, "viewport": "MOBILE",
                "ready_selector": "#task-form", "required_visible": ["#add-task"],
                "actions": [],
            } for state in ("EMPTY", "ERROR", "LOADING"))
            planned_captures.append({
                "route": (f"/tests/browser/taskboard_quality_fixture.html"
                          f"?version={version}&state=error"),
                "screen": "task-list", "state": "SUCCESS", "viewport": "MOBILE",
                "ready_selector": "#retry-load",
                "required_visible": ['li.task:has-text("Review project brief")'],
                "actions": [{"kind": "click", "selector": "#retry-load"}],
            })
        plan = {
            "project_id": project,
            "implementation_link_id": implementation_link["link_id"],
            "implementation_sha256": implementation_link["artifact_sha256"],
            "design_link_id": design_link["link_id"],
            "required_dimensions": (
                ["FUNCTIONAL", "VISUAL", "UX", "RESPONSIVE", "ACCESSIBILITY"]
                if mode == "full" else ["VISUAL"]),
            "captures": planned_captures,
        }
        run = capture_browser(root, app_root=root,
                              start_argv=["python", "-u", "-m", "http.server",
                                          "{port}", "--bind", "127.0.0.1"],
                              plan=plan)
        report = register_browser_report(
            company, harness, root, project_id=project, qa_task_id=qa_task,
            evidence_path=Path(run["evidence_path"]))
        review_task = request_work(
            company, harness, root, project_id=project, goal_id=goal,
            objective="Independently inspect actual TaskBoard desktop and mobile screenshots",
            acceptance_criteria=["visual hierarchy and mobile CTA are usable"],
            required_capability="quality.review",
            expected_artifact_kind="ARTIFACT_REVIEW_REPORT",
            artifact_refs=[report["link_id"]], required_for_delivery=False,
            quality_dimension="VISUAL", priority=1)
        tasks.refresh_ready(harness, goal)
        result = dispatcher.ReadyTaskDispatcher(root).dispatch_once()
        finding_rows = harness.execute(
            "SELECT id,task_id,severity,detail,evidence FROM findings ORDER BY id").fetchall()
        full_result = None
        if mode == "full":
            if (result.outcome not in {"RETRY_SCHEDULED", "FAILED"} or
                    not finding_rows or
                    any(row["task_id"] != implementation_task
                        for row in finding_rows)):
                raise RuntimeError("actual v1 image Review did not create exact Finding")
            visual_finding = next((row for row in finding_rows
                                   if json.loads(row["evidence"] or "{}").get(
                                       "dimension") == "VISUAL"), finding_rows[0])
            finding_id = int(visual_finding["id"])
            related_findings = [int(row["id"]) for row in finding_rows
                                if int(row["id"]) != finding_id]
            rework_id = None

            def request_frontend_rework(assignment):
                nonlocal rework_id
                rework_id = create_rework(
                    company, harness, root, project_id=project,
                    finding_id=finding_id,
                    affected_link_id=implementation_link["link_id"],
                    requester_task_id=qa_task,
                    requester_assignment_id=assignment["assignment_id"],
                    required_capability="frontend.implement",
                    correction="Fix the mobile overflow and visible primary CTA",
                    acceptance_criteria=["390px TaskBoard fits without clipping"],
                    validation_commands=VALIDATION)

            _complete_fixture(root, harness, qa_task, goal,
                              on_producer=request_frontend_rework,
                              producer_agent_id="test-engineer")
            if rework_id is None:
                raise RuntimeError("QA Finding did not create canonical Rework")
            revised_link = None

            def produce_revised_implementation(_assignment):
                nonlocal revised_link
                app_file = root / "tests/browser/taskboard_quality_fixture.html"
                prior = app_file.read_text(encoding="utf-8")
                corrected = prior.replace(
                    'const bad = params.get("version") === "v1";',
                    "const bad = false; // Frontend rework removes mobile defect",
                    1)
                if corrected == prior:
                    raise RuntimeError("controlled Frontend source correction was not applied")
                app_file.write_text(corrected, encoding="utf-8")
                revised = orchestrator.save_artifact(
                    project, contracts.ENGINEERING_RESULT,
                    goal_ref="TaskBoard mobile correction", tasks_completed=1,
                    tests_passed=True,
                    fingerprint=fingerprint.worktree_fingerprint(root),
                    **engineering_lineage(orchestrator, project))
                revised_link = link_artifact(
                    company, harness, root, project_id=project,
                    logical_kind=contracts.ENGINEERING_RESULT,
                    origin="COMPANY", artifact_id=revised["artifact_id"],
                    producer_task_id=rework_id)
                attach_revised_artifact(company, root, finding_id,
                                        revised_link["link_id"])

            _complete_fixture(root, harness, rework_id, goal,
                              on_producer=produce_revised_implementation,
                              producer_agent_id="frontend-implementer")
            if revised_link is None or revised_link["version"] <= implementation_link["version"]:
                raise RuntimeError("Frontend Rework did not produce Artifact v2")
            _review_fixture(company, harness, root, project, goal, revised_link)
            qa_v2 = request_work(
                company, harness, root, project_id=project, goal_id=goal,
                objective="Rerender corrected TaskBoard in Chromium",
                acceptance_criteria=["current desktop and mobile renders captured"],
                required_capability="test.run",
                expected_artifact_kind=contracts.BROWSER_QA_REPORT,
                artifact_refs=[revised_link["link_id"], design_link["link_id"]],
                required_for_delivery=False, validation_commands=VALIDATION)
            plan_v2 = {**plan,
                       "implementation_link_id": revised_link["link_id"],
                       "implementation_sha256": revised_link["artifact_sha256"],
                       "captures": [{**item,
                                     "route": item["route"].replace("version=v1",
                                                                   "version=v2")}
                                    for item in plan["captures"]]}
            run_v2 = capture_browser(root, app_root=root,
                                     start_argv=["python", "-u", "-m", "http.server",
                                                 "{port}", "--bind", "127.0.0.1"],
                                     plan=plan_v2)
            report_v2 = register_browser_report(
                company, harness, root, project_id=project, qa_task_id=qa_v2,
                evidence_path=Path(run_v2["evidence_path"]))
            _complete_fixture(root, harness, qa_v2, goal,
                              producer_agent_id="test-engineer")
            review_results = {}
            for dimension in ("VISUAL", "UX", "RESPONSIVE", "ACCESSIBILITY"):
                quality_task = request_work(
                    company, harness, root, project_id=project, goal_id=goal,
                    objective=(f"Independently review corrected TaskBoard "
                               f"{dimension} browser evidence"),
                    acceptance_criteria=[
                        f"current {dimension} browser evidence is acceptable"],
                    required_capability="quality.review",
                    expected_artifact_kind="ARTIFACT_REVIEW_REPORT",
                    artifact_refs=[report_v2["link_id"]],
                    required_for_delivery=False, quality_dimension=dimension,
                    priority=0)
                tasks.refresh_ready(harness, goal)
                reviewed = dispatcher.ReadyTaskDispatcher(root).dispatch_once()
                if reviewed.outcome != "COMPLETED" or reviewed.task_id != quality_task:
                    raise RuntimeError(
                        f"actual v2 {dimension} image re-review did not PASS: "
                        f"{reviewed.as_dict()}")
                record_artifact_review(company, harness, root,
                                       link_id=report_v2["link_id"],
                                       review_task_id=quality_task)
                review_results[dimension] = {
                    "task_id": quality_task, "dispatch": reviewed.as_dict()}
            # A fresh real validation run, not a Reviewer assertion, resolves
            # the original implementation Finding through the Phase 1 API.
            tested = subprocess.run(
                ["python", "-m", "unittest", "discover", "-s", "tests",
                 "-p", "test_taskboard_contract.py", "-q"],
                cwd=root, check=True, capture_output=True, text=True)
            current = fingerprint.worktree_fingerprint(root)
            evidence_run = tasks.record_run(
                harness, implementation_task, "test", "pass", root,
                VALIDATION["test_command"], tested.stdout + tested.stderr)
            resolve_rework_finding(
                company, harness, root, finding_id,
                reason="corrected v2 rerender and independent Visual Review PASS",
                evidence_run=evidence_run, fingerprint=current)
            for related in related_findings:
                tasks.resolve_finding(
                    harness, implementation_task, related,
                    reason="same corrected v2 render and independent Visual Review verify this issue",
                    evidence_run=evidence_run, fingerprint=current)
            before_release = gates.evaluate(company, project,
                                            state.RELEASE_READY)
            if not before_release.ok:
                raise RuntimeError("corrected Project remains blocked: "
                                   + before_release.report())
            orchestrator.transition(project, state.RELEASE_READY)
            full_result = {
                "finding_ids": [finding_id, *related_findings],
                "rework_task_id": rework_id,
                "v2_implementation_link_id": revised_link["link_id"],
                "v2_report_link_id": report_v2["link_id"],
                "v2_quality_reviews": review_results,
                "release_state": orchestrator.project(project)["state"],
                "v1_mobile_sha256": run["result"]["captures"][1]["screenshot_sha256"],
                "v2_mobile_sha256": run_v2["result"]["captures"][1]["screenshot_sha256"],
            }
        print(json.dumps({
            "root": str(root), "project_id": project,
            "implementation_link_id": implementation_link["link_id"],
            "report_link_id": report["link_id"], "review_task_id": review_task,
            "dispatch": result.as_dict(),
            "findings": [{key: row[key] for key in
                          ("id", "task_id", "severity", "detail")}
                         for row in finding_rows],
            "browser_version": run["result"]["browser_version"],
            "screenshots": [item.get("screenshot_sha256") for item in
                            run["result"]["captures"]],
            "full_dogfood": full_result,
        }, ensure_ascii=False, sort_keys=True, indent=2))
        return 0
    finally:
        harness.close()
        company.close()


if __name__ == "__main__":
    raise SystemExit(main())
