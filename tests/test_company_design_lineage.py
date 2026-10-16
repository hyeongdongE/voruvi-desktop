"""Design Research → DesignSpec 소산 (G0 실측 F-04).

파일럿의 `design-research.md` 는 R1~R5 를 내고 **DesignSpec 에 도달하지
못했다**. 그 사실을 아무도 판정하지 않았고, 설계는 조사 없이도 같은 판정을
받았다.
"""

from __future__ import annotations

import ast
import unittest
from pathlib import Path

from company.design import lineage


def digest(source: str, reference_id: str = "r1") -> dict:
    return {"reference_id": reference_id, "source": source,
            "observed_pattern": "무언가", "adopt_principles": ["원칙"]}


class SourcesTest(unittest.TestCase):
    def test_an_unspoken_design_states_no_sources(self):
        self.assertEqual(lineage.sources_of({}), [])

    def test_blank_entries_are_not_sources(self):
        spec = {lineage.RESEARCH_SOURCES: ["w3c", "  ", ""]}
        self.assertEqual(lineage.sources_of(spec), ["w3c"])

    def test_a_non_dict_is_not_a_design(self):
        self.assertEqual(lineage.sources_of("설계"), [])
        self.assertEqual(lineage.cited_sources(None), [])

    def test_cited_sources_come_from_the_digests(self):
        spec = {"reference_digests": [digest("w3c"), digest("w3c", "r2"),
                                      digest("nielsen", "r3")]}
        self.assertEqual(lineage.cited_sources(spec), ["w3c", "nielsen"])


class TheG0ShapeIsCaughtTest(unittest.TestCase):
    """G0 의 그 상태 — 조사는 했는데 설계에 닿지 않았다."""

    def test_research_that_never_reached_the_design_is_named(self):
        spec = {lineage.RESEARCH_SOURCES: ["w3c", "material"],
                "reference_digests": []}
        found = lineage.findings(spec)
        self.assertEqual([rule for rule, _ in found], [lineage.LINEAGE_RULE])
        self.assertIn("w3c", found[0][1])

    def test_a_citation_from_outside_the_stated_sources_is_named(self):
        spec = {lineage.RESEARCH_SOURCES: ["w3c"],
                "reference_digests": [digest("w3c"), digest("어디선가", "r2")]}
        rules = [rule for rule, _ in lineage.findings(spec)]
        self.assertEqual(rules, [lineage.CONSISTENCY_RULE])

    def test_a_design_standing_on_its_research_is_clean(self):
        spec = {lineage.RESEARCH_SOURCES: ["w3c"],
                "reference_digests": [digest("w3c")]}
        self.assertEqual(lineage.findings(spec), [])
        self.assertTrue(lineage.satisfied(spec))


class TheRealPilotArtifactTest(unittest.TestCase):
    """**설명이 아니라 재현.** 진짜 `design-research.md` 를 읽는다.

    앞선 판은 어떤 코드도 그 파일을 읽지 않았고, "G0 모양" 이라던 시험은
    정작 출처를 **밝힌** 명세를 썼다 — 진짜 G0 의 DesignSpec 은 아무것도
    밝히지 않았다 (리뷰 지적). 제품 쪽 시험은 실제 파일럿 파일을 읽는다.
    """

    PILOT = (Path(__file__).resolve().parent.parent
             / "projects" / "focus-pilot" / "design-research.md")

    def research(self) -> dict:
        """조사 문서가 실제로 든 출처들."""
        import re
        text = self.PILOT.read_text(encoding="utf-8")
        return {"sources": sorted({
            line.strip() for line in
            re.findall(r"^- 출처: (.+?)(?: https?://|$)", text, re.M)
            if line.strip()})}

    def test_the_pilot_research_exists_and_names_sources(self):
        """전제가 성립하지 않으면 아래 시험들은 아무것도 재지 못한다."""
        self.assertTrue(self.PILOT.is_file(), f"{self.PILOT} 가 없다")
        self.assertTrue(self.research()["sources"], "조사가 출처를 들지 않았다")

    def test_the_actual_g0_design_is_caught(self):
        """**진짜 G0 모양** — 아무것도 밝히지 않고 아무것도 인용하지 않았다.

        앞선 판의 '재현' 은 출처를 밝힌 명세를 썼다. 그것은 G0 이 아니다.
        """
        g0 = {"reference_digests": []}
        self.assertEqual(lineage.sources_of(g0), [], "G0 은 밝히지 않았다")
        found = lineage.gate_problems(g0, self.research())
        self.assertNotEqual(found, [],
                            "조사가 있는데 닿지 않은 것을 게이트가 놓친다")
        self.assertEqual(
            [rule for rule, _ in lineage.findings(g0, self.research())],
            [lineage.REACHED_RULE])

    def test_without_the_research_the_same_design_is_not_blocked(self):
        """조사가 없으면 예전 기록은 지난다 — 소급해 무효로 만들지 않는다."""
        self.assertEqual(lineage.gate_problems({"reference_digests": []}), [])

    def test_a_design_citing_the_research_is_clean(self):
        cited = {"reference_digests": [
            {"source": name} for name in self.research()["sources"][:1]]}
        self.assertEqual(lineage.gate_problems(cited, self.research()), [])


