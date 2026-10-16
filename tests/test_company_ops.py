"""Stage C6.5 — Operational Readiness.

기능을 더하지 않는다. **실제 프로젝트에 투입해도 깨지지 않는지**만 본다.

여기서 확인하는 네 가지:

    Persistence     DB 를 닫았다 다시 열어도, 다른 PC 로 옮겨도 이어진다
    Engineering     진짜 프로젝트 워크스페이스에서 검증이 돈다
    Launch          성공 기준 없이는 내보내지 못한다
    Approval        승인은 그 프로젝트의 그 사안에만 쓰인다

마지막에 작은 합성 프로젝트 하나로 `LAUNCHED` 직전까지 밀어 본다.
실제 배포는 하지 않는다.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

from company import (approvals, contracts, db, gates, metrics, run_report,
                     snapshot, state)
from company.adapters import engineering as adapter
from company.design import DesignLead
from company.orchestrator import Orchestrator
from company.product import ProductGTMLead, skills
from harness import cli as harness_cli
from harness import db as harness_db
from harness import tasks as harness_tasks
from tests.company_fixtures import engineering_lineage, feature
from tests.governed_review_fixture import promote_governed_review
from tests.support import TempRepo
from tests.test_company_contracts import sample

ROOT = Path(__file__).resolve().parents[1]

#: 합성 프로젝트 하나. 제품 품질이 목적이 아니라 경로 검증이 목적이다.
FOUNDER_GOAL = "혼자 쓰는 할 일 목록이 흩어져 있다"

INTERVIEW = "사용자 인터뷰"
LOGS = "제품 로그"

OBSERVED = {
    topic: [skills.SourceRecord(INTERVIEW, f"{topic} 관측 1"),
            skills.SourceRecord(LOGS, f"{topic} 관측 2")]
    for topic in ("problem", "target_user", "market", "competitor",
                  "alternatives", "customer", "pricing", "distribution")
}

CRITERIA = [
    contracts.criterion("activation", "at_least", 0.30, "7d", "core"),
    contracts.criterion("retention", "at_least", 0.40, "7d", "supporting"),
]

#: 합성 프로젝트가 스스로 선언하는 검증 방법. 하네스 기본값을 쓰지 않는다.
PASSING = adapter.Verification(
    test_command='python -c "import sys; sys.exit(0)"',
    build_command='python -c "import sys; sys.exit(0)"',
)


#: 사람이 정한 MVP. `specify()` 는 이것을 받아 적는다.
OPS_FEATURES = [
    feature("f-track", "주문 조회", "주문이 지금 어디쯤인지 확인한다",
            ["주문 상태를 조회할 수 있다"]),
]


class OpsTestBase(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        self.repo.write(".gitignore", "_workspace/\n")
        self.conn = db.connect(self.repo.root)
        self.addCleanup(self.close)
        self.company = Orchestrator(self.conn)

    def close(self) -> None:
        with contextlib.suppress(Exception):
            self.conn.close()

    def save(self, project_id: int, artifact_type: str, **overrides) -> dict:
        if artifact_type == contracts.ENGINEERING_RESULT:
            # freshness 게이트가 출처를 본다. 명시 override 가 이긴다.
            overrides = {**engineering_lineage(self.company, project_id),
                         **overrides}
        payload = sample(artifact_type, project_id, **overrides)
        body = {k: v for k, v in payload.items()
                if k not in ("artifact_id", "project_id", "schema_version",
                             "artifact_type", "created_at")}
        return self.company.save_artifact(project_id, artifact_type, **body)

    def approve(self, project_id: int, subject: str) -> None:
        db.record_approval(
            self.conn, project_id, subject, "사람", approvals.APPROVED)


# ============================================================ 영속성

class PersistenceTest(OpsTestBase):
    """닫았다 다시 열어도 회사의 기억이 남아 있어야 한다."""

    def setUp(self) -> None:
        super().setUp()
        self.project_id = self.company.create_project("할 일 목록")
        self.company.transition(self.project_id, state.DISCOVERY)
        self.save(self.project_id, contracts.OPPORTUNITY_BRIEF)
        self.company.transition(self.project_id, state.VALIDATION)
        self.approve(self.project_id, approvals.PRODUCTION_RELEASE)

    def reopen(self) -> Orchestrator:
        self.conn.close()
        self.conn = db.connect(self.repo.root)
        self.company = Orchestrator(self.conn)
        return self.company

    def test_the_database_is_the_source_of_truth(self):
        self.assertEqual(db.db_path(self.repo.root).name, "company.db")
        self.assertTrue(db.db_path(self.repo.root).is_file())

    def test_everything_survives_a_reopen(self):
        before = run_report.build(self.conn, self.project_id)
        company = self.reopen()

        self.assertEqual(company.state_of(self.project_id), state.VALIDATION)
        after = run_report.build(self.conn, self.project_id)
        self.assertEqual(after.artifacts, before.artifacts)
        self.assertEqual(after.approvals, before.approvals)
        self.assertEqual(
            [s.to_state for s in after.stages], [s.to_state for s in before.stages])

    def test_state_survives_a_separate_process(self):
        """같은 프로세스에서만 살아 있는 것은 영속이 아니다."""
        self.conn.close()
        script = (
            "import sys, json;"
            f"sys.path.insert(0, {str(ROOT)!r});"
            "from company import db;"
            f"conn = db.connect({str(self.repo.root)!r});"
            "row = conn.execute('SELECT name, state FROM projects WHERE id = ?',"
            f"({self.project_id},)).fetchone();"
            "print(json.dumps({'name': row['name'], 'state': row['state']}))"
        )
        proc = subprocess.run([sys.executable, "-c", script],
                              capture_output=True)
        self.assertEqual(proc.returncode, 0,
                         proc.stderr.decode("utf-8", "backslashreplace"))
        seen = json.loads(proc.stdout.decode("utf-8"))
        self.assertEqual(seen, {"name": "할 일 목록", "state": state.VALIDATION})
        self.conn = db.connect(self.repo.root)


class SnapshotTest(OpsTestBase):
    """DB 는 git 밖에 둔다. 이식은 텍스트 스냅샷으로 한다."""

    def setUp(self) -> None:
        super().setUp()
        self.project_id = self.company.create_project("할 일 목록")
        self.company.transition(self.project_id, state.DISCOVERY)
        self.save(self.project_id, contracts.OPPORTUNITY_BRIEF)
        self.company.transition(self.project_id, state.VALIDATION)
        self.approve(self.project_id, approvals.SCALE_INVESTMENT)
        self.path = self.repo.root / "snapshot.json"

    def test_a_snapshot_carries_every_non_regenerable_table(self):
        snapshot.export(self.conn, self.path)
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(set(payload["tables"]), set(snapshot.TABLES))
        self.assertTrue(payload["tables"]["projects"])
        self.assertTrue(payload["tables"]["approvals"])

    def test_a_snapshot_is_ascii_text(self):
        """어느 로케일에서 열어도 같은 바이트여야 한다."""
        snapshot.export(self.conn, self.path)
        self.path.read_bytes().decode("ascii")

    def test_restoring_into_a_fresh_database_brings_it_all_back(self):
        snapshot.export(self.conn, self.path)
        before = run_report.build(self.conn, self.project_id)

        elsewhere = TempRepo()
        self.addCleanup(elsewhere.cleanup)
        other = db.connect(elsewhere.root)
        self.addCleanup(other.close)

        counts = snapshot.restore(other, self.path)
        self.assertEqual(counts["projects"], 1)

        after = run_report.build(other, self.project_id)
        self.assertEqual(after.state, before.state)
        self.assertEqual(after.artifacts, before.artifacts)
        self.assertEqual(after.approvals, before.approvals)
        self.assertEqual(
            [s.to_state for s in after.stages], [s.to_state for s in before.stages])

    def test_work_continues_after_a_restore(self):
        """복원은 읽기용 사본이 아니라 이어서 일할 수 있는 상태여야 한다."""
        snapshot.export(self.conn, self.path)
        elsewhere = TempRepo()
        self.addCleanup(elsewhere.cleanup)
        other = db.connect(elsewhere.root)
        self.addCleanup(other.close)
        snapshot.restore(other, self.path)

        company = Orchestrator(other)
        company.save_artifact(
            self.project_id, contracts.DECISION_RECORD,
            question="q", decision="pivot", rationale="r",
            evidence=[contracts.claim("근거", ["관측"], INTERVIEW, 0.5)])
        company.transition(self.project_id, state.PIVOT)
        self.assertEqual(company.state_of(self.project_id), state.PIVOT)

    def test_restoring_over_existing_state_is_refused(self):
        """덮으면 무엇이 어디서 왔는지 알 수 없게 된다."""
        snapshot.export(self.conn, self.path)
        with self.assertRaises(snapshot.SnapshotError) as ctx:
            snapshot.restore(self.conn, self.path)
        self.assertIn("비어 있지 않은", str(ctx.exception))

    def test_a_newer_snapshot_is_refused(self):
        snapshot.export(self.conn, self.path)
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        payload["schema_version"] = db.SCHEMA_VERSION + 5
        self.path.write_text(json.dumps(payload), encoding="utf-8")

        elsewhere = TempRepo()
        self.addCleanup(elsewhere.cleanup)
        other = db.connect(elsewhere.root)
        self.addCleanup(other.close)
        with self.assertRaises(snapshot.SnapshotError):
            snapshot.restore(other, self.path)

    def test_a_corrupt_snapshot_is_refused(self):
        self.path.write_text("{not json", encoding="utf-8")
        with self.assertRaises(snapshot.SnapshotError):
            snapshot.load(self.path)


class PortabilityTest(OpsTestBase):
    """다른 PC 에서 이어갈 수 있어야 한다."""

    ABSOLUTE = re.compile(r"[A-Za-z]:[\\/]|(?:^|[\"' ])/(?:tmp|home|Users|var)/")

    def test_no_absolute_path_is_stored_as_a_runtime_dependency(self):
        project_id = self.company.create_project("할 일 목록")
        self.company.transition(project_id, state.DISCOVERY)
        self.save(project_id, contracts.OPPORTUNITY_BRIEF)
        self.company.transition(project_id, state.VALIDATION)
        self.approve(project_id, approvals.PRODUCTION_RELEASE)

        found = []
        for table in snapshot.TABLES:
            for row in self.conn.execute(f"SELECT * FROM {table}"):
                for key in row.keys():
                    value = row[key]
                    if isinstance(value, str) and self.ABSOLUTE.search(value):
                        found.append(f"{table}.{key}")
        self.assertEqual(found, [], f"절대 경로가 저장돼 있다: {found}")

    def test_the_workspace_path_is_derived_not_stored(self):
        """경로는 실행할 때 저장소 루트에서 만들어진다."""
        elsewhere = TempRepo()
        self.addCleanup(elsewhere.cleanup)
        self.assertNotEqual(
            db.db_path(self.repo.root), db.db_path(elsewhere.root))
        self.assertEqual(db.db_path(elsewhere.root).parent.name, "_workspace")

    def test_the_company_database_stays_out_of_git(self):
        """추적되는 상태 DB 는 자기가 쓸 때마다 하네스 지문을 무효로 만든다."""
        rules = (ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("_workspace/*", rules)
        self.assertNotIn("!_workspace/company.db", rules)


# ==================================================== Engineering 실행

class EngineeringRuntimeTest(OpsTestBase):
    """진짜 프로젝트 워크스페이스에서 하네스가 도는가."""

    def setUp(self) -> None:
        super().setUp()
        self.project_id = self.company.create_project("할 일 목록")
        self.reach_building()

    def reach_building(self) -> None:
        for to_state in (state.DISCOVERY, state.VALIDATION, state.PRODUCT_READY,
                         state.DESIGNING, state.DESIGN_READY, state.BUILDING):
            for artifact_type in self.company.required_for(to_state):
                if self.company.artifact(self.project_id, artifact_type) is None:
                    if artifact_type == contracts.PRODUCT_SPEC:
                        self.save(self.project_id, artifact_type,
                                  success_metrics=list(CRITERIA))
                    elif artifact_type == contracts.DESIGN_SPEC:
                        DesignLead(self.company).design(self.project_id)
                        continue
                    else:
                        self.save(self.project_id, artifact_type)
            self.company.transition(self.project_id, to_state)

    def engineering(self, verification) -> adapter.EngineeringAdapter:
        return adapter.EngineeringAdapter(
            self.company, adapter.HarnessRunner(self.repo.root, verification))

    def harness(self, argv: list[str]) -> int:
        origin = os.getcwd()
        os.chdir(self.repo.root)
        try:
            sink = io.StringIO()
            with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
                return harness_cli.main(list(argv))
        finally:
            os.chdir(origin)

    def drive(self, run_id: str, stop_at: str = "complete",
              governed: bool = False) -> list[int]:
        goal_id = adapter.parse_run_id(run_id)
        conn = harness_db.connect(self.repo.root)
        try:
            task_ids = [row["id"] for row in harness_tasks.goal_tasks(conn, goal_id)]
        finally:
            conn.close()
        steps = [("task", "start"), ("task", "verify"), ("test", "run"),
                 ("review", "pass"), ("complete",)]
        results = []
        for task_id in task_ids:
            ref = str(task_id)
            if governed:
                promoted = promote_governed_review(self.repo.root, task_id)
                self.assertEqual(promoted["task_id"], task_id)
                results.append(("complete", self.harness(["complete", "--task", ref])))
                continue
            for step in steps:
                if step[0] == "test":
                    argv = ["test", "run", "--task", ref]
                elif step[0] == "review":
                    argv = ["review", "pass", "--task", ref, "--summary", "확인"]
                elif step[0] == "complete":
                    argv = ["complete", "--task", ref]
                else:
                    argv = [step[0], step[1], ref]
                results.append((argv[0], self.harness(argv)))
                if argv[0] == stop_at:
                    break
        return results

    # ---- 검증 방법이 명시되어야 한다 ----

    def test_a_runner_without_verification_is_refused(self):
        """비워 두면 하네스가 남의 저장소를 검사한다."""
        with self.assertRaises(adapter.AdapterError) as ctx:
            adapter.HarnessRunner(self.repo.root)
        self.assertIn("Verification", str(ctx.exception))

    def test_verification_without_a_test_command_is_refused(self):
        with self.assertRaises(adapter.AdapterError):
            adapter.Verification(test_command="  ")

    def test_a_project_without_a_build_step_says_so_explicitly(self):
        """검사하지 않는 것과 통과한 것은 다르다."""
        requirements = adapter.Verification(test_command="pytest").as_requirements()
        self.assertEqual(requirements["build_command"], adapter.NO_BUILD_STEP)
        self.assertEqual(requirements["regression_command"], "pytest")

    def test_the_declared_commands_reach_the_harness_task(self):
        engineering = self.engineering(PASSING)
        run_id = engineering.submit(self.project_id)
        conn = harness_db.connect(self.repo.root)
        self.addCleanup(conn.close)
        row = harness_tasks.goal_tasks(conn, adapter.parse_run_id(run_id))[0]
        stored = json.loads(row["validation_requirements"])
        self.assertEqual(stored["test_command"], PASSING.test_command)
        self.assertEqual(stored["build_command"], PASSING.build_command)

    # ---- 등급 명령 (targeted / integration / full) ----

    def test_a_missing_tier_command_falls_to_full(self):
        """등급 명령이 없다고 검증이 조용히 약해지지 않는다. full 로 닫힌다."""
        bare = adapter.Verification(
            test_command="pytest", regression_command="pytest --all")
        for tier in ("targeted", "integration", "full"):
            with self.subTest(tier=tier):
                self.assertEqual(bare.command_for_tier(tier), "pytest --all")

    def test_an_unknown_or_absent_tier_falls_to_full(self):
        graded = adapter.Verification(
            test_command="pytest", regression_command="pytest --all",
            targeted_command="pytest -k unit")
        self.assertEqual(graded.command_for_tier("nonsense"), "pytest --all")
        self.assertEqual(graded.command_for_tier(None), "pytest --all")
        self.assertEqual(graded.command_for_tier(""), "pytest --all")

    def test_a_given_tier_command_is_used_for_its_tier_only(self):
        graded = adapter.Verification(
            test_command="pytest", regression_command="pytest --all",
            targeted_command="pytest -k unit",
            integration_command="pytest -k integration")
        self.assertEqual(graded.command_for_tier("targeted"), "pytest -k unit")
        self.assertEqual(
            graded.command_for_tier("integration"), "pytest -k integration")
        self.assertEqual(graded.command_for_tier("full"), "pytest --all")

    def stored_requirements(self, engineering, run_id) -> list[dict]:
        """하네스에 **실제로 실린** validation_requirements. 요청 순서대로."""
        conn = harness_db.connect(self.repo.root)
        self.addCleanup(conn.close)
        rows = harness_tasks.goal_tasks(conn, adapter.parse_run_id(run_id))
        return [json.loads(row["validation_requirements"]) for row in rows]

    def test_each_task_carries_the_regression_command_of_its_tier(self):
        """unit 등급이 다르면 하네스 기록의 regression_command 도 다르다."""
        tiered = adapter.Verification(
            test_command='python -c "import sys; sys.exit(0)"',
            regression_command='python -c "import sys; sys.exit(0)  # full"',
            targeted_command='python -c "import sys; sys.exit(0)  # targeted"',
            integration_command='python -c "import sys; sys.exit(0)  # integration"',
        )
        engineering = self.engineering(tiered)
        run_id = engineering.submit(self.project_id)
        request = engineering.build_request(self.project_id)
        stored = self.stored_requirements(engineering, run_id)

        self.assertEqual(len(stored), len(request.tasks))
        tiers_seen = set()
        for entry, requirements in zip(request.tasks, stored):
            tiers_seen.add(entry["tier"])
            with self.subTest(ref=entry["ref"], tier=entry["tier"]):
                self.assertEqual(
                    requirements["regression_command"],
                    tiered.command_for_tier(entry["tier"]))
        # 등급이 하나뿐이면 "등급별로 다르다"를 본 것이 아니다.
        self.assertGreaterEqual(len(tiers_seen), 2, tiers_seen)
        self.assertGreaterEqual(
            len({req["regression_command"] for req in stored}), 2)

    def test_without_tier_commands_every_task_regresses_with_full(self):
        """등급 명령을 주지 않으면 - 예전 호출 그대로 - 전부 full 로 실린다."""
        engineering = self.engineering(PASSING)
        run_id = engineering.submit(self.project_id)
        request = engineering.build_request(self.project_id)
        stored = self.stored_requirements(engineering, run_id)

        tiers = {entry["tier"] for entry in request.tasks}
        self.assertGreaterEqual(len(tiers), 2, tiers)
        full = PASSING.full_command()
        for requirements in stored:
            self.assertEqual(requirements["regression_command"], full)

    # ---- PASS / FAIL / retry ----

    def test_the_pass_path_reaches_build_ready(self):
        engineering = self.engineering(PASSING)
        run_id = engineering.submit(self.project_id)
        self.drive(run_id, governed=True)
        result = engineering.collect(self.project_id, run_id)
        self.company.transition(self.project_id, state.BUILD_READY)

        self.assertEqual(self.company.state_of(self.project_id), state.BUILD_READY)
        self.assertTrue(result["tests_passed"])
        self.assertEqual(result["goal_ref"], run_id)

    def test_a_broken_build_command_fails_loudly(self):
        """실패를 통과로 바꾸지 않는다."""
        broken = adapter.Verification(
            test_command='python -c "import sys; sys.exit(0)"',
            build_command='python -c "import sys; sys.exit(3)"')
        engineering = self.engineering(broken)
        run_id = engineering.submit(self.project_id)

        outcomes = dict(self.drive(run_id))
        self.assertNotEqual(outcomes["complete"], 0, "빌드가 깨졌는데 완료됐다")

        with self.assertRaises(adapter.AdapterError):
            engineering.collect(self.project_id, run_id)
        self.assertIsNone(self.company.artifact(
            self.project_id, contracts.ENGINEERING_RESULT))

    def test_a_failing_test_command_blocks_build_ready(self):
        failing = adapter.Verification(
            test_command='python -c "import sys; sys.exit(1)"')
        engineering = self.engineering(failing)
        run_id = engineering.submit(self.project_id)
        self.drive(run_id)

        with self.assertRaises(adapter.AdapterError):
            engineering.collect(self.project_id, run_id)
        with self.assertRaises(gates.GateError):
            self.company.transition(self.project_id, state.BUILD_READY)
        self.assertEqual(self.company.state_of(self.project_id), state.BUILDING)

    def test_the_company_stays_consistent_after_an_engineering_failure(self):
        failing = adapter.Verification(
            test_command='python -c "import sys; sys.exit(1)"')
        engineering = self.engineering(failing)
        run_id = engineering.submit(self.project_id)
        self.drive(run_id)
        with self.assertRaises(adapter.AdapterError):
            engineering.collect(self.project_id, run_id)

        report = run_report.build(self.conn, self.project_id)
        self.assertEqual(report.state, state.BUILDING)
        self.assertIn(run_id, report.external_runs)
        self.assertIsNotNone(report.failure_point)

    def test_retrying_after_a_failure_reaches_build_ready(self):
        failing = adapter.Verification(
            test_command='python -c "import sys; sys.exit(1)"')
        first = self.engineering(failing)
        first_run = first.submit(self.project_id)
        self.drive(first_run)
        with self.assertRaises(adapter.AdapterError):
            first.collect(self.project_id, first_run)

        second = self.engineering(PASSING)
        second_run = second.submit(self.project_id)
        self.assertNotEqual(second_run, first_run)
        self.drive(second_run, governed=True)
        second.collect(self.project_id, second_run)
        self.company.transition(self.project_id, state.BUILD_READY)
        self.assertEqual(self.company.state_of(self.project_id), state.BUILD_READY)

    def test_each_project_gets_its_own_harness_goal(self):
        """워크스페이스를 공유해도 실행이 섞이지 않는다."""
        engineering = self.engineering(PASSING)
        first = engineering.submit(self.project_id)

        other = self.company.create_project("다른 제품")
        keep, self.project_id = self.project_id, other
        self.reach_building()
        second = engineering.submit(other)
        self.project_id = keep

        self.assertNotEqual(first, second)
        self.assertEqual(engineering.latest_run_id(keep), first)
        self.assertEqual(engineering.latest_run_id(other), second)


# ============================================ 출시 전 성공 기준

class LaunchPolicyTest(OpsTestBase):
    """성공 기준 없이 만들 수는 있어도 내보낼 수는 없다."""

    def setUp(self) -> None:
        super().setUp()
        self.project_id = self.company.create_project("할 일 목록")

    def reach_release_ready(self, criteria: list[dict] | None) -> None:
        for to_state in (state.DISCOVERY, state.VALIDATION, state.PRODUCT_READY,
                         state.DESIGNING, state.DESIGN_READY, state.BUILDING,
                         state.BUILD_READY, state.RELEASE_READY):
            for artifact_type in self.company.required_for(to_state):
                if self.company.artifact(self.project_id, artifact_type) is None:
                    if artifact_type == contracts.PRODUCT_SPEC:
                        self.save(self.project_id, artifact_type,
                                  success_metrics=list(criteria or []))
                    else:
                        self.save(self.project_id, artifact_type)
            self.company.transition(self.project_id, to_state)

    def test_building_without_success_criteria_is_allowed(self):
        """프로토타입은 만들어 보고 판단하는 것이 맞을 때가 있다."""
        self.reach_release_ready(criteria=None)
        self.assertEqual(
            self.company.state_of(self.project_id), state.RELEASE_READY)

    def test_launching_without_success_criteria_is_blocked(self):
        self.reach_release_ready(criteria=None)
        self.approve(self.project_id, approvals.PRODUCTION_RELEASE)

        with self.assertRaises(gates.GateError) as ctx:
            self.company.transition(self.project_id, state.LAUNCHED)
        self.assertIn("SuccessCriterion", str(ctx.exception))
        self.assertEqual(
            self.company.state_of(self.project_id), state.RELEASE_READY)

    def test_an_invalid_criterion_is_blocked(self):
        """모양이 틀린 기준은 기준이 아니다."""
        self.reach_release_ready(criteria=list(CRITERIA))
        self.approve(self.project_id, approvals.PRODUCTION_RELEASE)

        broken = dict(CRITERIA[0])
        broken["direction"] = "대충"
        payload = sample(contracts.PRODUCT_SPEC, self.project_id,
                         success_metrics=[broken])
        self.conn.execute(
            "INSERT INTO artifacts(project_id, artifact_id, artifact_type,"
            " schema_version, payload, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (self.project_id, payload["artifact_id"], payload["artifact_type"],
             payload["schema_version"], json.dumps(payload),
             payload["created_at"]))
        self.conn.commit()

        with self.assertRaises(gates.GateError) as ctx:
            self.company.transition(self.project_id, state.LAUNCHED)
        self.assertIn("direction", str(ctx.exception))

    def test_valid_criteria_plus_approval_launches(self):
        self.reach_release_ready(criteria=list(CRITERIA))
        self.approve(self.project_id, approvals.PRODUCTION_RELEASE)
        self.company.transition(self.project_id, state.LAUNCHED)
        self.assertEqual(self.company.state_of(self.project_id), state.LAUNCHED)

    def test_valid_criteria_without_approval_still_waits(self):
        """기준이 있어도 사람이 승인해야 나간다."""
        self.reach_release_ready(criteria=list(CRITERIA))
        with self.assertRaises(gates.GateError) as ctx:
            self.company.transition(self.project_id, state.LAUNCHED)
        self.assertIn(approvals.PRODUCTION_RELEASE, str(ctx.exception))

    def test_the_launch_check_adds_no_thresholds(self):
        """기준이 있는지만 본다. 숫자를 새로 정하지 않는다."""
        self.assertEqual(
            metrics.decision.launch_problems({"success_metrics": list(CRITERIA)}),
            [])
        self.assertTrue(
            metrics.decision.launch_problems({"success_metrics": []}))


# ==================================================== 승인 격리

class ApprovalIsolationTest(OpsTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.project_id = self.company.create_project("할 일 목록")
        for to_state in (state.DISCOVERY, state.VALIDATION, state.PRODUCT_READY,
                         state.DESIGNING, state.DESIGN_READY, state.BUILDING,
                         state.BUILD_READY, state.RELEASE_READY):
            for artifact_type in self.company.required_for(to_state):
                if self.company.artifact(self.project_id, artifact_type) is None:
                    if artifact_type == contracts.PRODUCT_SPEC:
                        self.save(self.project_id, artifact_type,
                                  success_metrics=list(CRITERIA))
                    else:
                        self.save(self.project_id, artifact_type)
            self.company.transition(self.project_id, to_state)

    def test_subjects_are_defined_in_one_place(self):
        """제안과 게이트가 각자 문자열을 들면 승인이 있어도 문이 안 열린다."""
        self.assertEqual(
            sorted(gates.APPROVAL_REQUIRED.values()), sorted(approvals.SUBJECTS))

    def test_another_projects_approval_does_not_carry_over(self):
        other = self.company.create_project("다른 제품")
        self.approve(other, approvals.PRODUCTION_RELEASE)
        with self.assertRaises(gates.GateError):
            self.company.transition(self.project_id, state.LAUNCHED)

    def test_another_subjects_approval_does_not_carry_over(self):
        self.approve(self.project_id, approvals.SCALE_INVESTMENT)
        with self.assertRaises(gates.GateError):
            self.company.transition(self.project_id, state.LAUNCHED)

    def test_a_rejected_approval_does_not_open_the_gate(self):
        db.record_approval(
            self.conn, self.project_id, approvals.PRODUCTION_RELEASE,
            "사람", approvals.REJECTED)
        with self.assertRaises(gates.GateError):
            self.company.transition(self.project_id, state.LAUNCHED)

    def test_a_matching_approval_opens_it(self):
        self.approve(self.project_id, approvals.PRODUCTION_RELEASE)
        self.assertTrue(approvals.is_approved(
            self.conn, self.project_id, approvals.PRODUCTION_RELEASE))
        self.company.transition(self.project_id, state.LAUNCHED)


# ==================================================== 합성 프로젝트 예행

class DryRunTest(OpsTestBase):
    """작은 합성 프로젝트 하나를 `LAUNCHED` 직전까지 밀어 본다.

    실제 배포는 하지 않는다. 마지막은 **사람 승인 대기**로 멈춘다.
    """

    def setUp(self) -> None:
        super().setUp()
        self.project_id = self.company.create_project("개인 할 일 서비스")
        self.product = ProductGTMLead(
            self.company, skills.FixtureSourceProvider(OBSERVED))
        self.design = DesignLead(self.company)
        self.engineering = adapter.EngineeringAdapter(
            self.company, adapter.HarnessRunner(self.repo.root, PASSING))

    def harness(self, argv: list[str]) -> int:
        origin = os.getcwd()
        os.chdir(self.repo.root)
        try:
            sink = io.StringIO()
            with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
                return harness_cli.main(list(argv))
        finally:
            os.chdir(origin)

    def test_the_whole_path_stops_at_human_approval(self):
        # Product + GTM
        self.company.transition(self.project_id, state.DISCOVERY)
        self.product.discover(self.project_id, FOUNDER_GOAL)
        self.company.transition(self.project_id, state.VALIDATION)
        self.product.validate(self.project_id)
        spec = self.product.specify(self.project_id, features=OPS_FEATURES,
                              success_criteria=CRITERIA)
        self.assertEqual(spec["success_metrics"], CRITERIA)
        self.company.transition(self.project_id, state.PRODUCT_READY)

        # Design
        self.company.transition(self.project_id, state.DESIGNING)
        self.design.design(self.project_id)
        self.assertEqual(self.design.dropped_features(self.project_id), [])
        self.company.transition(self.project_id, state.DESIGN_READY)

        # Engineering
        self.company.transition(self.project_id, state.BUILDING)
        run_id = self.engineering.submit(self.project_id)
        goal_id = adapter.parse_run_id(run_id)
        conn = harness_db.connect(self.repo.root)
        try:
            task_ids = [row["id"] for row in harness_tasks.goal_tasks(conn, goal_id)]
        finally:
            conn.close()
        for task_id in task_ids:
            ref = str(task_id)
            promoted = promote_governed_review(self.repo.root, task_id)
            self.assertEqual(promoted["task_id"], task_id)
            self.assertEqual(self.harness(["complete", "--task", ref]), 0)
        result = self.engineering.collect(self.project_id, run_id)
        self.assertTrue(result["tests_passed"])

        self.company.transition(self.project_id, state.BUILD_READY)
        self.company.transition(self.project_id, state.RELEASE_READY)

        # 여기서 멈춘다. 출시는 사람이 승인해야 한다.
        with self.assertRaises(gates.GateError) as ctx:
            self.company.transition(self.project_id, state.LAUNCHED)
        self.assertIn(approvals.PRODUCTION_RELEASE, str(ctx.exception))
        self.assertEqual(
            self.company.state_of(self.project_id), state.RELEASE_READY)

    def test_the_run_report_carries_every_operational_signal(self):
        self.company.transition(self.project_id, state.DISCOVERY)
        self.product.discover(self.project_id, FOUNDER_GOAL)
        self.company.transition(self.project_id, state.VALIDATION)
        self.product.validate(self.project_id)
        self.product.specify(self.project_id, features=OPS_FEATURES,
                              success_criteria=CRITERIA)
        self.company.transition(self.project_id, state.PRODUCT_READY)
        self.company.transition(self.project_id, state.DESIGNING)
        self.design.design(self.project_id)
        self.company.transition(self.project_id, state.DESIGN_READY)
        self.company.transition(self.project_id, state.BUILDING)
        run_id = self.engineering.submit(self.project_id)
        self.approve(self.project_id, approvals.PRODUCTION_RELEASE)

        report = run_report.build(self.conn, self.project_id)
        self.assertEqual(report.project_id, self.project_id)
        self.assertTrue(report.stages)
        self.assertTrue(report.gate_results)
        self.assertTrue(report.artifact_count)
        self.assertIn("product", report.department_runs)
        self.assertIn("design", report.department_runs)
        self.assertIn("engineering", report.department_runs)
        self.assertIn(run_id, report.external_runs)
        self.assertEqual(
            report.approvals[approvals.PRODUCTION_RELEASE], approvals.APPROVED)
        self.assertIsInstance(report.retry_count, int)
        self.assertGreaterEqual(report.duration_seconds, 0)


# ==================================================== C7 진입 조건

class SeventhStageGateTest(unittest.TestCase):
    def test_the_entry_condition_is_written_down(self):
        """데이터 없이 진화를 만들면 그것은 진화가 아니라 추측이다."""
        text = (ROOT / "company" / "ARCHITECTURE.md").read_text(encoding="utf-8")
        self.assertIn("C7 Entry Gate", text)
        for needed in ("Company Run", "Failure", "Human"):
            with self.subTest(item=needed):
                self.assertIn(needed, text)


if __name__ == "__main__":
    unittest.main()
