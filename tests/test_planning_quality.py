"""Phase 5: product planning content and the authoritative SI planning gate."""
from __future__ import annotations

import tempfile
import unittest
import os
import json
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch

from company import contracts, db, state
from company.clarifications import question_hash, record_answer
from company.delivery_spine import (DeliverySpineError,
                                    attach_revised_artifact, create_goal,
                                    create_project, create_rework, link_artifact,
                                    project_request, record_artifact_review,
                                    record_product_review_findings,
                                    request_work, resolve_rework_finding)
from company.orchestrator import Orchestrator
from company.design import DesignError, DesignLead
from company.planning_quality import (content_problems, planning_conditions,
                                      planning_snapshot)
from company.planning_completion import (product_review_run,
                                         revalidate_completed_product_plan,
                                         resolve_product_finding)
from company.product_review_bridge import (ProductReviewError,
                                           governed_product_review_package,
                                           record_failed_product_review,
                                           reconcile_failed_product_reviews)
from harness import db as harness_db, durable, fingerprint as harness_fingerprint
from harness import tasks as harness_tasks, states as harness_states
from harness import validate as harness_validate
from tests.governed_review_fixture import promote_governed_review
from tests.support import TempRepo
from tests.test_company_contracts import sample
from supervisor.artifacts import CODE_REVIEW, Handoff
from supervisor.pipeline import _normalize_product_review, _prompt


def request() -> dict:
    return {
        "original_request": "Build a small task app.\nKeep this exact.",
        "business_goal": "Help students coordinate team tasks",
        "target_users": ["student teams"],
        "scope": ["create and complete tasks"],
        "constraints": [], "references": [],
        "quality_expectations": ["usable on mobile"],
        "delivery_expectations": ["working app"],
        "project_acceptance_criteria": ["a student can complete a task"],
        "required_artifacts": ["PRODUCT_SPEC"],
    }


def spec(request_id: str) -> dict:
    return {
        "problem": "Students lose track of group work",
        "scope": ["create tasks"],
        "acceptance_criteria": ["student can complete a task"],
        "non_goals": ["chat"],
        "planning": {
            "request_id": request_id,
            "product_goal": "Make group tasks visible and actionable",
            "target_users": ["student teams"],
            "scope": {"must": ["create tasks"], "should": [], "later": [],
                      "out_of_scope": ["chat"]},
            "requirements": [{
                "id": "R1", "statement": "A student can complete an open task",
                "basis": "CLIENT", "priority": "MUST",
                "acceptance_criteria": ["completion changes task status to done"],
                "project_criteria": ["a student can complete a task"],
            }],
            "user_flows": [{
                "actor": "student", "goal": "complete a task",
                "entry": "open task list", "steps": ["choose task", "mark done"],
                "success": "task is shown as done", "recovery": "show retry on failure",
                "requirement_ids": ["R1"],
            }],
            "questions": [], "assumptions": [], "risks": [], "dependencies": [],
        },
    }


