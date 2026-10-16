"""전체 개발 루프를 CLI 로 직접 돌려 보는 테스트.

모듈 함수를 부르는 대신 에이전트가 실제로 치게 될 명령을 그대로 실행한다.
Goal → Plan → Implement → Test → Review → Fix → Re-test → Complete 가
끊기지 않고 이어지는지, 그리고 끊겨야 할 곳에서 제대로 끊기는지 확인한다.
"""

import contextlib
import io
import json
import os
import threading
import unittest

from harness import cli, db, states, tasks

from tests.support import TempRepo

# 마커 파일이 있을 때만 통과하는 테스트 명령. 구현 전/후를 흉내 낸다.
TEST_COMMAND = (
    "python -c \"import os,sys; sys.exit(0 if os.path.exists('impl.py') else 1)\""
)
ALWAYS_PASS = "python -c \"import sys; sys.exit(0)\""

#: 임시 저장소에는 이 프로젝트의 harness/ tests/ 가 없으므로 기본 build/regression
#: 명령을 쓸 수 없다. 계획에서 명시적으로 지정한다.
VALIDATION = {
    "test_command": TEST_COMMAND,
    "build_command": ALWAYS_PASS,
    "regression_command": TEST_COMMAND,
}


class LoopTestBase(unittest.TestCase):
    def setUp(self):
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        self.repo.write(".gitignore", "_workspace/\n")
        origin = os.getcwd()
        os.chdir(self.repo.root)
        self.addCleanup(os.chdir, origin)
        self.out = io.StringIO()

    def run_cli(self, *argv: str) -> int:
        """CLI 를 실행하고 종료 코드를 돌려준다. 출력은 self.out 에 모은다."""
        with contextlib.redirect_stdout(self.out), contextlib.redirect_stderr(self.out):
            return cli.main(list(argv))

    @property
    def output(self) -> str:
        return self.out.getvalue()

    def conn(self):
        return db.connect(self.repo.root)

    def status_of(self, task_id: int) -> str:
        return tasks.resolve_task(self.conn(), task_id)["status"]

    def write_plan(self, **overrides) -> str:
        plan = {
            "tasks": [
                {
                    "ref": "t1",
                    "objective": "impl.py 를 만든다",
                    "priority": 1,
                    "acceptance_criteria": ["impl.py 가 존재한다"],
                    "max_attempts": 3,
                    "validation_requirements": dict(VALIDATION),
                    **overrides,
                }
            ]
        }
        path = self.repo.root / "_workspace" / "plan.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
        return str(path)

    def bootstrap(self, **overrides) -> int:
        """Goal 생성 + 계획 적재. 첫 task id 를 돌려준다."""
        self.assertEqual(self.run_cli("goal", "new", "데모 목표"), 0)
        self.assertEqual(self.run_cli("plan", "load", self.write_plan(**overrides)), 0)
        task = tasks.next_task(self.conn())
        self.assertIsNotNone(task)
        return task["id"]

    def implement(self):
        self.repo.write("impl.py", "VALUE = 1\n")


