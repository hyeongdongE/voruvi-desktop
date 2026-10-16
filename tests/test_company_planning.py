"""company/planning — Requirement 와 ExecutionUnit 을 나눈다.

두 가지를 본다.

- **번역**: 명세의 어느 칸이 어떤 Requirement 가 되는가.
- **묶기와 커버리지**: unit 하나가 요구 여럿을 실을 수 있되, 묶다가
  빠뜨리거나 두 번 싣는 것은 막히는가.

통과 케이스만 있으면 커버리지 자기검사를 통째로 지워도 테스트는 초록이다.
그래서 여기서는 **묶기가 요구를 빠뜨리도록 만들어 놓고** 계획이
만들어지지 않는지 본다 (`tests/test_company_adapter.py::CoverageSelfCheckTest`
와 같은 방식이다).
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from company.planning import bundles as bundles_module
from company.planning import requirements as reqs
from company.planning import tiers as tiers_module
from company.planning import units as units_module
from company.planning.bundles import (CapabilityBundle, order_capabilities,
                                      plan_bundles)
from company.planning.requirements import (PlanningError, Requirement,
                                           requirements_from)
from company.planning.tiers import (UnitVerification,
                                    assert_every_unit_has_one_tier,
                                    assign_tiers, tier_by_unit)
from company.planning.units import (ExecutionUnit,
                                    assert_every_requirement_is_carried,
                                    carried_requirement_ids, plan_units)
from tests.company_fixtures import design_body, feature, product_body

ROOT = Path(__file__).resolve().parents[1]

CRITERIA = ["주문 상태를 조회할 수 있다", "지연 시 알림이 간다"]

PRODUCT = {
    "problem": "주문 상태를 알 수 없다",
    "scope": ["주문 조회"],
    "acceptance_criteria": list(CRITERIA),
    "non_goals": ["결제 변경"],
}


def screen(screen_id: str, **overrides) -> dict:
    body = {
        "screen_id": screen_id,
        "purpose": f"{screen_id} 에서 주문을 본다",
        "components": ["card-summary"],
        "primary_action": "주문 조회",
        "states": ["default", "loading"],
    }
    body.update(overrides)
    return body


def flow(flow_id: str, steps: list, **overrides) -> dict:
    body = {
        "flow_id": flow_id,
        "name": f"{flow_id} 흐름",
        "feature_ref": "f-track",
        "steps": list(steps),
        "happy_path": True,
    }
    body.update(overrides)
    return body


def design(**overrides) -> dict:
    body = {
        "flows": ["주문 조회"],
        "screens": ["주문 목록"],
        "constraints": ["모바일 우선"],
        "screen_specs": [screen("목록"), screen("상세")],
        "user_flows": [flow("조회", ["목록", "상세"])],
    }
    body.update(overrides)
    return body


#: v1 DesignSpec. 구조화된 칸이 생기기 전의 기록에는 키 자체가 없다.
DESIGN_V1 = {
    "flows": ["주문 조회"],
    "screens": ["주문 목록"],
    "constraints": ["모바일 우선"],
}


# ============================================== 명세 -> Requirement

class RequirementTranslationTest(unittest.TestCase):
    """명세의 칸 하나가 Requirement 하나가 된다."""

    def test_each_acceptance_criterion_becomes_one_requirement(self):
        records = reqs.criterion_requirements(PRODUCT)

        self.assertEqual([r.requirement_id for r in records], ["c1", "c2"])
        self.assertEqual([r.kind for r in records], ["criterion", "criterion"])
        self.assertEqual([r.statement for r in records], CRITERIA)
        self.assertEqual(
            [r.source_ref for r in records],
            ["ProductSpec.acceptance_criteria[0]",
             "ProductSpec.acceptance_criteria[1]"])

    def test_each_screen_becomes_one_requirement(self):
        records = reqs.screen_requirements(design())

        self.assertEqual([r.requirement_id for r in records], ["s-목록", "s-상세"])
        self.assertEqual([r.kind for r in records], ["screen", "screen"])
        self.assertEqual(
            [r.source_ref for r in records],
            ["DesignSpec.screen_specs[0]", "DesignSpec.screen_specs[1]"])
        # 무엇이 참이어야 하는지가 화면 목적까지 담겨야 되짚을 수 있다.
        self.assertIn("목록", records[0].statement)
        self.assertIn("목록 에서 주문을 본다", records[0].statement)

    def test_each_flow_becomes_one_requirement(self):
        records = reqs.flow_requirements(design())

        self.assertEqual([r.requirement_id for r in records], ["f-조회"])
        self.assertEqual(records[0].kind, "flow")
        self.assertEqual(records[0].source_ref, "DesignSpec.user_flows[0]")
        self.assertIn("조회 흐름", records[0].statement)

    def test_the_order_is_criteria_then_screens_then_flows(self):
        """Adapter 의 task 순서와 같다. 묶지 않으면 지금까지와 같은 결과다."""
        records = requirements_from(PRODUCT, design())

        self.assertEqual(
            [r.requirement_id for r in records],
            ["c1", "c2", "s-목록", "s-상세", "f-조회"])

    def test_a_v1_design_without_screens_or_flows_yields_only_criteria(self):
        """새 코드가 예전 기록을 막으면 되돌릴 수 없는 것을 막는 것이다."""
        records = requirements_from(PRODUCT, DESIGN_V1)

        self.assertEqual([r.requirement_id for r in records], ["c1", "c2"])

    def test_the_same_specs_make_the_same_requirements_twice(self):
        self.assertEqual(
            requirements_from(PRODUCT, design()),
            requirements_from(PRODUCT, design()))

    def test_a_real_generated_spec_pair_translates(self):
        """손으로 적은 fixture 말고 실제 생성기가 만든 명세로도 돈다."""
        features = [
            feature("f-track", "주문 조회", "주문이 어디쯤인지 확인한다",
                    ["주문 상태를 조회할 수 있다"]),
        ]
        product = product_body(features)
        spec = design_body(features)
        records = requirements_from(product, spec)

        kinds = [r.kind for r in records]
        self.assertEqual(
            kinds.count("criterion"), len(product["acceptance_criteria"]))
        self.assertEqual(kinds.count("screen"), len(spec["screen_specs"]))
        self.assertEqual(kinds.count("flow"), len(spec["user_flows"]))
        self.assertEqual(
            len({r.requirement_id for r in records}), len(records))


class RequirementRefusalTest(unittest.TestCase):
    """읽을 수 없는 칸은 조용히 건너뛰지 않는다.

    건너뛰면 그 요구는 목록에 아예 없으므로, 커버리지 검사도 빠진 줄 모른다.
    """

    def refused(self, product, spec) -> str:
        with self.assertRaises(PlanningError) as ctx:
            requirements_from(product, spec)
        return str(ctx.exception)

    def test_specs_that_declare_nothing_are_refused(self):
        message = self.refused(dict(PRODUCT, acceptance_criteria=[]),
                               dict(DESIGN_V1))

        self.assertIn("0개", message)
        self.assertIn("acceptance_criteria", message)
        self.assertIn("screen_specs", message)
        self.assertIn("user_flows", message)

    def test_a_blank_criterion_is_refused_with_what_came_in(self):
        message = self.refused(
            dict(PRODUCT, acceptance_criteria=["ok", "  "]), DESIGN_V1)

        self.assertIn("acceptance_criteria[1]", message)
        self.assertIn("'  '", message)

    def test_a_criterion_that_is_not_a_string_is_refused(self):
        message = self.refused(
            dict(PRODUCT, acceptance_criteria=["ok", 7]), DESIGN_V1)

        self.assertIn("acceptance_criteria[1]", message)
        self.assertIn("int", message)

    def test_a_screen_without_an_id_is_refused(self):
        message = self.refused(
            PRODUCT, design(screen_specs=[screen("목록"), screen("")]))

        self.assertIn("screen_specs[1]", message)
        self.assertIn("screen_id", message)

    def test_a_screen_record_that_is_not_a_record_is_refused(self):
        message = self.refused(PRODUCT, design(screen_specs=["목록"]))

        self.assertIn("screen_specs[0]", message)
        self.assertIn("str", message)

    def test_a_duplicate_screen_id_names_both_positions(self):
        message = self.refused(
            PRODUCT,
            design(screen_specs=[screen("목록"), screen("상세"),
                                 screen("목록")]))

        self.assertIn("screen_specs[0]", message)
        self.assertIn("screen_specs[2]", message)
        self.assertIn("목록", message)

    def test_a_duplicate_flow_id_names_both_positions(self):
        message = self.refused(
            PRODUCT,
            design(user_flows=[flow("조회", ["목록"]), flow("조회", ["상세"])]))

        self.assertIn("user_flows[0]", message)
        self.assertIn("user_flows[1]", message)

    def test_a_screen_specs_field_that_is_not_a_list_is_refused(self):
        message = self.refused(PRODUCT, design(screen_specs="목록"))

        self.assertIn("screen_specs", message)
        self.assertIn("str", message)

    def test_a_requirement_without_an_id_cannot_be_built(self):
        with self.assertRaises(PlanningError) as ctx:
            Requirement(requirement_id="  ", kind="criterion",
                        source_ref="ProductSpec.acceptance_criteria[0]",
                        statement="a")

        self.assertIn("requirement_id", str(ctx.exception))
        self.assertIn("acceptance_criteria[0]", str(ctx.exception))

    def test_an_unknown_kind_cannot_be_built(self):
        with self.assertRaises(PlanningError) as ctx:
            Requirement(requirement_id="c1", kind="guess",
                        source_ref="ProductSpec.acceptance_criteria[0]",
                        statement="a")

        self.assertIn("guess", str(ctx.exception))
        self.assertIn("criterion", str(ctx.exception))

    def test_a_requirement_without_a_statement_cannot_be_built(self):
        with self.assertRaises(PlanningError) as ctx:
            Requirement(requirement_id="c1", kind="criterion",
                        source_ref="ProductSpec.acceptance_criteria[0]",
                        statement="")

        self.assertIn("statement", str(ctx.exception))


# ============================================== Requirement -> ExecutionUnit

class ExecutionUnitTest(unittest.TestCase):
    """unit 하나가 요구 여럿을 실을 수 있다."""

    def setUp(self) -> None:
        self.records = requirements_from(PRODUCT, design())

    def test_by_default_one_requirement_is_one_unit(self):
        """묶는 규칙을 주지 않으면 지금까지의 번역과 같다."""
        units = plan_units(self.records)

        self.assertEqual(len(units), len(self.records))
        self.assertEqual(
            [u.requirement_ids for u in units],
            [(r.requirement_id,) for r in self.records])
        self.assertEqual([u.unit_id for u in units],
                         ["u1", "u2", "u3", "u4", "u5"])

    def test_requirements_that_share_a_key_ride_in_one_unit(self):
        """묶으면 unit 이 줄어든다 - 이것이 이 층이 있는 이유다."""
        units = plan_units(self.records, group_key=lambda r: r.kind)

        self.assertEqual(len(units), 3)
        self.assertLess(len(units), len(self.records))
        self.assertEqual(
            [u.requirement_ids for u in units],
            [("c1", "c2"), ("s-목록", "s-상세"), ("f-조회",)])

    def test_a_unit_keeps_the_requirements_in_input_order(self):
        units = plan_units(self.records, group_key=lambda r: "전부")

        self.assertEqual(len(units), 1)
        self.assertEqual(units[0].requirement_ids,
                         tuple(r.requirement_id for r in self.records))

    def test_the_objective_says_how_many_requirements_ride_together(self):
        units = plan_units(self.records, group_key=lambda r: r.kind)

        self.assertIn("2개", units[0].objective)
        self.assertIn(CRITERIA[0], units[0].objective)
        # 요구가 하나면 그 요구가 곧 목표다.
        self.assertEqual(units[2].objective, self.records[4].statement)

    def test_an_empty_requirement_list_is_refused(self):
        with self.assertRaises(PlanningError) as ctx:
            plan_units([])

        self.assertIn("0개", str(ctx.exception))

    def test_a_unit_carrying_nothing_is_refused(self):
        with self.assertRaises(PlanningError) as ctx:
            ExecutionUnit(unit_id="u1", objective="아무것도 안 한다",
                          requirements=())

        self.assertIn("u1", str(ctx.exception))
        self.assertIn("0개", str(ctx.exception))

    def test_a_unit_carrying_the_same_requirement_twice_is_refused(self):
        """같은 요구를 두 번 세면 커버리지가 실제보다 커 보인다."""
        with self.assertRaises(PlanningError) as ctx:
            ExecutionUnit(unit_id="u1", objective="두 번 싣는다",
                          requirements=(self.records[0], self.records[0]))

        self.assertIn("c1", str(ctx.exception))
        self.assertIn("u1", str(ctx.exception))

    def test_a_unit_without_an_objective_is_refused(self):
        with self.assertRaises(PlanningError) as ctx:
            ExecutionUnit(unit_id="u1", objective="  ",
                          requirements=(self.records[0],))

        self.assertIn("objective", str(ctx.exception))

    def test_a_blank_group_key_is_refused(self):
        with self.assertRaises(PlanningError) as ctx:
            plan_units(self.records, group_key=lambda r: "  ")

        self.assertIn("c1", str(ctx.exception))
        self.assertIn("group_key", str(ctx.exception))

    def test_something_that_is_not_a_requirement_is_refused(self):
        with self.assertRaises(PlanningError) as ctx:
            plan_units([self.records[0], "c2"])

        self.assertIn("requirements[1]", str(ctx.exception))
        self.assertIn("str", str(ctx.exception))


class DeterminismTest(unittest.TestCase):
    """같은 입력이면 같은 계획이다. 아니면 두 실행을 비교할 수 없다."""

    def setUp(self) -> None:
        self.records = requirements_from(PRODUCT, design())

    def test_the_same_requirements_make_the_same_units_twice(self):
        first = plan_units(self.records, group_key=lambda r: r.kind)
        second = plan_units(self.records, group_key=lambda r: r.kind)

        self.assertEqual(first, second)
        self.assertEqual([u.unit_id for u in first],
                         [u.unit_id for u in second])

    def test_unit_order_follows_the_first_appearance_of_the_key(self):
        """묶음 순서는 입력 순서에서 나온다 - 정렬도, 해시 순서도 아니다."""
        reversed_records = tuple(reversed(self.records))
        units = plan_units(reversed_records, group_key=lambda r: r.kind)

        self.assertEqual([u.requirement_ids for u in units],
                         [("f-조회",), ("s-상세", "s-목록"), ("c2", "c1")])

    def test_the_order_does_not_move_when_the_hash_seed_changes(self):
        """set 순회로 순서를 만들면 여기서 갈라진다.

        문자열 해시는 프로세스마다 달라지므로, 순서를 set 에서 만들면 같은
        입력이 다른 계획이 된다. 한 프로세스 안에서만 보면 그 결함이 보이지
        않아서 별도 프로세스 둘로 확인한다.
        """
        script = (
            "from company.planning.requirements import requirements_from;"
            "from company.planning.units import plan_units;"
            "import tests.test_company_planning as t;"
            "records = requirements_from(t.PRODUCT, t.design());"
            "units = plan_units(records, group_key=lambda r: r.statement);"
            "print('|'.join(u.unit_id + ':' + ','.join(u.requirement_ids)"
            " for u in units))"
        )
        outputs = []
        for seed in ("0", "1"):
            environment = dict(os.environ, PYTHONHASHSEED=seed,
                               PYTHONIOENCODING="utf-8")
            result = subprocess.run(
                [sys.executable, "-c", script], cwd=str(ROOT),
                env=environment, capture_output=True, text=True,
                encoding="utf-8")
            self.assertEqual(result.returncode, 0, result.stderr)
            outputs.append(result.stdout.strip())

        self.assertEqual(outputs[0], outputs[1])
        self.assertTrue(outputs[0])


# ============================================== 커버리지 자기검사

class CoverageSelfCheckTest(unittest.TestCase):
    """묶다가 빠뜨리면 계획이 만들어지지 않는다.

    Project #3 는 화면 21개짜리 명세를 화면 task 0개로 적재하고도 끝까지
    돌았다. 묶기를 도입하면 같은 일이 다시 가능해진다 - "묶었다"와
    "빠뜨렸다"는 결과만 보면 구분되지 않기 때문이다.
    """

    def setUp(self) -> None:
        self.records = requirements_from(PRODUCT, design())

    def refused(self, units) -> str:
        with self.assertRaises(PlanningError) as ctx:
            assert_every_requirement_is_carried(self.records, units)
        return str(ctx.exception)

    def unit(self, unit_id: str, *records) -> ExecutionUnit:
        return ExecutionUnit(unit_id=unit_id, objective=f"{unit_id} 의 일",
                             requirements=tuple(records))

    # ---- 무엇이 실렸는지 unit 에게 물어본다 ----

    def test_a_plan_that_carries_everything_passes(self):
        units = plan_units(self.records, group_key=lambda r: r.kind)

        assert_every_requirement_is_carried(self.records, units)
        self.assertEqual(
            carried_requirement_ids(units),
            tuple(r.requirement_id for r in self.records))

    def test_carried_ids_come_from_the_units_not_from_the_requirements(self):
        """같은 Requirement 목록이라도 unit 이 없으면 실린 것도 없다.

        `carried_requirement_ids()` 가 Requirement 목록을 보게 되면 이 값은
        unit 과 무관하게 항상 가득 찬다 - 그러면 커버리지 검사는 자기 자신을
        검사하는 것이 된다.
        """
        full = plan_units(self.records)
        partial = full[:2]

        self.assertEqual(len(carried_requirement_ids(full)),
                         len(self.records))
        self.assertEqual(carried_requirement_ids(partial), ("c1", "c2"))
        self.assertEqual(carried_requirement_ids(()), ())

    # ---- 빠뜨리면 막힌다 ----

    def test_a_requirement_left_out_of_the_units_is_refused_and_named(self):
        units = plan_units(self.records[:-1])

        message = self.refused(units)
        self.assertIn("f-조회", message)

    def test_every_missing_requirement_is_named_not_just_the_first(self):
        """빠진 것을 하나만 말하면 고치고 다시 돌리기를 반복하게 된다."""
        units = plan_units(self.records[:2])

        message = self.refused(units)
        for requirement_id in ("s-목록", "s-상세", "f-조회"):
            with self.subTest(requirement_id=requirement_id):
                self.assertIn(requirement_id, message)
        self.assertIn("3개", message)

    def test_the_check_counts_what_the_units_carry_not_the_input(self):
        """검사를 "요구 목록을 다시 읽는" 방식으로 바꾸면 이 테스트가 깨진다.

        선언된 요구 5개를 그대로 주고, unit 은 그중 3개만 실은 계획을 준다.
        실린 쪽을 입력에서 다시 계산하면 5개가 실린 것처럼 보여 검사는 항상
        통과한다. 실제로 세는 것이 unit 이 들고 있는 id 라면 여기서 막힌다.
        """
        carrying_only_the_criteria = plan_units(
            [r for r in self.records if r.kind == "criterion"]
            + [self.records[2]])

        message = self.refused(carrying_only_the_criteria)
        self.assertIn("s-상세", message)
        self.assertIn("f-조회", message)
        # 실제로 실린 것은 3개뿐이다.
        self.assertEqual(len(carried_requirement_ids(
            carrying_only_the_criteria)), 3)

    def test_a_lookalike_requirement_does_not_cover_the_real_one(self):
        """같은 문장·같은 출처라도 id 가 다르면 그 요구는 실리지 않은 것이다.

        검사가 "명세를 다시 읽는" 방식이면 이 계획은 통과한다 - 요구 개수도
        맞고 문장도 같기 때문이다. unit 이 들고 있는 id 를 세면 막힌다.
        """
        real = self.records[1]
        lookalike = Requirement(
            requirement_id="c9", kind=real.kind,
            source_ref=real.source_ref, statement=real.statement)
        units = (self.unit("u1", self.records[0], lookalike),
                 self.unit("u2", *self.records[2:]))

        message = self.refused(units)
        self.assertIn("c2", message)
        self.assertIn("c9", message)

    def test_plan_units_runs_the_check_on_its_own_result(self):
        """묶기가 요구를 잃어버리면 `plan_units()` 가 계획을 돌려주지 않는다.

        다음 회귀의 모양이다 - 묶는 규칙이 바뀌면서 조용히 하나를 흘린다.
        """
        real_unit = units_module.ExecutionUnit

        def losing_the_last(*, unit_id, objective, requirements):
            return real_unit(unit_id=unit_id, objective=objective,
                             requirements=tuple(requirements)[:1])

        with mock.patch.object(units_module, "ExecutionUnit",
                               losing_the_last), \
                self.assertRaises(PlanningError) as ctx:
            plan_units(self.records, group_key=lambda r: r.kind)

        self.assertIn("c2", str(ctx.exception))
        self.assertIn("s-상세", str(ctx.exception))

    # ---- 두 번 실으면 막힌다 ----

    def test_a_requirement_carried_by_two_units_is_refused(self):
        units = (self.unit("u1", *self.records[:3]),
                 self.unit("u2", self.records[2], *self.records[3:]))

        message = self.refused(units)
        self.assertIn("s-목록", message)
        self.assertIn("u1", message)
        self.assertIn("u2", message)

    def test_duplicate_unit_ids_are_refused(self):
        units = (self.unit("u1", *self.records[:3]),
                 self.unit("u1", *self.records[3:]))

        message = self.refused(units)
        self.assertIn("u1", message)
        self.assertIn("units[1]", message)

    def test_a_requirement_that_was_never_declared_is_refused(self):
        """id 를 잘못 적어 실은 unit 은 개수만 세면 멀쩡해 보인다."""
        stranger = Requirement(
            requirement_id="c99", kind="criterion",
            source_ref="ProductSpec.acceptance_criteria[9]",
            statement="아무도 선언하지 않은 요구")
        units = (self.unit("u1", *self.records), self.unit("u2", stranger))

        message = self.refused(units)
        self.assertIn("c99", message)

# ============================================== 요구가 어느 feature 에서 왔나

def feature_specs(count: int = 2) -> tuple[dict, dict]:
    """진짜 생성기로 만든 (ProductSpec, DesignSpec) 한 쌍.

    개수를 인자로 받는 이유는 하나다 - **capability 개수가 입력을 따라
    움직이는지** 보려면 입력을 바꿔 볼 수 있어야 한다.
    """
    #: 단계를 **밝힌다**. `journey.stage_of()` 는 이제 문장에서 맞히지 않고
    #: 밝히지 않으면 `unknown` 으로 둔다 (G0 실측 F-05). 밝히지 않으면 모든
    #: feature 가 overview 로 몰려 화면이 하나 줄고, 이 시험이 세는 단위 수가
    #: 함께 줄어든다 — 그것은 계획 층의 결함이 아니라 입력이 덜 말한 것이다.
    #: 전부 `work` 다 — 앞선 판에서 이 문장들("기능 N 을 쓴다", "조건 N-1")이
    #: 어느 어휘에도 걸리지 않아 실제로 `work` 로 떨어졌다. 같은 배정을 이제는
    #: **밝혀서** 만든다. 다른 단계로 흩으면 화면 수가 달라져 이 시험이 세는
    #: 것이 바뀌고, 그러면 계획 층을 재는 것이 아니라 입력을 바꾼 것이 된다.
    features = [
        feature(f"f{n}", f"기능 {n}", f"기능 {n} 을 쓴다",
                [f"조건 {n}-1", f"조건 {n}-2"], journey_stage="work")
        for n in range(1, count + 1)
    ]
    return product_body(features), design_body(features)


class FeatureRefTest(unittest.TestCase):
    """번역이 feature 연결을 함께 싣는다.

    `acceptance_criteria` 는 `features[*].acceptance` 를 평평하게 편 목록이라,
    싣지 않으면 "이 완료 조건이 어느 기능의 것인가"가 번역에서 사라진다.
    사라진 뒤에 명세를 다시 읽어 되살리는 방법은 쓰지 않는다 - 그것은
    커버리지 검사가 금지한 "입력에서 다시 계산"과 같은 모양이다.
    """

    def test_a_criterion_carries_the_feature_that_declared_it(self):
        features = [feature("f-track", "주문 조회", "어디쯤인지 본다",
                            ["상태를 본다", "지도를 본다"]),
                    feature("f-alert", "알림", "늦으면 알림", ["알림이 간다"])]
        records = reqs.criterion_requirements(product_body(features))

        self.assertEqual([r.feature_ref for r in records],
                         ["f-track", "f-track", "f-alert"])

    def test_two_features_writing_the_same_sentence_do_not_get_mixed_up(self):
        """평평하게 편 것이 순서까지 같으면 위치로 맞춘다."""
        features = [feature("f-a", "A", "a 한다", ["같은 문장"]),
                    feature("f-b", "B", "b 한다", ["같은 문장"])]

        self.assertEqual(reqs.criterion_feature_refs(product_body(features)),
                         ("f-a", "f-b"))

    def test_a_criterion_no_feature_declared_says_it_does_not_know(self):
        """대응이 없으면 조용히 버리지 않는다 - 요구는 남고 연결만 빈다."""
        features = [feature("f-a", "A", "a 한다", ["a 조건"])]
        product = product_body(
            features, acceptance_criteria=["a 조건", "손으로 덧붙인 조건"])

        self.assertEqual(reqs.criterion_feature_refs(product), ("f-a", ""))
        records = reqs.criterion_requirements(product)
        self.assertEqual([r.requirement_id for r in records], ["c1", "c2"])
        self.assertEqual(records[1].statement, "손으로 덧붙인 조건")

    def test_a_sentence_two_features_both_claim_is_left_unattributed(self):
        """어느 쪽인지 말할 수 없으면 한쪽을 고르지 않는다."""
        features = [feature("f-a", "A", "a 한다", ["공통 조건", "a 조건"]),
                    feature("f-b", "B", "b 한다", ["공통 조건"])]
        product = product_body(features, acceptance_criteria=["공통 조건"])

        self.assertEqual(reqs.criterion_feature_refs(product), ("",))

    def test_a_v1_product_without_features_has_no_feature_refs(self):
        """예전 기록에는 features 칸 자체가 없다. 막지 않는다."""
        records = reqs.criterion_requirements(PRODUCT)

        self.assertEqual([r.feature_ref for r in records], ["", ""])

    def test_a_screen_carries_its_one_related_feature(self):
        records = reqs.screen_requirements(
            design(screen_specs=[screen("목록", related_features=["f-track"])]))

        self.assertEqual(records[0].feature_ref, "f-track")

    def test_a_screen_shared_by_two_features_belongs_to_neither_alone(self):
        """공유 표면이다. 하나를 고르면 나머지 연결이 그 자리에서 사라진다."""
        records = reqs.screen_requirements(design(screen_specs=[
            screen("개요", related_features=["f-track", "f-alert"])]))

        self.assertEqual(records[0].feature_ref, reqs.SHARED_FEATURE_REF)

    def test_a_screen_without_related_features_has_no_ref(self):
        records = reqs.screen_requirements(design())

        self.assertEqual([r.feature_ref for r in records], ["", ""])

    def test_related_features_that_is_not_a_list_is_refused(self):
        with self.assertRaises(PlanningError) as ctx:
            reqs.screen_requirements(
                design(screen_specs=[screen("목록", related_features="f-track")]))

        self.assertIn("related_features", str(ctx.exception))
        self.assertIn("screen_specs[0]", str(ctx.exception))
        self.assertIn("str", str(ctx.exception))

    def test_a_flow_carries_the_feature_it_came_from(self):
        records = reqs.flow_requirements(design())

        self.assertEqual(records[0].feature_ref, "f-track")

    def test_a_feature_without_an_id_is_refused(self):
        features = [feature("", "A", "a 한다", ["a 조건"])]

        with self.assertRaises(PlanningError) as ctx:
            reqs.criterion_feature_refs(product_body(features))

        self.assertIn("features[0]", str(ctx.exception))
        self.assertIn("feature_id", str(ctx.exception))

    def test_a_feature_that_is_not_a_record_is_refused(self):
        with self.assertRaises(PlanningError) as ctx:
            reqs.criterion_feature_refs(dict(PRODUCT, features=["주문 조회"]))

        self.assertIn("features[0]", str(ctx.exception))
        self.assertIn("str", str(ctx.exception))

    def test_a_feature_acceptance_that_is_not_a_list_is_refused(self):
        broken = dict(feature("f-a", "A", "a 한다", ["a 조건"]),
                      acceptance="a 조건")

        with self.assertRaises(PlanningError) as ctx:
            reqs.criterion_feature_refs(dict(PRODUCT, features=[broken]))

        self.assertIn("acceptance", str(ctx.exception))
        self.assertIn("f-a", str(ctx.exception))

    def test_a_requirement_with_a_non_string_feature_ref_is_refused(self):
        with self.assertRaises(PlanningError) as ctx:
            Requirement(requirement_id="c1", kind="criterion",
                        source_ref="ProductSpec.acceptance_criteria[0]",
                        statement="a", feature_ref=7)

        self.assertIn("feature_ref", str(ctx.exception))
        self.assertIn("int", str(ctx.exception))

    def test_the_link_travels_with_the_requirement_not_with_the_spec(self):
        """번역이 끝난 뒤 명세가 사라져도 연결은 남아 있어야 한다.

        연결을 나중에 명세에서 다시 읽는 방식이면 이 테스트는 불가능하다 -
        그리고 그 방식은 번역이 틀렸을 때 연결도 같이 틀린다.
        """
        product, spec = feature_specs(2)
        records = requirements_from(product, spec)
        product.clear()
        spec.clear()

        # #75 이후 실제 생성기의 화면은 여정 단계의 것이라 여러 기능이
        # 공유한다 - 화면 요구의 연결은 *shared 다.
        self.assertEqual(
            sorted({r.feature_ref for r in records}),
            [reqs.SHARED_FEATURE_REF, "f1", "f2"])

    def test_every_requirement_from_the_real_generator_names_a_feature(self):
        """기능 이름이거나 공유 표면이다. 주인 없는 요구('')는 없어야 한다."""
        product, spec = feature_specs(3)
        records = requirements_from(product, spec)
        declared = [item["feature_id"] for item in product["features"]]

        for record in records:
            with self.subTest(requirement_id=record.requirement_id):
                self.assertIn(record.feature_ref,
                              declared + [reqs.SHARED_FEATURE_REF])


# ============================================== Requirement -> capability

class CapabilityBundleTest(unittest.TestCase):
    """capability 는 데이터에서 나온다. 개수를 코드가 정하지 않는다."""

    def bundles_for(self, product, spec, **options):
        return plan_bundles(requirements_from(product, spec), **options)

    def test_a_capability_is_the_feature_the_requirements_came_from(self):
        # #75 이후 여정 화면은 기능들이 공유하므로 *shared 묶음이 하나 선다.
        bundles = self.bundles_for(*feature_specs(2))

        self.assertEqual([b.capability for b in bundles],
                         ["f1", "f2", reqs.SHARED_FEATURE_REF])
        self.assertEqual(bundles[0].requirement_ids[:2], ("c1", "c2"))

    def test_the_number_of_capabilities_follows_the_input(self):
        """입력이 달라지면 개수도 달라진다 - 고정 규칙이면 그러지 않는다."""
        two = self.bundles_for(*feature_specs(2))
        three = self.bundles_for(*feature_specs(3))
        five = self.bundles_for(*feature_specs(5))

        # 기능 n개 + 공유 여정 화면 묶음 1개. 화면 수는 더 이상 기능 수를
        # 따라가지 않지만, capability 수는 여전히 입력을 따라 움직인다.
        self.assertEqual([len(two), len(three), len(five)], [3, 4, 6])

    def test_a_shared_surface_adds_a_capability_no_feature_owns(self):
        """capability 개수는 feature 개수에 묶여 있지 않다.

        기능 2개짜리 명세에 두 기능이 함께 쓰는 화면 하나를 더하면
        capability 는 3개가 된다. "feature 하나당 capability 하나" 라는 규칙이
        코드에 있었다면 여기서 2개가 나온다.
        """
        product, spec = feature_specs(2)
        spec["screen_specs"] = list(spec["screen_specs"]) + [
            screen("공유-개요", related_features=["f1", "f2"])]

        bundles = self.bundles_for(product, spec)

        self.assertEqual(len(bundles), 3)
        self.assertNotEqual(len(bundles), len(product["features"]))
        self.assertIn(reqs.SHARED_FEATURE_REF, [b.capability for b in bundles])

    def test_a_requirement_no_feature_claims_stands_alone(self):
        """모르는 요구를 아무 묶음에나 얹지 않는다. 얹으면 1:1 보다 나쁘다."""
        product, spec = feature_specs(2)
        product = dict(product, acceptance_criteria=list(
            product["acceptance_criteria"]) + ["아무 기능도 적지 않은 조건"])

        bundles = self.bundles_for(product, spec)
        names = [b.capability for b in bundles]

        self.assertEqual(len(bundles), 4)
        self.assertIn(f"{bundles_module.UNATTRIBUTED_PREFIX}c5", names)
        alone = [b for b in bundles if b.capability.startswith(
            bundles_module.UNATTRIBUTED_PREFIX)][0]
        self.assertEqual(alone.requirement_ids, ("c5",))

    def test_a_coarser_unit_key_puts_the_whole_capability_in_one_unit(self):
        """묶는 규칙은 부르는 쪽이 말한다. 이 층은 묶을 수 있게만 한다."""
        bundles = self.bundles_for(
            *feature_specs(2), unit_key=lambda r: r.feature_ref)

        self.assertEqual([len(b.units) for b in bundles], [1, 1, 1])
        # 기능 하나의 요구: 완료 조건 2 + 흐름 1. 화면은 *shared 묶음으로 간다.
        self.assertEqual(len(bundles[0].requirement_ids), 3)

    def test_by_default_each_requirement_is_its_own_unit(self):
        bundles = self.bundles_for(*feature_specs(2))

        self.assertEqual([len(b.units) for b in bundles], [3, 3, 3])

    def test_a_unit_that_spans_two_capabilities_is_refused(self):
        """무엇을 할 수 있게 되는 일인지 하나로 말할 수 없으면 순서도 없다."""
        with self.assertRaises(PlanningError) as ctx:
            self.bundles_for(*feature_specs(2), unit_key=lambda r: "전부")

        message = str(ctx.exception)
        self.assertIn("u1", message)
        self.assertIn("f1", message)
        self.assertIn("f2", message)

    def test_every_requirement_rides_in_exactly_one_bundle(self):
        product, spec = feature_specs(3)
        records = requirements_from(product, spec)

        bundles = plan_bundles(records)
        carried = [
            requirement_id for bundle in bundles
            for requirement_id in bundle.requirement_ids
        ]

        self.assertEqual(sorted(carried),
                         sorted(r.requirement_id for r in records))
        self.assertEqual(len(carried), len(records))
        self.assertEqual(
            carried_requirement_ids(bundles_module.bundled_units(bundles)),
            tuple(carried))

    def test_plan_bundles_runs_the_coverage_check_on_its_own_result(self):
        """묶고 정렬하다 하나를 흘려도 계획은 형식상 멀쩡하다.

        그래서 돌려주기 직전에 **bundle 이 실제로 들고 있는 unit** 이 실은
        요구를 다시 센다. 다음 회귀의 모양이다 - 묶는 규칙이 바뀌면서 조용히
        하나를 흘린다.
        """
        real_bundle = bundles_module.CapabilityBundle

        def losing_the_last_unit(*, capability, units, depends_on, phase):
            return real_bundle(capability=capability, units=tuple(units)[:-1],
                               depends_on=depends_on, phase=phase)

        records = requirements_from(*feature_specs(2))

        with mock.patch.object(bundles_module, "CapabilityBundle",
                               losing_the_last_unit),                 self.assertRaises(PlanningError) as ctx:
            plan_bundles(records)

        message = str(ctx.exception)
        self.assertIn("실리지 않았다", message)
        for record in records[-2:]:
            with self.subTest(requirement_id=record.requirement_id):
                self.assertIn(record.requirement_id, message)

    def test_a_bundle_carrying_nothing_is_refused(self):
        with self.assertRaises(PlanningError) as ctx:
            CapabilityBundle(capability="f1", units=())

        self.assertIn("f1", str(ctx.exception))
        self.assertIn("0개", str(ctx.exception))

    def test_a_bundle_without_a_name_is_refused(self):
        records = requirements_from(*feature_specs(1))
        unit = plan_units(records)[0]

        with self.assertRaises(PlanningError) as ctx:
            CapabilityBundle(capability="  ", units=(unit,))

        self.assertIn("capability", str(ctx.exception))

    def test_a_bundle_without_a_phase_is_refused(self):
        records = requirements_from(*feature_specs(1))
        unit = plan_units(records)[0]

        with self.assertRaises(PlanningError) as ctx:
            CapabilityBundle(capability="f1", units=(unit,), phase="  ")

        self.assertIn("phase", str(ctx.exception))


# ============================================== capability 사이의 순서

class CapabilityOrderTest(unittest.TestCase):
    """의존을 받아 항상 같은 순서를 낸다."""

    def test_a_capability_comes_after_what_it_waits_for(self):
        order = order_capabilities(["a", "b"], {"a": ["b"]})

        self.assertEqual(order, ("b", "a"))

    def test_capabilities_that_wait_for_nothing_keep_their_own_order(self):
        """사전순이 아니다 - 이름을 바꿨다고 착수 순서가 바뀌면 안 된다."""
        order = order_capabilities(["c", "a", "b"])

        self.assertEqual(order, ("c", "a", "b"))

    def test_a_chain_comes_out_in_one_line(self):
        order = order_capabilities(["a", "b", "c"], {"a": ["b"], "b": ["c"]})

        self.assertEqual(order, ("c", "b", "a"))

    def test_a_diamond_is_deterministic(self):
        order = order_capabilities(
            ["ui", "api", "db", "auth"],
            {"ui": ["api", "auth"], "api": ["db"], "auth": ["db"]})

        self.assertEqual(order, ("db", "api", "auth", "ui"))

    def test_the_same_input_orders_the_same_way_twice(self):
        names = ["ui", "api", "db"]
        dependencies = {"ui": ["api"], "api": ["db"]}

        self.assertEqual(order_capabilities(names, dependencies),
                         order_capabilities(names, dependencies))

    def test_bundles_come_out_in_dependency_order(self):
        """f1 은 f3 뒤로 밀린다. 아무것도 기다리지 않는 f2 는 그대로 앞에 선다."""
        product, spec = feature_specs(3)
        records = requirements_from(product, spec)

        bundles = plan_bundles(records, dependencies={"f1": ["f3"]})
        names = [b.capability for b in bundles]

        self.assertEqual(names, ["f2", "f3", reqs.SHARED_FEATURE_REF, "f1"])
        self.assertLess(names.index("f3"), names.index("f1"))
        self.assertEqual(bundles[names.index("f1")].depends_on, ("f3",))
        self.assertEqual(bundles[names.index("f3")].depends_on, ())

    def test_the_order_does_not_move_when_the_hash_seed_changes(self):
        """set 순회로 순서를 만들면 여기서 갈라진다 (별도 프로세스 둘)."""
        script = (
            "import tests.test_company_planning as t;"
            "from company.planning.requirements import requirements_from;"
            "from company.planning.bundles import plan_bundles;"
            "from company.planning.tiers import assign_tiers;"
            "product, spec = t.feature_specs(4);"
            "records = requirements_from(product, spec);"
            "bundles = plan_bundles(records,"
            " dependencies={'f1': ['f3'], 'f2': ['f4'], 'f4': ['f3']});"
            "grades = assign_tiers(bundles);"
            "print('|'.join(b.capability + ':' + ','.join(b.unit_ids)"
            " for b in bundles));"
            "print('|'.join(g.unit_id + '=' + g.tier for g in grades))"
        )
        outputs = []
        for seed in ("0", "1"):
            environment = dict(os.environ, PYTHONHASHSEED=seed,
                               PYTHONIOENCODING="utf-8")
            result = subprocess.run(
                [sys.executable, "-c", script], cwd=str(ROOT),
                env=environment, capture_output=True, text=True,
                encoding="utf-8")
            self.assertEqual(result.returncode, 0, result.stderr)
            outputs.append(result.stdout.strip())

        self.assertEqual(outputs[0], outputs[1])
        self.assertIn("f3", outputs[0])


class CapabilityOrderRefusalTest(unittest.TestCase):
    """순환과 유령 의존은 여기서 막는다.

    하네스의 `add_dependency()` 도 순환을 거부하지만, 거기서 터지면 절반만
    적재된 goal 이 남는다.
    """

    def refused(self, names, dependencies) -> str:
        with self.assertRaises(PlanningError) as ctx:
            order_capabilities(names, dependencies)
        return str(ctx.exception)

    def test_two_capabilities_waiting_for_each_other_are_refused(self):
        message = self.refused(["a", "b"], {"a": ["b"], "b": ["a"]})

        self.assertIn("순환", message)
        self.assertIn("a", message)
        self.assertIn("b", message)
        self.assertIn("2개", message)

    def test_a_cycle_of_three_names_all_three(self):
        """하나만 말하면 고치고 다시 돌리기를 반복하게 된다."""
        message = self.refused(
            ["a", "b", "c"], {"a": ["b"], "b": ["c"], "c": ["a"]})

        for name in ("a", "b", "c"):
            with self.subTest(capability=name):
                self.assertIn(name, message)
        self.assertIn("3개", message)

    def test_a_cycle_of_four_names_all_four(self):
        message = self.refused(
            ["ui", "api", "db", "auth"],
            {"ui": ["api"], "api": ["db"], "db": ["auth"], "auth": ["ui"]})

        for name in ("ui", "api", "db", "auth"):
            with self.subTest(capability=name):
                self.assertIn(name, message)
        self.assertIn("4개", message)

    def test_a_capability_that_waits_for_itself_is_refused(self):
        message = self.refused(["a", "b"], {"a": ["a"]})

        self.assertIn("순환", message)
        self.assertIn("a", message)

    def test_what_is_stuck_behind_a_cycle_is_told_apart_from_the_cycle(self):
        """사이클 뒤에 줄 서 있는 것은 자기 잘못이 아니다. 고칠 자리는 앞이다."""
        message = self.refused(
            ["a", "b", "later"],
            {"a": ["b"], "b": ["a"], "later": ["a"]})

        self.assertIn("사이클에 낀 capability 2개", message)
        self.assertIn("막혀", message)
        self.assertIn("later", message)

    def test_a_dependency_on_a_capability_that_does_not_exist_is_refused(self):
        message = self.refused(["a", "b"], {"a": ["없는것"]})

        self.assertIn("없는것", message)
        self.assertIn("a", message)

    def test_every_unknown_capability_is_named_not_just_the_first(self):
        message = self.refused(
            ["a"], {"a": ["유령1", "유령2"], "유령3": ["a"]})

        for name in ("유령1", "유령2", "유령3"):
            with self.subTest(capability=name):
                self.assertIn(name, message)
        self.assertIn("3개", message)

    def test_a_dependency_that_is_not_a_list_is_refused(self):
        message = self.refused(["a", "b"], {"a": "b"})

        self.assertIn("a", message)
        self.assertIn("str", message)

    def test_an_empty_dependency_name_is_refused(self):
        message = self.refused(["a", "b"], {"a": ["  "]})

        self.assertIn("a", message)

    def test_dependencies_that_are_not_pairs_are_refused(self):
        message = self.refused(["a"], [("a", ["b"], "덤")])

        self.assertIn("dependencies[0]", message)

    def test_dependencies_that_are_not_a_mapping_or_list_are_refused(self):
        message = self.refused(["a"], "a->b")

        self.assertIn("dependencies", message)
        self.assertIn("str", message)

    def test_an_empty_capability_list_is_refused(self):
        message = self.refused([], None)

        self.assertIn("0개", message)

    def test_plan_bundles_refuses_a_cycle_too(self):
        """계획을 세우는 자리에서도 막힌다 - 하네스까지 내려가지 않는다."""
        records = requirements_from(*feature_specs(2))

        with self.assertRaises(PlanningError) as ctx:
            plan_bundles(records, dependencies={"f1": ["f2"], "f2": ["f1"]})

        self.assertIn("순환", str(ctx.exception))
        self.assertIn("f1", str(ctx.exception))
        self.assertIn("f2", str(ctx.exception))

    def test_plan_bundles_refuses_a_dependency_on_a_ghost(self):
        records = requirements_from(*feature_specs(2))

        with self.assertRaises(PlanningError) as ctx:
            plan_bundles(records, dependencies={"f1": ["f9"]})

        self.assertIn("f9", str(ctx.exception))


# ============================================== 검증 등급

def grade(unit_id: str, tier: str):
    """등급표 항목 하나. 손으로 만든 표를 검사에 넣어 보기 위한 것이다."""
    return SimpleNamespace(unit_id=unit_id, capability="f1", phase="phase-1",
                           tier=tier)


class VerificationTierTest(unittest.TestCase):
    """unit 마다 정확히 하나의 등급.

    Project #3 은 task 56개마다 전체 스위트를 돌았다. 전부 좁게 돌면 반대로
    부딪히는 자리를 아무도 보지 않는다. 그래서 세 등급이고, 마지막 자리는
    반드시 전체다.
    """

    def setUp(self) -> None:
        product, spec = feature_specs(2)
        self.bundles = plan_bundles(requirements_from(product, spec))

    def test_the_last_unit_of_a_bundle_gets_integration(self):
        grades = tier_by_unit(assign_tiers(self.bundles))
        last_of_first = self.bundles[0].unit_ids[-1]

        self.assertEqual(grades[last_of_first], tiers_module.INTEGRATION)

    def test_the_last_unit_of_the_last_bundle_of_a_phase_gets_full(self):
        grades = tier_by_unit(assign_tiers(self.bundles))
        last_of_all = self.bundles[-1].unit_ids[-1]

        self.assertEqual(grades[last_of_all], tiers_module.FULL)

    def test_every_other_unit_gets_targeted(self):
        grades = tier_by_unit(assign_tiers(self.bundles))
        closing = {bundle.unit_ids[-1] for bundle in self.bundles}

        for bundle in self.bundles:
            for unit_id in bundle.unit_ids:
                if unit_id in closing:
                    continue
                with self.subTest(unit_id=unit_id):
                    self.assertEqual(grades[unit_id], tiers_module.TARGETED)

    def test_each_unit_gets_exactly_one_tier(self):
        assignments = assign_tiers(self.bundles)
        declared = [
            unit_id for bundle in self.bundles for unit_id in bundle.unit_ids]

        self.assertEqual(tiers_module.graded_unit_ids(assignments),
                         tuple(declared))
        self.assertEqual(len(set(tiers_module.graded_unit_ids(assignments))),
                         len(declared))
        for record in assignments:
            with self.subTest(unit_id=record.unit_id):
                self.assertIn(record.tier, tiers_module.TIERS)

    def test_exactly_one_full_when_the_plan_is_one_phase(self):
        assignments = assign_tiers(self.bundles)
        full = [r.unit_id for r in assignments if r.tier == tiers_module.FULL]

        self.assertEqual(len(full), 1)
        self.assertEqual(full[0], self.bundles[-1].unit_ids[-1])

    def test_each_phase_closes_with_its_own_full(self):
        product, spec = feature_specs(3)
        records = requirements_from(product, spec)
        bundles = plan_bundles(
            records, phase_of=lambda name: "A" if name == "f1" else "B")

        assignments = assign_tiers(bundles)
        full = [r.unit_id for r in assignments if r.tier == tiers_module.FULL]

        self.assertEqual(full, [bundles[0].unit_ids[-1],
                                bundles[-1].unit_ids[-1]])

    def test_the_tier_record_says_which_capability_and_phase(self):
        assignments = assign_tiers(self.bundles)

        self.assertEqual(assignments[0].capability, self.bundles[0].capability)
        self.assertEqual(assignments[0].phase, self.bundles[0].phase)

    def test_the_same_bundles_get_the_same_tiers_twice(self):
        self.assertEqual(assign_tiers(self.bundles),
                         assign_tiers(self.bundles))


class VerificationTierRefusalTest(unittest.TestCase):
    """등급이 실행 단위와 맞지 않으면 계획을 만들지 않는다."""

    def setUp(self) -> None:
        product, spec = feature_specs(2)
        self.bundles = plan_bundles(requirements_from(product, spec))
        self.assignments = assign_tiers(self.bundles)

    def refused(self, assignments) -> str:
        with self.assertRaises(PlanningError) as ctx:
            assert_every_unit_has_one_tier(self.bundles, assignments)
        return str(ctx.exception)

    def test_a_unit_left_out_of_the_table_is_refused_and_named(self):
        """등급 없는 unit 은 아무것도 돌리지 않고 끝난다."""
        dropped = self.assignments[3].unit_id

        message = self.refused(
            [r for r in self.assignments if r.unit_id != dropped])

        self.assertIn(dropped, message)
        self.assertIn("등급을 받지 못했다", message)

    def test_every_ungraded_unit_is_named_not_just_the_first(self):
        message = self.refused(self.assignments[:2])

        for record in self.assignments[2:]:
            with self.subTest(unit_id=record.unit_id):
                self.assertIn(record.unit_id, message)

    def test_the_check_reads_the_table_not_the_bundles(self):
        """표를 bundle 에서 다시 계산하면 이 테스트가 깨진다.

        bundle 은 그대로 두고 표만 절반을 준다. 검사가 표를 보지 않고 bundle
        에서 등급을 다시 만들면 표가 무엇이든 항상 통과한다.
        """
        message = self.refused(self.assignments[:6])

        self.assertIn("등급을 받지 못했다", message)
        self.assertIn(self.assignments[6].unit_id, message)

    def test_a_plan_with_no_full_tier_is_refused(self):
        """전체 회귀가 한 번도 돌지 않는 계획은 만들지 않는다."""
        no_full = [
            grade(r.unit_id,
                  tiers_module.INTEGRATION if r.tier == tiers_module.FULL
                  else r.tier)
            for r in self.assignments
        ]

        message = self.refused(no_full)

        self.assertIn("full", message)
        self.assertIn("0개", message)

    def test_a_unit_graded_twice_is_refused(self):
        doubled = list(self.assignments) + [
            grade(self.assignments[0].unit_id, tiers_module.FULL)]

        message = self.refused(doubled)

        self.assertIn(self.assignments[0].unit_id, message)
        self.assertIn("두 개 이상", message)

    def test_a_tier_for_a_unit_that_is_not_in_the_plan_is_refused(self):
        message = self.refused(
            list(self.assignments) + [grade("u99", tiers_module.TARGETED)])

        self.assertIn("u99", message)

    def test_a_tier_that_is_not_one_of_the_three_is_refused(self):
        table = [grade(r.unit_id, r.tier) for r in self.assignments]
        table[0] = grade(table[0].unit_id, "quick")

        message = self.refused(table)

        self.assertIn("quick", message)
        self.assertIn("targeted", message)

    def test_a_tier_record_with_an_unknown_tier_cannot_be_built(self):
        with self.assertRaises(PlanningError) as ctx:
            UnitVerification(unit_id="u1", capability="f1", phase="phase-1",
                             tier="quick")

        self.assertIn("quick", str(ctx.exception))
        self.assertIn("u1", str(ctx.exception))

    def test_a_tier_record_without_a_unit_id_cannot_be_built(self):
        with self.assertRaises(PlanningError) as ctx:
            UnitVerification(unit_id="  ", capability="f1", phase="phase-1",
                             tier="targeted")

        self.assertIn("unit_id", str(ctx.exception))

    def test_a_unit_that_sits_in_two_bundles_is_refused(self):
        """같은 일이 두 bundle 에 있으면 등급도 두 번 매겨진다."""
        first = self.bundles[0]
        twin = CapabilityBundle(capability="복제", units=first.units)

        with self.assertRaises(PlanningError) as ctx:
            assign_tiers([first, twin])

        self.assertIn("두 bundle", str(ctx.exception))
        self.assertIn(first.unit_ids[0], str(ctx.exception))

    def test_bundles_with_no_units_at_all_are_refused(self):
        with self.assertRaises(PlanningError) as ctx:
            assign_tiers([])

        self.assertIn("0개", str(ctx.exception))

    def test_something_that_is_not_a_bundle_is_refused(self):
        with self.assertRaises(PlanningError) as ctx:
            assign_tiers(["f1"])

        self.assertIn("bundles[0]", str(ctx.exception))
        self.assertIn("str", str(ctx.exception))


class PlanningVocabularyTest(unittest.TestCase):
    """planning 의 이름이 상태 기계의 어휘와 겹치지 않는다.

    `tests/test_company_graph.py::test_runtime_does_not_import_graph` 는 runtime
    여섯 파일에 그 낱말이 없을 것을 단언한다. planning 이 그 낱말로 의존 구조를
    부르기 시작하면, 어댑터를 거쳐 그 여섯 파일까지 번지기 쉽다. 여기서 미리
    막는다 - 이 층은 `dependencies` / `order` / `bundle` 로만 말한다.
    """

    def test_planning_does_not_borrow_the_state_machine_vocabulary(self):
        forbidden = "gra" + "ph"
        for path in sorted((ROOT / "company" / "planning").glob("*.py")):
            with self.subTest(path=path.name):
                self.assertNotIn(forbidden, path.read_text(encoding="utf-8"))

    def test_planning_does_not_import_the_harness(self):
        """이음매는 `company/adapters/engineering.py` 하나뿐이다."""
        for path in sorted((ROOT / "company" / "planning").glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            imported = []
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imported.extend(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom):
                    imported.append(node.module or "")
            with self.subTest(path=path.name):
                self.assertEqual(
                    [name for name in imported
                     if name.split(".")[0] == "harness"], [])


if __name__ == "__main__":
    unittest.main()
