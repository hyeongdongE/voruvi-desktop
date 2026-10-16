"""DESIGN_READY 이전 독립 비평 (G0 실측 F-07).

게이트는 **셀 수 있는 것**을 봤고, 그래서 F-05·F-06 이 둘 다 있는 설계를
통과시켰다. 6개 흐름이 전부 같은 경로여도 "모든 feature 가 흐름에 연결됐다"
는 참이기 때문이다.
"""

from __future__ import annotations

import ast
import json
import unittest
from pathlib import Path

from company.design import critic, journey
from company.product import inputs as product_inputs

PILOT = Path(__file__).resolve().parent.parent / "projects" / "focus-pilot"


G0_DESIGN = PILOT / "g0-designspec.json"


def g0_design() -> dict:
    """**진짜 G0 산출물.** 손으로 짓지 않는다.

    `DesignSpec-1f1bde5d768f` — project 4 가 DESIGN_READY 를 통과할 때
    실제로 저장된 payload 를 `company snapshot export` 로 꺼내 그대로 둔 것.

    앞선 판은 이것을 손으로 지었고, 그 fixture 는 진짜와 달랐다 —
    `related_features` 를 두 화면에서 `[]` 로 적었는데 진짜 기록은 세 화면
    모두 여섯 기능이 다 붙어 있다. 그 차이 하나로 당시의 `ORPHAN_RULE` 은
    **내가 지은 예시에서만** 걸렸다. 규칙에 맞춘 증거를 짓는 것이 task #168
    에서 리뷰가 지적한 바로 그 일이라, 여기서는 파일을 읽는다.
    """
    return json.loads(G0_DESIGN.read_text(encoding="utf-8"))


class TheG0DesignIsSentBackTest(unittest.TestCase):
    """게이트가 통과시킨 그 설계를 비평은 되돌린다."""

    def test_it_sends_the_g0_design_back(self):
        self.assertTrue(critic.sends_back(g0_design()),
                        "게이트가 통과시킨 설계를 비평도 통과시킨다")

    def test_the_fixture_is_the_real_artifact(self):
        """전제 — 이 파일이 진짜 기록이 아니면 아래 시험은 아무것도 재지 못한다."""
        spec = g0_design()
        self.assertEqual(spec["artifact_id"], "DesignSpec-1f1bde5d768f")
        self.assertEqual(spec["project_id"], 4)
        self.assertEqual(len(spec["user_flows"]), 6)
        self.assertEqual([len(s.get("verifies") or [])
                          for s in spec["screen_specs"]], [0, 21, 0])

    def test_it_names_all_three_shapes(self):
        rules = {rule for rule, _ in critic.findings(g0_design())}
        self.assertEqual(rules, {critic.JOURNEY_RULE, critic.UNIFORM_RULE,
                                 critic.ANONYMOUS_RULE})

    def test_identical_flow_paths_are_named(self):
        """6개 흐름이 전부 같은 경로 — 여정이 아니라 같은 문장을 여러 번."""
        found = dict(critic.findings(g0_design()))
        self.assertIn("경로는 하나뿐", found[critic.JOURNEY_RULE])

    def test_an_indistinguishable_mapping_is_named(self):
        """세 화면에 여섯 기능이 **똑같이** 붙었다 — F-05 가 남긴 자국."""
        found = dict(critic.findings(g0_design()))
        self.assertIn("어느 화면이든 붙은 기능이 똑같다", found[critic.UNIFORM_RULE])

    def test_a_design_that_could_be_any_product_is_named(self):
        """판별력 — 근거가 아무것도 배제하지 못하면 근거가 아니다."""
        found = dict(critic.findings(g0_design()))
        self.assertIn("어느 제품의 것인지", found[critic.ANONYMOUS_RULE])