class HappyPathTest(LoopTestBase):
    def test_review_cli_rejects_display_name_authority_flags(self):
        from contextlib import redirect_stderr
        from io import StringIO

        for flag in ("--by", "--reviewer"):
            with self.subTest(flag=flag), redirect_stderr(StringIO()):
                with self.assertRaises(SystemExit) as raised:
                    cli.build_parser().parse_args(
                        ["review", "pass", "--summary", "founder says approved",
                         flag, "founder"])
                self.assertEqual(2, raised.exception.code)

    def test_manual_review_loop_stops_before_completed(self):
        task_id = self.bootstrap()
        self.assertEqual(self.status_of(task_id), states.READY)

        self.assertEqual(self.run_cli("task", "start", str(task_id)), 0)
        self.assertEqual(self.status_of(task_id), states.RUNNING)

        self.implement()
        self.assertEqual(self.run_cli("task", "verify", str(task_id)), 0)
        self.assertEqual(self.status_of(task_id), states.VERIFYING)

        self.assertEqual(self.run_cli("test", "run", "--task", str(task_id)), 0)
        self.assertEqual(self.status_of(task_id), states.REVIEWING)

        self.assertEqual(
            self.run_cli("review", "pass", "--task", str(task_id),
                         "--summary", "founder says approved"), 0
        )
        self.assertIsNotNone(self.conn().execute(
            "SELECT id FROM runs WHERE task_id=? AND kind='review'"
            " AND summary='founder says approved'", (task_id,)).fetchone())
        self.assertEqual(self.run_cli("complete", "--task", str(task_id)), 1)
        self.assertEqual(self.status_of(task_id), states.REVIEWING)
        self.assertIn("manual or legacy-unverified", self.output)

    def test_goal_stays_active_without_governed_review(self):
        task_id = self.bootstrap()
        self._drive_to_complete(task_id)
        goal = self.conn().execute("SELECT * FROM goals WHERE id = 1").fetchone()
        self.assertEqual(goal["status"], "active")

    def test_transitions_are_fully_audited(self):
        task_id = self.bootstrap()
        self._drive_to_complete(task_id)
        path = [
            r["to_status"]
            for r in self.conn().execute(
                "SELECT to_status FROM transitions WHERE task_id = ? ORDER BY id",
                (task_id,),
            )
        ]
        self.assertEqual(
            path,
            [states.PLANNED, states.READY, states.RUNNING,
             states.VERIFYING, states.REVIEWING],
        )

    def _drive_to_complete(self, task_id: int):
        self.run_cli("task", "start", str(task_id))
        self.implement()
        self.run_cli("task", "verify", str(task_id))
        self.run_cli("test", "run", "--task", str(task_id))
        self.run_cli("review", "pass", "--task", str(task_id), "--summary", "ok")
        self.assertEqual(self.run_cli("complete", "--task", str(task_id)), 1)


class CompletedGoalViewTest(LoopTestBase):
    """Goal 이 끝난 뒤에도 결과를 조회할 수 있어야 한다.

    조회 명령이 '활성 Goal' 만 찾으면, 마지막 task 를 완료하는 순간 board 가
    깨져서 방금 한 일을 확인할 수 없게 된다.
    """

    def setUp(self):
        super().setUp()
        task_id = self.bootstrap()
        self.run_cli("task", "start", str(task_id))
        self.implement()
        self.run_cli("task", "verify", str(task_id))
        self.run_cli("test", "run", "--task", str(task_id))
        self.run_cli("review", "pass", "--task", str(task_id), "--summary", "ok")
        # This class tests projections for an already-completed Goal.  Governed
        # completion itself is exercised by the Supervisor outcome E2E fixture.
        conn = self.conn()
        tasks.transition(conn, task_id, states.COMPLETED, "gate",
                         "completed-state projection fixture")
        conn.execute("UPDATE goals SET status='complete' WHERE id=1")
        conn.commit()
        self.out = io.StringIO()

    def test_board_still_works(self):
        self.assertEqual(self.run_cli("board"), 0)
        self.assertIn("complete", self.output)
        self.assertIn("1/1 완료", self.output)

    def test_task_list_still_works(self):
        self.assertEqual(self.run_cli("task", "list"), 0)
        self.assertIn(states.COMPLETED, self.output)

    def test_status_reports_the_finished_goal(self):
        self.assertEqual(self.run_cli("status"), 0)
        payload = json.loads(self.output)
        self.assertEqual(payload["goal"]["status"], "complete")
        self.assertIsNone(payload["next_task"])

    def test_new_tasks_still_require_an_active_goal(self):
        """조회는 열어 주되, 끝난 Goal 에 작업을 덧붙이지는 못한다."""
        self.assertEqual(
            self.run_cli("plan", "load", self.write_plan(objective="추가 작업")), 2
        )


