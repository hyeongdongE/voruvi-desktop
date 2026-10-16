"""Observed Project #10 Task/Product AC collision; no Provider fixtures as proof."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from harness import db, tasks
from supervisor.cli import _canonical_implementation_review_scope


class ImplementationReviewScopeTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.conn = db.connect(self.root)
        self.addCleanup(self.conn.close)
        self.goal = tasks.create_goal(self.conn, "Project scope test")

    def task(self, capability, criteria, project_id=10):
        return tasks.create_task(self.conn, self.goal, "Do not infer scope from goal",
                                 criteria, validation={"required_capability": capability,
                                                       "project_id": project_id})

    def test_backend_uses_exact_task_criteria_in_distinct_namespace(self):
        criteria = ["Selected-field updates preserve omitted values",
                    "Actual tests and build pass"]
        task = self.task("backend.implement", criteria)
        context = _canonical_implementation_review_scope(self.root, task)
        contract = json.loads(context.split("\n")[2])
        self.assertEqual(contract["task_id"], task)
        self.assertEqual(contract["project_id"], 10)
        self.assertEqual([r["text"] for r in contract["task_acceptance_criteria"]], criteria)
        self.assertEqual(contract["task_acceptance_criteria"][0]["id"], f"TASK-{task}-AC-1")
        self.assertIn("Real missing Task evidence", context)
        self.assertIn("independently required", context)

    def test_frontend_browser_requirement_is_not_dropped(self):
        task = self.task("frontend.implement", ["Verify mobile browser recovery"])
        context = _canonical_implementation_review_scope(self.root, task)
        self.assertIn("Verify mobile browser recovery", context)
        self.assertIn("still require relevant verification", context)

    def test_nonproject_and_other_roles_keep_existing_scope(self):
        self.assertEqual(_canonical_implementation_review_scope(self.root, None), "")
        task = self.task("backend.implement", ["Company maintenance"], project_id=None)
        self.assertEqual(_canonical_implementation_review_scope(self.root, task), "")
        task = self.task("quality.review", ["Inspect product"])
        self.assertEqual(_canonical_implementation_review_scope(self.root, task), "")

    def test_reporter_nonexecution_is_not_a_future_measurement_failure(self):
        from supervisor.pipeline import _prompt
        from supervisor.artifacts import Handoff, TEST_EVIDENCE
        prompt = _prompt(TEST_EVIDENCE, "Verify current backend",
                         SimpleNamespace(render=lambda: "fixture"), Handoff(), [])
        self.assertIn("passed=false", prompt)
        self.assertIn("SANDBOX_NOT_RUN:", prompt)
        self.assertIn("아직 측정 결과가 없다는 이유만으로", prompt)
        self.assertIn("실제 측정이 실패하면", prompt)
        self.assertIn("테스트 정의의 실제 공백", prompt)

    def test_rework_receives_actual_prior_measurement_without_future_pass(self):
        from supervisor.pipeline import _prompt
        from supervisor.artifacts import Artifact, Handoff, IMPLEMENTATION, TEST_EVIDENCE, CODE_REVIEW
        handoff = Handoff()
        measured = Artifact(TEST_EVIDENCE, "test-engineer", body={
            "command": "python -m unittest", "passed": True,
            "output": "SUPERVISOR_MEASURED_PASS: 20 tests OK",
            "supervisor_source_identity": {"before_fingerprint": "A", "after_fingerprint": "A"},
            "supervisor_build_evidence": {"command": "python -m py_compile app.py", "passed": True}})
        handoff.put(measured)
        handoff.put(Artifact(CODE_REVIEW, "code-reviewer", body={
            "findings": [{"severity": "major", "summary": "Report contradicts measured tests"}],
            "requirement_coverage": {"TASK-309-AC-8": "violated"}}))
        facts = SimpleNamespace(render=lambda: "fixture")
        prompt = _prompt(IMPLEMENTATION, "Correct report", facts, handoff, ["Fix the report"])
        self.assertIn(measured.artifact_id, prompt)
        self.assertIn("20 tests OK", prompt)
        self.assertIn("supervisor_source_identity", prompt)
        self.assertIn("Report contradicts measured tests", prompt)
        self.assertIn("not a promise", prompt)
        self.assertIn("normal test stage still executes again", prompt)
        initial = _prompt(IMPLEMENTATION, "First implementation", facts, handoff, [])
        self.assertNotIn("Prior in-run measured verification", initial)

    def test_implementation_keeps_pending_verification_as_limitation_not_defect(self):
        from supervisor.pipeline import _prompt
        from supervisor.artifacts import Handoff, IMPLEMENTATION
        prompt = _prompt(IMPLEMENTATION, "Verify backend",
                         SimpleNamespace(render=lambda: "fixture"), Handoff(), [])
        self.assertIn("summary의 검증 한계", prompt)
        self.assertIn("findings에 major/blocker를 만들지 마라", prompt)
        self.assertIn("검증 PASS를 가정", prompt)
        self.assertIn("테스트 시나리오 누락", prompt)
        self.assertIn("findings로 제출", prompt)
        self.assertIn("최상위 status는 COMPLETED", prompt)
        self.assertIn("Task 완료, 테스트 PASS, Review PASS", prompt)
        self.assertIn("실제 필요한 구현/파일 작업", prompt)