class TheCriticDoesNotSendBackAGoodDesignTest(unittest.TestCase):
    """**대조군이 없으면 판별한 것이 아니다.**

    무엇이든 되돌리는 비평은 아무것도 말하지 않는다. 지금 파일럿 설계는
    되돌아가지 않아야 한다 — fixture 를 손으로 짓지 않고 실제 입력에서 만든다.
    """

    def current(self) -> dict:
        features = list(product_inputs.load(PILOT / "inputs.json").features)
        flows, screens = journey.user_journey(features)
        return {"user_flows": flows, "screen_specs": screens}

    def test_the_current_pilot_design_passes(self):
        found = critic.findings(self.current())
        self.assertEqual(found, [], f"정상 설계를 되돌린다: {found}")

    def test_each_rule_is_individually_survivable(self):
        """세 규칙 각각이 정상 설계에서 걸리지 않는다."""
        rules = {rule for rule, _ in critic.findings(self.current())}
        for rule in (critic.JOURNEY_RULE, critic.UNIFORM_RULE,
                     critic.ANONYMOUS_RULE):
            self.assertNotIn(rule, rules)


class EachRuleIsolatedTest(unittest.TestCase):
    """규칙 하나씩 — 셋이 함께 걸려 서로를 가리지 않게."""

    def base(self) -> dict:
        return {
            "user_flows": [
                {"flow_id": "a", "steps": ["jr-entry", "jr-work"]},
                {"flow_id": "b", "steps": ["jr-entry", "jr-overview"]}],
            "screen_specs": [
                {"screen_id": "jr-work", "purpose": "집중 세션을 돌린다",
                 "primary_action": "집중 시작", "verifies": ["조건"],
                 "related_features": ["f-run"]},
                {"screen_id": "jr-overview", "purpose": "돌아본다",
                 "primary_action": "기록 확인", "verifies": ["조건"],
                 "related_features": ["f-history"]}],
        }

    def test_the_base_is_clean(self):
        self.assertEqual(critic.findings(self.base()), [])

    def test_one_flow_alone_is_not_a_contradiction(self):
        """흐름이 하나뿐이면 '전부 같은 경로' 는 모순이 아니다."""
        spec = self.base()
        spec["user_flows"] = [spec["user_flows"][0]]
        rules = {rule for rule, _ in critic.findings(spec)}
        self.assertNotIn(critic.JOURNEY_RULE, rules)

    def test_flows_without_steps_are_not_one_path(self):
        """**길을 적지 않은 것은 모두 같은 길을 가는 것이 아니다.**

        리뷰 F-2: `steps` 를 안 적은 흐름 2개가 `"경로는 하나뿐이다: ()."`
        로 걸렸다. 계약(`design.py`)도 게이트(`quality.py`)도 빈 steps 를
        막지 않아 실제로 도달한다. `UNIFORM_RULE` 은 같은 가드를 처음부터
        갖고 있었는데 이 규칙에만 없었다.
        """
        spec = self.base()
        for flow in spec["user_flows"]:
            flow["steps"] = []
        rules = {rule for rule, _ in critic.findings(spec)}
        self.assertNotIn(critic.JOURNEY_RULE, rules)

    def test_a_written_flow_beside_an_unwritten_one_is_not_one_path(self):
        """**섞인 경우** — 리뷰 R-1 이 잡은 자리.

        `test_flows_without_steps_are_not_one_path` 는 *모든* 흐름의 steps 를
        비우므로, `len(walked) > 1` 을 `len(flows) > 1` 로 되돌리는 변이가
        그 시험 아래서도 통과한다. 실제 흐름 하나와 빈 흐름 하나가 섞이면
        `walked` 는 1개라 걸리지 않아야 하는데, `flows` 를 세면 2개가 되어
        **경로가 하나뿐이라고 말한다.** 그 부분 되돌림을 여기서 막는다.
        """
        spec = self.base()
        spec["user_flows"][1]["steps"] = []
        rules = {rule for rule, _ in critic.findings(spec)}
        self.assertNotIn(critic.JOURNEY_RULE, rules)

    def test_single_screen_flows_are_still_walked(self):
        """**화면 하나짜리 여정도 걸어간 여정이다** — 리뷰 R-2.

        가드를 `if len(flow["steps"]) > 1` 로 좁히면 한 화면짜리 흐름이
        통째로 버려져 규칙이 조용히 과소 발화한다. 같은 화면 하나만 가리키는
        흐름 둘은 **경로가 하나뿐인 것이 맞다.**
        """
        spec = self.base()
        for flow in spec["user_flows"]:
            flow["steps"] = ["jr-work"]
        rules = {rule for rule, _ in critic.findings(spec)}
        self.assertIn(critic.JOURNEY_RULE, rules)

    def test_step_order_distinguishes_two_paths(self):
        """**같은 화면을 다른 순서로 지나면 다른 길이다.**

        변이 실측 M11: `paths` 를 `tuple(sorted(...))` 로 바꿔도 26개가 전부
        통과했다. 정렬하면 `[a,b]` 와 `[b,a]` 가 같은 경로로 보여 **서로 다른
        두 여정이 하나로 뭉개진다** — 과잉 발화 방향이다.

        `related_features` 는 집합이라 정렬해야 하고 `steps` 는 수열이라
        정렬하면 안 된다. 두 시험이 서로 반대 방향을 지킨다.
        """
        spec = self.base()
        spec["user_flows"][0]["steps"] = ["jr-work", "jr-overview"]
        spec["user_flows"][1]["steps"] = ["jr-overview", "jr-work"]
        rules = {rule for rule, _ in critic.findings(spec)}
        self.assertNotIn(critic.JOURNEY_RULE, rules,
                         "순서가 다른 두 경로를 하나로 본다")

    def test_identical_paths_alone_trigger_the_journey_rule(self):
        spec = self.base()
        spec["user_flows"][1]["steps"] = ["jr-entry", "jr-work"]
        rules = {rule for rule, _ in critic.findings(spec)}
        self.assertEqual(rules, {critic.JOURNEY_RULE})

    def test_an_identical_mapping_alone_triggers_the_uniform_rule(self):
        spec = self.base()
        spec["screen_specs"][1]["related_features"] = list(
            spec["screen_specs"][0]["related_features"])
        rules = {rule for rule, _ in critic.findings(spec)}
        self.assertEqual(rules, {critic.UNIFORM_RULE})

    def test_a_differing_mapping_is_not_flagged(self):
        """한 화면만 달라도 그 연결은 무언가를 구분한다."""
        rules = {rule for rule, _ in critic.findings(self.base())}
        self.assertNotIn(critic.UNIFORM_RULE, rules)

    def test_a_single_screen_is_not_an_indistinguishable_mapping(self):
        """**하나뿐인 것은 구분되지 않는 것이 아니다.**

        변이 실측 M5: `len(screens) > 1` 을 지워도 22개가 전부 통과했다.
        화면이 하나인 설계는 "어느 화면이든 똑같다" 가 공허하게 참이라
        되돌려지는데, 그것은 정상 설계를 막는 방향이다.
        """
        spec = self.base()
        spec["screen_specs"] = [spec["screen_specs"][0]]
        spec["user_flows"] = [spec["user_flows"][0]]
        rules = {rule for rule, _ in critic.findings(spec)}
        self.assertNotIn(critic.UNIFORM_RULE, rules)

    def test_the_verdict_does_not_depend_on_declaration_order(self):
        """**같은 집합을 다른 순서로 적었다고 판정이 달라지지 않는다.**

        변이 실측 M7: 기능 목록의 `sorted` 를 지워도 22개가 전부 통과했다.
        정렬이 없으면 `["a","b"]` 와 `["b","a"]` 가 다른 집합으로 보여
        **똑같은 연결이 구분되는 연결로 둔갑한다.** task #167 에서 순서
        의존을 하나 지웠는데 여기서 같은 것을 다시 들여올 뻔했다.
        """
        spec = self.base()
        for screen in spec["screen_specs"]:
            screen["related_features"] = ["f-run", "f-history"]
        forward = {rule for rule, _ in critic.findings(spec)}
        spec["screen_specs"][1]["related_features"] = ["f-history", "f-run"]
        reversed_ = {rule for rule, _ in critic.findings(spec)}
        self.assertIn(critic.UNIFORM_RULE, forward)
        self.assertEqual(forward, reversed_, "적은 순서가 판정을 바꾼다")

    def test_declaring_nothing_is_not_the_same_as_declaring_the_same(self):
        """**아무 데도 기능을 안 붙인 것은 이 규칙이 말할 바가 아니다.**

        `related_features` 가 전부 비면 집합은 하나로 같지만, 그것은 "구분이
        없다" 가 아니라 "적지 않았다" 다. G0 은 후자를 증명하지 않았으므로
        걸지 않는다 — 증명되지 않은 규칙을 끼워 넣지 않기 위한 자리다.
        """
        spec = self.base()
        for screen in spec["screen_specs"]:
            screen["related_features"] = []
        rules = {rule for rule, _ in critic.findings(spec)}
        self.assertNotIn(critic.UNIFORM_RULE, rules)

    def test_either_field_alone_makes_a_screen_speak(self):
        """**목적이든 주 행동이든, 하나만 제품의 말이어도 말한 것이다.**

        변이 실측 M8·M9: `or` 를 `and` 로 바꿔도, `primary_action` 을 아예
        보지 않게 해도 24개가 전부 통과했다. 두 변이 모두 규칙을 **더 자주**
        걸리게 하거나 한 칸을 못 보게 하는데 아무 시험도 재지 않았다.
        """
        shape = journey._SCREEN_SHAPES["overview"]
        for spoken_field, constant_field in (
                ("purpose", "primary_action"), ("primary_action", "purpose")):
            with self.subTest(제품의_말=spoken_field):
                spec = self.base()
                for screen in spec["screen_specs"]:
                    screen["purpose"] = shape["purpose"]
                    screen["primary_action"] = shape["primary_action"]
                spec["screen_specs"][0][spoken_field] = "집중 세션을 돌린다"
                rules = {rule for rule, _ in critic.findings(spec)}
                self.assertNotIn(critic.ANONYMOUS_RULE, rules,
                                 f"{spoken_field} 하나로는 말한 것이 아니라고 본다")

    def test_a_design_with_no_screens_is_not_called_anonymous(self):
        """**화면이 없는 것은 익명이 아니다 — 설계가 아직 없는 것이다.**

        변이 실측 M10: `screens and not spoken` 에서 `screens` 를 지워도
        24개가 전부 통과했다. 빈 설계가 "어느 제품인지 말하지 않는다" 로
        되돌려지는데, 그것은 이 규칙이 말할 바가 아니다.
        """
        rules = {rule for rule, _ in critic.findings(
            {"user_flows": [], "screen_specs": []})}
        self.assertNotIn(critic.ANONYMOUS_RULE, rules)

    def test_one_spoken_screen_is_enough_to_have_a_name(self):
        """전부 상수여야 익명이다 — 하나라도 제품의 말이면 아니다."""
        spec = self.base()
        shape = journey._SCREEN_SHAPES["overview"]
        spec["screen_specs"][1]["purpose"] = shape["purpose"]
        spec["screen_specs"][1]["primary_action"] = shape["primary_action"]
        rules = {rule for rule, _ in critic.findings(spec)}
        self.assertNotIn(critic.ANONYMOUS_RULE, rules)