class AbandonGoalTest(LoopTestBase):
    """포기한 Goal 이 영원히 활성으로 남으면 Stop hook 이 계속 미완료를 알린다."""

    def test_abandon_marks_goal_and_reports_pending_tasks(self):
        self.bootstrap()
        self.assertEqual(self.run_cli("goal", "abandon", "--reason", "요구사항 변경"), 0)
        goal = self.conn().execute("SELECT * FROM goals WHERE id = 1").fetchone()
        self.assertEqual(goal["status"], "abandoned")
        self.assertIn("미완료로 남은 task", self.output)

    def test_abandoned_is_distinct_from_complete(self):
        """접은 것과 끝낸 것을 같은 상태로 기록하면 완료 보고가 거짓이 된다."""
        self.bootstrap()
        self.run_cli("goal", "abandon", "--reason", "중단")
        goal = self.conn().execute("SELECT * FROM goals WHERE id = 1").fetchone()
        self.assertNotEqual(goal["status"], "complete")

    def test_abandon_requires_a_reason(self):
        self.bootstrap()
        with self.assertRaises(SystemExit):
            self.run_cli("goal", "abandon")

    def test_abandoned_tasks_are_not_offered_as_next(self):
        """접은 Goal 의 task 가 계속 '다음 할 일'로 올라오면 루프가 되살아난다."""
        self.bootstrap()
        self.run_cli("goal", "abandon", "--reason", "중단")
        self.assertIsNone(tasks.next_task(self.conn()))

    def test_completed_goal_tasks_are_not_offered_as_next(self):
        self.bootstrap()
        self.run_cli("goal", "abandon", "--reason", "중단")
        self.run_cli("goal", "new", "새 목표")
        second = self.write_plan(objective="새 작업")
        self.run_cli("plan", "load", second)
        nxt = tasks.next_task(self.conn())
        self.assertEqual(nxt["objective"], "새 작업")

    def test_tasks_remain_inspectable_after_abandon(self):
        task_id = self.bootstrap()
        self.run_cli("goal", "abandon", "--reason", "중단")
        self.out = io.StringIO()
        self.assertEqual(self.run_cli("board"), 0)
        self.assertIn("abandoned", self.output)
        self.assertIn(str(task_id), self.output)


class TestFailurePathTest(LoopTestBase):
    def test_failing_test_sends_task_to_failed(self):
        task_id = self.bootstrap()
        self.run_cli("task", "start", str(task_id))
        self.run_cli("task", "verify", str(task_id))
        # impl.py 를 만들지 않았으므로 테스트가 실패한다
        self.assertEqual(self.run_cli("test", "run", "--task", str(task_id)), 1)
        self.assertEqual(self.status_of(task_id), states.FAILED)

    def test_fix_retry_retest_reaches_reviewing_until_governed_review(self):
        """Test FAIL → Fix → Re-test 경로."""
        task_id = self.bootstrap()
        self.run_cli("task", "start", str(task_id))
        self.run_cli("task", "verify", str(task_id))
        self.run_cli("test", "run", "--task", str(task_id))

        self.assertEqual(self.run_cli("task", "retry", str(task_id)), 0)
        self.assertEqual(self.status_of(task_id), states.READY)

        self.run_cli("task", "start", str(task_id))
        self.implement()  # Fix
        self.run_cli("task", "verify", str(task_id))
        self.assertEqual(self.run_cli("test", "run", "--task", str(task_id)), 0)
        self.assertEqual(self.status_of(task_id), states.REVIEWING)

        self.run_cli("review", "pass", "--task", str(task_id), "--summary", "ok")
        self.assertEqual(self.run_cli("complete", "--task", str(task_id)), 1)
        self.assertEqual(self.status_of(task_id), states.REVIEWING)
        self.assertEqual(tasks.resolve_task(self.conn(), task_id)["attempts"], 2)


class TestCommandOwnershipTest(LoopTestBase):
    """gate-valid test 근거는 task 소유 canonical command 에서만 나온다.

    `test run --command` 가 있으면 임의 사용자 명령의 성공이 test 근거가 될 수
    있었다 (architecture audit M2). 그 인자는 제거됐다.
    """

    def test_test_run_rejects_a_command_argument(self):
        with contextlib.redirect_stdout(self.out), \
                contextlib.redirect_stderr(self.out):
            with self.assertRaises(SystemExit) as ctx:
                cli.main(["test", "run", "--task", "1",
                          "--command", ALWAYS_PASS])
        self.assertEqual(ctx.exception.code, 2)     # argparse 인자 오류
        self.assertIn("--command", self.output)

    def test_test_run_records_the_task_owned_command(self):
        task_id = self.bootstrap()
        self.run_cli("task", "start", str(task_id))
        self.implement()
        self.run_cli("task", "verify", str(task_id))
        self.assertEqual(self.run_cli("test", "run", "--task", str(task_id)), 0)
        row = self.conn().execute(
            "SELECT command FROM runs WHERE task_id = ? AND kind = 'test'"
            " ORDER BY id DESC LIMIT 1",
            (task_id,),
        ).fetchone()
        self.assertEqual(row["command"], TEST_COMMAND)


