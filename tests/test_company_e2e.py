"""Stage C5 — 전체 Company Flow 통합 검증.

    Founder Goal -> Product + GTM -> OpportunityBrief -> ValidationReport
                 -> ProductSpec -> Design -> DesignSpec
                 -> Engineering Adapter -> Engineering Harness
                 -> EngineeringResult -> BUILD_READY

기능을 더하지 않는다. **부서 사이에서 실제로 넘어가는지**를 본다.

## 왜 진짜 하네스로 도는가

C1~C4 는 각 부서를 따로 확인했다. 따로 통과한 것들이 이어지는지는 이어 봐야
안다. 그래서 Positive 경로는 통제된 대역 없이 실제 Engineering Harness 를
끝까지 돌린다 (`goal -> plan -> test -> review -> complete`).

## Fixture Project

작은 제품 하나 - "저장한 링크를 다시 찾지 못한다". 제품 자체가 목적이 아니라
부서 간 전달과 게이트 검증이 목적이므로 크게 만들지 않는다.

## Negative 도 같은 무게로 본다

막혀야 할 때 막히지 않으면 게이트는 장식이다. Validation / Design /
Engineering 세 곳에서 각각 **다음 부서가 실행되지 않는지**까지 확인한다.
"""

from __future__ import annotations

import contextlib
import io
import os
import unittest

from company import contracts, db, gates, run_report, state
from company.adapters import engineering as adapter
from company.design import DesignError, DesignLead
from company.orchestrator import Orchestrator
from company.product import CONTINUE, MORE_RESEARCH, ProductGTMLead, skills
from harness import cli as harness_cli
from harness import db as harness_db
from harness import tasks as harness_tasks
from tests.company_fixtures import feature
from tests.governed_review_fixture import promote_governed_review
from tests.support import TempRepo

FOUNDER_GOAL = "저장한 링크를 다시 찾지 못한다"

TICKETS = "고객지원 티켓"
INTERVIEW = "고객 인터뷰"


def record(origin: str, observation: str, stance: str = skills.SUPPORTS):
    return skills.SourceRecord(origin, observation, stance)


#: 작은 Fixture Project. 관측이 갖춰져 검증을 통과하는 경우.
OBSERVED = {
    "problem": [record(TICKETS, "저장한 링크를 다시 못 찾는다는 문의")],
    "target_user": [record(TICKETS, "하루 10개 이상 링크를 보는 사람")],
    "market": [record("업계 리포트", "북마크 도구 시장 연 8% 성장")],
    "competitor": [record("경쟁사 사이트", "A사는 폴더만 제공한다")],
    "alternatives": [record(TICKETS, "지금은 메신저로 자기에게 보낸다")],
    "customer": [
        record(INTERVIEW, "10명 중 7명이 태그로 찾고 싶다고 했다"),
        record(TICKETS, "재검색 문의가 잦다"),
    ],
    "pricing": [record(INTERVIEW, "월 3천원까지는 낸다")],
    "distribution": [record("파트너 미팅", "브라우저 확장으로 닿는다")],
}

#: 관측이 하나뿐이라 검증이 서지 않는 경우.
THIN = dict(OBSERVED, customer=[record(INTERVIEW, "한 명이 필요하다고 했다")],
            pricing=[], distribution=[])

#: 임시 저장소에는 이 프로젝트의 harness/ tests/ 가 없다.
ALWAYS_PASS = "python -c \"import sys; sys.exit(0)\""
VALIDATION = {
    "test_command": ALWAYS_PASS,
    "build_command": ALWAYS_PASS,
    "regression_command": ALWAYS_PASS,
}


#: 사람이 정한 MVP. Run A 이후 ProductSpec 은 관측이 아니라 이것으로 세워진다.
E2E_FEATURES = [
    feature("f-save", "링크 저장", "다시 볼 링크를 저장한다",
            ["저장한 링크를 다시 찾을 수 있다"]),
]