class TheKnownOverFiringTest(unittest.TestCase):
    """**알면서 남긴 과잉 발화를 시험으로 고정한다.**

    리뷰 F-1: **모든 feature 가 같은 화면에서 관측되면** `journey.py` 가
    구조적으로 모든 화면에 모든 기능을 붙이므로(`or stage in ALWAYS_STAGES`)
    `uniform` 이 걸린다. 흐름까지 같은 경로가 되면 `journey` 도 걸린다.

    **"단계가 하나뿐이면 반드시" 가 아니다** (리뷰 R-3 의 정정). 실측 반례:
    `work 1개` -> `['uniform']` 만 (흐름이 하나라 journey 는 안 걸린다),
    `work 1 + 미선언 1` -> `[]` (단계는 하나뿐인데 사는 화면이 갈린다).

    좁히지 않기로 했다 — 좁히려면 제품이 단계를 선언했는지를 봐야 하는데
    G0 의 과거 feature 들은 선언하지 않았으므로 그 조건을 걸면 정작 G0 이
    지나간다 (AC2 가 깨진다). **대신 경계를 여기 못박는다.** 누군가 이
    동작을 바꾸면 이 시험이 깨지고, 그때 `critic.py` 의 「이 비평이 지나치게
    되돌리는 것」 을 다시 읽게 된다.
    """

    def feature(self, fid, name, stage):
        return {"feature_id": fid, "name": name, "journey_stage": stage,
                "user_task": f"{name} 한다", "acceptance": [f"{name} 가 된다"]}

    def test_a_single_stage_product_is_sent_back_too(self):
        """제품 고유 문구를 갖춘 정상 설계인데도 되돌아간다 — 알려진 한계."""
        feats = [self.feature("f-a", "집중 세션 시작", "work"),
                 self.feature("f-b", "세션 중단", "work")]
        flows, screens = journey.user_journey(feats)
        rules = {rule for rule, _ in critic.findings(
            {"user_flows": flows, "screen_specs": screens})}
        self.assertEqual(rules, {critic.JOURNEY_RULE, critic.UNIFORM_RULE},
                         "알려진 과잉 발화가 바뀌었다 — 문서의 한계 절을 다시 보라")
        self.assertNotIn(critic.ANONYMOUS_RULE, rules,
                         "문구는 제품의 것이므로 익명은 아니다")

    def test_two_stages_are_not_sent_back(self):
        """단계가 둘이면 걸리지 않는다 — 과잉 발화가 무차별은 아니다."""
        feats = [self.feature("f-a", "집중 세션 시작", "work"),
                 self.feature("f-b", "목표 입력", "intake")]
        flows, screens = journey.user_journey(feats)
        self.assertEqual(critic.findings(
            {"user_flows": flows, "screen_specs": screens}), [])