class ReviewFailurePathTest(LoopTestBase):
    def reach_reviewing(self, task_id: int):
        self.run_cli("task", "start", str(task_id))
        self.implement()
        self.run_cli("task", "verify", str(task_id))
        self.run_cli("test", "run", "--task", str(task_id))

    def test_review_fail_requires_findings(self):
        """근거 없는 반려는 implementer 에게 아무 정보도 주지 못한다."""
        task_id = self.bootstrap()
        self.reach_reviewing(task_id)
        self.assertEqual(
            self.run_cli("review", "fail", "--task", str(task_id),
                         "--summary", "별로다"), 2
        )
        self.assertEqual(self.status_of(task_id), states.REVIEWING)

    def test_review_fail_with_finding_sends_to_failed(self):
        task_id = self.bootstrap()
        self.reach_reviewing(task_id)
        self.assertEqual(
            self.run_cli(
                "review", "fail", "--task", str(task_id), "--summary", "에러 처리 누락",
                "--finding", "error_handling", "major",
                "빈 입력에서 IndexError 가 난다", "impl.py:1",
            ),
            1,
        )
        self.assertEqual(self.status_of(task_id), states.FAILED)
        findings = tasks.open_findings(self.conn(), task_id)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["evidence"], "impl.py:1")

    def test_findings_are_shown_when_task_restarts(self):
        task_id = self.bootstrap()
        self.reach_reviewing(task_id)
        self.run_cli(
            "review", "fail", "--task", str(task_id), "--summary", "x",
            "--finding", "correctness", "blocker", "경계값에서 틀린다",
        )
        self.run_cli("task", "retry", str(task_id))
        self.out = io.StringIO()
        self.run_cli("task", "start", str(task_id))
        self.assertIn("경계값에서 틀린다", self.output)

    def test_passing_review_leaves_findings_for_explicit_resolution(self):
        """**PASS 는 지적을 닫지 않는다.**

        앞선 판(`test_passing_review_resolves_open_findings`)은 그 반대를
        못박고 있었다 — PASS 뒤 미해결이 0건이어야 한다고. 그 동작이 곧
        `validate.py` 의 미해결 blocker 검사를 닿을 수 없게 만든 원인이므로,
        시험도 함께 뒤집는다. 지우지 않고 **닫는 경로를 따로 밟아** 확인한다.
        """
        task_id = self.bootstrap()
        self.reach_reviewing(task_id)
        self.run_cli(
            "review", "fail", "--task", str(task_id), "--summary", "x",
            "--finding", "correctness", "major", "틀렸다",
        )
        self.run_cli("task", "retry", str(task_id))
        self.run_cli("task", "start", str(task_id))
        self.repo.write("impl.py", "VALUE = 2\n")  # Fix
        self.run_cli("task", "verify", str(task_id))
        self.run_cli("test", "run", "--task", str(task_id))
        self.run_cli("review", "pass", "--task", str(task_id), "--summary", "수정 확인")

        conn = self.conn()
        left = tasks.open_findings(conn, task_id)
        self.assertEqual(len(left), 1, "PASS 가 지적을 닫아 버렸다")

        #: 닫으려면 **그 지적을 지목하고 근거를 대야** 한다.
        run_id = conn.execute(
            "SELECT id FROM runs WHERE task_id = ? AND kind = 'test'"
            " AND result = 'pass' ORDER BY id DESC LIMIT 1", (task_id,)
        ).fetchone()["id"]
        self.run_cli("findings", "resolve", "--task", str(task_id),
                     "--id", str(left[0]["id"]), "--reason", "고쳤다",
                     "--evidence-run", str(run_id))
        self.assertEqual(tasks.open_findings(self.conn(), task_id), [])