class TheGateIsLenientAboutSilenceTest(unittest.TestCase):
    """밝히지 않은 예전 설계를 소급해 무효로 만들지 않는다."""

    def test_a_design_that_says_nothing_is_not_blocked(self):
        self.assertEqual(lineage.gate_problems({"reference_digests": []}), [])

    def test_but_writing_time_is_strict(self):
        """`problems()` 는 쓰는 시점의 검사다 — 방금 만든 설계는 알고 있다."""
        spec = {lineage.RESEARCH_SOURCES: ["w3c"], "reference_digests": []}
        self.assertEqual(len(lineage.gate_problems(spec)), 1)

    def test_silence_yields_no_findings_when_there_is_no_research(self):
        """**조사가 없을 때만** 침묵이 아무 판정도 낳지 않는다.

        이 설명의 앞선 판은 "두 규칙 모두 밝힌 출처가 있을 때만 걸린다" 고
        적었다. 규칙이 셋이 된 뒤로 **틀린 문장**이다 — `REACHED_RULE` 은
        아무것도 밝히지 않아도 걸린다. (2차 리뷰 지적: 내가 이 문단을
        지웠다고 보고했는데 지우지 않았다.)

        ## 이른 반환은 아직 절반만 지켜진다

        `return []` 로 **약화**하면 잡힌다. 그러나 블록을 통째로 **삭제**해도
        잡히지 않는다 (변이 실측 M3 = 0건). `stated` 가 비면
        `LINEAGE_RULE`·`CONSISTENCY_RULE` 이 걸릴 수 없어서 "REACHED 만
        거르기" 와 "전부 돌려주기" 가 같은 결과이기 때문이다. 그 방향을 닫으려면
        *밝힌 것이 없고 · 조사가 있고 · REACHED 아닌 규칙이 걸리는* 경우가
        있어야 하는데, 지금 규칙 집합으로는 만들 수 없다.

        **만들 수 없는 시험을 지어내지 않는다.** 대신 못 잡는다는 사실을 적는다.
        """
        silent = {"reference_digests": [digest("어디선가")]}
        self.assertEqual(lineage.sources_of(silent), [])
        self.assertEqual(lineage.findings(silent), [])
        self.assertEqual(lineage.gate_problems(silent), [])

    def test_silence_is_still_judged_when_research_exists(self):
        """침묵해도 조사가 있으면 걸린다 — 위 시험과 짝이다."""
        silent = {"reference_digests": []}
        found = lineage.findings(silent, {"sources": ["w3c"]})
        self.assertEqual([rule for rule, _ in found], [lineage.REACHED_RULE])
        self.assertNotEqual(lineage.gate_problems(silent, {"sources": ["w3c"]}), [])

    def test_a_spoken_design_is_still_judged(self):
        spec = {lineage.RESEARCH_SOURCES: ["w3c"], "reference_digests": []}
        self.assertNotEqual(lineage.gate_problems(spec), [])