class TheCriticIsIndependentTest(unittest.TestCase):
    """만든 쪽의 판단을 근거로 쓰지 않는다."""

    def source(self) -> str:
        return Path(critic.__file__).read_text(encoding="utf-8")

    def names_used(self) -> set[str]:
        """**실행되는 코드가 부르는 이름들.**

        원문을 문자열로 뒤지면 "review 를 쓰지 않는다" 고 적은 설명문에
        `review` 가 있다는 이유로 걸린다 — 하지 않는다고 적은 것을 한다고
        읽는 셈이다. 이름은 파서에게 묻는다.
        """
        tree = ast.parse(self.source())
        used = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Name):
                used.add(node.id)
            elif isinstance(node, ast.Attribute):
                used.add(node.attr)
            elif isinstance(node, ast.alias):
                used.add(node.name.split(".")[-1])
                if node.asname:
                    used.add(node.asname)
            elif isinstance(node, ast.ImportFrom) and node.module:
                used.add(node.module.split(".")[-1])
        return used

    def test_it_does_not_read_the_makers_verdict(self):
        """`DesignLead.design()` 이 이미 돌린 판단을 다시 세지 않는다."""
        used = self.names_used()
        for name in ("review", "quality", "ReviewResult", "Verdict",
                     "visual_verdict", "problems_of"):
            self.assertNotIn(name, used, f"만든 쪽의 {name} 을 근거로 쓴다")

    def test_it_does_not_wire_itself_into_the_gate(self):
        used = self.names_used()
        for name in ("QUALITY", "advance", "transition", "gates"):
            self.assertNotIn(name, used, f"스스로 {name} 에 손을 댄다")

    def test_the_selection_never_matches_on_a_message(self):
        """규칙을 이유 문장으로 고르지 않는다 — 실행되는 코드에서 본다."""
        body = ast.unparse(ast.parse(self.source()))
        self.assertNotIn("in why", body, "이유 문장을 부분문자열로 뒤진다")

    def test_problems_returns_reasons_not_tags(self):
        """**`problems()` 는 사람이 읽을 이유를 준다 — 표식이 아니라.**

        변이 실측 F-5: `[why for _rule, why in ...]` 을
        `[rule for rule, _why in ...]` 로 바꿔도 26개가 전부 통과했다.
        공개 함수이고 docstring 이 "되돌릴 이유들" 을 약속하는데 그 내용을
        재는 시험이 없었다 — `len()` 만 보고 있었다.
        """
        found = critic.findings(g0_design())
        problems = critic.problems(g0_design())
        self.assertEqual(problems, [why for _rule, why in found])
        tags = {rule for rule, _why in found}
        for problem in problems:
            self.assertNotIn(problem, tags, "이유 자리에 표식이 왔다")
            self.assertGreater(len(problem), 20, f"이유가 너무 짧다: {problem!r}")

    def test_the_frozen_fixture_still_matches_the_live_constants(self):
        """**얼어붙은 fixture 가 규칙의 죽음을 가리지 못하게.**

        리뷰 F-4: `ANONYMOUS_RULE` 의 판별은 `journey._SCREEN_SHAPES` 와의
        정확한 문자열 일치다. 만든 쪽이 상수 문구를 한 글자만 고치면 규칙은
        조용히 아무것도 걸지 않는데, G0 fixture 는 얼어 있으므로 계속
        통과한다 — **규칙이 죽어도 시험은 초록이다.**

        그래서 결합을 직접 못박는다. 상수가 움직이면 여기서 먼저 깨진다.
        """
        shapes = {str(shape.get("purpose") or "")
                  for shape in journey._SCREEN_SHAPES.values()}
        actions = {str(shape.get("primary_action") or "")
                   for shape in journey._SCREEN_SHAPES.values()}
        for screen in g0_design()["screen_specs"]:
            self.assertIn(screen["purpose"], shapes,
                          "G0 fixture 의 문구가 현재 단계 상수에 없다 — "
                          "상수가 바뀌었다면 ANONYMOUS_RULE 은 이미 죽어 있다")
            self.assertIn(screen["primary_action"], actions,
                          "G0 fixture 의 주 행동이 현재 단계 상수에 없다")

    def test_rewriting_a_message_does_not_change_the_verdict(self):
        real = critic.findings
        spec = g0_design()
        before = len(critic.problems(spec))
        try:
            critic.findings = lambda s: [(rule, "다른 말")
                                         for rule, _ in real(s)]
            after = len(critic.problems(spec))
        finally:
            critic.findings = real
        self.assertEqual(before, after, "문구를 바꾸자 판정이 달라졌다")


