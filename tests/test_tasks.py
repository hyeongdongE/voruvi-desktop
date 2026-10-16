"""Task 연산 테스트 — 생성 규칙, 의존성, 시도 횟수, 상태 전이 감사."""

import unittest

from harness import db, states, tasks
from harness.tasks import TaskError

from tests.support import TempRepo


class TaskTestBase(unittest.TestCase):
    def setUp(self):
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        self.repo.write(".gitignore", "_workspace/\n")
        self.conn = db.connect(self.repo.root)
        self.addCleanup(self.conn.close)
        self.goal_id = tasks.create_goal(self.conn, "데모 목표")

    def make(self, objective="작업", **kw):
        kw.setdefault("acceptance_criteria", ["조건 하나"])
        return tasks.create_task(self.conn, self.goal_id, objective, **kw)


class CreateTaskTest(TaskTestBase):
    def test_defaults(self):
        task = tasks.resolve_task(self.conn, self.make())
        self.assertEqual(task["status"], states.PLANNED)
        self.assertEqual(task["attempts"], 0)
        self.assertEqual(task["max_attempts"], db.DEFAULT_MAX_ATTEMPTS)
        self.assertEqual(task["priority"], 3)
        self.assertEqual(
            tasks.test_command(task), db.DEFAULT_TEST_COMMAND
        )

    def test_all_required_fields_are_stored(self):
        task_id = self.make(
            "파서 구현",
            priority=1,
            acceptance_criteria=["A", "B"],
            max_attempts=5,
            validation={"test_command": "python -m unittest tests.test_x", "checks": ["C"]},
        )
        task = tasks.resolve_task(self.conn, task_id)
        self.assertEqual(task["objective"], "파서 구현")
        self.assertEqual(task["priority"], 1)
        self.assertEqual(task["max_attempts"], 5)
        self.assertEqual(tasks.criteria(task), ["A", "B"])
        self.assertEqual(tasks.validation(task)["checks"], ["C"])
        self.assertEqual(tasks.test_command(task), "python -m unittest tests.test_x")

    def test_rejects_empty_acceptance_criteria(self):
        """판정 기준 없는 task 는 reviewer 가 판단할 수 없다."""
        with self.assertRaises(TaskError):
            tasks.create_task(self.conn, self.goal_id, "무언가", acceptance_criteria=[])

    def test_rejects_empty_objective(self):
        with self.assertRaises(TaskError):
            self.make("   ")

    def test_rejects_zero_max_attempts(self):
        with self.assertRaises(TaskError):
            self.make(max_attempts=0)

    def test_creation_is_audited(self):
        task_id = self.make()
        rows = self.conn.execute(
            "SELECT * FROM transitions WHERE task_id = ?", (task_id,)
        ).fetchall()
        self.assertEqual(len(rows), 1)
        self.assertIsNone(rows[0]["from_status"])
        self.assertEqual(rows[0]["to_status"], states.PLANNED)


class DependencyTest(TaskTestBase):
    def test_task_without_deps_becomes_ready(self):
        task_id = self.make()
        self.assertEqual(tasks.refresh_ready(self.conn, self.goal_id), [task_id])
        self.assertEqual(
            tasks.resolve_task(self.conn, task_id)["status"], states.READY
        )

    def test_task_with_unmet_dep_stays_planned(self):
        first = self.make("선행")
        second = self.make("후행", depends_on=[first])
        promoted = tasks.refresh_ready(self.conn, self.goal_id)
        self.assertEqual(promoted, [first])
        self.assertEqual(
            tasks.resolve_task(self.conn, second)["status"], states.PLANNED
        )
        self.assertEqual(
            [t["id"] for t in tasks.unmet_dependencies(self.conn, second)], [first]
        )

    def test_dep_completion_releases_dependent(self):
        first = self.make("선행")
        second = self.make("후행", depends_on=[first])
        tasks.refresh_ready(self.conn, self.goal_id)
        self._force_complete(first)
        self.assertEqual(tasks.refresh_ready(self.conn, self.goal_id), [second])

    def test_rejects_self_dependency(self):
        task_id = self.make()
        with self.assertRaises(TaskError):
            tasks.add_dependency(self.conn, task_id, task_id)

    def test_rejects_cycle(self):
        first = self.make("A")
        second = self.make("B", depends_on=[first])
        with self.assertRaises(TaskError):
            tasks.add_dependency(self.conn, first, second)

    def test_rejects_unknown_dependency(self):
        task_id = self.make()
        with self.assertRaises(TaskError):
            tasks.add_dependency(self.conn, task_id, 9999)

    def _force_complete(self, task_id):
        for target in (states.RUNNING, states.VERIFYING, states.REVIEWING,
                       states.COMPLETED):
            tasks.transition(self.conn, task_id, target, "orchestrator")


