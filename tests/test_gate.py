"""완료 게이트 테스트.

이 파일이 하네스에서 가장 중요한 테스트다. 게이트가 뚫리면 원칙 1
("테스트를 통과하지 않은 작업은 완료 처리하지 않는다")이 무너진다.
"""

import unittest
from unittest.mock import patch

from harness import db, durable, fingerprint, gate, tasks

from tests.support import TempRepo


class GateTest(unittest.TestCase):
    def setUp(self):
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        self.repo.write(".gitignore", "_workspace/\n")
        self.repo.write("app.py", "def f():\n    return 1\n")
        self.conn = db.connect(self.repo.root)
        self.addCleanup(self.conn.close)
        goal_id = tasks.create_goal(self.conn, "테스트 목표")
        self.task_id = tasks.create_task(
            self.conn,
            goal_id=goal_id,
            objective="게이트 검증용 task",
            acceptance_criteria=["동작한다"],
        )
        tasks.refresh_ready(self.conn, goal_id)
        tasks.start(self.conn, self.task_id)
        self.unit = durable.acquire(self.conn, self.task_id, root=self.repo.root)

    def record(self, kind: str, result: str) -> int:
        run_id = tasks.record_run(
            self.conn, self.task_id, kind, result, self.repo.root)
        if kind == "review" and result == "pass":
            # A real pair of durable execution records backs successful review
            # fixtures.  Bare/manual PASS rows are tested separately below.
            producer = durable.begin_runtime_assignment(
                self.task_id, agent_manifest_id="producer", root=self.repo.root,
                run_id=f"supervisor-{run_id}", provider="codex", role="WORKER")
            reviewer = durable.begin_runtime_assignment(
                self.task_id, agent_manifest_id="reviewer", root=self.repo.root,
                run_id=f"supervisor-{run_id}", provider="codex",
                role="INTERNAL_REVIEWER")
            for item in (producer, reviewer):
                durable.end_runtime_assignment(
                    self.unit["id"], item["assignment_id"], root=self.repo.root,
                    terminal_status="COMPLETED",
                    provider_session_ref=f"session-{item['assignment_id']}")
            fp = fingerprint.worktree_fingerprint(self.repo.root)
            self.conn.execute(
                "INSERT INTO review_provenance VALUES "
                "(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (run_id, self.task_id, 1, "INDEPENDENT_AI_REVIEW",
                 self.unit["id"], f"supervisor-{run_id}",
                 producer["assignment_id"], reviewer["assignment_id"],
                 "producer", "reviewer", "codex", "codex",
                 f"session-{producer['assignment_id']}",
                 f"session-{reviewer['assignment_id']}",
                 fp, fp, fp, "codex-first-v1", db.now()),
            )
            self.conn.commit()
        return run_id

    def evaluate(self):
        return gate.evaluate(self.conn, self.task_id, self.repo.root)

    # ------------------------------------------------------------ 차단 케이스

    def test_blocked_with_no_runs(self):
        result = self.evaluate()
        self.assertFalse(result.ok)
        self.assertEqual(len(result.reasons), 2)

    def test_blocked_with_only_passing_test(self):
        self.record("test", "pass")
        self.assertFalse(self.evaluate().ok)

    def test_blocked_with_only_passing_review(self):
        self.record("review", "pass")
        self.assertFalse(self.evaluate().ok)

    def test_failing_test_does_not_count(self):
        self.record("test", "fail")
        self.record("review", "pass")
        self.assertFalse(self.evaluate().ok)

    def test_failing_review_does_not_count(self):
        self.record("test", "pass")
        self.record("review", "fail")
        self.assertFalse(self.evaluate().ok)

    def test_unknown_task_is_blocked(self):
        before = self.conn.total_changes
        with patch("harness.source_root.for_task") as resolve, patch.object(
                fingerprint, "worktree_fingerprint") as identify:
            result = gate.evaluate(self.conn, 9999, self.repo.root)
        resolve.assert_not_called()
        identify.assert_not_called()
        self.assertFalse(result.ok)
        self.assertEqual(result.fingerprint, "")
        self.assertEqual(result.evidence, {})
        self.assertEqual(result.reasons, ["task 9999 없음"])
        self.assertEqual(self.conn.total_changes, before)

    # -------------------------------------------------------- 지문 무효화 (핵심)

    def test_code_change_invalidates_previous_passes(self):
        """Fix 이후 Re-test 없이 Complete 로 갈 수 없다는 것이 이 하네스의 핵심 규칙이다."""
        self.record("test", "pass")
        self.record("review", "pass")
        self.assertTrue(self.evaluate().ok)

        self.repo.write("app.py", "def f():\n    return 2\n")  # Fix 발생
        result = self.evaluate()
        self.assertFalse(result.ok, "코드가 바뀌었는데도 게이트가 열렸다")
        self.assertEqual(len(result.reasons), 2)

    def test_retest_and_rereview_reopens_gate(self):
        self.record("test", "pass")
        self.record("review", "pass")
        self.repo.write("app.py", "def f():\n    return 2\n")
        self.assertFalse(self.evaluate().ok)

        self.record("test", "pass")    # Re-test
        self.record("review", "pass")  # Re-review
        self.assertTrue(self.evaluate().ok)

    def test_new_untracked_file_invalidates(self):
        """구현 파일을 새로 추가한 경우도 검증되지 않은 상태다."""
        self.record("test", "pass")
        self.record("review", "pass")
        self.repo.write("extra.py", "print('new')\n")
        self.assertFalse(self.evaluate().ok)

    def test_other_task_passes_do_not_count(self):
        """다른 task 의 통과 기록을 빌려 쓸 수 없다."""
        other = tasks.create_task(
            self.conn,
            goal_id=1,
            objective="다른 task",
            acceptance_criteria=["무관"],
        )
        tasks.record_run(self.conn, other, "test", "pass", self.repo.root)
        tasks.record_run(self.conn, other, "review", "pass", self.repo.root)
        self.assertFalse(self.evaluate().ok)

    # ------------------------------- 같은 지문의 **마지막** 실행이 근거다

    # 완료 시점 재검증이 켜진 뒤로 같은 지문에서 pass 뒤에 fail 이 실제로
    # 쌓인다. "pass 가 존재하는가" 로 조회하면 앞의 pass 가 뒤의 fail 을
    # 가려서, 마지막으로 안 사실이 실패인데도 게이트가 열린다. 아래 네
    # 테스트는 그 조회 방식(`result = 'pass'` 존재 검사)으로 되돌리면
    # 죽는다 - 게이트 정의를 되돌리는 변경을 잡는 자리다.

    def test_a_later_test_failure_is_not_shadowed_by_an_earlier_pass(self):
        """같은 지문에서 test pass -> test fail 이면 막힌다."""
        self.record("test", "pass")
        self.record("review", "pass")
        self.assertTrue(self.evaluate().ok)     # 대비: 여기까지는 열려 있었다

        failed = self.record("test", "fail")    # 코드는 그대로. 재검증만 실패
        result = self.evaluate()
        self.assertFalse(
            result.ok, "앞의 pass 가 뒤에 기록된 fail 을 가렸다")
        self.assertIn(f"run#{failed}", " ".join(result.reasons))
        self.assertNotIn("test", result.evidence)

    def test_a_later_review_failure_is_not_shadowed_by_an_earlier_pass(self):
        """review 쪽도 같다. reviewer 가 뒤집으면 완료는 막힌다."""
        self.record("test", "pass")
        self.record("review", "pass")
        self.assertTrue(self.evaluate().ok)

        failed = self.record("review", "fail")
        result = self.evaluate()
        self.assertFalse(result.ok)
        self.assertIn(f"run#{failed}", " ".join(result.reasons))
        self.assertNotIn("review", result.evidence)

    def test_a_pass_after_a_failure_reopens_the_gate(self):
        """반대 방향은 막지 않는다. fail 뒤 pass 는 재검증 성공이다."""
        self.record("test", "pass")
        self.record("review", "pass")
        self.record("test", "fail")
        self.assertFalse(self.evaluate().ok)

        passed = self.record("test", "pass")    # 같은 지문에서 다시 통과
        result = self.evaluate()
        self.assertTrue(result.ok, result.reasons)
        self.assertEqual(result.evidence["test"], passed)

    def test_the_evidence_is_the_last_run_not_the_first(self):
        """근거로 적히는 run 도 마지막 것이다. 처음 pass 가 아니다."""
        first = self.record("test", "pass")
        self.record("review", "pass")
        latest = self.record("test", "pass")
        self.assertNotEqual(first, latest)

        result = self.evaluate()
        self.assertTrue(result.ok, result.reasons)
        self.assertEqual(result.evidence["test"], latest)

    # ------------------------------------------------------------ 통과 케이스

    def test_passes_with_current_test_and_review(self):
        self.record("test", "pass")
        self.record("review", "pass")
        result = self.evaluate()
        self.assertTrue(result.ok)
        self.assertEqual(set(result.evidence), {"test", "review"})

    def test_manual_and_legacy_pass_are_audit_only(self):
        self.record("test", "pass")
        manual = tasks.record_run(
            self.conn, self.task_id, "review", "pass", self.repo.root,
            summary="founder says pass")
        result = self.evaluate()
        self.assertFalse(result.ok)
        self.assertIn("manual or legacy-unverified", " ".join(result.reasons))
        self.assertIsNotNone(self.conn.execute(
            "SELECT id FROM runs WHERE id=?", (manual,)).fetchone())

    def test_unverified_manual_pass_cannot_shadow_governed_review(self):
        self.record("test", "pass")
        self.record("review", "pass")
        self.assertTrue(self.evaluate().ok)
        tasks.record_run(self.conn, self.task_id, "review", "pass", self.repo.root,
                         summary="different reviewer display label")
        self.assertFalse(self.evaluate().ok)

    def test_review_a_is_stale_after_source_b_until_independent_rereview(self):
        self.record("test", "pass")
        self.record("review", "pass")
        self.assertTrue(self.evaluate().ok)
        self.repo.write("app.py", "def f():\n    return 2\n")
        self.assertFalse(self.evaluate().ok)
        self.record("test", "pass")
        self.assertFalse(self.evaluate().ok)
        self.record("review", "pass")
        self.assertTrue(self.evaluate().ok)

    def test_same_execution_or_missing_runtime_provenance_is_rejected(self):
        self.record("test", "pass")
        review = self.record("review", "pass")
        self.assertTrue(self.evaluate().ok)
        row = self.conn.execute("SELECT producer_assignment_id FROM review_provenance"
                                " WHERE review_run_id=?", (review,)).fetchone()
        self.conn.execute("UPDATE review_provenance SET reviewer_assignment_id=?"
                          " WHERE review_run_id=?", (row[0], review))
        self.conn.commit()
        self.assertFalse(self.evaluate().ok)
        self.conn.execute("UPDATE review_provenance SET reviewer_assignment_id='ra_missing'"
                          " WHERE review_run_id=?", (review,))
        self.conn.commit()
        self.assertFalse(self.evaluate().ok)

    def test_wrong_task_attempt_and_cross_provider_policy_are_rejected(self):
        self.record("test", "pass")
        review = self.record("review", "pass")
        self.assertTrue(self.evaluate().ok)
        other_task = tasks.create_task(
            self.conn, 1, "other Task", ["separate acceptance"])
        self.conn.execute("UPDATE review_provenance SET task_id=?"
                          " WHERE review_run_id=?", (other_task, review))
        self.conn.commit()
        self.assertFalse(self.evaluate().ok)
        self.conn.execute("UPDATE review_provenance SET task_id=?,attempt_number=99"
                          " WHERE review_run_id=?", (self.task_id, review))
        self.conn.commit()
        self.assertFalse(self.evaluate().ok)
        self.conn.execute("UPDATE review_provenance SET attempt_number=1"
                          " WHERE review_run_id=?", (review,))
        task = tasks.resolve_task(self.conn, self.task_id)
        validation = tasks.validation(task)
        validation["cross_provider_review_required"] = True
        import json
        self.conn.execute("UPDATE tasks SET validation_requirements=? WHERE id=?",
                          (json.dumps(validation), self.task_id))
        self.conn.commit()
        self.assertFalse(self.evaluate().ok)

    def test_report_mentions_blocking_reason(self):
        report = self.evaluate().report()
        self.assertIn("BLOCKED", report)
        self.assertIn("test", report)

    def test_fingerprint_ignores_workspace_db(self):
        """게이트 판정 자체가 DB 쓰기 때문에 흔들리면 안 된다."""
        before = fingerprint.worktree_fingerprint(self.repo.root)
        self.record("test", "pass")
        self.assertEqual(before, fingerprint.worktree_fingerprint(self.repo.root))


if __name__ == "__main__":
    unittest.main()
