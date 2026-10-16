"""Company CLI — 상태 확인과 이식 통로.

새 persistence 를 만들지 않았다. `company/snapshot.py` 의 형식·검증·안전
정책을 그대로 쓰고, **부를 수 있게 이어 놓은 것**만 여기서 본다.

가장 중요한 것 두 가지:

    상태를 보려다 빈 DB 를 만들지 않는다
    상태가 있는데 이식할 스냅샷이 없으면 그렇다고 말한다 (조용한 유실 방지)
"""

from __future__ import annotations

import contextlib
import io
import json
import unittest
from pathlib import Path

from company import cli, contracts, db, labels, snapshot, state
from company.orchestrator import Orchestrator
from tests.support import TempRepo
from tests.test_company_contracts import sample


class CliTestBase(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        self.out = io.StringIO()

    def run_cli(self, *argv: str) -> int:
        with contextlib.redirect_stdout(self.out), \
                contextlib.redirect_stderr(self.out):
            return cli.main(["--root", str(self.repo.root), *argv])

    @property
    def output(self) -> str:
        return self.out.getvalue()

    def snapshot_path(self) -> Path:
        return snapshot.default_path(self.repo.root)

    def make_state(self, projects: int = 1) -> Orchestrator:
        """실제 Company 상태를 만든다. 표 일곱 개를 전부 채운다."""
        conn = db.connect(self.repo.root)
        self.addCleanup(conn.close)
        company = Orchestrator(conn)
        for index in range(projects):
            project_id = company.create_project(f"제품 {index + 1}")
            company.transition(project_id, state.DISCOVERY)
            self.save(company, project_id, contracts.OPPORTUNITY_BRIEF)
            company.transition(project_id, state.VALIDATION)
            self.save(company, project_id, contracts.METRICS_SNAPSHOT)
            self.save(company, project_id, contracts.DECISION_RECORD)
            db.record_department_run(
                conn, project_id, "product", state.VALIDATION, "ok")
            db.record_approval(
                conn, project_id, "production release", "사람", "approved")
        self.conn = conn
        return company

    def save(self, company: Orchestrator, project_id: int,
             artifact_type: str) -> dict:
        payload = sample(artifact_type, project_id)
        body = {k: v for k, v in payload.items()
                if k not in ("artifact_id", "project_id", "schema_version",
                             "artifact_type", "created_at")}
        return company.save_artifact(project_id, artifact_type, **body)


# ==================================================== 상태가 없을 때

class NoStateTest(CliTestBase):
    def test_status_reports_no_state(self):
        self.assertEqual(self.run_cli("status"), 0)
        self.assertIn(cli.NOT_CREATED, self.output)
        self.assertIn(cli.NO_STATE, self.output)

    def test_status_does_not_create_a_database(self):
        """상태를 보려다 빈 DB 를 만들면 '없음' 과 '빈 것' 을 구분할 수 없다."""
        self.run_cli("status")
        self.assertFalse(db.db_path(self.repo.root).exists())

    def test_export_refuses_and_writes_nothing(self):
        self.assertEqual(self.run_cli("snapshot", "export"), 1)
        self.assertIn(cli.NO_COMPANY_STATE, self.output)
        self.assertFalse(self.snapshot_path().exists())
        self.assertFalse(db.db_path(self.repo.root).exists())

    def test_export_refuses_an_empty_database(self):
        """DB 는 있으나 프로젝트가 없다. 빈 스냅샷을 만들지 않는다."""
        conn = db.connect(self.repo.root)
        conn.close()
        self.assertEqual(self.run_cli("snapshot", "export"), 1)
        self.assertIn(cli.NO_COMPANY_STATE, self.output)
        self.assertFalse(self.snapshot_path().exists())

    def test_restore_without_a_snapshot_is_refused(self):
        self.assertEqual(self.run_cli("snapshot", "restore"), 1)
        self.assertIn(cli.NO_SNAPSHOT, self.output)

    def test_restore_without_a_snapshot_creates_no_database(self):
        self.run_cli("snapshot", "restore")
        self.assertFalse(db.db_path(self.repo.root).exists())

    def test_bare_invocation_shows_help(self):
        self.assertEqual(self.run_cli(), 2)


# ==================================================== 상태가 있을 때

class ExportTest(CliTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.make_state(projects=2)

    def test_status_sees_the_projects(self):
        self.assertEqual(self.run_cli("status"), 0)
        self.assertIn(cli.EXISTS, self.output)
        self.assertIn("Projects:            2", self.output)
        self.assertIn("제품 2", self.output)

    def test_state_without_a_snapshot_demands_one(self):
        """조용한 유실을 막는 지점이다."""
        self.run_cli("status")
        self.assertIn(cli.SNAPSHOT_REQUIRED, self.output)
        self.assertIn("snapshot export", self.output)

    def test_export_writes_a_snapshot(self):
        self.assertEqual(self.run_cli("snapshot", "export"), 0)
        self.assertTrue(self.snapshot_path().exists())
        self.assertIn("프로젝트 2개", self.output)

    def test_after_export_the_status_is_current(self):
        self.run_cli("snapshot", "export")
        self.out = io.StringIO()
        self.run_cli("status")
        self.assertIn(cli.CURRENT, self.output)
        self.assertIn(cli.READY, self.output)

    def test_new_work_makes_the_snapshot_stale(self):
        """내보낸 뒤 더 일하면 그 스냅샷은 이미 낡았다."""
        self.run_cli("snapshot", "export")
        Orchestrator(self.conn).create_project("나중에 만든 것")

        self.out = io.StringIO()
        self.run_cli("status")
        self.assertIn(cli.STALE, self.output)
        self.assertIn(cli.SNAPSHOT_REQUIRED, self.output)

    def test_the_snapshot_uses_the_existing_format(self):
        self.run_cli("snapshot", "export")
        payload = json.loads(self.snapshot_path().read_text(encoding="utf-8"))
        self.assertEqual(payload["format_version"], snapshot.FORMAT_VERSION)
        self.assertEqual(set(payload["tables"]), set(snapshot.TABLES))


# ============================================ 라벨이 지금도 사실인가

class LabelRevalidationTest(CliTestBase):
    """라벨을 찍는 화면은 그 라벨이 **지금도** 사실인지 함께 말한다.

    Project 3 에서 화면에는 `RELEASE_READY` 만 있었고, 그 근거가 개정 전
    명세의 산물이라는 사실은 어디에도 없었다. 판정은 `gates.revalidate()`
    가 하고, 여기서는 그것이 화면에 도달하는지만 본다.

    만족하면 조용해야 한다 - 늘 뜨는 경고는 아무도 읽지 않는다.
    """

    def setUp(self) -> None:
        super().setUp()
        self.make_state()   # VALIDATION. 진입 근거는 OpportunityBrief 다.

    def make_it_stale(self) -> None:
        """라벨은 그대로 두고 진입 근거만 없앤다.

        상태를 되돌리지 않는다 - 되돌리면 라벨과 조건이 다시 맞아버려서
        보려던 상황이 사라진다.
        """
        self.conn.execute(
            "DELETE FROM artifacts WHERE artifact_type = ?",
            (contracts.OPPORTUNITY_BRIEF,))
        self.conn.commit()

    # ------------------------------------------------ project list

    def test_project_list_is_quiet_while_the_label_holds(self):
        self.assertEqual(self.run_cli("project", "list"), 0)
        self.assertIn(f"[{state.VALIDATION}]", self.output)
        self.assertNotIn(labels.MARK, self.output)

    def test_project_list_shows_a_stale_label(self):
        self.make_it_stale()
        self.assertEqual(self.run_cli("project", "list"), 0)
        self.assertIn(f"[{state.VALIDATION}]", self.output)   # 라벨은 그대로
        self.assertIn(labels.MARK, self.output)
        self.assertIn(contracts.OPPORTUNITY_BRIEF, self.output)

    # --------------------------------------------- status 의 Last Project

    def last_project_line(self) -> str:
        self.assertEqual(self.run_cli("status"), 0)
        lines = [line for line in self.output.splitlines()
                 if line.startswith("Last Project:")]
        self.assertEqual(len(lines), 1, lines)
        return lines[0]

    def test_status_is_quiet_while_the_label_holds(self):
        line = self.last_project_line()
        self.assertIn(f"[{state.VALIDATION}]", line)
        self.assertNotIn(labels.MARK, line)

    def test_status_shows_a_stale_last_project(self):
        self.make_it_stale()
        line = self.last_project_line()
        self.assertIn(f"[{state.VALIDATION}]", line)
        self.assertIn(labels.MARK, line)
        self.assertIn(contracts.OPPORTUNITY_BRIEF, line)

    def test_reading_the_label_changes_nothing(self):
        """화면을 본다고 상태가 바뀌면 그것은 화면이 아니다."""
        self.make_it_stale()
        self.run_cli("project", "list")
        self.run_cli("status")
        row = self.conn.execute(
            "SELECT state FROM projects ORDER BY id DESC LIMIT 1").fetchone()
        self.assertEqual(row["state"], state.VALIDATION)


# ==================================================== 이식 왕복

class RoundTripTest(CliTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.company = self.make_state(projects=1)
        self.project_id = 1
        #: 권한 영수증은 **소진 전이**에서만 생긴다. 이 붙박이는 `VALIDATION`
        #: 까지만 가고 판정도 `proceed` 라 그 간선을 타지 않는다. 표를 비워
        #: 두면 아래 "모든 표가 살아 남는가" 파수꾼이 운다 — 파수꾼을 깎는
        #: 대신 이 붙박이에만 한 줄 심는다.
        db.record_authority(
            self.conn, self.project_id, state.VALIDATION, state.DISCOVERY,
            ["DecisionRecord-붙박이", "ValidationReport-붙박이"])
        self.run_cli("snapshot", "export")
        self.payload = self.snapshot_path().read_text(encoding="utf-8")

        # 다른 PC 를 흉내 낸다: 새 저장소 + 스냅샷만 들고 간다.
        self.elsewhere = TempRepo()
        self.addCleanup(self.elsewhere.cleanup)
        target = snapshot.default_path(self.elsewhere.root)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(self.payload, encoding="utf-8")

    def run_there(self, *argv: str) -> int:
        self.out = io.StringIO()
        with contextlib.redirect_stdout(self.out), \
                contextlib.redirect_stderr(self.out):
            return cli.main(["--root", str(self.elsewhere.root), *argv])

    def test_the_other_machine_starts_without_a_database(self):
        self.assertEqual(self.run_there("status"), 0)
        self.assertIn(cli.NOT_CREATED, self.output)
        # 스냅샷이 있으므로 이식할 것이 있다.
        self.assertIn(cli.READY, self.output)

    def test_restore_brings_the_state_across(self):
        self.assertEqual(self.run_there("snapshot", "restore"), 0)
        self.assertIn("복원함", self.output)

        self.assertEqual(self.run_there("status"), 0)
        self.assertIn("Projects:            1", self.output)
        self.assertIn(cli.CURRENT, self.output)

    def test_every_table_survives_the_move(self):
        self.run_there("snapshot", "restore")
        conn = db.connect(self.elsewhere.root)
        self.addCleanup(conn.close)
        for table in snapshot.TABLES:
            with self.subTest(table=table):
                rows = db.rows(conn, table, self.project_id) if table != "projects" \
                    else list(conn.execute("SELECT * FROM projects"))
                self.assertTrue(rows, f"{table} 이 비었다")

    def test_the_metrics_snapshot_artifact_survives(self):
        """MetricsSnapshot 은 표가 아니라 artifact 다. 그래도 따라와야 한다."""
        self.run_there("snapshot", "restore")
        conn = db.connect(self.elsewhere.root)
        self.addCleanup(conn.close)
        kinds = {
            row["artifact_type"]
            for row in conn.execute("SELECT artifact_type FROM artifacts")
        }
        self.assertIn(contracts.METRICS_SNAPSHOT, kinds)
        self.assertIn(contracts.DECISION_RECORD, kinds)

    def test_work_continues_on_the_other_machine(self):
        self.run_there("snapshot", "restore")
        conn = db.connect(self.elsewhere.root)
        self.addCleanup(conn.close)
        company = Orchestrator(conn)
        self.assertEqual(company.state_of(self.project_id), state.VALIDATION)
        self.assertTrue(company.history(self.project_id))


# ==================================================== 거부해야 할 것

class RefusalTest(CliTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.make_state(projects=1)
        self.run_cli("snapshot", "export")
        self.out = io.StringIO()

    def test_restoring_over_existing_state_is_refused(self):
        """조용히 덮으면 무엇이 어디서 왔는지 알 수 없게 된다."""
        self.assertEqual(self.run_cli("snapshot", "restore"), 1)
        self.assertIn("복원 거부", self.output)
        self.assertIn("비어 있지 않은", self.output)

    def test_existing_state_is_untouched_after_a_refusal(self):
        before = list(self.conn.execute("SELECT id, name, state FROM projects"))
        self.run_cli("snapshot", "restore")
        after = list(self.conn.execute("SELECT id, name, state FROM projects"))
        self.assertEqual([tuple(r) for r in after], [tuple(r) for r in before])

    def test_a_corrupted_snapshot_is_refused(self):
        self.snapshot_path().write_text("{깨진 파일", encoding="utf-8")
        elsewhere = TempRepo()
        self.addCleanup(elsewhere.cleanup)
        target = snapshot.default_path(elsewhere.root)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("{깨진 파일", encoding="utf-8")

        with contextlib.redirect_stdout(self.out):
            code = cli.main(["--root", str(elsewhere.root),
                             "snapshot", "restore"])
        self.assertEqual(code, 1)
        self.assertIn("복원 거부", self.output)

    def test_a_newer_schema_snapshot_is_refused(self):
        payload = json.loads(self.snapshot_path().read_text(encoding="utf-8"))
        payload["schema_version"] = db.SCHEMA_VERSION + 5

        elsewhere = TempRepo()
        self.addCleanup(elsewhere.cleanup)
        target = snapshot.default_path(elsewhere.root)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload), encoding="utf-8")

        with contextlib.redirect_stdout(self.out):
            code = cli.main(["--root", str(elsewhere.root),
                             "snapshot", "restore"])
        self.assertEqual(code, 1)
        self.assertIn("복원 거부", self.output)

    def test_an_unknown_format_version_is_refused(self):
        payload = json.loads(self.snapshot_path().read_text(encoding="utf-8"))
        payload["format_version"] = snapshot.FORMAT_VERSION + 1

        elsewhere = TempRepo()
        self.addCleanup(elsewhere.cleanup)
        target = snapshot.default_path(elsewhere.root)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload), encoding="utf-8")

        with contextlib.redirect_stdout(self.out):
            code = cli.main(["--root", str(elsewhere.root),
                             "snapshot", "restore"])
        self.assertEqual(code, 1)

    def test_a_corrupted_snapshot_makes_the_status_unknown(self):
        self.snapshot_path().write_text("{깨진 파일", encoding="utf-8")
        self.run_cli("status")
        self.assertIn(cli.UNKNOWN, self.output)
        self.assertIn(cli.SNAPSHOT_REQUIRED, self.output)


