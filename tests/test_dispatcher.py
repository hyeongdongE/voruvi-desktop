from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from harness import db, dispatcher, durable, execution_authority, states, tasks
from supervisor.workspace import open_workspace


class DispatcherFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="ready-dispatcher-")
        self.root = Path(self.tmp.name)
        (self.root / ".claude").mkdir()
        (self.root / ".gitignore").write_text("_workspace/\n", encoding="utf-8")
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        self.conn = db.connect(self.root)
        self.goal = tasks.create_goal(self.conn, "dispatcher")
        self.policy = execution_authority.define_policy(
            self.conn, policy_ref="project-9-automated-v1", project_id=9,
            automated_allowed=True, source="dispatcher fixture")

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def ready(self, objective="dispatch me", *, priority=3, policy=None):
        task_id = tasks.create_task(
            self.conn, self.goal, objective, ["exact evidence"],
            priority=priority,
            execution_policy=self.policy if policy is None else policy,
            policy_bound_by="test",
            policy_provenance="dispatcher fixture")
        tasks.refresh_ready(self.conn, self.goal)
        return task_id

    def test_status_write_reuses_dispatch_connection(self):
        controller = dispatcher.ReadyTaskDispatcher(self.root)
        with mock.patch.object(dispatcher.db, "connect",
                               side_effect=AssertionError("nested DB connection")):
            controller._write_status(state="IDLE", conn=self.conn)
        status = json.loads(controller.status_path.read_text(encoding="utf-8"))
        self.assertEqual("IDLE", status["state"])

    def test_checkpointed_task_correction_is_exact_and_source_bound(self):
        task_id = self.ready()
        task = tasks.resolve_task(self.conn, task_id)
        workspace = self.root / "_workspace"
        workspace.mkdir(exist_ok=True)
        handoff = workspace / "old-handoff.json"
        handoff.write_text(json.dumps({"findings": [
            {"severity": "major", "summary": "real gap"}]}))
        contract = workspace / "correction.json"
        from harness import fingerprint
        current = fingerprint.worktree_fingerprint(self.root)
        contract.write_text(json.dumps({
            "task_id": task_id, "project_id": None,
            "project_source_root": str(self.root.resolve()),
            "project_source_fingerprint": current,
            "failed_handoff_path": str(handoff),
            "correction": "Verify real gap"}))
        ref = {"task_id": task_id, "correction_path": str(contract),
               "correction_sha256": hashlib.sha256(contract.read_bytes()).hexdigest(),
               "failed_handoff_sha256": hashlib.sha256(handoff.read_bytes()).hexdigest()}
        session = {"session": {"state_version": 3},
                   "latest_checkpoint": {"summary": {"blockers": [ref]}}}
        with mock.patch("company_session.store.SessionStore.bootstrap",
                        return_value=session):
            self.assertEqual("Verify real gap", dispatcher._task_correction_context(
                self.root, task, {"company_session_id": "fixture",
                                  "company_session_version": 3},
                source_root=self.root))
            contract.write_text(contract.read_text() + " ")
            with self.assertRaisesRegex(Exception, "contract changed"):
                dispatcher._task_correction_context(
                    self.root, task, {"company_session_id": "fixture",
                                      "company_session_version": 3},
                    source_root=self.root)

    def write_outcome(self, task_id, run_id, *, verdict="complete",
                      terminal="COMPLETED", provider_failure=False):
        claim = execution_authority.active_claim_for_task(self.conn, task_id)
        unit_id = claim["execution_unit_id"]
        assignment = durable.begin_runtime_assignment(
            task_id, agent_manifest_id="backend-implementer", root=self.root,
            run_id=run_id, provider="codex", role="WORKER")
        producer = durable.end_runtime_assignment(
            unit_id, assignment["assignment_id"], root=self.root,
            terminal_status=terminal, provider_failure=provider_failure,
            provider_session_ref="producer-session")
        reviewer_start = durable.begin_runtime_assignment(
            task_id, agent_manifest_id="code-reviewer", root=self.root,
            run_id=run_id, provider="codex", role="INTERNAL_REVIEWER")
        reviewer = durable.end_runtime_assignment(
            unit_id, reviewer_start["assignment_id"], root=self.root,
            terminal_status=terminal, provider_failure=provider_failure,
            provider_session_ref="reviewer-session")
        def binding(item):
            return {key: item.get(key) for key in (
                "assignment_id", "runtime_instance_id", "task_id",
                "attempt_number", "execution_unit_id", "run_id",
                "agent_manifest_id", "provider", "role", "provider_session_ref")}
        source_fingerprint = __import__(
            "harness.fingerprint", fromlist=["x"]).worktree_fingerprint(self.root)
        runs = open_workspace(self.root).runs_dir
        handoff = runs / f"fixture-{run_id}-handoff.json"
        handoff.write_text(json.dumps({
            "artifacts": [
                {"kind": "Implementation", "producer": "backend-implementer",
                 "artifact_id": "implementation-result", "body": {
                     "_execution": {"runtime_assignment": binding(producer)}}},
                {"kind": "TestEvidence", "producer": "test-engineer",
                 "artifact_id": "test-result", "body": {
                     "command": db.DEFAULT_TEST_COMMAND, "passed": True,
                     "output": "ok", "failures": []}},
                {"kind": "CodeReview", "producer": "code-reviewer",
                 "artifact_id": "review-result", "body": {
                     "checked": ["changed files"],
                     "requirement_coverage": {"AC-1": "ok"},
                     "findings": [], "_execution": {
                         "runtime_assignment": binding(reviewer),
                         "review_target": {
                             "before_fingerprint": source_fingerprint,
                             "after_fingerprint": source_fingerprint},
                         "route": {"provider": "codex", "review_type": "internal"}}}},
            ],
            "findings": [],
        }, sort_keys=True), encoding="utf-8")
        telemetry = runs / f"fixture-{run_id}.json"
        telemetry.write_text(json.dumps({
            "run_id": run_id, "task_id": task_id,
            "claim_id": claim["claim_id"], "execution_unit_id": unit_id,
            "repository_fingerprint": __import__(
                "harness.fingerprint", fromlist=["x"]
            ).worktree_fingerprint(self.root),
            "handoff_sha256": hashlib.sha256(handoff.read_bytes()).hexdigest(),
            "final_result": verdict,
        }, sort_keys=True), encoding="utf-8")

    def successful_runner(self, root, task, run_id):
        self.write_outcome(int(task["id"]), run_id)
        return 0

    @staticmethod
    def completion(conn):
        def finish(args):
            row = tasks.resolve_task(conn, args.task)
            tasks.transition(conn, row["id"], states.COMPLETED, "gate",
                             "fixture existing gate passed")
            return 0
        return finish


