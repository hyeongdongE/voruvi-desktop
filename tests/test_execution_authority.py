from __future__ import annotations

from datetime import datetime, timedelta, timezone
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import hashlib
from unittest import mock

from company import approvals as company_approvals
from company import db as company_db
from company.adapters import engineering as company_harness_adapter
from harness import (db, durable, execution_authority as authority,
                     state_digest, states, tasks)
from supervisor.adapters.base import Outcome
from supervisor.runtime_assignment import AssignmentContext, ObservedRuntime
from types import SimpleNamespace


class AuthorityFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="execution-authority-")
        self.root = Path(self.tmp.name)
        (self.root / ".claude").mkdir()
        (self.root / ".gitignore").write_text(
            "_workspace/\n__pycache__/\n*.pyc\n", encoding="utf-8")
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        self.conn = db.connect(self.root)
        self.goal = tasks.create_goal(self.conn, "dispatcher fixture")

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def policy(self, ref="automated-v1", *, project=None, approval=None,
               automated=True):
        return authority.define_policy(
            self.conn, policy_ref=ref, automated_allowed=automated,
            project_id=project, approval_subject=approval,
            source="isolated test policy")

    def ready(self, *, policy=None):
        task_id = tasks.create_task(
            self.conn, self.goal, "do exact work", ["evidence exists"],
            execution_policy=policy)
        tasks.refresh_ready(self.conn, self.goal)
        return task_id