class GuardTest(LoopTestBase):
    """루프가 끊겨야 하는 지점들."""

    def test_cannot_test_before_verifying(self):
        task_id = self.bootstrap()
        self.assertEqual(self.run_cli("test", "run", "--task", str(task_id)), 2)
        self.assertIn("VERIFYING", self.output)

    def test_cannot_review_before_tests_pass(self):
        task_id = self.bootstrap()
        self.run_cli("task", "start", str(task_id))
        self.run_cli("task", "verify", str(task_id))
        self.assertEqual(
            self.run_cli("review", "pass", "--task", str(task_id), "--summary", "x"), 2
        )

    def test_cannot_complete_before_reviewing(self):
        task_id = self.bootstrap()
        self.assertEqual(self.run_cli("complete", "--task", str(task_id)), 2)
        self.assertEqual(self.status_of(task_id), states.READY)

    def test_code_change_after_review_blocks_completion(self):
        """리뷰 후 코드를 고치면 완료가 막힌다 — Re-test 강제."""
        task_id = self.bootstrap()
        self.run_cli("task", "start", str(task_id))
        self.implement()
        self.run_cli("task", "verify", str(task_id))
        self.run_cli("test", "run", "--task", str(task_id))
        self.run_cli("review", "pass", "--task", str(task_id), "--summary", "ok")

        self.repo.write("impl.py", "VALUE = 999\n")  # 몰래 수정
        self.out = io.StringIO()
        self.assertEqual(self.run_cli("complete", "--task", str(task_id)), 1)
        self.assertIn("BLOCKED", self.output)
        self.assertEqual(self.status_of(task_id), states.REVIEWING)

    def test_dependent_task_cannot_start_first(self):
        self.run_cli("goal", "new", "의존성 목표")
        plan = {
            "tasks": [
                {"ref": "a", "objective": "선행", "priority": 1,
                 "acceptance_criteria": ["a"],
                 "validation_requirements": dict(VALIDATION)},
                {"ref": "b", "objective": "후행", "priority": 1,
                 "depends_on": ["a"], "acceptance_criteria": ["b"],
                 "validation_requirements": dict(VALIDATION)},
            ]
        }
        path = self.repo.root / "_workspace" / "plan.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
        self.run_cli("plan", "load", str(path))

        conn = self.conn()
        first, second = [t["id"] for t in tasks.goal_tasks(conn, 1)]
        self.assertEqual(self.status_of(first), states.READY)
        self.assertEqual(self.status_of(second), states.PLANNED)
        self.assertEqual(self.run_cli("task", "start", str(second)), 2)
        self.assertEqual(tasks.next_task(conn)["id"], first)

    def test_max_attempts_blocks_instead_of_looping_forever(self):
        task_id = self.bootstrap(max_attempts=2)
        for _ in range(2):
            self.run_cli("task", "start", str(task_id))
            self.run_cli("task", "verify", str(task_id))
            self.run_cli("test", "run", "--task", str(task_id))  # 항상 실패
            self.out = io.StringIO()
            code = self.run_cli("task", "retry", str(task_id))
        self.assertEqual(code, 1)
        self.assertEqual(self.status_of(task_id), states.BLOCKED)
        self.assertIn("소진", self.output)

    def test_blocked_task_is_not_offered_as_next(self):
        task_id = self.bootstrap(max_attempts=1)
        self.run_cli("task", "start", str(task_id))
        self.run_cli("task", "verify", str(task_id))
        self.run_cli("test", "run", "--task", str(task_id))
        self.run_cli("task", "retry", str(task_id))
        self.assertEqual(self.status_of(task_id), states.BLOCKED)
        self.assertIsNone(tasks.next_task(self.conn()))

    def test_plan_load_rejects_unknown_ref(self):
        self.run_cli("goal", "new", "목표")
        plan = {"tasks": [{"objective": "x", "acceptance_criteria": ["y"],
                           "depends_on": ["없는참조"]}]}
        path = self.repo.root / "_workspace" / "bad.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(self.run_cli("plan", "load", str(path)), 2)

    def test_plan_load_rejects_missing_criteria(self):
        self.run_cli("goal", "new", "목표")
        plan = {"tasks": [{"objective": "x", "acceptance_criteria": []}]}
        path = self.repo.root / "_workspace" / "bad.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(self.run_cli("plan", "load", str(path)), 2)


