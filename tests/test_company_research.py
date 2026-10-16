"""조사 필요성 판정 — `company/research/`.

G0 파일럿 F-01 이 이 패키지를 만들었다. `pricing` / `distribution` 을 조사하지
않기로 판정했는데(Founder 필수조건이 "결제 없음"), 게이트가 "근거가 비어 있다" 로
막았다. 게이트는 **"조사 안 함" 과 "조사 불필요" 를 구분하지 못했다.**

빠진 것은 게이트의 규칙이 아니라 **판단이 남을 자리**였다. 여기서 확인하는 것은
그 자리가 실제로 판단을 담고, 판단이 **계산되며**, 그 계산에 제품 지식이 들어 있지
않다는 것이다.
"""

from __future__ import annotations

import ast
import json
import pathlib
import tempfile
import unittest

from company import research
from company.research import necessity, plan

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
DECISION_MODULE = REPO_ROOT / "company" / "research" / "necessity.py"
PILOT_PLAN = REPO_ROOT / "projects" / "focus-pilot" / "research-plan.json"

#: `projects/focus-pilot/RESEARCH-DECISION.md` 의 표 10줄.
#: 'RESEARCH (얕게)' / 'RESEARCH (깊게)' 는 RESEARCH 로 본다 — 깊이는 판정이
#: 아니라 실행의 문제다.
PILOT_ROWS = (
    ("problem", "kill", "none", "RESEARCH"),
    ("target_user", "scope", "none", "RESEARCH"),
    ("market", "scope", "none", "RESEARCH"),
    ("competitor", "scope", "none", "RESEARCH"),
    ("alternatives", "scope", "none", "RESEARCH"),
    ("customer", "scope", "none", "RESEARCH"),
    ("pricing", "cosmetic", "none", "SKIP"),
    ("distribution", "cosmetic", "none", "SKIP"),
    ("design_ux_pattern", "scope", "partial", "RESEARCH"),
    ("technical_feasibility", "scope", "sufficient", "SKIP"),
)


class DecisionRuleTest(unittest.TestCase):
    """판정은 두 입력만 본다. 같은 입력이면 언제나 같은 답이다."""

    def test_it_takes_exactly_two_inputs(self) -> None:
        import inspect
        params = list(inspect.signature(necessity.decide).parameters)
        self.assertEqual(params, ["impact", "evidence"])

    def test_the_pilot_table_reproduces_row_for_row(self) -> None:
        """RESEARCH-DECISION.md 의 10줄이 그대로 나와야 한다."""
        for topic, impact, evidence, expected in PILOT_ROWS:
            with self.subTest(topic=topic):
                self.assertEqual(necessity.decide(impact, evidence), expected)

    def test_what_we_can_already_answer_is_not_researched(self) -> None:
        for impact in necessity.IMPACTS:
            with self.subTest(impact=impact):
                self.assertEqual(
                    necessity.decide(impact, necessity.EVIDENCE_SUFFICIENT),
                    necessity.SKIP)

    def test_what_changes_no_decision_is_not_asked(self) -> None:
        for evidence in necessity.EVIDENCE_LEVELS:
            with self.subTest(evidence=evidence):
                self.assertEqual(
                    necessity.decide(necessity.IMPACT_COSMETIC, evidence),
                    necessity.SKIP)

    def test_what_cannot_be_observed_becomes_an_assumption(self) -> None:
        """ASSUME 과 SKIP 은 다른 결정이다.

        ASSUME 은 Claim 을 남기고(출처가 assumption 이라 게이트를 열지 못한다),
        SKIP 은 그 자리를 아예 만들지 않는다. 앞은 "모르는 채로 간다" 는 기록이고
        뒤는 "이 물음은 우리 것이 아니다" 라는 범위 선언이다.
        """
        for impact in (necessity.IMPACT_KILL, necessity.IMPACT_SCOPE):
            with self.subTest(impact=impact):
                self.assertEqual(
                    necessity.decide(impact, necessity.EVIDENCE_UNOBSERVABLE),
                    necessity.ASSUME)

    def test_a_kill_level_uncertainty_is_always_researched(self) -> None:
        """틀리면 제품이 없어지는 물음은 가정으로 넘기지 않는다."""
        for evidence in (necessity.EVIDENCE_NONE, necessity.EVIDENCE_PARTIAL):
            with self.subTest(evidence=evidence):
                self.assertEqual(
                    necessity.decide(necessity.IMPACT_KILL, evidence),
                    necessity.RESEARCH)

    def test_unknown_inputs_are_refused_with_what_was_expected(self) -> None:
        with self.assertRaises(necessity.NecessityError) as caught:
            necessity.decide("아무거나", necessity.EVIDENCE_NONE)
        self.assertIn("가능", str(caught.exception))
        with self.assertRaises(necessity.NecessityError):
            necessity.decide(necessity.IMPACT_SCOPE, "아무거나")

    def test_every_decision_is_one_of_the_declared_three(self) -> None:
        for impact in necessity.IMPACTS:
            for evidence in necessity.EVIDENCE_LEVELS:
                self.assertIn(necessity.decide(impact, evidence),
                              necessity.DECISIONS)


