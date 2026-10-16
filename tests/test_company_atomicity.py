"""Canonical Company transition transaction, retry, and concurrency fixtures."""

from __future__ import annotations

import concurrent.futures
import sqlite3
import threading
import unittest

from company import contracts, db, gates, state
from company.orchestrator import GateError, Orchestrator, TransitionConflict
from tests.test_company_contracts import sample
from tests.support import TempRepo


class InjectedFailure(RuntimeError):
    pass


class FaultingOrchestrator(Orchestrator):
    def __init__(self, conn: sqlite3.Connection, fail_at: str):
        super().__init__(conn)
        self.fail_at = fail_at

    def _fault(self, point: str) -> None:
        if point == self.fail_at:
            raise InjectedFailure(point)


class CompanyAtomicityTest(unittest.TestCase):
    def setUp(self):
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        self.conn = db.connect(self.repo.root)
        self.addCleanup(self.conn.close)
        self.company = Orchestrator(self.conn)
        self.pid = self.company.create_project("atomic fixture")

    def counts(self):
        return tuple(self.conn.execute(
            f"SELECT COUNT(*) FROM {table} WHERE project_id=?", (self.pid,)
        ).fetchone()[0] for table in
            ("project_transitions", "gate_results", "authority_receipts"))

    def save(self, kind, **overrides):
        payload = sample(kind, self.pid, **overrides)
        body = {key: value for key, value in payload.items()
                if key not in ("artifact_id", "project_id", "schema_version",
                               "artifact_type", "created_at")}
        return self.company.save_artifact(self.pid, kind, **body)

    def prepare_one_time_authority(self):
        self.company.transition(self.pid, state.DISCOVERY)
        brief = self.save(contracts.OPPORTUNITY_BRIEF)
        self.company.transition(self.pid, state.VALIDATION)
        report = self.save(contracts.VALIDATION_REPORT,
                           source_artifacts=[brief["artifact_id"]])
        self.save(contracts.DECISION_RECORD, decision="iterate",
                  source_artifacts=[report["artifact_id"]])
        result = self.company.evaluate(self.pid, state.DISCOVERY)
        self.assertTrue(result.ok, result.report())

    def test_transition_links_one_gate_event_and_version(self):
        self.company.transition(self.pid, state.DISCOVERY,
                                expected_state=state.IDEA, expected_version=0,
                                request_id="stage-d-happy-0001")
        project = self.company.project(self.pid)
        event = self.company.history(self.pid)[-1]
        gate = self.conn.execute("SELECT * FROM gate_results WHERE id=?",
                                 (event["gate_result_id"],)).fetchone()
        self.assertEqual((project["state"], project["state_version"]),
                         (state.DISCOVERY, 1))
        self.assertEqual((event["from_version"], event["to_version"]), (0, 1))
        self.assertEqual((gate["project_version"], gate["ok"]), (0, 1))
        self.assertIsNone(event["authority_receipt_id"])
        self.assertEqual(self.counts(), (2, 1, 0))

    def test_project_creation_rolls_back_if_initial_event_fails(self):
        before = self.conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
        self.conn.execute(
            "CREATE TRIGGER fail_initial_event BEFORE INSERT ON project_transitions "
            "WHEN NEW.from_state IS NULL BEGIN SELECT RAISE(ABORT, 'injected'); END")
        self.conn.commit()
        with self.assertRaises(sqlite3.IntegrityError):
            self.company.create_project("must not exist")
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM projects").fetchone()[0], before)
        self.assertFalse(self.conn.in_transaction)

    def test_every_precommit_fault_rolls_back_all_canonical_tables(self):
        points = ("before_begin", "after_precondition", "after_gate_record",
                  "after_authority_receipt", "after_project_update",
                  "before_transition_event", "after_transition_event",
                  "before_commit")
        for point in points:
            with self.subTest(point=point):
                before = self.counts()
                with self.assertRaises(InjectedFailure):
                    FaultingOrchestrator(self.conn, point).transition(
                        self.pid, state.DISCOVERY)
                self.assertEqual(self.counts(), before)
                self.assertEqual((self.company.project(self.pid)["state"],
                                  self.company.project(self.pid)["state_version"]),
                                 (state.IDEA, 0))
                self.assertFalse(self.conn.in_transaction)

    def test_response_lost_after_commit_retry_is_idempotent(self):
        token = "stage-d-response-lost-0001"
        with self.assertRaises(InjectedFailure):
            FaultingOrchestrator(self.conn, "after_commit_before_return").transition(
                self.pid, state.DISCOVERY, expected_state=state.IDEA,
                expected_version=0, request_id=token)
        before = self.counts()
        self.assertEqual(self.company.transition(
            self.pid, state.DISCOVERY, expected_state=state.IDEA,
            expected_version=0, request_id=token), state.DISCOVERY)
        self.assertEqual(self.counts(), before)
        self.assertEqual(self.company.project(self.pid)["state_version"], 1)
        with self.assertRaises(TransitionConflict):
            self.company.transition(self.pid, state.DISCOVERY,
                                    request_id=token, actor="different")

    def test_stale_version_has_no_partial_gate_or_event(self):
        self.company.transition(self.pid, state.DISCOVERY)
        before = self.counts()
        with self.assertRaises(TransitionConflict):
            self.company.transition(self.pid, state.VALIDATION,
                                    expected_state=state.IDEA,
                                    expected_version=0)
        self.assertEqual(self.counts(), before)

    def test_authority_receipt_rolls_back_then_consumes_once(self):
        self.prepare_one_time_authority()
        before = self.counts()
        with self.assertRaises(InjectedFailure):
            FaultingOrchestrator(self.conn, "after_authority_receipt").transition(
                self.pid, state.DISCOVERY)
        self.assertEqual(self.counts(), before)
        self.assertEqual(self.company.project(self.pid)["state"], state.VALIDATION)
        self.company.transition(self.pid, state.DISCOVERY,
                                request_id="stage-d-authority-once-0001")
        event = self.company.history(self.pid)[-1]
        self.assertIsNotNone(event["authority_receipt_id"])
        self.assertEqual(self.counts()[2], 1)
        self.company.transition(self.pid, state.VALIDATION)
        with self.assertRaises(GateError):
            self.company.transition(self.pid, state.DISCOVERY)
        self.assertEqual(self.counts()[2], 1)

    def test_two_connections_cannot_consume_one_authority_twice(self):
        self.prepare_one_time_authority()
        ready = threading.Barrier(2)

        def attempt():
            conn = db.connect(self.repo.root)
            try:
                ready.wait(timeout=5)
                try:
                    Orchestrator(conn).transition(
                        self.pid, state.DISCOVERY,
                        expected_state=state.VALIDATION, expected_version=2)
                    return "committed"
                except TransitionConflict:
                    return "stale"
            finally:
                conn.close()

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = [future.result(timeout=10)
                        for future in (pool.submit(attempt), pool.submit(attempt))]
        self.assertEqual(sorted(outcomes), ["committed", "stale"])
        self.assertEqual(self.counts()[2], 1)
        self.assertEqual(self.company.project(self.pid)["state_version"], 3)

    def test_conflicting_and_same_transition_races_have_one_winner(self):
        self.prepare_one_time_authority()
        report = self.company.artifact(self.pid, contracts.VALIDATION_REPORT)
        self.save(contracts.PRODUCT_SPEC,
                  source_artifacts=[report["artifact_id"]])
        self.assertTrue(self.company.evaluate(
            self.pid, state.PRODUCT_READY).ok)
        for targets in ((state.DISCOVERY, state.PRODUCT_READY),
                        (state.DISCOVERY, state.DISCOVERY)):
            with self.subTest(targets=targets):
                # Both branches are valid from the same initial version.
                # Set up another Project for the same-transition race.
                pid = self.pid if targets[1] == state.PRODUCT_READY else self.company.create_project("race")
                from_state = state.VALIDATION if pid == self.pid else state.IDEA
                expected_version = 2 if pid == self.pid else 0
                ready = threading.Barrier(2)

                def attempt(target):
                    conn = db.connect(self.repo.root)
                    try:
                        ready.wait(timeout=5)
                        try:
                            Orchestrator(conn).transition(
                                pid, target, expected_state=from_state,
                                expected_version=expected_version)
                            return "committed"
                        except (TransitionConflict, GateError, ValueError) as exc:
                            return type(exc).__name__
                    finally:
                        conn.close()

                with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                    futures = [pool.submit(attempt, target) for target in targets]
                    outcomes = [future.result(timeout=10) for future in futures]
                self.assertEqual(outcomes.count("committed"), 1)
                self.assertEqual(self.company.project(pid)["state_version"],
                                 expected_version + 1)
                events = db.rows(self.conn, "project_transitions", pid)
                self.assertEqual(len(events), expected_version + 2)
                self.assertEqual(events[-1]["from_version"], expected_version)


