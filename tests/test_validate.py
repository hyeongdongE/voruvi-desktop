"""완료 검증 테스트 — "완료했다는 말"과 "실제 완료"의 분리.

네 항목(acceptance / build / tests / regression) 중 하나라도 실패하면
COMPLETED 가 되지 않아야 한다.
"""

import contextlib
import io
import json
import os
import unittest
from unittest.mock import patch

from harness import cli, db, durable, fingerprint, states, tasks, validate

from tests.support import TempRepo

PASS = "python -c \"import sys; sys.exit(0)\""
FAIL = "python -c \"import sys; sys.exit(1)\""


class ValidateTestBase(unittest.TestCase):
    def setUp(self):
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        self.repo.write(".gitignore", "_workspace/\n")
        self.repo.write("app.py", "VALUE = 1\n")
        self.conn = db.connect(self.repo.root)
        self.addCleanup(self.conn.close)
        self.goal_id = tasks.create_goal(self.conn, "목표")
        self.task_id = tasks.create_task(
            self.conn,
            self.goal_id,
            "작업",
            acceptance_criteria=["동작한다", "실패를 처리한다"],
            validation={"test_command": PASS, "build_command": PASS,
                        "regression_command": PASS},
        )
        tasks.refresh_ready(self.conn, self.goal_id)
        tasks.start(self.conn, self.task_id)
        self.unit = durable.acquire(self.conn, self.task_id, root=self.repo.root)

    def record(self, kind: str, result: str):
        run_id = tasks.record_run(self.conn, self.task_id, kind, result, self.repo.root)
        if kind == "review" and result == "pass":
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

    def all_pass(self):
        """실제 CLI 가 기록하는 kind 이름을 그대로 쓴다.

        여기서 'tests' 라고 쓰면 단위 테스트는 통과하는데 실제 흐름은 막히는,
        가장 나쁜 종류의 어긋남이 생긴다 (실제로 한 번 생겼다).
        """
        self.record("review", "pass")
        for name in ("build", "tests", "regression"):
            self.record(validate.CHECK_KIND[name], "pass")

    def report(self):
        return validate.evaluate(self.conn, self.task_id, self.repo.root)

    def failed_names(self):
        return {c.name for c in self.report().failures}


