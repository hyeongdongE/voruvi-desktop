"""Disposable real-Provider Product Review smoke for Phase 5.

The Project, Tasks, Provider traces and Plan live in a test-owned temporary
repository. The Planning producer is deterministic; the independent Review is
executed by the installed Codex Provider, not the governed-review fixture.
"""
from __future__ import annotations

import json
import os
import subprocess

from company import contracts
from company import state
from company.delivery_spine import (attach_revised_artifact, create_goal,
                                    create_rework, link_artifact,
                                    record_artifact_review,
                                    record_product_review_findings,
                                    request_work, resolve_rework_finding)
from company_session.store import SessionStore
from harness import dispatcher, durable, fingerprint, tasks
from registry.integrity import key_path
from registry.store import registry_home
from tests.test_planning_quality import PlanningGateIntegrationTest, spec


def main() -> int:
    registry_root = registry_home()
    registry_key = key_path()
    fixture = PlanningGateIntegrationTest(
        "test_controlled_plan_fail_rework_v2_review_and_gate")
    fixture.setUp()
    try:
        os.environ["REGISTRY_HOME"] = str(registry_root)
        os.environ["REGISTRY_KEY_FILE"] = str(registry_key)
        subprocess.run(["git", "add", ".gitignore", "plan_check.py",
                        "test_plan_check.py"], cwd=fixture.root, check=True)
        subprocess.run(["git", "-c", "user.name=AI Company Fixture",
                        "-c", "user.email=fixture@example.invalid", "commit",
                        "-qm", "Disposable planning fixture"],
                       cwd=fixture.root, check=True)
        bad = spec(fixture.identity["request_id"])
        bad["planning"]["requirements"][0]["acceptance_criteria"] = [
            "Make task completion easy"]
        bad["planning"]["scope"]["must"].append("real-time chat")
        bad["scope"].append("real-time chat")
        bad["planning"]["requirements"].append({
            "id": "R2", "statement": "Add real-time chat", "basis": "ASSUMPTION",
            "priority": "SHOULD", "acceptance_criteria": [],
            "project_criteria": []})
        report = fixture.save(contracts.VALIDATION_REPORT)
        plan = fixture.save(contracts.PRODUCT_SPEC, **bad,
                            source_artifacts=[report["artifact_id"]])
        goal = create_goal(fixture.company, fixture.harness,
                           fixture.project_id, "Product plan Review dogfood")
        SessionStore(fixture.root).create("TaskBoard Planning Quality dogfood",
                                          provider="codex", goal_id=goal)
        producer = request_work(
            fixture.company, fixture.harness, fixture.root,
            project_id=fixture.project_id, goal_id=goal,
            objective="Produce bounded TaskBoard Product Plan v1",
            acceptance_criteria=["plan artifact exists"],
            required_capability="product.plan", expected_artifact_kind="PRODUCT_SPEC",
            validation_commands=fixture.commands)
        fixture.complete(producer)
        link = link_artifact(
            fixture.company, fixture.harness, fixture.root,
            project_id=fixture.project_id, logical_kind="PRODUCT_SPEC",
            origin="COMPANY", artifact_id=plan["artifact_id"],
            producer_task_id=producer)
        reviewer = request_work(
            fixture.company, fixture.harness, fixture.root,
            project_id=fixture.project_id, goal_id=goal,
            objective="Independent Product Review of TaskBoard MVP Plan:"
                      " reject unsupported scope and untestable acceptance",
            acceptance_criteria=["review exact Plan v1 against original request"],
            required_capability="quality.review",
            expected_artifact_kind="ARTIFACT_REVIEW_REPORT",
            artifact_refs=[link["link_id"]], required_for_delivery=False,
            review_perspective="PRODUCT", validation_commands=fixture.commands)
        tasks.refresh_ready(fixture.harness, goal)
        outcome = dispatcher.ReadyTaskDispatcher(fixture.root).dispatch_once()
        status = fixture.harness.execute(
            "SELECT status FROM tasks WHERE id=?", (reviewer,)).fetchone()[0]
        details = [dict(row) for row in fixture.harness.execute(
            "SELECT id,severity,detail FROM findings WHERE task_id=? ORDER BY id",
            (producer,)).fetchall()]
        finding_ids = [item["id"] for item in details]
        if not finding_ids:
            print(json.dumps({"review_status": status, "dispatch": outcome.as_dict(),
                              "finding_details": details}, ensure_ascii=False))
            return 1
        blocked_before = not fixture.orchestrator.evaluate(
            fixture.project_id, state.PRODUCT_READY).ok
        rework_goal = create_goal(fixture.company, fixture.harness,
                                  fixture.project_id, "Product plan rework and re-review")
        coordinator = request_work(
            fixture.company, fixture.harness, fixture.root,
            project_id=fixture.project_id, goal_id=rework_goal,
            objective="Coordinate exact Product Plan correction",
            acceptance_criteria=["route correction"],
            required_capability="quality.review", expected_artifact_kind="QA_REPORT",
            required_for_delivery=False, validation_commands=fixture.commands)
        tasks.refresh_ready(fixture.harness, rework_goal)
        tasks.start(fixture.harness, coordinator)
        durable.acquire(fixture.harness, coordinator, root=fixture.root)
        assignment = durable.begin_runtime_assignment(
            coordinator, agent_manifest_id="code-reviewer", root=fixture.root,
            run_id="phase5-dogfood-coordinator", provider="codex", role="WORKER")
        rework = create_rework(
            fixture.company, fixture.harness, fixture.root,
            project_id=fixture.project_id, finding_id=finding_ids[0],
            affected_link_id=link["link_id"], requester_task_id=coordinator,
            requester_assignment_id=assignment["assignment_id"],
            required_capability="product.plan",
            correction="Remove unsupported scope and make task behavior testable",
            acceptance_criteria=["current Plan meets original request"],
            validation_commands=fixture.commands)
        corrected = spec(fixture.identity["request_id"])
        corrected.update({
            "problem": "The request calls for a small task app; the Project criterion"
                       " requires a student to complete a task",
            "scope": ["create tasks", "complete tasks"],
            "non_goals": ["chat", "multi-user collaboration"],
            "acceptance_criteria": [
                "after entering a task title and submitting, the task is visible in the list",
                "after marking an open task done, its status is shown as done",
            ],
            "features": [contracts.feature(
                "task-management", "Create and complete tasks",
                "A user records a task and marks it completed", "request-intent",
                ["submitted task appears in list", "completed task shows done status"])],
            "insights": [contracts.insight(
                "request-intent", "The request asks for a small task app; the"
                " Project criterion requires task completion; task creation is"
                " a derived supporting action",
                [fixture.identity["request_id"],
                 "project criterion: a student can complete a task"])],
            "success_metrics": [],
        })
        corrected["planning"]["scope"]["must"] = ["create tasks", "complete tasks"]
        corrected["planning"]["scope"]["out_of_scope"] = [
            "chat", "multi-user collaboration"]
        corrected["planning"]["target_users"] = ["student using a task app"]
        corrected["planning"]["product_goal"] = (
            "Enable a student to create and complete tasks in a small app")
        corrected["planning"]["requirements"].append({
            "id": "R2", "statement": "A user can create a task with a title",
            "basis": "DERIVED", "priority": "MUST",
            "acceptance_criteria": ["submitted title appears as an open task"],
            "project_criteria": []})
        corrected["planning"]["user_flows"][0]["requirement_ids"] = ["R1", "R2"]
        corrected["planning"]["user_flows"][0]["steps"] = [
            "enter a task title", "submit", "select the new task", "mark done"]
        corrected["planning"]["user_flows"][0]["recovery"] = (
            "If saving fails, retain the entered title and show retry; a successful"
            " retry creates one open task")
        corrected["planning"]["assumptions"] = [{
            "statement": "Team collaboration is not part of this first delivery",
            "reason": "The literal request and Project criterion do not establish"
                      " multi-user behavior; ask before expanding scope"}]
        corrected["planning"]["risks"] = [
            "Confirm whether multiple users share one list before expanding scope"]
        v2 = fixture.save(contracts.PRODUCT_SPEC, **corrected,
                          source_artifacts=[report["artifact_id"]])
        fixture.complete(rework)
        v2_link = link_artifact(
            fixture.company, fixture.harness, fixture.root,
            project_id=fixture.project_id, logical_kind="PRODUCT_SPEC",
            origin="COMPANY", artifact_id=v2["artifact_id"],
            producer_task_id=rework)
        attach_revised_artifact(fixture.company, fixture.root, finding_ids[0],
                                v2_link["link_id"])
        evidence_run = tasks.record_run(
            fixture.harness, producer, "test", "pass", fixture.root,
            fixture.commands["test_command"], "corrected plan fixture tests")
        for finding_id in finding_ids:
            if finding_id == finding_ids[0]:
                resolve_rework_finding(
                    fixture.company, fixture.harness, fixture.root, finding_id,
                    reason="Current Plan v2 corrects this Product Review defect",
                    evidence_run=evidence_run,
                    fingerprint=fingerprint.worktree_fingerprint(fixture.root))
            else:
                tasks.resolve_finding(
                    fixture.harness, producer, finding_id,
                    reason="Current Plan v2 corrects the same Review defect cluster",
                    evidence_run=evidence_run,
                    fingerprint=fingerprint.worktree_fingerprint(fixture.root))
        reviewer_v2 = request_work(
            fixture.company, fixture.harness, fixture.root,
            project_id=fixture.project_id, goal_id=rework_goal,
            objective="Independent Product Review of corrected TaskBoard Plan v2",
            acceptance_criteria=["review exact Plan v2 against original request"],
            required_capability="quality.review",
            expected_artifact_kind="ARTIFACT_REVIEW_REPORT",
            artifact_refs=[v2_link["link_id"]], required_for_delivery=False,
            review_perspective="PRODUCT", validation_commands=fixture.commands)
        tasks.refresh_ready(fixture.harness, rework_goal)
        second = dispatcher.ReadyTaskDispatcher(fixture.root).dispatch_once()
        v2_status = fixture.harness.execute(
            "SELECT status FROM tasks WHERE id=?", (reviewer_v2,)).fetchone()[0]
        review_pass = False
        if v2_status == "COMPLETED":
            try:
                record_artifact_review(fixture.company, fixture.harness, fixture.root,
                                       link_id=v2_link["link_id"],
                                       review_task_id=reviewer_v2)
                review_pass = True
            except ValueError:
                record_product_review_findings(
                    fixture.company, fixture.harness, fixture.root,
                    link_id=v2_link["link_id"], review_task_id=reviewer_v2)
        v2_findings = [dict(row) for row in fixture.harness.execute(
            "SELECT id,severity,detail FROM findings WHERE task_id=? ORDER BY id",
            (rework,)).fetchall()]
        gate_ready = fixture.orchestrator.evaluate(
            fixture.project_id, state.PRODUCT_READY).ok
        print(json.dumps({"project_id": fixture.project_id,
                          "producer_task_id": producer,
                          "review_task_id": reviewer,
                          "review_status": status,
                          "dispatch": outcome.as_dict(),
                          "finding_ids": finding_ids,
                          "finding_details": details,
                          "blocked_before": blocked_before,
                          "rework_task_id": rework,
                          "plan_v2_link_id": v2_link["link_id"],
                          "review_v2_task_id": reviewer_v2,
                          "review_v2_status": v2_status,
                          "review_v2_dispatch": second.as_dict(),
                          "review_v2_pass": review_pass,
                          "review_v2_findings": v2_findings,
                          "planning_gate_ready": gate_ready,
                          "root": str(fixture.root)}, ensure_ascii=False))
        return 0 if blocked_before and review_pass and gate_ready else 1
    finally:
        fixture.doCleanups()


if __name__ == "__main__":
    raise SystemExit(main())