class TheRuleHoldsNoProductKnowledgeTest(unittest.TestCase):
    """`company/metrics/decision.py` 에 숫자가 없는 것과 같은 원칙이다.

    여기에 topic 이름이 박히면 그것은 모든 제품에 적용되는 보편적 진리가 된다.
    결제가 핵심인 제품에게 가격 조사는 생사가 걸린 물음이고, 결제가 없는 제품에게는
    결정에 들어가지 않는다.
    """

    def source(self) -> str:
        return DECISION_MODULE.read_text(encoding="utf-8")

    def test_the_module_holds_no_numeric_constant(self) -> None:
        numbers = [
            node.value for node in ast.walk(ast.parse(self.source()))
            if isinstance(node, ast.Constant)
            and isinstance(node.value, (int, float))
            and not isinstance(node.value, bool)
        ]
        self.assertEqual(numbers, [], f"임계값이 박혀 있다: {numbers}")

    def test_the_module_names_no_topic(self) -> None:
        """docstring 도 본다 — 예시로 적힌 이름이 다음 사람에게는 규칙이 된다."""
        source = self.source()
        forbidden = [name for name in
                     ("pricing", "distribution", "customer", "problem",
                      "competitor", "market", "target_user", "alternatives")
                     if name in source]
        self.assertEqual(forbidden, [],
                         f"제품의 topic 이름이 판정 코드에 있다: {forbidden}")


class PlanFileTest(unittest.TestCase):
    """계획은 **추적되는 파일**에 있고, 판정은 그 파일이 적지 않는다."""

    def write(self, payload) -> pathlib.Path:
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".json", delete=False, encoding="utf-8")
        with handle:
            if isinstance(payload, str):
                handle.write(payload)
            else:
                json.dump(payload, handle, ensure_ascii=False)
        path = pathlib.Path(handle.name)
        self.addCleanup(path.unlink)
        return path

    def valid(self, **overrides) -> dict:
        entry = {"topic": "무엇", "impact": "scope",
                 "internal_evidence": "none", "rationale": "왜 알아보는가"}
        entry.update(overrides)
        return {"project": "시험", "uncertainties": [entry]}

    # ---------------------------------------------------------- 실패 케이스

    def test_an_unknown_impact_is_refused_with_its_place(self) -> None:
        path = self.write(self.valid(impact="치명적"))
        with self.assertRaises(plan.ResearchPlanError) as caught:
            plan.load_plan(path)
        message = str(caught.exception)
        self.assertIn("uncertainties[0].impact", message)
        self.assertIn("치명적", message)
        self.assertIn("가능", message)

    def test_an_empty_rationale_is_refused(self) -> None:
        path = self.write(self.valid(rationale="   "))
        with self.assertRaises(plan.ResearchPlanError) as caught:
            plan.load_plan(path)
        self.assertIn("uncertainties[0].rationale", str(caught.exception))

    def test_a_top_level_array_is_refused(self) -> None:
        path = self.write([{"topic": "무엇"}])
        with self.assertRaises(plan.ResearchPlanError) as caught:
            plan.load_plan(path)
        self.assertIn("최상위가 객체여야 한다", str(caught.exception))

    def test_an_unreadable_file_is_refused(self) -> None:
        path = self.write("{쓰레기")
        with self.assertRaises(plan.ResearchPlanError) as caught:
            plan.load_plan(path)
        self.assertIn("읽을 수 없다", str(caught.exception))

    def test_a_missing_file_is_refused(self) -> None:
        with self.assertRaises(plan.ResearchPlanError):
            plan.load_plan("/없는/자리/research-plan.json")

    def test_uncertainties_must_be_an_array(self) -> None:
        path = self.write({"project": "시험", "uncertainties": {"a": 1}})
        with self.assertRaises(plan.ResearchPlanError) as caught:
            plan.load_plan(path)
        self.assertIn("배열이어야 한다", str(caught.exception))

    def test_a_duplicate_topic_is_refused(self) -> None:
        payload = self.valid()
        payload["uncertainties"].append(dict(payload["uncertainties"][0]))
        path = self.write(payload)
        with self.assertRaises(plan.ResearchPlanError) as caught:
            plan.load_plan(path)
        self.assertIn("중복", str(caught.exception))

    # ------------------------------------------------- 판정은 계산된다

    def test_a_file_that_writes_its_own_decision_is_refused(self) -> None:
        """파일이 판정을 적을 수 있으면 판정 규칙은 장식이다."""
        path = self.write(self.valid(decision="SKIP"))
        with self.assertRaises(plan.ResearchPlanError) as caught:
            plan.load_plan(path)
        self.assertIn("계산된다", str(caught.exception))

    def test_the_decision_comes_from_the_rule_not_the_file(self) -> None:
        path = self.write(self.valid(impact="cosmetic"))
        loaded = plan.load_plan(path)
        self.assertEqual(loaded.uncertainties[0].decision, necessity.SKIP)
        self.assertEqual(
            loaded.uncertainties[0].decision,
            necessity.decide("cosmetic", "none"))

    def test_a_topic_absent_from_the_plan_is_researched(self) -> None:
        """선언을 빠뜨리는 것이 조사를 건너뛰는 방법이 되면 안 된다.

        선언된 topic 은 **기본값이 아닌** 판정을 받게 두어, 조회가 죽으면
        두 단언 중 하나가 반드시 깨지게 한다.
        """
        loaded = plan.load_plan(self.write(self.valid(impact="cosmetic")))
        self.assertEqual(loaded.decision_for("무엇"), necessity.SKIP)
        self.assertEqual(loaded.decision_for("적지 않은 물음"),
                         necessity.RESEARCH)
        self.assertEqual(necessity.DEFAULT, necessity.RESEARCH)