class CompanyRun:
    """한 프로젝트를 부서 순서대로 밀어 보는 도우미.

    각 단계는 **부서가 산출물을 만들고, 오케스트레이터가 상태를 옮긴다.**
    부서가 스스로 상태를 옮기지 않는 것이 C1 부터의 규칙이다.
    """

    def __init__(self, company: Orchestrator, root, name: str,
                 observations: dict) -> None:
        self.company = company
        self.root = root
        self.project_id = company.create_project(name)
        self.provider = skills.FixtureSourceProvider(observations)
        self.product = ProductGTMLead(company, self.provider)
        self.design = DesignLead(company)
        self.engineering = adapter.EngineeringAdapter(
            company, adapter.HarnessRunner(root, validation=VALIDATION))

    # ---- Product + GTM ----

    def discover(self) -> dict:
        self.company.transition(self.project_id, state.DISCOVERY)
        return self.product.discover(self.project_id, FOUNDER_GOAL)

    def validate(self) -> dict:
        self.company.transition(self.project_id, state.VALIDATION)
        return self.product.validate(self.project_id)

    def specify(self) -> dict:
        spec = self.product.specify(self.project_id, features=E2E_FEATURES)
        self.company.transition(self.project_id, state.PRODUCT_READY)
        return spec

    # ---- Design ----

    def draw(self, hints: list[str] | None = None) -> dict:
        self.company.transition(self.project_id, state.DESIGNING)
        spec = self.design.design(self.project_id, hints)
        self.company.transition(self.project_id, state.DESIGN_READY)
        return spec

    # ---- Engineering ----

    def submit(self) -> str:
        self.company.transition(self.project_id, state.BUILDING)
        return self.engineering.submit(self.project_id)

    def drive_harness(self, run_id: str) -> list[int]:
        """하네스를 규칙대로 끝까지 민다. 게이트를 우회하지 않는다."""
        goal_id = adapter.parse_run_id(run_id)
        conn = harness_db.connect(self.root)
        try:
            task_ids = [row["id"] for row in harness_tasks.goal_tasks(conn, goal_id)]
        finally:
            conn.close()

        for task_id in task_ids:
            ref = str(task_id)
            promoted = promote_governed_review(self.root, task_id)
            assert promoted["task_id"] == task_id
            assert self._harness(["complete", "--task", ref]) == 0
        return task_ids

    def collect(self, run_id: str) -> dict:
        result = self.engineering.collect(self.project_id, run_id)
        self.company.transition(self.project_id, state.BUILD_READY)
        return result

    def _harness(self, argv: list[str]) -> int:
        origin = os.getcwd()
        os.chdir(self.root)
        try:
            sink = io.StringIO()
            with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
                return harness_cli.main(list(argv))
        finally:
            os.chdir(origin)


