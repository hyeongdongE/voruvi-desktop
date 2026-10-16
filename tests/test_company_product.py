"""Stage C3 — Product + GTM Harness.

    Founder Goal -> OpportunityBrief -> ValidationReport -> ProductSpec

외부 정보는 `FixtureSourceProvider` 로 넣는다. 조사 결과가 실행할 때마다
달라지면 게이트 판정도 달라지고, 그러면 판정을 신뢰할 수 없다.

여기서 거듭 확인하는 것 하나: **confidence 만 높은 결과는 통과하지 못한다.**
"""

from __future__ import annotations

import unittest

from company import contracts, db, evidence, gates, state
from company.orchestrator import Orchestrator
from company.product import (CONTINUE, KILL, MORE_RESEARCH, PIVOT, LeadError,
                             ProductGTMLead, proposals, skills)
from tests.company_fixtures import feature
from tests.support import TempRepo

FOUNDER_GOAL = "주문한 사람이 지금 어디쯤인지 몰라 답답해한다"

TICKETS = "고객지원 티켓"
INTERVIEW = "고객 인터뷰"


def record(origin: str, observation: str, stance: str = skills.SUPPORTS):
    return skills.SourceRecord(origin, observation, stance)


#: 문제도 시장도 고객도 관측된, 평범하게 잘 풀리는 경우.
HEALTHY = {
    "problem": [record(TICKETS, "문의 20건 중 12건이 배송 위치")],
    "target_user": [record(TICKETS, "주 3회 이상 주문하는 사람")],
    "market": [record("업계 리포트", "국내 배송 조회 시장 연 12% 성장")],
    "competitor": [record("경쟁사 사이트", "A사는 문자 알림만 제공")],
    "alternatives": [record(TICKETS, "지금은 전화로 물어본다")],
    "customer": [
        record(INTERVIEW, "8명 중 6명이 실시간 위치를 원한다"),
        record(TICKETS, "재문의율이 높다"),
    ],
    "pricing": [record(INTERVIEW, "월 2천원까지는 낸다")],
    "distribution": [record("파트너 미팅", "쇼핑몰 플러그인으로 닿는다")],
}

#: 반박이 뒷받침보다 무거운 경우. 남은 것이 있으니 방향은 틀 수 있다.
REFUTED = dict(
    HEALTHY,
    customer=[
        record(INTERVIEW, "8명 중 1명만 필요하다고 했다", skills.REFUTES),
        record(TICKETS, "문의가 줄고 있다", skills.REFUTES),
    ],
    pricing=[record(INTERVIEW, "돈을 낼 생각은 없다", skills.REFUTES)],
    # 유통은 여전히 열려 있다. 여기가 피벗의 발판이다.
)

#: 반박뿐이고 남은 것이 없는 경우. 방향을 틀 자리도 없다.
DEAD = dict(
    HEALTHY,
    customer=[record(INTERVIEW, "아무도 원하지 않는다", skills.REFUTES)],
    pricing=[record(INTERVIEW, "돈을 낼 생각이 없다", skills.REFUTES)],
    distribution=[record("파트너 미팅", "채널을 열어 줄 수 없다", skills.REFUTES)],
)

#: 관측이 하나뿐이라 패턴이라고 부를 수 없는 경우.
THIN = dict(
    HEALTHY,
    customer=[record(INTERVIEW, "8명 중 6명이 실시간 위치를 원한다")],
    pricing=[],
    distribution=[],
)


#: 사람이 정한 MVP. Run A 이후 `specify()` 는 관측에서 범위를 만들어 내지 않고
#: 이것을 받아 적기만 한다 (`company/product/synthesis.py`).
SPEC_FEATURES = [
    feature("f-track", "주문 조회", "주문이 지금 어디쯤인지 확인한다",
            ["주문 상태를 조회할 수 있다"]),
]