class PlanningContentTest(unittest.TestCase):
    def test_real_product_review_result_requires_exact_target_and_honest_verdict(self):
        binding = {"kind": "PRODUCT_SPEC", "target_link_id": "al_v1",
                   "target_artifact_sha256": "a" * 64}
        failed = {"target_link_id": "al_v1", "target_artifact_sha256": "a" * 64,
                  "verdict": "FAIL", "findings": [{"severity": "major",
                  "summary": "Chat has no client basis", "detail": "Remove from MVP"}]}
        _normalize_product_review(failed, binding)
        self.assertEqual(failed["findings"],
                         ["Chat has no client basis: Remove from MVP"])
        for changed in ({"target_link_id": "al_other"},
                        {"target_artifact_sha256": "b" * 64},
                        {"verdict": "PASS"}):
            forged = {"target_link_id": "al_v1",
                      "target_artifact_sha256": "a" * 64,
                      "verdict": "FAIL", "findings": [{"severity": "major",
                      "summary": "Chat has no client basis"}]}
            forged.update(changed)
            with self.assertRaises(ValueError):
                _normalize_product_review(forged, binding)

        prompt = _prompt(CODE_REVIEW, "Review current plan",
                         SimpleNamespace(render=lambda: "repository"), Handoff(),
                         [], review_binding=binding)
        self.assertIn("Independent Product Planning Review contract", prompt)
        self.assertIn("original client request", prompt)
        self.assertIn("al_v1", prompt)
        self.assertNotIn("Actual rendered-product review contract", prompt)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.company = db.connect(self.root)
        self.harness = harness_db.connect(self.root)
        self.addCleanup(self.company.close)
        self.addCleanup(self.harness.close)
        self.project_id = create_project(self.company, "Task app", request())
        self.request = project_request(self.company, self.project_id)
        self.plan = spec(self.request["request_id"])

    def test_original_request_is_exact_and_complete_plan_has_no_content_blocker(self):
        self.assertEqual(self.request["contract"]["original_request"],
                         "Build a small task app.\nKeep this exact.")
        self.assertEqual(content_problems(self.plan, self.request), [])

    def test_missing_and_cross_project_request_are_rejected(self):
        self.assertIn("PRODUCT_PLAN_MISSING", content_problems({}, self.request))
        self.plan["planning"]["request_id"] = "pwr_other"
        self.assertIn("PRODUCT_PLAN_REQUEST_MISMATCH",
                      content_problems(self.plan, self.request))

    def test_scope_flow_and_criteria_coverage_fail_closed(self):
        plan = self.plan["planning"]
        plan["scope"]["out_of_scope"] = []
        plan["user_flows"] = []
        plan["requirements"][0]["project_criteria"] = []
        found = content_problems(self.plan, self.request)
        self.assertIn("SCOPE_BOUNDARY_MISSING", found)
        self.assertIn("USER_FLOW_MISSING", found)
        self.assertIn("PROJECT_CRITERIA_UNCOVERED", found)

    def test_product_spec_and_planning_scope_cannot_disagree(self):
        self.plan["scope"] = ["chat"]
        self.assertIn("PRODUCT_SCOPE_MISMATCH",
                      content_problems(self.plan, self.request))

    def test_blocking_question_stops_but_nonblocking_assumption_does_not(self):
        plan = self.plan["planning"]
        plan["questions"] = [{"id": "Q1", "version": 1,
                              "question": "who may see private tasks?",
                              "severity": "BLOCKING", "status": "OPEN"}]
        self.assertIn("BLOCKING_CLARIFICATION_OPEN",
                      content_problems(self.plan, self.request))
        plan["questions"][0]["status"] = "RESOLVED"
        self.assertIn("BLOCKING_CLARIFICATION_UNVERIFIED",
                      content_problems(self.plan, self.request))
        plan["questions"][0]["answer_id"] = "pca_claimed"
        plan["assumptions"] = [{"statement": "sort newest first",
                                "reason": "reversible UI default"}]
        self.assertEqual(content_problems(self.plan, self.request), [])

    def test_company_gate_rechecks_current_si_plan_not_a_cached_ready_flag(self):
        company = Orchestrator(self.company)
        company.save_artifact(self.project_id, contracts.PRODUCT_SPEC,
                              **self.plan)
        self.company.execute("UPDATE projects SET state=? WHERE id=?",
                             (state.VALIDATION, self.project_id))
        self.company.commit()
        result = company.evaluate(self.project_id, state.PRODUCT_READY)
        self.assertFalse(result.ok)
        self.assertTrue(any("CURRENT_PRODUCT_PLAN_UNLINKED" in reason
                            for reason in result.reasons), result.reasons)
        self.plan["planning"]["questions"].append({
            "id": "Q1", "version": 1,
            "question": "who can access private tasks?",
            "severity": "BLOCKING", "status": "OPEN"})
        company.save_artifact(self.project_id, contracts.PRODUCT_SPEC,
                              **self.plan)
        current = company.evaluate(self.project_id, state.PRODUCT_READY)
        self.assertTrue(any("BLOCKING_CLARIFICATION_OPEN" in reason
                            for reason in current.reasons), current.reasons)


if __name__ == "__main__":
    unittest.main()