class ExecutionClaimTest(AuthorityFixture):
    def test_claim_and_ready_to_running_are_one_transaction(self):
        task_id = self.ready(policy=self.policy())
        item = authority.claim_task(
            self.conn, task_id, owner_id="worker-1", project_id=None)
        self.assertEqual(tasks.resolve_task(self.conn, task_id)["status"], "RUNNING")
        self.assertEqual(item["attempt_number"], 1)
        self.assertEqual(
            self.conn.execute(
                "SELECT COUNT(*) n FROM transitions WHERE task_id=? AND "
                "to_status='RUNNING'", (task_id,)).fetchone()["n"], 1)
        observed = authority.diagnostics(self.conn)
        self.assertEqual(item["claim_id"], observed[-1]["claim_id"])
        self.assertEqual("automated-v1", observed[-1]["policy_ref"])

    def test_policy_rejection_rolls_back_task_transition(self):
        task_id = self.ready()  # explicit legacy/manual compatibility policy
        with self.assertRaises(authority.PolicyRejected):
            authority.claim_task(self.conn, task_id, owner_id="worker-1")
        self.assertEqual(tasks.resolve_task(self.conn, task_id)["status"], "READY")
        self.assertIsNone(authority.active_claim_for_task(self.conn, task_id))

    def test_one_claim_materializes_exactly_one_linked_execution_unit(self):
        task_id = self.ready(policy=self.policy())
        claim = authority.claim_task(self.conn, task_id, owner_id="worker-1")
        unit = authority.materialize_execution_unit(
            self.conn, claim["claim_id"], root=self.root)
        again = authority.materialize_execution_unit(
            self.conn, claim["claim_id"], root=self.root)
        self.assertEqual(unit["id"], again["id"])
        self.assertEqual(unit["claim_id"], claim["claim_id"])
        self.assertEqual(
            authority.claim(self.conn, claim["claim_id"])["execution_unit_id"],
            unit["id"])
        self.assertEqual(len(durable.active_units(root=self.root)), 1)

    def test_many_processes_race_and_only_one_claims(self):
        task_id = self.ready(policy=self.policy())
        barrier = self.root / "go"
        script = r"""
import json, os, sys, time
from pathlib import Path
from harness import db
from harness import execution_authority as a
root, task, barrier, owner = Path(sys.argv[1]), int(sys.argv[2]), Path(sys.argv[3]), sys.argv[4]
while not barrier.exists(): time.sleep(0.005)
conn = db.connect(root)
try:
    row = a.claim_task(conn, task, owner_id=owner)
    print(json.dumps({'ok': True, 'claim': row['claim_id']}), flush=True)
except Exception as exc:
    print(json.dumps({'ok': False, 'type': type(exc).__name__}), flush=True)
finally:
    conn.close()
"""
        procs = [subprocess.Popen(
            [sys.executable, "-c", script, str(self.root), str(task_id),
             str(barrier), f"worker-{i}"], cwd=Path(__file__).parents[1],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            for i in range(6)]
        barrier.write_text("go", encoding="utf-8")
        results = []
        for proc in procs:
            out, err = proc.communicate(timeout=20)
            self.assertFalse(err, err)
            results.append(json.loads(out.strip()))
        self.assertEqual(sum(row["ok"] for row in results), 1, results)
        self.assertEqual(
            self.conn.execute(
                "SELECT COUNT(*) n FROM execution_claims WHERE task_id=? AND "
                "released_at IS NULL", (task_id,)).fetchone()["n"], 1)
        self.assertEqual(
            self.conn.execute(
                "SELECT COUNT(*) n FROM transitions WHERE task_id=? AND "
                "to_status='RUNNING'", (task_id,)).fetchone()["n"], 1)

    def test_many_processes_claim_distinct_tasks_without_cross_talk(self):
        policy = self.policy()
        task_ids = [self.ready(policy=policy) for _ in range(6)]
        barrier = self.root / "many-go"
        script = r"""
import json, sys, time
from pathlib import Path
from harness import db
from harness import execution_authority as a
root, task, barrier = Path(sys.argv[1]), int(sys.argv[2]), Path(sys.argv[3])
while not barrier.exists(): time.sleep(0.005)
conn = db.connect(root)
try:
    row = a.claim_task(conn, task, owner_id=f'worker-{task}')
    print(json.dumps({'task': task, 'claim': row['claim_id']}), flush=True)
finally:
    conn.close()
"""
        procs = [subprocess.Popen(
            [sys.executable, "-c", script, str(self.root), str(task_id),
             str(barrier)], cwd=Path(__file__).parents[1],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            for task_id in task_ids]
        barrier.write_text("go", encoding="utf-8")
        results = []
        for proc in procs:
            out, err = proc.communicate(timeout=20)
            self.assertEqual(0, proc.returncode, err)
            results.append(json.loads(out.strip()))
        self.assertEqual(set(task_ids), {row["task"] for row in results})
        self.assertEqual(len(task_ids), self.conn.execute(
            "SELECT COUNT(*) n FROM execution_claims WHERE released_at IS NULL"
        ).fetchone()["n"])

    def test_non_ready_states_are_never_claimed(self):
        policy = self.policy()
        failed = self.ready(policy=policy)
        tasks.transition(self.conn, failed, states.RUNNING)
        tasks.transition(self.conn, failed, states.FAILED)
        blocked = self.ready(policy=policy)
        tasks.block(self.conn, blocked, "fixture blocker")
        completed = self.ready(policy=policy)
        tasks.transition(self.conn, completed, states.RUNNING)
        tasks.transition(self.conn, completed, states.VERIFYING)
        tasks.transition(self.conn, completed, states.REVIEWING)
        tasks.transition(self.conn, completed, states.COMPLETED)
        # Create this last so a later fixture refresh cannot promote it.
        planned = tasks.create_task(
            self.conn, self.goal, "planned", ["stays planned"],
            execution_policy=policy)
        for task_id in (planned, failed, blocked, completed):
            with self.subTest(task_id=task_id), self.assertRaisesRegex(
                    authority.ClaimRejected, "not READY"):
                authority.claim_task(
                    self.conn, task_id, owner_id=f"worker-{task_id}")

    def test_dead_expired_pre_unit_claim_uses_existing_recovery_states(self):
        task_id = self.ready(policy=self.policy())
        output = self.root / "claim.json"
        script = r"""
import json, sys
from pathlib import Path
from harness import db
from harness import execution_authority as a
root, task, output = Path(sys.argv[1]), int(sys.argv[2]), Path(sys.argv[3])
conn = db.connect(root)
row = a.claim_task(conn, task, owner_id='short-worker', lease_seconds=1)
output.write_text(json.dumps(row), encoding='utf-8')
conn.close()
"""
        subprocess.run([sys.executable, "-c", script, str(self.root),
                        str(task_id), str(output)],
                       cwd=Path(__file__).parents[1], check=True)
        claim = json.loads(output.read_text(encoding="utf-8"))
        recovered = authority.recover_pre_invocation_claim(
            self.conn, claim["claim_id"], root=self.root,
            now=datetime.now(timezone.utc) + timedelta(seconds=5))
        self.assertEqual(recovered["task"]["status"], "READY")
        self.assertEqual(recovered["task"]["attempts"], 0)
        transitions = self.conn.execute(
            "SELECT to_status FROM transitions WHERE task_id=? ORDER BY id",
            (task_id,)).fetchall()
        self.assertEqual([r["to_status"] for r in transitions][-3:],
                         ["RUNNING", "FAILED", "READY"])

    def test_live_owner_is_not_reclaimed_after_wall_clock_expiry(self):
        task_id = self.ready(policy=self.policy())
        claim = authority.claim_task(
            self.conn, task_id, owner_id="worker-1", lease_seconds=1)
        with self.assertRaisesRegex(authority.ClaimRejected, "still alive"):
            authority.recover_pre_invocation_claim(
                self.conn, claim["claim_id"], root=self.root,
                now=datetime.now(timezone.utc) + timedelta(seconds=5))

    def test_process_death_inside_claim_transaction_rolls_back_everything(self):
        task_id = self.ready(policy=self.policy())
        script = r"""
import os, sys
from pathlib import Path
from harness import db, tasks
root, task = Path(sys.argv[1]), int(sys.argv[2])
conn = db.connect(root)
conn.execute('BEGIN IMMEDIATE')
tasks.start_for_claim(conn, task)
os._exit(17)
"""
        done = subprocess.run(
            [sys.executable, "-c", script, str(self.root), str(task_id)],
            cwd=Path(__file__).parents[1])
        self.assertEqual(done.returncode, 17)
        self.assertEqual(tasks.resolve_task(self.conn, task_id)["status"], "READY")
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) n FROM execution_claims WHERE task_id=?", (task_id,)
        ).fetchone()["n"], 0)

    def test_dead_worker_after_unit_but_before_provider_is_safely_recovered(self):
        task_id = self.ready(policy=self.policy())
        output = self.root / "unit-claim.json"
        script = r"""
import json, sys
from pathlib import Path
from harness import db
from harness import execution_authority as a
from unittest.mock import patch
root, task, output = Path(sys.argv[1]), int(sys.argv[2]), Path(sys.argv[3])
conn = db.connect(root)
c = a.claim_task(conn, task, owner_id='short-worker', lease_seconds=1)
# This fixture models a genuinely standalone short-lived worker.  The live
# Codex app-server may otherwise become its session anchor, making the unit
# correctly ALIVE even after this child exits.
with patch('harness.durable.session_anchor', return_value=None):
    u = a.materialize_execution_unit(conn, c['claim_id'], root=root, lease_seconds=1)
output.write_text(json.dumps({'claim': c['claim_id'], 'unit': u['id']}), encoding='utf-8')
conn.close()
"""
        subprocess.run([sys.executable, "-c", script, str(self.root),
                        str(task_id), str(output)], cwd=Path(__file__).parents[1],
                       check=True)
        refs = json.loads(output.read_text(encoding="utf-8"))
        recovered = authority.recover_pre_invocation_claim(
            self.conn, refs["claim"], root=self.root,
            now=datetime.now(timezone.utc) + timedelta(seconds=5))
        self.assertEqual(recovered["task"]["status"], "READY")
        self.assertEqual(durable.load_unit(
            refs["unit"], root=self.root)["state"], durable.RECLAIMED)

    def test_provider_started_crash_blocks_instead_of_rerunning(self):
        task_id = self.ready(policy=self.policy())
        output = self.root / "provider-crash.json"
        script = r"""
import json, sys
from pathlib import Path
from harness import db, durable
from harness import execution_authority as a
root, task, output = Path(sys.argv[1]), int(sys.argv[2]), Path(sys.argv[3])
conn = db.connect(root)
c = a.claim_task(conn, task, owner_id='provider-worker', lease_seconds=1)
u = a.materialize_execution_unit(conn, c['claim_id'], root=root, lease_seconds=1)
r = durable.begin_runtime_assignment(task, agent_manifest_id='backend-implementer',
    root=root, run_id='crashed-run', provider='codex')
output.write_text(json.dumps({'claim': c['claim_id'], 'unit': u['id'],
    'assignment': r['assignment_id']}), encoding='utf-8')
conn.close()
"""
        subprocess.run([sys.executable, "-c", script, str(self.root),
                        str(task_id), str(output)], cwd=Path(__file__).parents[1],
                       check=True)
        refs = json.loads(output.read_text(encoding="utf-8"))
        with self.assertRaisesRegex(durable.DurableError, "RuntimeAssignment"):
            durable.reclaim(
                self.conn, refs["unit"], root=self.root,
                now=datetime.now(timezone.utc) + timedelta(seconds=5))
        recovered = authority.recover_interrupted_execution(
            self.conn, refs["claim"], root=self.root,
            now=datetime.now(timezone.utc) + timedelta(seconds=5))
        self.assertEqual(recovered["task"]["status"], "BLOCKED")
        self.assertEqual(durable.load_unit(
            refs["unit"], root=self.root)["state"], durable.RELEASED)
        assignment = next(item for item in durable.list_runtime_assignments(
            root=self.root) if item["assignment_id"] == refs["assignment"])
        self.assertEqual(assignment["lifecycle"], durable.RUNTIME_ENDED)
        self.assertEqual(assignment["terminal_status"], "INTERRUPTED")