class NextTaskTest(TaskTestBase):
    def test_picks_highest_priority(self):
        self.make("낮음", priority=5)
        high = self.make("높음", priority=1)
        self.assertEqual(tasks.next_task(self.conn, self.goal_id)["id"], high)

    def test_prefers_in_flight_over_new(self):
        """이미 시작한 작업을 두고 새 작업을 집으면 루프가 흩어진다."""
        started = self.make("진행중", priority=5)
        self.make("새 작업", priority=1)
        tasks.refresh_ready(self.conn, self.goal_id)
        tasks.start(self.conn, started)
        self.assertEqual(tasks.next_task(self.conn, self.goal_id)["id"], started)

    def test_ignores_completed_and_blocked(self):
        task_id = self.make()
        tasks.refresh_ready(self.conn, self.goal_id)
        tasks.block(self.conn, task_id, "사유")
        self.assertIsNone(tasks.next_task(self.conn, self.goal_id))

    def test_returns_none_when_nothing_to_do(self):
        self.assertIsNone(tasks.next_task(self.conn, self.goal_id))


class AttemptsTest(TaskTestBase):
    def setUp(self):
        super().setUp()
        self.task_id = self.make("재시도 대상", max_attempts=2)
        tasks.refresh_ready(self.conn, self.goal_id)

    def fail_once(self):
        tasks.start(self.conn, self.task_id)
        tasks.transition(self.conn, self.task_id, states.FAILED, "implementer")

    def test_start_increments_attempts(self):
        task = tasks.start(self.conn, self.task_id)
        self.assertEqual(task["attempts"], 1)

    def test_start_requires_ready(self):
        tasks.start(self.conn, self.task_id)
        with self.assertRaises(TaskError):
            tasks.start(self.conn, self.task_id)

    def test_retry_returns_to_ready_while_budget_remains(self):
        self.fail_once()
        task = tasks.retry(self.conn, self.task_id)
        self.assertEqual(task["status"], states.READY)
        self.assertEqual(task["attempts"], 1)

    def test_exhausted_attempts_block_instead_of_looping(self):
        """max_attempts 가 무한 반복을 끊는다."""
        self.fail_once()
        tasks.retry(self.conn, self.task_id)
        self.fail_once()  # attempts == 2 == max_attempts
        task = tasks.retry(self.conn, self.task_id)
        self.assertEqual(task["status"], states.BLOCKED)
        self.assertIn("소진", task["blocked_reason"])

    def test_retry_requires_failed_state(self):
        with self.assertRaises(TaskError):
            tasks.retry(self.conn, self.task_id)

    def test_unblock_grants_one_more_attempt(self):
        self.fail_once()
        tasks.retry(self.conn, self.task_id)
        self.fail_once()
        tasks.retry(self.conn, self.task_id)  # BLOCKED
        task = tasks.unblock(self.conn, self.task_id, "사람이 원인 확인")
        self.assertEqual(task["status"], states.READY)
        self.assertGreater(task["max_attempts"], task["attempts"])
        self.assertIsNone(task["blocked_reason"])

    def test_unblock_requires_blocked_state(self):
        with self.assertRaises(TaskError):
            tasks.unblock(self.conn, self.task_id)


class TransitionAuditTest(TaskTestBase):
    def test_illegal_transition_is_rejected_and_not_recorded(self):
        task_id = self.make()
        with self.assertRaises(states.TransitionError):
            tasks.transition(self.conn, task_id, states.COMPLETED, "implementer")
        self.assertEqual(
            tasks.resolve_task(self.conn, task_id)["status"], states.PLANNED
        )
        rows = self.conn.execute(
            "SELECT COUNT(*) AS n FROM transitions WHERE task_id = ?", (task_id,)
        ).fetchone()
        self.assertEqual(rows["n"], 1)  # 생성 기록 하나뿐

    def test_transition_records_actor_and_note(self):
        task_id = self.make()
        tasks.transition(self.conn, task_id, states.READY, "orchestrator", "의존성 충족")
        row = self.conn.execute(
            "SELECT * FROM transitions WHERE task_id = ? ORDER BY id DESC LIMIT 1",
            (task_id,),
        ).fetchone()
        self.assertEqual(row["actor"], "orchestrator")
        self.assertEqual(row["note"], "의존성 충족")