class E2ETestBase(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        # 하네스 지문은 워크트리 전체를 본다. 상태 DB 가 지문에 섞이면
        # 회사 쪽이 한 줄 쓸 때마다 방금 통과한 검증이 STALE 이 된다.
        self.repo.write(".gitignore", "_workspace/\n")
        self.conn = db.connect(self.repo.root)
        self.addCleanup(self.conn.close)
        self.company = Orchestrator(self.conn)

    def run_for(self, name: str = "링크 저장", observations: dict = None) -> CompanyRun:
        return CompanyRun(
            self.company, self.repo.root, name,
            OBSERVED if observations is None else observations)

    def state_of(self, run: CompanyRun) -> str:
        return self.company.state_of(run.project_id)


# ============================================================ Positive

class PositiveFlowTest(E2ETestBase):
    """Founder Goal 하나가 BUILD_READY 까지 간다. 대역 없이 진짜로."""

    def setUp(self) -> None:
        super().setUp()
        self.run = self.run_for()
        self.brief = self.run.discover()
        self.report = self.run.validate()
        self.product_spec = self.run.specify()
        self.design_spec = self.run.draw(["깔끔하게"])
        self.run_id = self.run.submit()
        self.task_ids = self.run.drive_harness(self.run_id)
        self.result = self.run.collect(self.run_id)

    def test_it_reaches_build_ready(self):
        self.assertEqual(self.state_of(self.run), state.BUILD_READY)

    def test_the_state_moved_in_order(self):
        self.assertEqual(
            [row["to_state"] for row in self.company.history(self.run.project_id)],
            [state.IDEA, state.DISCOVERY, state.VALIDATION, state.PRODUCT_READY,
             state.DESIGNING, state.DESIGN_READY, state.BUILDING,
             state.BUILD_READY],
        )

    def test_every_artifact_is_in_the_company_db(self):
        stored = {a["artifact_type"] for a in
                  self.company.artifacts(self.run.project_id)}
        for artifact_type in (contracts.OPPORTUNITY_BRIEF,
                              contracts.VALIDATION_REPORT,
                              contracts.PRODUCT_SPEC,
                              contracts.DESIGN_SPEC,
                              contracts.ENGINEERING_RESULT):
            with self.subTest(artifact_type=artifact_type):
                self.assertIn(artifact_type, stored)

    def test_every_artifact_carries_the_project_id(self):
        """project_id 가 끊기면 어느 회사의 산출물인지 알 수 없다."""
        for payload in self.company.artifacts(self.run.project_id):
            with self.subTest(artifact=payload["artifact_type"]):
                self.assertEqual(payload["project_id"], self.run.project_id)

    def test_validation_decided_to_continue(self):
        self.assertEqual(self.report["verdict"], "validated")
        self.assertEqual(self.run.product.decide(self.run.project_id), CONTINUE)

    def test_product_spec_traces_into_the_design(self):
        """ProductSpec 의 MVP 범위가 디자인에서 사라지지 않았다."""
        self.assertEqual(self.run.design.dropped_features(self.run.project_id), [])
        chain = self.run.design.trace(self.run.project_id)
        # 추적 사슬의 열쇠는 이름이 아니라 feature_id 다 - 흐름이 그것으로 건다.
        self.assertEqual(
            sorted(chain),
            sorted(item["feature_id"] for item in self.product_spec["features"]))
        for feature, links in chain.items():
            with self.subTest(feature=feature):
                self.assertTrue(links["flows"] and links["screens"]
                                and links["components"] and links["interactions"])

    def test_design_reaches_engineering_input(self):
        request = self.run.engineering.build_request(self.run.project_id)
        acceptance = self.product_spec["acceptance_criteria"]
        # task 는 unit 하나당 하나다. 완료 조건은 requirement 로 전부 실리고,
        # 디자인의 화면·흐름도 requirement 로 전부 내려간다. 화면이 안
        # 실리면 사용자가 볼 것이 안 내려간 것이고, 흐름이 안 실리면 화면은
        # 하나씩 만들어지고 이어지지는 않는다.
        carried = request.carried_requirement_ids()
        for index in range(1, len(acceptance) + 1):
            with self.subTest(criterion=f"c{index}"):
                self.assertIn(f"c{index}", carried)
        self.assertEqual(
            request.screen_ids(),
            tuple(screen["screen_id"]
                  for screen in self.design_spec["screen_specs"]))
        self.assertEqual(
            request.flow_ids(),
            tuple(flow["flow_id"]
                  for flow in self.design_spec["user_flows"]))
        criteria = " ".join(
            c for entry in request.tasks for c in entry["acceptance_criteria"])
        self.assertIn("디자인 제약", criteria)

    def test_the_harness_actually_ran(self):
        """대역이 아니라 진짜 하네스가 돌았는지 하네스 DB 로 확인한다."""
        goal_id = adapter.parse_run_id(self.run_id)
        conn = harness_db.connect(self.repo.root)
        self.addCleanup(conn.close)
        rows = harness_tasks.goal_tasks(conn, goal_id)
        self.assertEqual(len(rows), len(self.task_ids))
        self.assertTrue(all(row["status"] == "COMPLETED" for row in rows))

    def test_engineering_result_links_back(self):
        self.assertEqual(self.result["goal_ref"], self.run_id)
        self.assertTrue(self.result["tests_passed"])
        self.assertEqual(self.result["tasks_completed"], len(self.task_ids))
        refs = {row["external_ref"]
                for row in self.run.engineering.runs(self.run.project_id)}
        self.assertIn(self.run_id, refs)

    def test_every_gate_passed(self):
        results = self.company.gate_history(self.run.project_id)
        self.assertTrue(results)
        self.assertTrue(all(bool(row["ok"]) for row in results))


# ============================================================ Negative

class ValidationFailureTest(E2ETestBase):
    """검증이 서지 않으면 그 다음 부서는 시작되지 않는다."""

    def setUp(self) -> None:
        super().setUp()
        self.run = self.run_for(observations=THIN)
        self.run.discover()
        self.report = self.run.validate()

    def test_the_verdict_is_not_validated(self):
        self.assertEqual(self.report["verdict"], "inconclusive")
        self.assertEqual(
            self.run.product.decide(self.run.project_id), MORE_RESEARCH)

    def test_the_state_stays_in_validation(self):
        self.assertEqual(self.state_of(self.run), state.VALIDATION)

    def test_product_ready_is_blocked(self):
        with self.assertRaises(gates.GateError):
            self.company.transition(self.run.project_id, state.PRODUCT_READY)
        self.assertEqual(self.state_of(self.run), state.VALIDATION)

    def test_design_does_not_start(self):
        """ProductSpec 이 없으면 디자인은 시작할 것이 없다."""
        with self.assertRaises(DesignError):
            self.run.design.draft(self.run.project_id)
        self.assertIsNone(
            self.company.artifact(self.run.project_id, contracts.DESIGN_SPEC))

    def test_engineering_does_not_start(self):
        with self.assertRaises(adapter.AdapterError):
            self.run.engineering.build_request(self.run.project_id)
        self.assertEqual(self.run.engineering.runs(self.run.project_id), [])

    def test_the_failure_is_recorded(self):
        with self.assertRaises(gates.GateError):
            self.company.transition(self.run.project_id, state.PRODUCT_READY)
        blocked = [row for row in self.company.gate_history(self.run.project_id)
                   if not row["ok"]]
        self.assertTrue(blocked)


class DesignFailureTest(E2ETestBase):
    """디자인이 게이트를 넘지 못하면 엔지니어링은 시작되지 않는다."""

    def setUp(self) -> None:
        super().setUp()
        self.run = self.run_for()
        self.run.discover()
        self.run.validate()
        self.run.specify()
        self.company.transition(self.run.project_id, state.DESIGNING)

        # 두 축 중 하나만 무너뜨린다. 하나만 무너져도 통과가 아니다.
        body = self.run.design.draft(self.run.project_id)
        body["accessibility_rules"] = []
        self.company.save_artifact(
            self.run.project_id, contracts.DESIGN_SPEC, **body)

    def test_design_ready_is_blocked(self):
        with self.assertRaises(gates.GateError) as ctx:
            self.company.transition(self.run.project_id, state.DESIGN_READY)
        self.assertIn("[ux]", str(ctx.exception))
        self.assertEqual(self.state_of(self.run), state.DESIGNING)

    def test_engineering_cannot_be_reached(self):
        """BUILDING 으로 갈 수 없으니 엔지니어링에 넘길 수도 없다."""
        with self.assertRaises(gates.GateError):
            self.company.transition(self.run.project_id, state.BUILDING)
        self.assertEqual(self.state_of(self.run), state.DESIGNING)
        self.assertEqual(self.run.engineering.runs(self.run.project_id), [])

    def test_the_product_spec_is_untouched(self):
        before = self.company.artifact(
            self.run.project_id, contracts.PRODUCT_SPEC)
        with self.assertRaises(gates.GateError):
            self.company.transition(self.run.project_id, state.DESIGN_READY)
        self.assertEqual(
            self.company.artifact(self.run.project_id, contracts.PRODUCT_SPEC),
            before)

    def test_fixing_the_design_unblocks_it(self):
        """막힌 뒤에 고치면 이어진다. 상태는 그때 움직인다."""
        with self.assertRaises(gates.GateError):
            self.company.transition(self.run.project_id, state.DESIGN_READY)
        self.run.design.design(self.run.project_id)
        self.company.transition(self.run.project_id, state.DESIGN_READY)
        self.assertEqual(self.state_of(self.run), state.DESIGN_READY)


class EngineeringFailureTest(E2ETestBase):
    """엔지니어링이 끝나지 않으면 BUILD_READY 는 열리지 않는다."""

    def setUp(self) -> None:
        super().setUp()
        self.run = self.run_for()
        self.run.discover()
        self.run.validate()
        self.run.specify()
        self.run.draw()
        # 하네스에 계획만 넣고 **끝까지 밀지 않는다.**
        self.run_id = self.run.submit()

    def test_collect_refuses_an_unfinished_run(self):
        with self.assertRaises(adapter.AdapterError):
            self.run.engineering.collect(self.run.project_id, self.run_id)

    def test_no_engineering_result_is_produced(self):
        with self.assertRaises(adapter.AdapterError):
            self.run.engineering.collect(self.run.project_id, self.run_id)
        self.assertIsNone(self.company.artifact(
            self.run.project_id, contracts.ENGINEERING_RESULT))

    def test_build_ready_is_blocked(self):
        with self.assertRaises(adapter.AdapterError):
            self.run.engineering.collect(self.run.project_id, self.run_id)
        with self.assertRaises(gates.GateError) as ctx:
            self.company.transition(self.run.project_id, state.BUILD_READY)
        self.assertIn(contracts.ENGINEERING_RESULT, str(ctx.exception))
        self.assertEqual(self.state_of(self.run), state.BUILDING)

    def test_the_failure_is_recorded_against_the_run(self):
        with self.assertRaises(adapter.AdapterError):
            self.run.engineering.collect(self.run.project_id, self.run_id)
        failed = [row for row in self.run.engineering.runs(self.run.project_id)
                  if row["status"] == "failed"]
        self.assertEqual(len(failed), 1)
        self.assertEqual(failed[0]["external_ref"], self.run_id)

    def test_finishing_the_work_unblocks_it(self):
        with self.assertRaises(adapter.AdapterError):
            self.run.engineering.collect(self.run.project_id, self.run_id)
        self.run.drive_harness(self.run_id)
        self.run.collect(self.run_id)
        self.assertEqual(self.state_of(self.run), state.BUILD_READY)


# ================================================== 프로젝트 사이 격리

class IsolationTest(E2ETestBase):
    """한 DB 에 여러 프로젝트가 있어도 부서 결과가 섞이지 않는다."""

    def setUp(self) -> None:
        super().setUp()
        self.first = self.run_for("링크 저장")
        self.second = self.run_for("영수증 정리")
        for run in (self.first, self.second):
            run.discover()
            run.validate()
            run.specify()

    def test_artifacts_do_not_leak(self):
        for run in (self.first, self.second):
            with self.subTest(project=run.project_id):
                for payload in self.company.artifacts(run.project_id):
                    self.assertEqual(payload["project_id"], run.project_id)

    def test_one_project_advancing_does_not_move_the_other(self):
        self.first.draw()
        self.assertEqual(self.state_of(self.first), state.DESIGN_READY)
        self.assertEqual(self.state_of(self.second), state.PRODUCT_READY)

    def test_department_runs_are_scoped_to_their_project(self):
        self.first.draw()
        self.assertTrue(self.first.design.runs(self.first.project_id))
        self.assertEqual(self.second.design.runs(self.second.project_id), [])

    def test_engineering_runs_do_not_cross(self):
        self.first.draw()
        run_id = self.first.submit()
        self.assertEqual(
            self.first.engineering.latest_run_id(self.first.project_id), run_id)
        self.assertIsNone(
            self.second.engineering.latest_run_id(self.second.project_id))

    def test_gate_history_is_scoped(self):
        self.first.draw()
        first_states = {row["to_state"]
                        for row in self.company.gate_history(self.first.project_id)}
        second_states = {row["to_state"]
                         for row in self.company.gate_history(self.second.project_id)}
        self.assertIn(state.DESIGN_READY, first_states)
        self.assertNotIn(state.DESIGN_READY, second_states)


# ==================================================== DB 일관성

class ConsistencyTest(E2ETestBase):
    def setUp(self) -> None:
        super().setUp()
        self.run = self.run_for()
        self.run.discover()
        self.run.validate()
        self.run.specify()

    def test_a_blocked_transition_writes_no_transition_row(self):
        before = len(self.company.history(self.run.project_id))
        with self.assertRaises(gates.GateError):
            self.company.transition(self.run.project_id, state.BUILD_READY)
        self.assertEqual(
            len(self.company.history(self.run.project_id)), before)

    def test_a_blocked_transition_still_records_the_gate(self):
        before = len(self.company.gate_history(self.run.project_id))
        with self.assertRaises(gates.GateError):
            self.company.transition(self.run.project_id, state.BUILD_READY)
        self.assertEqual(
            len(self.company.gate_history(self.run.project_id)), before + 1)

    def test_every_transition_starts_where_the_previous_one_ended(self):
        self.run.draw()
        history = self.company.history(self.run.project_id)
        for previous, current in zip(history, history[1:]):
            with self.subTest(to=current["to_state"]):
                self.assertEqual(current["from_state"], previous["to_state"])

    def test_the_final_row_matches_the_project_state(self):
        self.run.draw()
        history = self.company.history(self.run.project_id)
        self.assertEqual(history[-1]["to_state"], self.state_of(self.run))

    def test_a_refused_artifact_leaves_no_row(self):
        before = len(self.company.artifacts(self.run.project_id))
        with self.assertRaises(contracts.ArtifactError):
            self.company.save_artifact(
                self.run.project_id, contracts.DESIGN_SPEC, flows=[])
        self.assertEqual(
            len(self.company.artifacts(self.run.project_id)), before)

    def test_company_state_never_lands_in_the_harness_db(self):
        self.run.draw()
        self.run.submit()
        conn = harness_db.connect(self.repo.root)
        self.addCleanup(conn.close)
        tables = {row["name"] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        for company_table in ("projects", "artifacts", "gate_results",
                              "department_runs", "approvals", "decisions"):
            with self.subTest(table=company_table):
                self.assertNotIn(company_table, tables)


# ==================================================== Run 관찰

class RunReportTest(E2ETestBase):
    def setUp(self) -> None:
        super().setUp()
        self.run = self.run_for()
        self.run.discover()
        self.run.validate()
        self.run.specify()

    def report(self):
        return run_report.build(self.conn, self.run.project_id)

    def test_it_reads_the_stages_in_order(self):
        report = self.report()
        self.assertEqual(
            [stage.to_state for stage in report.stages],
            [state.IDEA, state.DISCOVERY, state.VALIDATION, state.PRODUCT_READY],
        )

    def test_it_measures_how_long_each_stage_took(self):
        """기록의 해상도는 초다. 테스트가 1초 안에 끝나면 0초로 나온다 —
        없는 정밀도를 있는 척하지 않는다."""
        report = self.report()
        self.assertTrue(report.stages)
        for stage in report.stages:
            with self.subTest(stage=stage.to_state):
                self.assertGreaterEqual(stage.seconds, 0)
        self.assertEqual(
            report.duration_seconds, sum(s.seconds for s in report.stages))

    def test_it_counts_artifacts(self):
        report = self.report()
        self.assertEqual(report.artifacts[contracts.PRODUCT_SPEC], 1)
        self.assertGreaterEqual(report.artifact_count, 3)

    def test_it_counts_department_runs(self):
        self.assertIn("product", self.report().department_runs)

    def test_a_clean_run_has_no_failure_point(self):
        report = self.report()
        self.assertIsNone(report.failure_point)
        self.assertEqual(report.retry_count, 0)

    def test_it_names_where_the_run_got_stuck(self):
        with self.assertRaises(gates.GateError):
            self.company.transition(self.run.project_id, state.BUILD_READY)
        report = self.report()
        self.assertIsNotNone(report.failure_point)
        self.assertIn(state.BUILD_READY, report.failure_point)
        self.assertEqual(report.retries[state.BUILD_READY], 1)

    def test_it_counts_retries_until_a_gate_opens(self):
        self.company.transition(self.run.project_id, state.DESIGNING)
        with self.assertRaises(gates.GateError):
            self.company.transition(self.run.project_id, state.DESIGN_READY)
        self.run.design.design(self.run.project_id)
        self.company.transition(self.run.project_id, state.DESIGN_READY)

        report = self.report()
        self.assertEqual(report.retries[state.DESIGN_READY], 1)
        self.assertEqual(
            report.gate_results[state.DESIGN_READY], [False, True])

    def test_the_report_reads_and_never_writes(self):
        """관찰이 상태를 바꾸면 그것은 관찰이 아니다."""
        before = self.state_of(self.run)
        rows = len(self.company.history(self.run.project_id))
        self.report()
        self.report()
        self.assertEqual(self.state_of(self.run), before)
        self.assertEqual(len(self.company.history(self.run.project_id)), rows)

    def test_the_report_is_readable(self):
        text = self.report().report()
        self.assertIn(str(self.run.project_id), text)
        self.assertIn(state.PRODUCT_READY, text)

    def test_an_unknown_project_is_refused(self):
        with self.assertRaises(ValueError):
            run_report.build(self.conn, 9999)


if __name__ == "__main__":
    unittest.main()
