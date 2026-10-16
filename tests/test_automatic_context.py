"""Stage A: canonical Task context reaches the automatic execution boundary."""
from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from company_session.store import SessionStore
from company import contracts, db as company_db
from company.delivery_spine import (bind_goal, create_project, link_artifact,
                                    request_work)
from company.orchestrator import Orchestrator
from context_efficiency.execution import (
    ExecutionContext, ExecutionContextError, compile_execution_context,
)
from harness import db, dispatcher, tasks
from knowledge.context import KnowledgeContext
from supervisor.read_only_report import _result_prompt
from supervisor.telemetry import RunRecord, save
from web_control_plane.work_request import structure_request
from tests.test_company_contracts import sample


class AutomaticContextTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        (self.root / ".gitignore").write_text("_workspace/\n", encoding="utf-8")
        subprocess.run(["git", "add", ".gitignore"], cwd=self.root, check=True)
        subprocess.run(["git", "-c", "user.name=Test", "-c",
                        "user.email=test@example.invalid", "commit", "-qm", "base"],
                       cwd=self.root, check=True)
        self.conn = db.connect(self.root)
        self.addCleanup(self.conn.close)
        self.goal = tasks.create_goal(self.conn, "fixture goal")
        self.session = SessionStore(self.root).create("company continuity", provider="codex")
        self.sid = self.session["session"]["company_session_id"]
        self.task_id = tasks.create_task(
            self.conn, self.goal, "  original request: fix auth boundary  ",
            ["security finding remains visible", "tests must pass"],
            validation={"company_session_id": self.sid,
                        "required_evidence": ["test-evidence"]})
        self.task = tasks.resolve_task(self.conn, self.task_id)

    def test_selected_task_and_assurance_survive_missing_session_goal_binding(self):
        self.assertIsNone(self.session["session"]["goal_id"])
        result = compile_execution_context(
            self.root, self.task, provider="codex",
            knowledge=lambda _query: KnowledgeContext(available=False,
                                                      reason="VAULT_UNAVAILABLE"))
        self.assertIn("  original request: fix auth boundary  ", result.text)
        self.assertIn("security finding remains visible", result.text)
        self.assertIn("evidence_requirement", result.text)
        self.assertEqual("KNOWLEDGE_DEGRADED", result.provenance["knowledge_status"])
        self.assertEqual(self.sid, result.provenance["company_session_id"])
        self.assertEqual("PASS", result.provenance["assurance"])
        self.assertNotIn("provider_session_ref", result.text)

    def test_project_task_receives_exact_company_artifact_content(self):
        company = company_db.connect(self.root)
        self.addCleanup(company.close)
        project = create_project(company, "Customer app", {
            "original_request": "Build a student task app",
            "business_goal": "Track tasks", "target_users": ["students"],
            "scope": ["tasks"], "constraints": [], "references": [],
            "quality_expectations": [], "delivery_expectations": [],
            "project_acceptance_criteria": ["tasks can be completed"],
            "required_artifacts": ["PRODUCT_SPEC"],
        })
        bind_goal(company, self.conn, project, self.goal)
        producer = request_work(
            company, self.conn, self.root, project_id=project,
            goal_id=self.goal, objective="Plan student tasks",
            acceptance_criteria=["project plan"],
            required_capability="product.plan",
            expected_artifact_kind="PRODUCT_SPEC")
        example = sample(contracts.PRODUCT_SPEC, project)
        body = {key: value for key, value in example.items() if key not in {
            "artifact_id", "artifact_type", "project_id", "schema_version",
            "created_at"}}
        body["problem"] = "Students need one shared task view"
        plan = Orchestrator(company).save_artifact(
            project, contracts.PRODUCT_SPEC, **body)
        linked = link_artifact(
            company, self.conn, self.root, project_id=project,
            logical_kind="PRODUCT_SPEC", origin="COMPANY",
            artifact_id=plan["artifact_id"], producer_task_id=producer)
        consumer = request_work(
            company, self.conn, self.root, project_id=project,
            goal_id=self.goal, objective="Decide the API and data model",
            acceptance_criteria=["follow exact approved plan"],
            required_capability="arch.design",
            expected_artifact_kind="ArchitectureSpec",
            artifact_refs=[linked["link_id"]])
        context = compile_execution_context(
            self.root, tasks.resolve_task(self.conn, consumer),
            provider="codex", knowledge=lambda _: KnowledgeContext(available=False))
        self.assertIn("Students need one shared task view", context.text)
        self.assertEqual(context.provenance["project_input_links"],
                         [linked["link_id"]])

    def test_security_finding_is_hot_and_cannot_be_cut_for_budget(self):
        self.conn.execute(
            "INSERT INTO findings(task_id,category,severity,detail,created_at) "
            "VALUES (?,?,?,?,?)",
            (self.task_id, "security", "blocker", "trusted ingress proof", db.now()))
        self.conn.commit()
        warm = KnowledgeContext(({
            "kind": "knowledge_summary", "tier": "WARM",
            "value": {"note_id": "unrelated", "content": "x" * 12000}},), True)
        result = compile_execution_context(
            self.root, self.task, provider="codex", knowledge=lambda _query: warm,
            budget_bytes=10000)
        self.assertIn("trusted ingress proof", result.text)
        self.assertNotIn('"note_id": "unrelated"', result.text)
        self.assertNotIn("unrelated", result.provenance["knowledge_refs"])
        with self.assertRaisesRegex(ExecutionContextError, "mandatory context exceeds"):
            compile_execution_context(
                self.root, self.task, provider="codex",
                knowledge=lambda _query: warm, budget_bytes=100)

    def test_current_task_nonsecurity_findings_are_mandatory_context(self):
        tasks.add_finding(self.conn, self.task_id, "architecture", "blocker",
                          "CreateTask must accept completed state", "review:AC-4")
        other = tasks.create_task(self.conn, self.goal, "unrelated work", ["done"],
                                  validation={"company_session_id": self.sid})
        tasks.add_finding(self.conn, other, "architecture", "blocker",
                          "unrelated contract defect", "review:other")
        result = compile_execution_context(
            self.root, tasks.resolve_task(self.conn, self.task_id),
            provider="codex", knowledge=lambda _: KnowledgeContext(available=False))
        self.assertIn("CreateTask must accept completed state", result.text)
        self.assertNotIn("unrelated contract defect", result.text)

    def test_knowledge_query_is_task_specific_and_refs_are_observable(self):
        queries = []
        def knowledge(query):
            queries.append(query)
            return KnowledgeContext(({
                "kind": "knowledge_experience", "tier": "HOT",
                "value": {"note_id": "lesson-1", "lesson": "verify ingress"}},), True)
        result = compile_execution_context(
            self.root, self.task, provider="claude", knowledge=knowledge)
        self.assertIn("fix auth boundary", queries[0])
        self.assertEqual(["lesson-1"], result.provenance["experience_refs"])
        self.assertIn("verify ingress", result.text)
        self.assertEqual("AVAILABLE", result.provenance["knowledge_status"])

    def test_explicit_architecture_decision_survives_context_budget(self):
        store = SessionStore(self.root)
        decision_id, _ = store.add_decision(
            self.sid, topic="Architecture", decision="retain the ingress boundary",
            reason_summary="security contract", evidence_refs=(),
            made_by="fixture", provider="codex", expected_version=1)
        validation = json.loads(self.task["validation_requirements"])
        validation["decision_ids"] = [decision_id]
        self.conn.execute("UPDATE tasks SET validation_requirements=? WHERE id=?",
                          (json.dumps(validation), self.task_id))
        self.conn.commit()
        task = tasks.resolve_task(self.conn, self.task_id)
        result = compile_execution_context(
            self.root, task, provider="codex",
            knowledge=lambda _query: KnowledgeContext(({
                "kind": "knowledge_summary", "tier": "WARM",
                "value": {"note_id": "irrelevant", "text": "x" * 12000}},), True),
            budget_bytes=9000)
        self.assertIn("retain the ingress boundary", result.text)
        self.assertNotIn('"note_id": "irrelevant"', result.text)

    def test_stale_task_or_session_fails_before_provider(self):
        stale = dict(self.task)
        stale["objective"] = "Worker-redefined objective"
        with self.assertRaisesRegex(ExecutionContextError, "Task changed"):
            compile_execution_context(self.root, stale, provider="codex",
                knowledge=lambda _query: KnowledgeContext(available=False))
        def change_session(_query):
            self.conn.execute(
                "UPDATE company_sessions SET state_version=state_version+1 "
                "WHERE company_session_id=?", (self.sid,))
            self.conn.commit()
            return KnowledgeContext(available=False)
        with self.assertRaisesRegex(ExecutionContextError, "Session changed"):
            compile_execution_context(self.root, self.task, provider="codex",
                                      knowledge=change_session)

    def test_dispatcher_passes_compiled_context_to_existing_supervisor(self):
        from company_session.store import SessionStore
        provenance = {"assurance": "PASS", "company_session_id": self.sid,
                      "company_session_version": SessionStore(
                          self.root).state_version(self.sid)}
        prepared = ExecutionContext("bounded view", provenance)
        with mock.patch("context_efficiency.execution.compile_execution_context",
                        return_value=prepared) as compile_context, \
             mock.patch("supervisor.cli.cmd_go", return_value=0) as go:
            self.assertEqual(0, dispatcher._invoke_supervisor(
                self.root, self.task, "run-fixture"))
        compile_context.assert_called_once()
        args = go.call_args.args[0]
        self.assertEqual("bounded view", args.context)
        self.assertEqual(provenance, args.context_provenance)
        self.assertEqual("LEGACY", args.provider_execution_mode)

    def test_knowledge_inclusion_is_recorded_only_after_provider_success(self):
        binding = {"note_id": "lesson-1", "candidate_id": None,
                   "revision_hash": "a" * 64, "revision_version": 1}
        from company_session.store import SessionStore
        provenance = {"assurance": "PASS", "company_session_id": self.sid,
                      "company_session_version": SessionStore(
                          self.root).state_version(self.sid),
                      "experience_bindings": [binding],
                      "provider_view_sha256": "b" * 64}
        prepared = ExecutionContext("bounded view", provenance)
        with mock.patch("context_efficiency.execution.compile_execution_context",
                        return_value=prepared), \
             mock.patch("supervisor.cli.cmd_go", return_value=0), \
             mock.patch.object(ExecutionContext, "record_inclusion") as record:
            self.assertEqual(0, dispatcher._invoke_supervisor(
                self.root, self.task, "run-fixture"))
            record.assert_called_once()
        with mock.patch("context_efficiency.execution.compile_execution_context",
                        return_value=prepared), \
             mock.patch("supervisor.cli.cmd_go", return_value=1), \
             mock.patch.object(ExecutionContext, "record_inclusion") as record:
            self.assertEqual(1, dispatcher._invoke_supervisor(
                self.root, self.task, "run-fixture"))
            record.assert_not_called()

    def test_read_only_result_receives_context_without_new_fact_authority(self):
        prompt = _result_prompt("status", {"fact_ids": ["goal"]}, "session checkpoint")
        self.assertIn("session checkpoint", prompt)
        self.assertIn("canonical facts를 대체하지 않는다", prompt)

    def test_context_provenance_is_recorded_without_prompt_contents(self):
        context = compile_execution_context(
            self.root, self.task, provider="codex",
            knowledge=lambda _query: KnowledgeContext(available=False))
        record = RunRecord(context_provenance=context.provenance)
        saved = save(record, self.root / "runs")
        payload = json.loads(saved.read_text(encoding="utf-8"))
        self.assertEqual(self.task_id, payload["context_provenance"]["task_id"])
        self.assertEqual(self.sid, payload["context_provenance"]["company_session_id"])
        self.assertEqual("KNOWLEDGE_DEGRADED",
                         payload["context_provenance"]["knowledge_status"])
        self.assertNotIn("original request: fix auth boundary", saved.read_text())

    def test_malformed_canonical_contract_fails_closed(self):
        malformed = dict(self.task)
        malformed["validation_requirements"] = "{"
        with self.assertRaisesRegex(ExecutionContextError, "contract is unreadable"):
            compile_execution_context(self.root, malformed, provider="codex")

    def test_web_acceptance_contract_cannot_be_redefined_before_execution(self):
        original = str(self.task["objective"])
        criteria, structure = structure_request(
            original, acceptance_criteria=tasks.criteria(self.task))
        validation = json.loads(self.task["validation_requirements"])
        validation["work_request"] = structure
        self.conn.execute("UPDATE tasks SET validation_requirements=? WHERE id=?",
                          (json.dumps(validation), self.task_id))
        self.conn.commit()
        canonical = tasks.resolve_task(self.conn, self.task_id)
        self.assertEqual("PASS", compile_execution_context(
            self.root, canonical, provider="codex",
            knowledge=lambda _query: KnowledgeContext(available=False)
        ).provenance["assurance"])
        self.conn.execute("UPDATE tasks SET acceptance_criteria=? WHERE id=?",
                          (json.dumps(["Worker-defined success"]), self.task_id))
        self.conn.commit()
        tampered = tasks.resolve_task(self.conn, self.task_id)
        with self.assertRaisesRegex(ExecutionContextError, "frozen Work Request"):
            compile_execution_context(self.root, tampered, provider="codex")


if __name__ == "__main__":
    unittest.main()