class EvaluateTest(ValidateTestBase):
    def test_reports_exactly_four_checks(self):
        self.assertEqual([c.name for c in self.report().checks], list(validate.CHECKS))

    def test_nothing_recorded_means_everything_fails(self):
        self.assertEqual(self.failed_names(), set(validate.CHECKS))

    def test_all_four_passing_opens_the_gate(self):
        self.all_pass()
        self.assertTrue(self.report().ok)

    def test_each_missing_check_blocks_on_its_own(self):
        """하나씩 빼면서 그 항목 때문에 막히는지 확인한다."""
        for omitted in ("acceptance", "build", "tests", "regression"):
            with self.subTest(omitted=omitted):
                self.setUp()
                for name in ("acceptance", "build", "tests", "regression"):
                    if name == omitted:
                        continue
                    self.record(
                        "review" if name == "acceptance" else validate.CHECK_KIND[name],
                        "pass",
                    )
                self.assertIn(omitted, self.failed_names())
                self.assertFalse(self.report().ok)

    def test_check_kind_matches_what_the_cli_records(self):
        """검사 이름과 runs.kind 가 어긋나면 그 검사는 영원히 통과하지 못한다."""
        self.assertEqual(set(validate.CHECK_KIND), set(validate.CHECKS) - {"acceptance"})
        self.assertEqual(validate.CHECK_KIND["tests"], "test")

    def test_failing_run_does_not_count_as_evidence(self):
        self.record("review", "fail")
        for name in ("build", "tests", "regression"):
            self.record(validate.CHECK_KIND[name], "fail")
        self.assertEqual(self.failed_names(), set(validate.CHECKS))

    def test_open_blocker_finding_fails_acceptance(self):
        self.all_pass()
        tasks.add_finding(
            self.conn, self.task_id, "security", "blocker", "입력을 셸에 그대로 넘긴다"
        )
        self.assertIn("acceptance", self.failed_names())

    def test_open_minor_finding_does_not_fail_acceptance(self):
        """사소한 지적으로 루프를 무한히 돌리지는 않는다."""
        self.all_pass()
        tasks.add_finding(self.conn, self.task_id, "architecture", "minor", "이름 취향")
        self.assertNotIn("acceptance", self.failed_names())

    def test_code_change_invalidates_every_check(self):
        self.all_pass()
        self.assertTrue(self.report().ok)
        self.repo.write("app.py", "VALUE = 2\n")
        self.assertEqual(self.failed_names(), set(validate.CHECKS))

    def test_stale_evidence_is_reported_as_stale_not_missing(self):
        """무엇을 다시 해야 하는지 알려면 이유가 구분돼야 한다."""
        self.all_pass()
        self.repo.write("app.py", "VALUE = 2\n")
        details = {c.name: c.detail for c in self.report().failures}
        self.assertIn("STALE", details["build"])
        self.assertIn("STALE", details["regression"])

    # --------------------------- 같은 지문의 **마지막** 실행이 근거다

    # `_latest_pass` 는 "pass 가 존재하는가" 가 아니라 "마지막 실행이
    # pass 인가" 를 묻는다. 완료 시점에 test 를 다시 돌리게 된 뒤로 같은
    # 지문에서 pass 뒤 fail 이 실제로 쌓이기 때문이다. 존재 검사로 되돌리면
    # 아래 세 테스트가 죽는다.

    def test_a_later_failure_is_not_shadowed_by_an_earlier_pass(self):
        """네 근거 각각에 대해 pass -> fail 이면 그 항목이 막힌다."""
        for name in validate.CHECKS:
            with self.subTest(name=name):
                self.setUp()
                self.all_pass()
                self.assertTrue(self.report().ok)   # 대비: 여기까지는 열렸다

                kind = "review" if name == "acceptance" else validate.CHECK_KIND[name]
                self.record(kind, "fail")           # 코드는 그대로
                self.assertIn(name, self.failed_names())
                self.assertFalse(self.report().ok)

    def test_a_pass_after_a_failure_reopens_completion(self):
        """반대 방향은 막지 않는다. fail 뒤 pass 는 재검증 성공이다."""
        self.all_pass()
        self.record("test", "fail")
        self.assertIn("tests", self.failed_names())

        self.record("test", "pass")     # 같은 지문에서 다시 통과
        self.assertTrue(self.report().ok)

    def test_the_evidence_run_id_is_the_last_one(self):
        """근거로 적히는 run 도 마지막 것이다. 처음 pass 가 아니다."""
        self.all_pass()
        first = {c.name: c.run_id for c in self.report().checks}["tests"]
        latest = self.record("test", "pass")
        self.assertNotEqual(first, latest)

        report = self.report()
        self.assertTrue(report.ok)
        self.assertEqual(
            {c.name: c.run_id for c in report.checks}["tests"], latest)

    def test_a_failing_rereview_is_reported_by_the_gate_reason(self):
        """acceptance 가 막힌 이유는 gate 가 낸 문장을 그대로 쓴다."""
        self.all_pass()
        failed = self.record("review", "fail")
        details = {c.name: c.detail for c in self.report().failures}
        self.assertIn(f"run#{failed}", details["acceptance"])

    def test_unknown_task_fails_every_check(self):
        from unittest.mock import patch
        with patch('harness.source_root.for_task') as source, patch('harness.fingerprint.worktree_fingerprint') as fp:
            report = validate.evaluate(self.conn, 9999, self.repo.root)
            source.assert_not_called();fp.assert_not_called()
        self.assertFalse(report.ok)
        self.assertEqual(len(report.failures), len(validate.CHECKS))

    def test_render_shows_each_check(self):
        text = self.report().render()
        self.assertIn("BLOCKED", text)
        for name in validate.CHECKS:
            self.assertIn(name, text)