class PilotPlanTest(unittest.TestCase):
    """추적되는 파일이 실제로 있고, G0 의 판정을 그대로 재생한다."""

    def setUp(self) -> None:
        self.plan = research.load_plan(PILOT_PLAN)

    def test_the_pilot_plan_is_committed(self) -> None:
        self.assertTrue(PILOT_PLAN.is_file(), f"{PILOT_PLAN} 이 없다")

    def test_it_reproduces_every_row_of_the_written_decision(self) -> None:
        by_topic = self.plan.by_topic()
        self.assertEqual(sorted(by_topic), sorted(r[0] for r in PILOT_ROWS))
        for topic, impact, evidence, expected in PILOT_ROWS:
            with self.subTest(topic=topic):
                found = by_topic[topic]
                self.assertEqual((found.impact, found.internal_evidence),
                                 (impact, evidence))
                self.assertEqual(found.decision, expected)

    def test_skipped_topics_names_exactly_the_skipped_ones(self) -> None:
        """F-01 이 막힌 자리다. **전부와 정확히 같아야** 한다.

        `assertIn` 으로 두 개만 확인하면 필터를 통째로 잃어도(= 모든 topic 을
        SKIP 으로 돌려주어도) 통과한다. 그러면 조사가 전부 사라지는데 시험은
        초록이고, 게이트가 원래 막으려던 "게으름" 쪽이 무방비가 된다.
        """
        expected = {topic for topic, _, _, decision in PILOT_ROWS
                    if decision == necessity.SKIP}
        self.assertEqual(set(self.plan.skipped_topics()), expected)
        self.assertIn("pricing", expected)
        self.assertIn("distribution", expected)

    def test_decision_for_reads_the_plan_not_the_default(self) -> None:
        """RESEARCH 만 확인하면 계획 조회가 죽어도 기본값과 구분되지 않는다."""
        for topic, _, _, expected in PILOT_ROWS:
            with self.subTest(topic=topic):
                self.assertEqual(self.plan.decision_for(topic), expected)
        # 기본값과 **다른** 답이 최소 하나 나와야 조회가 살아 있다는 증거다
        self.assertNotEqual(self.plan.decision_for("pricing"),
                            necessity.DEFAULT)

    def test_every_uncertainty_says_why(self) -> None:
        for item in self.plan.uncertainties:
            with self.subTest(topic=item.topic):
                self.assertTrue(item.rationale.strip(),
                                "판정에 이유가 없으면 되짚을 수 없다")


class ScopeTest(unittest.TestCase):
    """이 task 는 새 패키지만 만든다."""

    def test_the_package_does_not_import_the_rest_of_the_company(self) -> None:
        """판정이 부서를 알면 부서가 판정을 바꿀 수 있게 된다."""
        for name in ("necessity.py", "plan.py", "__init__.py"):
            source = (REPO_ROOT / "company" / "research" / name).read_text(
                encoding="utf-8")
            tree = ast.parse(source)
            imported = [
                node.module for node in ast.walk(tree)
                if isinstance(node, ast.ImportFrom) and node.module
            ]
            leaked = [m for m in imported
                      if m.startswith(("company.", "harness"))]
            self.assertEqual(leaked, [], f"{name} 이 {leaked} 를 import 한다")


if __name__ == "__main__":
    unittest.main()