class ProductTestBase(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        self.conn = db.connect(self.repo.root)
        self.addCleanup(self.conn.close)
        self.company = Orchestrator(self.conn)
        self.project_id = self.company.create_project("배송 추적")

    def lead_with(self, records: dict) -> ProductGTMLead:
        self.provider = skills.FixtureSourceProvider(records)
        return ProductGTMLead(self.company, self.provider)

    def at_discovery(self, records: dict = None) -> ProductGTMLead:
        lead = self.lead_with(records if records is not None else HEALTHY)
        self.company.transition(self.project_id, state.DISCOVERY)
        return lead

    def at_validation(self, records: dict = None) -> ProductGTMLead:
        lead = self.at_discovery(records)
        lead.discover(self.project_id, FOUNDER_GOAL)
        self.company.transition(self.project_id, state.VALIDATION)
        return lead


# ==================================================== Skill 구조

class SkillTest(unittest.TestCase):
    def test_one_standing_lead_not_many_agents(self):
        """전문 기능은 Skill 이다. Agent 를 늘리지 않는다.

        goal #35 에서 `value-proposition` 이 붙어 8 -> 9 가 됐다. 이 수는
        "아무도 모르게 Skill 이 늘지 않았다" 를 지키는 자리이므로 **줄이지
        않고 올린다** — 세지 않게 만들면 지키던 것을 잃는다.
        """
        self.assertEqual(len(skills.ALL_SKILLS), 9)
        for skill in skills.ALL_SKILLS:
            with self.subTest(skill=skill.name):
                self.assertIsInstance(skill, skills.ResearchSkill)

    def test_skills_cover_the_product_gtm_responsibilities(self):
        topics = {skill.topic for skill in skills.ALL_SKILLS}
        for topic in ("problem", "target_user", "value", "market",
                      "competitor", "alternatives", "customer", "pricing",
                      "distribution"):
            with self.subTest(topic=topic):
                self.assertIn(topic, topics)

    def test_observations_become_claims_with_their_origin(self):
        provider = skills.FixtureSourceProvider(
            {"customer": [record(INTERVIEW, "6명이 원한다")]})
        found = skills.CUSTOMER.run(provider)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["source"], INTERVIEW)
        self.assertEqual(found[0]["evidence"], ["6명이 원한다"])
        self.assertTrue(evidence.is_supported(found[0]))

    def test_no_observation_produces_an_unsupported_claim(self):
        """모르는 것은 모른다고 적는다. 지어내지 않는다."""
        found = skills.CUSTOMER.run(skills.FixtureSourceProvider({}))
        self.assertEqual(len(found), 1)
        self.assertFalse(evidence.is_supported(found[0]))
        self.assertTrue(found[0]["assumption"])

    def test_the_provider_is_the_only_way_out(self):
        provider = skills.FixtureSourceProvider(HEALTHY)
        skills.run_all(skills.ALL_SKILLS, provider)
        self.assertEqual(
            provider.asked, [skill.topic for skill in skills.ALL_SKILLS])

    def test_fixture_provider_is_deterministic(self):
        provider = skills.FixtureSourceProvider(HEALTHY)
        self.assertEqual(
            skills.run_all(skills.ALL_SKILLS, provider),
            skills.run_all(skills.ALL_SKILLS, provider),
        )


# =============================================== 근거 충분성 규칙

class EvidenceRuleTest(unittest.TestCase):
    def test_confidence_alone_is_not_evidence(self):
        """이것이 통과하면 게이트는 자기 서명이다."""
        bare = contracts.claim("확실히 원한다", [], "model", 0.99)
        self.assertFalse(evidence.is_supported(bare))

    def test_observation_from_outside_is_evidence(self):
        real = contracts.claim("원한다", ["6/8 인터뷰"], INTERVIEW, 0.3)
        self.assertTrue(evidence.is_supported(real))

    def test_high_confidence_does_not_beat_low_confidence(self):
        """confidence 는 판정에 들어가지 않는다."""
        weak = contracts.claim("a", ["관측"], INTERVIEW, 0.01)
        loud = contracts.claim("b", [], "llm", 1.0)
        self.assertTrue(evidence.is_supported(weak))
        self.assertFalse(evidence.is_supported(loud))

    def test_empty_evidence_strings_do_not_count(self):
        blank = contracts.claim("a", ["", "   "], INTERVIEW, 0.5)
        self.assertFalse(evidence.is_supported(blank))

    def test_unsupported_says_why(self):
        found = evidence.unsupported([
            contracts.claim("a", [], "model", 0.9),
            contracts.claim("b", ["관측"], "llm", 0.9),
        ])
        self.assertEqual(len(found), 2)
        self.assertIn("근거가 비어 있다", found[0])
        self.assertIn("출처가 모델", found[1])


