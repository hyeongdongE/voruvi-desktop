from __future__ import annotations

import json
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

from company_session.store import (
    GitState, GitStateConflict, HandoffError, MissingEvidence, SessionStore,
    StaleHandoff, StaleState,
)


class SharedSessionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        (self.root / "README.md").write_text("baseline\n", encoding="utf-8")
        subprocess.run(["git", "add", "README.md"], cwd=self.root, check=True)
        subprocess.run(["git", "-c", "user.name=Test", "-c",
                        "user.email=test@example.invalid", "commit", "-qm", "base"],
                       cwd=self.root, check=True)
        self.store = SessionStore(self.root)
        self.created = self.store.create("migrate providers", provider="codex",
                                         provider_session_ref="codex-native-a")
        self.sid = self.created["session"]["company_session_id"]

    def tearDown(self): self.tmp.cleanup()

    def version(self): return self.store.bootstrap(self.sid)["session"]["state_version"]

    def summary(self):
        return {"completed": [], "current": "task", "next": ["continue"],
                "decisions": [], "changed_files": [], "tests": {"result": "pass"},
                "failures": [], "blockers": [], "company_session_state": "ACTIVE",
                "provider_state": "COMPLETED"}

    def payload(self, *, completed=None, evidence=None):
        git = GitState.inspect(self.root)
        return {"goal": "migrate providers", "completed": [], "current": "task",
                "next": ["continue"], "changed_files": list(git.changed_files),
                "git": {"head": git.head, "branch": git.branch, "dirty": git.dirty,
                        "changed_files": list(git.changed_files)},
                "tasks": {"completed": completed or [], "active": [], "blocked": []},
                "decisions": [], "findings": [], "evidence": evidence or [],
                "tests": {"last_run": "unit", "result": "pass"},
                "background_processes": [], "unresolved_questions": [],
                "required_authority": []}

    def checkpoint(self, provider="codex"):
        return self.store.checkpoint(self.sid, provider=provider, phase="E",
            summary=self.summary(), expected_version=self.version())

    def test_stale_writer_cannot_overwrite_newer_state(self):
        version = self.version()
        self.store.bind_provider(self.sid, provider="claude",
                                 provider_session_ref="claude-native-b",
                                 expected_version=version)
        with self.assertRaises(StaleState):
            self.store.add_requirement(self.sid, "must persist", authority="founder",
                                       provider="codex", expected_version=version)

    def test_concurrent_writers_produce_one_commit_and_one_stale_result(self):
        version = self.version()
        barrier = threading.Barrier(2)
        results = []
        def write(provider):
            barrier.wait()
            try:
                self.store.add_requirement(self.sid, provider, authority="founder",
                                           provider=provider, expected_version=version)
                results.append("committed")
            except StaleState:
                results.append("stale")
        threads = [threading.Thread(target=write, args=(p,))
                   for p in ("codex", "claude")]
        for thread in threads: thread.start()
        for thread in threads: thread.join()
        self.assertCountEqual(["committed", "stale"], results)

    def test_native_session_is_reference_not_company_identity(self):
        self.store.bind_provider(self.sid, provider="claude",
                                 provider_session_ref="same-looking-value",
                                 expected_version=self.version())
        boot = self.store.bootstrap(self.sid)
        self.assertEqual(self.sid, boot["session"]["company_session_id"])
        self.assertNotEqual("same-looking-value", self.sid)
        self.assertEqual({"codex", "claude"}, {p["provider"] for p in boot["providers"]})
        with self.assertRaises(ValueError):
            self.store.bind_provider(self.sid, provider="codex",
                provider_session_ref=self.sid, expected_version=self.version())

    def test_provider_switch_and_lost_native_session_resume(self):
        cp = self.checkpoint()
        handoff = self.store.create_handoff(self.sid, checkpoint_id=cp["checkpoint_id"],
            from_provider="codex", to_provider="claude", payload=self.payload(),
            expected_version=cp["state_version"])
        accepted = self.store.accept_handoff(self.sid, handoff["handoff_id"],
            provider="claude", expected_version=handoff["state_version"])
        self.assertEqual("ACCEPTED", accepted["status"])
        resumed = SessionStore(self.root).bootstrap(self.sid)
        self.assertEqual("migrate providers", resumed["session"]["goal"])
        self.assertEqual(handoff["handoff_id"], resumed["latest_handoff"]["handoff_id"])

        # The receiver can checkpoint and hand the same logical session back.
        second_cp = self.store.checkpoint(self.sid, provider="claude", phase="E",
            summary=self.summary(), expected_version=accepted["state_version"])
        back = self.store.create_handoff(self.sid,
            checkpoint_id=second_cp["checkpoint_id"], from_provider="claude",
            to_provider="codex", payload=self.payload(),
            expected_version=second_cp["state_version"])
        received = self.store.accept_handoff(self.sid, back["handoff_id"],
            provider="codex", expected_version=back["state_version"])
        self.assertEqual("ACCEPTED", received["status"])

    def test_receiver_cannot_impersonate_provider(self):
        cp = self.checkpoint()
        handoff = self.store.create_handoff(self.sid, checkpoint_id=cp["checkpoint_id"],
            from_provider="codex", to_provider="claude", payload=self.payload(),
            expected_version=cp["state_version"])
        with self.assertRaises(HandoffError):
            self.store.accept_handoff(self.sid, handoff["handoff_id"], provider="codex",
                                      expected_version=handoff["state_version"])

    def test_completed_claim_without_evidence_is_rejected(self):
        cp = self.checkpoint()
        with self.assertRaises(MissingEvidence):
            self.store.create_handoff(self.sid, checkpoint_id=cp["checkpoint_id"],
                from_provider="codex", to_provider="claude",
                payload=self.payload(completed=["task-a"]),
                expected_version=cp["state_version"])

    def test_duplicate_completion_claim_is_rejected(self):
        cp = self.checkpoint()
        with self.assertRaises(HandoffError):
            self.store.create_handoff(self.sid, checkpoint_id=cp["checkpoint_id"],
                from_provider="codex", to_provider="claude",
                payload=self.payload(completed=["task-a", "task-a"],
                                     evidence=["ev_any"]),
                expected_version=cp["state_version"])

    def test_missing_evidence_reference_is_rejected_by_receiver(self):
        cp = self.checkpoint()
        handoff = self.store.create_handoff(self.sid, checkpoint_id=cp["checkpoint_id"],
            from_provider="codex", to_provider="claude",
            payload=self.payload(completed=["task-a"], evidence=["ev_forged"]),
            expected_version=cp["state_version"])
        with self.assertRaises(MissingEvidence):
            self.store.accept_handoff(self.sid, handoff["handoff_id"], provider="claude",
                                      expected_version=handoff["state_version"])

    def test_deleted_evidence_artifact_is_rejected_by_receiver(self):
        artifact = self.root / "evidence.txt"
        artifact.write_text("observed", encoding="utf-8")
        evidence_id, _ = self.store.add_evidence(self.sid, task_id=None, run_id=None,
            provider="codex", producer="codex", artifact_path="evidence.txt",
            validator=None, status="PRODUCED", expected_version=self.version())
        artifact.unlink()
        cp = self.checkpoint()
        handoff = self.store.create_handoff(self.sid, checkpoint_id=cp["checkpoint_id"],
            from_provider="codex", to_provider="claude",
            payload=self.payload(completed=["task-a"], evidence=[evidence_id]),
            expected_version=cp["state_version"])
        with self.assertRaises(MissingEvidence):
            self.store.accept_handoff(self.sid, handoff["handoff_id"], provider="claude",
                                      expected_version=handoff["state_version"])

    def test_handoff_cannot_delete_canonical_blocker(self):
        with self.store.connect() as conn:
            conn.executescript("""
                CREATE TABLE goals(id INTEGER PRIMARY KEY, title TEXT, status TEXT,
                    created_at TEXT, updated_at TEXT);
                CREATE TABLE tasks(id INTEGER PRIMARY KEY, goal_id INTEGER,
                    objective TEXT, priority INTEGER, status TEXT, attempts INTEGER,
                    max_attempts INTEGER, acceptance_criteria TEXT,
                    validation_requirements TEXT, blocked_reason TEXT,
                    created_at TEXT, updated_at TEXT);
            """)
            conn.execute("INSERT INTO goals VALUES(1,'g','active','n','n')")
            conn.execute("INSERT INTO tasks VALUES(7,1,'blocked',1,'BLOCKED',0,3,'[]','{}','why','n','n')")
            conn.execute("UPDATE company_sessions SET goal_id=1 WHERE company_session_id=?",
                         (self.sid,))
        cp = self.checkpoint()
        handoff = self.store.create_handoff(self.sid, checkpoint_id=cp["checkpoint_id"],
            from_provider="codex", to_provider="claude", payload=self.payload(),
            expected_version=cp["state_version"])
        with self.assertRaises(HandoffError):
            self.store.accept_handoff(self.sid, handoff["handoff_id"], provider="claude",
                                      expected_version=handoff["state_version"])

    def test_git_head_conflict_is_rejected(self):
        cp = self.checkpoint()
        payload = self.payload(); payload["git"]["head"] = "0" * 40
        handoff = self.store.create_handoff(self.sid, checkpoint_id=cp["checkpoint_id"],
            from_provider="codex", to_provider="claude", payload=payload,
            expected_version=cp["state_version"])
        with self.assertRaises(GitStateConflict):
            self.store.accept_handoff(self.sid, handoff["handoff_id"], provider="claude",
                                      expected_version=handoff["state_version"])

    def test_stale_handoff_after_another_mutation_is_rejected(self):
        cp = self.checkpoint()
        handoff = self.store.create_handoff(self.sid, checkpoint_id=cp["checkpoint_id"],
            from_provider="codex", to_provider="claude", payload=self.payload(),
            expected_version=cp["state_version"])
        self.store.add_requirement(self.sid, "later state", authority="founder",
                                   provider="codex", expected_version=handoff["state_version"])
        with self.assertRaises(StaleState):
            self.store.accept_handoff(self.sid, handoff["handoff_id"], provider="claude",
                                      expected_version=handoff["state_version"])

    def test_usage_limit_is_recoverable_run_status(self):
        _, version = self.store.record_run(self.sid, provider="codex",
            status="USAGE_LIMIT", error_class="quota", expected_version=self.version())
        self.assertGreater(version, 1)
        with self.store.connect() as conn:
            row = conn.execute("SELECT status FROM company_provider_runs").fetchone()
            self.assertEqual("USAGE_LIMIT", row["status"])

    def test_historical_provider_model_remains_readable(self):
        run_id, _ = self.store.record_run(
            self.sid, provider="codex", status="COMPLETED",
            model="gpt-5.6-sol", expected_version=self.version())
        with self.store.connect() as conn:
            row = conn.execute(
                "SELECT model FROM company_provider_runs WHERE provider_run_id=?",
                (run_id,)).fetchone()
        self.assertEqual("gpt-5.6-sol", row["model"])

    def test_events_are_one_per_state_version(self):
        self.store.add_requirement(self.sid, "r", authority="founder", provider="codex",
                                   expected_version=self.version())
        with self.store.connect() as conn:
            versions = [r[0] for r in conn.execute(
                "SELECT state_version FROM company_session_events ORDER BY state_version")]
        self.assertEqual([1, 2], versions)

    def test_git_status_preserves_leading_dot_on_first_path(self):
        (self.root / ".hidden").write_text("x", encoding="utf-8")
        self.assertIn(".hidden", GitState.inspect(self.root).changed_files)

    def test_interrupted_state_write_rolls_back_version_and_event(self):
        version = self.version()
        with self.assertRaisesRegex(RuntimeError, "crash"):
            with self.store._mutation(self.sid, version) as (conn, next_version):
                conn.execute("INSERT INTO company_requirements VALUES(?,?,?,?,?,?,?)",
                    ("req_partial", self.sid, "partial", "ACTIVE", "founder",
                     "now", "now"))
                raise RuntimeError("crash")
        self.assertEqual(version, self.version())
        with self.store.connect() as conn:
            self.assertIsNone(conn.execute(
                "SELECT 1 FROM company_requirements WHERE requirement_id='req_partial'").fetchone())


if __name__ == "__main__": unittest.main()