class CollectTest(ValidateTestBase):
    def test_project_architecture_without_regression_uses_focused_test(self):
        self.conn.execute(
            "UPDATE tasks SET validation_requirements=? WHERE id=?",
            (json.dumps({"project_id": 10, "required_capability": "arch.design",
                         "expected_artifact_kind": "ArchitectureSpec",
                         "test_command": PASS, "build_command": PASS}),
             self.task_id))
        self.conn.commit()
        with patch.object(db, "DEFAULT_REGRESSION_COMMAND", FAIL):
            results = validate.collect(
                self.conn, self.task_id, self.repo.root, echo=lambda *a: None)
        self.assertTrue({item.name: item.ok for item in results}["regression"])
        command = self.conn.execute(
            "SELECT command FROM runs WHERE task_id=? AND kind='regression'"
            " ORDER BY id DESC LIMIT 1", (self.task_id,)).fetchone()[0]
        self.assertEqual(command, PASS)

    def test_collect_runs_and_records_build_and_regression(self):
        validate.collect(self.conn, self.task_id, self.repo.root, echo=lambda *a: None)
        kinds = [
            r["kind"]
            for r in self.conn.execute(
                "SELECT kind FROM runs WHERE task_id = ?", (self.task_id,)
            )
        ]
        self.assertIn("build", kinds)
        self.assertIn("regression", kinds)

    def test_failing_build_is_recorded_as_fail(self):
        self.conn.execute(
            "UPDATE tasks SET validation_requirements = ? WHERE id = ?",
            (json.dumps({"test_command": PASS, "build_command": FAIL,
                         "regression_command": PASS}), self.task_id),
        )
        self.conn.commit()
        results = validate.collect(
            self.conn, self.task_id, self.repo.root, echo=lambda *a: None
        )
        self.assertFalse({c.name: c.ok for c in results}["build"])
        self.assertIn("build", self.failed_names())