class ExecutionPolicyTest(AuthorityFixture):
    def test_execution_authority_tables_are_on_the_state_digest_axis(self):
        task_id = self.ready(policy=self.policy())
        before = state_digest.state_digest(self.root)
        self.conn.execute(
            "UPDATE execution_policies SET automated_allowed=0 "
            "WHERE policy_ref='automated-v1'")
        self.conn.commit()
        with self.assertRaisesRegex(state_digest.StateDigestError,
                                    "execution_policies"):
            state_digest.assert_state_stores_unchanged(before, self.root)

    def test_legacy_tasks_are_explicit_and_automated_dispatch_fails_closed(self):
        task_id = self.ready()
        row = self.conn.execute(
            "SELECT policy_ref,policy_version,bound_by,provenance "
            "FROM task_execution_policies WHERE task_id=?", (task_id,)
        ).fetchone()
        self.assertEqual(db.LEGACY_POLICY_REF, row["policy_ref"])
        self.assertEqual(db.LEGACY_POLICY_VERSION, row["policy_version"])
        decision = authority.evaluate_policy(
            self.conn, task_id, mode=authority.AUTOMATED)
        self.assertFalse(decision.allowed)
        self.assertIn("forbids automated", decision.reason)

    def test_approval_policy_denies_then_accepts_exact_company_approval(self):
        policy = self.policy(
            "release-v1", project=9,
            approval=company_approvals.PRODUCTION_RELEASE)
        task_id = self.ready(policy=policy)
        requirement = authority.approval_requirement(self.conn, task_id)
        self.assertEqual(9, requirement["project_id"])
        self.assertEqual(company_approvals.PRODUCTION_RELEASE,
                         requirement["approval_subject"])
        with self.assertRaisesRegex(authority.PolicyRejected,
                                    "does not match"):
            authority.record_approval_proof(
                self.conn, task_id, project_id=10,
                approval_subject=company_approvals.PRODUCTION_RELEASE,
                approval_ref="approval:1", approved_at="2026-01-01T00:00:00+00:00")
        with self.assertRaises(authority.PolicyRejected):
            authority.claim_task(
                self.conn, task_id, owner_id="worker-1", project_id=9)

        cconn = company_db.connect(self.root)
        try:
            cconn.execute(
                "INSERT INTO projects(id,name,state,created_at,updated_at)"
                " VALUES (9,'fixture','RELEASE_READY',?,?)",
                (company_db.now(), company_db.now()))
            cconn.commit()
            approval_id = company_db.record_approval(
                cconn, 9, company_approvals.PRODUCTION_RELEASE,
                "human-principal:owner", company_approvals.APPROVED)
        finally:
            cconn.close()
        cconn = company_db.connect(self.root)
        try:
            ref = company_harness_adapter.import_execution_approval(
                cconn, self.conn, task_id)
        finally:
            cconn.close()
        self.assertEqual(ref, f"approval:{approval_id}")
        claimed = authority.claim_task(
            self.conn, task_id, owner_id="worker-1", project_id=9)
        self.assertEqual(claimed["task_id"], task_id)

    def test_wrong_project_binding_is_denied(self):
        task_id = self.ready(policy=self.policy("p9-v1", project=9))
        with self.assertRaises(authority.PolicyRejected):
            authority.claim_task(
                self.conn, task_id, owner_id="worker-1", project_id=10)

    def test_policy_binding_cannot_be_silently_changed(self):
        first = self.policy("first-v1")
        second = self.policy("second-v1")
        task_id = self.ready(policy=first)
        with self.assertRaisesRegex(authority.PolicyRejected, "immutable"):
            authority.bind_policy(
                self.conn, task_id, policy_ref=second[0],
                policy_version=second[1], bound_by="test", provenance="rewrite")