class PlanningGateIntegrationTest(unittest.TestCase):
    def setUp(self):
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        self.root = self.repo.root
        self.repo.write(".gitignore", "_workspace/\n__pycache__/\nsupervisor-home/\n")
        self.repo.write("plan_check.py", "def valid_goal(goal):\n    return bool(goal.strip())\n")
        self.repo.write("test_plan_check.py", (
            "import unittest\nfrom plan_check import valid_goal\n"
            "class GoalTest(unittest.TestCase):\n"
            "    def test_empty_goal_is_invalid(self):\n"
            "        self.assertFalse(valid_goal('  '))\n"
            "        self.assertTrue(valid_goal('complete team tasks'))\n"))
        env = patch.dict(os.environ, {
            "SUPERVISOR_HOME": str(self.root / "supervisor-home"),
            "REGISTRY_HOME": str(self.root / "registry-home")})
        env.start()
        self.addCleanup(env.stop)
        self.company = db.connect(self.root)
        self.harness = harness_db.connect(self.root)
        self.addCleanup(self.company.close)
        self.addCleanup(self.harness.close)
        self.orchestrator = Orchestrator(self.company)
        self.project_id = create_project(self.company, "Student TaskBoard", request())
        self.identity = project_request(self.company, self.project_id)
        self.company.execute("UPDATE projects SET state=? WHERE id=?",
                             (state.VALIDATION, self.project_id))
        self.company.commit()
        self.commands = {
            "build_command": "python -m compileall -q plan_check.py test_plan_check.py",
            "test_command": "python -m unittest test_plan_check -q",
            "regression_command": "python -m unittest test_plan_check -q",
        }

    def save(self, artifact_type: str, **overrides) -> dict:
        payload = sample(artifact_type, self.project_id, **overrides)
        body = {key: value for key, value in payload.items() if key not in {
            "artifact_id", "artifact_type", "project_id", "schema_version",
            "created_at"}}
        return self.orchestrator.save_artifact(self.project_id,
                                               artifact_type, **body)

    def complete(self, task_id: int, *, target: dict | None = None,
                 verdict: str = "PASS", findings: list[str] | None = None) -> None:
        goal_id = self.harness.execute("SELECT goal_id FROM tasks WHERE id=?",
                                       (task_id,)).fetchone()[0]
        harness_tasks.refresh_ready(self.harness, goal_id)
        promote_governed_review(self.root, task_id, artifact_review_target=target,
                                artifact_review_verdict=verdict,
                                artifact_review_findings=findings)
        report = harness_validate.evaluate(self.harness, task_id, self.root)
        if not report.ok:
            harness_validate.collect(self.harness, task_id, self.root)
            report = harness_validate.evaluate(self.harness, task_id, self.root)
        self.assertTrue(report.ok, report.render())
        harness_tasks.transition(self.harness, task_id, harness_states.COMPLETED,
                                 "gate", "governed test fixture PASS")
        harness_tasks.refresh_ready(self.harness, goal_id)

    def reviewed_plan(self, perspective: str = "PRODUCT", *,
                      verdict: str = "PASS", findings: list[str] | None = None,
                      initial_plan: dict | None = None) -> dict:
        report = self.save(contracts.VALIDATION_REPORT)
        current = initial_plan or spec(self.identity["request_id"])
        product = self.save(contracts.PRODUCT_SPEC, **current,
                            source_artifacts=[report["artifact_id"]])
        goal = create_goal(self.company, self.harness, self.project_id, "Product plan")
        producer = request_work(
            self.company, self.harness, self.root, project_id=self.project_id,
            goal_id=goal, objective="Plan TaskBoard MVP",
            acceptance_criteria=["project criteria covered"],
            required_capability="product.plan", expected_artifact_kind="PRODUCT_SPEC",
            validation_commands=self.commands)
        self.complete(producer)
        link = link_artifact(
            self.company, self.harness, self.root, project_id=self.project_id,
            logical_kind="PRODUCT_SPEC", origin="COMPANY",
            artifact_id=product["artifact_id"], producer_task_id=producer)
        reviewer = request_work(
            self.company, self.harness, self.root, project_id=self.project_id,
            goal_id=goal, objective="Independent PRODUCT plan Review",
            acceptance_criteria=["exact plan version reviewed"],
            required_capability="quality.review",
            expected_artifact_kind="ARTIFACT_REVIEW_REPORT",
            artifact_refs=[link["link_id"]], required_for_delivery=False,
            review_perspective=perspective, validation_commands=self.commands)
        self.complete(reviewer, target=link, verdict=verdict, findings=findings)
        if verdict == "PASS":
            record_artifact_review(self.company, self.harness, self.root,
                                   link_id=link["link_id"], review_task_id=reviewer)
        else:
            record_product_review_findings(self.company, self.harness, self.root,
                                           link_id=link["link_id"],
                                           review_task_id=reviewer)
        return {"report": report, "product": product, "link": link,
                "producer": producer, "reviewer": reviewer}

    def test_exact_governed_plan_can_pass_authoritative_planning_gate(self):
        chain = self.reviewed_plan()
        with self.assertRaisesRegex(DesignError, "authoritative planning transition"):
            DesignLead(self.orchestrator).draft(self.project_id)
        self.assertEqual(planning_conditions(self.company, self.harness,
                                             self.root, self.project_id), [])
        result = self.orchestrator.evaluate(self.project_id, state.PRODUCT_READY)
        self.assertTrue(result.ok, result.report())
        self.orchestrator.transition(self.project_id, state.PRODUCT_READY)
        self.assertEqual(self.orchestrator.state_of(self.project_id),
                         state.PRODUCT_READY)
        design = DesignLead(self.orchestrator).draft(self.project_id)
        self.assertEqual(design["product_spec_artifact_id"],
                         chain["product"]["artifact_id"])
        self.assertNotEqual(chain["producer"], chain["reviewer"])
        metrics = planning_snapshot(self.company, self.harness, self.project_id)
        self.assertEqual(metrics["product_review_attempts"], 1)
        self.assertEqual(metrics["planning_findings"], 0)
        self.assertEqual(metrics["project_criteria_covered"], 1)
        self.assertEqual(metrics["first_pass_product_review"], "PASS")

    def test_completed_plan_can_run_real_current_test_without_reopening_task(self):
        chain = self.reviewed_plan()
        (self.root / "maintenance.py").write_text("CURRENT = True\n")
        self.assertIn("PRODUCT_PLANNING_TASK_INCOMPLETE", planning_conditions(
            self.company, self.harness, self.root, self.project_id))
        with self.assertRaisesRegex(ValueError, "ProductSpec link is missing"):
            revalidate_completed_product_plan(self.root, self.project_id + 1)
        result = revalidate_completed_product_plan(self.root, self.project_id)
        self.assertTrue(result["ok"])
        self.assertFalse(result["reused"])
        self.assertEqual(harness_tasks.resolve_task(
            self.harness, chain["producer"])["status"], "COMPLETED")
        run = self.harness.execute("SELECT * FROM runs WHERE id=?",
                                   (result["run_id"],)).fetchone()
        self.assertEqual((run["kind"], run["result"], run["fingerprint"]),
                         ("test", "pass", result["fingerprint"]))
        reused = revalidate_completed_product_plan(self.root, self.project_id)
        self.assertEqual(reused["run_id"], result["run_id"])
        self.assertTrue(reused["reused"])
        # This older fixture has no product.plan-capable Producer assignment,
        # so current deterministic revalidation cannot invent completion
        # provenance. The exact unchanged Product Review itself is not stale
        # merely because unrelated control-plane source changed.
        remaining = planning_conditions(
            self.company, self.harness, self.root, self.project_id)
        self.assertIn("PRODUCT_PLANNING_TASK_INCOMPLETE", remaining)
        self.assertNotIn("PRODUCT_REVIEW_MISSING_OR_STALE", remaining)

    def test_si_lifecycle_uses_exact_planning_gate_without_fake_market_report(self):
        chain = self.reviewed_plan()
        # The shared legacy fixture creates a market ValidationReport.  This
        # SI-only fixture intentionally removes it to prove that the current
        # independently reviewed planning contract, not synthetic research,
        # controls this transition.
        self.company.execute(
            "DELETE FROM artifacts WHERE project_id=? AND artifact_type=?",
            (self.project_id, contracts.VALIDATION_REPORT))
        self.company.execute("UPDATE projects SET state=? WHERE id=?",
                             (state.DISCOVERY, self.project_id))
        self.company.commit()
        self.assertIsNone(self.orchestrator.artifact(
            self.project_id, contracts.OPPORTUNITY_BRIEF))
        self.assertIsNone(self.orchestrator.artifact(
            self.project_id, contracts.VALIDATION_REPORT))
        self.assertTrue(self.orchestrator.evaluate(
            self.project_id, state.VALIDATION).ok)
        self.orchestrator.transition(self.project_id, state.VALIDATION)
        self.assertTrue(self.orchestrator.evaluate(
            self.project_id, state.PRODUCT_READY).ok)
        self.orchestrator.transition(self.project_id, state.PRODUCT_READY)
        self.assertEqual(self.orchestrator.state_of(self.project_id),
                         state.PRODUCT_READY)
        design = DesignLead(self.orchestrator).draft(self.project_id)
        self.assertEqual(design["product_spec_artifact_id"],
                         chain["product"]["artifact_id"])

    def test_exact_product_review_can_be_reused_only_for_its_plan_producer(self):
        chain = self.reviewed_plan()
        with patch("company.planning_completion._producer_capable",
                   return_value=True):
            review_run = product_review_run(self.harness, self.root,
                                            chain["producer"])
            self.assertIsInstance(review_run, int)
            # The artifact Review is exact and reusable by Company planning,
            # but the current Harness completion contract does not accept a
            # Review run owned by a different Task.  It cannot be laundered
            # into the producer Task's normal Review evidence.
            self.harness.execute(
                "UPDATE runs SET fingerprint='stale-fixture-source'"
                " WHERE task_id=? AND kind='review'", (chain["producer"],))
            self.harness.commit()
            completion = harness_validate.evaluate(
                self.harness, chain["producer"], self.root)
            self.assertFalse(completion.ok)
            self.assertFalse(next(check for check in completion.checks
                                  if check.name == "acceptance").ok)
            # Company planning may consume the exact cross-Task ProductReview
            # and the historical gated completion without granting that Review
            # a fictitious Harness source-review provenance row.
            self.assertEqual(planning_conditions(self.company, self.harness,
                                                 self.root, self.project_id), [])
            self.assertEqual(self.harness.execute(
                "SELECT task_id,kind FROM runs WHERE id=?", (review_run,)
            ).fetchone()["task_id"], chain["reviewer"])
            self.assertIsNone(product_review_run(self.harness, self.root,
                                                  chain["reviewer"]))
            # A newer Plan cannot borrow the old Review, even within one Project.
            newer = self.save(contracts.PRODUCT_SPEC, **spec(self.identity["request_id"]),
                              source_artifacts=[chain["product"]["artifact_id"]])
            other = request_work(
                self.company, self.harness, self.root, project_id=self.project_id,
                goal_id=self.harness.execute(
                    "SELECT goal_id FROM tasks WHERE id=?", (chain["producer"],)
                ).fetchone()[0], objective="Rework exact Product Plan",
                acceptance_criteria=["new plan is reviewed"],
                required_capability="product.plan", expected_artifact_kind="PRODUCT_SPEC",
                artifact_refs=[chain["link"]["link_id"]])
            link_artifact(self.company, self.harness, self.root,
                          project_id=self.project_id, logical_kind="PRODUCT_SPEC",
                          origin="COMPANY", artifact_id=newer["artifact_id"],
                          producer_task_id=other)
            self.assertIsNone(product_review_run(self.harness, self.root,
                                                  chain["producer"]))

    def test_completed_exact_product_reviewer_can_request_finding_rework(self):
        chain = self.reviewed_plan(
            verdict="FAIL", findings=["Core flow has no recovery path"])
        finding = harness_tasks.open_findings(
            self.harness, chain["producer"])[0]
        assignments = [item for item in durable.list_runtime_assignments(
            root=self.root) if item["task_id"] == chain["reviewer"]
            and item["agent_manifest_id"] == "code-reviewer"]
        self.assertEqual(len(assignments), 1)
        self.assertEqual(assignments[0]["lifecycle"], "ENDED")
        values = dict(
            project_id=self.project_id, finding_id=finding["id"],
            affected_link_id=chain["link"]["link_id"],
            requester_task_id=chain["reviewer"],
            requester_assignment_id=assignments[0]["assignment_id"],
            required_capability="product.plan",
            correction="Add recovery path", acceptance_criteria=["flow recovers"],
            validation_commands=self.commands)
        with self.assertRaises(DeliverySpineError):
            create_rework(self.company, self.harness, self.root,
                          **{**values, "requester_assignment_id": "ra_forged"})
        (self.root / "maintenance.txt").write_text("unrelated source edit")
        task_id = create_rework(self.company, self.harness, self.root, **values)
        self.assertEqual(create_rework(self.company, self.harness, self.root,
                                       **values), task_id)

    def test_dispatcher_product_review_input_is_exact_and_stale_plan_rejected(self):
        chain = self.reviewed_plan()
        reviewer = self.harness.execute(
            "SELECT * FROM tasks WHERE id=?", (chain["reviewer"],)).fetchone()
        automated = self.harness.execute(
            "SELECT p.automated_allowed,p.project_id FROM task_execution_policies b"
            " JOIN execution_policies p ON p.policy_ref=b.policy_ref"
            " AND p.policy_version=b.policy_version WHERE b.task_id=?",
            (chain["reviewer"],)).fetchone()
        self.assertEqual((automated["automated_allowed"], automated["project_id"]),
                         (1, self.project_id))
        package = governed_product_review_package(self.root, reviewer)
        self.assertEqual(package["binding"]["target_link_id"],
                         chain["link"]["link_id"])
        self.assertEqual(package["binding"]["target_artifact_sha256"],
                         chain["link"]["artifact_sha256"])
        context = json.loads(package["context"].split("\n", 1)[1])
        self.assertEqual(context["original_request"],
                         self.identity["contract"]["original_request"])
        self.assertIn("completion changes task status to done", package["context"])
        self.save(contracts.PRODUCT_SPEC, **spec(self.identity["request_id"]))
        with self.assertRaisesRegex(ProductReviewError, "stale"):
            governed_product_review_package(self.root, reviewer)

    def test_product_review_receives_canonical_clarification_and_prior_findings(self):
        first = spec(self.identity["request_id"])
        question = {"id": "Q1", "version": 1,
                    "question": "Do teammates share project data?",
                    "severity": "BLOCKING", "status": "OPEN"}
        first["planning"]["questions"] = [question]
        chain = self.reviewed_plan(
            verdict="FAIL", initial_plan=first,
            findings=["Sharing scope is unresolved"])
        self.company.execute("BEGIN IMMEDIATE")
        answer = record_answer(
            self.company, project_id=self.project_id, clarification_id="Q1",
            expected_plan_id=chain["product"]["artifact_id"],
            expected_question_sha256=question_hash(question),
            answer="Team members share one project", principal_id="human-principal:founder",
            web_receipt_id="wcr_exact_review_input")
        self.company.commit()
        revised = spec(self.identity["request_id"])
        revised["planning"]["questions"] = [{**question, "status": "RESOLVED",
                                              "answer_id": answer["answer_id"]}]
        product = self.save(contracts.PRODUCT_SPEC, **revised,
                            source_artifacts=[chain["product"]["artifact_id"]])
        link = link_artifact(
            self.company, self.harness, self.root, project_id=self.project_id,
            logical_kind="PRODUCT_SPEC", origin="COMPANY",
            artifact_id=product["artifact_id"], producer_task_id=chain["producer"])
        reviewer_id = request_work(
            self.company, self.harness, self.root, project_id=self.project_id,
            goal_id=self.harness.execute(
                "SELECT goal_id FROM tasks WHERE id=?", (chain["producer"],)
            ).fetchone()[0], objective="Review exact revised Product Plan",
            acceptance_criteria=["review revised Plan"],
            required_capability="quality.review",
            expected_artifact_kind="ARTIFACT_REVIEW_REPORT",
            artifact_refs=[link["link_id"]], required_for_delivery=False,
            review_perspective="PRODUCT", validation_commands=self.commands)
        reviewer = self.harness.execute(
            "SELECT * FROM tasks WHERE id=?", (reviewer_id,)).fetchone()
        content = governed_product_review_package(self.root, reviewer)["content"]
        self.assertEqual(content["authenticated_clarification_answers"][0]["answer"],
                         "Team members share one project")
        self.assertEqual(content["authenticated_clarification_answers"][0]["answer_id"],
                         answer["answer_id"])
        self.assertIn("Sharing scope is unresolved",
                      content["prior_product_review_findings"][0]["detail"])
        self.assertEqual(content["prior_product_review_findings"][0]["plan_version"], 1)

    def test_plan_revision_and_open_question_invalidate_old_review(self):
        chain = self.reviewed_plan()
        newer = spec(self.identity["request_id"])
        newer["planning"]["questions"] = [{
            "id": "Q1", "version": 1,
            "question": "who may access private tasks?",
            "severity": "BLOCKING", "status": "OPEN"}]
        self.save(contracts.PRODUCT_SPEC, **newer,
                  source_artifacts=[chain["report"]["artifact_id"]])
        result = self.orchestrator.evaluate(self.project_id, state.PRODUCT_READY)
        self.assertFalse(result.ok)
        self.assertTrue(any("BLOCKING_CLARIFICATION_OPEN" in reason
                            for reason in result.reasons), result.report())
        self.assertTrue(any("CURRENT_PRODUCT_PLAN_UNLINKED" in reason
                            for reason in result.reasons), result.report())

    def test_open_product_finding_cannot_be_overridden_by_review_pass(self):
        chain = self.reviewed_plan()
        harness_tasks.add_finding(
            self.harness, chain["producer"], "acceptance", "major",
            "core flow omits the task completion failure path")
        result = self.orchestrator.evaluate(self.project_id, state.PRODUCT_READY)
        self.assertFalse(result.ok)
        self.assertTrue(any("PLANNING_FINDING_OPEN" in reason
                            for reason in result.reasons), result.report())

    def test_code_review_pass_is_not_product_review(self):
        self.reviewed_plan(perspective="CODE")
        result = self.orchestrator.evaluate(self.project_id, state.PRODUCT_READY)
        self.assertFalse(result.ok)
        self.assertTrue(any("PRODUCT_REVIEW_MISSING_OR_STALE" in reason
                            for reason in result.reasons), result.report())

    def test_governed_product_fail_creates_canonical_finding_not_a_pass(self):
        chain = self.reviewed_plan(verdict="FAIL", findings=[
            "Chat was added without client goal or requirement support"])
        findings = harness_tasks.open_findings(self.harness, chain["producer"])
        self.assertEqual(len(findings), 1)
        self.assertIn("Chat was added", findings[0]["detail"])
        again = record_product_review_findings(
            self.company, self.harness, self.root,
            link_id=chain["link"]["link_id"],
            review_task_id=chain["reviewer"])
        self.assertEqual(again, [findings[0]["id"]])
        result = self.orchestrator.evaluate(self.project_id, state.PRODUCT_READY)
        self.assertFalse(result.ok)
        self.assertTrue(any("PLANNING_FINDING_OPEN" in reason
                            for reason in result.reasons), result.report())

    def test_completed_product_fail_is_reconciled_and_missing_finding_blocks_gate(self):
        with patch("tests.test_planning_quality.record_product_review_findings",
                   return_value=[]):
            chain = self.reviewed_plan(
                verdict="FAIL", findings=["Product criterion is untestable"])
        self.assertEqual([], harness_tasks.open_findings(
            self.harness, chain["producer"]))
        reasons = planning_conditions(self.company, self.harness,
                                      self.root, self.project_id)
        self.assertIn("PRODUCT_REVIEW_FINDING_MISSING", reasons)
        first = record_failed_product_review(
            self.root, self.harness, chain["reviewer"])
        self.assertEqual(1, len(first))
        self.assertEqual(first, record_failed_product_review(
            self.root, self.harness, chain["reviewer"]))
        self.assertEqual([], reconcile_failed_product_reviews(
            self.root, self.harness))
        self.assertNotIn("PRODUCT_REVIEW_FINDING_MISSING", planning_conditions(
            self.company, self.harness, self.root, self.project_id))
        self.assertIn("PLANNING_FINDING_OPEN", planning_conditions(
            self.company, self.harness, self.root, self.project_id))

    def test_new_plan_pass_cannot_bypass_older_unprojected_product_fail(self):
        with patch("tests.test_planning_quality.record_product_review_findings",
                   return_value=[]):
            first = self.reviewed_plan(
                verdict="FAIL", findings=["MVP scope lacks client basis"])
        self.assertFalse(harness_tasks.open_findings(
            self.harness, first["producer"]))
        self.reviewed_plan()
        reasons = planning_conditions(self.company, self.harness,
                                      self.root, self.project_id)
        self.assertIn("PRODUCT_REVIEW_FINDING_MISSING", reasons)
        self.assertFalse(self.orchestrator.evaluate(
            self.project_id, state.PRODUCT_READY).ok)

    def test_controlled_plan_fail_rework_v2_review_and_gate(self):
        bad = spec(self.identity["request_id"])
        bad["planning"]["requirements"][0]["acceptance_criteria"] = [
            "Make task completion easy"]
        chain = self.reviewed_plan(
            verdict="FAIL", initial_plan=bad,
            findings=["The core acceptance criterion 'easy' is untestable"])
        finding_id = harness_tasks.open_findings(
            self.harness, chain["producer"])[0]["id"]
        self.assertFalse(self.orchestrator.evaluate(
            self.project_id, state.PRODUCT_READY).ok)
        goal = self.harness.execute(
            "SELECT goal_id FROM tasks WHERE id=?", (chain["producer"],)
        ).fetchone()[0]
        coordinator = request_work(
            self.company, self.harness, self.root, project_id=self.project_id,
            goal_id=goal, objective="Coordinate Product planning rework",
            acceptance_criteria=["assign correction"],
            required_capability="quality.review", expected_artifact_kind="QA_REPORT",
            required_for_delivery=False, validation_commands=self.commands)
        harness_tasks.refresh_ready(self.harness, goal)
        harness_tasks.start(self.harness, coordinator)
        durable.acquire(self.harness, coordinator, root=self.root)
        assignment = durable.begin_runtime_assignment(
            coordinator, agent_manifest_id="code-reviewer", root=self.root,
            run_id="planning-dogfood-coordinator", provider="codex", role="WORKER")
        rework = create_rework(
            self.company, self.harness, self.root,
            project_id=self.project_id, finding_id=finding_id,
            affected_link_id=chain["link"]["link_id"],
            requester_task_id=coordinator,
            requester_assignment_id=assignment["assignment_id"],
            required_capability="product.plan",
            correction="Make task completion criterion observable",
            acceptance_criteria=["criterion states status changes to done"],
            validation_commands=self.commands)
        self.assertFalse(self.orchestrator.evaluate(
            self.project_id, state.PRODUCT_READY).ok)
        corrected = spec(self.identity["request_id"])
        v2 = self.save(contracts.PRODUCT_SPEC, **corrected,
                       source_artifacts=[chain["report"]["artifact_id"]])
        self.complete(rework)
        v2_link = link_artifact(
            self.company, self.harness, self.root, project_id=self.project_id,
            logical_kind="PRODUCT_SPEC", origin="COMPANY",
            artifact_id=v2["artifact_id"], producer_task_id=rework)
        attach_revised_artifact(self.company, self.root, finding_id,
                                v2_link["link_id"])
        self.assertEqual((chain["link"]["version"], v2_link["version"]), (1, 2))
        self.assertFalse(self.orchestrator.evaluate(
            self.project_id, state.PRODUCT_READY).ok)
        with patch("company.planning_completion._producer_capable",
                   return_value=True):
            with self.assertRaisesRegex(ValueError, "independent Review"):
                resolve_product_finding(
                    self.harness, self.root, finding_id,
                    correction_excerpt="completion changes task status to done",
                    reason="v2 makes the outcome observable")
        self.assertFalse(self.orchestrator.evaluate(
            self.project_id, state.PRODUCT_READY).ok)
        reviewer = request_work(
            self.company, self.harness, self.root, project_id=self.project_id,
            goal_id=goal, objective="Review corrected Product Plan v2",
            acceptance_criteria=["exact v2 Product Review"],
            required_capability="quality.review",
            expected_artifact_kind="ARTIFACT_REVIEW_REPORT",
            artifact_refs=[v2_link["link_id"]], required_for_delivery=False,
            review_perspective="PRODUCT", validation_commands=self.commands)
        self.complete(reviewer, target=v2_link)
        record_artifact_review(self.company, self.harness, self.root,
                               link_id=v2_link["link_id"], review_task_id=reviewer)
        with patch("company.planning_completion._producer_capable",
                   return_value=True):
            with self.assertRaisesRegex(ValueError, "specific correction"):
                resolve_product_finding(
                    self.harness, self.root, finding_id,
                    correction_excerpt="unsupported content not in the Plan",
                    reason="invented correction")
            resolution_run = resolve_product_finding(
                self.harness, self.root, finding_id,
                correction_excerpt="completion changes task status to done",
                reason="v2 makes the outcome observable and fresh Product Review passed")
        self.assertEqual(self.harness.execute(
            "SELECT kind FROM runs WHERE id=?", (resolution_run,)
        ).fetchone()[0], "planning_resolution")
        self.assertTrue(self.orchestrator.evaluate(
            self.project_id, state.PRODUCT_READY).ok)
        metrics = planning_snapshot(self.company, self.harness, self.project_id)
        self.assertEqual(metrics["first_pass_product_review"], "FAIL")
        self.assertEqual(metrics["planning_rework_tasks"], 1)

    def test_late_plan_revision_cannot_escape_release_gate(self):
        self.reviewed_plan()
        self.company.execute("UPDATE projects SET state=? WHERE id=?",
                             (state.BUILD_READY, self.project_id))
        self.company.commit()
        newer = spec(self.identity["request_id"])
        newer["planning"]["scope"]["must"] = ["create tasks", "export tasks"]
        self.save(contracts.PRODUCT_SPEC, **newer)
        result = self.orchestrator.evaluate(self.project_id, state.RELEASE_READY)
        self.assertFalse(result.ok)
        self.assertTrue(any("CURRENT_PRODUCT_PLAN_UNLINKED" in reason
                            for reason in result.reasons), result.report())
        self.assertIn("DESIGN_PLAN_VERSION_MISMATCH", result.reasons)
