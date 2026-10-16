from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from harness import db, durable, recovery, tasks
from registry.models import AgentManifest
from supervisor.adapters.base import Outcome
from supervisor.runtime_assignment import AssignmentContext, ObservedRuntime
from supervisor.providers import PolicyRuntime
from supervisor.provider_policy import Risk
from supervisor.cli import route
from tests.support import TempRepo
from tests.test_web_read_model import Fixture
from web_control_plane.organization import OrganizationBuilder
from web_control_plane.server import InvalidationMonitor


def agent(agent_id="backend-implementer"):
    return AgentManifest(
        agent_id=agent_id, name=agent_id, description="fixture", version="1",
        capabilities=["backend.implement"], permissions=[])


class RuntimeAssignmentFixture(unittest.TestCase):
    def setUp(self):
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        self.root = self.repo.root
        self.conn = db.connect(self.root)
        self.addCleanup(self.conn.close)
        self.goal_id = tasks.create_goal(self.conn, "runtime assignment")
        self.task_id = tasks.create_task(
            self.conn, self.goal_id, "execute", ["done"])
        tasks.refresh_ready(self.conn, self.goal_id)
        tasks.start(self.conn, self.task_id)
        self.unit = durable.acquire(self.conn, self.task_id, root=self.root)

    def begin(self, **kwargs):
        values = {"agent_manifest_id": "backend-implementer", "root": self.root,
                  "run_id": "run-1", "provider": "codex", "role": "WORKER"}
        values.update(kwargs)
        return durable.begin_runtime_assignment(self.task_id, **values)


class IdentityAndLifecycleTests(RuntimeAssignmentFixture):
    def test_i01_i02_explicit_manifest_and_unique_runtime_identity(self):
        one, two = self.begin(), self.begin()
        self.assertEqual("backend-implementer", one["agent_manifest_id"])
        self.assertNotEqual(one["runtime_instance_id"], two["runtime_instance_id"])
        self.assertNotEqual(one["assignment_id"], two["assignment_id"])
        self.assertNotEqual(one["assignment_id"], one["runtime_instance_id"])

    def test_i03_same_manifest_concurrency_is_not_collapsed(self):
        one, two = self.begin(), self.begin()
        active = [item for item in durable.list_runtime_assignments(root=self.root)
                  if item["lifecycle"] == durable.RUNTIME_ACTIVE]
        self.assertEqual(2, len(active))
        self.assertEqual({one["runtime_instance_id"], two["runtime_instance_id"]},
                         {item["runtime_instance_id"] for item in active})

    def test_i04_provider_is_provenance_not_identity(self):
        one = self.begin(provider="codex")
        two = self.begin(provider="claude")
        self.assertEqual(one["agent_manifest_id"], two["agent_manifest_id"])
        self.assertNotEqual(one["provider"], two["provider"])

    def test_a02_selection_without_begin_is_not_active(self):
        self.assertEqual([], durable.list_runtime_assignments(root=self.root))

    def test_a03_a04_explicit_manifest_and_task_binding(self):
        item = self.begin()
        self.assertEqual(self.task_id, item["task_id"])
        self.assertEqual(self.unit["id"], item["execution_unit_id"])
        self.assertEqual(1, item["attempt_number"])

    def test_a09_success_ends_and_duplicate_close_is_idempotent(self):
        item = self.begin()
        ended = durable.end_runtime_assignment(
            self.unit["id"], item["assignment_id"], root=self.root,
            terminal_status="COMPLETED")
        again = durable.end_runtime_assignment(
            self.unit["id"], item["assignment_id"], root=self.root,
            terminal_status="COMPLETED")
        self.assertEqual(durable.RUNTIME_ENDED, ended["lifecycle"])
        self.assertEqual(ended, again)

    def test_a10_provider_failure_does_not_change_task_state(self):
        item = self.begin()
        durable.end_runtime_assignment(
            self.unit["id"], item["assignment_id"], root=self.root,
            terminal_status="TIMEOUT", provider_failure=True)
        self.assertEqual("RUNNING", tasks.resolve_task(self.conn, self.task_id)["status"])

    def test_unknown_task_or_missing_execution_unit_is_refused(self):
        with self.assertRaises(durable.DurableError):
            durable.begin_runtime_assignment(
                999, agent_manifest_id="backend-implementer", root=self.root)


class FakeRuntime:
    name = "codex"
    def __init__(self, outcome=None, error=None):
        self.outcome = outcome or Outcome(ok=True, status="COMPLETED")
        self.error = error
    def available(self): return True
    def unavailable_reason(self): return ""
    def run(self, **kwargs):
        if self.error:
            raise self.error
        return self.outcome