class ThePolicyDoesNotReadItsOwnProseTest(unittest.TestCase):
    """판정을 사람이 읽는 문장으로 고르지 않는다 (goal #28 의 원칙).

    `company/product/lineage.py` 는 `if VALIDATED in why` 로 규칙을 고르다가
    문구를 고치는 것이 정책을 고치는 것이 됐다. 여기서는 처음부터 표식으로
    짓고, 그 사실을 시험이 지킨다.
    """

    def source(self) -> str:
        return Path(lineage.__file__).read_text(encoding="utf-8")

    def test_every_finding_carries_a_rule_tag(self):
        spec = {lineage.RESEARCH_SOURCES: ["w3c"],
                "reference_digests": [digest("밖에서")]}
        for rule, why in lineage.findings(spec):
            self.assertIn(rule, (lineage.REACHED_RULE, lineage.LINEAGE_RULE,
                                 lineage.CONSISTENCY_RULE))
            self.assertTrue(why.strip())

    def test_rewriting_a_message_does_not_change_the_verdict(self):
        """문장을 통째로 갈아 끼워도 판정이 그대로여야 한다."""
        real = lineage.findings
        spec = {lineage.RESEARCH_SOURCES: ["w3c"], "reference_digests": []}
        before = len(lineage.gate_problems(spec))
        try:
            lineage.findings = lambda s, r=None: [
                (rule, "다른 말") for rule, _ in real(s, r)]
            after = len(lineage.gate_problems(spec))
        finally:
            lineage.findings = real
        self.assertEqual(before, after, "문구를 바꾸자 판정이 달라졌다")

    def test_the_selection_never_matches_on_a_message(self):
        body = "\n".join(line.split("#", 1)[0] for line in
                         self.source().splitlines())
        self.assertNotIn("in why", body, "이유 문장을 부분문자열로 뒤진다")


class TheJudgementHoldsNoProductKnowledgeTest(unittest.TestCase):
    """`company/metrics/decision.py` 에 숫자가 없는 것과 같은 원칙이다."""

    #: 이 모듈이 가질 수 있는 모듈 수준 이름 전부.
    ALLOWED_MODULE_NAMES = {"RESEARCH_SOURCES", "REACHED_RULE",
                            "LINEAGE_RULE", "CONSISTENCY_RULE"}

    def test_it_declares_no_constant_beyond_the_allowed_set(self):
        """**두 선례와 같은 강도로 본다.**

        앞선 판은 `ast.Assign` + `ast.Name` 만 봤다. 리뷰 실측: 그 판에서

            PRODUCT: tuple = ("uiguana", "saasui", ...)      살아남음
            PRODUCT, TOPIC = ("uiguana", ...), "집중 타이머"   살아남음

        둘 다 통과했고, 살아남은 리터럴이 하필 `design-research.md` 가 F-04 의
        원인으로 지목한 그 닫힌 어휘 목록이었다.
        `tests/test_company_lineage.py` 와 `tests/test_company_design.py` 는
        튜플 대입과 `AnnAssign` 을 함께 본다 — 여기서도 같게 한다.
        """
        assigned = set()
        for node in ast.parse(
                Path(lineage.__file__).read_text(encoding="utf-8")).body:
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

    def test_the_known_limit_is_written_down(self):
        """이 검사가 못 잡는 것을 적어 둔다.

        모듈 수준 이름만 본다. 함수 **안에서** 만든 표는 잡지 못하고, 다른
        모듈에서 import 한 이름도 잡지 못한다 (import 는 `Assign` 이 아니다).
        그 자리는 동작 시험이 잡는다 — 판정이 문장이 아니라 표식으로
        이루어지는지 보는 시험들이다. 검사를 실제보다 강하다고 믿지 않기 위해
        적는다.
        """
        source = Path(lineage.__file__).read_text(encoding="utf-8")
        self.assertIn("def findings", source)
        self.assertNotIn("import ", source.split('"""', 2)[-1].split("\n\n")[0])

    def test_it_holds_no_threshold(self):
        """세는 규칙을 넣지 않는다 — digest 몇 개는 조사의 질이 아니다."""
        numbers = [
            node.value for node in ast.walk(
                ast.parse(Path(lineage.__file__).read_text(encoding="utf-8")))
            if isinstance(node, ast.Constant)
            and isinstance(node.value, (int, float))
            and not isinstance(node.value, bool)
        ]
        self.assertEqual(numbers, [], f"임계값이 박혀 있다: {numbers}")

    def test_it_does_not_wire_itself_into_the_gate(self):
        """배선은 ACP 로 사람에게 올린다 — 스스로 걸지 않는다."""
        body = Path(lineage.__file__).read_text(encoding="utf-8")
        self.assertNotIn("QUALITY[", body)
        self.assertNotIn("import quality", body)


if __name__ == "__main__":
    unittest.main()