class ReadyTaskDispatcherTest(DispatcherFixture):
    def test_outcome_validation_uses_fresh_committed_connection(self):
        self.ready("fresh outcome connection")
        connections, provider_connection, validation_connection = [], [], []
        original_connect = db.connect
        original_promote = execution_authority.promote_supervisor_outcome

        def connect(root=None):
            conn = original_connect(root)
            connections.append(conn)
            return conn

        def invoke(root, task, run_id):
            provider_connection.append(connections[-1])
            self.assertFalse(connections[-1].in_transaction)
            return self.successful_runner(root, task, run_id)

        def promote(conn, **kwargs):
            validation_connection.append(conn)
            return original_promote(conn, **kwargs)

        with mock.patch.object(dispatcher.db, "connect", connect), \
             mock.patch.object(dispatcher, "_invoke_supervisor", invoke), \
             mock.patch.object(execution_authority, "promote_supervisor_outcome", promote), \
             mock.patch("harness.cli.cmd_complete", self.completion(self.conn)):
            result = dispatcher.ReadyTaskDispatcher(self.root).dispatch_once()
        self.assertEqual(result.outcome, "COMPLETED")
        self.assertIsNot(provider_connection[0], validation_connection[0])

    def test_missing_mandatory_context_blocks_before_provider(self):
        from context_efficiency.execution import ExecutionContextError

        task_id = self.ready("context-required")
        worker = dispatcher.ReadyTaskDispatcher(self.root)
        with mock.patch.object(dispatcher, "_invoke_supervisor",
                               side_effect=ExecutionContextError("session stale")):
            result = worker.dispatch_once()
        self.assertEqual("BLOCKED_CONTEXT", result.outcome)
        self.assertEqual("BLOCKED", tasks.resolve_task(self.conn, task_id)["status"])
        claim = execution_authority.active_claim_for_task(self.conn, task_id)
        self.assertIsNone(claim)
        assignments = durable.list_runtime_assignments(root=self.root)
        self.assertEqual([], [a for a in assignments if a.get("task_id") == task_id])

    def test_recovery_defers_until_execution_unit_lease_is_provably_dead(self):
        task_id = self.ready("defer recovery")
        output = self.root / "short-owner.json"
        script = r'''
import json, sys
from pathlib import Path
from unittest.mock import patch
from harness import db, durable, execution_authority as authority
root, task, output = Path(sys.argv[1]), int(sys.argv[2]), Path(sys.argv[3])
conn = db.connect(root)
claim = authority.claim_task(
    conn, task, owner_id="short-owner", lease_seconds=1, project_id=9)
# This fixture models a short-lived owner with no long-lived session anchor.
# An anchored real CLI must remain deferred while its anchor is alive.
with patch.object(durable, "session_anchor", return_value=None):
    unit = authority.materialize_execution_unit(
        conn, claim["claim_id"], root=root, lease_seconds=2)
output.write_text(json.dumps({"claim": claim, "unit": unit}), encoding="utf-8")
conn.close()
'''
        subprocess.run(
            [sys.executable, "-c", script, str(self.root), str(task_id),
             str(output)], cwd=Path(__file__).parents[1], check=True)
        time.sleep(1.1)
        worker = dispatcher.ReadyTaskDispatcher(self.root)
        deferred = worker.recover_expired()
        self.assertEqual("RECOVERY_DEFERRED", deferred[0]["outcome"])
        self.assertEqual("RUNNING", tasks.resolve_task(
            self.conn, task_id)["status"])
        self.assertIsNone(execution_authority.claim(
            self.conn, deferred[0]["claim_id"])["released_at"])

        time.sleep(1.1)
        recovered = worker.recover_expired()
        self.assertEqual("READY", recovered[0]["task"]["status"])
        self.assertEqual(0, recovered[0]["task"]["attempts"])
        self.assertIsNotNone(execution_authority.claim(
            self.conn, deferred[0]["claim_id"])["released_at"])

    def test_two_dispatcher_processes_invoke_supervisor_only_once(self):
        task_id = self.ready()
        barrier = self.root / "dispatch-go"
        entered = self.root / "supervisor-entered"
        release = self.root / "supervisor-release"
        counter = self.root / "supervisor-count"
        script = r'''
import os, sys, time
from pathlib import Path
from harness import dispatcher
root, barrier, entered, release, counter = map(Path, sys.argv[1:])
def fake(root_value, task, run_id):
    fd = os.open(counter, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
    try: os.write(fd, f"{os.getpid()}\n".encode())
    finally: os.close(fd)
    entered.write_text("entered", encoding="utf-8")
    while not release.exists(): time.sleep(0.01)
    return 1
dispatcher._invoke_supervisor = fake
while not barrier.exists(): time.sleep(0.005)
result = dispatcher.ReadyTaskDispatcher(
    root, owner_id=f"race-{os.getpid()}").dispatch_once()
print(result.outcome, flush=True)
'''
        procs = [subprocess.Popen(
            [os.sys.executable, "-c", script, str(self.root), str(barrier),
             str(entered), str(release), str(counter)],
            cwd=Path(__file__).parents[1], stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True) for _ in range(2)]
        barrier.write_text("go", encoding="utf-8")
        for _ in range(500):
            if entered.exists():
                break
            __import__("time").sleep(0.01)
        self.assertTrue(entered.exists(), "neither dispatcher entered Supervisor")
        # Keep the winner inside Supervisor long enough for the loser to scan.
        __import__("time").sleep(0.2)
        release.write_text("release", encoding="utf-8")
        outcomes = []
        for proc in procs:
            out, err = proc.communicate(timeout=20)
            self.assertEqual(0, proc.returncode, err)
            outcomes.append(out.strip())
        self.assertEqual(1, len(counter.read_text(encoding="utf-8").splitlines()))
        self.assertTrue(any(value in {"IDLE", "RACE_LOST"}
                            for value in outcomes), outcomes)
        self.assertIn("RETRY_SCHEDULED", outcomes)
        self.assertEqual(1, self.conn.execute(
            "SELECT COUNT(*) n FROM execution_claims WHERE task_id=?",
            (task_id,)).fetchone()["n"])
        units = [unit for unit in durable.list_units(root=self.root)
                 if unit.get("task_id") == task_id]
        self.assertEqual(1, len(units))

    def test_deterministic_priority_then_id_and_existing_completion_gate(self):
        later = self.ready("lower priority", priority=3)
        first = self.ready("higher priority", priority=1)
        worker = dispatcher.ReadyTaskDispatcher(
            self.root, owner_id="fixture-dispatcher")
        with mock.patch.object(dispatcher, "_invoke_supervisor",
                               self.successful_runner), \
             mock.patch("harness.cli.cmd_complete", self.completion(self.conn)):
            result = worker.dispatch_once()
        self.assertEqual(first, result.task_id)
        self.assertEqual("COMPLETED", result.outcome)
        self.assertEqual("COMPLETED", tasks.resolve_task(
            self.conn, first)["status"])
        self.assertEqual("READY", tasks.resolve_task(
            self.conn, later)["status"])

    def test_legacy_blocked_and_completed_tasks_are_never_dispatched(self):
        legacy = self.ready("legacy", policy=(db.LEGACY_POLICY_REF,
                                               db.LEGACY_POLICY_VERSION))
        blocked = self.ready("blocked")
        tasks.block(self.conn, blocked, "fixture")
        complete = self.ready("complete")
        tasks.transition(self.conn, complete, states.RUNNING)
        tasks.transition(self.conn, complete, states.VERIFYING)
        tasks.transition(self.conn, complete, states.REVIEWING)
        tasks.transition(self.conn, complete, states.COMPLETED)
        with mock.patch.object(dispatcher, "_invoke_supervisor") as invoke:
            result = dispatcher.ReadyTaskDispatcher(self.root).dispatch_once()
        self.assertEqual("IDLE", result.outcome)
        invoke.assert_not_called()
        self.assertEqual("READY", tasks.resolve_task(self.conn, legacy)["status"])

    def test_explicit_legacy_start_uses_canonical_manual_claim(self):
        task_id = self.ready("design work", policy=(
            db.LEGACY_POLICY_REF, db.LEGACY_POLICY_VERSION))
        worker = dispatcher.ReadyTaskDispatcher(self.root, owner_id="design-operator")
        with mock.patch.object(dispatcher, "_invoke_supervisor",
                               self.successful_runner), \
             mock.patch("harness.cli.cmd_complete", self.completion(self.conn)):
            result = worker.dispatch_once(task_id=task_id)
        self.assertEqual("COMPLETED", result.outcome)
        self.assertEqual(task_id, result.task_id)
        self.assertEqual(1, self.conn.execute(
            "SELECT COUNT(*) FROM execution_claims WHERE task_id=?",
            (task_id,)).fetchone()[0])

    def test_approval_gated_task_is_not_dispatched_before_exact_proof(self):
        gated = execution_authority.define_policy(
            self.conn, policy_ref="project-9-approved-v1", project_id=9,
            automated_allowed=True, approval_subject="PRODUCTION_RELEASE",
            source="dispatcher gated fixture")
        task_id = self.ready("approval first", policy=gated)
        with mock.patch.object(dispatcher, "_invoke_supervisor") as invoke:
            result = dispatcher.ReadyTaskDispatcher(self.root).dispatch_once()
        self.assertEqual("RACE_LOST", result.outcome)
        invoke.assert_not_called()
        self.assertEqual("READY", tasks.resolve_task(self.conn, task_id)["status"])
        self.assertIsNone(execution_authority.active_claim_for_task(
            self.conn, task_id))

    def test_timeout_uses_existing_provider_budget_and_refunds_attempt(self):
        task_id = self.ready()

        def timeout(root, task, run_id):
            self.write_outcome(task_id, run_id, verdict="blocked",
                               terminal="TIMEOUT", provider_failure=True)
            return 1

        with mock.patch.object(dispatcher, "_invoke_supervisor", timeout):
            result = dispatcher.ReadyTaskDispatcher(self.root).dispatch_once()
        row = tasks.resolve_task(self.conn, task_id)
        self.assertEqual(durable.RETRY_SCHEDULED, result.outcome)
        self.assertEqual("READY", row["status"])
        self.assertEqual(0, row["attempts"])
        self.assertIsNotNone(execution_authority.claim(
            self.conn, result.claim_id)["released_at"])

    def test_usage_limit_uses_same_bounded_provider_retry_contract(self):
        task_id = self.ready()

        def limited(root, task, run_id):
            self.write_outcome(task_id, run_id, verdict="blocked",
                               terminal="USAGE_LIMIT", provider_failure=True)
            return 1

        with mock.patch.object(dispatcher, "_invoke_supervisor", limited):
            result = dispatcher.ReadyTaskDispatcher(self.root).dispatch_once()
        self.assertEqual(durable.RETRY_SCHEDULED, result.outcome)
        self.assertEqual(1, durable.provider_retry_count(self.conn, task_id))

    def test_needs_human_blocks_without_marking_task_failed(self):
        task_id = self.ready()

        def needs_human(root, task, run_id):
            self.write_outcome(task_id, run_id, verdict="needs_human",
                               terminal="HUMAN_REQUIRED")
            return 1

        with mock.patch.object(dispatcher, "_invoke_supervisor", needs_human):
            result = dispatcher.ReadyTaskDispatcher(self.root).dispatch_once()
        row = tasks.resolve_task(self.conn, task_id)
        self.assertEqual("BLOCKED_HUMAN_REQUIRED", result.outcome)
        self.assertEqual("BLOCKED", row["status"])
        failed = self.conn.execute(
            "SELECT COUNT(*) n FROM transitions WHERE task_id=? AND to_status='FAILED'",
            (task_id,)).fetchone()["n"]
        self.assertEqual(0, failed)

    def test_unsupported_provider_blocks_without_consuming_retry_attempts(self):
        task_id = self.ready()

        def unsupported(root, task, run_id):
            self.write_outcome(task_id, run_id, verdict="blocked",
                               terminal="UNSUPPORTED")
            return 1

        with mock.patch.object(dispatcher, "_invoke_supervisor", unsupported):
            result = dispatcher.ReadyTaskDispatcher(self.root).dispatch_once()
        row = tasks.resolve_task(self.conn, task_id)
        self.assertEqual("BLOCKED_PROVIDER_UNAVAILABLE", result.outcome)
        self.assertEqual("BLOCKED", row["status"])
        self.assertEqual(1, row["attempts"])
        failed = self.conn.execute(
            "SELECT COUNT(*) n FROM transitions WHERE task_id=? AND to_status='FAILED'",
            (task_id,)).fetchone()["n"]
        self.assertEqual(0, failed)

    def test_implementation_failure_uses_existing_attempt_budget(self):
        task_id = self.ready()

        def failed(root, task, run_id):
            self.write_outcome(task_id, run_id, verdict="rework_exhausted",
                               terminal="FAILED")
            return 1

        with mock.patch.object(dispatcher, "_invoke_supervisor", failed):
            result = dispatcher.ReadyTaskDispatcher(self.root).dispatch_once()
        self.assertEqual("RETRY_SCHEDULED", result.outcome)
        self.assertEqual("READY", tasks.resolve_task(
            self.conn, task_id)["status"])
        self.assertEqual(1, tasks.resolve_task(self.conn, task_id)["attempts"])

    def test_status_is_local_bounded_diagnostics_not_provider_content(self):
        self.ready()
        worker = dispatcher.ReadyTaskDispatcher(self.root)
        worker._write_status(state="IDLE")
        payload = json.loads(worker.status_path.read_text(encoding="utf-8"))
        self.assertEqual(1, payload["schema_version"])
        self.assertEqual(1, payload["eligible_work_count"])
        text = worker.status_path.read_text(encoding="utf-8")
        self.assertNotIn("prompt", text.lower())
        self.assertNotIn("token", text.lower())

    def test_no_permanent_browser_or_web_dependency(self):
        source = Path(dispatcher.__file__).read_text(encoding="utf-8")
        self.assertNotIn("web_control_plane", source)
        self.assertNotIn("requests.", source)
        self.assertNotIn("sqlite3.connect", source)


if __name__ == "__main__":
    unittest.main()