class SupervisorOutcomeAdapterTest(AuthorityFixture):
    def setUp(self):
        super().setUp()
        self.task_id = self.ready(policy=self.policy())
        self.claim = authority.claim_task(
            self.conn, self.task_id, owner_id="outcome-worker")
        self.unit = authority.materialize_execution_unit(
            self.conn, self.claim["claim_id"], root=self.root)
        self.run_id = "run-exact-1"
        class FixtureProvider:
            name = "codex"
            def __init__(self, session): self.session = session
            def run(self, **_kwargs):
                return Outcome(ok=True, status="COMPLETED",
                               provider_session_ref=self.session)
        context = AssignmentContext(self.root, self.task_id, self.run_id)
        for agent_id, role, session in (
                ("backend-implementer", "WORKER", "producer-session"),
                ("code-reviewer", "INTERNAL_REVIEWER", "reviewer-session")):
            runtime = ObservedRuntime(FixtureProvider(session), context,
                                      provider="codex", role=role)
            outcome = runtime.run(agent=SimpleNamespace(agent_id=agent_id),
                                  repo=self.root, prompt="fixture", timeout=1)
            assignment = next(item for item in durable.list_runtime_assignments(
                root=self.root) if item["assignment_id"] ==
                outcome.raw["runtime_assignment"]["assignment_id"])
            if role == "WORKER":
                self.producer = assignment
            else:
                self.reviewer = assignment
        self.home = self.root / "_workspace" / "supervisor-fixture"
        self.home.mkdir(parents=True)
        self.handoff_path = self.home / f"{self.run_id}-handoff.json"
        self.telemetry_path = self.home / f"{self.run_id}.json"
        self._write_outcome()

    def _write_outcome(self, *, verdict="complete", passed=True,
                       task_id=None, run_id=None, fingerprint_value=None,
                       findings=None, test_command=None):
        source_fingerprint = __import__(
            "harness.fingerprint", fromlist=["x"]).worktree_fingerprint(self.root)
        def binding(item):
            return {key: item.get(key) for key in (
                "assignment_id", "runtime_instance_id", "task_id",
                "attempt_number", "execution_unit_id", "run_id",
                "agent_manifest_id", "provider", "role", "provider_session_ref")}
        handoff = {
            "artifacts": [
                {"kind": "Implementation", "producer": "backend-implementer",
                 "artifact_id": "implementation-artifact", "body": {
                     "_execution": {"runtime_assignment": binding(self.producer)}}},
                {"kind": "TestEvidence", "producer": "test-engineer",
                 "artifact_id": "test-artifact", "body": {
                     "command": test_command or db.DEFAULT_TEST_COMMAND,
                     "passed": passed, "output": "ok", "failures": []}},
                {"kind": "CodeReview", "producer": "code-reviewer",
                 "artifact_id": "review-artifact", "body": {
                     "checked": ["changed files"],
                     "requirement_coverage": {"AC-1": "ok"},
                     "findings": [],
                     "_execution": {
                         "runtime_assignment": binding(self.reviewer),
                         "review_target": {
                             "before_fingerprint": source_fingerprint,
                             "after_fingerprint": source_fingerprint},
                         "route": {"provider": "codex", "review_type": "internal"}}}},
            ],
            "findings": findings or [],
        }
        self.handoff_path.write_text(
            json.dumps(handoff, sort_keys=True), encoding="utf-8")
        digest = hashlib.sha256(self.handoff_path.read_bytes()).hexdigest()
        telemetry = {
            "run_id": run_id or self.run_id,
            "task_id": self.task_id if task_id is None else task_id,
            "claim_id": self.claim["claim_id"],
            "execution_unit_id": self.unit["id"],
            "repository_fingerprint": (fingerprint_value or
                __import__("harness.fingerprint", fromlist=["x"]).worktree_fingerprint(
                    self.root)),
            "handoff_sha256": digest,
            "final_result": verdict,
        }
        self.telemetry_path.write_text(
            json.dumps(telemetry, sort_keys=True), encoding="utf-8")

    def promote(self):
        return authority.promote_supervisor_outcome(
            self.conn, root=self.root, claim_id=self.claim["claim_id"],
            execution_unit_id=self.unit["id"], run_id=self.run_id,
            telemetry_path=self.telemetry_path,
            handoff_path=self.handoff_path)

    def test_unreferenced_non_run_retry_does_not_invalidate_final_evidence(self):
        class UnavailableProvider:
            name = "codex"
            def run(self, **_kwargs):
                return Outcome(ok=False, status="NOT_RUN",
                               error="temporary sandbox startup failure")
        runtime = ObservedRuntime(
            UnavailableProvider(),
            AssignmentContext(self.root, self.task_id, self.run_id),
            provider="codex", role="WORKER")
        result = runtime.run(agent=SimpleNamespace(agent_id="backend-implementer"),
                             repo=self.root, prompt="fixture", timeout=1)
        self.assertEqual("NOT_RUN", result.status)
        # The failed attempt produced no handoff Artifact; the exact later
        # Producer and Reviewer assignments remain independently checked.
        self.assertIsNotNone(self.promote())

    def test_non_run_retry_cannot_be_used_as_artifact_producer(self):
        class UnavailableProvider:
            name = "codex"
            def run(self, **_kwargs):
                return Outcome(ok=False, status="NOT_RUN",
                               error="temporary sandbox startup failure")
        runtime = ObservedRuntime(
            UnavailableProvider(),
            AssignmentContext(self.root, self.task_id, self.run_id),
            provider="codex", role="WORKER")
        result = runtime.run(agent=SimpleNamespace(agent_id="backend-implementer"),
                             repo=self.root, prompt="fixture", timeout=1)
        failed = result.raw["runtime_assignment"]
        self.mutate_handoff(lambda handoff: handoff["artifacts"][0]["body"][
            "_execution"]["runtime_assignment"].update(failed))
        with self.assertRaises(authority.OutcomeRejected):
            self.promote()

    def test_qa_only_outcome_uses_measured_test_artifact_not_implementation(self):
        task = tasks.resolve_task(self.conn, self.task_id)
        validation = tasks.validation(task)
        validation.update(required_capability="test.run",
                          expected_artifact_kind="EngineeringResult")
        self.conn.execute("UPDATE tasks SET validation_requirements=? WHERE id=?",
                          (json.dumps(validation), self.task_id))
        self.conn.commit()
        def qa_handoff(handoff):
            worker = handoff["artifacts"][0]["body"]["_execution"]
            handoff["artifacts"] = [item for item in handoff["artifacts"]
                                    if item["kind"] != "Implementation"]
            handoff["artifacts"][0]["body"]["_execution"] = worker
            handoff["artifacts"][0]["producer"] = "backend-implementer"
            from harness.fingerprint import worktree_fingerprint
            current = worktree_fingerprint(self.root)
            handoff["artifacts"][0]["body"]["supervisor_source_identity"] = {
                "source_root": str(self.root),
                "before_fingerprint": current,
                "after_fingerprint": current,
            }
        self.mutate_handoff(qa_handoff)
        promoted = self.promote()
        self.assertIsNotNone(promoted)
        self.assertEqual("REVIEWING", tasks.resolve_task(
            self.conn, self.task_id)["status"])

    def test_qa_only_outcome_rejects_missing_measured_source_identity(self):
        task = tasks.resolve_task(self.conn, self.task_id)
        validation = tasks.validation(task)
        validation.update(required_capability="test.run",
                          expected_artifact_kind="EngineeringResult")
        self.conn.execute("UPDATE tasks SET validation_requirements=? WHERE id=?",
                          (json.dumps(validation), self.task_id))
        self.conn.commit()
        def qa_without_source(handoff):
            worker = handoff["artifacts"][0]["body"]["_execution"]
            handoff["artifacts"] = [item for item in handoff["artifacts"]
                                    if item["kind"] != "Implementation"]
            handoff["artifacts"][0]["body"]["_execution"] = worker
            handoff["artifacts"][0]["producer"] = "backend-implementer"
        self.mutate_handoff(qa_without_source)
        with self.assertRaisesRegex(authority.OutcomeRejected,
                                    "current Project source"):
            self.promote()

    def mutate_handoff(self, mutate):
        handoff = json.loads(self.handoff_path.read_text(encoding="utf-8"))
        mutate(handoff)
        self.handoff_path.write_text(json.dumps(handoff, sort_keys=True),
                                     encoding="utf-8")
        telemetry = json.loads(self.telemetry_path.read_text(encoding="utf-8"))
        telemetry["handoff_sha256"] = hashlib.sha256(
            self.handoff_path.read_bytes()).hexdigest()
        self.telemetry_path.write_text(json.dumps(telemetry, sort_keys=True),
                                       encoding="utf-8")

    def bind_design_outcome(self, *, reviewed_version=True,
                            capability="ux.design", expected="UX_SPEC",
                            artifact_kind="UXSpec"):
        validation = tasks.validation(tasks.resolve_task(self.conn, self.task_id))
        validation.update({"required_capability": capability,
                           "expected_artifact_kind": expected})
        self.conn.execute("UPDATE tasks SET validation_requirements=? WHERE id=?",
                          (json.dumps(validation), self.task_id))
        self.conn.commit()

        def convert(handoff):
            producer = handoff["artifacts"][0]
            producer["kind"] = artifact_kind
            producer["artifact_id"] = "ux-exact-v1"
            producer["body"].update({
                "user_flows": [{"goal": "student work", "steps": ["open"]}],
                "screens": [{"name": "projects", "purpose": "list"}],
                "states": [{"screen": "projects", "state": "empty"}],
                "edge_cases": ["network error"]})
            review = handoff["artifacts"][2]["body"]
            review["reviewed_artifact_id"] = producer["artifact_id"]
            raw = json.dumps(producer, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=False).encode("utf-8")
            review["reviewed_artifact_sha256"] = hashlib.sha256(raw).hexdigest()
            if not reviewed_version:
                producer["body"]["screens"].append({"name": "later"})
            handoff["artifacts"] = [producer, handoff["artifacts"][2]]

        self.mutate_handoff(convert)

    def test_design_artifact_exact_review_promotes(self):
        self.bind_design_outcome()
        promoted = self.promote()
        self.assertTrue(promoted["review_run_id"])
        self.assertIsNone(promoted["test_run_id"])
        self.assertEqual("REVIEWING", tasks.resolve_task(
            self.conn, self.task_id)["status"])

    def bind_release_outcome(self):
        validation = tasks.validation(tasks.resolve_task(self.conn, self.task_id))
        validation.update(required_capability='release.prepare', expected_artifact_kind='DELIVERABLE')
        self.conn.execute('UPDATE tasks SET validation_requirements=? WHERE id=?',
                          (json.dumps(validation), self.task_id))
        self.conn.commit()
        source = __import__('harness.fingerprint', fromlist=['x']).worktree_fingerprint(self.root)
        def convert(handoff):
            producer = handoff['artifacts'][0]
            producer.update(kind='ReleaseEvidence', artifact_id='release-exact-v1')
            producer['body'].update(version='0.1.0', env_keys=['PROJECT10_DB'])
            handoff['artifacts'][1]['body']['supervisor_source_identity'] = {
                'source_root': str(self.root), 'before_fingerprint': source, 'after_fingerprint': source}
            review = handoff['artifacts'][2]['body']
            review['reviewed_artifact_id'] = producer['artifact_id']
            review['reviewed_artifact_sha256'] = hashlib.sha256(json.dumps(
                producer, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()
        self.mutate_handoff(convert)

    def test_native_release_requires_exact_review_and_actual_tests_without_implementation(self):
        self.bind_release_outcome()
        promoted = self.promote()
        self.assertTrue(promoted['test_run_id'])
        self.assertTrue(promoted['review_run_id'])

    def test_release_changed_after_review_is_rejected(self):
        self.bind_release_outcome()
        self.mutate_handoff(lambda h: h['artifacts'][0]['body'].update(version='0.2.0'))
        with self.assertRaisesRegex(authority.OutcomeRejected, 'exact artifact bytes'): self.promote()

    def test_release_without_measured_source_or_passing_tests_is_rejected(self):
        self.bind_release_outcome()
        self.mutate_handoff(lambda h: h['artifacts'][1]['body'].pop('supervisor_source_identity'))
        with self.assertRaisesRegex(authority.OutcomeRejected, 'bound to current Project source'): self.promote()
        self._write_outcome(passed=False)
        self.bind_release_outcome()
        with self.assertRaisesRegex(authority.OutcomeRejected, 'TestEvidence did not pass'): self.promote()

    def test_native_release_cannot_satisfy_an_implementation_task(self):
        self.bind_release_outcome()
        validation = tasks.validation(tasks.resolve_task(self.conn, self.task_id))
        validation.update(required_capability='backend.implement', expected_artifact_kind='BACKEND_IMPLEMENTATION')
        self.conn.execute('UPDATE tasks SET validation_requirements=? WHERE id=?',
                          (json.dumps(validation), self.task_id))
        self.conn.commit()
        with self.assertRaisesRegex(authority.OutcomeRejected, 'Implementation evidence is missing'): self.promote()

    def test_architecture_artifact_exact_review_promotes_without_code_output(self):
        self.bind_design_outcome(capability="arch.design",
                                 expected="ArchitectureSpec",
                                 artifact_kind="ArchitectureSpec")
        promoted = self.promote()
        self.assertTrue(promoted["review_run_id"])
        self.assertIsNone(promoted["test_run_id"])

    def test_architecture_old_version_review_is_rejected(self):
        self.bind_design_outcome(reviewed_version=False,
                                 capability="arch.design",
                                 expected="ArchitectureSpec",
                                 artifact_kind="ArchitectureSpec")
        with self.assertRaisesRegex(authority.OutcomeRejected,
                                    "exact artifact bytes"):
            self.promote()

    def test_design_review_of_old_artifact_version_is_rejected(self):
        self.bind_design_outcome(reviewed_version=False)
        with self.assertRaisesRegex(authority.OutcomeRejected,
                                    "exact artifact bytes"):
            self.promote()

    def test_design_historical_finding_requires_earlier_exact_review(self):
        self.bind_design_outcome()
        self.mutate_handoff(lambda handoff: handoff["findings"].append({
            "severity": "major", "summary": "unreviewed historical issue"}))
        with self.assertRaisesRegex(authority.OutcomeRejected,
                                    "earlier Review provenance"):
            self.promote()

    def test_design_corrected_version_may_pass_after_prior_review_finding(self):
        self.bind_design_outcome()

        def history(handoff):
            first, last_review = handoff["artifacts"]
            first_review = json.loads(json.dumps(last_review))
            first_review["artifact_id"] = "review-v1"
            finding = {"severity": "major", "summary": "mobile flow missing"}
            first_review["body"]["findings"] = [finding]
            corrected = json.loads(json.dumps(first))
            corrected["artifact_id"] = "ux-exact-v2"
            corrected["version"] = 2
            corrected["body"]["states"].append({
                "screen": "projects", "state": "mobile"})
            last_review["version"] = 2
            last_review["body"]["reviewed_artifact_id"] = corrected["artifact_id"]
            raw = json.dumps(corrected, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=False).encode("utf-8")
            last_review["body"]["reviewed_artifact_sha256"] = hashlib.sha256(
                raw).hexdigest()
            handoff["artifacts"] = [first, first_review, corrected, last_review]
            handoff["findings"] = [finding]

        self.mutate_handoff(history)
        self.assertTrue(self.promote()["review_run_id"])

    def test_corrected_implementation_preserves_reviewed_prior_finding(self):
        def history(handoff):
            implementation, test, review = handoff["artifacts"]
            prior_review = json.loads(json.dumps(review))
            prior_review["artifact_id"] = "review-v1"
            prior_review["body"]["_execution"]["review_target"] = {
                "before_fingerprint": "a" * 64,
                "after_fingerprint": "a" * 64}
            finding = {"severity": "major", "summary": "old API error gap"}
            prior_review["body"]["findings"] = [finding]
            corrected = json.loads(json.dumps(implementation))
            corrected["artifact_id"] = "implementation-v2"
            qualified_test = json.loads(json.dumps(test))
            qualified_test["artifact_id"] = "test-v2"
            qualified_test["body"]["supervisor_build_evidence"] = {
                "command": "python -m compileall -q .", "passed": True}
            review["body"]["requirement_coverage"] = {
                "AC-1": "ok (제공된 테스트·빌드 실행 증거 기준)"}
            handoff["artifacts"] = [implementation, test, prior_review,
                                    corrected, qualified_test, review]
            handoff["findings"] = [finding]
        self.mutate_handoff(history)
        self.assertTrue(self.promote()["review_run_id"])

    def test_implementation_historical_finding_without_review_is_rejected(self):
        def history(handoff):
            implementation, test, review = handoff["artifacts"]
            corrected = json.loads(json.dumps(implementation))
            corrected["artifact_id"] = "implementation-v2"
            handoff["artifacts"] = [implementation, test, corrected, review]
            handoff["findings"] = [{"severity": "major", "summary": "unreviewed"}]
        self.mutate_handoff(history)
        with self.assertRaisesRegex(authority.OutcomeRejected,
                                    "historical implementation Finding lacks Review provenance"):
            self.promote()

    def _measured_failure_rework(self, mutate=None):
        class Provider:
            name = "codex"
            def run(self, **_kwargs):
                return Outcome(ok=True, status="COMPLETED",
                               provider_session_ref="fixture-" + self.agent)
        observed = {}
        for agent, role in [("test-engineer", "ROOT"),
                            ("frontend-implementer", "WORKER"),
                            ("code-reviewer", "INTERNAL_REVIEWER")]:
            provider = Provider()
            provider.agent = agent
            runtime = ObservedRuntime(provider,
                AssignmentContext(self.root, self.task_id, self.run_id),
                provider="codex", role=role)
            result = runtime.run(agent=SimpleNamespace(agent_id=agent),
                                 repo=self.root, prompt="fixture", timeout=1)
            observed[agent] = result.raw["runtime_assignment"]
        def history(handoff):
            old, test, review = handoff["artifacts"]
            old["version"] = 1
            failed = json.loads(json.dumps(test))
            failed["artifact_id"] = "failed-measured-test"
            failed["body"].update(passed=False,
                output="SUPERVISOR_MEASURED_FAIL: canonical test command exit=nonzero; stdout=1 failed; stderr=. Provider sandbox could not execute this command; its separate sandbox_report is not a customer product test result.",
                supervisor_source_identity={"source_root": str(self.root),
                    "before_fingerprint": "a" * 64, "after_fingerprint": "a" * 64},
                _execution={"runtime_assignment": observed["test-engineer"]})
            new = json.loads(json.dumps(old))
            new.update(artifact_id="corrected-implementation", version=2,
                       producer="frontend-implementer")
            new["body"]["_execution"]["runtime_assignment"] = observed["frontend-implementer"]
            test["body"]["supervisor_build_evidence"] = {"passed": True}
            review["body"]["_execution"]["runtime_assignment"] = observed["code-reviewer"]
            handoff["artifacts"] = [old, failed, new, test, review]
            handoff["findings"] = [{"severity": "blocker", "against": "Implementation",
                "summary": "시험이 실패한다: stdout=1 failed; stderr=",
                "detail": "test-engineer 가 돌린 결과와 Supervisor 가 직접 돌린 결과가 모두 실패다. 구현으로 돌려보낸다."}]
            if mutate:
                mutate(handoff)
        self.mutate_handoff(history)

    def test_measured_test_failure_corrected_and_freshly_reviewed_is_admissible(self):
        self._measured_failure_rework()
        original = self.handoff_path.read_bytes()
        self.assertTrue(self.promote()["review_run_id"])
        self.assertEqual(original, self.handoff_path.read_bytes())

    def test_measured_test_failure_wrong_summary_is_rejected(self):
        self._measured_failure_rework(lambda h: h["findings"][0].update(summary="unrelated failure"))
        with self.assertRaises(authority.OutcomeRejected):
            self.promote()

    def test_measured_test_failure_wrong_command_is_rejected(self):
        self._measured_failure_rework(lambda h: h["artifacts"][1]["body"].update(command="true"))
        with self.assertRaises(authority.OutcomeRejected):
            self.promote()

    def test_measured_test_failure_missing_assignment_is_rejected(self):
        self._measured_failure_rework(lambda h: h["artifacts"][1]["body"].pop("_execution"))
        with self.assertRaises(authority.OutcomeRejected):
            self.promote()

    def test_measured_test_failure_without_newer_implementation_is_rejected(self):
        self._measured_failure_rework(lambda h: h["artifacts"][2].update(version=1))
        with self.assertRaises(authority.OutcomeRejected):
            self.promote()

    def test_measured_test_failure_reordered_history_is_rejected(self):
        def reorder(h):
            h["artifacts"][1], h["artifacts"][2] = h["artifacts"][2], h["artifacts"][1]
        self._measured_failure_rework(reorder)
        with self.assertRaises(authority.OutcomeRejected):
            self.promote()

    def test_measured_test_failure_wrong_source_is_rejected(self):
        self._measured_failure_rework(lambda h: h["artifacts"][1]["body"][
            "supervisor_source_identity"].update(source_root="/another-project"))
        with self.assertRaises(authority.OutcomeRejected):
            self.promote()

    def test_measured_test_failure_non_tester_assignment_is_rejected(self):
        def replace(h):
            old_test = h["artifacts"][1]
            old_test["producer"] = "backend-implementer"
            old_test["body"]["_execution"] = h["artifacts"][0]["body"]["_execution"]
        self._measured_failure_rework(replace)
        with self.assertRaises(authority.OutcomeRejected):
            self.promote()

    def _same_source_report_rework(self, mutate=None):
        def history(handoff):
            old, test, current_review = handoff["artifacts"]
            old.update(version=1)
            old["body"]["summary"] = "Tests not yet measured at production time"
            prior = json.loads(json.dumps(current_review))
            prior.update(artifact_id="review-v1", version=1,
                         stands_on=[old["artifact_id"]])
            finding = {"severity": "major", "summary": "Report lacks measured test result"}
            prior["body"]["findings"] = [finding]
            new = json.loads(json.dumps(old))
            new.update(artifact_id="implementation-v2", version=2)
            new["body"]["summary"] = "Report records later measured test result"
            current_review.update(version=2, stands_on=[new["artifact_id"]])
            handoff["artifacts"] = [old, prior, new, test, current_review]
            handoff["findings"] = [finding]
            if mutate:
                mutate(handoff)
        self.mutate_handoff(history)

    def test_same_source_report_rework_preserves_old_fail_and_promotes_fresh_review(self):
        self._same_source_report_rework()
        self.assertTrue(self.promote()["review_run_id"])
        handoff = json.loads(self.handoff_path.read_text())
        self.assertEqual(len(handoff["findings"]), 1)
        self.assertEqual(len(handoff["artifacts"][1]["body"]["findings"]), 1)

    def test_same_source_rework_rejects_missing_old_target_link(self):
        self._same_source_report_rework(lambda h: h["artifacts"][1].update(stands_on=[]))
        with self.assertRaisesRegex(authority.OutcomeRejected, "exact Artifact lineage"):
            self.promote()

    def test_same_source_rework_rejects_old_review_for_current_report(self):
        self._same_source_report_rework(lambda h: h["artifacts"][-1].update(
            stands_on=[h["artifacts"][0]["artifact_id"]]))
        with self.assertRaisesRegex(authority.OutcomeRejected, "exact Artifact lineage"):
            self.promote()

    def test_same_source_rework_rejects_unversioned_report(self):
        self._same_source_report_rework(lambda h: h["artifacts"][2].update(version=1))
        with self.assertRaisesRegex(authority.OutcomeRejected, "corrected Artifact version"):
            self.promote()

    def test_same_source_rework_rejects_ungoverned_prior_review(self):
        self._same_source_report_rework(lambda h: h["artifacts"][1]["body"]["_execution"].pop("runtime_assignment"))
        with self.assertRaisesRegex(authority.OutcomeRejected, "RuntimeAssignment provenance"):
            self.promote()

    def test_same_source_rework_rejects_duplicate_artifact_identity(self):
        self._same_source_report_rework(lambda h: h["artifacts"][2].update(
            artifact_id=h["artifacts"][0]["artifact_id"]))
        with self.assertRaisesRegex(authority.OutcomeRejected, "exact Artifact lineage"):
            self.promote()

    def test_corrected_test_evidence_finding_keeps_history_and_promotes(self):
        def history(handoff):
            implementation, test, review = handoff["artifacts"]
            old_test = json.loads(json.dumps(test))
            old_test["artifact_id"] = "test-v1"
            corrected = json.loads(json.dumps(implementation))
            corrected["artifact_id"] = "implementation-v2"
            test["body"]["supervisor_build_evidence"] = {
                "command": "python -m compileall -q .", "passed": True}
            review["body"]["resolved_prior_findings"] = [{
                "summary": "old test gap", "evidence": "tests/test_api.py::test_gap"}]
            handoff["artifacts"] = [implementation, old_test, corrected,
                                    test, review]
            handoff["findings"] = [{
                "severity": "major", "summary": "old test gap",
                "against": "Implementation", "requirement_id": "AC-1",
                "detail": "test-engineer 가 TestEvidence 를 만들며 지적했다"}]
        self.mutate_handoff(history)
        self.assertTrue(self.promote()["review_run_id"])

    def test_forged_existing_source_reuse_is_rejected(self):
        def forge(handoff):
            body = handoff["artifacts"][0]["body"]
            body["changed_files"] = []
            body["adopt_existing_source"] = True
            body["existing_source_provenance"] = {
                "assignment_id": "forged",
                "project_source_root": str(self.root),
                "source_fingerprint": "a" * 64}
        self.mutate_handoff(forge)
        with self.assertRaisesRegex(authority.OutcomeRejected,
                                    "reuse binding is invalid"):
            self.promote()

    def test_valid_test_and_review_evidence_are_promoted_without_completion(self):
        result = self.promote()
        self.assertTrue(result["test_run_id"])
        self.assertTrue(result["review_run_id"])
        self.assertEqual(tasks.resolve_task(self.conn, self.task_id)["status"],
                         "REVIEWING")
        self.assertEqual(durable.load_unit(
            self.unit["id"], root=self.root)["state"], durable.RELEASED)
        self.assertIsNotNone(authority.claim(
            self.conn, self.claim["claim_id"])["released_at"])

    def test_fresh_independent_review_promotes_and_existing_completion_gate_passes(self):
        from harness import cli, gate, validate
        command = "python -c \"import sys; sys.exit(0)\""
        task = tasks.resolve_task(self.conn, self.task_id)
        requirements = tasks.validation(task)
        requirements.update({"test_command": command, "build_command": command,
                             "regression_command": command})
        self.conn.execute("UPDATE tasks SET validation_requirements=? WHERE id=?",
                          (json.dumps(requirements), self.task_id))
        self.conn.commit()
        self._write_outcome(test_command=command)
        promoted = self.promote()
        self.assertTrue(promoted["review_run_id"])
        self.assertEqual(promoted["review_run_id"],
                         gate.evaluate(self.conn, self.task_id, self.root)
                         .evidence.get("review"))
        with mock.patch("harness.db.project_root", return_value=self.root):
            self.assertEqual(0, cli.cmd_complete(argparse.Namespace(task=self.task_id)))
        self.assertEqual(states.COMPLETED,
                         tasks.resolve_task(self.conn, self.task_id)["status"])
        self.assertTrue(validate.evaluate(self.conn, self.task_id, self.root).ok)

    def test_pipeline_governed_reviewer_to_promotion_and_completion(self):
        import copy
        import re
        from harness import cli
        from supervisor import pipeline
        from supervisor.analyze import analyze
        from supervisor.providers import PolicyRuntime
        from supervisor.team import compose
        from supervisor.workspace import open_workspace
        from tests import test_supervisor_team as fixtures

        command = "python -m unittest discover -s tests -q"
        requirements = tasks.validation(tasks.resolve_task(self.conn, self.task_id))
        requirements.update({"test_command": command,
                             "build_command": "python -c 'import sys; sys.exit(0)'",
                             "regression_command": "python -c 'import sys; sys.exit(0)'"})
        self.conn.execute("UPDATE tasks SET validation_requirements=? WHERE id=?",
                          (json.dumps(requirements), self.task_id))
        self.conn.commit()
        (self.root / "src").mkdir()
        (self.root / "src" / "app.py").write_text("def f():\n    return 1\n",
                                                     encoding="utf-8")
        (self.root / "tests").mkdir()
        (self.root / "tests" / "test_app.py").write_text(
            "import unittest\n\nclass T(unittest.TestCase):\n"
            "    def test_ok(self):\n        self.assertTrue(True)\n",
            encoding="utf-8")
        script = {kind: [copy.deepcopy(body)] for kind, body in (
            (pipeline.PRODUCT_BRIEF, fixtures.BRIEF),
            (pipeline.UX_SPEC, fixtures.UX),
            (pipeline.DESIGN_SPEC, fixtures.DESIGN),
            (pipeline.IMPLEMENTATION, fixtures.IMPL),
            (pipeline.TEST_EVIDENCE, fixtures.TESTS),
            (pipeline.CODE_REVIEW, fixtures.REVIEW_OK))}

        class ProviderFixture:
            name = "codex"
            def __init__(self): self.calls = 0
            def available(self): return True
            def unavailable_reason(self): return ""
            def run(self, *, agent, repo, prompt, timeout):
                kind = re.search(r"\[내놓을 것: (\w+)\]", prompt).group(1)
                self.calls += 1
                if kind == pipeline.IMPLEMENTATION:
                    path = repo / "src" / "app.py"
                    path.write_text(path.read_text(encoding="utf-8") + "\n# implemented\n",
                                    encoding="utf-8")
                return Outcome(ok=True, status="COMPLETED",
                    provider_session_ref=f"session-{self.calls}",
                    text="```json\n" + json.dumps(script[kind].pop(0)) + "\n```")

        provider = ProviderFixture()
        runtime = PolicyRuntime(
            runtime_factory=lambda _route: provider,
            assignment_context=AssignmentContext(self.root, self.task_id,
                                                 self.run_id))
        facts = analyze(self.root)
        facts.test_command = command
        team = compose(
            ["product.plan", "ux.design", "ui.design", "backend.implement",
             "test.run", "quality.review"],
            [fixtures.an_agent(*spec) for spec in (
                fixtures.PLANNER, fixtures.UXER, fixtures.UIER,
                fixtures.BACKER, fixtures.TESTER, fixtures.REVIEWER)])
        outcome = pipeline.run(open_workspace(self.root), "태그 필터를 만들어줘",
                               facts=facts, team=team, adapter=runtime,
                               echo=lambda *_args: None)
        self.assertEqual("complete", outcome.verdict, outcome.rework_log)
        self.assertGreaterEqual(provider.calls, 6)
        review = outcome.handoff.latest(pipeline.CODE_REVIEW)
        self.assertEqual("INTERNAL_REVIEWER",
                         review.body["_execution"]["runtime_assignment"]["role"])
        self.assertEqual(
            review.body["_execution"]["review_target"]["before_fingerprint"],
            review.body["_execution"]["review_target"]["after_fingerprint"])
        outcome.handoff.save(self.handoff_path)
        self.telemetry_path.write_text(json.dumps({
            "run_id": self.run_id, "task_id": self.task_id,
            "claim_id": self.claim["claim_id"],
            "execution_unit_id": self.unit["id"],
            "repository_fingerprint": __import__(
                "harness.fingerprint", fromlist=["x"]).worktree_fingerprint(self.root),
            "handoff_sha256": hashlib.sha256(
                self.handoff_path.read_bytes()).hexdigest(),
            "final_result": "complete"}, sort_keys=True), encoding="utf-8")
        promoted = self.promote()
        self.assertTrue(promoted["review_run_id"])
        with mock.patch("harness.db.project_root", return_value=self.root):
            self.assertEqual(0, cli.cmd_complete(argparse.Namespace(task=self.task_id)))
        self.assertEqual(states.COMPLETED,
                         tasks.resolve_task(self.conn, self.task_id)["status"])

    def test_promoted_review_becomes_stale_before_completion(self):
        from harness import gate
        self.promote()
        self.assertIn("review", gate.evaluate(
            self.conn, self.task_id, self.root).evidence)
        (self.root / "changed_after_review.py").write_text(
            "VALUE = 2\n", encoding="utf-8")
        result = gate.evaluate(self.conn, self.task_id, self.root)
        self.assertFalse(result.ok)
        self.assertNotIn("review", result.evidence)

    def test_reviewer_mutation_or_missing_provenance_cannot_promote(self):
        self.mutate_handoff(lambda h: h["artifacts"][2]["body"]["_execution"]
                            ["review_target"].__setitem__("after_fingerprint", "changed"))
        with self.assertRaisesRegex(authority.OutcomeRejected,
                                    "REVIEW_TARGET_MUTATED_DURING_REVIEW"):
            self.promote()
        self.assertEqual(0, self.conn.execute(
            "SELECT COUNT(*) FROM runs WHERE task_id=?", (self.task_id,)).fetchone()[0])
        self._write_outcome()
        self.mutate_handoff(lambda h: h["artifacts"][2]["body"].pop("_execution"))
        with self.assertRaisesRegex(authority.OutcomeRejected,
                                    "RuntimeAssignment provenance"):
            self.promote()

    def test_same_runtime_under_different_reviewer_label_is_rejected(self):
        def same_execution(h):
            review = h["artifacts"][2]
            review["producer"] = "backend-implementer"
            review["body"]["_execution"]["runtime_assignment"] = \
                h["artifacts"][0]["body"]["_execution"]["runtime_assignment"]
        self.mutate_handoff(same_execution)
        with self.assertRaisesRegex(authority.OutcomeRejected,
                                    "same execution|reviewer role"):
            self.promote()

    def test_wrong_attempt_and_cross_provider_requirement_rejected(self):
        self.mutate_handoff(lambda h: h["artifacts"][2]["body"]["_execution"]
                            ["runtime_assignment"].__setitem__("attempt_number", 99))
        with self.assertRaisesRegex(authority.OutcomeRejected, "attempt_number"):
            self.promote()
        self._write_outcome()
        task = tasks.resolve_task(self.conn, self.task_id)
        validation = tasks.validation(task)
        validation["cross_provider_review_required"] = True
        self.conn.execute("UPDATE tasks SET validation_requirements=? WHERE id=?",
                          (json.dumps(validation), self.task_id))
        self.conn.commit()
        with self.assertRaisesRegex(authority.OutcomeRejected, "cross-provider"):
            self.promote()

    def test_duplicate_promotion_is_idempotent(self):
        first = self.promote()
        second = self.promote()
        self.assertEqual(first["promotion_id"], second["promotion_id"])
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) n FROM runs WHERE task_id=?", (self.task_id,)
        ).fetchone()["n"], 2)

    def test_stale_fingerprint_is_rejected(self):
        self._write_outcome(fingerprint_value="stale")
        with self.assertRaisesRegex(authority.OutcomeRejected, "stale"):
            self.promote()

    def test_wrong_task_and_wrong_run_are_rejected(self):
        self._write_outcome(task_id=self.task_id + 1)
        with self.assertRaisesRegex(authority.OutcomeRejected, "wrong Task"):
            self.promote()
        self._write_outcome(run_id="another-run")
        with self.assertRaisesRegex(authority.OutcomeRejected, "wrong Supervisor run"):
            self.promote()

    def test_missing_test_evidence_is_rejected(self):
        handoff = {"artifacts": [], "findings": []}
        self.handoff_path.write_text(json.dumps(handoff), encoding="utf-8")
        telemetry = json.loads(self.telemetry_path.read_text(encoding="utf-8"))
        telemetry["handoff_sha256"] = hashlib.sha256(
            self.handoff_path.read_bytes()).hexdigest()
        self.telemetry_path.write_text(json.dumps(telemetry), encoding="utf-8")
        with self.assertRaisesRegex(authority.OutcomeRejected, "TestEvidence"):
            self.promote()

    def test_handoff_tamper_and_wrong_test_command_are_rejected(self):
        self.handoff_path.write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(authority.OutcomeRejected, "integrity"):
            self.promote()
        self._write_outcome(test_command="python -m unittest one.test")
        with self.assertRaisesRegex(authority.OutcomeRejected, "test command"):
            self.promote()

    def test_needs_human_and_provider_failures_never_promote(self):
        self._write_outcome(verdict="needs_human")
        with self.assertRaisesRegex(authority.OutcomeRejected, "not complete"):
            self.promote()

        # A fresh fixture assignment with provider_failure is enough to make
        # the exact run ineligible even if telemetry says complete.
        self._write_outcome()
        assignment = durable.begin_runtime_assignment(
            self.task_id, agent_manifest_id="test-engineer", root=self.root,
            run_id=self.run_id, provider="codex")
        durable.end_runtime_assignment(
            self.unit["id"], assignment["assignment_id"], root=self.root,
            terminal_status="TIMEOUT", provider_failure=True)
        with self.assertRaisesRegex(authority.OutcomeRejected, "provider failure"):
            self.promote()

    def test_usage_limit_and_exception_status_never_promote(self):
        for status in ("USAGE_LIMIT", "INTERRUPTED"):
            with self.subTest(status=status):
                assignment = durable.begin_runtime_assignment(
                    self.task_id, agent_manifest_id="test-engineer",
                    root=self.root, run_id=self.run_id, provider="codex")
                durable.end_runtime_assignment(
                    self.unit["id"], assignment["assignment_id"], root=self.root,
                    terminal_status=status,
                    provider_failure=(status == "USAGE_LIMIT"))
                with self.assertRaises(authority.OutcomeRejected):
                    self.promote()


if __name__ == "__main__":
    unittest.main()
