"""Stage C2 — Engineering Adapter.

두 층으로 나눠 본다.

- **단위**: 통제된 가짜 Runner 로 번역과 실패 경로를 빠르게 본다.
- **통합**: 진짜 Engineering Harness 로 한 번 끝까지 돈다. 번역이 맞는지는
  실제 하네스가 그것을 받아들이는지로만 확인할 수 있다.

Product/GTM 과 Design 은 아직 없다. ProductSpec / DesignSpec 은 fixture 다.
"""

from __future__ import annotations

import contextlib
import io
import os
import unittest
from pathlib import Path
from unittest import mock

from company import contracts, db, lifecycle, state
from company.adapters import engineering as adapter
from company.orchestrator import Orchestrator
from harness import cli as harness_cli
from harness import db as harness_db
from harness import states as harness_states
from harness import tasks as harness_tasks
from harness import durable as harness_durable
from harness import governor as harness_governor
from tests.company_fixtures import design_body, feature, insight_for
from tests.governed_review_fixture import promote_governed_review
from tests.support import TempRepo

ROOT = Path(__file__).resolve().parents[1]

#: 임시 저장소에는 이 프로젝트의 harness/ tests/ 가 없다. 기본 build/regression
#: 명령을 쓸 수 없으므로 항상 통과하는 명령을 준다. (tests/test_loop.py 와 같은 방식)
ALWAYS_PASS = "python -c \"import sys; sys.exit(0)\""
VALIDATION = {
    "test_command": ALWAYS_PASS,
    "build_command": ALWAYS_PASS,
    "regression_command": ALWAYS_PASS,
}

ADAPTER_FEATURES = [
    feature("f-track", "주문 조회", "주문이 지금 어디쯤인지 확인한다",
            ["주문 상태를 조회할 수 있다", "지연 시 알림이 간다"]),
]

PRODUCT_FIXTURE = dict(
    problem="주문 상태를 알 수 없다",
    scope=[item["name"] for item in ADAPTER_FEATURES],
    acceptance_criteria=["주문 상태를 조회할 수 있다", "지연 시 알림이 간다"],
    non_goals=["결제 변경"],
    features=[dict(item) for item in ADAPTER_FEATURES],
    insights=insight_for(ADAPTER_FEATURES),
)
#: C4 Design Gate 를 통과하는 DesignSpec. ProductSpec 의 MVP 범위에서
#: 생성되므로 추적 사슬이 끊기지 않는다. `모바일 우선` 은 Adapter 가
#: 제약을 task 로 옮기는지 보기 위해 그대로 둔다.
DESIGN_FIXTURE = design_body(
    ADAPTER_FEATURES, extra_constraints=["모바일 우선"])

#: 근거 충분성 게이트(C3)를 통과하는 Claim. 관측이 있고 출처가 밖이다.
EVIDENCED_CLAIM = contracts.claim(
    "주문 상태 문의가 많다",
    evidence=["문의 20건 중 12건"],
    source="고객지원 티켓",
    confidence=0.6,
)


# ----------------------------------------------------- 통제된 Runner

class FakeRunner:
    """무엇이 들어왔는지 기록하고, 미리 정한 결과를 돌려준다.

    실패를 만들려면 실제 하네스를 실패시켜야 하는데, 그것은 이 테스트가
    보려는 것(번역과 차단)이 아니라 하네스가 이미 보장하는 것이다.
    """

    def __init__(self, outcome: adapter.RunOutcome | None = None) -> None:
        self.submitted: list[adapter.EngineeringRequest] = []
        self.outcome = outcome
        self.next_id = 1
        #: 무엇을 닫으라고 했는지. 재적재가 이전 적재를 닫는지 여기서 본다.
        self.cancelled: list[tuple[str, str]] = []

    def submit(self, request: adapter.EngineeringRequest) -> str:
        self.submitted.append(request)
        run_id = f"{adapter.RUN_ID_PREFIX}{self.next_id}"
        self.next_id += 1
        return run_id

    def cancel(self, engineering_run_id: str, reason: str) -> adapter.CancelOutcome:
        self.cancelled.append((engineering_run_id, reason))
        return adapter.CancelOutcome(
            engineering_run_id=engineering_run_id,
            goal_id=adapter.parse_run_id(engineering_run_id),
            blocked_task_ids=(1,),
            released_unit_ids=("u-fake",),
        )

    def collect(self, engineering_run_id: str) -> adapter.RunOutcome:
        if self.outcome is None:
            raise AssertionError("결과를 정하지 않았다")
        return adapter.RunOutcome(
            engineering_run_id=engineering_run_id,
            completed=self.outcome.completed,
            tasks_total=self.outcome.tasks_total,
            tasks_completed=self.outcome.tasks_completed,
            tests_passed=self.outcome.tests_passed,
            fingerprint=self.outcome.fingerprint,
            detail=self.outcome.detail,
        )


def outcome(completed: bool, total: int = 2, done: int | None = None) -> adapter.RunOutcome:
    done = total if done is None else done
    return adapter.RunOutcome(
        engineering_run_id="",
        completed=completed,
        tasks_total=total,
        tasks_completed=done,
        tests_passed=completed,
        fingerprint="fp-" + ("ok" if completed else "no"),
        detail="" if completed else "미완료 task: #2 FAILED",
    )