class CompanyV3MigrationTest(unittest.TestCase):
    def test_pre_v3_project_and_history_survive_additive_migration(self):
        repo = TempRepo()
        self.addCleanup(repo.cleanup)
        path = db.db_path(repo.root)
        path.parent.mkdir(parents=True, exist_ok=True)
        legacy = sqlite3.connect(path)
        legacy.executescript("""
            CREATE TABLE projects (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL, state TEXT NOT NULL,
                created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
            CREATE TABLE project_transitions (
                id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL,
                from_state TEXT, to_state TEXT NOT NULL, actor TEXT NOT NULL,
                note TEXT, created_at TEXT NOT NULL);
            CREATE TABLE gate_results (
                id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL,
                from_state TEXT NOT NULL, to_state TEXT NOT NULL,
                ok INTEGER NOT NULL, reasons TEXT NOT NULL,
                created_at TEXT NOT NULL);
            INSERT INTO projects VALUES (7, 'legacy', 'IDEA', 'old', 'old');
            INSERT INTO project_transitions VALUES
                (11, 7, NULL, 'IDEA', 'orchestrator', 'created', 'old');
        """)
        legacy.close()
        conn = db.connect(repo.root)
        self.addCleanup(conn.close)
        self.assertEqual(conn.execute(
            "SELECT state,state_version FROM projects WHERE id=7"
        ).fetchone()[:], (state.IDEA, 0))
        self.assertIsNone(conn.execute(
            "SELECT request_id FROM project_transitions WHERE id=11"
        ).fetchone()[0])
        Orchestrator(conn).transition(7, state.DISCOVERY,
                                      expected_version=0,
                                      request_id="stage-d-migration-0001")
        self.assertEqual(conn.execute(
            "SELECT state_version FROM projects WHERE id=7"
        ).fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