# ============================================ Goal -> OpportunityBrief

class DiscoveryTest(ProductTestBase):
    def test_founder_goal_becomes_an_opportunity_brief(self):
        lead = self.at_discovery()
        brief = lead.discover(self.project_id, FOUNDER_GOAL)

        self.assertEqual(brief["artifact_type"], contracts.OPPORTUNITY_BRIEF)
        self.assertEqual(brief["problem"], FOUNDER_GOAL)
        self.assertEqual(contracts.problems(brief), [])
        self.assertEqual(
            brief, self.company.artifact(
                self.project_id, contracts.OPPORTUNITY_BRIEF))

    def test_brief_separates_claim_from_evidence(self):
        lead = self.at_discovery()
        brief = lead.discover(self.project_id, FOUNDER_GOAL)
        for hypothesis in brief["hypotheses"]:
            with self.subTest(claim=hypothesis["claim"][:20]):
                for key in ("claim", "evidence", "source", "confidence",
                            "assumption"):
                    self.assertIn(key, hypothesis)

    def test_brief_records_where_each_claim_came_from(self):
        lead = self.at_discovery()
        brief = lead.discover(self.project_id, FOUNDER_GOAL)
        self.assertIn(TICKETS, brief["sources"])
        supported = [h for h in brief["hypotheses"] if evidence.is_supported(h)]
        self.assertTrue(supported)

    def test_brief_opens_the_validation_gate(self):
        lead = self.at_discovery()
        lead.discover(self.project_id, FOUNDER_GOAL)
        self.company.transition(self.project_id, state.VALIDATION)
        self.assertEqual(
            self.company.state_of(self.project_id), state.VALIDATION)

    def test_empty_founder_goal_is_refused(self):
        lead = self.at_discovery()
        with self.assertRaises(LeadError):
            lead.discover(self.project_id, "   ")

    def test_discovery_only_happens_in_discovery(self):
        lead = self.lead_with(HEALTHY)
        with self.assertRaises(LeadError) as ctx:
            lead.discover(self.project_id, FOUNDER_GOAL)
        self.assertIn(state.DISCOVERY, str(ctx.exception))

    def test_the_lead_does_not_move_the_state(self):
        lead = self.at_discovery()
        lead.discover(self.project_id, FOUNDER_GOAL)
        self.assertEqual(
            self.company.state_of(self.project_id), state.DISCOVERY)


# ============================================== 근거 없는 결과 -> 차단

class UnsupportedResultTest(ProductTestBase):
    def test_a_report_with_no_observations_blocks_product_ready(self):
        """모양은 맞지만 관측이 없는 보고서는 문을 열지 못한다."""
        lead = self.at_validation({})   # Provider 에 아무것도 없다
        report = lead.validate(self.project_id)
        self.assertEqual(report["verdict"], "inconclusive")

        self.company.save_artifact(
            self.project_id, contracts.PRODUCT_SPEC,
            problem="p", scope=[], acceptance_criteria=["a"], non_goals=[])

        result = self.company.evaluate(self.project_id, state.PRODUCT_READY)
        self.assertFalse(result.ok, result.report())
        self.assertTrue(
            any("evidence" in reason for reason in result.reasons),
            result.report())

    def test_confidence_only_evidence_is_rejected_by_the_gate(self):
        """LLM 이 스스로 매긴 확신만으로는 통과하지 못한다."""
        self.at_validation()
        self.company.save_artifact(
            self.project_id, contracts.VALIDATION_REPORT,
            hypothesis="h", method="m", verdict="validated",
            evidence=[contracts.claim("확실하다", [], "model", 0.99)])
        self.company.save_artifact(
            self.project_id, contracts.PRODUCT_SPEC,
            problem="p", scope=[], acceptance_criteria=["a"], non_goals=[])

        with self.assertRaises(gates.GateError) as ctx:
            self.company.transition(self.project_id, state.PRODUCT_READY)
        self.assertIn("근거가 비어 있다", str(ctx.exception))
        self.assertEqual(
            self.company.state_of(self.project_id), state.VALIDATION)

    def test_an_empty_evidence_list_blocks_it(self):
        self.at_validation()
        self.company.save_artifact(
            self.project_id, contracts.VALIDATION_REPORT,
            hypothesis="h", method="m", verdict="validated", evidence=[])
        self.company.save_artifact(
            self.project_id, contracts.PRODUCT_SPEC,
            problem="p", scope=[], acceptance_criteria=["a"], non_goals=[])
        result = self.company.evaluate(self.project_id, state.PRODUCT_READY)
        self.assertFalse(result.ok)