# ------------------------------------------ engineering 검증 플래그

class EngineeringVerificationFlagTest(unittest.TestCase):
    """submit/collect 가 등급 명령 플래그를 노출하고, 주지 않으면 예전과 같다.

    여기서는 파서와 `_verification()` 번역만 본다 - 그 dict 가 하네스 task
    까지 어떻게 실리는지는 `tests/test_company_ops.py` 가 진짜 하네스로 본다.
    """

    def parse(self, action: str, *extra: str):
        return cli.build_parser().parse_args(
            ["engineering", action, "--project", "1",
             "--test-command", "pytest", *extra])

    def test_submit_accepts_the_tier_command_flags(self):
        args = self.parse(
            "submit",
            "--targeted-command", "pytest -k unit",
            "--integration-command", "pytest -k integration")
        verification = cli._verification(args)
        self.assertEqual(verification["targeted_command"], "pytest -k unit")
        self.assertEqual(
            verification["integration_command"], "pytest -k integration")

    def test_collect_accepts_the_tier_command_flags(self):
        args = self.parse(
            "collect", "--run", "harness:goal:1",
            "--targeted-command", "pytest -k unit")
        verification = cli._verification(args)
        self.assertEqual(verification["targeted_command"], "pytest -k unit")

    def test_without_the_flags_the_verification_is_unchanged(self):
        """플래그를 주지 않으면 dict 모양이 예전과 같다 - 새 키가 끼지 않는다."""
        args = self.parse("submit", "--build-command", "make",
                          "--regression-command", "pytest --all")
        self.assertEqual(cli._verification(args), {
            "test_command": "pytest",
            "build_command": "make",
            "regression_command": "pytest --all",
        })

    def test_the_dict_reaches_the_verification_dataclass(self):
        """CLI dict 가 Runner 의 Verification 으로 그대로 번역된다."""
        from company.adapters import engineering as adapter
        args = self.parse("submit", "--targeted-command", "pytest -k unit")
        verification = cli._verification(args)
        repo = TempRepo()
        self.addCleanup(repo.cleanup)
        runner = adapter.HarnessRunner(repo.root, verification=verification)
        self.assertEqual(runner.verification.targeted_command, "pytest -k unit")
        self.assertIsNone(runner.verification.integration_command)


# ==================================================== 경계 유지

class BoundaryTest(unittest.TestCase):
    def test_the_cli_never_imports_harness(self):
        """Adapter 밖에서 harness 를 부르지 않는다."""
        import ast
        source = (Path(__file__).resolve().parents[1] / "company" / "cli.py")
        for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
            names = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                names = [node.module or ""]
            for name in names:
                self.assertNotEqual(name.split(".")[0], "harness")

    def test_the_company_database_is_still_ignored_by_git(self):
        """이식은 스냅샷으로 한다. DB 를 추적하면 하네스 지문이 깨진다."""
        rules = (Path(__file__).resolve().parents[1] / ".gitignore").read_text(
            encoding="utf-8")
        self.assertIn("_workspace/*", rules)
        self.assertNotIn("!_workspace/company.db", rules)

    def test_the_snapshot_path_is_not_ignored(self):
        """스냅샷이 무시되면 이식 수단이 git 에 실리지 않는다."""
        rules = (Path(__file__).resolve().parents[1] / ".gitignore").read_text(
            encoding="utf-8")
        default = snapshot.default_path(Path("."))
        self.assertEqual(default.parent.name, "company")
        self.assertNotIn("company/", rules)


if __name__ == "__main__":
    unittest.main()