class AdapterTestBase(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        self.conn = db.connect(self.repo.root)
        self.addCleanup(self.conn.close)
        self.company = Orchestrator(self.conn)
        self.project_id = self.company.create_project("주문 추적")

    def with_specs(self, **product_overrides) -> None:
        product = dict(PRODUCT_FIXTURE)
        product.update(product_overrides)
        self.company.save_artifact(
            self.project_id, contracts.PRODUCT_SPEC, **product)
        self.company.save_artifact(
            self.project_id, contracts.DESIGN_SPEC, **DESIGN_FIXTURE)

    def reach_building(self) -> None:
        """게이트를 정직하게 통과해 BUILDING 까지 간다."""
        for to_state in (state.DISCOVERY, state.VALIDATION, state.PRODUCT_READY,
                         state.DESIGNING, state.DESIGN_READY, state.BUILDING):
            for artifact_type in self.company.required_for(to_state):
                if self.company.artifact(self.project_id, artifact_type) is None:
                    self.company.save_artifact(
                        self.project_id, artifact_type, **_minimal(artifact_type))
            self.company.transition(self.project_id, to_state)


def _minimal(artifact_type: str) -> dict:
    bodies = {
        contracts.OPPORTUNITY_BRIEF: dict(
            problem="p", segment="s", hypotheses=[EVIDENCED_CLAIM],
            sources=["고객지원 티켓"]),
        contracts.VALIDATION_REPORT: dict(
            hypothesis="h", method="m", evidence=[EVIDENCED_CLAIM],
            verdict="validated"),
        contracts.PRODUCT_SPEC: dict(PRODUCT_FIXTURE),
        contracts.DESIGN_SPEC: dict(DESIGN_FIXTURE),
        contracts.DECISION_RECORD: dict(
            question="q", decision="proceed", rationale="r",
            evidence=[EVIDENCED_CLAIM]),
        contracts.METRICS_SNAPSHOT: dict(
            window="7d", metrics={}, sample_size=1),
    }
    return bodies[artifact_type]


# ============================================================ 번역

class TranslationTest(AdapterTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.runner = FakeRunner()
        self.adapter = adapter.EngineeringAdapter(self.company, self.runner)

    def test_specs_become_a_goal_and_units_that_carry_every_criterion(self):
        """task 는 완료 조건 하나당 하나가 아니라 **unit 하나당 하나**다.

        같은 기능의 완료 조건들은 unit 하나에 함께 실린다. 대신 실리지 않은
        조건이 있으면 안 된다 - 무엇을 만족해야 끝인지는 requirement 로
        요청에 남아야 한다.
        """
        self.with_specs()
        request = self.adapter.build_request(self.project_id)
        criteria = PRODUCT_FIXTURE["acceptance_criteria"]

        self.assertIn(PRODUCT_FIXTURE["problem"], request.goal_title)
        # f-track 기능 하나가 두 조건을 다 갖고 있으므로 첫 unit 이 둘 다 싣는다
        self.assertEqual(list(request.tasks[0]["requirements"]),
                         [f"c{i}" for i in range(1, len(criteria) + 1)])
        # 조건 문자열은 그 unit 의 acceptance criteria 로 한 줄씩 내려간다
        self.assertEqual(
            request.tasks[0]["acceptance_criteria"][:len(criteria)], criteria)
        # 요구는 하나도 빠지지 않는다
        carried = request.carried_requirement_ids()
        for index in range(1, len(criteria) + 1):
            with self.subTest(criterion=f"c{index}"):
                self.assertIn(f"c{index}", carried)

    def test_units_make_fewer_tasks_than_requirements(self):
        """묶였다는 것: task 수 < requirement 수. 실제 숫자로 확인한다."""
        self.with_specs()
        request = self.adapter.build_request(self.project_id)
        carried = request.carried_requirement_ids()

        # fixture: 조건 2 + 화면 2 + 흐름 1 = 요구 5개가 unit 3개로 내려간다
        self.assertEqual(len(carried), 5)
        self.assertEqual(len(request.tasks), 3)
        self.assertLess(len(request.tasks), len(carried))

    def test_design_constraints_ride_along_on_every_task(self):
        self.with_specs()
        request = self.adapter.build_request(self.project_id)
        for entry in request.tasks:
            with self.subTest(objective=entry["objective"]):
                self.assertIn("디자인 제약: 모바일 우선", entry["acceptance_criteria"])

    def test_request_shape_matches_the_harness_plan(self):
        """번역 결과는 하네스가 원래 이해하던 계획 모양이어야 한다."""
        self.with_specs()
        plan = self.adapter.build_request(self.project_id).as_plan()
        self.assertIn("tasks", plan)
        for entry in plan["tasks"]:
            for key in ("ref", "objective", "priority", "acceptance_criteria",
                        "max_attempts", "requirements", "capability", "tier",
                        "depends_on"):
                self.assertIn(key, entry)

    def test_translation_is_deterministic(self):
        """재시도가 다른 요청이 되어 버리면 무엇을 다시 시도한 것인지 모른다.

        화면 task 를 포함한 상태로 본다 - 화면이 섞이지 않은 요청만 같으면
        결정성을 확인한 것이 아니다.
        """
        self.with_specs()
        first = self.adapter.build_request(self.project_id)
        second = self.adapter.build_request(self.project_id)

        self.assertEqual(
            len(first.screen_ids()), len(DESIGN_FIXTURE["screen_specs"]))
        self.assertEqual(first, second)
        self.assertEqual(first.tasks, second.tasks)
        self.assertEqual(first.request_ref, second.request_ref)

    def test_request_ref_follows_the_source_artifacts(self):
        self.with_specs()
        before = self.adapter.build_request(self.project_id).request_ref
        # 새 ProductSpec 이 들어오면 다른 요청이다
        self.company.save_artifact(
            self.project_id, contracts.PRODUCT_SPEC,
            **dict(PRODUCT_FIXTURE, problem="다른 문제"))
        after = self.adapter.build_request(self.project_id)
        self.assertNotEqual(after.request_ref, before)
        self.assertIn("다른 문제", after.goal_title)

    def test_missing_specs_are_refused(self):
        with self.assertRaises(adapter.AdapterError) as ctx:
            self.adapter.build_request(self.project_id)
        self.assertIn(contracts.PRODUCT_SPEC, str(ctx.exception))
        self.assertIn(contracts.DESIGN_SPEC, str(ctx.exception))

    def test_design_spec_alone_is_not_enough(self):
        self.company.save_artifact(
            self.project_id, contracts.DESIGN_SPEC, **DESIGN_FIXTURE)
        with self.assertRaises(adapter.AdapterError):
            self.adapter.build_request(self.project_id)

    def test_empty_acceptance_criteria_is_refused(self):
        """무엇을 만족해야 끝인지 없으면 task 로 옮길 것이 없다."""
        self.with_specs(acceptance_criteria=[])
        with self.assertRaises(adapter.AdapterError) as ctx:
            self.adapter.build_request(self.project_id)
        self.assertIn("acceptance_criteria", str(ctx.exception))


# ============================================== 화면이 task 로 내려간다

def screen(screen_id: str, **overrides) -> dict:
    """DesignSpec 의 화면 명세 하나. 계약(contracts.design.SCREEN)을 지킨다."""
    body = {
        "screen_id": screen_id,
        "purpose": f"{screen_id} 에서 주문을 본다",
        "related_features": ["f-track"],
        "layout": "single-column",
        "components": ["nav-primary", "card-summary"],
        "primary_action": "주문 조회",
        "secondary_actions": ["뒤로"],
        "states": ["default", "loading"],
        "responsive_behavior": "compact 에서 1열, wide 에서 2열",
    }
    body.update(overrides)
    return body


#: v1 DesignSpec. 구조화된 칸이 생기기 전의 기록에는 screen_specs 키 자체가
#: 없다. 계약상 required=False 이므로 지금도 저장되고 읽힌다.
DESIGN_V1 = {
    "flows": ["주문 조회"],
    "screens": ["주문 목록"],
    "constraints": ["모바일 우선"],
}


class _RawCompany:
    """저장 계약을 거치지 않은 기록을 그대로 돌려주는 Company.

    `Orchestrator.artifact()` 는 DB 의 payload 를 **검증 없이** 읽는다. 예전
    스키마로 들어온 행이나 손으로 넣은 행도 그대로 나온다는 뜻이므로,
    번역은 "저장할 때 이미 걸러졌다" 를 가정할 수 없다.
    """

    def __init__(self, product: dict, design: dict) -> None:
        self._payloads = {
            contracts.PRODUCT_SPEC: product,
            contracts.DESIGN_SPEC: design,
        }

    def artifact(self, project_id: int, artifact_type: str):
        return self._payloads.get(artifact_type)


class ScreenTaskTest(AdapterTestBase):
    """DesignSpec 의 화면 하나가 Engineering task 하나로 내려간다.

    내려가지 않으면 화면 명세는 제약 문자열 몇 줄로 압축되어 사라진다.
    """

    CRITERIA = PRODUCT_FIXTURE["acceptance_criteria"]

    def setUp(self) -> None:
        super().setUp()
        self.adapter = adapter.EngineeringAdapter(self.company, FakeRunner())

    def request_with(self, *screens: dict, **design_overrides):
        """주어진 화면 명세로 요청 하나를 만든다.

        흐름은 비운다. fixture 의 흐름은 fixture 의 화면을 가리키므로, 화면을
        갈아 끼우면 그 흐름은 없는 화면을 가리키게 된다. 여기서 보려는 것은
        화면 task 이고, 흐름은 `FlowTaskTest` 가 본다.
        """
        design = dict(DESIGN_FIXTURE, screen_specs=list(screens),
                      user_flows=[])
        design.update(design_overrides)
        self.company.save_artifact(
            self.project_id, contracts.PRODUCT_SPEC, **PRODUCT_FIXTURE)
        self.company.save_artifact(
            self.project_id, contracts.DESIGN_SPEC, **design)
        return self.adapter.build_request(self.project_id)

    def refused(self, *screens: dict) -> str:
        with self.assertRaises(adapter.AdapterError) as ctx:
            self.request_with(*screens)
        return str(ctx.exception)

    def screen_tasks(self, request) -> list:
        """화면 requirement 를 실은 unit task 들. 목록 순서 그대로."""
        return [
            entry for entry in request.tasks
            if any(str(rid).startswith(adapter.SCREEN_REF_PREFIX)
                   for rid in entry["requirements"])
        ]

    def lines(self, entry) -> str:
        return "\n".join(entry["acceptance_criteria"])

    # ---- 붙는 자리와 개수 ----

    def test_screens_of_one_capability_ride_in_one_unit(self):
        """화면은 화면 하나당 task 하나가 아니라 capability 당 unit 하나다.

        대신 어느 화면도 빠지지 않는다 - unit 의 `requirements` 가 화면
        requirement 를 명세 순서 그대로 전부 싣는다.
        """
        request = self.request_with(screen("s-목록"), screen("s-상세"))

        # 조건 unit 하나 + 화면 unit 하나 (모두 f-track capability)
        self.assertEqual(len(request.tasks), 2)
        screen_units = self.screen_tasks(request)
        self.assertEqual(len(screen_units), 1)
        self.assertEqual(list(screen_units[0]["requirements"]),
                         ["s-s-목록", "s-s-상세"])
        self.assertEqual(request.screen_ids(), ("s-목록", "s-상세"))

    def test_every_ref_in_the_request_is_unique(self):
        request = self.request_with(
            screen("목록"), screen("상세"), screen("완료"))
        refs = [entry["ref"] for entry in request.tasks]
        self.assertEqual(len(refs), len(set(refs)))

    def test_depends_on_points_only_at_earlier_refs(self):
        """entry 의 depends_on 은 항상 목록에서 **앞선** ref 만 가리킨다.

        뒤나 자기 자신을 가리키는 의존은 위상 정렬이 깨졌다는 뜻이고, 그런
        목록은 하네스에 순서대로 적재할 수 없다. (하네스 전달은 다음 단계의
        일이고, 여기서는 기록과 순서를 보장한다.)
        """
        request = self.request_with(screen("목록"), screen("상세"))
        refs = [entry["ref"] for entry in request.tasks]
        for position, entry in enumerate(request.tasks):
            with self.subTest(ref=entry["ref"]):
                for depended in entry["depends_on"]:
                    self.assertIn(depended, refs[:position])

    # ---- task 하나가 담는 것 ----

    def test_objective_names_the_screen_and_its_purpose(self):
        """task 하나만 보고 어떤 화면을 만드는지 알 수 있어야 한다."""
        request = self.request_with(screen("목록", purpose="저장한 주문을 훑는다"))
        objective = self.screen_tasks(request)[0]["objective"]
        self.assertIn("목록", objective)
        self.assertIn("저장한 주문을 훑는다", objective)

    def test_screen_task_carries_every_design_decision(self):
        request = self.request_with(screen(
            "목록",
            primary_action="주문 새로고침",
            states=["default", "loading", "empty", "error"],
            responsive_behavior="compact 에서 세로 스택",
            components=["nav-primary", "card-summary", "empty-state"],
        ))
        text = self.lines(self.screen_tasks(request)[0])

        self.assertIn("주문 새로고침", text)
        for name in ("default", "loading", "empty", "error"):
            with self.subTest(state=name):
                self.assertIn(name, text)
        self.assertIn("compact 에서 세로 스택", text)
        for component in ("nav-primary", "card-summary", "empty-state"):
            with self.subTest(component=component):
                self.assertIn(component, text)

    def test_screen_task_also_carries_constraints_and_hints(self):
        """화면 task 만 제약을 못 받으면 그 화면은 시스템 밖에서 만들어진다."""
        request = self.request_with(screen("목록"))
        text = self.lines(self.screen_tasks(request)[0])
        self.assertIn("디자인 제약: 모바일 우선", text)
        self.assertIn("구현 참고: ", text)

    def test_each_state_gets_its_own_line(self):
        """상태를 한 줄에 몰면 어느 상태를 빠뜨렸는지 보이지 않는다."""
        request = self.request_with(
            screen("목록", states=["default", "loading", "empty"]))
        entry = self.screen_tasks(request)[0]
        matched = [line for line in entry["acceptance_criteria"]
                   if "상태를 다룬다" in line]
        self.assertEqual(len(matched), 3)

    # ---- 깨질 만한 입력 ----

    def test_a_design_without_screen_specs_still_translates(self):
        """예전(v1) 기록에는 screen_specs 키 자체가 없다.

        새 번역이 예전 기록을 막으면 안 된다. 완료 조건 요구만 unit 으로
        묶여 내려가고, 화면 requirement 는 하나도 실리지 않는다.
        """
        self.company.save_artifact(
            self.project_id, contracts.PRODUCT_SPEC, **PRODUCT_FIXTURE)
        self.company.save_artifact(
            self.project_id, contracts.DESIGN_SPEC, **DESIGN_V1)
        request = self.adapter.build_request(self.project_id)

        # f-track 기능 하나가 두 조건을 다 가지므로 unit 하나다
        self.assertEqual(len(request.tasks), 1)
        self.assertEqual(list(request.tasks[0]["requirements"]), ["c1", "c2"])
        self.assertEqual(
            request.tasks[0]["acceptance_criteria"],
            [*self.CRITERIA, "디자인 제약: 모바일 우선"])
        self.assertEqual(request.screen_ids(), ())

    def test_an_empty_screen_specs_list_adds_no_screen_unit(self):
        request = self.request_with()
        self.assertEqual(len(request.tasks), 1)
        self.assertEqual(self.screen_tasks(request), [])
        self.assertEqual(
            request.carried_requirement_ids(),
            tuple(f"c{i}" for i in range(1, len(self.CRITERIA) + 1)))

    def test_a_duplicate_screen_id_is_refused(self):
        """ref 가 겹치면 어느 화면의 task 인지 말할 수 없다."""
        message = self.refused(screen("목록"), screen("상세"), screen("목록"))
        self.assertIn("목록", message)
        self.assertIn("[0]", message)
        self.assertIn("[2]", message)

    def test_a_blank_screen_id_is_refused(self):
        message = self.refused(screen("목록"), screen("   "))
        self.assertIn("screen_id", message)
        self.assertIn("[1]", message)

    def test_a_screen_id_that_is_only_whitespace_is_not_a_new_screen(self):
        """공백만 다른 screen_id 는 같은 ref 로 접힌다 - 중복으로 막아야 한다."""
        message = self.refused(screen("목록"), screen(" 목록 "))
        self.assertIn("목록", message)

    def test_a_screen_record_that_is_not_a_record_is_refused(self):
        """저장 계약을 거치지 않은 기록(예전 행/손으로 넣은 행)도 들어온다."""
        company = _RawCompany(
            product=dict(PRODUCT_FIXTURE, artifact_id="a-p"),
            design={"artifact_id": "a-d", "constraints": [],
                    "screen_specs": ["주문 목록"]},
        )
        with self.assertRaises(adapter.AdapterError) as ctx:
            adapter.EngineeringAdapter(company, FakeRunner()).build_request(1)
        self.assertIn("screen_specs[0]", str(ctx.exception))
        self.assertIn("str", str(ctx.exception))

    def test_a_screen_without_a_screen_id_key_is_refused(self):
        company = _RawCompany(
            product=dict(PRODUCT_FIXTURE, artifact_id="a-p"),
            design={"artifact_id": "a-d", "constraints": [],
                    "screen_specs": [{"purpose": "주문을 본다"}]},
        )
        with self.assertRaises(adapter.AdapterError) as ctx:
            adapter.EngineeringAdapter(company, FakeRunner()).build_request(1)
        self.assertIn("screen_id", str(ctx.exception))

    def test_empty_fields_do_not_become_empty_criteria(self):
        """무엇을 만족해야 하는지 말하지 않는 줄은 완료 조건이 아니다."""
        request = self.request_with(screen(
            "목록", primary_action="", states=[], components=[],
            responsive_behavior="세로 스택"))
        entry = self.screen_tasks(request)[0]

        self.assertEqual(len(request.tasks), 2)
        self.assertEqual(
            [line for line in entry["acceptance_criteria"]
             if not line.startswith(("디자인 제약: ", "구현 참고: "))],
            ["화면 목록 의 반응형 동작: 세로 스택"])

    def test_repeated_states_and_components_are_not_repeated_as_criteria(self):
        request = self.request_with(screen(
            "목록", states=["default", "default", "loading"],
            components=["nav-primary", "nav-primary"]))
        lines = self.screen_tasks(request)[0]["acceptance_criteria"]
        self.assertEqual(len(lines), len(set(lines)))
        self.assertEqual(
            sum(1 for line in lines if "default 상태" in line), 1)

    def test_the_same_specs_produce_the_same_screen_tasks(self):
        """재시도가 다른 요청이 되면 무엇을 다시 시도한 것인지 모른다."""
        first = self.request_with(screen("목록"), screen("상세"))
        second = self.adapter.build_request(self.project_id)
        self.assertEqual(first, second)
        self.assertEqual(first.request_ref, second.request_ref)


# ============================================== 흐름이 task 로 내려간다

def flow(flow_id: str, steps: list, **overrides) -> dict:
    """DesignSpec 의 흐름 하나. 계약(contracts.design.FLOW)을 지킨다."""
    body = {
        "flow_id": flow_id,
        "name": f"{flow_id} 흐름",
        "feature_ref": "f-track",
        "user_task": "주문이 지금 어디쯤인지 확인한다",
        "steps": list(steps),
        "happy_path": True,
    }
    body.update(overrides)
    return body


class FlowTaskTest(AdapterTestBase):
    """DesignSpec 의 흐름 하나가 Engineering task 하나로 내려간다.

    화면 task 는 화면 하나가 만들어졌는지만 판정한다. 화면이 다 만들어져도
    이어지지 않으면 사용자는 과업을 끝내지 못하는데, 흐름 task 가 없으면
    그것을 판정할 자리가 없다.
    """

    CRITERIA = PRODUCT_FIXTURE["acceptance_criteria"]
    SCREENS = ["목록", "상세", "완료"]

    def setUp(self) -> None:
        super().setUp()
        self.adapter = adapter.EngineeringAdapter(self.company, FakeRunner())

    def request_with(self, *flows: dict, screens: list | None = None,
                     **design_overrides):
        """주어진 흐름으로 요청 하나를 만든다. 화면은 기본 세 장이다."""
        names = self.SCREENS if screens is None else screens
        design = dict(
            DESIGN_FIXTURE,
            screen_specs=[screen(name) for name in names],
            user_flows=list(flows),
        )
        design.update(design_overrides)
        self.company.save_artifact(
            self.project_id, contracts.PRODUCT_SPEC, **PRODUCT_FIXTURE)
        self.company.save_artifact(
            self.project_id, contracts.DESIGN_SPEC, **design)
        return self.adapter.build_request(self.project_id)

    def refused(self, *flows: dict, **kwargs) -> str:
        with self.assertRaises(adapter.AdapterError) as ctx:
            self.request_with(*flows, **kwargs)
        return str(ctx.exception)

    def screen_tasks(self, request) -> list:
        return [
            entry for entry in request.tasks
            if any(str(rid).startswith(adapter.SCREEN_REF_PREFIX)
                   for rid in entry["requirements"])
        ]

    def flow_tasks(self, request) -> list:
        """흐름 requirement 를 실은 unit task 들. 목록 순서 그대로."""
        return [
            entry for entry in request.tasks
            if any(str(rid).startswith(adapter.FLOW_REF_PREFIX)
                   for rid in entry["requirements"])
        ]

    def lines(self, entry) -> str:
        return "\n".join([entry["objective"], *entry["acceptance_criteria"]])

    # ---- 붙는 자리와 개수 ----

    def test_flows_of_one_capability_ride_in_one_unit_after_the_screens(self):
        request = self.request_with(
            flow("flow-조회", ["목록", "상세"]),
            flow("flow-완료", ["상세", "완료"]),
        )

        # 조건 unit + 화면 unit + 흐름 unit (모두 f-track capability)
        self.assertEqual(len(request.tasks), 3)
        flows = self.flow_tasks(request)
        self.assertEqual(len(flows), 1)
        # 흐름은 명세 순서 그대로 전부 실린다
        self.assertEqual(list(flows[0]["requirements"]),
                         ["f-flow-조회", "f-flow-완료"])
        # 이을 것이 먼저 있어야 한다 - 흐름 unit 은 화면 unit 뒤다
        positions = [request.tasks.index(entry)
                     for entry in self.screen_tasks(request)]
        self.assertLess(max(positions), request.tasks.index(flows[0]))

    def test_the_flow_unit_depends_on_the_screen_unit(self):
        """순서는 약속이 아니라 기록이다 - depends_on 사슬이 화면을 가리킨다."""
        request = self.request_with(
            flow("flow-조회", ["목록", "상세"]),
            flow("flow-완료", ["상세", "완료"]),
        )
        screen_unit = self.screen_tasks(request)[0]
        flow_unit = self.flow_tasks(request)[0]
        self.assertEqual(list(flow_unit["depends_on"]), [screen_unit["ref"]])

    def test_every_ref_in_the_request_is_unique(self):
        request = self.request_with(
            flow("flow-조회", ["목록"] * 1 + ["상세"]),
            flow("flow-완료", ["완료"]),
        )
        refs = [entry["ref"] for entry in request.tasks]
        self.assertEqual(len(refs), len(set(refs)))

    def test_every_depends_on_points_at_an_earlier_ref(self):
        """뒤를 가리키는 의존이 있으면 위상 정렬이 깨진 것이다."""
        request = self.request_with(flow("flow-조회", ["목록", "상세"]))
        refs = [entry["ref"] for entry in request.tasks]
        for position, entry in enumerate(request.tasks):
            with self.subTest(ref=entry["ref"]):
                for depended in entry["depends_on"]:
                    self.assertIn(depended, refs[:position])

    # ---- task 하나가 담는 것 ----

    def test_flow_task_lists_every_step_in_order(self):
        request = self.request_with(
            flow("flow-조회", ["목록", "상세", "완료"]))
        entry = self.flow_tasks(request)[0]
        text = self.lines(entry)

        positions = [text.index(name) for name in ("목록", "상세", "완료")]
        self.assertEqual(positions, sorted(positions))
        steps = [line for line in entry["acceptance_criteria"]
                 if "번째 걸음" in line]
        self.assertEqual(len(steps), 3)
        self.assertEqual(
            [line.rsplit("화면 ", 1)[-1] for line in steps],
            ["목록", "상세", "완료"])

    def test_a_flow_that_returns_to_a_screen_keeps_both_visits(self):
        """돌아오는 걸음을 접으면 흐름이 실제보다 짧아진다."""
        request = self.request_with(flow("flow-재조회", ["목록", "상세", "목록"]))
        steps = [line for line in
                 self.flow_tasks(request)[0]["acceptance_criteria"]
                 if "번째 걸음" in line]
        self.assertEqual(
            [line.rsplit("화면 ", 1)[-1] for line in steps],
            ["목록", "상세", "목록"])

    def test_flow_task_says_which_feature_and_which_user_task(self):
        """task 만 보고 어떤 기능의 어떤 사용자 과업인지 알 수 있어야 한다."""
        request = self.request_with(flow(
            "flow-조회", ["목록", "상세"],
            name="주문 추적 흐름", feature_ref="f-track",
            user_task="주문이 지금 어디쯤인지 확인한다"))
        text = self.lines(self.flow_tasks(request)[0])

        self.assertIn("주문 추적 흐름", text)
        self.assertIn("f-track", text)
        self.assertIn("주문이 지금 어디쯤인지 확인한다", text)

    def test_flow_task_also_carries_constraints_and_hints(self):
        """흐름 task 만 제약을 못 받으면 그 흐름은 시스템 밖에서 만들어진다."""
        request = self.request_with(flow("flow-조회", ["목록", "상세"]))
        text = self.lines(self.flow_tasks(request)[0])
        self.assertIn("디자인 제약: 모바일 우선", text)
        self.assertIn("구현 참고: ", text)

    def test_empty_fields_do_not_become_empty_criteria(self):
        """무엇을 만족해야 하는지 말하지 않는 줄은 완료 조건이 아니다."""
        request = self.request_with(flow(
            "flow-조회", ["목록", "상세"],
            name="", feature_ref="", user_task=""))
        entry = self.flow_tasks(request)[0]
        for line in entry["acceptance_criteria"]:
            with self.subTest(line=line):
                self.assertTrue(line.strip())
        self.assertEqual(
            [line for line in entry["acceptance_criteria"]
             if not line.startswith(("디자인 제약: ", "구현 참고: "))],
            ["흐름 flow-조회 는 화면을 목록 -> 상세 순서로 잇는다",
             "흐름 flow-조회 의 1번째 걸음: 화면 목록",
             "흐름 flow-조회 의 2번째 걸음: 화면 상세"])

    # ---- 깨질 만한 입력 ----

    def test_a_step_pointing_at_a_screen_without_a_spec_is_refused(self):
        """만들어지지 않을 화면을 지나는 흐름은 판정할 수 없다."""
        message = self.refused(
            flow("flow-조회", ["목록", "없는화면"]))
        self.assertIn("없는화면", message)
        self.assertIn("flow-조회", message)

    def test_a_dangling_step_builds_no_request_at_all(self):
        """일부만 옮기면 절반짜리 요청이 하네스에 들어간다."""
        runner = FakeRunner()
        engineering = adapter.EngineeringAdapter(self.company, runner)
        design = dict(
            DESIGN_FIXTURE,
            screen_specs=[screen("목록")],
            user_flows=[flow("flow-조회", ["목록", "없는화면"])],
        )
        self.company.save_artifact(
            self.project_id, contracts.PRODUCT_SPEC, **PRODUCT_FIXTURE)
        self.company.save_artifact(
            self.project_id, contracts.DESIGN_SPEC, **design)

        with self.assertRaises(adapter.AdapterError):
            engineering.submit(self.project_id)
        self.assertEqual(runner.submitted, [])
        self.assertEqual(engineering.runs(self.project_id), [])

    def test_a_flow_without_any_screen_spec_is_refused(self):
        """흐름만 있고 화면 명세가 없으면 이을 화면이 하나도 없다."""
        message = self.refused(flow("flow-조회", ["목록"]), screens=[])
        self.assertIn("목록", message)

    def test_an_empty_user_flows_list_adds_no_flow_unit(self):
        request = self.request_with()
        # 조건 unit + 화면 unit. 흐름 unit 은 없다.
        self.assertEqual(len(request.tasks), 2)
        self.assertEqual(self.flow_tasks(request), [])
        self.assertEqual(
            request.carried_requirement_ids(),
            tuple(f"c{i}" for i in range(1, len(self.CRITERIA) + 1))
            + tuple(f"{adapter.SCREEN_REF_PREFIX}{name}"
                    for name in self.SCREENS))

    def test_a_design_without_user_flows_still_translates(self):
        """예전(v1) 기록에는 user_flows 키 자체가 없다."""
        design = {key: value for key, value in DESIGN_FIXTURE.items()
                  if key != "user_flows"}
        design["screen_specs"] = [screen(name) for name in self.SCREENS]
        self.company.save_artifact(
            self.project_id, contracts.PRODUCT_SPEC, **PRODUCT_FIXTURE)
        self.company.save_artifact(
            self.project_id, contracts.DESIGN_SPEC, **design)
        request = self.adapter.build_request(self.project_id)

        self.assertNotIn("user_flows", design)
        self.assertEqual(len(request.tasks), 2)
        self.assertEqual(self.flow_tasks(request), [])
        self.assertEqual(request.flow_ids(), ())

    def test_an_empty_steps_list_is_refused(self):
        """지나는 화면이 없으면 이을 것이 없다."""
        message = self.refused(flow("flow-빈", []))
        self.assertIn("flow-빈", message)
        self.assertIn("steps", message)

    def test_a_duplicate_flow_id_is_refused(self):
        message = self.refused(
            flow("flow-조회", ["목록"]),
            flow("flow-완료", ["완료"]),
            flow("flow-조회", ["상세"]),
        )
        self.assertIn("flow-조회", message)
        self.assertIn("[0]", message)
        self.assertIn("[2]", message)

    def test_a_flow_id_that_is_only_whitespace_is_not_a_new_flow(self):
        """공백만 다른 flow_id 는 같은 ref 로 접힌다 - 중복으로 막아야 한다."""
        message = self.refused(
            flow("flow-조회", ["목록"]), flow(" flow-조회 ", ["상세"]))
        self.assertIn("flow-조회", message)

    def test_a_blank_flow_id_is_refused(self):
        message = self.refused(
            flow("flow-조회", ["목록"]), flow("   ", ["상세"]))
        self.assertIn("flow_id", message)
        self.assertIn("[1]", message)

    # ---- 저장 계약을 거치지 않은 기록 ----

    def raw_refused(self, **design_overrides) -> str:
        """예전 행/손으로 넣은 행처럼 검증을 거치지 않은 payload."""
        design = {
            "artifact_id": "a-d", "constraints": [],
            "screen_specs": [screen("목록")],
        }
        design.update(design_overrides)
        company = _RawCompany(
            product=dict(PRODUCT_FIXTURE, artifact_id="a-p"), design=design)
        with self.assertRaises(adapter.AdapterError) as ctx:
            adapter.EngineeringAdapter(company, FakeRunner()).build_request(1)
        return str(ctx.exception)

    def test_a_flow_record_that_is_not_a_record_is_refused(self):
        message = self.raw_refused(user_flows=["주문 조회 흐름"])
        self.assertIn("user_flows[0]", message)
        self.assertIn("str", message)

    def test_a_flow_without_a_flow_id_key_is_refused(self):
        message = self.raw_refused(user_flows=[{"steps": ["목록"]}])
        self.assertIn("flow_id", message)

    def test_steps_that_are_not_a_list_are_refused(self):
        """문자열을 그대로 순회하면 글자 하나가 화면이 된다."""
        message = self.raw_refused(
            user_flows=[dict(flow("flow-조회", []), steps="목록")])
        self.assertIn("steps", message)
        self.assertIn("str", message)

    def test_a_step_that_is_not_a_screen_id_is_refused(self):
        for value in (None, "", "   ", {"screen_id": "목록"}):
            with self.subTest(step=value):
                message = self.raw_refused(
                    user_flows=[flow("flow-조회", ["목록", value])])
                self.assertIn("steps[1]", message)

    # ---- 결정성 ----

    def test_the_same_specs_produce_the_same_flow_tasks(self):
        """재시도가 다른 요청이 되면 무엇을 다시 시도한 것인지 모른다."""
        first = self.request_with(
            flow("flow-조회", ["목록", "상세"]),
            flow("flow-완료", ["상세", "완료"]),
        )
        second = self.adapter.build_request(self.project_id)
        self.assertEqual(first.flow_ids(), ("flow-조회", "flow-완료"))
        self.assertEqual(first, second)
        self.assertEqual(first.tasks, second.tasks)
        self.assertEqual(first.request_ref, second.request_ref)


# ======================================= 빠뜨린 채로는 요청이 만들어지지 않는다

class CoverageSelfCheckTest(AdapterTestBase):
    """번역이 화면·흐름을 빠뜨리면 `build_request()` 가 요청을 돌려주지 않는다.

    Project #3 는 화면 21개짜리 DesignSpec 을 화면 task 0개로 적재하고도
    끝까지 돌았다. 번역을 고치는 것만으로는 다음에 또 빠지는 것을 막지
    못한다 - 번역이 다시 바뀔 수 있기 때문이다. 그래서 여기서는 **번역이
    화면을 빠뜨리도록 만들어 놓고** 요청이 만들어지지 않는지 본다.

    통과 케이스만 있으면 자기검사를 통째로 지워도 테스트는 초록이다.
    """

    CRITERIA = PRODUCT_FIXTURE["acceptance_criteria"]
    #: 흐름은 `목록`/`상세` 만 지난다. `설정`/`알림` 은 어느 흐름에도 없으므로
    #: 떨어뜨려도 "없는 화면을 가리키는 흐름" 검사가 먼저 터지지 않는다 -
    #: 여기서 보려는 것은 커버리지 검사 하나다.
    SCREENS = ("목록", "상세", "설정", "알림")
    FLOWS = (("f-조회", ["목록", "상세"]), ("f-되돌아", ["상세", "목록"]))

    def setUp(self) -> None:
        super().setUp()
        self.runner = FakeRunner()
        self.adapter = adapter.EngineeringAdapter(self.company, self.runner)

    def save(self, **design_overrides) -> None:
        design = dict(
            DESIGN_FIXTURE,
            screen_specs=[screen(name) for name in self.SCREENS],
            user_flows=[flow(flow_id, steps) for flow_id, steps in self.FLOWS],
        )
        design.update(design_overrides)
        self.company.save_artifact(
            self.project_id, contracts.PRODUCT_SPEC, **PRODUCT_FIXTURE)
        self.company.save_artifact(
            self.project_id, contracts.DESIGN_SPEC, **design)

    @staticmethod
    def dropping(*requirement_ids: str):
        """번역이 요구 몇 개를 조용히 흘리게 만든다. 다음 회귀의 모양이다.

        entry 의 `requirements` 에서 주어진 id 를 지운다 - unit 으로 묶는
        계산이 요구를 빠뜨렸을 때와 같은 결과다. 요구를 하나도 싣지 않게 된
        entry 는 통째로 사라진다.
        """
        real = adapter._unit_entries

        def broken(*args, **kwargs):
            entries = []
            for entry in real(*args, **kwargs):
                kept = [rid for rid in entry["requirements"]
                        if rid not in requirement_ids]
                if not kept:
                    continue
                entries.append({**entry, "requirements": kept})
            return tuple(entries)

        return mock.patch.object(adapter, "_unit_entries", broken)

    def refused(self, patch) -> str:
        with patch, self.assertRaises(adapter.AdapterError) as ctx:
            self.adapter.build_request(self.project_id)
        return str(ctx.exception)

    # ---- 무엇이 내려갔는지 요청에 물어볼 수 있다 ----

    def test_the_request_names_the_screens_and_flows_that_went_down(self):
        self.save()
        request = self.adapter.build_request(self.project_id)

        self.assertEqual(request.screen_ids(), self.SCREENS)
        self.assertEqual(
            request.flow_ids(), tuple(flow_id for flow_id, _ in self.FLOWS))

    def test_the_ids_come_from_the_carried_requirements_not_from_the_design(self):
        """명세를 다시 읽는 수단이면 번역이 빠뜨린 것을 볼 수 없다.

        같은 명세로 만든 요청이라도 task 가 요구를 싣지 않으면 내려간 화면도
        없다.
        """
        self.save()
        request = self.adapter.build_request(self.project_id)
        without_design_requirements = adapter.EngineeringRequest(
            project_id=request.project_id,
            goal_title=request.goal_title,
            tasks=tuple(
                entry for entry in request.tasks
                if all(str(rid).startswith("c")
                       for rid in entry["requirements"])
            ),
            source_artifacts=request.source_artifacts,
            request_ref=request.request_ref,
        )

        self.assertEqual(request.screen_ids(), self.SCREENS)
        self.assertEqual(without_design_requirements.screen_ids(), ())
        self.assertEqual(without_design_requirements.flow_ids(), ())

    # ---- 빠뜨리면 막힌다 ----

    def test_a_dropped_screen_is_refused_and_named(self):
        self.save()
        message = self.refused(self.dropping("s-알림"))

        self.assertIn("알림", message)
        self.assertIn("screen_id", message)

    def test_every_dropped_screen_is_named_not_just_the_first(self):
        """빠진 것을 하나만 말하면 고치고 다시 돌리기를 반복하게 된다."""
        self.save()
        message = self.refused(self.dropping("s-설정", "s-알림"))

        self.assertIn("설정", message)
        self.assertIn("알림", message)
        self.assertIn("2개", message)

    def test_a_dropped_flow_is_refused_and_named(self):
        self.save()
        message = self.refused(self.dropping("f-f-되돌아"))

        self.assertIn("f-되돌아", message)
        self.assertIn("flow_id", message)

    def test_a_dropped_criterion_is_refused_and_named(self):
        """완료 조건이 어느 unit 에도 실리지 않으면 아무도 판정하지 않는다."""
        self.save()
        message = self.refused(self.dropping("c1"))

        self.assertIn("c1", message)
        self.assertIn(PRODUCT_FIXTURE["acceptance_criteria"][0], message)

    def test_screens_and_flows_are_named_in_the_same_message(self):
        self.save()
        message = self.refused(self.dropping("s-알림", "f-f-되돌아"))

        self.assertIn("알림", message)
        self.assertIn("f-되돌아", message)

    def test_all_screens_dropped_is_refused(self):
        """Project #3 가 실제로 그랬다 - 화면 명세는 있고 화면 task 는 0개.

        흐름을 비우는 이유는 흐름이 없는 화면을 가리키는 검사가 먼저 터지지
        않게 하기 위해서다. 화면만 통째로 빠지는 경우도 막혀야 한다.
        """
        self.save(user_flows=[])
        message = self.refused(
            self.dropping(*(f"s-{name}" for name in self.SCREENS)))

        for name in self.SCREENS:
            with self.subTest(screen_id=name):
                self.assertIn(name, message)

    def test_a_screen_the_translation_silently_skipped_is_named_by_position(self):
        """id 를 읽을 수 없는 기록을 건너뛰어도 그 자리가 누락으로 보여야 한다.

        번역(requirements_from)은 빈 screen_id 를 이미 거부하므로, 여기서는
        커버리지 검사 자체에 "id 없는 기록을 건너뛴 요청"을 직접 들이민다 -
        언젠가 번역이 조용히 건너뛰게 바뀌면 그 자리가 누락으로 보여야 한다.
        """
        raw_design = {"artifact_id": "a-d", "constraints": [],
                      "screen_specs": [screen("목록"), {"screen_id": "  "}]}
        skipped = adapter.EngineeringRequest(
            project_id=1,
            goal_title="t",
            tasks=({"ref": "u1", "objective": "o", "priority": 1,
                    "acceptance_criteria": ["a"], "max_attempts": 3,
                    "requirements": ["s-목록"], "capability": "f-track",
                    "tier": "full", "depends_on": []},),
            source_artifacts=("a-p", "a-d"),
            request_ref="aaaabbbbcccc",
        )
        with self.assertRaises(adapter.AdapterError) as ctx:
            adapter._assert_design_went_down(raw_design, skipped)

        self.assertIn("screen_specs[1]", str(ctx.exception))

    def test_nothing_is_submitted_when_the_check_fires(self):
        """요청이 만들어지지 않으므로 적재도 없다 - 반쯤 내려간 실행은 없다."""
        self.save()
        with self.dropping("s-알림"), \
                self.assertRaises(adapter.AdapterError):
            self.adapter.submit(self.project_id)

        self.assertEqual(self.runner.submitted, [])
        self.assertEqual(self.adapter.runs(self.project_id), [])

    # ---- 예전 기록을 막지 않는다 ----

    def test_a_design_with_no_screens_and_no_flows_passes_the_check(self):
        self.save(screen_specs=[], user_flows=[])
        request = self.adapter.build_request(self.project_id)

        self.assertEqual(request.screen_ids(), ())
        self.assertEqual(request.flow_ids(), ())
        self.assertEqual(
            request.carried_requirement_ids(),
            tuple(f"c{i}" for i in range(1, len(self.CRITERIA) + 1)))

    def test_a_v1_design_without_the_keys_passes_the_check(self):
        """screen_specs 키 자체가 없던 기록도 예전과 똑같이 번역된다."""
        self.company.save_artifact(
            self.project_id, contracts.PRODUCT_SPEC, **PRODUCT_FIXTURE)
        self.company.save_artifact(
            self.project_id, contracts.DESIGN_SPEC, **DESIGN_V1)
        request = self.adapter.build_request(self.project_id)

        self.assertEqual(
            request.carried_requirement_ids(),
            tuple(f"c{i}" for i in range(1, len(self.CRITERIA) + 1)))
        text = " ".join(
            line for entry in request.tasks
            for line in entry["acceptance_criteria"])
        for criterion in self.CRITERIA:
            with self.subTest(criterion=criterion):
                self.assertIn(criterion, text)

    def test_a_full_translation_is_not_disturbed(self):
        """검사는 통과하는 번역을 바꾸지 않는다."""
        self.save()
        request = self.adapter.build_request(self.project_id)

        self.assertEqual(
            len(request.carried_requirement_ids()),
            len(self.CRITERIA) + len(self.SCREENS) + len(self.FLOWS))
        self.assertTrue(request.tasks)


# ==================================================== 실행 / 연결 기록

def note_fields(note: str) -> dict:
    """`request=... tasks=N screens=N flows=N` 을 칸 단위로 읽는다.

    `assertIn("screens=2", note)` 는 `screens=21` 도 통과시킨다. 개수를
    보려는 단언이 개수를 보지 않게 되므로 토큰으로 끊어서 비교한다.
    """
    fields = {}
    for token in (note or "").split():
        key, _, value = token.partition("=")
        fields[key] = value
    return fields


class SubmitTest(AdapterTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.runner = FakeRunner()
        self.adapter = adapter.EngineeringAdapter(self.company, self.runner)
        self.with_specs()

    def test_submit_hands_the_request_to_the_runner(self):
        self.adapter.submit(self.project_id)
        self.assertEqual(len(self.runner.submitted), 1)
        self.assertEqual(self.runner.submitted[0].project_id, self.project_id)

    def test_run_id_is_linked_in_the_company_db(self):
        run_id = self.adapter.submit(self.project_id)
        rows = self.adapter.runs(self.project_id)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["external_ref"], run_id)
        self.assertEqual(rows[0]["department"], "engineering")
        self.assertEqual(rows[0]["status"], "submitted")

    def test_submitting_does_not_move_the_state(self):
        before = self.company.state_of(self.project_id)
        self.adapter.submit(self.project_id)
        self.assertEqual(self.company.state_of(self.project_id), before)

    def test_retries_share_the_request_ref_but_not_the_run_id(self):
        """같은 요청의 재시도인지 다른 요청인지 기록만 보고 알 수 있어야 한다."""
        first = self.adapter.submit(self.project_id)
        second = self.adapter.submit(self.project_id)
        self.assertNotEqual(first, second)

        rows = self.adapter.runs(self.project_id)
        refs = {row["note"].split()[0] for row in rows
                if row["status"] == adapter.SUBMITTED}
        self.assertEqual(len(refs), 1, refs)

        # 재적재는 이전 적재를 **닫고 나서** 연다. 그 사실도 기록에 있어야
        # 한다 — 없으면 두 실행이 함께 열려 있었는지 알 수 없다 (F-18).
        cancelled = [row for row in rows if row["status"] == adapter.CANCELLED]
        self.assertEqual([row["external_ref"] for row in cancelled], [first])
        self.assertIn(f"superseded_by={second}", cancelled[0]["note"])

    # ---- 기록만 보고 무엇이 얼마나 내려갔는지 말할 수 있다 ----

    def test_the_note_counts_the_screens_and_flows_that_went_down(self):
        """`tasks=` 만으로는 화면 0개짜리 적재와 화면 21개짜리가 같아 보인다.

        Project #3 가 정확히 그 모양이었다. 개수가 note 에 남지 않으면
        기록을 아무리 뒤져도 화면이 통째로 빠진 것을 말할 수 없다.
        """
        design = self.company.artifact(self.project_id, contracts.DESIGN_SPEC)
        screens = len(design["screen_specs"])
        flows = len(design["user_flows"])
        self.assertTrue(screens and flows, (screens, flows))

        self.adapter.submit(self.project_id)
        note = self.adapter.runs(self.project_id)[-1]["note"]
        fields = note_fields(note)

        self.assertEqual(fields.get("screens"), str(screens), note)
        self.assertEqual(fields.get("flows"), str(flows), note)
        self.assertEqual(fields.get("tasks"),
                         str(len(self.runner.submitted[0].tasks)), note)

    def test_the_note_keeps_request_as_its_first_token(self):
        """칸이 뒤에 붙어도 재시도 판정이 읽는 자리는 밀리지 않는다."""
        self.adapter.submit(self.project_id)
        note = self.adapter.runs(self.project_id)[-1]["note"]

        self.assertTrue(note.split()[0].startswith("request="), note)

    def test_the_note_records_which_specs_went_down(self):
        """적재에 쓴 ProductSpec/DesignSpec 은 기록만 보고 말할 수 있어야 한다.

        collect 시점에는 명세가 이미 개정됐을 수 있다. 적재 시점에 실제로
        쓴 명세는 이 `sources=` 칸이 유일한 근거다.
        """
        sources = [
            self.company.artifact(self.project_id, kind)["artifact_id"]
            for kind in (contracts.PRODUCT_SPEC, contracts.DESIGN_SPEC)
        ]
        self.adapter.submit(self.project_id)
        note = self.adapter.runs(self.project_id)[-1]["note"]

        self.assertEqual(note_fields(note).get("sources"),
                         ",".join(sources), note)
        # 칸이 하나 늘어도 재시도 판정이 읽는 첫 토큰은 그대로다.
        self.assertTrue(note.split()[0].startswith("request="), note)

    def test_a_run_with_no_screens_is_recorded_as_screens_0_flows_0(self):
        """화면 칸이 없던 예전 기록(v1)은 그대로 적재되되 0 으로 남는다."""
        old = self.company.create_project("v1 기록")
        self.company.save_artifact(old, contracts.PRODUCT_SPEC, **PRODUCT_FIXTURE)
        self.company.save_artifact(old, contracts.DESIGN_SPEC, **DESIGN_V1)

        self.adapter.submit(old)
        fields = note_fields(self.adapter.runs(old)[-1]["note"])

        self.assertEqual(fields.get("screens"), "0")
        self.assertEqual(fields.get("flows"), "0")

    def test_the_two_runs_are_told_apart_by_the_record_alone(self):
        """같은 기록을 보고 화면이 내려간 적재와 아닌 적재가 달라야 한다."""
        old = self.company.create_project("v1 기록")
        self.company.save_artifact(old, contracts.PRODUCT_SPEC, **PRODUCT_FIXTURE)
        self.company.save_artifact(old, contracts.DESIGN_SPEC, **DESIGN_V1)
        self.adapter.submit(self.project_id)
        self.adapter.submit(old)

        with_screens = note_fields(self.adapter.runs(self.project_id)[-1]["note"])
        without = note_fields(self.adapter.runs(old)[-1]["note"])

        self.assertNotEqual(with_screens.get("screens"), without.get("screens"))
        self.assertNotEqual(with_screens.get("flows"), without.get("flows"))

    def test_latest_run_id_is_the_most_recent(self):
        self.adapter.submit(self.project_id)
        second = self.adapter.submit(self.project_id)
        self.assertEqual(self.adapter.latest_run_id(self.project_id), second)

    def test_unknown_run_id_is_refused(self):
        for bad in ("", "goal:1", "harness:goal:", "harness:goal:x"):
            with self.subTest(run_id=bad), self.assertRaises(adapter.AdapterError):
                adapter.parse_run_id(bad)


# ================================== 적재 기록 한 줄을 사람에게 보여주는 자리

class SubmissionNoteTest(AdapterTestBase):
    """`lifecycle.submission_note()` 는 **기록에 남은 것만** 돌려준다.

    사람에게 보여줄 숫자를 여기서 다시 세면, 화면이 빠진 적재에도 명세를
    다시 읽어 그럴듯한 숫자를 보여줄 수 있게 된다. 그래서 이 함수는
    submit 이 남긴 행을 고르는 일만 한다 - 어느 행을 고르는지가 전부다.
    """

    def setUp(self) -> None:
        super().setUp()
        self.runner = FakeRunner()
        self.adapter = adapter.EngineeringAdapter(self.company, self.runner)
        self.with_specs()

    def test_it_returns_the_note_submit_left(self):
        run_id = self.adapter.submit(self.project_id)
        note = lifecycle.submission_note(self.conn, self.project_id, run_id)

        self.assertEqual(note, self.adapter.runs(self.project_id)[-1]["note"])
        self.assertIn("screens", note_fields(note))
        self.assertIn("flows", note_fields(note))

    def test_an_unknown_run_id_has_no_note(self):
        self.adapter.submit(self.project_id)
        for bad in ("", "harness:goal:9999"):
            with self.subTest(run_id=bad):
                self.assertEqual(
                    lifecycle.submission_note(self.conn, self.project_id, bad), "")

    def test_a_run_of_another_project_has_no_note(self):
        run_id = self.adapter.submit(self.project_id)
        other = self.company.create_project("남의 프로젝트")

        self.assertEqual(lifecycle.submission_note(self.conn, other, run_id), "")

    def test_the_collected_row_is_not_the_submission_note(self):
        """collect 도 같은 run_id 로 행을 남긴다. 적재 때 남긴 줄을 골라야 한다."""
        run_id = self.adapter.submit(self.project_id)
        submitted = self.adapter.runs(self.project_id)[-1]["note"]
        db.record_department_run(
            self.conn, self.project_id, adapter.DEPARTMENT,
            self.company.state_of(self.project_id), adapter.COLLECTED,
            note="run=collected tasks=0 screens=0 flows=0",
            external_ref=run_id,
        )

        note = lifecycle.submission_note(self.conn, self.project_id, run_id)

        self.assertEqual(note, submitted)
        self.assertNotIn("collected", note)

    def test_a_failed_row_is_not_the_submission_note(self):
        """실패 기록만 있는 실행에는 적재 기록이 없다."""
        db.record_department_run(
            self.conn, self.project_id, adapter.DEPARTMENT,
            self.company.state_of(self.project_id), adapter.FAILED,
            note="run=failed", external_ref="harness:goal:77",
        )

        self.assertEqual(
            lifecycle.submission_note(self.conn, self.project_id,
                                      "harness:goal:77"), "")


# ============================================== 결과 -> EngineeringResult

class CollectTest(AdapterTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.with_specs()
        self.reach_building()

    def build(self, run_outcome: adapter.RunOutcome) -> None:
        self.runner = FakeRunner(run_outcome)
        self.adapter = adapter.EngineeringAdapter(self.company, self.runner)

    def test_success_becomes_an_engineering_result(self):
        self.build(outcome(completed=True))
        run_id = self.adapter.submit(self.project_id)
        artifact = self.adapter.collect(self.project_id, run_id)

        self.assertEqual(artifact["artifact_type"], contracts.ENGINEERING_RESULT)
        self.assertEqual(artifact["goal_ref"], run_id)
        self.assertEqual(artifact["tasks_completed"], 2)
        self.assertTrue(artifact["tests_passed"])
        self.assertEqual(contracts.problems(artifact), [])

    def test_result_is_readable_from_the_company_store(self):
        self.build(outcome(completed=True))
        run_id = self.adapter.submit(self.project_id)
        self.adapter.collect(self.project_id, run_id)
        stored = self.company.artifact(
            self.project_id, contracts.ENGINEERING_RESULT)
        self.assertEqual(stored["goal_ref"], run_id)

    def test_success_is_recorded_as_a_department_run(self):
        self.build(outcome(completed=True))
        run_id = self.adapter.submit(self.project_id)
        self.adapter.collect(self.project_id, run_id)
        statuses = [row["status"] for row in self.adapter.runs(self.project_id)]
        self.assertEqual(statuses, ["submitted", "ok"])

    def test_gate_opens_after_a_successful_collect(self):
        self.build(outcome(completed=True))
        run_id = self.adapter.submit(self.project_id)
        self.adapter.collect(self.project_id, run_id)

        self.company.transition(self.project_id, state.BUILD_READY)
        self.assertEqual(
            self.company.state_of(self.project_id), state.BUILD_READY)

    # ---- 실패 경로 ----

    def test_incomplete_run_produces_no_artifact(self):
        self.build(outcome(completed=False, total=2, done=1))
        run_id = self.adapter.submit(self.project_id)
        with self.assertRaises(adapter.AdapterError) as ctx:
            self.adapter.collect(self.project_id, run_id)
        self.assertIn("1/2", str(ctx.exception))
        self.assertIsNone(
            self.company.artifact(self.project_id, contracts.ENGINEERING_RESULT))

    def test_failure_blocks_build_ready(self):
        self.build(outcome(completed=False, total=2, done=1))
        run_id = self.adapter.submit(self.project_id)
        with self.assertRaises(adapter.AdapterError):
            self.adapter.collect(self.project_id, run_id)

        from company import gates
        with self.assertRaises(gates.GateError) as ctx:
            self.company.transition(self.project_id, state.BUILD_READY)
        self.assertIn(contracts.ENGINEERING_RESULT, str(ctx.exception))
        self.assertEqual(self.company.state_of(self.project_id), state.BUILDING)

    def test_failure_is_recorded_with_the_run_id(self):
        self.build(outcome(completed=False, total=2, done=0))
        run_id = self.adapter.submit(self.project_id)
        with self.assertRaises(adapter.AdapterError):
            self.adapter.collect(self.project_id, run_id)

        failed = [row for row in self.adapter.runs(self.project_id)
                  if row["status"] == "failed"]
        self.assertEqual(len(failed), 1)
        self.assertEqual(failed[0]["external_ref"], run_id)
        self.assertIn("미완료", failed[0]["note"])

    def test_retry_after_failure_reaches_build_ready(self):
        """실패 -> 재시도 -> 성공. 상태는 성공한 뒤에만 움직인다."""
        self.build(outcome(completed=False, total=2, done=1))
        first = self.adapter.submit(self.project_id)
        with self.assertRaises(adapter.AdapterError):
            self.adapter.collect(self.project_id, first)
        self.assertEqual(self.company.state_of(self.project_id), state.BUILDING)

        self.runner.outcome = outcome(completed=True)
        second = self.adapter.submit(self.project_id)
        artifact = self.adapter.collect(self.project_id, second)
        self.assertEqual(artifact["goal_ref"], second)

        self.company.transition(self.project_id, state.BUILD_READY)
        self.assertEqual(
            self.company.state_of(self.project_id), state.BUILD_READY)

        statuses = [row["status"] for row in self.adapter.runs(self.project_id)]
        # 재적재가 이전 적재를 먼저 닫으므로 `cancelled` 한 줄이 사이에 들어온다
        # (F-18: 닫지 않으면 접힌 실행이 하네스의 실행 자리를 계속 쥔다).
        self.assertEqual(
            statuses, ["submitted", "failed", "cancelled", "submitted", "ok"])


# ======================================= 결과의 lineage — 어느 명세였나

class CollectLineageTest(AdapterTestBase):
    """EngineeringResult 는 어느 명세로부터 나왔는지 스스로 말해야 한다.

    핵심은 시점이다 - collect 때 최신 명세를 다시 읽어 채우면, 적재 후에
    명세가 개정된 경우 lineage 가 거짓말을 한다. 그래서 submit 이
    `department_runs.note` 에 남긴 기록에서만 읽는다.
    """

    def setUp(self) -> None:
        super().setUp()
        self.with_specs()
        self.reach_building()
        self.runner = FakeRunner(outcome(completed=True))
        self.adapter = adapter.EngineeringAdapter(self.company, self.runner)

    def spec_ids(self) -> list[str]:
        return [
            self.company.artifact(self.project_id, kind)["artifact_id"]
            for kind in (contracts.PRODUCT_SPEC, contracts.DESIGN_SPEC)
        ]

    def submit_note(self, run_id: str) -> str:
        rows = [row for row in self.adapter.runs(self.project_id)
                if row["status"] == adapter.SUBMITTED
                and row["external_ref"] == run_id]
        return rows[-1]["note"]

    def test_the_result_names_its_sources_and_request(self):
        sources = self.spec_ids()
        run_id = self.adapter.submit(self.project_id)
        artifact = self.adapter.collect(self.project_id, run_id)

        self.assertEqual(artifact["source_artifacts"], sources)
        # request_ref 는 같은 실행의 적재 기록 첫 토큰과 정확히 같다.
        self.assertEqual("request=" + artifact["request_ref"],
                         self.submit_note(run_id).split()[0])
        self.assertEqual(len(artifact["request_ref"]), 12)
        self.assertEqual(contracts.problems(artifact), [])

    def test_lineage_points_at_the_submit_time_specs_not_the_latest(self):
        """적재 후 명세가 개정되면 최신 명세의 지문은 note 와 달라진다.

        그때 결과가 최신 쪽을 가리키면 lineage 가 거짓말이다. request_ref 가
        최신 지문과 **다르고** note 첫 토큰과 같아야, collect 가 다시 계산해
        채우는 회귀를 이 테스트가 잡는다.
        """
        old_sources = self.spec_ids()
        run_id = self.adapter.submit(self.project_id)
        note = self.submit_note(run_id)

        self.with_specs(problem="개정된 문제")  # 두 명세 모두 새 판이 저장된다
        latest_sources = self.spec_ids()
        self.assertNotEqual(old_sources, latest_sources)

        artifact = self.adapter.collect(self.project_id, run_id)

        self.assertEqual(artifact["source_artifacts"], old_sources)
        self.assertNotEqual(artifact["source_artifacts"], latest_sources)
        self.assertEqual("request=" + artifact["request_ref"], note.split()[0])
        self.assertNotEqual(
            artifact["request_ref"],
            adapter._request_ref(tuple(latest_sources)))

    def test_request_ref_is_read_from_the_record_not_recomputed(self):
        """기록과 다른 값이 결과에 들어갈 길이 없어야 한다.

        적재 기록의 첫 토큰을 다른 값으로 바꿔 두면 결과도 그 값을 말해야
        한다 - 명세에서 다시 계산해 채운다면 이 테스트가 잡는다.
        (임시 저장소의 기록이다. 운영 기록을 고치는 것이 아니다.)
        """
        run_id = self.adapter.submit(self.project_id)
        self.conn.execute(
            "UPDATE department_runs SET note = ?"
            " WHERE external_ref = ? AND status = ?",
            ("request=aaaabbbbcccc tasks=2 screens=2 flows=1",
             run_id, adapter.SUBMITTED))
        self.conn.commit()

        artifact = self.adapter.collect(self.project_id, run_id)

        self.assertEqual(artifact["request_ref"], "aaaabbbbcccc")
        # 이 기록에는 sources= 가 없다. 지어내지 않는다.
        self.assertNotIn("source_artifacts", artifact)

    def test_an_old_record_without_sources_stays_empty(self):
        """sources= 칸이 없던 예전 적재 기록에서 lineage 를 지어내지 않는다."""
        run_id = "harness:goal:77"
        db.record_department_run(
            self.conn, self.project_id, adapter.DEPARTMENT,
            self.company.state_of(self.project_id), adapter.SUBMITTED,
            note="request=abcdefabcdef tasks=2 screens=0 flows=0",
            external_ref=run_id)

        artifact = self.adapter.collect(self.project_id, run_id)

        self.assertNotIn("source_artifacts", artifact)
        # request= 는 기록에 있으므로 그 값 그대로 옮긴다.
        self.assertEqual(artifact["request_ref"], "abcdefabcdef")
        self.assertEqual(contracts.problems(artifact), [])

    def test_a_record_with_no_tokens_fills_nothing(self):
        """토큰이 하나도 없는 기록이면 두 칸 다 비운다 - 선택 필드라 유효하다."""
        run_id = "harness:goal:78"
        db.record_department_run(
            self.conn, self.project_id, adapter.DEPARTMENT,
            self.company.state_of(self.project_id), adapter.SUBMITTED,
            note="legacy", external_ref=run_id)

        artifact = self.adapter.collect(self.project_id, run_id)

        self.assertNotIn("source_artifacts", artifact)
        self.assertNotIn("request_ref", artifact)
        self.assertEqual(contracts.problems(artifact), [])


# ================================================== 통합 (진짜 하네스)

class RealHarnessIntegrationTest(AdapterTestBase):
    """Adapter 를 진짜 Engineering Harness 에 연결해 한 번 끝까지 돈다.

    번역이 맞는지는 하네스가 실제로 그것을 받아들이는지로만 알 수 있다.
    가짜 Runner 는 우리가 상상한 모양만 확인해 준다.
    """

    def setUp(self) -> None:
        super().setUp()
        self.repo.write(".gitignore", "_workspace/\n")
        self.runner = adapter.HarnessRunner(self.repo.root, validation=VALIDATION)
        self.adapter = adapter.EngineeringAdapter(self.company, self.runner)
        self.with_specs()
        self.reach_building()

    def harness_conn(self):
        return harness_db.connect(self.repo.root)

    def run_harness_cli(self, *argv: str) -> int:
        """하네스 CLI 는 cwd 기준으로 저장소를 찾는다."""
        origin = os.getcwd()
        os.chdir(self.repo.root)
        try:
            sink = io.StringIO()
            with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
                return harness_cli.main(list(argv))
        finally:
            os.chdir(origin)

    def drive_to_completed(self, goal_id: int) -> None:
        """하네스를 규칙대로 끝까지 민다. 게이트를 우회하지 않는다."""
        conn = self.harness_conn()
        try:
            task_ids = [row["id"] for row in harness_tasks.goal_tasks(conn, goal_id)]
        finally:
            conn.close()

        for task_id in task_ids:
            ref = str(task_id)
            promoted = promote_governed_review(self.repo.root, task_id)
            self.assertEqual(promoted["task_id"], task_id)
            self.assertEqual(self.run_harness_cli("complete", "--task", ref), 0)

    def test_submit_creates_a_real_goal_and_tasks(self):
        """하네스에 **실제로 실린 것**으로 확인한다.

        요청 모양만 맞고 적재에서 빠지면 소용없다. unit 하나가 task 하나로
        내려가고, 완료 조건 문자열은 그 task 의 acceptance criteria 에 그대로
        실려 있어야 한다.
        """
        run_id = self.adapter.submit(self.project_id)
        goal_id = adapter.parse_run_id(run_id)

        conn = self.harness_conn()
        self.addCleanup(conn.close)
        goal = harness_db.get_goal(conn, goal_id)
        self.assertIsNotNone(goal)
        self.assertIn(PRODUCT_FIXTURE["problem"], goal["title"])

        request = self.adapter.build_request(self.project_id)
        self.assertTrue(request.screen_ids() and request.flow_ids())

        rows = harness_tasks.goal_tasks(conn, goal_id)
        # unit 하나당 task 하나, 요청의 목록 순서(bundle 위상 정렬) 그대로다.
        self.assertEqual(
            [row["objective"] for row in rows],
            [entry["objective"] for entry in request.tasks],
        )
        # 완료 조건 문자열이 하네스까지 내려가지 않으면 무엇을 만족해야
        # 끝인지가 사라진 것이다.
        loaded = " ".join(str(row["acceptance_criteria"]) for row in rows)
        for criterion in PRODUCT_FIXTURE["acceptance_criteria"]:
            with self.subTest(criterion=criterion):
                self.assertIn(criterion, loaded)
        # 화면·흐름의 id 도 실제로 실린 task 안에 있어야 한다.
        for screen_spec in DESIGN_FIXTURE["screen_specs"]:
            with self.subTest(screen=screen_spec["screen_id"]):
                self.assertIn(screen_spec["screen_id"], loaded)
        for flow_spec in DESIGN_FIXTURE["user_flows"]:
            with self.subTest(flow=flow_spec["flow_id"]):
                self.assertIn(flow_spec["flow_id"], loaded)
        # 계획이 적재되면 의존성 없는 task 만 READY 가 된다. 의존이 있는
        # task 는 선행이 COMPLETED 될 때까지 PLANNED 로 기다린다.
        for entry, row in zip(request.tasks, rows):
            expected = (harness_states.PLANNED if entry["depends_on"]
                        else harness_states.READY)
            with self.subTest(ref=entry["ref"]):
                self.assertEqual(row["status"], expected)

    def test_depends_on_lands_in_the_harness_task_deps_table(self):
        """entry 의 depends_on 이 하네스 `task_deps` 행으로 실제로 실린다.

        요청 모양에만 있고 적재에서 빠지면 순서는 장식이다 - 하네스는 모든
        task 를 동시에 READY 로 열고, 선행 없이 뒤 task 부터 착수할 수 있다.
        """
        run_id = self.adapter.submit(self.project_id)
        goal_id = adapter.parse_run_id(run_id)
        request = self.adapter.build_request(self.project_id)

        conn = self.harness_conn()
        self.addCleanup(conn.close)
        rows = harness_tasks.goal_tasks(conn, goal_id)
        # 적재 순서는 요청 순서 그대로다 (위의 objective 비교가 그 근거).
        id_of = {entry["ref"]: row["id"]
                 for entry, row in zip(request.tasks, rows)}
        expected = {
            (id_of[entry["ref"]], id_of[dep])
            for entry in request.tasks
            for dep in entry["depends_on"]
        }
        self.assertTrue(expected, "fixture 에 의존이 하나도 없다 - 검사가 공전한다")

        stored = {
            (row["task_id"], row["depends_on"])
            for row in conn.execute(
                "SELECT task_id, depends_on FROM task_deps"
                " WHERE task_id IN (SELECT id FROM tasks WHERE goal_id = ?)",
                (goal_id,),
            )
        }
        self.assertEqual(stored, expected)

    def test_a_dependent_task_waits_planned_until_its_predecessor_completes(self):
        """의존이 있는 task 는 PLANNED 로 기다리다가, 선행 task 가 규칙대로
        COMPLETED 되면 하네스가 READY 로 올린다. 진짜 하네스로 확인한다."""
        run_id = self.adapter.submit(self.project_id)
        goal_id = adapter.parse_run_id(run_id)

        conn = self.harness_conn()
        self.addCleanup(conn.close)
        rows = harness_tasks.goal_tasks(conn, goal_id)
        dependent = next(
            row for row in rows if harness_tasks.dependencies(conn, row["id"]))
        self.assertEqual(dependent["status"], harness_states.PLANNED)

        # 선행 task 들(전부 목록에서 앞선 id)을 게이트를 우회하지 않고 끝낸다.
        last_dep = max(harness_tasks.dependencies(conn, dependent["id"]))
        for row in rows:
            if row["id"] > last_dep:
                break
            ref = str(row["id"])
            promoted = promote_governed_review(self.repo.root, row["id"])
            self.assertEqual(promoted["task_id"], row["id"])
            self.assertEqual(self.run_harness_cli("complete", "--task", ref), 0)

        promoted = harness_db.get_task(conn, dependent["id"])
        self.assertEqual(promoted["status"], harness_states.READY)

    def test_unfinished_work_blocks_build_ready(self):
        run_id = self.adapter.submit(self.project_id)
        with self.assertRaises(adapter.AdapterError):
            self.adapter.collect(self.project_id, run_id)

        from company import gates
        with self.assertRaises(gates.GateError):
            self.company.transition(self.project_id, state.BUILD_READY)
        self.assertEqual(self.company.state_of(self.project_id), state.BUILDING)

    def test_full_path_from_specs_to_build_ready(self):
        run_id = self.adapter.submit(self.project_id)
        self.drive_to_completed(adapter.parse_run_id(run_id))

        artifact = self.adapter.collect(self.project_id, run_id)
        self.assertEqual(artifact["goal_ref"], run_id)
        # unit task 를 **전부** 끝내야 결과가 나온다.
        self.assertEqual(
            artifact["tasks_completed"],
            len(self.adapter.build_request(self.project_id).tasks))
        self.assertTrue(artifact["tests_passed"])
        self.assertTrue(artifact["fingerprint"])

        self.company.transition(self.project_id, state.BUILD_READY)
        self.assertEqual(
            self.company.state_of(self.project_id), state.BUILD_READY)

    def test_harness_state_stays_in_the_harness_db(self):
        """Company 개념이 하네스 안으로 새어 들어가지 않는다."""
        self.adapter.submit(self.project_id)
        conn = self.harness_conn()
        self.addCleanup(conn.close)
        tables = {
            row["name"] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        for company_table in ("projects", "artifacts", "gate_results",
                              "department_runs", "approvals"):
            self.assertNotIn(company_table, tables)


# ------------------------------------------- 적재 전 의존 판정 (fail-closed)

def plan_entry(ref: str, depends_on: list | None = None,
               tier: str = "targeted") -> dict:
    """HarnessRunner 에 직접 넣는 손제작 entry. `_unit_entries()` 와 같은 모양."""
    return {
        "ref": ref,
        "objective": f"{ref} 을 만든다",
        "priority": 1,
        "acceptance_criteria": [f"{ref} 이 동작한다"],
        "max_attempts": 3,
        "requirements": [],
        "capability": "f-x",
        "tier": tier,
        "depends_on": list(depends_on or []),
    }


class SubmitDependencyGuardTest(AdapterTestBase):
    """depends_on 이 성립하지 않는 요청은 **적재 전에** 통째로 거부된다.

    번역(`build_request`)은 앞선 ref 만 가리키게 만들지만, Runner 는 번역을
    믿지 않는다 - 반쯤 실린 goal 은 영원히 완료되지 않는 기록으로 남는다.
    """

    def setUp(self) -> None:
        super().setUp()
        self.runner = adapter.HarnessRunner(self.repo.root, validation=VALIDATION)

    def request_of(self, *entries: dict) -> adapter.EngineeringRequest:
        return adapter.EngineeringRequest(
            project_id=self.project_id,
            goal_title="의존 판정",
            tasks=tuple(entries),
            source_artifacts=(),
            request_ref="deadbeef0000",
        )

    def refused(self, *entries: dict) -> str:
        with self.assertRaises(adapter.AdapterError) as ctx:
            self.runner.submit(self.request_of(*entries))
        return str(ctx.exception)

    def harness_goal_count(self) -> int:
        conn = harness_db.connect(self.repo.root)
        try:
            return conn.execute("SELECT COUNT(*) AS n FROM goals").fetchone()["n"]
        finally:
            conn.close()

    def test_an_unknown_ref_is_refused_and_named(self):
        message = self.refused(
            plan_entry("u1"), plan_entry("u2", depends_on=["u9"]))
        self.assertIn("u9", message)
        self.assertIn("u2", message)

    def test_a_forward_ref_is_refused_and_named(self):
        """뒤에 오는 ref 는 위상 정렬이 깨졌다는 뜻이다. 앞선 ref 만 허용한다."""
        message = self.refused(
            plan_entry("u1", depends_on=["u2"]), plan_entry("u2"))
        self.assertIn("u2", message)
        self.assertIn("u1", message)

    def test_a_self_ref_is_refused(self):
        """자기 자신은 앞선 ref 가 아니다."""
        message = self.refused(plan_entry("u1", depends_on=["u1"]))
        self.assertIn("u1", message)

    def test_nothing_is_loaded_when_the_guard_fires(self):
        """거부는 적재 **전**이다. goal 도 task 도 만들어지지 않는다."""
        self.refused(plan_entry("u1"), plan_entry("u2", depends_on=["u9"]))
        self.assertEqual(self.harness_goal_count(), 0)

    def test_a_backward_ref_still_loads(self):
        """판정이 정상 요청까지 막으면 그것대로 사고다."""
        run_id = self.runner.submit(self.request_of(
            plan_entry("u1"), plan_entry("u2", depends_on=["u1"])))
        conn = harness_db.connect(self.repo.root)
        self.addCleanup(conn.close)
        rows = harness_tasks.goal_tasks(conn, adapter.parse_run_id(run_id))
        self.assertEqual(len(rows), 2)
        self.assertEqual(
            harness_tasks.dependencies(conn, rows[1]["id"]), [rows[0]["id"]])


# ==================================================== 번역 계약 문서

def scaled_specs(shared: bool = False) -> tuple[dict, dict]:
    """Project #3 현재 명세와 같은 모양의 입력.

    기능 10개, 완료 조건 16개(앞 6개 기능이 2개씩, 뒤 4개가 1개씩), 화면
    30개(기능당 3장), 흐름 10개(기능당 하나, 자기 화면 3장을 잇는다).

    `shared=True` 면 화면 30장이 전부 여러 기능이 함께 쓰는 공유 표면이
    된다 - 요구 개수는 같고 **모양만** 달라진다. 묶음이 규칙이 아니라
    데이터에서 나온다면 unit 수가 달라져야 한다.
    """
    feature_ids = [f"f-{index}" for index in range(1, 11)]
    acceptance_of = {
        fid: ([f"{fid} 조건 A", f"{fid} 조건 B"] if position < 6
              else [f"{fid} 조건 A"])
        for position, fid in enumerate(feature_ids)
    }
    features = [
        feature(fid, f"기능 {fid}", f"{fid} 과업을 끝낸다", acceptance_of[fid])
        for fid in feature_ids
    ]
    criteria = [line for fid in feature_ids for line in acceptance_of[fid]]

    screens = []
    for position, fid in enumerate(feature_ids):
        for n in range(3):
            related = ([fid, feature_ids[(position + 1) % len(feature_ids)]]
                       if shared else [fid])
            screens.append(screen(f"scr-{fid}-{n}", related_features=related))
    flows = [
        flow(f"fl-{fid}", [f"scr-{fid}-{n}" for n in range(3)],
             feature_ref=fid)
        for fid in feature_ids
    ]

    product = dict(
        PRODUCT_FIXTURE,
        acceptance_criteria=criteria,
        scope=[item["name"] for item in features],
        features=[dict(item) for item in features],
        insights=insight_for(features),
    )
    design = dict(DESIGN_FIXTURE, screen_specs=screens, user_flows=flows)
    return product, design


class UnitGroupingScaleTest(AdapterTestBase):
    """요구 56개 규모에서 task 가 실제로 줄고, 묶음이 데이터를 따라 변하는가."""

    def request_for(self, shared: bool = False):
        product, design = scaled_specs(shared=shared)
        self.company.save_artifact(
            self.project_id, contracts.PRODUCT_SPEC, **product)
        self.company.save_artifact(
            self.project_id, contracts.DESIGN_SPEC, **design)
        return adapter.EngineeringAdapter(
            self.company, FakeRunner()).build_request(self.project_id)

    def test_56_requirements_become_fewer_tasks(self):
        """조건 16 + 화면 30 + 흐름 10 = 요구 56개가 task 30개로 내려간다.

        기능 10개마다 조건 unit / 화면 unit / 흐름 unit 하나씩이다. 줄었다는
        말은 실제 숫자로만 할 수 있다.
        """
        request = self.request_for()

        self.assertEqual(len(request.carried_requirement_ids()), 56)
        self.assertEqual(len(request.tasks), 30)
        self.assertLess(len(request.tasks), 56)
        # 줄었지만 요구는 하나도 빠지지 않았다
        self.assertEqual(len(request.screen_ids()), 30)
        self.assertEqual(len(request.flow_ids()), 10)

    def test_the_grouping_follows_the_shape_of_the_input(self):
        """같은 56개 요구라도 화면이 공유 표면이면 다른 계획이 나온다.

        화면 30장이 전부 `*shared` 로 묶이면 화면 unit 은 하나다: 조건 10 +
        화면 1 + 흐름 10 = 21. task 수가 입력 모양과 무관하게 고정돼 있다면
        그것은 명세가 아니라 코드가 정한 개수다.
        """
        split = self.request_for(shared=False)
        self.assertEqual(len(split.tasks), 30)

        shared = self.request_for(shared=True)
        self.assertEqual(len(shared.tasks), 21)
        self.assertNotEqual(len(shared.tasks), len(split.tasks))
        # 요구 자체는 두 모양 모두 56개 그대로다
        self.assertEqual(len(shared.carried_requirement_ids()), 56)

    def test_the_task_order_is_the_bundle_topological_order(self):
        """공유 화면을 잇는 흐름은 그 화면을 세우는 unit 뒤에 온다.

        depends_on 은 항상 목록에서 앞선 ref 만 가리킨다 - 위치로 확인한다.
        """
        request = self.request_for(shared=True)
        refs = [entry["ref"] for entry in request.tasks]

        for position, entry in enumerate(request.tasks):
            with self.subTest(ref=entry["ref"]):
                for depended in entry["depends_on"]:
                    self.assertIn(depended, refs[:position])

        shared_screen_position = next(
            position for position, entry in enumerate(request.tasks)
            if entry["capability"] == "*shared")
        flow_positions = [
            position for position, entry in enumerate(request.tasks)
            if any(str(rid).startswith(adapter.FLOW_REF_PREFIX)
                   for rid in entry["requirements"])
        ]
        self.assertTrue(flow_positions)
        # 공유 화면을 지나는 흐름 unit 들은 전부 공유 화면 unit 뒤다
        self.assertLess(shared_screen_position, min(flow_positions))


class TranslationContractIsWrittenDownTest(AdapterTestBase):
    """무엇이 task 가 되는지가 문서에 남아 있는가.

    Project #3 는 화면 21개를 제약 문자열 몇 줄로 압축했다가 사용자 화면 0개로
    RELEASE_READY 까지 갔다. 요청이 짧아지므로 그 압축은 언제나 매력적인
    최적화로 보인다 - 왜 하면 안 되는지가 문서에 없으면 다음 사람이 같은
    최적화를 다시 한다. 그래서 문서도 검사한다.
    """

    #: Project #3 현재 명세 규모의 실측. 문서가 이 숫자를 그대로 적고 있는지,
    #: 그리고 이 숫자가 실제 번역 결과인지 둘 다 본다.
    DOCUMENTED_REQUIREMENTS = 56
    DOCUMENTED_TASKS = 30
    DOCUMENTED_CAPABILITIES = 10

    def architecture(self) -> str:
        return (ROOT / "company" / "ARCHITECTURE.md").read_text(encoding="utf-8")

    def test_the_module_docstring_names_all_three_inputs(self):
        text = adapter.__doc__ or ""
        for needed in ("ProductSpec.acceptance_criteria",
                       "DesignSpec.screen_specs",
                       "DesignSpec.user_flows",
                       "c{i}", "s-<screen_id>", "f-<flow_id>"):
            with self.subTest(item=needed):
                self.assertIn(needed, text)

    def test_the_architecture_says_what_the_coverage_check_compares(self):
        """명세가 아니라 **번역 결과**를 본다는 것이 핵심이다."""
        text = self.architecture()
        self.assertIn("Engineering Adapter 계약", text)
        for needed in ("_assert_design_went_down",
                       "request.screen_ids()", "request.flow_ids()",
                       "screen_id", "flow_id", "AdapterError"):
            with self.subTest(item=needed):
                self.assertIn(needed, text)

    def test_the_architecture_records_why_the_check_exists(self):
        text = self.architecture()
        for needed in ("Project #3", "RELEASE_READY", "21"):
            with self.subTest(item=needed):
                self.assertIn(needed, text)

    def test_the_architecture_names_the_planning_layers_in_order(self):
        """무엇이 task 가 되는가 절은 Requirement -> unit -> bundle 순서를 적는다."""
        text = self.architecture()
        section = text[text.index("무엇이 task 가 되는가"):]
        for earlier, later in (("Requirement", "ExecutionUnit"),
                               ("ExecutionUnit", "CapabilityBundle")):
            with self.subTest(pair=(earlier, later)):
                self.assertIn(earlier, section)
                self.assertLess(section.index(earlier), section.index(later))

    def test_the_documented_task_count_is_what_the_adapter_produces(self):
        """문서의 숫자(요구 56 -> task 30)가 추정치가 아니라 실제 번역 결과인지.

        Project #3 현재 명세와 같은 모양의 입력을 실제로 번역해 문서의 숫자와
        대조한다. 문서가 다른 숫자를 적으면 여기서 잡힌다.
        """
        product, design = scaled_specs()
        self.company.save_artifact(
            self.project_id, contracts.PRODUCT_SPEC, **product)
        self.company.save_artifact(
            self.project_id, contracts.DESIGN_SPEC, **design)

        request = adapter.EngineeringAdapter(
            self.company, FakeRunner()).build_request(self.project_id)

        capabilities: list[str] = []
        for entry in request.tasks:
            if entry["capability"] not in capabilities:
                capabilities.append(entry["capability"])

        self.assertEqual(len(request.carried_requirement_ids()),
                         self.DOCUMENTED_REQUIREMENTS)
        self.assertEqual(len(request.tasks), self.DOCUMENTED_TASKS)
        self.assertEqual(len(capabilities), self.DOCUMENTED_CAPABILITIES)

        text = self.architecture()
        for number in (self.DOCUMENTED_REQUIREMENTS, self.DOCUMENTED_TASKS,
                       self.DOCUMENTED_CAPABILITIES):
            with self.subTest(number=number):
                self.assertIn(str(number), text)


if __name__ == "__main__":
    unittest.main()


class RunnerCancelTest(RealHarnessIntegrationTest):
    """`Runner.cancel` — 접힌 실행이 실행 자리를 놓는가.

    G0 파일럿 실측(F-18): `harness goal abandon` 은 `goals` 표만 고치고 task 는
    `RUNNING` 인 채로 남긴다. `governor.occupancy()` 는 RUNNING task 를 실행
    자리의 바닥으로 쓰면서 그 task 의 goal 이 접혔는지 묻지 않는다. 그래서
    접힌 실행이 자리를 영구 점유했고, 정상 task 셋이 `live_units 5/4` 로 멈췄다.

    여기서 확인하는 것은 **자리가 실제로 비는가**이지 "취소를 불렀는가"가 아니다.
    """

    def submitted_goal(self) -> tuple[str, int]:
        run_id = self.adapter.submit(self.project_id)
        return run_id, adapter.parse_run_id(run_id)

    def task_rows(self, goal_id: int):
        conn = self.harness_conn()
        try:
            return {int(r["id"]): (r["status"], r["blocked_reason"])
                    for r in harness_tasks.goal_tasks(conn, goal_id)}
        finally:
            conn.close()

    def goal_status(self, goal_id: int) -> str:
        conn = self.harness_conn()
        try:
            return harness_db.get_goal(conn, goal_id)["status"]
        finally:
            conn.close()

    # ------------------------------------------------------------ 계약

    def test_runner_protocol_declares_cancel(self) -> None:
        """이음매에 선언돼 있어야 다른 Runner 도 그것을 지킬 수 있다."""
        self.assertTrue(hasattr(adapter.Runner, "cancel"))
        self.assertTrue(callable(getattr(adapter.HarnessRunner, "cancel")))

    def test_cancel_abandons_goal_and_blocks_pending_tasks(self) -> None:
        run_id, goal_id = self.submitted_goal()
        before = self.task_rows(goal_id)
        self.assertTrue(before, "적재된 task 가 없다")

        outcome = self.runner.cancel(run_id, "검증 명령 오류로 재적재한다")

        self.assertEqual(outcome.goal_id, goal_id)
        self.assertEqual(self.goal_status(goal_id), "abandoned")
        after = self.task_rows(goal_id)
        for task_id, (status, blocked_reason) in after.items():
            self.assertEqual(status, harness_states.BLOCKED, f"task #{task_id}")
            self.assertIn("검증 명령 오류로 재적재한다", blocked_reason or "")
        self.assertEqual(sorted(outcome.blocked_task_ids), sorted(after))

    def test_resubmitting_frees_the_execution_seat_that_f18_left_locked(self) -> None:
        """**F-18 회귀** — 재적재가 실행 자리를 실제로 비우는가.

        G0 파일럿에서 검증 명령 오류로 재적재했을 때, 접힌 goal 의 task 가
        `RUNNING` 인 채로 남아 `governor.occupancy()` 의 실행 자리를 104분간
        점유했다. 그 자리 때문에 정상 task 세 건이 `live_units 5/4` 로 거부됐고
        BLOCKED 해제는 사람만 할 수 있어 자율 실행이 끝났다.

        여기서 재는 것은 "취소를 불렀는가" 가 아니라 **자리가 비었는가** 다.
        그래서 가짜 Runner 가 아니라 진짜 하네스로 자리를 먼저 만든다.
        """
        first = self.adapter.submit(self.project_id)
        first_goal = adapter.parse_run_id(first)
        conn = self.harness_conn()
        try:
            rows = harness_tasks.goal_tasks(conn, first_goal)
            occupied_task = int(rows[0]["id"])
        finally:
            conn.close()
        self.assertEqual(
            self.run_harness_cli("task", "start", str(occupied_task)), 0)

        conn = self.harness_conn()
        try:
            before = harness_governor.occupancy(conn, root=self.repo.root)
            self.assertGreaterEqual(before["count"], 1,
                                    "자리를 만들지 못했다 — 이 시험은 아무 말도 하지 않는다")
            self.assertIn(occupied_task, before["db_running"])
            self.assertIsNotNone(
                harness_durable.unit_for_task(occupied_task, root=self.repo.root))

            second = self.adapter.submit(self.project_id)

            after = harness_governor.occupancy(conn, root=self.repo.root)
            self.assertNotIn(occupied_task, after["db_running"],
                             "접힌 실행의 task 가 아직 자리를 쥐고 있다")
            self.assertLess(after["count"], before["count"],
                            "자리 수가 줄지 않았다")
            self.assertLessEqual(
                len(after["unbacked_units"]), len(before["unbacked_units"]),
                "원장에 ACTIVE 로 남은 유령 단위가 늘었다")

            # 그리고 **새 실행이 실제로 들어갈 수 있어야** 한다. 자리가 비었다는
            # 것과 다음 실행이 허용된다는 것은 다른 사실이다.
            new_tasks = harness_tasks.goal_tasks(conn, adapter.parse_run_id(second))
            decision = harness_governor.admit(
                conn, int(new_tasks[0]["id"]), root=self.repo.root)
        finally:
            conn.close()
        self.assertEqual(decision.verdict, harness_governor.ADMITTED,
                         f"새 실행이 거부됐다 — {decision.axis}: {decision.reason}")
        self.assertNotEqual(decision.axis, harness_governor.LIVE_UNITS)

    def test_cancel_releases_the_execution_unit_of_a_running_task(self) -> None:
        """자리를 비우는 것이 이 기능의 목적이다."""
        run_id, goal_id = self.submitted_goal()
        first = sorted(self.task_rows(goal_id))[0]
        self.assertEqual(self.run_harness_cli("task", "start", str(first)), 0)

        unit = harness_durable.unit_for_task(first, root=self.repo.root)
        self.assertIsNotNone(unit, "착수했는데 실행 단위가 없다")
        unit_id = unit["id"]

        outcome = self.runner.cancel(run_id, "이전 적재를 닫는다")

        self.assertIn(unit_id, outcome.released_unit_ids)
        self.assertIsNone(harness_durable.unit_for_task(first, root=self.repo.root))
        entry = harness_durable.load_unit(unit_id, root=self.repo.root)
        self.assertNotEqual(entry["state"], harness_durable.ACTIVE)

    def test_cancel_frees_the_execution_seat(self) -> None:
        """governor 의 셈으로 확인한다 — F-18 이 실제로 닫히는 자리다."""
        run_id, goal_id = self.submitted_goal()
        first = sorted(self.task_rows(goal_id))[0]
        self.assertEqual(self.run_harness_cli("task", "start", str(first)), 0)

        conn = self.harness_conn()
        try:
            occupied = harness_governor.occupancy(conn, root=self.repo.root)
            self.assertIn(first, occupied["db_running"])
            self.runner.cancel(run_id, "이전 적재를 닫는다")
            freed = harness_governor.occupancy(conn, root=self.repo.root)
        finally:
            conn.close()
        self.assertNotIn(first, freed["db_running"])
        self.assertLess(freed["count"], occupied["count"])

    def test_cancel_does_not_touch_completed_tasks(self) -> None:
        """COMPLETED 는 종료 상태다. 취소가 그것을 되돌리면 기록이 거짓이 된다."""
        run_id, goal_id = self.submitted_goal()
        first = sorted(self.task_rows(goal_id))[0]
        promoted = promote_governed_review(self.repo.root, first)
        self.assertEqual(promoted["task_id"], first)
        self.assertEqual(self.run_harness_cli("complete", "--task", str(first)), 0)
        self.assertEqual(self.task_rows(goal_id)[first][0], harness_states.COMPLETED)

        outcome = self.runner.cancel(run_id, "이전 적재를 닫는다")

        self.assertEqual(self.task_rows(goal_id)[first][0], harness_states.COMPLETED)
        self.assertNotIn(first, outcome.blocked_task_ids)

    def test_cancel_releases_units_of_already_blocked_tasks(self) -> None:
        """막혀 있어도 단위가 남아 있으면 자리는 잠긴 채다 (#145 리뷰 finding).

        `governor.occupancy()` 는 DB 가 RUNNING 이라고 말하지 않는 ACTIVE 단위를
        `unbacked_units` 로 따로 센다. 상태만 보고 건너뛰면 그 자리가 남는다.
        """
        run_id, goal_id = self.submitted_goal()
        first = sorted(self.task_rows(goal_id))[0]
        self.assertEqual(self.run_harness_cli("task", "start", str(first)), 0)
        unit_id = harness_durable.unit_for_task(first, root=self.repo.root)["id"]

        # task 만 BLOCKED 로 만들고 단위는 살려 둔다 — 실제로 이런 기록이 남는다
        conn = self.harness_conn()
        try:
            harness_tasks.block(conn, first, "손으로 막았다", actor="human")
        finally:
            conn.close()
        self.assertIsNotNone(
            harness_durable.unit_for_task(first, root=self.repo.root),
            "전제가 성립하지 않는다 — 단위가 이미 놓였다")

        outcome = self.runner.cancel(run_id, "이전 적재를 닫는다")

        self.assertIn(unit_id, outcome.released_unit_ids,
                      "막혀 있다는 이유로 단위를 보지도 않았다")
        self.assertNotIn(first, outcome.blocked_task_ids,
                         "이미 막힌 task 를 다시 막았다")
        self.assertIsNone(harness_durable.unit_for_task(first, root=self.repo.root))
        conn = self.harness_conn()
        try:
            seats = harness_governor.occupancy(conn, root=self.repo.root)
        finally:
            conn.close()
        self.assertNotIn(unit_id, seats["unbacked_units"])

    def test_cancel_twice_closes_nothing_the_second_time(self) -> None:
        run_id, _ = self.submitted_goal()
        first = self.runner.cancel(run_id, "이전 적재를 닫는다")
        self.assertTrue(first.closed_anything())
        second = self.runner.cancel(run_id, "이전 적재를 닫는다")
        self.assertEqual(second.blocked_task_ids, ())
        self.assertEqual(second.released_unit_ids, ())
        self.assertFalse(second.closed_anything())

    def test_cancel_rejects_unknown_and_malformed_run_ids(self) -> None:
        with self.assertRaises(adapter.AdapterError):
            self.runner.cancel("harness:goal:99999", "없는 goal")
        with self.assertRaises(adapter.AdapterError):
            self.runner.cancel("goal-7", "모양이 틀린 id")

    def test_cancel_requires_a_reason(self) -> None:
        """사유 없는 중단은 기록이 아니다 — 하네스의 block 과 같은 규칙이다."""
        run_id, _ = self.submitted_goal()
        with self.assertRaises(adapter.AdapterError):
            self.runner.cancel(run_id, "   ")


class SubmitSupersedesTest(AdapterTestBase):
    """재적재는 **이전 적재를 먼저 닫는다.**

    닫지 않으면 접힌 실행의 task 가 하네스의 실행 자리를 쥔 채 남고, 다음 실행이
    `live_units` 한도에 걸려 거부된다 (G0 파일럿 실측 F-18). 여기서 보는 것은
    "닫으라고 시켰는가" 와 "닫지 못하면 열지 않는가" 둘이다.
    """

    def setUp(self) -> None:
        super().setUp()
        self.runner = FakeRunner()
        self.adapter = adapter.EngineeringAdapter(self.company, self.runner)
        self.with_specs()
        self.reach_building()

    def test_a_fresh_project_has_no_open_run(self) -> None:
        self.assertEqual(self.adapter.open_runs(self.project_id), [])

    def test_a_submitted_run_is_open_until_it_is_collected(self) -> None:
        run_id = self.adapter.submit(self.project_id)
        self.assertEqual(self.adapter.open_runs(self.project_id), [run_id])

    def test_resubmitting_cancels_the_previous_run_first(self) -> None:
        first = self.adapter.submit(self.project_id)
        second = self.adapter.submit(self.project_id)

        self.assertNotEqual(first, second)
        self.assertEqual([run for run, _ in self.runner.cancelled], [first],
                         "이전 적재를 닫지 않았다")
        self.assertEqual(self.adapter.open_runs(self.project_id), [second],
                         "닫힌 실행이 아직 열려 있다고 세어진다")

    def test_the_cancellation_is_recorded_with_its_successor(self) -> None:
        first = self.adapter.submit(self.project_id)
        second = self.adapter.submit(self.project_id)

        rows = [row for row in self.adapter.runs(self.project_id)
                if row["status"] == adapter.CANCELLED]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["external_ref"], first)
        self.assertIn(f"superseded_by={second}", rows[0]["note"])

    def test_a_collected_run_is_not_cancelled_again(self) -> None:
        run_id = self.adapter.submit(self.project_id)
        self.runner.outcome = outcome(True)
        self.adapter.collect(self.project_id, run_id)
        self.assertEqual(self.adapter.open_runs(self.project_id), [])

        self.adapter.submit(self.project_id)
        self.assertEqual(self.runner.cancelled, [],
                         "이미 결과로 옮긴 실행을 다시 닫으려 했다")

    def test_other_projects_are_not_touched(self) -> None:
        mine = self.adapter.submit(self.project_id)
        other = self.company.create_project("남의 프로젝트")
        self.assertNotEqual(other, self.project_id)

        self.adapter.submit(self.project_id)
        self.assertEqual([run for run, _ in self.runner.cancelled], [mine])
        self.assertEqual(self.adapter.open_runs(other), [],
                         "다른 프로젝트의 실행이 섞였다")

    def test_a_failed_cancel_stops_the_new_submission(self) -> None:
        """닫지 못하면 열지 않는다 — 자리를 쥔 실행 위에 새 실행을 얹지 않는다."""
        self.adapter.submit(self.project_id)
        before = len(self.runner.submitted)

        def refuse(run_id, reason):
            raise RuntimeError("하네스가 거부했다")
        self.runner.cancel = refuse

        with self.assertRaises(adapter.AdapterError) as caught:
            self.adapter.submit(self.project_id)
        self.assertIn("닫지 못해", str(caught.exception))
        self.assertEqual(len(self.runner.submitted), before,
                         "닫지 못했는데 새 요청이 적재됐다")

    def test_a_runner_without_cancel_is_refused_when_a_run_is_open(self) -> None:
        """조용히 넘어가면 F-18 이 그대로 재발한다."""
        class OldRunner:
            def __init__(self) -> None:
                self.submitted = []

            def submit(self, request):
                self.submitted.append(request)
                return f"{adapter.RUN_ID_PREFIX}{len(self.submitted)}"

            def collect(self, engineering_run_id):
                raise AssertionError("여기서 부르지 않는다")

        old = OldRunner()
        legacy = adapter.EngineeringAdapter(self.company, old)
        first = legacy.submit(self.project_id)          # 열려 있는 적재가 없으면 그대로 돈다
        self.assertTrue(first)

        with self.assertRaises(adapter.AdapterError) as caught:
            legacy.submit(self.project_id)
        self.assertIn("cancel", str(caught.exception))
        self.assertEqual(len(old.submitted), 1, "거부했는데 적재가 일어났다")

    def test_every_open_run_is_closed_not_just_the_first(self) -> None:
        """열린 적재가 둘 이상일 수 있다 — 실제로 그런 기록이 남아 있다.

        G0 파일럿의 project 4 는 `harness:goal:24`(중단됨)와 `harness:goal:25`가
        둘 다 열린 채로 남았다. 첫 건만 닫으면 나머지가 자리를 계속 쥔다.
        """
        first = self.adapter.submit(self.project_id)
        # 두 번째 열린 적재를 기록으로 만든다 (재적재 이전 판이 남긴 모양이다)
        stray = f"{adapter.RUN_ID_PREFIX}99"
        db.record_department_run(
            self.company.conn, self.project_id, adapter.DEPARTMENT,
            self.company.state_of(self.project_id), adapter.SUBMITTED,
            note="request=deadbeef tasks=1", external_ref=stray)
        self.assertEqual(sorted(self.adapter.open_runs(self.project_id)),
                         sorted([first, stray]))

        self.adapter.submit(self.project_id)

        self.assertEqual(sorted(run for run, _ in self.runner.cancelled),
                         sorted([first, stray]), "열린 적재를 전부 닫지 않았다")
        self.assertEqual(len(self.adapter.open_runs(self.project_id)), 1)

    def test_a_failed_submission_still_records_what_it_closed(self) -> None:
        """닫은 것은 이미 닫혔다. 기록 없이 사라지면 경위를 되짚을 수 없다."""
        first = self.adapter.submit(self.project_id)

        def explode(request):
            raise RuntimeError("하네스가 적재를 거부했다")
        self.runner.submit = explode

        with self.assertRaises(RuntimeError):
            self.adapter.submit(self.project_id)

        rows = [row for row in self.adapter.runs(self.project_id)
                if row["status"] == adapter.CANCELLED]
        self.assertEqual([row["external_ref"] for row in rows], [first])
        self.assertIn("superseded_by=none", rows[0]["note"],
                      "자리를 이어받은 실행이 없다는 사실이 기록되지 않았다")
        self.assertEqual(self.adapter.open_runs(self.project_id), [],
                         "닫힌 실행이 아직 열려 있다고 세어진다")

    def test_submitting_does_not_move_the_project_state(self) -> None:
        before = self.company.state_of(self.project_id)
        self.adapter.submit(self.project_id)
        self.adapter.submit(self.project_id)
        self.assertEqual(self.company.state_of(self.project_id), before)