# ================================================== 판정 -> 다음 행동

class DecisionTest(ProductTestBase):
    def test_supported_observations_validate(self):
        lead = self.at_validation()
        report = lead.validate(self.project_id)
        self.assertEqual(report["verdict"], "validated")
        self.assertEqual(lead.decide(self.project_id), CONTINUE)

    def test_thin_evidence_asks_for_more_research(self):
        lead = self.at_validation(THIN)
        report = lead.validate(self.project_id)
        self.assertEqual(report["verdict"], "inconclusive")
        self.assertEqual(lead.decide(self.project_id), MORE_RESEARCH)

    def test_more_research_leaves_the_state_alone(self):
        lead = self.at_validation(THIN)
        lead.validate(self.project_id)
        self.assertEqual(lead.decide(self.project_id), MORE_RESEARCH)
        self.assertEqual(
            self.company.state_of(self.project_id), state.VALIDATION)

    def test_refuting_observations_lead_to_pivot(self):
        lead = self.at_validation(REFUTED)
        report = lead.validate(self.project_id)
        self.assertEqual(report["verdict"], "invalidated")
        self.assertEqual(lead.decide(self.project_id), PIVOT)

    def test_nothing_left_leads_to_kill(self):
        lead = self.at_validation(DEAD)
        lead.validate(self.project_id)
        self.assertEqual(lead.decide(self.project_id), KILL)

    def test_deciding_is_deterministic(self):
        lead = self.at_validation(REFUTED)
        lead.validate(self.project_id)
        self.assertEqual(
            {lead.decide(self.project_id) for _ in range(5)}, {PIVOT})

    def test_deciding_without_a_report_is_refused(self):
        lead = self.at_validation()
        with self.assertRaises(LeadError):
            lead.decide(self.project_id)

    def test_report_keeps_the_refuting_observations(self):
        """반박을 지우면 왜 그런 판정이 나왔는지 되짚을 수 없다."""
        lead = self.at_validation(REFUTED)
        report = lead.validate(self.project_id)
        self.assertTrue(any(contracts.refutes(c) for c in report["evidence"]))


# ============================================ CONTINUE -> PRODUCT_READY

