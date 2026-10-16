"""Cross-root Project execution never infers a customer root from cwd."""
from __future__ import annotations

import subprocess
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from company import db as company_db
from company.delivery_spine import (artifact_link, create_goal, create_project,
                                    link_artifact, request_work)
from company.project_source import ProjectSourceError, bind_source, source_identity
from company.freshness import problems as engineering_freshness_problems
from company.adapters.engineering import EngineeringRequest, HarnessRunner, parse_run_id
from harness import (db as harness_db, execution_authority, fingerprint,
                     gate, source_root, tasks)
from harness.dispatcher import _supervisor_args
from harness.dispatcher import ReadyTaskDispatcher
from tests.governed_review_fixture import promote_governed_review
from harness import durable
from supervisor.workspace import open_workspace
import json
from argparse import Namespace
from supervisor.cli import cmd_go
from company.browser_quality import (BrowserQAError, capture_browser,
                                     register_browser_report,
                                     verify_browser_evidence)


def _git(path: Path) -> None:
    path.mkdir()
    subprocess.run(["git", "init", "-q", str(path)], check=True)


def _request() -> dict:
    return {
        "original_request": "Build a real customer application.",
        "business_goal": "Deliver a working application",
        "target_users": ["customer"], "scope": ["core workflow"],
        "constraints": [], "references": [], "quality_expectations": [],
        "delivery_expectations": [],
        "project_acceptance_criteria": ["workflow works"],
        "required_artifacts": ["IMPLEMENTATION"],
        "required_quality_dimensions": ["FUNCTIONAL"],
    }


class ProjectSourceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="project-source-")
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.control = base / "company"
        self.customer = base / "customer-a"
        self.other = base / "customer-b"
        for path in (self.control, self.customer, self.other):
            _git(path)
        (self.control / ".gitignore").write_text("_workspace/\n")
        self.company = company_db.connect(self.control)
        self.harness = harness_db.connect(self.control)
        self.addCleanup(self.company.close)
        self.addCleanup(self.harness.close)
        self.project = create_project(self.company, "Customer A", _request())
        self.goal = create_goal(self.company, self.harness, self.project, "Implement")

    def make_task(self, objective="Implement customer workflow", validation_commands=None):
        return request_work(
            self.company, self.harness, self.control,
            project_id=self.project, goal_id=self.goal,
            objective=objective,
            acceptance_criteria=["workflow works"],
            required_capability="frontend.implement",
            expected_artifact_kind="IMPLEMENTATION",
            validation_commands=validation_commands,
        )

    def test_missing_root_fails_closed_then_dispatch_uses_exact_binding(self):
        old_task = self.make_task()
        with self.assertRaisesRegex(source_root.SourceRootError, "missing"):
            source_root.require_dispatch_source(self.harness, self.control, old_task)
        identity = bind_source(self.company, self.control,
                               self.project, self.customer)
        self.assertEqual(identity["source_root"], str(self.customer))
        with self.assertRaisesRegex(source_root.SourceRootError, "predates"):
            source_root.require_dispatch_source(self.harness, self.control, old_task)
        self.task_id = self.make_task("Implement customer workflow after binding")
        self.assertEqual(source_root.for_task(self.harness, self.control,
                                              self.task_id), self.customer)
        task = tasks.resolve_task(self.harness, self.task_id)
        args = _supervisor_args(self.control, task, "run-one",
                                source_root=self.customer)
        self.assertEqual(args.repo, str(self.customer))
        self.assertEqual(args.canonical_root, str(self.control))

    def test_dispatch_blocks_unbound_customer_work_before_claim(self):
        task_id = self.make_task()
        tasks.refresh_ready(self.harness, self.goal)
        result = ReadyTaskDispatcher(self.control).dispatch_once(task_id=task_id)
        self.assertEqual(result.outcome, "BLOCKED_CONTEXT")
        self.assertIn("source", result.detail)
        self.assertEqual(tasks.resolve_task(self.harness, task_id)["status"],
                         "BLOCKED")
        self.assertIsNone(execution_authority.active_claim_for_task(
            self.harness, task_id))
        self.assertNotEqual(cmd_go(Namespace(
            repo=str(self.control), canonical_root=str(self.control),
            task_id=task_id, provider_execution_mode="LEGACY")), 0)

    def test_unbound_customer_browser_qa_cannot_fall_back_to_company(self):
        qa_task = request_work(
            self.company, self.harness, self.control,
            project_id=self.project, goal_id=self.goal,
            objective="Render customer app", acceptance_criteria=["rendered"],
            required_capability="test.run",
            expected_artifact_kind="BROWSER_QA_REPORT",
        )
        with self.assertRaisesRegex(source_root.SourceRootError, "missing"):
            source_root.require_dispatch_source(
                self.harness, self.control, qa_task)
        bind_source(self.company, self.control, self.project, self.customer)
        with self.assertRaisesRegex(source_root.SourceRootError, "predates"):
            source_root.require_dispatch_source(
                self.harness, self.control, qa_task)

    def test_wrong_roots_and_cross_project_binding_rejected(self):
        with self.assertRaisesRegex(ProjectSourceError, "distinct"):
            bind_source(self.company, self.control, self.project, self.control)
        bind_source(self.company, self.control, self.project, self.customer)
        with self.assertRaisesRegex(ProjectSourceError, "immutable"):
            bind_source(self.company, self.control, self.project, self.other)
        second = create_project(self.company, "Customer B", _request())
        with self.assertRaisesRegex(ProjectSourceError, "another Project"):
            bind_source(self.company, self.control, second, self.customer)

    def test_customer_mutation_changes_fingerprint_not_company_fingerprint(self):
        bind_source(self.company, self.control, self.project, self.customer)
        self.task_id = self.make_task()
        control_before = fingerprint.worktree_fingerprint(self.control)
        customer_before = source_identity(self.company, self.control,
                                          self.project)["source_fingerprint"]
        (self.customer / "app.ts").write_text("export const version = 1;\n")
        customer_after = source_identity(self.company, self.control,
                                         self.project)["source_fingerprint"]
        self.assertNotEqual(customer_before, customer_after)
        self.assertEqual(control_before, fingerprint.worktree_fingerprint(
            self.control))
        self.assertEqual(gate.evaluate(self.harness, self.task_id,
                                       self.control).fingerprint, customer_after)

    def test_customer_memory_source_is_not_excluded_like_company_memory(self):
        bind_source(self.company, self.control, self.project, self.customer)
        customer_before = source_identity(
            self.company, self.control, self.project)["source_fingerprint"]
        control_before = fingerprint.worktree_fingerprint(self.control)
        (self.customer / "memory").mkdir()
        (self.customer / "memory" / "app.ts").write_text("export const value = 1;\n")
        self.assertNotEqual(customer_before, source_identity(
            self.company, self.control, self.project)["source_fingerprint"])
        (self.control / "memory").mkdir()
        (self.control / "memory" / "note.md").write_text("company note\n")
        self.assertEqual(control_before, fingerprint.worktree_fingerprint(self.control))

    def test_customer_memory_edit_stales_governed_review(self):
        bind_source(self.company, self.control, self.project, self.customer)
        task_id = self.make_task()
        tasks.refresh_ready(self.harness, self.goal)
        (self.customer / "memory").mkdir()
        source = self.customer / "memory" / "app.ts"
        promote_governed_review(
            self.control, task_id,
            on_producer=lambda _: source.write_text("export const value = 1;\n"),
            artifact_outputs=[{"kind": "IMPLEMENTATION", "body": {
                "entrypoint": "memory/app.ts"}}],
        )
        self.assertTrue(gate.evaluate(self.harness, task_id, self.control).ok)
        source.write_text("export const value = 2;\n")
        self.assertFalse(gate.evaluate(self.harness, task_id, self.control).ok)

    def test_company_engineering_freshness_tracks_customer_not_control(self):
        bind_source(self.company, self.control, self.project, self.customer)
        product = {"artifact_id": "ProductSpec-current"}
        design = {"artifact_id": "DesignSpec-current"}
        result = {"source_artifacts": [product["artifact_id"],
                                       design["artifact_id"]],
                  "fingerprint": source_identity(
                      self.company, self.control, self.project)["source_fingerprint"]}
        self.assertEqual(engineering_freshness_problems(
            self.company, self.project, result, product, design), [])
        (self.customer / "app.ts").write_text("export const changed = true;\n")
        self.assertIn("ENGINEERING_PROJECT_SOURCE_STALE",
                      engineering_freshness_problems(
                          self.company, self.project, result, product, design))

    def test_engineering_result_accepts_only_current_reviewed_project_design_id(self):
        bind_source(self.company, self.control, self.project, self.customer)
        product = {"artifact_id": "ProductSpec-current"}
        older_company_design = {"artifact_id": "DesignSpec-company-v1"}
        source = source_identity(self.company, self.control, self.project)[
            "source_fingerprint"]

        def design_link(link_id: str, artifact_id: str, version: int,
                        *, project_id: int | None = None, reviewed: bool = True):
            owner = self.project if project_id is None else project_id
            self.company.execute(
                "INSERT INTO project_artifact_links"
                "(link_id,project_id,logical_kind,version,origin,artifact_id,"
                "artifact_sha256,handoff_path,producer_task_id,"
                "producer_assignment_id,created_at,project_source_fingerprint)"
                " VALUES(?,?,'DESIGN_SPEC',?,'SUPERVISOR_HANDOFF',?,?,'fixture',"
                "1,'fixture-assignment','2026-01-01T00:00:00+00:00',NULL)",
                (link_id, owner, version, artifact_id, "a" * 64),
            )
            if reviewed:
                self.company.execute(
                    "INSERT INTO project_artifact_reviews"
                    "(link_id,review_task_id,project_id,created_at)"
                    " VALUES(?,1,?,'2026-01-01T00:00:00+00:00')",
                    (link_id, owner),
                )
            self.company.commit()

        design_link("design-v1", "DesignSpec-project-v1", 1)
        design_link("design-v2", "DesignSpec-project-v2", 2)
        result = {"source_artifacts": [product["artifact_id"],
                                       "DesignSpec-project-v2"],
                  "fingerprint": source}
        with patch("company.delivery_spine._review_current", return_value=True):
            self.assertEqual(engineering_freshness_problems(
                self.company, self.project, result, product,
                older_company_design), [])
        self.assertTrue(engineering_freshness_problems(
            self.company, self.project, result, product, older_company_design),
            "a row for an ineligible Review must not authorize BUILD_READY")
        result["source_artifacts"][1] = "DesignSpec-project-v1"
        self.assertTrue(engineering_freshness_problems(
            self.company, self.project, result, product, older_company_design))
        # A current legacy Company ID must not hide a declared older Project
        # Design version in the same EngineeringResult.
        result["source_artifacts"].append(older_company_design["artifact_id"])
        with patch("company.delivery_spine._review_current", return_value=True):
            self.assertTrue(engineering_freshness_problems(
                self.company, self.project, result, product,
                older_company_design))
        result["source_artifacts"][1] = "DesignSpec-project-v2"
        other_project = create_project(self.company, "Customer B", _request())
        self.assertTrue(engineering_freshness_problems(
            self.company, other_project, result, product, older_company_design))
        design_link("other-design", "DesignSpec-other-project", 1,
                    project_id=other_project)
        result["source_artifacts"][1] = "DesignSpec-other-project"
        with patch("company.delivery_spine._review_current", return_value=True):
            self.assertTrue(engineering_freshness_problems(
                self.company, self.project, result, product,
                older_company_design))
        result["source_artifacts"][1] = "DesignSpec-project-v2"
        result["source_artifacts"].append("DesignSpec-other-project")
        with patch("company.delivery_spine._review_current", return_value=True):
            self.assertTrue(engineering_freshness_problems(
                self.company, self.project, result, product,
                older_company_design))
        result["source_artifacts"].remove("DesignSpec-other-project")
        # Even if an old Design link was removed from the canonical table,
        # its formerly raw Artifact ID may not hide behind the current
        # Company-format Design ID.
        result["source_artifacts"].append("deadbeef01")
        with patch("company.delivery_spine._review_current", return_value=True):
            self.assertTrue(engineering_freshness_problems(
                self.company, self.project, result, product,
                older_company_design))
        result["source_artifacts"].remove("deadbeef01")
        self.company.execute(
            "DELETE FROM project_artifact_reviews WHERE link_id='design-v2'")
        self.company.commit()
        self.assertTrue(engineering_freshness_problems(
            self.company, self.project, result, product, older_company_design))
        self.company.execute(
            "INSERT INTO project_artifact_reviews"
            "(link_id,review_task_id,project_id,created_at)"
            " VALUES('design-v2',2,?,'2026-01-01T00:00:00+00:00')",
            (self.project,),
        )
        self.company.commit()
        (self.customer / "app.ts").write_text("export const changed = true;\n")
        with patch("company.delivery_spine._review_current", return_value=True):
            self.assertIn("ENGINEERING_PROJECT_SOURCE_STALE",
                          engineering_freshness_problems(
                              self.company, self.project, result, product,
                              older_company_design))

    def test_exact_claim_assignment_artifact_review_and_source_staleness(self):
        bind_source(self.company, self.control, self.project, self.customer)
        (self.customer / ".gitignore").write_text("__pycache__/\n")
        components = self.customer / "src/components"
        components.mkdir(parents=True)
        (components / "Board.tsx").write_text(
            'export const Board = () => <input aria-label="Task title" />;\n')
        test_dir = self.customer / "tests"
        test_dir.mkdir()
        (test_dir / "test_source.py").write_text(
            "import unittest\nfrom pathlib import Path\n"
            "class SourceTest(unittest.TestCase):\n"
            "    def test_current_source(self):\n"
            "        self.assertIn('taskBoard = true', Path('app.ts').read_text())\n")
        task_id = self.make_task(validation_commands={
            "test_command": "python -m unittest discover -s tests -q",
            "build_command": "python -m compileall -q tests",
            "regression_command": "python -m unittest discover -s tests -q"})
        tasks.refresh_ready(self.harness, self.goal)
        control_before = fingerprint.worktree_fingerprint(self.control)
        promoted = promote_governed_review(
            self.control, task_id,
            on_producer=lambda _: (self.customer / "app.ts").write_text(
                "export const taskBoard = true;\n"),
            artifact_outputs=[{"kind": "IMPLEMENTATION", "body": {
                "entrypoint": "app.ts"}}],
        )
        self.assertEqual(control_before, fingerprint.worktree_fingerprint(
            self.control))
        rows = [item for item in durable.list_runtime_assignments(root=self.control)
                if item["task_id"] == task_id]
        self.assertGreaterEqual(len(rows), 2)
        current = fingerprint.worktree_fingerprint(self.customer)
        self.assertTrue(all(item["project_source_root"] == str(self.customer)
                            and item["project_source_end_fingerprint"] == current
                            for item in rows))
        run_id = promoted["supervisor_run_id"]
        handoff_path = (open_workspace(self.customer).runs_dir /
                        f"fixture-{run_id}-handoff.json")
        handoff = json.loads(handoff_path.read_text())
        output = next(item for item in handoff["artifacts"]
                      if item["kind"] == "IMPLEMENTATION")
        producer = next(item for item in rows if item["role"] == "WORKER")
        link = link_artifact(
            self.company, self.harness, self.control,
            project_id=self.project, logical_kind="IMPLEMENTATION",
            origin="SUPERVISOR_HANDOFF", artifact_id=output["artifact_id"],
            producer_task_id=task_id, handoff_path=str(handoff_path),
            producer_assignment_id=producer["assignment_id"],
        )
        from engineering_quality.runner import run_conventions_for_task
        from engineering_quality.delivery import _current_check
        from engineering_quality.source import artifact_source_target
        self.assertEqual(artifact_source_target(
            self.company, self.control, link["link_id"]), self.customer)
        receipt = run_conventions_for_task(
            self.company, self.harness, self.control,
            project_id=self.project, task_id=task_id,
            artifact_link_id=link["link_id"], project_root=self.customer,
            profile="react-ts")
        self.assertEqual(receipt["check"]["status"], "PASS")
        self.assertEqual(receipt["check"]["target_source_root"], str(self.customer))
        self.assertTrue(_current_check(
            self.company, self.harness, self.control, task_id,
            "conventions", link["link_id"], link["artifact_sha256"], "react-ts"))
        for wrong_root in (self.control, self.other):
            with self.assertRaisesRegex(ValueError, "DIFFERS_FROM_ARTIFACT_SOURCE"):
                run_conventions_for_task(
                    self.company, self.harness, self.control,
                    project_id=self.project, task_id=task_id,
                    artifact_link_id=link["link_id"], project_root=wrong_root,
                    profile="react-ts")
        from context_efficiency.execution import _project_artifact_inputs
        consumer = request_work(
            self.company, self.harness, self.control,
            project_id=self.project, goal_id=self.goal,
            objective="Inspect the exact implementation output",
            acceptance_criteria=["read producer artifact content"],
            required_capability="arch.design",
            expected_artifact_kind="ArchitectureSpec",
            artifact_refs=[link["link_id"]])
        inputs = _project_artifact_inputs(
            self.control, consumer,
            tasks.validation(tasks.resolve_task(self.harness, consumer)))
        self.assertEqual(inputs[0]["content"]["entrypoint"], "app.ts")
        self.assertEqual(link["project_source_fingerprint"], current)
        artifact_link(self.company, self.control, link["link_id"],
                      require_current_source=True)
        from company.project_source_reuse import promoted_source_proof
        from harness.cli import cmd_complete
        self.assertIsNone(promoted_source_proof(self.control, self.make_task("Before producer completion")))
        self.assertEqual(cmd_complete(Namespace(root=self.control, task=task_id)), 0)
        commands = {"test_command": "python -m unittest discover -s tests -q",
                    "build_command": "python -m compileall -q tests",
                    "regression_command": "python -m unittest discover -s tests -q"}
        assurance = self.make_task("Verify existing current implementation", commands)
        proof = promoted_source_proof(self.control, assurance)
        self.assertIsNotNone(proof)
        self.assertEqual(proof["artifact_link_id"], link["link_id"])
        self.assertEqual(proof["producer_task_id"], task_id)
        self.assertEqual(proof["project_source_root"], str(self.customer))
        args = _supervisor_args(self.control, tasks.resolve_task(self.harness, assurance),
                                "new-assurance", source_root=self.customer)
        self.assertEqual(args.prior_source_proof, proof)
        from harness.dispatcher import _invoke_supervisor, _source_reuse_context
        from types import SimpleNamespace
        with patch("context_efficiency.execution.compile_execution_context",
                   return_value=SimpleNamespace(text="Canonical context", provenance={})), \
             patch("harness.dispatcher._task_correction_context", return_value=None), \
             patch("supervisor.cli.cmd_go", return_value=0) as invoke:
            self.assertEqual(_invoke_supervisor(
                self.control, tasks.resolve_task(self.harness, assurance),
                "new-assurance", source_root=self.customer), 0)
        actual_context = invoke.call_args.args[0].context
        self.assertIn(f"produced by Task #{task_id}", actual_context)
        self.assertIn(link["link_id"], actual_context)
        self.assertIn("not by the current Task", actual_context)
        self.assertNotIn("this SAME Task", actual_context)
        self.assertIn("independent Review and Harness promotion still", actual_context)
        self.assertIn("this SAME Task", _source_reuse_context({
            "assignment_id": "same-task-prior", "source_fingerprint": current,
            "project_source_root": str(self.customer)}))
        self.assertIsNone(promoted_source_proof(self.control, assurance, link_id="foreign-link"))
        with patch("company.project_source_reuse.durable.list_runtime_assignments", return_value=[]):
            self.assertIsNone(promoted_source_proof(self.control, assurance))
        foreign_project = create_project(self.company, "Foreign identical bytes", _request())
        for path in self.customer.rglob("*"):
            relative = path.relative_to(self.customer)
            if path.is_file() and ".git" not in relative.parts and "__pycache__" not in relative.parts:
                target = self.other / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(path.read_bytes())
        bind_source(self.company, self.control, foreign_project, self.other)
        foreign_goal = create_goal(self.company, self.harness, foreign_project, "Foreign assurance")
        foreign_task = request_work(self.company, self.harness, self.control,
            project_id=foreign_project, goal_id=foreign_goal,
            objective="Inspect existing source", acceptance_criteria=["workflow works"],
            required_capability="backend.implement", expected_artifact_kind="BACKEND_IMPLEMENTATION",
            stack_profile="none")
        self.assertEqual(fingerprint.worktree_fingerprint(self.other, project_source=True), proof["source_fingerprint"])
        self.assertIsNone(promoted_source_proof(self.control, foreign_task))
        tasks.refresh_ready(self.harness, self.goal)
        reused = promote_governed_review(self.control, assurance, existing_source_proof=proof)
        self.assertTrue(reused["test_run_id"])
        self.assertTrue(reused["review_run_id"])
        self.assertEqual(cmd_complete(Namespace(root=self.control, task=assurance)), 0)
        forged_task = self.make_task("Reject forged promoted-source identity", commands)
        tasks.refresh_ready(self.harness, self.goal)
        with self.assertRaisesRegex(execution_authority.OutcomeRejected, "not current"):
            promote_governed_review(self.control, forged_task,
                                   existing_source_proof=dict(proof, project_id=self.project + 100))
        (self.customer / "app.ts").write_text("export const taskBoard = false;\n")
        self.assertIsNone(promoted_source_proof(self.control, assurance))
        self.assertFalse(_current_check(
            self.company, self.harness, self.control, task_id,
            "conventions", link["link_id"], link["artifact_sha256"], "react-ts"))
        self.assertFalse(gate.evaluate(self.harness, task_id, self.control).ok)
        with self.assertRaisesRegex(ValueError, "source changed"):
            artifact_link(self.company, self.control, link["link_id"],
                          require_current_source=True)
        (self.customer / "app.ts").write_text("export const taskBoard = true;\n")
        self.assertIsNotNone(promoted_source_proof(self.control, assurance))
        # A completed fixture Task and ended assignment alone are not proof:
        # remove its promotion in this disposable DB, never production state.
        self.harness.execute("DELETE FROM supervisor_outcome_promotions WHERE task_id=?", (task_id,))
        self.harness.commit()
        self.assertIsNone(promoted_source_proof(self.control, assurance))

    def test_control_source_mutation_does_not_stale_customer_review(self):
        bind_source(self.company, self.control, self.project, self.customer)
        task_id = self.make_task()
        tasks.refresh_ready(self.harness, self.goal)
        promote_governed_review(
            self.control, task_id,
            on_producer=lambda _: (self.customer / "app.ts").write_text(
                "export const taskBoard = true;\n"),
            artifact_outputs=[{"kind": "IMPLEMENTATION", "body": {
                "entrypoint": "app.ts"}}],
        )
        customer_before = fingerprint.worktree_fingerprint(self.customer)
        control_before = fingerprint.worktree_fingerprint(self.control)
        self.assertTrue(gate.evaluate(self.harness, task_id, self.control).ok)
        (self.control / "control_change.py").write_text("CONTROL = True\n")
        self.assertNotEqual(control_before, fingerprint.worktree_fingerprint(
            self.control))
        self.assertEqual(customer_before, fingerprint.worktree_fingerprint(
            self.customer))
        self.assertTrue(gate.evaluate(self.harness, task_id, self.control).ok)

    def test_browser_qa_and_its_review_follow_customer_source(self):
        bind_source(self.company, self.control, self.project, self.customer)
        qa_task = request_work(
            self.company, self.harness, self.control,
            project_id=self.project, goal_id=self.goal,
            objective="Render customer application",
            acceptance_criteria=["browser captures current app"],
            required_capability="test.run",
            expected_artifact_kind="BROWSER_QA_REPORT",
        )
        self.assertEqual(source_root.for_task(self.harness, self.control,
                                              qa_task), self.customer)
        tasks.refresh_ready(self.harness, self.goal)
        promoted = promote_governed_review(
            self.control, qa_task,
            on_producer=lambda _: (self.customer / "app.ts").write_text(
                "export const rendered = true;\n"),
            artifact_outputs=[{"kind": "BROWSER_QA_REPORT", "body": {
                "screen": "task-board"}}],
        )
        run_id = promoted["supervisor_run_id"]
        handoff_path = (open_workspace(self.customer).runs_dir /
                        f"fixture-{run_id}-handoff.json")
        output = next(item for item in json.loads(
            handoff_path.read_text())["artifacts"]
                      if item["kind"] == "BROWSER_QA_REPORT")
        producer = next(item for item in durable.list_runtime_assignments(
            root=self.control) if item["task_id"] == qa_task and
            item["role"] == "WORKER")
        report = link_artifact(
            self.company, self.harness, self.control,
            project_id=self.project, logical_kind="BROWSER_QA_REPORT",
            origin="SUPERVISOR_HANDOFF", artifact_id=output["artifact_id"],
            producer_task_id=qa_task, handoff_path=str(handoff_path),
            producer_assignment_id=producer["assignment_id"],
        )
        review_task = request_work(
            self.company, self.harness, self.control,
            project_id=self.project, goal_id=self.goal,
            objective="Review customer browser report",
            acceptance_criteria=["report targets current app"],
            required_capability="quality.review",
            expected_artifact_kind="ARTIFACT_REVIEW_REPORT",
            artifact_refs=[report["link_id"]],
        )
        self.assertEqual(source_root.for_task(self.harness, self.control,
                                              review_task), self.customer)
        tasks.refresh_ready(self.harness, self.goal)
        promote_governed_review(
            self.control, review_task,
            artifact_outputs=[{"kind": "ARTIFACT_REVIEW_REPORT", "body": {
                "report_link_id": report["link_id"]}}],
        )
        qa_before = gate.evaluate(self.harness, qa_task, self.control)
        review_before = gate.evaluate(self.harness, review_task, self.control)
        self.assertTrue(qa_before.ok)
        self.assertTrue(review_before.ok)
        self.assertEqual(qa_before.fingerprint, review_before.fingerprint)
        (self.customer / "app.ts").write_text(
            "export const rendered = false;\n")
        qa_after = gate.evaluate(self.harness, qa_task, self.control)
        review_after = gate.evaluate(self.harness, review_task, self.control)
        self.assertFalse(qa_after.ok)
        self.assertFalse(review_after.ok)
        self.assertNotEqual(qa_before.fingerprint, qa_after.fingerprint)
        self.assertNotEqual(review_before.fingerprint, review_after.fingerprint)

    def test_runtime_assignment_rejects_caller_supplied_wrong_root(self):
        bind_source(self.company, self.control, self.project, self.customer)
        task_id = self.make_task()
        tasks.refresh_ready(self.harness, self.goal)
        claim = execution_authority.claim_task(
            self.harness, task_id, owner_id="cross-root-test",
            mode=execution_authority.MANUAL, project_id=self.project)
        unit = execution_authority.materialize_execution_unit(
            self.harness, claim["claim_id"], root=self.control)
        with self.assertRaisesRegex(durable.DurableError, "source root mismatch"):
            durable.begin_runtime_assignment(
                task_id, agent_manifest_id="frontend-implementer",
                root=self.control, run_id="wrong-root", provider="codex",
                role="WORKER", project_source_root=self.other)
        record = durable.begin_runtime_assignment(
            task_id, agent_manifest_id="frontend-implementer",
            root=self.control, run_id="exact-root", provider="codex",
            role="WORKER", project_source_root=self.customer)
        ended = durable.end_runtime_assignment(
            unit["id"], record["assignment_id"], root=self.control,
            terminal_status="COMPLETED", provider_session_ref="test-session")
        self.assertEqual(ended["project_source_root"], str(self.customer))

    def test_supervisor_rejects_company_and_other_project_roots(self):
        bind_source(self.company, self.control, self.project, self.customer)
        task_id = self.make_task()
        for wrong in (self.control, self.other):
            result = cmd_go(Namespace(
                repo=str(wrong), canonical_root=str(self.control),
                task_id=task_id, provider_execution_mode="LEGACY"))
            self.assertNotEqual(result, 0)

    def test_company_engineering_adapter_binds_goal_and_tasks_to_customer(self):
        bind_source(self.company, self.control, self.project, self.customer)
        runner = HarnessRunner(self.control, validation={
            "test_command": "python -c 'import sys;sys.exit(0)'",
            "build_command": "python -c 'import sys;sys.exit(0)'",
            "regression_command": "python -c 'import sys;sys.exit(0)'",
        })
        run_id = runner.submit(EngineeringRequest(
            project_id=self.project, goal_title="Customer implementation",
            tasks=({"ref": "u1", "objective": "Implement customer UI",
                    "acceptance_criteria": ["workflow works"],
                    "capability": "frontend.implement"},),
            source_artifacts=("ProductSpec-a", "DesignSpec-b"),
            request_ref="project-source-test",
        ))
        goal_id = parse_run_id(run_id)
        row = self.harness.execute(
            "SELECT id FROM tasks WHERE goal_id=?", (goal_id,),
        ).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(source_root.for_task(self.harness, self.control,
                                              row["id"]), self.customer)
        self.assertIsNotNone(self.company.execute(
            "SELECT 1 FROM project_goals WHERE goal_id=? AND project_id=?",
            (goal_id, self.project),
        ).fetchone())
        self.assertEqual(runner.collect(run_id).fingerprint,
                         fingerprint.worktree_fingerprint(self.customer))

    def test_cross_root_browser_capture_stales_after_customer_edit(self):
        bind_source(self.company, self.control, self.project, self.customer)
        source = Path(__file__).resolve().parents[1]
        runner_dir = self.control / "tests" / "browser"
        app_dir = self.customer / "tests" / "browser"
        runner_dir.mkdir(parents=True)
        app_dir.mkdir(parents=True)
        shutil.copy2(source / "tests/browser/quality_capture.cjs",
                     runner_dir / "quality_capture.cjs")
        shutil.copy2(source / "tests/browser/taskboard_quality_fixture.html",
                     app_dir / "taskboard_quality_fixture.html")
        (runner_dir / "node_modules").symlink_to(
            source / "tests/browser/node_modules", target_is_directory=True)
        from tests.test_browser_quality import capture
        plan = {
            "project_id": self.project,
            "implementation_link_id": "implementation-v1",
            "implementation_sha256": "implementation-bytes-v1",
            "design_link_id": "design-v1",
            "required_dimensions": ["FUNCTIONAL"],
            "captures": [capture("v2", "MOBILE")],
        }
        qa_task = request_work(
            self.company, self.harness, self.control,
            project_id=self.project, goal_id=self.goal,
            objective="Capture the real customer application",
            acceptance_criteria=["current render captured"],
            required_capability="test.run",
            expected_artifact_kind="BrowserQAReport",
        )
        tasks.refresh_ready(self.harness, self.goal)
        claim = execution_authority.claim_task(
            self.harness, qa_task, owner_id="browser-capture-test",
            mode=execution_authority.MANUAL, project_id=self.project)
        unit = execution_authority.materialize_execution_unit(
            self.harness, claim["claim_id"], root=self.control)
        assignment = durable.begin_runtime_assignment(
            qa_task, agent_manifest_id="qa-engineer", root=self.control,
            run_id="cross-root-browser-capture", provider="codex",
            role="WORKER", project_source_root=self.customer)
        with self.assertRaisesRegex(BrowserQAError,
                                    "BROWSER_PROJECT_SOURCE_MISMATCH"):
            capture_browser(
                self.control, app_root=self.control,
                start_argv=["python", "-u", "-m", "http.server", "{port}"],
                plan=plan)
        run = capture_browser(
            self.control, app_root=self.customer,
            start_argv=["python", "-u", "-m", "http.server", "{port}",
                        "--bind", "127.0.0.1"], plan=plan,
            qa_task_id=qa_task,
            producer_assignment_id=assignment["assignment_id"])
        self.assertEqual(run["evidence"]["app_source_root"], str(self.customer))
        evidence_path = Path(run["evidence_path"])
        verify_browser_evidence(
            self.control, evidence_path, project_id=self.project,
            implementation_link_id="implementation-v1",
            implementation_sha256="implementation-bytes-v1",
            require_current_source=True)
        (self.customer / "memory").mkdir()
        (self.customer / "memory" / "app.ts").write_text("changed\n")
        with self.assertRaisesRegex(BrowserQAError, "BROWSER_APP_SOURCE_STALE"):
            verify_browser_evidence(
                self.control, evidence_path, project_id=self.project,
                implementation_link_id="implementation-v1",
                implementation_sha256="implementation-bytes-v1",
                require_current_source=True)
        durable.end_runtime_assignment(
            unit["id"], assignment["assignment_id"], root=self.control,
            terminal_status="COMPLETED", provider_session_ref="browser-test")

    def test_company_browser_report_links_exact_customer_qa_producer(self):
        from company import contracts
        from company.orchestrator import Orchestrator
        from tests.test_browser_quality import capture

        bind_source(self.company, self.control, self.project, self.customer)
        source = Path(__file__).resolve().parents[1]
        for root in (self.control, self.customer):
            (root / "tests" / "browser").mkdir(parents=True)
        shutil.copy2(source / "tests/browser/quality_capture.cjs",
                     self.control / "tests/browser/quality_capture.cjs")
        shutil.copy2(source / "tests/browser/taskboard_quality_fixture.html",
                     self.customer / "tests/browser/taskboard_quality_fixture.html")
        (self.control / "tests/browser/node_modules").symlink_to(
            source / "tests/browser/node_modules", target_is_directory=True)
        current = fingerprint.worktree_fingerprint(
            self.customer, project_source=True)

        def producer(kind: str, capability: str):
            task_id = request_work(
                self.company, self.harness, self.control,
                project_id=self.project, goal_id=self.goal,
                objective=f"Produce {kind}", acceptance_criteria=["exact artifact"],
                required_capability=capability, expected_artifact_kind=kind)
            tasks.refresh_ready(self.harness, self.goal)
            claim = execution_authority.claim_task(
                self.harness, task_id, owner_id=f"{kind}-test",
                mode=execution_authority.MANUAL, project_id=self.project)
            unit = execution_authority.materialize_execution_unit(
                self.harness, claim["claim_id"], root=self.control)
            assignment = durable.begin_runtime_assignment(
                task_id, agent_manifest_id="qa-engineer", root=self.control,
                run_id=f"{kind}-test", provider="codex", role="WORKER",
                project_source_root=(self.customer if
                    source_root.for_task(self.harness, self.control, task_id) ==
                    self.customer else None))
            return task_id, unit, assignment

        design_task, _, design_assignment = producer(
            contracts.DESIGN_SPEC, "ux.design")
        design = Orchestrator(self.company).save_artifact(
            self.project, contracts.DESIGN_SPEC, flows=["manage tasks"],
            screens=["task-list"], constraints=["responsive"])
        design_link = link_artifact(
            self.company, self.harness, self.control,
            project_id=self.project, logical_kind=contracts.DESIGN_SPEC,
            origin="COMPANY", artifact_id=design["artifact_id"],
            producer_task_id=design_task,
            producer_assignment_id=design_assignment["assignment_id"])
        implementation_task, _, implementation_assignment = producer(
            contracts.ENGINEERING_RESULT, "frontend.implement")
        implementation = Orchestrator(self.company).save_artifact(
            self.project, contracts.ENGINEERING_RESULT, goal_ref="customer app",
            tasks_completed=1, tests_passed=True, fingerprint=current)
        implementation_link = link_artifact(
            self.company, self.harness, self.control,
            project_id=self.project, logical_kind=contracts.ENGINEERING_RESULT,
            origin="COMPANY", artifact_id=implementation["artifact_id"],
            producer_task_id=implementation_task,
            producer_assignment_id=implementation_assignment["assignment_id"])
        qa_task = request_work(
            self.company, self.harness, self.control,
            project_id=self.project, goal_id=self.goal,
            objective="Render customer application",
            acceptance_criteria=["actual mobile browser evidence"],
            required_capability="test.run",
            expected_artifact_kind=contracts.BROWSER_QA_REPORT,
            artifact_refs=[implementation_link["link_id"],
                           design_link["link_id"]])
        self.assertEqual(source_root.for_task(
            self.harness, self.control, qa_task), self.customer)
        tasks.refresh_ready(self.harness, self.goal)
        claim = execution_authority.claim_task(
            self.harness, qa_task, owner_id="browser-report-test",
            mode=execution_authority.MANUAL, project_id=self.project)
        unit = execution_authority.materialize_execution_unit(
            self.harness, claim["claim_id"], root=self.control)
        qa_assignment = durable.begin_runtime_assignment(
            qa_task, agent_manifest_id="qa-engineer", root=self.control,
            run_id="browser-report-test", provider="codex", role="WORKER",
            project_source_root=self.customer)
        plan = {
            "project_id": self.project,
            "implementation_link_id": implementation_link["link_id"],
            "implementation_sha256": implementation_link["artifact_sha256"],
            "design_link_id": design_link["link_id"],
            "required_dimensions": ["FUNCTIONAL"],
            "captures": [capture("v2", "MOBILE")],
        }
        with self.assertRaisesRegex(BrowserQAError, "BROWSER_QA_PRODUCER_REQUIRED"):
            capture_browser(
                self.control, app_root=self.customer,
                start_argv=["python", "-m", "http.server", "{port}"],
                plan=plan)
        run = capture_browser(
            self.control, app_root=self.customer,
            start_argv=["python", "-u", "-m", "http.server", "{port}",
                        "--bind", "127.0.0.1"], plan=plan,
            qa_task_id=qa_task,
            producer_assignment_id=qa_assignment["assignment_id"])
        evidence_path = Path(run["evidence_path"])
        original_evidence = evidence_path.read_bytes()
        changed_evidence = json.loads(original_evidence)
        changed_evidence["producer_assignment_id"] = implementation_assignment[
            "assignment_id"]
        evidence_path.write_text(json.dumps(changed_evidence))
        with self.assertRaisesRegex(BrowserQAError, "BROWSER_QA_PRODUCER_MISMATCH"):
            register_browser_report(
                self.company, self.harness, self.control,
                project_id=self.project, qa_task_id=qa_task,
                evidence_path=evidence_path)
        evidence_path.write_bytes(original_evidence)
        report = register_browser_report(
            self.company, self.harness, self.control,
            project_id=self.project, qa_task_id=qa_task,
            evidence_path=evidence_path)
        self.assertEqual(report["project_source_fingerprint"], current)
        self.assertEqual(report["producer_assignment_id"],
                         qa_assignment["assignment_id"])
        durable.end_runtime_assignment(
            unit["id"], qa_assignment["assignment_id"], root=self.control,
            terminal_status="COMPLETED", provider_session_ref="browser-report-test")