class TheCriticHoldsNoThresholdTest(unittest.TestCase):
    """세어서 판정하지 않는다 — G0 이 증명하지 않은 규칙을 넣지 않는다."""

    ALLOWED_MODULE_NAMES = {"JOURNEY_RULE", "UNIFORM_RULE", "ANONYMOUS_RULE"}

    def tree(self):
        return ast.parse(Path(critic.__file__).read_text(encoding="utf-8"))

    def test_it_declares_no_constant_beyond_the_allowed_set(self):
        assigned = set()
        for node in self.tree().body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        assigned.add(target.id)
                    elif isinstance(target, ast.Tuple):
                        assigned.update(e.id for e in target.elts
                                        if isinstance(e, ast.Name))
            elif isinstance(node, ast.AnnAssign) and isinstance(
                    node.target, ast.Name):
                assigned.add(node.target.id)
        self.assertEqual(assigned - self.ALLOWED_MODULE_NAMES, set(),
                         "선언되지 않은 상수가 생겼다 — 제품 지식일 수 있다")

    def test_the_only_numbers_are_structural(self):
        """`> 1` 은 '여럿인가' 이지 임계값이 아니다. 그 외 숫자는 없다."""
        numbers = [node.value for node in ast.walk(self.tree())
                   if isinstance(node, ast.Constant)
                   and isinstance(node.value, (int, float))
                   and not isinstance(node.value, bool)]
        #: 0 은 `sorted(paths)[0]` 의 첨자, 1 은 `len(...) > 1` 의 "여럿인가".
        #: 둘 다 자리를 가리키는 수이지 판정 임계값이 아니다.
        self.assertEqual(sorted(set(numbers)), [0, 1],
                         f"구조적이지 않은 숫자가 있다: {numbers}")

    def test_the_known_limit_is_written_down(self):
        """이 비평이 **못 잡는 것**을 적어 둔다.

        세 규칙 모두 구조적 모순만 본다. 화면 문구가 제품의 말이기만 하면
        그 말이 **좋은 설계인지**는 묻지 않는다 — 그것은 셀 수 없고 이
        비평의 범위가 아니다. 사람이 볼 자리가 남아 있다는 뜻이다.
        """
        source = Path(critic.__file__).read_text(encoding="utf-8")
        self.assertIn("하지 않는 것", source)
        self.assertIn("배선하지 않는다", source)


if __name__ == "__main__":
    unittest.main()
