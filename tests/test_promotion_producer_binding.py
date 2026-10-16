"""Exact canonical Producer output is required for normal LEGACY candidates."""

from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from types import SimpleNamespace as Namespace

from harness import db, durable, execution_authority, fingerprint, promotion, tasks
from supervisor.adapters.base import Outcome
from supervisor.runtime_assignment import AssignmentContext, ObservedRuntime

from tests.test_execution_authority import AuthorityFixture


class _Provider:
    name = "codex"

    def __init__(self, session):
        self.session = session

    def run(self, **_kwargs):
        return Outcome(ok=True, status="COMPLETED",
                       provider_session_ref=self.session)


class ProducerBindingTest(AuthorityFixture):
    def setUp(self):
        super().setUp()
        self.state_home = tempfile.TemporaryDirectory(prefix="producer-runs-")
        self.state_patch = mock.patch("supervisor.workspace.state_home",
                                      return_value=Path(self.state_home.name))
        self.state_patch.start()
        for argv in (("config", "user.email", "test@example.invalid"),
                     ("config", "user.name", "producer-fixture"),
                     ("add", ".gitignore"),
                     ("commit", "-qm", "fixture source")):
            subprocess.run(("git", *argv), cwd=self.root, check=True,
                           capture_output=True)
        self.task_id = self.ready(policy=self.policy())

    def tearDown(self):
        self.state_patch.stop()
        self.state_home.cleanup()
        super().tearDown()

    @staticmethod
    def _entries(items):
        return [{"path": key,
                 "action": "delete" if value is promotion.DELETED else "write",
                 "sha256": None if value is promotion.DELETED else
                 hashlib.sha256(value).hexdigest()}
                for key, value in sorted(items.items())]

    def _producer_outcome(self, task_id, items):
        from supervisor.workspace import open_workspace

        claim = execution_authority.claim_task(
            self.conn, task_id, owner_id="producer-binding-fixture",
            mode=execution_authority.MANUAL)
        unit = execution_authority.materialize_execution_unit(
            self.conn, claim["claim_id"], root=self.root)
        run_id = f"producer-{task_id}-{uuid.uuid4().hex[:12]}"
        context = AssignmentContext(self.root, task_id, run_id)

        def observed(agent, role):
            runtime = ObservedRuntime(_Provider(f"{run_id}-{role}"), context,
                                      provider="codex", role=role)
            result = runtime.run(agent=SimpleNamespace(agent_id=agent),
                                 repo=self.root, prompt="fixture", timeout=1)
            assignment_id = result.raw["runtime_assignment"]["assignment_id"]
            return next(row for row in durable.list_runtime_assignments(root=self.root)
                        if row["assignment_id"] == assignment_id)

        producer = observed("producer", "WORKER")
        reviewer = observed("reviewer", "INTERNAL_REVIEWER")
        def assignment(row):
            return {key: row.get(key) for key in (
                "assignment_id", "runtime_instance_id", "task_id",
                "attempt_number", "execution_unit_id", "run_id",
                "agent_manifest_id", "provider", "role", "provider_session_ref")}

        source = fingerprint.worktree_fingerprint(self.root)
        handoff = {"artifacts": [
            {"kind": "Implementation", "producer": "producer",
             "artifact_id": f"impl-{run_id}", "body": {
                 "candidate_entries": self._entries(items),
                 "_execution": {"runtime_assignment": assignment(producer)}}},
            {"kind": "TestEvidence", "producer": "tester",
             "artifact_id": f"test-{run_id}", "body": {
                 "command": tasks.test_command(tasks.resolve_task(self.conn, task_id)),
                 "passed": True, "output": "ok", "failures": []}},
            {"kind": "CodeReview", "producer": "reviewer",
             "artifact_id": f"review-{run_id}", "body": {
                 "checked": ["candidate"], "requirement_coverage": {"AC-1": "ok"},
                 "findings": [], "_execution": {
                     "runtime_assignment": assignment(reviewer),
                     "review_target": {"before_fingerprint": source,
                                       "after_fingerprint": source},
                     "route": {"provider": "codex", "review_type": "internal"}}}},
        ], "findings": []}
        runs = open_workspace(self.root).runs_dir
        runs.mkdir(parents=True, exist_ok=True)
        telemetry_path = runs / f"fixture-{run_id}.json"
        handoff_path = runs / f"fixture-{run_id}-handoff.json"
        handoff_path.write_text(json.dumps(handoff, sort_keys=True), encoding="utf-8")
        telemetry_path.write_text(json.dumps({
            "run_id": run_id, "task_id": task_id,
            "claim_id": claim["claim_id"], "execution_unit_id": unit["id"],
            "repository_fingerprint": source,
            "handoff_sha256": hashlib.sha256(handoff_path.read_bytes()).hexdigest(),
            "final_result": "complete",
        }, sort_keys=True), encoding="utf-8")
        promoted = execution_authority.promote_supervisor_outcome(
            self.conn, root=self.root, claim_id=claim["claim_id"],
            execution_unit_id=unit["id"], run_id=run_id,
            telemetry_path=telemetry_path, handoff_path=handoff_path)
        return promoted, telemetry_path, handoff_path

    def test_exact_producer_output_registers_and_reloads(self):
        items = {"src/example.py": b"VALUE = 1\n"}
        outcome, _, _ = self._producer_outcome(self.task_id, items)
        candidate = promotion.register(items, root=self.root,
            review_task_id=self.task_id, producer_outcome_id=outcome["promotion_id"])
        loaded = promotion.load_candidate(candidate.candidate_id, root=self.root)
        self.assertEqual(loaded.producer_binding["producer_task_id"], self.task_id)
        self.assertEqual(loaded.items, items)

    def test_missing_or_wrong_producer_is_rejected(self):
        items = {"src/example.py": b"VALUE = 1\n"}
        outcome, _, _ = self._producer_outcome(self.task_id, items)
        with self.assertRaisesRegex(promotion.PromotionError, "PRODUCER_BINDING_REQUIRED"):
            promotion.register(items, root=self.root, review_task_id=self.task_id)
        other = tasks.create_task(self.conn, self.goal, "clean task", ["done"])
        with self.assertRaisesRegex(promotion.PromotionError, "review_task_id is not Producer"):
            promotion.register(items, root=self.root, review_task_id=other,
                               producer_outcome_id=outcome["promotion_id"])
        with self.assertRaisesRegex(promotion.PromotionError, "PRODUCER_BYTES_MISMATCH"):
            promotion.register({"src/example.py": b"FORGED\n"}, root=self.root,
                               review_task_id=self.task_id,
                               producer_outcome_id=outcome["promotion_id"])

    def test_changed_or_deleted_execution_evidence_rejects(self):
        items = {"src/example.py": b"VALUE = 1\n"}
        outcome, telemetry, handoff = self._producer_outcome(self.task_id, items)
        candidate = promotion.register(items, root=self.root,
            review_task_id=self.task_id, producer_outcome_id=outcome["promotion_id"])
        original = telemetry.read_bytes()
        telemetry.write_bytes(original + b" ")
        with self.assertRaisesRegex(promotion.PromotionError, "PRODUCER_BINDING_STALE"):
            promotion.load_candidate(candidate.candidate_id, root=self.root)
        telemetry.write_bytes(original)
        handoff.unlink()
        with self.assertRaisesRegex(promotion.PromotionError, "PRODUCER_BINDING_INVALID"):
            promotion.load_candidate(candidate.candidate_id, root=self.root)

    def test_other_project_policy_cannot_be_claimed(self):
        items = {"src/example.py": b"VALUE = 1\n"}
        # This Task is explicitly projectless. A caller cannot attach its
        # output to an unrelated Project by supplying that Project's id.
        outcome, _, _ = self._producer_outcome(self.task_id, items)
        with self.assertRaisesRegex(promotion.PromotionError, "lineage/project differs"):
            promotion.register(items, root=self.root, review_task_id=self.task_id,
                               producer_outcome_id=outcome["promotion_id"],
                               project_id=99)

    def test_clean_producer_outcome_cannot_launder_other_candidate_bytes(self):
        blocked_bytes = {"src/example.py": b"BLOCKED PRODUCER\n"}
        clean_bytes = {"src/example.py": b"CLEAN PRODUCER\n"}
        blocked, _, _ = self._producer_outcome(self.task_id, blocked_bytes)
        tasks.add_finding(self.conn, self.task_id, "correctness", "blocker",
                          "blocked producer")
        clean_task = self.ready(policy=self.policy(ref="clean-policy-v1"))
        clean, _, _ = self._producer_outcome(clean_task, clean_bytes)
        self.assertNotEqual(blocked["promotion_id"], clean["promotion_id"])
        with self.assertRaisesRegex(promotion.PromotionError, "PRODUCER_BYTES_MISMATCH"):
            promotion.register(blocked_bytes, root=self.root,
                               review_task_id=clean_task,
                               producer_outcome_id=clean["promotion_id"])

    def test_rewritten_handoff_before_registration_cannot_forge_output(self):
        original = {"src/example.py": b"ORIGINAL\n"}
        forged = {"src/example.py": b"FORGED\n"}
        outcome, telemetry_path, handoff_path = self._producer_outcome(
            self.task_id, original)
        handoff = json.loads(handoff_path.read_text(encoding="utf-8"))
        handoff["artifacts"][0]["body"]["candidate_entries"] = self._entries(forged)
        handoff_path.write_text(json.dumps(handoff, sort_keys=True), encoding="utf-8")
        telemetry = json.loads(telemetry_path.read_text(encoding="utf-8"))
        telemetry["handoff_sha256"] = hashlib.sha256(
            handoff_path.read_bytes()).hexdigest()
        telemetry_path.write_text(json.dumps(telemetry, sort_keys=True),
                                  encoding="utf-8")
        with self.assertRaisesRegex(promotion.PromotionError,
                                    "output was not frozen in governed Review"):
            promotion.register(forged, root=self.root,
                               review_task_id=self.task_id,
                               producer_outcome_id=outcome["promotion_id"])

    def _short_promotion(self, candidate_id):
        """Exercise the real promotion blocker/CAS boundary, isolating slow axes."""
        good = Namespace(ok=True, to_dict=lambda: {"ok": True})
        source = fingerprint.worktree_fingerprint(self.root)
        with (mock.patch.object(promotion, "_self_integrity_findings", return_value=[]),
              mock.patch.object(promotion, "judge_axes", return_value=promotion.AxisReport()),
              mock.patch.object(promotion, "verify_tree", return_value=good),
              mock.patch.object(promotion, "_governed_candidate_review",
                                return_value={"ok": True, "fingerprint": source}),
              mock.patch.object(promotion, "_snapshot",
                                return_value=Namespace(path=self.root / "_workspace/lkg/unit")),
              mock.patch.object(promotion, "apply_candidate", return_value=[])):
            return promotion.promote(candidate_id, root=self.root, conn=self.conn,
                                     test_module="tests.test_ok")

    def test_blocked_actual_producer_stays_blocked_after_candidate_review(self):
        items = {"src/example.py": b"VALUE = 1\n"}
        outcome, _, _ = self._producer_outcome(self.task_id, items)
        candidate = promotion.register(items, root=self.root,
            review_task_id=self.task_id, producer_outcome_id=outcome["promotion_id"])
        promotion.bind_governed_review(candidate.candidate_id, root=self.root)
        tasks.add_finding(self.conn, self.task_id, "correctness", "blocker",
                          "producer correction required")
        decision = self._short_promotion(candidate.candidate_id)
        self.assertEqual(decision.decision, promotion.REJECTED)
        self.assertIn("PRODUCER_BLOCKER_OPEN", " ".join(decision.reasons))
        self.assertEqual(decision.applied, [])
        self.assertEqual(decision.lkg, "")

    def test_canonical_resolution_releases_only_the_blocker_gate(self):
        items = {"src/example.py": b"VALUE = 1\n"}
        outcome, _, _ = self._producer_outcome(self.task_id, items)
        candidate = promotion.register(items, root=self.root,
            review_task_id=self.task_id, producer_outcome_id=outcome["promotion_id"])
        promotion.bind_governed_review(candidate.candidate_id, root=self.root)
        finding = tasks.add_finding(self.conn, self.task_id, "correctness",
                                    "blocker", "producer correction required")
        self.assertEqual(self._short_promotion(candidate.candidate_id).decision,
                         promotion.REJECTED)
        run = tasks.record_run(self.conn, self.task_id, "test", "pass", self.root)
        tasks.resolve_finding(self.conn, self.task_id, finding,
                              reason="correction verified", evidence_run=run,
                              fingerprint=fingerprint.worktree_fingerprint(self.root))
        self.assertEqual(self._short_promotion(candidate.candidate_id).decision,
                         promotion.PROMOTED)


if __name__ == "__main__":
    unittest.main()