class ProductSpecTest(ProductTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.lead = self.at_validation()
        self.lead.validate(self.project_id)

    def test_continue_produces_a_product_spec(self):
        self.assertEqual(self.lead.decide(self.project_id), CONTINUE)
        spec = self.lead.specify(self.project_id, features=SPEC_FEATURES)
        self.assertEqual(spec["artifact_type"], contracts.PRODUCT_SPEC)
        self.assertEqual(contracts.problems(spec), [])

    def test_spec_is_built_only_from_supported_claims(self):
        spec = self.lead.specify(self.project_id, features=SPEC_FEATURES)
        self.assertTrue(spec["acceptance_criteria"])
        self.assertTrue(spec["scope"])

    def test_spec_carries_the_gtm_material(self):
        spec = self.lead.specify(self.project_id, features=SPEC_FEATURES)
        self.assertIn("pricing", spec["gtm_plan"])
        self.assertIn("distribution", spec["gtm_plan"])

    def test_it_does_not_invent_a_value_proposition(self):
        """**모르는 것을 아는 척하지 않는다.**

        이 자리는 두 번 틀렸다. 처음에는 `features[0]["user_task"]` 였고
        (목록을 뒤집으면 제품이 바뀌었다), 그 다음에는 검증된 가설이었다 —
        그러자 `problem` 과 바이트 단위로 같아졌고 그 값이 `brand_tone` 과
        출시 문구로 흘러 **고통 진술이 제품의 인상**이 됐다 (지적 #365).

        병은 두 번 다 같다: 사람이 무엇을 주는 제품인지 말하지 않았는데
        시스템이 근처 문장을 옮겨 적었다. 이제는 비워 둔다.
        """
        spec = self.lead.specify(self.project_id, features=SPEC_FEATURES)
        self.assertNotIn("value_proposition", spec,
                         "아무도 말하지 않았는데 가치 제안이 적혀 있다")

    def test_it_writes_the_value_proposition_a_person_gave(self):
        """비우는 것과 못 받는 것은 다르다 — 말하면 그대로 적는다."""
        spec = self.lead.specify(self.project_id, features=SPEC_FEATURES,
                                 value_proposition="묻지 않아도 알 수 있게")
        self.assertEqual(spec["value_proposition"], "묻지 않아도 알 수 있게")

    def test_the_pain_statement_does_not_become_the_brand_tone(self):
        """**#365 의 사슬을 끝까지 따라간다.**

        `problem` -> `value_proposition` -> `skills.visual_direction` ->
        `brand_tone`. 가운데 칸을 가설로 채우자 사슬 전체가 이어졌고, 사용자가
        겪는 고통이 제품의 인상이 됐다. 실측:

            problem == value_proposition == brand_tone
                    == '저장한 링크를 다시 찾지 못한다'

        **문자열이 같은지로 판정하지 않는다** (사람 결정, 2026-09-02). 재는
        것은 사슬이 끊겼는가다 — 아무도 가치 제안을 말하지 않았을 때
        `brand_tone` 이 무엇을 집는지 본다.
        """
        from company.design import references, skills as design_skills
        spec = self.lead.specify(self.project_id, features=SPEC_FEATURES)
        neutral = references.interpret(None)
        tone = design_skills.visual_direction(spec, neutral)["brand_tone"]
        self.assertEqual(tone, "조용하고 분명하게",
                         "가치 제안이 없는데 brand_tone 이 무언가를 집어 왔다")
        self.assertNotIn(str(spec["problem"]), tone,
                         "고통 진술이 제품의 인상이 됐다")

    def test_a_stated_value_proposition_reaches_the_brand_tone(self):
        """사슬을 끊은 것이지 없앤 것이 아니다 — 말하면 닿는다."""
        from company.design import references, skills as design_skills
        spec = self.lead.specify(self.project_id, features=SPEC_FEATURES,
                                 value_proposition="묻지 않아도 알 수 있게")
        self.assertEqual(
            design_skills.visual_direction(
                spec, references.interpret(None))["brand_tone"],
            "묻지 않아도 알 수 있게")

    def test_reordering_features_does_not_change_the_value_proposition(self):
        """**목록 순서가 제품의 정체성을 정하면 안 된다.**

        G0 실측 F-06: `value_proposition` 이 `features[0]["user_task"]` 였고
        그 값이 그대로 `visual_direction.brand_tone` 으로 흘렀다. 그래서 서로
        다른 두 제품을 가른 **유일한** 칸이 "각자 첫 feature 의 문장" 이었다 —
        목록을 뒤집는 것만으로 제품이 다른 제품이 된다.

        지금은 **사람이 말한 것**만 적는다. 말하지 않으면 비운다 — 그래서
        순서가 개입할 자리 자체가 없다. 말했을 때 그것이 순서와 무관하게
        그대로 남는지를 여기서 잰다.
        """
        #: **두 개 이상이어야 뒤집을 것이 있다.** `SPEC_FEATURES` 는 한
        #: 개짜리라 `reversed()` 가 같은 목록이고, 그러면 `assertEqual` 은
        #: 죽은 코드다 (리뷰 실측 — 이 시험이 이름이 말하는 것을 재지
        #: 않고 있었다).
        pair = list(SPEC_FEATURES) + [
            feature("f-notify", "배송 알림", "언제 오는지 미리 알려 준다",
                    ["출발하면 알림이 온다"])]
        self.assertGreater(len(pair), 1, "뒤집을 것이 없으면 재는 것도 없다")
        said = "한 번에 하나만 보게"
        forward = self.lead.specify(self.project_id, features=pair,
                                    value_proposition=said)
        backward = self.lead.specify(
            self.project_id, features=list(reversed(pair)),
            value_proposition=said)
        self.assertEqual(forward["value_proposition"],
                         backward["value_proposition"],
                         "feature 순서를 바꾸자 제품의 가치 제안이 바뀐다")
        self.assertEqual(forward["value_proposition"], said,
                         "사람이 말한 것을 그대로 적지 않는다")
        for edge in (pair[0], pair[-1]):
            self.assertNotEqual(
                forward["value_proposition"], str(edge["user_task"]),
                "feature 의 문장을 옮기고 있다")

    def test_success_criteria_are_written_down_not_invented(self):
        """무엇을 성공이라고 부를지는 하네스가 정하지 않는다.

        정해 주면 그 숫자는 어디서 왔는지 알 수 없는 보편적 진리가 된다.
        """
        bare = self.lead.specify(self.project_id, features=SPEC_FEATURES)
        self.assertEqual(bare["success_metrics"], [])

        declared = [contracts.criterion("activation", "at_least", 0.3)]
        spec = self.lead.specify(self.project_id, features=SPEC_FEATURES,
                                 success_criteria=declared)
        self.assertEqual(spec["success_metrics"], declared)
        self.assertEqual(contracts.problems(spec), [])

    def test_valid_spec_reaches_product_ready(self):
        self.lead.specify(self.project_id, features=SPEC_FEATURES)
        self.company.transition(self.project_id, state.PRODUCT_READY)
        self.assertEqual(
            self.company.state_of(self.project_id), state.PRODUCT_READY)

    def test_spec_without_acceptance_criteria_is_blocked(self):
        """무엇을 만족해야 끝인지 없는 명세는 명세가 아니다."""
        self.company.save_artifact(
            self.project_id, contracts.PRODUCT_SPEC,
            problem="p", scope=[], acceptance_criteria=[], non_goals=[])
        with self.assertRaises(gates.GateError) as ctx:
            self.company.transition(self.project_id, state.PRODUCT_READY)
        self.assertIn("acceptance_criteria", str(ctx.exception))
        self.assertEqual(
            self.company.state_of(self.project_id), state.VALIDATION)

    def test_specifying_without_support_is_refused(self):
        """근거 없는 명세는 만들지 않는다. 만들어 두면 무엇이 검증된 것인지 흐려진다."""
        self.company.save_artifact(
            self.project_id, contracts.VALIDATION_REPORT,
            hypothesis="h", method="m", verdict="validated",
            evidence=[contracts.claim("확실하다", [], "model", 0.99)])
        with self.assertRaises(LeadError) as ctx:
            self.lead.specify(self.project_id, features=SPEC_FEATURES)
        self.assertIn("근거", str(ctx.exception))

    def test_specifying_without_a_report_is_refused(self):
        lead = self.lead_with({})
        other = self.company.create_project("보고서 없는 프로젝트")
        with self.assertRaises(LeadError):
            lead.specify(other, features=SPEC_FEATURES)


# ==================================================== PIVOT / KILL

class PivotAndKillTest(ProductTestBase):
    def test_pivot_needs_a_decision_record_and_blocks_the_build_path(self):
        lead = self.at_validation(REFUTED)
        lead.validate(self.project_id)
        self.assertEqual(lead.decide(self.project_id), PIVOT)

        # 근거 없이는 PIVOT 으로도 못 간다
        with self.assertRaises(gates.GateError):
            self.company.transition(self.project_id, state.PIVOT)

        lead.record_decision(self.project_id, PIVOT)
        self.company.transition(self.project_id, state.PIVOT)
        self.assertEqual(self.company.state_of(self.project_id), state.PIVOT)

        # 피벗한 프로젝트는 만들러 가지 못한다. 다시 알아보는 것부터다.
        for blocked in (state.PRODUCT_READY, state.DESIGNING, state.BUILDING):
            with self.subTest(to=blocked), self.assertRaises(gates.GateError):
                self.company.transition(self.project_id, blocked)
        self.assertEqual(self.company.state_of(self.project_id), state.PIVOT)

    def test_pivot_returns_to_discovery(self):
        lead = self.at_validation(REFUTED)
        lead.validate(self.project_id)
        lead.record_decision(self.project_id, PIVOT)
        self.company.transition(self.project_id, state.PIVOT)
        self.company.transition(self.project_id, state.DISCOVERY)
        self.assertEqual(
            self.company.state_of(self.project_id), state.DISCOVERY)

    def test_kill_is_terminal(self):
        lead = self.at_validation(DEAD)
        lead.validate(self.project_id)
        self.assertEqual(lead.decide(self.project_id), KILL)

        lead.record_decision(self.project_id, KILL)
        self.company.transition(self.project_id, state.KILLED)
        self.assertEqual(self.company.state_of(self.project_id), state.KILLED)

        for blocked in (state.DISCOVERY, state.PRODUCT_READY, state.PIVOT):
            with self.subTest(to=blocked), self.assertRaises(gates.GateError):
                self.company.transition(self.project_id, blocked)

    def test_decision_record_carries_the_report_evidence(self):
        lead = self.at_validation(REFUTED)
        report = lead.validate(self.project_id)
        decision = lead.record_decision(self.project_id, PIVOT)
        self.assertEqual(decision["evidence"], report["evidence"])
        self.assertEqual(decision["decision"], "pivot")

    def test_unknown_outcome_is_refused(self):
        lead = self.at_validation()
        lead.validate(self.project_id)
        with self.assertRaises(LeadError):
            lead.record_decision(self.project_id, "MAYBE")


# ====================================================== 사람 승인

class HumanApprovalTest(ProductTestBase):
    def test_customer_outreach_is_only_proposed(self):
        lead = self.at_validation()
        lead.validate(self.project_id)
        kinds = {p["kind"] for p in lead.proposals(self.project_id)}
        self.assertIn(proposals.OUTREACH, kinds)

    def test_publishing_and_spending_are_only_proposed(self):
        lead = self.at_validation()
        lead.validate(self.project_id)
        lead.specify(self.project_id, features=SPEC_FEATURES)
        kinds = {p["kind"] for p in lead.proposals(self.project_id)}
        self.assertIn(proposals.PUBLISH, kinds)
        self.assertIn(proposals.SPEND, kinds)

    def test_nothing_is_approved_automatically(self):
        """제안은 승인이 아니다. approvals 는 사람이 채운다."""
        lead = self.at_validation()
        lead.validate(self.project_id)
        lead.specify(self.project_id, features=SPEC_FEATURES)
        self.assertEqual(db.rows(self.conn, "approvals", self.project_id), [])

    def test_proposals_have_no_execute_path(self):
        """실행 함수 자체가 없어야 실수로도 실행된다는 걱정을 안 한다.

        상수 이름(PUBLISH 등)은 실행 경로가 아니다. 부를 수 있는 것만 본다.
        """
        forbidden = ("send", "post", "publish", "pay", "spend", "execute", "run")
        callables = [
            name for name in dir(proposals)
            if not name.startswith("_") and callable(getattr(proposals, name))
        ]
        for name in callables:
            with self.subTest(name=name):
                self.assertNotIn(name.lower().split("_")[0], forbidden)

        proposal = proposals.interview("세그먼트", 3)
        for name in dir(proposal):
            with self.subTest(method=name):
                self.assertNotIn(name.lower().split("_")[0], forbidden)

    def test_an_unknown_proposal_kind_is_refused(self):
        with self.assertRaises(ValueError):
            proposals.Proposal("hire", "사람을 뽑자", {})


# ==================================================== 전체 흐름 / 기록

class FullFlowTest(ProductTestBase):
    def test_goal_to_product_ready(self):
        lead = self.at_discovery()
        lead.discover(self.project_id, FOUNDER_GOAL)
        self.company.transition(self.project_id, state.VALIDATION)

        lead.validate(self.project_id)
        self.assertEqual(lead.decide(self.project_id), CONTINUE)
        lead.specify(self.project_id, features=SPEC_FEATURES)
        self.company.transition(self.project_id, state.PRODUCT_READY)

        self.assertEqual(
            [row["to_state"] for row in self.company.history(self.project_id)],
            [state.IDEA, state.DISCOVERY, state.VALIDATION, state.PRODUCT_READY],
        )

    def test_every_department_run_is_recorded(self):
        lead = self.at_discovery()
        lead.discover(self.project_id, FOUNDER_GOAL)
        self.company.transition(self.project_id, state.VALIDATION)
        lead.validate(self.project_id)
        lead.specify(self.project_id, features=SPEC_FEATURES)

        runs = lead.runs(self.project_id)
        self.assertTrue(runs)
        for row in runs:
            with self.subTest(status=row["status"]):
                self.assertEqual(row["department"], "product")

    def test_artifacts_link_back_to_the_runs_that_made_them(self):
        lead = self.at_discovery()
        brief = lead.discover(self.project_id, FOUNDER_GOAL)
        refs = {row["external_ref"] for row in lead.runs(self.project_id)}
        self.assertIn(brief["artifact_id"], refs)


if __name__ == "__main__":
    unittest.main()