class FakeIsolatedRuntime(FakeRuntime):
    isolated_start_ack = True

    def __init__(self, *, acknowledge=True, task_unit="", task_id=0,
                 workspace_id="wrk_fixture"):
        super().__init__()
        self.acknowledge = acknowledge
        self.task_unit = task_unit
        self.task_id = task_id
        self.workspace_id = workspace_id
        self.before_ack = None

    def run(self, **kwargs):
        if self.before_ack is not None:
            self.before_ack()
        if self.acknowledge:
            kwargs["on_started"]({"launch_id": "ln_fixture",
                "task_id": self.task_id, "source_fingerprint": "a" * 64,
                "execution_unit_id": self.task_unit,
                "workspace_id": self.workspace_id, "provider": "codex",
                "worker_uid": os.geteuid(), "pid": os.getpid(),
                "process_start_key": recovery.process_identity(os.getpid())})
        return Outcome(ok=self.acknowledge,
                       status="COMPLETED" if self.acknowledge else "NOT_RUN")


class SupervisorBoundaryTests(RuntimeAssignmentFixture):
    def test_governed_reviewer_binds_runtime_and_unchanged_target(self):
        self.repo.write(".gitignore", "_workspace/\n")
        (self.root / "review_target.py").write_text("VALUE = 1\n", encoding="utf-8")

        class ReadOnlyReviewer:
            name = "codex"
            def available(self): return True
            def unavailable_reason(self): return ""
            def run(self, **kwargs):
                self.seen_permissions = kwargs["agent"].permissions
                return Outcome(ok=True, status="COMPLETED",
                    provider_session_ref="reviewer-session",
                    text='{"checked":["target"],"findings":[],"requirement_coverage":{"AC-1":"ok"}}')

        provider = ReadOnlyReviewer()
        reviewer = AgentManifest(
            agent_id="quality-reviewer", name="quality-reviewer",
            description="fixture", version="1", capabilities=["quality.review"],
            permissions=["Read", "Edit"])
        runtime = PolicyRuntime(
            runtime_factory=lambda selected: provider,
            assignment_context=AssignmentContext(self.root, self.task_id,
                                                 "review-run"))
        outcome = runtime.run(agent=reviewer, repo=self.root,
                              prompt="review target", timeout=1)
        self.assertTrue(outcome.ok, outcome.error)
        self.assertEqual(["Read"], provider.seen_permissions)
        self.assertEqual(outcome.raw["review_target"]["before_fingerprint"],
                         outcome.raw["review_target"]["after_fingerprint"])
        self.assertEqual("reviewer-session",
                         outcome.raw["runtime_assignment"]["provider_session_ref"])
        self.assertEqual("INTERNAL_REVIEWER",
                         outcome.raw["runtime_assignment"]["role"])

    def test_governed_reviewer_mutation_is_not_completion_eligible(self):
        self.repo.write(".gitignore", "_workspace/\n")
        target = self.root / "review_target.py"
        target.write_text("VALUE = 1\n", encoding="utf-8")

        class MutatingReviewer:
            name = "codex"
            def available(self): return True
            def unavailable_reason(self): return ""
            def run(self, **kwargs):
                target.write_text("VALUE = 2\n", encoding="utf-8")
                return Outcome(ok=True, status="COMPLETED",
                    provider_session_ref="reviewer-session",
                    text='{"checked":["target"],"findings":[],"requirement_coverage":{"AC-1":"ok"}}')

        reviewer = AgentManifest(
            agent_id="quality-reviewer", name="quality-reviewer",
            description="fixture", version="1", capabilities=["quality.review"],
            permissions=["Read", "Edit"])
        runtime = PolicyRuntime(
            risk=Risk.NORMAL, runtime_factory=lambda selected: MutatingReviewer(),
            assignment_context=AssignmentContext(self.root, self.task_id,
                                                 "review-run"))
        outcome = runtime.run(agent=reviewer, repo=self.root,
                              prompt="review target", timeout=1)
        self.assertFalse(outcome.ok)
        self.assertEqual("REVIEW_TARGET_MUTATED_DURING_REVIEW", outcome.status)
        self.assertNotEqual(outcome.raw["review_target"]["before_fingerprint"],
                            outcome.raw["review_target"]["after_fingerprint"])
        assignments = durable.list_runtime_assignments(root=self.root)
        self.assertEqual("INTERNAL_REVIEWER", assignments[0]["role"])

    def test_isolated_assignment_starts_only_after_launcher_ack(self):
        provider = FakeIsolatedRuntime(task_unit=self.unit["id"], task_id=self.task_id)
        provider.before_ack = lambda: self.assertEqual(
            durable.list_runtime_assignments(root=self.root), [])
        runtime = ObservedRuntime(
            provider,
            AssignmentContext(self.root, self.task_id, "run-isolated",
                              "wrk_fixture", "a" * 64), provider="codex")
        runtime.run(agent=agent(), repo=self.root, prompt="x", timeout=1)
        records = durable.list_runtime_assignments(root=self.root)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["runtime_pid"], os.getpid())
        self.assertEqual(records[0]["workspace_id"], "wrk_fixture")
        self.assertEqual(records[0]["source_fingerprint"], "a" * 64)
        self.assertEqual(records[0]["lifecycle"], durable.RUNTIME_ENDED)

    def test_isolated_launch_without_ack_cannot_create_assignment(self):
        runtime = ObservedRuntime(
            FakeIsolatedRuntime(acknowledge=False, task_unit=self.unit["id"],
                                task_id=self.task_id),
            AssignmentContext(self.root, self.task_id, "run-no-ack",
                              "wrk_fixture", "a" * 64), provider="codex")
        outcome = runtime.run(agent=agent(), repo=self.root, prompt="x", timeout=1)
        self.assertEqual(outcome.status, "NOT_RUN")
        self.assertEqual(durable.list_runtime_assignments(root=self.root), [])

    def test_isolated_ack_cannot_claim_wrong_workspace(self):
        runtime = ObservedRuntime(
            FakeIsolatedRuntime(task_unit=self.unit["id"], task_id=self.task_id,
                                workspace_id="wrong"),
            AssignmentContext(self.root, self.task_id, "run-wrong",
                              "wrk_fixture", "a" * 64), provider="codex")
        with self.assertRaisesRegex(RuntimeError, "binding mismatch"):
            runtime.run(agent=agent(), repo=self.root, prompt="x", timeout=1)
        self.assertEqual(durable.list_runtime_assignments(root=self.root), [])

    def test_explicit_task_id_is_parsed_as_context_not_goal(self):
        self.assertEqual(["run", "--task-id", "7", "do work"],
                         route(["--task-id", "7", "do work"]))

    def test_a01_actual_provider_call_is_bracketed_by_start_and_end(self):
        runtime = ObservedRuntime(
            FakeRuntime(), AssignmentContext(self.root, self.task_id, "run-7"))
        runtime.run(agent=agent(), repo=self.root, prompt="x", timeout=1)
        records = durable.list_runtime_assignments(root=self.root)
        self.assertEqual(1, len(records))
        self.assertEqual("run-7", records[0]["run_id"])
        self.assertEqual(durable.RUNTIME_ENDED, records[0]["lifecycle"])

    def test_a10_only_unambiguous_provider_status_is_provider_failure(self):
        for status, expected in (("TIMEOUT", True), ("USAGE_LIMIT", True),
                                 ("INVALID_OUTPUT", False), ("FAILED", False),
                                 ("NOT_RUN", False)):
            with self.subTest(status=status):
                runtime = ObservedRuntime(
                    FakeRuntime(outcome=Outcome(ok=False, status=status)),
                    AssignmentContext(self.root, self.task_id, f"run-{status}"))
                runtime.run(agent=agent(), repo=self.root, prompt="x", timeout=1)
                record = next(
                    item for item in durable.list_runtime_assignments(root=self.root)
                    if item.get("run_id") == f"run-{status}")
                self.assertEqual(expected, record["provider_failure"])

    def test_r02_exception_is_terminal_interrupted(self):
        runtime = ObservedRuntime(
            FakeRuntime(error=RuntimeError("boom")),
            AssignmentContext(self.root, self.task_id, "run-8"))
        with self.assertRaises(RuntimeError):
            runtime.run(agent=agent(), repo=self.root, prompt="x", timeout=1)
        record = durable.list_runtime_assignments(root=self.root)[0]
        self.assertEqual((durable.RUNTIME_ENDED, "INTERRUPTED"),
                         (record["lifecycle"], record["terminal_status"]))

    def test_policy_runtime_observes_the_concrete_provider_boundary(self):
        runtime = PolicyRuntime(
            runtime_factory=lambda route: FakeRuntime(),
            assignment_context=AssignmentContext(self.root, self.task_id, "run-policy"))
        runtime.run(agent=agent(), repo=self.root, prompt="x", timeout=1)
        record = durable.list_runtime_assignments(root=self.root)[0]
        self.assertEqual("run-policy", record["run_id"])
        self.assertEqual("codex", record["provider"])
        self.assertEqual(durable.RUNTIME_ENDED, record["lifecycle"])


class WebProjectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.fixture = Fixture(Path(self.temp.name))
        self.conn = db.connect(self.fixture.root)
        self.addCleanup(self.conn.close)
        self.task_id = tasks.create_task(self.conn, 1, "runtime", ["visible"])
        tasks.refresh_ready(self.conn, 1)
        tasks.start(self.conn, self.task_id)
        self.unit = durable.acquire(self.conn, self.task_id, root=self.fixture.root)

    def test_w01_no_actual_assignment_remains_zero(self):
        self.assertEqual(0, self.fixture.builder().build()["agents"]["active_assignments"]["total"])

    def test_w02_w03_w04_explicit_live_assignment_projects_exact_truth(self):
        record = durable.begin_runtime_assignment(
            self.task_id, agent_manifest_id="backend-implementer",
            root=self.fixture.root, run_id="run-web", provider="codex", role="WORKER")
        snapshot = self.fixture.builder().build()
        item = snapshot["agents"]["active_assignments"]["items"][0]
        self.assertEqual(record["runtime_instance_id"], item["runtime_instance_id"])
        self.assertEqual(self.task_id, item["task_id"])
        self.assertEqual(1, item["attempt_number"])
        self.assertEqual({"provider": "codex"}, item["provider_provenance"])
        self.assertEqual("RUNNING", next(t for t in snapshot["tasks"]["items"]
                                         if t["task_id"] == self.task_id)["state"])

    def test_w05_end_removes_assignment_and_watermark_changes(self):
        before = self.fixture.builder().watermark_observation()["watermark"]
        record = durable.begin_runtime_assignment(
            self.task_id, agent_manifest_id="backend-implementer",
            root=self.fixture.root)
        during = self.fixture.builder().watermark_observation()["watermark"]
        self.assertNotEqual(before["harness"], during["harness"])
        durable.end_runtime_assignment(
            self.unit["id"], record["assignment_id"], root=self.fixture.root,
            terminal_status="COMPLETED")
        after = self.fixture.builder().build()
        self.assertEqual(0, after["agents"]["active_assignments"]["total"])

    def test_s01_to_s05_start_and_end_each_invalidate_harness_projection(self):
        builder = self.fixture.builder()
        monitor = InvalidationMonitor(builder)
        monitor._observation = builder.watermark_observation()
        record = durable.begin_runtime_assignment(
            self.task_id, agent_manifest_id="backend-implementer",
            root=self.fixture.root)
        started = monitor.observe_once()
        self.assertEqual(["harness"], started["changed_sources"])
        self.assertEqual(1, builder.build()["agents"]["active_assignments"]["total"])
        durable.end_runtime_assignment(
            self.unit["id"], record["assignment_id"], root=self.fixture.root,
            terminal_status="COMPLETED")
        ended = monitor.observe_once()
        self.assertEqual(["harness"], ended["changed_sources"])
        self.assertEqual(0, builder.build()["agents"]["active_assignments"]["total"])

    def test_tampered_task_join_fails_closed_without_fake_assignment(self):
        record = durable.begin_runtime_assignment(
            self.task_id, agent_manifest_id="backend-implementer",
            root=self.fixture.root)
        path = durable.runtime_assignment_path(record["assignment_id"], self.fixture.root)
        raw = json.loads(path.read_text(encoding="utf-8"))
        raw["task_id"] = 999
        path.write_text(json.dumps(raw), encoding="utf-8")
        snapshot = self.fixture.builder().build()
        self.assertTrue(snapshot["meta"]["partial"])
        self.assertEqual(0, snapshot["agents"]["active_assignments"]["total"])

    def test_w06_unknown_manifest_remains_unassigned_runtime(self):
        durable.begin_runtime_assignment(
            self.task_id, agent_manifest_id="unknown-agent",
            root=self.fixture.root)
        organization = OrganizationBuilder(
            self.fixture.builder(),
            manifest_directory=Path(__file__).parents[1] / "registry" / "seed").build()
        self.assertEqual(0, organization["counts"]["active_assignment_count"])
        self.assertEqual(1, organization["counts"]["unassigned_runtime_count"])

    def test_s06_unchanged_truth_has_stable_watermark(self):
        builder = self.fixture.builder()
        self.assertEqual(builder.watermark_observation()["watermark"],
                         builder.watermark_observation()["watermark"])

    def test_r03_r05_dead_runtime_is_not_a_permanent_active_employee(self):
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        try:
            durable.begin_runtime_assignment(
                self.task_id, agent_manifest_id="backend-implementer",
                root=self.fixture.root, pid=proc.pid)
            self.assertEqual(1, self.fixture.builder().build()["agents"]["active_assignments"]["total"])
            proc.kill(); proc.wait(timeout=5)
            self.assertEqual(0, self.fixture.builder().build()["agents"]["active_assignments"]["total"])
        finally:
            if proc.poll() is None:
                proc.kill(); proc.wait(timeout=5)

    def test_w08_snapshot_schema_remains_v1(self):
        self.assertEqual(1, self.fixture.builder().build()["schema_version"])

    def test_security_payload_has_no_process_or_path_details(self):
        durable.begin_runtime_assignment(
            self.task_id, agent_manifest_id="backend-implementer",
            root=self.fixture.root)
        body = json.dumps(self.fixture.builder().build())
        self.assertNotIn("runtime_pid", body)
        self.assertNotIn(str(self.fixture.root), body)


if __name__ == "__main__":
    unittest.main()