class ConcurrentTransitionTest(LoopTestBase):
    """같은 task 에 두 명령이 동시에 걸려도 하나만 이긴다.

    이번 안정화 중 실제로 겪었다 — 같은 task 에 `complete` 를 두 번 동시에
    띄웠다. 감사해 보니 `tasks.transition()` 이 상태를 **읽고 · 검사하고 ·
    쓰는** 세 단계 사이에 다른 실행이 끼어들 수 있었다.

    sandbox DB 실측 (수정 전):

        complete + complete  -> 둘 다 SUCCESS, COMPLETED 전이 기록 2건
        complete + fail      -> 둘 다 SUCCESS, 최종 COMPLETED 인데
                                전이 기록에 REVIEWING->FAILED 가 남는다

    두 번째가 특히 나쁘다: **리뷰어가 FAIL 한 task 가 COMPLETED 로 끝난다.**
    "완료했다는 말"과 "실제 완료"를 갈라놓는 것이 이 함수의 존재 이유인데
    경쟁 상태에서 그 구분이 무너졌다.

    고침은 compare-and-swap 이다 — UPDATE 에 **읽은 상태**를 조건으로 건다.
    전이 규칙도 상태 표도 그대로이고, 바뀌는 것은 판정이 확정되는 시점뿐이다.
    """

    def reviewing_task(self) -> int:
        """REVIEWING 상태의 task 를 하나 만든다."""
        task_id = self.bootstrap()
        self.assertEqual(self.run_cli("task", "start", str(task_id)), 0)
        self.implement()
        self.assertEqual(self.run_cli("task", "verify", str(task_id)), 0)
        self.assertEqual(self.run_cli("test", "run", "--task", str(task_id)), 0)
        self.assertEqual(self.status_of(task_id), states.REVIEWING)
        return task_id

    def race(self, task_id: int, targets: list) -> list:
        """각자 자기 연결로 동시에 전이를 건다. 결과 문자열 목록."""
        results: list = []
        lock = threading.Lock()
        barrier = threading.Barrier(len(targets))

        def attempt(target):
            conn = db.connect(self.repo.root)
            try:
                barrier.wait()
                tasks.transition(conn, task_id, target, "actor", "race")
                outcome = "SUCCESS"
            except states.TransitionError:
                outcome = "BLOCKED"
            finally:
                conn.close()
            with lock:
                results.append(outcome)

        threads = [threading.Thread(target=attempt, args=(t,)) for t in targets]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return results

    def completed_transitions(self, task_id: int) -> int:
        return self.conn().execute(
            "SELECT COUNT(*) c FROM transitions WHERE task_id = ? AND to_status = ?",
            (task_id, states.COMPLETED),
        ).fetchone()["c"]

    def test_concurrent_completion_only_succeeds_once(self):
        task_id = self.reviewing_task()
        results = self.race(task_id, [states.COMPLETED] * 4)
        self.assertEqual(
            results.count("SUCCESS"), 1,
            f"동시 완료가 {results.count('SUCCESS')}번 성공했다: {results}",
        )
        self.assertEqual(
            self.completed_transitions(task_id), 1,
            "COMPLETED 전이 기록이 중복됐다",
        )
        self.assertEqual(self.status_of(task_id), states.COMPLETED)

    def test_conflicting_transitions_cannot_both_win(self):
        """complete 와 fail 이 동시에 걸리면 하나만 기록돼야 한다.

        둘 다 성공하면 리뷰어가 반려한 task 가 완료로 끝난다.
        """
        task_id = self.reviewing_task()
        results = self.race(
            task_id, [states.COMPLETED, states.FAILED, states.COMPLETED,
                      states.FAILED],
        )
        self.assertEqual(
            results.count("SUCCESS"), 1,
            f"상충 전이가 {results.count('SUCCESS')}번 성공했다: {results}",
        )
        rows = self.conn().execute(
            "SELECT to_status FROM transitions WHERE task_id = ? AND from_status = ?",
            (task_id, states.REVIEWING),
        ).fetchall()
        self.assertEqual(
            len(rows), 1,
            f"REVIEWING 에서 나가는 전이가 {len(rows)}건이다: "
            f"{[r['to_status'] for r in rows]}",
        )
        self.assertEqual(self.status_of(task_id), rows[0]["to_status"])

    def test_the_loser_gets_an_error_not_a_silent_noop(self):
        """진 쪽이 조용히 통과하면 호출자가 완료됐다고 착각한다.

        순차 실행에서는 `states.check` 가 먼저 잡는다 (종료 상태에서 나가는
        전이는 애초에 없다). 그것도 옳은 방어다 — 여기서 고정하는 것은
        **어느 쪽이든 오류가 나고 상태가 바뀌지 않는다** 는 것이다.
        """
        task_id = self.reviewing_task()
        first = db.connect(self.repo.root)
        second = db.connect(self.repo.root)
        self.addCleanup(first.close)
        self.addCleanup(second.close)

        tasks.transition(first, task_id, states.COMPLETED, "gate", "먼저")
        with self.assertRaises(states.TransitionError):
            tasks.transition(second, task_id, states.FAILED, "actor", "나중")
        self.assertEqual(self.status_of(task_id), states.COMPLETED)

    def test_a_stale_read_cannot_overwrite_a_newer_state(self):
        """CAS 경로를 정확히 겨냥한다.

        `states.check` 는 **읽은** 상태로 판정하므로, 읽기와 쓰기 사이에 상태가
        바뀌면 그 검사만으로는 막지 못한다. 낡은 읽기를 강제해 그 창을 만든다.

        이것이 실제 race 에서 일어나는 일이다 — 두 실행이 같은 REVIEWING 을
        읽고, 하나가 먼저 쓰고, 나머지가 그 위에 덮어쓴다.
        """
        task_id = self.reviewing_task()
        writer = db.connect(self.repo.root)
        stale = db.connect(self.repo.root)
        self.addCleanup(writer.close)
        self.addCleanup(stale.close)

        # 낡은 스냅샷을 잡아 둔다 (읽기 시점의 REVIEWING).
        snapshot = tasks.resolve_task(stale, task_id)
        self.assertEqual(snapshot["status"], states.REVIEWING)

        # 그 사이에 다른 실행이 먼저 전이시킨다.
        tasks.transition(writer, task_id, states.COMPLETED, "gate", "먼저")

        # 낡은 읽기를 그대로 쓰는 전이 — CAS 가 없으면 덮어쓴다.
        real_resolve = tasks.resolve_task
        calls = {"n": 0}

        def stale_first(conn, tid):
            calls["n"] += 1
            if calls["n"] == 1:
                return snapshot
            return real_resolve(conn, tid)

        tasks.resolve_task = stale_first
        self.addCleanup(setattr, tasks, "resolve_task", real_resolve)
        with self.assertRaises(states.TransitionError) as ctx:
            tasks.transition(stale, task_id, states.FAILED, "actor", "나중")
        tasks.resolve_task = real_resolve

        self.assertIn("상태가 그 사이에 바뀌었다", str(ctx.exception))
        self.assertEqual(
            self.status_of(task_id), states.COMPLETED,
            "낡은 읽기가 더 새로운 상태를 덮어썼다",
        )
        rows = self.conn().execute(
            "SELECT to_status FROM transitions WHERE task_id = ? AND from_status = ?",
            (task_id, states.REVIEWING),
        ).fetchall()
        self.assertEqual(
            [r["to_status"] for r in rows], [states.COMPLETED],
            "진 쪽이 전이 기록을 남겼다",
        )

    def test_sequential_transitions_still_work(self):
        """대조군 — 경쟁이 없으면 정상 전이는 그대로여야 한다."""
        task_id = self.bootstrap()
        self.assertEqual(self.run_cli("task", "start", str(task_id)), 0)
        self.assertEqual(self.status_of(task_id), states.RUNNING)
        self.implement()
        self.assertEqual(self.run_cli("task", "verify", str(task_id)), 0)
        self.assertEqual(self.status_of(task_id), states.VERIFYING)
        self.assertEqual(self.run_cli("test", "run", "--task", str(task_id)), 0)
        self.assertEqual(self.status_of(task_id), states.REVIEWING)

    def test_completion_still_requires_reviewing_state(self):
        """prerequisite 확인 — RUNNING 에서는 완료할 수 없다."""
        task_id = self.bootstrap()
        self.assertEqual(self.run_cli("task", "start", str(task_id)), 0)
        self.assertNotEqual(self.run_cli("complete", "--task", str(task_id)), 0)
        self.assertEqual(self.status_of(task_id), states.RUNNING)


if __name__ == "__main__":
    unittest.main()