class FindingTest(TaskTestBase):
    def setUp(self):
        super().setUp()
        self.task_id = self.make()

    def test_add_and_list_open_findings(self):
        tasks.add_finding(
            self.conn, self.task_id, "security", "blocker",
            "사용자 입력을 그대로 셸에 넘긴다", "harness/cli.py:120",
        )
        open_ = tasks.open_findings(self.conn, self.task_id)
        self.assertEqual(len(open_), 1)
        self.assertEqual(open_[0]["evidence"], "harness/cli.py:120")

    def test_rejects_unknown_category(self):
        with self.assertRaises(TaskError):
            tasks.add_finding(self.conn, self.task_id, "vibes", "major", "느낌이 별로")

    def test_rejects_unknown_severity(self):
        with self.assertRaises(TaskError):
            tasks.add_finding(self.conn, self.task_id, "correctness", "urgent", "x")

    #: 앞선 판은 `resolve_findings(task_id)` 가 **통째로** 닫는 것을 못박았다.
    #: 그 함수가 사라지므로 시험도 함께 움직인다 — 지우지 않고 **새 규칙**을
    #: 같은 자리에서 못박는다.

    def _evidence_run(self):
        return self.conn.execute(
            "INSERT INTO runs(task_id, attempt, kind, result, command, summary,"
            " fingerprint, created_at) VALUES (?, 0, 'test', 'pass', 'c', 's',"
            " ?, ?)", (self.task_id, self.FP, db.now())).lastrowid

    FP = "0" * 12

    def test_resolving_one_finding_leaves_the_others_open(self):
        """**하나씩 닫는다.** 통째로 닫는 길은 없다."""
        first = tasks.add_finding(self.conn, self.task_id, "correctness", "major", "a")
        second = tasks.add_finding(self.conn, self.task_id, "test_quality", "minor", "b")
        run_id = self._evidence_run()
        tasks.resolve_finding(self.conn, self.task_id, second,
                              reason="고쳤다", evidence_run=run_id,
                              fingerprint=self.FP)
        self.assertEqual(
            [f["id"] for f in tasks.open_findings(self.conn, self.task_id)],
            [first], "하나를 닫았는데 다른 것까지 닫혔다")

    def test_there_is_no_bulk_close(self):
        """통째로 닫는 함수가 **없어야** 한다 — 있으면 그것이 우회로다."""
        self.assertFalse(hasattr(tasks, "resolve_findings"),
                         "통째로 닫는 함수가 남아 있다")

    def test_resolution_records_its_evidence(self):
        """이유만으로 닫히지 않는다 — 무엇을 근거로 닫았는지 남는다."""
        fid = tasks.add_finding(self.conn, self.task_id, "correctness", "major", "a")
        run_id = self._evidence_run()
        tasks.resolve_finding(self.conn, self.task_id, fid, reason="고쳤다",
                              evidence_run=run_id, fingerprint=self.FP)
        rows = tasks.resolutions(self.conn, self.task_id)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["finding_id"], fid)
        self.assertEqual(rows[0]["evidence_run"], run_id)
        self.assertEqual(rows[0]["fingerprint"], self.FP)
        self.assertEqual(rows[0]["reason"], "고쳤다")

    def test_a_stale_fingerprint_cannot_close_a_finding(self):
        """낡은 지문의 근거로 닫지 못한다."""
        fid = tasks.add_finding(self.conn, self.task_id, "correctness", "major", "a")
        run_id = self._evidence_run()
        with self.assertRaises(TaskError):
            tasks.resolve_finding(self.conn, self.task_id, fid, reason="닫자",
                                  evidence_run=run_id, fingerprint="ffff" * 3)

    def test_a_finding_of_another_task_cannot_be_closed(self):
        other = self.make()
        fid = tasks.add_finding(self.conn, other, "correctness", "major", "a")
        run_id = self._evidence_run()
        with self.assertRaises(TaskError):
            tasks.resolve_finding(self.conn, self.task_id, fid, reason="닫자",
                                  evidence_run=run_id, fingerprint=self.FP)

    def test_a_resolved_finding_cannot_be_resolved_twice(self):
        fid = tasks.add_finding(self.conn, self.task_id, "correctness", "major", "a")
        run_id = self._evidence_run()
        tasks.resolve_finding(self.conn, self.task_id, fid, reason="고쳤다",
                              evidence_run=run_id, fingerprint=self.FP)
        with self.assertRaises(TaskError):
            tasks.resolve_finding(self.conn, self.task_id, fid, reason="또",
                                  evidence_run=run_id, fingerprint=self.FP)

    def test_a_reason_alone_does_not_close(self):
        """근거 실행이 없으면 닫히지 않는다."""
        fid = tasks.add_finding(self.conn, self.task_id, "correctness", "major", "a")
        with self.assertRaises(TaskError):
            tasks.resolve_finding(self.conn, self.task_id, fid, reason="그냥",
                                  evidence_run=999999, fingerprint=self.FP)

    def test_completed_project_rework_can_supply_exact_finding_evidence(self):
        original = self.make(validation={"project_id": 10})
        finding = tasks.add_finding(self.conn, original, "correctness", "major", "a")
        rework = self.make(validation={"project_id": 10,
                                       "rework_finding_id": finding,
                                       "supersedes_task_id": original})
        run_id = self.conn.execute(
            "INSERT INTO runs(task_id,attempt,kind,result,command,summary,"
            "fingerprint,created_at) VALUES (?,0,'test','pass','c','s',?,?)",
            (rework, self.FP, db.now())).lastrowid
        with self.assertRaises(TaskError):
            tasks.resolve_finding(self.conn, original, finding, reason="fixed",
                                  evidence_run=run_id, fingerprint=self.FP,
                                  rework_task_id=rework)
        self.conn.execute("UPDATE tasks SET status='COMPLETED' WHERE id=?", (rework,))
        self.conn.commit()
        with self.assertRaises(TaskError):
            tasks.resolve_finding(self.conn, original, finding, reason="fixed",
                                  evidence_run=run_id, fingerprint=self.FP,
                                  rework_task_id=rework)
        review_run = self.conn.execute(
            "INSERT INTO runs(task_id,attempt,kind,result,command,summary,"
            "fingerprint,created_at) VALUES (?,0,'review','pass','c','s',?,?)",
            (rework, self.FP, db.now())).lastrowid
        self.conn.execute(
            "INSERT INTO execution_claims(claim_id,task_id,attempt_number,"
            "claimed_at,expires_at,claim_owner_id,owner_pid,owner_pid_key,"
            "execution_unit_id) VALUES (?,?,1,?,?,?,?,?,?)",
            ("claim-rework", rework, db.now(), db.now(), "test", 123,
             "test-pid", "unit-rework"))
        self.conn.execute(
            "INSERT INTO supervisor_outcome_promotions(promotion_id,task_id,"
            "claim_id,execution_unit_id,supervisor_run_id,fingerprint,"
            "test_run_id,review_run_id,promoted_at) VALUES (?,?,?,?,?,?,?,?,?)",
            ("promotion-rework", rework, "claim-rework", "unit-rework",
             "supervisor-rework", self.FP, run_id, review_run, db.now()))
        self.conn.commit()
        tasks.resolve_finding(self.conn, original, finding, reason="fixed",
                              evidence_run=run_id, fingerprint=self.FP,
                              rework_task_id=rework)
        self.assertFalse(tasks.open_findings(self.conn, original))

    def test_unrelated_rework_cannot_resolve_project_finding(self):
        original = self.make(validation={"project_id": 10})
        finding = tasks.add_finding(self.conn, original, "correctness", "major", "a")
        other = self.make(validation={"project_id": 11,
                                      "rework_finding_id": finding})
        self.conn.execute("UPDATE tasks SET status='COMPLETED' WHERE id=?", (other,))
        run_id = self.conn.execute(
            "INSERT INTO runs(task_id,attempt,kind,result,command,summary,"
            "fingerprint,created_at) VALUES (?,0,'test','pass','c','s',?,?)",
            (other, self.FP, db.now())).lastrowid
        self.conn.commit()
        with self.assertRaises(TaskError):
            tasks.resolve_finding(self.conn, original, finding, reason="fixed",
                                  evidence_run=run_id, fingerprint=self.FP,
                                  rework_task_id=other)

    def test_same_project_claim_without_exact_original_or_review_is_not_resolution(self):
        original = self.make(validation={"project_id": 10})
        finding = tasks.add_finding(self.conn, original, "correctness", "major", "a")
        candidate = self.make(validation={"project_id": 10,
                                          "rework_finding_id": finding})
        self.conn.execute("UPDATE tasks SET status='COMPLETED' WHERE id=?",
                          (candidate,))
        run_id = self.conn.execute(
            "INSERT INTO runs(task_id,attempt,kind,result,command,summary,"
            "fingerprint,created_at) VALUES (?,0,'test','pass','c','s',?,?)",
            (candidate, self.FP, db.now())).lastrowid
        self.conn.commit()
        with self.assertRaises(TaskError):
            tasks.resolve_finding(self.conn, original, finding, reason="fixed",
                                  evidence_run=run_id, fingerprint=self.FP,
                                  rework_task_id=candidate)

    def test_finding_records_attempt_number(self):
        tasks.refresh_ready(self.conn, self.goal_id)
        tasks.start(self.conn, self.task_id)
        tasks.add_finding(self.conn, self.task_id, "test_quality", "minor", "x")
        self.assertEqual(
            tasks.open_findings(self.conn, self.task_id)[0]["attempt"], 1
        )


if __name__ == "__main__":
    unittest.main()