class CompleteCommandTest(unittest.TestCase):
    """CLI 를 통한 실제 완료 흐름. 실패하는 테스트가 있으면 완료가 막혀야 한다."""

    def setUp(self):
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        self.repo.write(".gitignore", "_workspace/\n")
        origin = os.getcwd()
        os.chdir(self.repo.root)
        self.addCleanup(os.chdir, origin)
        self.out = io.StringIO()

        self.run_cli("goal", "new", "목표")
        plan = {
            "tasks": [{
                "objective": "작업",
                "acceptance_criteria": ["동작한다"],
                "validation_requirements": {
                    "test_command": self.marker_command("impl.py"),
                    "build_command": PASS,
                    "regression_command": self.marker_command("regress.ok"),
                },
            }]
        }
        path = self.repo.root / "_workspace" / "plan.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
        self.run_cli("plan", "load", str(path))
        self.task_id = tasks.next_task(db.connect(self.repo.root))["id"]

    @staticmethod
    def marker_command(marker: str) -> str:
        return (
            f"python -c \"import os,sys; sys.exit(0 if os.path.exists('{marker}') "
            "else 1)\""
        )

    def run_cli(self, *argv: str) -> int:
        with contextlib.redirect_stdout(self.out), contextlib.redirect_stderr(self.out):
            return cli.main(list(argv))

    @property
    def output(self) -> str:
        return self.out.getvalue()

    def status(self) -> str:
        return tasks.resolve_task(db.connect(self.repo.root), self.task_id)["status"]

    def reach_reviewing(self):
        self.run_cli("task", "start", str(self.task_id))
        self.repo.write("impl.py", "VALUE = 1\n")
        self.run_cli("task", "verify", str(self.task_id))
        self.run_cli("test", "run", "--task", str(self.task_id))
        self.run_cli("review", "pass", "--task", str(self.task_id), "--summary", "ok")

    # ------------------------------------------------------------------

    def test_regression_failure_blocks_completion(self):
        """단위 테스트는 통과했지만 전체 스위트가 깨진 상태 — 완료가 아니다."""
        self.reach_reviewing()
        self.out = io.StringIO()
        self.assertEqual(self.run_cli("complete", "--task", str(self.task_id)), 1)
        self.assertIn("BLOCKED", self.output)
        self.assertIn("regression", self.output)
        self.assertEqual(self.status(), states.REVIEWING)

    def test_fixing_regression_still_requires_reverification(self):
        """회귀를 고치면 코드가 바뀐다 — 그 상태는 아직 검증된 적이 없다."""
        self.reach_reviewing()
        self.repo.write("regress.ok", "")     # 회귀 수정 = 코드 변경
        self.out = io.StringIO()
        self.assertEqual(self.run_cli("complete", "--task", str(self.task_id)), 1)
        self.assertIn("tests", self.output)

    def test_manual_review_cannot_complete_after_full_reverification(self):
        self.repo.write("regress.ok", "")
        self.reach_reviewing()
        self.out = io.StringIO()
        self.assertEqual(self.run_cli("complete", "--task", str(self.task_id)), 1)
        self.assertEqual(self.status(), states.REVIEWING)
        self.assertIn("manual or legacy-unverified review", self.output)

    def test_complete_runs_build_test_and_regression_when_missing(self):
        self.repo.write("regress.ok", "")
        self.reach_reviewing()
        self.out = io.StringIO()
        self.run_cli("complete", "--task", str(self.task_id))
        self.assertIn("build/test/regression 근거가 없다", self.output)

    def test_tests_only_stale_is_rehealed_by_complete(self):
        """build/regression 근거는 있는데 tests 근거만 STALE 인 상태.

        예: REVIEWING 중 같은 워크트리에서 다른 파일이 생겨 지문이 바뀌었고,
        build/regression/review 근거는 새 지문에서 다시 확보된 경우. 이때
        complete 가 collect 를 불러 test 를 재실행·기록해야 완료가 가능하다.
        """
        self.repo.write("regress.ok", "")
        self.reach_reviewing()
        self.repo.write("docs.txt", "memo\n")          # 지문 변경 → 전부 STALE
        conn = db.connect(self.repo.root)
        for kind in ("review", "build", "regression"):  # tests 만 빼고 재확보
            tasks.record_run(conn, self.task_id, kind, "pass", self.repo.root)
        report = validate.evaluate(conn, self.task_id, self.repo.root)
        self.assertEqual({c.name for c in report.failures}, {"tests", "acceptance"})

        self.out = io.StringIO()
        self.assertEqual(self.run_cli("complete", "--task", str(self.task_id)), 1)
        self.assertIn("build/test/regression 근거가 없다", self.output)
        self.assertEqual(self.status(), states.REVIEWING)
        row = db.connect(self.repo.root).execute(
            "SELECT command FROM runs WHERE task_id = ? AND kind = 'test'"
            " AND result = 'pass' ORDER BY id DESC LIMIT 1",
            (self.task_id,),
        ).fetchone()
        # 재실행된 test 는 task 소유 canonical command 로 기록된다
        self.assertEqual(row["command"], self.marker_command("impl.py"))

    def test_tests_only_stale_rerun_failure_blocks_completion(self):
        """재실행된 test 가 실패하면 자가 치유가 아니라 완료 거부다."""
        self.repo.write("regress.ok", "")
        self.reach_reviewing()
        (self.repo.root / "impl.py").unlink()           # test_command 가 실패하게 됨
        conn = db.connect(self.repo.root)
        for kind in ("review", "build", "regression"):
            tasks.record_run(conn, self.task_id, kind, "pass", self.repo.root)
        report = validate.evaluate(conn, self.task_id, self.repo.root)
        self.assertEqual({c.name for c in report.failures}, {"tests", "acceptance"})

        self.out = io.StringIO()
        self.assertEqual(self.run_cli("complete", "--task", str(self.task_id)), 1)
        self.assertNotEqual(self.status(), states.COMPLETED)
        row = db.connect(self.repo.root).execute(
            "SELECT result FROM runs WHERE task_id = ? AND kind = 'test'"
            " ORDER BY id DESC LIMIT 1",
            (self.task_id,),
        ).fetchone()
        self.assertEqual(row["result"], "fail")

    def test_denial_is_recorded_with_reasons(self):
        self.reach_reviewing()
        self.run_cli("complete", "--task", str(self.task_id))
        row = db.connect(self.repo.root).execute(
            "SELECT * FROM events WHERE tool = 'complete:denied' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        self.assertIsNotNone(row)
        self.assertIn("regression", row["detail"])

    def test_validate_command_reports_without_completing(self):
        self.reach_reviewing()
        self.out = io.StringIO()
        self.assertEqual(self.run_cli("validate", "--task", str(self.task_id)), 1)
        self.assertIn("completion:BLOCKED", self.output)
        self.assertEqual(self.status(), states.REVIEWING)


if __name__ == "__main__":
    unittest.main()
