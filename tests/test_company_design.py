"""Stage C4 — Design Harness.

    ProductSpec -> UX 구조 + Visual Direction + Design System + Interaction
                -> Design Review -> DesignSpec -> DESIGN_READY

두 축을 따로 본다. **하나만 통과한 것은 통과가 아니다.**
"예쁘다" 를 묻지 않고 구조를 센다 — 물어봤자 답은 자기평가다.
"""

from __future__ import annotations

import ast
import copy
import unittest
from pathlib import Path

from company import contracts, db, gates, state
from company.adapters import engineering as adapter
from company.contracts import product as product_contract
from company.design import DesignError, DesignLead, journey, quality, references, review
from company.design import skills as design_skills
from company.product import inputs as product_inputs
from company.orchestrator import Orchestrator
from tests.support import TempRepo
from tests.company_fixtures import design_body, feature, insight_for
from tests.test_company_contracts import sample

ROOT = Path(__file__).resolve().parents[1]

#: 화면으로 옮길 MVP 범위. 추적 사슬의 출발점이다.
#: Run A 이후 문자열이 아니라 Feature 기록이다 - 사용자 과업이 있어야
#: Design Gate 의 intent 축을 넘는다.
FEATURE_RECORDS = [
    feature("f-track", "주문 상태 조회", "주문이 지금 어디쯤인지 확인한다",
            ["주문 상태를 조회할 수 있다"]),
    feature("f-notify", "지연 알림 받기", "늦어지면 알림으로 안다",
            ["지연 시 알림이 간다"]),
]
FEATURES = [item["name"] for item in FEATURE_RECORDS]
#: 흐름이 기능을 가리키는 값. 이름이 아니라 식별자다.
FEATURE_IDS = [item["feature_id"] for item in FEATURE_RECORDS]

PRODUCT_BODY = dict(
    problem="주문한 사람이 지금 어디쯤인지 모른다",
    scope=list(FEATURES),
    acceptance_criteria=["주문 상태를 조회할 수 있다", "지연 시 알림이 간다"],
    features=[dict(item) for item in FEATURE_RECORDS],
    insights=insight_for(FEATURE_RECORDS),
    non_goals=["결제 변경"],
    target_user="주 3회 이상 주문하는 사람",
    value_proposition="묻지 않아도 알 수 있게",
    success_metrics=[contracts.criterion(
        "activation", "at_least", 0.3, window="7d", role="supporting")],
    gtm_plan={"pricing": [], "distribution": [], "channels": []},
)


class DesignTestBase(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        self.conn = db.connect(self.repo.root)
        self.addCleanup(self.conn.close)
        self.company = Orchestrator(self.conn)
        self.project_id = self.company.create_project("배송 추적")
        self.lead = DesignLead(self.company)

    def save(self, artifact_type: str, **overrides) -> dict:
        payload = sample(artifact_type, self.project_id, **overrides)
        body = {k: v for k, v in payload.items()
                if k not in ("artifact_id", "project_id", "schema_version",
                             "artifact_type", "created_at")}
        return self.company.save_artifact(self.project_id, artifact_type, **body)

    def at_designing(self) -> None:
        """게이트를 정직하게 통과해 DESIGNING 까지 간다."""
        self.company.transition(self.project_id, state.DISCOVERY)
        self.save(contracts.OPPORTUNITY_BRIEF)
        self.company.transition(self.project_id, state.VALIDATION)
        self.save(contracts.VALIDATION_REPORT)
        self.save(contracts.PRODUCT_SPEC, **PRODUCT_BODY)
        self.company.transition(self.project_id, state.PRODUCT_READY)
        self.company.transition(self.project_id, state.DESIGNING)

    def broken(self, **overrides) -> dict:
        """정상 본문에서 한 군데만 무너뜨린다."""
        body = copy.deepcopy(self.lead.draft(self.project_id))
        body.update(overrides)
        return body


# ================================================ ProductSpec -> DesignSpec

class DesignGenerationTest(DesignTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.at_designing()

    def test_product_spec_becomes_a_design_spec(self):
        spec = self.lead.design(self.project_id)
        self.assertEqual(spec["artifact_type"], contracts.DESIGN_SPEC)
        self.assertEqual(contracts.problems(spec), [])
        self.assertEqual(
            spec, self.company.artifact(self.project_id, contracts.DESIGN_SPEC))

    def test_design_covers_both_axes(self):
        spec = self.lead.design(self.project_id)
        # UX 축
        self.assertTrue(spec["user_flows"])
        self.assertTrue(spec["screen_specs"])
        self.assertTrue(spec["responsive_rules"])
        self.assertTrue(spec["accessibility_rules"])
        # Visual 축
        self.assertTrue(spec["visual_direction"])
        self.assertTrue(spec["design_tokens"])
        self.assertTrue(spec["components"])

    def test_generation_is_deterministic(self):
        """같은 ProductSpec 이면 같은 디자인이 나와야 판정을 신뢰할 수 있다."""
        first = self.lead.draft(self.project_id)
        second = self.lead.draft(self.project_id)
        self.assertEqual(first, second)

    def test_screens_declare_the_states_they_handle(self):
        spec = self.lead.design(self.project_id)
        covered = {s for screen in spec["screen_specs"]
                   for s in screen["states"]}
        for required in ("default", "loading", "empty", "error", "success"):
            with self.subTest(state=required):
                self.assertIn(required, covered)

    def test_every_screen_has_one_primary_action(self):
        spec = self.lead.design(self.project_id)
        for screen in spec["screen_specs"]:
            with self.subTest(screen=screen["screen_id"]):
                self.assertTrue(screen["primary_action"])
                self.assertNotIn(screen["primary_action"],
                                 screen["secondary_actions"])

    def test_designing_without_a_product_spec_is_refused(self):
        other = self.company.create_project("명세 없는 프로젝트")
        with self.assertRaises(DesignError):
            self.lead.draft(other)

    def test_empty_mvp_scope_is_refused(self):
        self.company.save_artifact(
            self.project_id, contracts.PRODUCT_SPEC,
            problem="p", scope=[], acceptance_criteria=[], non_goals=[])
        with self.assertRaises(DesignError) as ctx:
            self.lead.draft(self.project_id)
        self.assertIn("MVP", str(ctx.exception))

    def test_the_lead_does_not_move_the_state(self):
        self.lead.design(self.project_id)
        self.assertEqual(self.company.state_of(self.project_id), state.DESIGNING)


# ================================================== Product Traceability

class TraceabilityTest(DesignTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.at_designing()
        self.lead.design(self.project_id)

    def test_every_feature_reaches_an_interaction(self):
        """Feature -> Flow -> Screen -> Component -> Interaction."""
        chain = self.lead.trace(self.project_id)
        self.assertEqual(sorted(chain), sorted(FEATURE_IDS))
        for feature, links in chain.items():
            with self.subTest(feature=feature):
                self.assertTrue(links["flows"])
                self.assertTrue(links["screens"])
                self.assertTrue(links["components"])
                self.assertTrue(links["interactions"])

    def test_nothing_is_dropped(self):
        self.assertEqual(self.lead.dropped_features(self.project_id), [])

    def test_shared_screens_still_name_every_feature(self):
        """여정 화면은 기능들이 공유한다 — 대신 추적이 흐려지면 안 된다.

        #75 이전에는 기능마다 전용 화면 3개가 있어 "화면이 겹치지 않는다" 가
        계약이었다. 여정 기반에서는 같은 단계의 기능이 화면을 공유하는 것이
        계약이고, 그 대가로 **화면이 자기와 관련된 기능을 전부 이름으로
        들고 있어야** 어느 기능이 빠졌는지 알 수 있다.
        """
        spec = self.company.artifact(self.project_id, contracts.DESIGN_SPEC)
        by_id = {s["screen_id"]: s for s in spec["screen_specs"]}
        chain = self.lead.trace(self.project_id)
        for feature_id, links in chain.items():
            for screen_id in links["screens"]:
                with self.subTest(feature=feature_id, screen=screen_id):
                    self.assertIn(feature_id,
                                  by_id[screen_id]["related_features"])
        # 공유가 실제로 일어난다 — 모든 여정이 같은 진입 화면을 지난다.
        shared = set.intersection(
            *(set(links["screens"]) for links in chain.values()))
        self.assertTrue(shared)


# ==================================================== UX Gate

class UxGateTest(DesignTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.at_designing()
        self.product_spec = self.company.artifact(
            self.project_id, contracts.PRODUCT_SPEC)

    def verdict(self, **overrides):
        return quality.ux_verdict(self.broken(**overrides), self.product_spec)

    def test_a_complete_design_passes(self):
        verdict = quality.ux_verdict(
            self.lead.draft(self.project_id), self.product_spec)
        self.assertTrue(verdict.ok, verdict.report())

    def test_a_dropped_feature_fails(self):
        body = self.lead.draft(self.project_id)
        body["user_flows"] = [f for f in body["user_flows"]
                              if f["feature_ref"] != FEATURE_IDS[0]]
        verdict = quality.ux_verdict(body, self.product_spec)
        self.assertFalse(verdict.ok)
        self.assertTrue(any(FEATURE_IDS[0] in r for r in verdict.reasons))

    def test_missing_user_flows_fail(self):
        verdict = self.verdict(user_flows=[])
        self.assertFalse(verdict.ok)
        self.assertTrue(any("User Flow" in r for r in verdict.reasons))

    def test_missing_happy_path_fails(self):
        body = self.lead.draft(self.project_id)
        for flow in body["user_flows"]:
            flow["happy_path"] = False
        verdict = quality.ux_verdict(body, self.product_spec)
        self.assertFalse(verdict.ok)
        self.assertTrue(any("Happy Path" in r for r in verdict.reasons))

    def test_missing_screens_fail(self):
        verdict = self.verdict(screen_specs=[])
        self.assertFalse(verdict.ok)

    def test_a_flow_pointing_at_no_screen_fails(self):
        body = self.lead.draft(self.project_id)
        body["user_flows"][0]["steps"] = ["없는-화면"]
        verdict = quality.ux_verdict(body, self.product_spec)
        self.assertFalse(verdict.ok)
        self.assertTrue(any("없는-화면" in r for r in verdict.reasons))

    def test_each_missing_state_fails_on_its_own(self):
        for missing in ("loading", "empty", "error"):
            with self.subTest(state=missing):
                body = self.lead.draft(self.project_id)
                for screen in body["screen_specs"]:
                    screen["states"] = [s for s in screen["states"]
                                        if s != missing]
                verdict = quality.ux_verdict(body, self.product_spec)
                self.assertFalse(verdict.ok)
                self.assertTrue(any(missing in r for r in verdict.reasons))

    def test_missing_responsive_rules_fail(self):
        self.assertFalse(self.verdict(responsive_rules=[]).ok)

    def test_missing_accessibility_rules_fail(self):
        self.assertFalse(self.verdict(accessibility_rules=[]).ok)


# ==================================================== Visual Gate

class VisualGateTest(DesignTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.at_designing()

    def verdict(self, **overrides):
        return quality.visual_verdict(self.broken(**overrides))

    def test_a_complete_design_passes(self):
        verdict = quality.visual_verdict(self.lead.draft(self.project_id))
        self.assertTrue(verdict.ok, verdict.report())

    def test_missing_visual_direction_fails(self):
        verdict = self.verdict(visual_direction={})
        self.assertFalse(verdict.ok)
        self.assertTrue(any("Visual Direction" in r for r in verdict.reasons))

    def test_a_half_written_visual_direction_fails(self):
        body = self.lead.draft(self.project_id)
        body["visual_direction"].pop("motion_style")
        verdict = quality.visual_verdict(body)
        self.assertFalse(verdict.ok)
        self.assertTrue(any("motion_style" in r for r in verdict.reasons))

    def test_missing_design_tokens_fail(self):
        verdict = self.verdict(design_tokens={})
        self.assertFalse(verdict.ok)
        self.assertTrue(any("Design Token" in r for r in verdict.reasons))

    def test_a_flat_typography_scale_fails(self):
        body = self.lead.draft(self.project_id)
        body["design_tokens"]["typography"] = ["body"]
        verdict = quality.visual_verdict(body)
        self.assertFalse(verdict.ok)
        self.assertTrue(any("Typography" in r for r in verdict.reasons))

    def test_a_thin_color_system_fails(self):
        body = self.lead.draft(self.project_id)
        body["design_tokens"]["color"] = ["text"]
        self.assertFalse(quality.visual_verdict(body).ok)

    def test_a_thin_spacing_system_fails(self):
        body = self.lead.draft(self.project_id)
        body["design_tokens"]["spacing"] = ["8"]
        self.assertFalse(quality.visual_verdict(body).ok)

    def test_a_screen_using_an_uncatalogued_component_fails(self):
        body = self.lead.draft(self.project_id)
        body["screen_specs"][0]["components"].append("button-one-off")
        verdict = quality.visual_verdict(body)
        self.assertFalse(verdict.ok)
        self.assertTrue(any("button-one-off" in r for r in verdict.reasons))

    def test_a_component_using_an_off_system_value_fails(self):
        body = self.lead.draft(self.project_id)
        body["components"][0]["tokens"].append("#ff00aa")
        verdict = quality.visual_verdict(body)
        self.assertFalse(verdict.ok)
        self.assertTrue(any("#ff00aa" in r for r in verdict.reasons))

    def test_a_screen_without_a_primary_action_fails(self):
        body = self.lead.draft(self.project_id)
        body["screen_specs"][0]["primary_action"] = ""
        verdict = quality.visual_verdict(body)
        self.assertFalse(verdict.ok)
        self.assertTrue(any("주 행동" in r for r in verdict.reasons))

    def test_components_are_reused_across_screens(self):
        """화면마다 새로 만들면 시스템이 아니다."""
        body = self.lead.draft(self.project_id)
        catalog = {c["component_id"] for c in body["components"]}
        counts = {
            cid: sum(1 for s in body["screen_specs"]
                     if cid in s["components"])
            for cid in catalog
        }
        self.assertGreaterEqual(max(counts.values()), quality.MIN_REUSE_SCREENS)


# ============================================== 두 축 -> DESIGN_READY

class DesignGateTest(DesignTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.at_designing()

    def store(self, body: dict) -> None:
        self.company.save_artifact(
            self.project_id, contracts.DESIGN_SPEC, **body)

    def test_both_axes_pass_reaches_design_ready(self):
        self.lead.design(self.project_id)
        self.company.transition(self.project_id, state.DESIGN_READY)
        self.assertEqual(
            self.company.state_of(self.project_id), state.DESIGN_READY)

    def test_ux_failure_alone_blocks_it(self):
        """Visual 이 완벽해도 UX 가 무너지면 통과가 아니다."""
        body = self.broken(responsive_rules=[])
        self.assertTrue(quality.visual_verdict(body).ok)
        self.store(body)
        with self.assertRaises(gates.GateError) as ctx:
            self.company.transition(self.project_id, state.DESIGN_READY)
        self.assertIn("[ux]", str(ctx.exception))
        self.assertEqual(self.company.state_of(self.project_id), state.DESIGNING)

    def test_visual_failure_alone_blocks_it(self):
        """UX 가 완벽해도 Visual 이 무너지면 통과가 아니다.

        계약을 통과하는 본문으로 무너뜨린다. 계약에서 먼저 걸리면 게이트가
        무엇을 막았는지 알 수 없다.
        """
        body = self.lead.draft(self.project_id)
        body["design_tokens"]["typography"] = ["body"]   # 위계가 없다
        product_spec = self.company.artifact(
            self.project_id, contracts.PRODUCT_SPEC)
        self.assertEqual(contracts.problems(
            contracts.new(contracts.DESIGN_SPEC, self.project_id, **body)), [])
        self.assertTrue(quality.ux_verdict(body, product_spec).ok)
        self.store(body)
        with self.assertRaises(gates.GateError) as ctx:
            self.company.transition(self.project_id, state.DESIGN_READY)
        self.assertIn("[visual]", str(ctx.exception))
        self.assertEqual(self.company.state_of(self.project_id), state.DESIGNING)

    def test_a_missing_design_spec_blocks_it(self):
        result = self.company.evaluate(self.project_id, state.DESIGN_READY)
        self.assertFalse(result.ok)

    def test_the_gate_compares_against_the_product_spec(self):
        """DesignSpec 만으로는 기능이 빠졌는지 알 수 없다."""
        self.assertIn(contracts.PRODUCT_SPEC,
                      gates.required_for(state.DESIGN_READY))

    def test_a_dropped_feature_blocks_design_ready(self):
        body = self.lead.draft(self.project_id)
        body["user_flows"] = [f for f in body["user_flows"]
                              if f["feature_ref"] != FEATURE_IDS[1]]
        self.store(body)
        with self.assertRaises(gates.GateError) as ctx:
            self.company.transition(self.project_id, state.DESIGN_READY)
        self.assertIn(FEATURE_IDS[1], str(ctx.exception))


# ==================================================== Design Review

class DesignReviewTest(DesignTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.at_designing()
        self.product_spec = self.company.artifact(
            self.project_id, contracts.PRODUCT_SPEC)

    def test_review_uses_four_perspectives(self):
        self.assertEqual(
            set(review.PERSPECTIVES),
            {"ux", "visual", "consistency", "accessibility"})

    def test_a_clean_design_passes_review(self):
        result = self.lead.review(
            self.project_id, self.lead.draft(self.project_id))
        self.assertTrue(result.ok, result.report())

    def test_review_is_recorded_even_when_it_finds_nothing(self):
        """돌리지 않은 것과 지적이 없는 것은 다르다."""
        self.lead.review(self.project_id, self.lead.draft(self.project_id))
        runs = self.lead.runs(self.project_id)
        self.assertTrue(any("review" in (row["note"] or "") for row in runs))

    def test_ux_findings_are_labelled(self):
        result = review.review(self.broken(user_flows=[]), self.product_spec)
        self.assertFalse(result.ok)
        self.assertTrue(result.by_perspective(review.UX))

    def test_visual_findings_are_labelled(self):
        result = review.review(self.broken(design_tokens={}), self.product_spec)
        self.assertTrue(result.by_perspective(review.VISUAL))

    def test_consistency_review_catches_undefined_states(self):
        body = self.broken(states={"default": "기본"})
        result = review.review(body, self.product_spec)
        findings = result.by_perspective(review.CONSISTENCY)
        self.assertTrue(findings)
        self.assertTrue(any("정의가 없는 상태" in f.detail for f in findings))

    def test_consistency_review_catches_duplicate_component_kinds(self):
        body = self.lead.draft(self.project_id)
        body["components"].append(
            {"component_id": "button-alt", "kind": "button", "tokens": ["accent"]})
        findings = review.review(body, self.product_spec).by_perspective(
            review.CONSISTENCY)
        self.assertTrue(any("button" in f.detail for f in findings))

    def test_accessibility_review_catches_missing_topics(self):
        body = self.broken(accessibility_rules=["대비 4.5:1 이상"])
        findings = review.review(body, self.product_spec).by_perspective(
            review.ACCESSIBILITY)
        self.assertTrue(findings)
        self.assertTrue(any("키보드" in f.detail for f in findings))

    def test_a_failed_review_stops_the_save(self):
        """지적이 남은 채로 저장하면 저장소와 통과한 것이 달라진다."""
        original = design_skills.accessibility_rules
        design_skills.accessibility_rules = lambda: []
        self.addCleanup(setattr, design_skills, "accessibility_rules", original)

        with self.assertRaises(DesignError) as ctx:
            self.lead.design(self.project_id)
        self.assertIn("리뷰", str(ctx.exception))
        self.assertIsNone(
            self.company.artifact(self.project_id, contracts.DESIGN_SPEC))


# ================================================== Product 경계

class ProductBoundaryTest(DesignTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.at_designing()

    def test_designing_never_touches_the_product_spec(self):
        before = self.company.artifact(self.project_id, contracts.PRODUCT_SPEC)
        self.lead.design(self.project_id)
        after = self.company.artifact(self.project_id, contracts.PRODUCT_SPEC)
        self.assertEqual(after, before)

    def test_the_lead_has_no_way_to_write_a_product_spec(self):
        """고칠 수 있으면 두 판단의 경계가 사라진다.

        문자열 검색이 아니라 구문 트리로 본다 - `save_artifact` 에 어떤
        artifact_type 이 넘어가는지가 실제로 지켜야 하는 것이다.
        """
        writes = set()
        for path in sorted((ROOT / "company" / "design").rglob("*.py")):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if not isinstance(node, ast.Call):
                    continue
                if not ast.unparse(node.func).endswith("save_artifact"):
                    continue
                for argument in node.args:
                    writes.add(ast.unparse(argument))
        self.assertNotIn("contracts.PRODUCT_SPEC", writes)
        # 디자인이 쓰는 것은 자기 산출물과 되돌려 보내는 피드백뿐이다.
        self.assertEqual(
            writes & {"contracts.DESIGN_SPEC", "contracts.DESIGN_FEEDBACK"},
            {"contracts.DESIGN_SPEC", "contracts.DESIGN_FEEDBACK"})

    def test_a_business_rule_problem_comes_back_as_feedback(self):
        artifact = self.lead.feedback(
            self.project_id,
            design_issue="가입이 5단계라 첫 화면에 담기지 않는다",
            reason="첫 진입에서 이탈이 커진다",
            affected_requirement="가입 절차",
            suggested_change="1단계로 줄이고 나머지는 나중에 받자",
            severity="blocker",
        )
        self.assertEqual(artifact["artifact_type"], contracts.DESIGN_FEEDBACK)
        self.assertEqual(contracts.problems(artifact), [])
        self.assertEqual(artifact["affected_requirement"], "가입 절차")

    def test_feedback_does_not_change_the_product_spec(self):
        before = self.company.artifact(self.project_id, contracts.PRODUCT_SPEC)
        self.lead.feedback(
            self.project_id, "문제", "이유", "가격", "제안", "major")
        self.assertEqual(
            self.company.artifact(self.project_id, contracts.PRODUCT_SPEC),
            before)

    def test_feedback_is_readable_later(self):
        self.lead.feedback(
            self.project_id, "문제", "이유", "권한 정책", "제안", "minor")
        given = self.lead.feedback_given(self.project_id)
        self.assertEqual(len(given), 1)
        self.assertEqual(given[0]["affected_requirement"], "권한 정책")

    def test_an_unknown_severity_is_refused(self):
        with self.assertRaises(contracts.ArtifactError):
            self.lead.feedback(
                self.project_id, "문제", "이유", "가격", "제안", "치명적")


# ==================================================== Reference 해석

class ReferenceTest(unittest.TestCase):
    def test_no_reference_gives_a_neutral_direction(self):
        self.assertEqual(references.interpret(None).principles,
                         references.NEUTRAL)

    def test_a_reference_becomes_principles_not_a_copy(self):
        result = references.interpret(["토스처럼 깔끔한 느낌"])
        self.assertEqual(result.principles["decoration"], "minimal")
        # 결과물 안에 제품 이름이 남으면 나중에 그것을 보고 따라 그리게 된다.
        self.assertFalse(result.mentions("토스"))

    def test_the_source_is_cited_separately(self):
        result = references.interpret(["Linear 처럼 밀도 높은 느낌"])
        self.assertIn("Linear 처럼 밀도 높은 느낌", result.cited)
        self.assertEqual(result.principles["density"], "compact")

    def test_an_unknown_reference_is_reported_not_invented(self):
        result = references.interpret(["뭔가 그런 느낌"])
        self.assertEqual(result.unresolved, ("뭔가 그런 느낌",))
        self.assertEqual(result.principles, references.NEUTRAL)

    def test_interpretation_is_deterministic(self):
        hints = ["깔끔하게", "이미지 중심으로"]
        self.assertEqual(references.interpret(hints),
                         references.interpret(hints))

    def test_principles_reach_the_design_system(self):
        """해석이 값으로 내려가지 않으면 해석한 의미가 없다."""
        compact, _ = design_skills.design_system(
            references.interpret(["밀도 높게"]))
        spacious, _ = design_skills.design_system(
            references.interpret(["읽기 좋은 매거진처럼"]))
        self.assertNotEqual(compact["spacing"], spacious["spacing"])


class ReferenceInDesignTest(DesignTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.at_designing()

    def test_a_reference_changes_the_direction_but_still_passes(self):
        spec = self.lead.design(self.project_id, ["Linear 처럼 밀도 높게"])
        self.assertEqual(spec["visual_direction"]["spacing_density"], "compact")
        self.company.transition(self.project_id, state.DESIGN_READY)

    def test_the_reference_name_does_not_leak_into_the_design(self):
        spec = self.lead.design(self.project_id, ["Airbnb 처럼 이미지 중심"])
        text = repr(spec["visual_direction"]) + repr(spec["design_tokens"])
        self.assertNotIn("Airbnb", text)


# =============================================== Design System 재사용

class DesignSystemTest(DesignTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.at_designing()
        self.spec = self.lead.design(self.project_id)

    def test_the_system_covers_the_required_component_kinds(self):
        kinds = {c["kind"] for c in self.spec["components"]}
        for kind in ("button", "input", "card", "navigation", "modal",
                     "bottom_sheet", "feedback", "empty_state", "loading",
                     "error"):
            with self.subTest(kind=kind):
                self.assertIn(kind, kinds)

    def test_every_token_group_is_defined(self):
        for group in contracts.design.TOKEN_GROUPS:
            with self.subTest(group=group):
                self.assertTrue(self.spec["design_tokens"][group])

    def test_states_are_defined_once_in_the_system(self):
        """화면마다 로딩을 다르게 그리면 그것은 시스템이 아니다."""
        for name in ("default", "loading", "empty", "error", "success"):
            with self.subTest(state=name):
                self.assertIn(name, self.spec["states"])

    def test_components_only_use_defined_tokens(self):
        defined = {
            name for group in contracts.design.TOKEN_GROUPS
            for name in self.spec["design_tokens"][group]
        }
        for component in self.spec["components"]:
            with self.subTest(component=component["component_id"]):
                self.assertTrue(set(component["tokens"]) <= defined)


# ================================================ Engineering Handoff

class EngineeringHandoffTest(DesignTestBase):
    """C2 Adapter 가 진짜 ProductSpec + DesignSpec 을 받아들이는지 다시 본다."""

    def setUp(self) -> None:
        super().setUp()
        self.at_designing()
        self.lead.design(self.project_id)
        self.company.transition(self.project_id, state.DESIGN_READY)
        self.company.transition(self.project_id, state.BUILDING)

    def test_the_adapter_translates_the_real_specs(self):
        runner = _RecordingRunner()
        engineering = adapter.EngineeringAdapter(self.company, runner)
        request = engineering.build_request(self.project_id)
        criteria = PRODUCT_BODY["acceptance_criteria"]

        # task 는 unit 하나당 하나다. 완료 조건은 requirement 로 전부 실려
        # 있어야 하고, 실제 DesignSpec 에는 화면·흐름이 있으므로 그것도 전부
        # 내려가야 한다.
        carried = request.carried_requirement_ids()
        for index in range(1, len(criteria) + 1):
            with self.subTest(criterion=f"c{index}"):
                self.assertIn(f"c{index}", carried)
        design = self.company.artifact(self.project_id, contracts.DESIGN_SPEC)
        self.assertTrue(design["screen_specs"])
        self.assertTrue(design["user_flows"])
        self.assertEqual(
            len(carried),
            len(criteria) + len(design["screen_specs"])
            + len(design["user_flows"]),
        )
        # 묶였으므로 task 수는 요구 수보다 작다
        self.assertLess(len(request.tasks), len(carried))

    def test_design_constraints_reach_engineering(self):
        """Engineering 이 UX/UI 를 다시 설계해야 한다면 Handoff 가 실패한 것이다."""
        engineering = adapter.EngineeringAdapter(self.company, _RecordingRunner())
        request = engineering.build_request(self.project_id)
        criteria = " ".join(
            c for entry in request.tasks for c in entry["acceptance_criteria"])
        self.assertIn("디자인 제약", criteria)
        self.assertIn("밀도", criteria)

    def test_the_full_chain_reaches_build_ready(self):
        runner = _RecordingRunner()
        engineering = adapter.EngineeringAdapter(self.company, runner)
        run_id = engineering.submit(self.project_id)
        engineering.collect(self.project_id, run_id)
        self.company.transition(self.project_id, state.BUILD_READY)
        self.assertEqual(
            self.company.state_of(self.project_id), state.BUILD_READY)


# ------------------------------------------------- 사용자 여정 (journey)

def _journey_features() -> list[dict]:
    """여정 네 단계에 고루 떨어지는 feature 10개.

    **단계는 제품이 밝힌다** (`journey_stage`). 앞선 판은 user_task 문장에서
    어휘로 맞혔는데, 그 방식이 G0 실측 F-05 에서 6개를 전부 intake 로 보냈다.
    이 목록의 순서를 바꿔도 화면 구성은 같아야 한다는 성질은 그대로다 —
    이제는 배정이 순번이 아니라 **선언**에서 나오기 때문이다.
    """
    specs = [
        ("f-login", "이메일 로그인", "이메일로 로그인해 내 계정에 진입한다", "entry"),
        ("f-invite", "팀원 초대", "팀원을 초대해 함께 쓰기 시작한다", "entry"),
        ("f-add-item", "항목 추가", "새 항목을 입력해 등록한다", "intake"),
        ("f-import", "CSV 가져오기", "기존 데이터를 한꺼번에 투입한다", "intake"),
        ("f-edit", "항목 수정", "항목 내용을 고쳐 쓴다", "work"),
        ("f-assign", "담당자 지정", "항목의 담당자를 바꾼다", "work"),
        ("f-archive", "항목 보관", "끝난 항목을 정리해 치운다", "work"),
        ("f-track", "진행 현황", "전체 진행 현황을 확인한다", "overview"),
        ("f-search", "항목 검색", "원하는 항목을 검색해 찾는다", "overview"),
        ("f-report", "주간 요약", "한 주의 요약 리포트를 확인한다", "overview"),
    ]
    return [feature(fid, name, task, journey_stage=stage)
            for fid, name, task, stage in specs]


class JourneyTest(unittest.TestCase):
    """화면은 feature 개수의 배수가 아니라 여정 단계에서 나온다."""

    def test_module_imports_no_harness(self):
        source = (ROOT / "company" / "design" / "journey.py").read_text(
            encoding="utf-8")
        imported = []
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Import):
                imported.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported.append(node.module or "")
        offending = [name for name in imported
                     if name.split(".")[0] == "harness"]
        self.assertEqual([], offending, "journey 는 harness 를 모른다")

    def test_ten_features_do_not_make_thirty_screens(self):
        features = _journey_features()
        flows, screens = journey.user_journey(features)
        self.assertEqual(10, len(features))
        self.assertEqual(10, len(flows), "흐름은 feature 마다 하나다")
        # feature×3 규칙이라면 30이었을 것이다. 여정 단계는 넷뿐이다.
        self.assertEqual(4, len(screens))
        self.assertNotEqual(30, len(screens))
        self.assertNotEqual(0, len(screens) % len(features),
                            "화면 수가 feature 수의 배수라면 여전히 곱셈이다")

    def test_different_features_share_a_screen(self):
        flows, screens = journey.user_journey(_journey_features())
        by_ref = {flow["feature_ref"]: set(flow["steps"]) for flow in flows}
        shared = by_ref["f-track"] & by_ref["f-search"]
        self.assertTrue(shared, "현황 확인 단계의 두 기능이 화면을 공유한다")
        # 모든 흐름이 진입 화면을 지난다 — 여정의 시작은 하나다.
        everyone = set.intersection(*by_ref.values())
        self.assertTrue(everyone)

    def test_supporting_feature_has_no_dedicated_screen(self):
        features = [
            feature("f-track", "주문 상태 조회", "주문이 지금 어디쯤인지 확인한다"),
            feature("f-add", "주문 등록", "새 주문을 등록한다"),
            dict(feature("f-notify", "지연 알림", "늦어지면 알림으로 안다",
                         ["지연 시 알림이 간다"]), ui="supporting"),
        ]
        flows, screens = journey.user_journey(features)
        screen_ids = {screen["screen_id"] for screen in screens}
        marks = ("f-notify", design_skills.slug("지연 알림"))
        dedicated = [sid for sid in screen_ids
                     if any(mark in sid for mark in marks)]
        self.assertEqual([], dedicated, "supporting 은 전용 화면이 0개다")
        flow = next(f for f in flows if f["feature_ref"] == "f-notify")
        self.assertGreaterEqual(len(flow["steps"]), 2)
        self.assertTrue(set(flow["steps"]) <= screen_ids,
                        "흐름은 실재하는 공유 화면만 지난다")
        verified = {line for screen in screens
                    for line in screen["verifies"]}
        self.assertIn("지연 시 알림이 간다", verified,
                      "전용 화면이 없어도 완료 조건은 공유 화면이 확인한다")

    def test_every_acceptance_line_is_verified_somewhere(self):
        features = _journey_features()
        flows, screens = journey.user_journey(features)
        verified = {line for screen in screens
                    for line in screen["verifies"]}
        for entry in features:
            for line in entry["acceptance"]:
                self.assertIn(line, verified)

    def test_screen_purposes_do_not_repeat(self):
        _, screens = journey.user_journey(_journey_features())
        purposes = [screen["purpose"] for screen in screens]
        self.assertEqual(len(purposes), len(set(purposes)))

    def test_journey_is_deterministic(self):
        first = journey.user_journey(_journey_features())
        second = journey.user_journey(_journey_features())
        self.assertEqual(first, second)

    def test_empty_features_are_refused(self):
        with self.assertRaisesRegex(journey.JourneyError, "비어"):
            journey.user_journey([])

    def test_duplicate_feature_ids_are_refused(self):
        features = [
            feature("f-x", "하나", "무언가를 등록한다"),
            feature("f-x", "둘", "무언가를 확인한다"),
        ]
        with self.assertRaisesRegex(journey.JourneyError, "중복.*f-x"):
            journey.user_journey(features)

    def test_a_ui_value_outside_the_choices_is_refused(self):
        bad = dict(feature("f-y", "셋", "무언가를 한다"), ui="screen")
        with self.assertRaisesRegex(journey.JourneyError,
                                    "허용되지 않는다"):
            journey.user_journey([bad])

    # ---- review run#123 의 지적: supporting 분기가 변이에도 죽어야 한다

    def _sole_work_occupant(self, ui: str | None) -> list[dict]:
        """work 단계에 떨어지는 feature 가 하나뿐인 집합.

        "자동 정리" 는 `journey_stage="work"` 로 스스로 밝힌다. 그래서
        이 feature 의 ui 값이 jr-work 화면의 존재를 **혼자** 결정한다 —
        supporting 판정을 꺼 버리는 변이는 여기서 화면 수가 달라져 죽는다.
        """
        auto = feature("f-auto", "자동 정리", "끝난 항목이 자동으로 정리된다",
                       ["끝난 항목이 자동으로 치워진다"], journey_stage="work")
        if ui is not None:
            auto = dict(auto, ui=ui)
        return [
            feature("f-track", "진행 현황", "전체 진행 현황을 확인한다",
                    journey_stage="overview"),
            feature("f-add", "항목 추가", "새 항목을 입력해 등록한다",
                    journey_stage="intake"),
            auto,
        ]

    def test_a_supporting_sole_occupant_does_not_open_its_stage(self):
        flows, screens = journey.user_journey(self._sole_work_occupant("supporting"))
        screen_ids = {screen["screen_id"] for screen in screens}
        self.assertNotIn("jr-work", screen_ids,
                         "supporting feature 는 단계를 열지 못한다")
        self.assertEqual({"jr-entry", "jr-intake", "jr-overview"}, screen_ids)
        # 전용 화면이 없어도 완료 조건은 관측되는 공유 화면(overview)이 진다.
        overview = next(s for s in screens if s["screen_id"] == "jr-overview")
        self.assertIn("끝난 항목이 자동으로 치워진다", overview["verifies"])
        flow = next(f for f in flows if f["feature_ref"] == "f-auto")
        self.assertEqual(["jr-entry", "jr-overview"], flow["steps"])

    def test_the_same_feature_as_user_facing_opens_the_stage(self):
        """supporting 대비쌍 — ui 하나만 바꾸면 jr-work 가 생긴다."""
        for ui in ("user_facing", None):
            flows, screens = journey.user_journey(self._sole_work_occupant(ui))
            screen_ids = {screen["screen_id"] for screen in screens}
            self.assertIn("jr-work", screen_ids,
                          f"ui={ui!r} 이면 반복 작업 화면이 서야 한다")
            work = next(s for s in screens if s["screen_id"] == "jr-work")
            self.assertIn("끝난 항목이 자동으로 치워진다", work["verifies"])
            flow = next(f for f in flows if f["feature_ref"] == "f-auto")
            self.assertEqual(["jr-entry", "jr-work"], flow["steps"])

    # ---- F-05: 단계는 문장에서 맞히지 않는다. 제품이 말한다.
    #
    # 앞선 판의 시험 둘(`test_ascii_keywords_*`)은 어휘 목록이 단어 경계로
    # 걸리는지를 재고 있었다. 그 목록 자체가 F-05 의 원인이었으므로 시험도
    # 함께 움직인다 — 지우지 않고 **새 규칙**을 같은 자리에서 못박는다.

    def test_a_declared_stage_is_used_as_declared(self):
        for stage in journey.DECLARABLE_STAGES:
            entry = {"user_task": "무엇이든", "acceptance": [],
                     journey.STAGE_FIELD: stage}
            self.assertEqual(stage, journey.stage_of(entry))

    def test_an_undeclared_feature_is_not_guessed(self):
        """**추측하지 않는다.** 조용히 한 단계로 떨어지지 않는다."""
        for task in ("새 항목을 입력해 등록한다", "전체 현황을 확인한다",
                     "add an item", "check the status", "sign in"):
            entry = {"user_task": task, "acceptance": []}
            self.assertEqual(journey.STAGE_UNKNOWN, journey.stage_of(entry),
                             f"{task!r} 를 문장으로 맞혔다")

    def test_a_negated_sentence_is_not_read_as_the_positive(self):
        """G0 실측 F-05 의 그 문장 그대로.

        "계정 **생성**이나 설치 **없이**" 가 생성(intake)으로 읽혀 첫 진입
        기능이 데이터 투입 단계로 갔다. 이제 어느 단계로도 읽히지 않는다.
        """
        entry = {
            "user_task": "처음 열었을 때 무엇을 하는 곳인지 알고 바로 첫 세션을 시작한다",
            "acceptance": [
                "저장된 세션이 하나도 없을 때 빈 상태 화면이 제품의 목적 한 줄과 시작 버튼을 함께 보여준다",
                "시작 버튼을 누르면 계정 생성이나 설치 없이 곧바로 세션 설정으로 넘어간다",
            ],
        }
        self.assertNotEqual(journey.STAGE_INTAKE, journey.stage_of(entry),
                            "부정문이 다시 긍정으로 읽힌다")
        self.assertEqual(journey.STAGE_UNKNOWN, journey.stage_of(entry))

    def test_a_mistyped_declaration_is_named_not_swallowed(self):
        """**틀리게 말한 것과 말하지 않은 것은 다르다.**

        `"Work"` 같은 오타를 조용히 `unknown` 으로 삼키면 제품은 말했다고
        믿고 설계는 못 들은 채로 간다 — 그 어긋남이 F-05 의 모양이다.
        잘못된 `ui` 값이 이미 `JourneyError` 를 내므로 같이 대한다.
        """
        for bad in ("없는단계", "Work", "INTAKE", " "):
            with self.subTest(value=bad):
                entry = {"user_task": "x", "acceptance": [],
                         journey.STAGE_FIELD: bad}
                with self.assertRaises(journey.JourneyError):
                    journey.stage_of(entry)

    def test_saying_nothing_is_still_unknown(self):
        """칸이 아예 없으면 오류가 아니다 — 말하지 않은 것은 틀린 것이 아니다."""
        self.assertEqual(journey.STAGE_UNKNOWN,
                         journey.stage_of({"user_task": "x", "acceptance": []}))

    #: 이 모듈이 가질 수 있는 **모듈 수준 이름** 전부. 늘리려면 여기를
    #: 고쳐야 하고, 그것은 "이것이 제품 지식인가" 를 다시 판단했다는 뜻이다.
    #:
    #: `_SCREEN_SHAPES` 는 **아직 허용하지만 옳아서가 아니다.** 화면의 문구·
    #: 레이아웃·컴포넌트를 상수로 들고 있어 제품이 달라져도 같은 설계가
    #: 나온다 — 그것이 G0 실측 F-06 이고 goal #33 의 task #167 이 그 자리를
    #: 맡는다. `stage_of()` 는 이 표를 읽지 않으므로 F-05 와는 무관하다.
    #: **닫혔다고 적지 않는다.**
    ALLOWED_MODULE_NAMES = {
        "STAGE_ENTRY", "STAGE_INTAKE", "STAGE_WORK", "STAGE_OVERVIEW",
        "STAGE_ORDER", "STAGE_FIELD", "STAGE_UNKNOWN", "DECLARABLE_STAGES",
        "ALWAYS_STAGES", "_SCREEN_SHAPES",
        #: 제품이 말하는 칸의 **이름**이다. 값이 아니라 이름이므로 제품
        #: 지식이 아니다 — 어느 제품에서도 같은 문자열이고, 그 안에 무엇이
        #: 담기는지는 판정 모듈이 알지 못한다 (F-06, task #167).
        "COMPONENTS_FIELD", "PRIMARY_FIELD",
    }

    def test_it_declares_no_constant_beyond_the_allowed_set(self):
        """**제품 지식은 대개 새 상수로 들어온다.**

        앞선 판은 "짧은 문자열 4개 이상" 이라는 문턱으로 어휘 표를 찾았다.
        그 검사는 피해 갈 수 있다 (리뷰 실측 — 둘 다 213개 시험을 통과했다):

            PRODUCT_TOPIC = "맛집 지도 추천"       공백이 있어 세지 않는다
            _CRM_WORDS = ("견적", "고객사", "수주")  3개라 문턱 아래다

        무엇이 **있는지**를 재면 언제나 이런 구멍이 남는다. 무엇이 **있어도
        되는지**를 재면 남지 않는다 — `tests/test_company_lineage.py` 의
        `ALLOWED_MODULE_NAMES` 와 같은 방식이고, 그 시험의 설명이 task #152
        에서 똑같은 탈출(`TOPIC = "맛집 지도"`)을 실측했다고 적어 두었다.
        """
        assigned = set()
        for node in ast.parse(Path(journey.__file__).read_text(
                encoding="utf-8")).body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name):
                        assigned.add(target.id)
                    elif isinstance(target, ast.Tuple):
                        assigned.update(e.id for e in target.elts
                                        if isinstance(e, ast.Name))
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                assigned.add(node.target.id)
        self.assertEqual(
            assigned - self.ALLOWED_MODULE_NAMES, set(),
            "선언되지 않은 모듈 상수가 생겼다 — 제품 지식일 수 있다")

    def test_the_known_limit_is_written_down(self):
        """이 검사가 **못 잡는 것**을 적어 둔다.

        모듈 수준 이름만 본다. 함수 **안에서** 만든 표는 잡지 못한다:

            def stage_of(entry):
                WORDS = ("견적", "고객사")     <- 이 검사 밖이다

        그 자리는 동작 시험이 잡는다 — 선언을 무시하고 문장으로 맞히면
        `test_an_undeclared_feature_is_not_guessed` 와
        `test_a_declared_stage_is_used_as_declared` 가 함께 죽는다 (리뷰
        실측: 함수 안 표 변이가 2건을 죽였다). 검사를 실제보다 강하다고
        믿지 않기 위해 여기 적는다.
        """
        source = Path(journey.__file__).read_text(encoding="utf-8")
        self.assertIn("def stage_of", source)
        module_level = {node.targets[0].id
                        for node in ast.parse(source).body
                        if isinstance(node, ast.Assign)
                        and isinstance(node.targets[0], ast.Name)}
        self.assertIn("STAGE_FIELD", module_level,
                      "선언 칸 이름이 모듈 수준에 없다면 이 검사는 헛돈다")


class DeclaredStageReachesTheDesignTest(unittest.TestCase):
    """선언이 **화면과 흐름까지** 닿는가 — G0 파일럿 입력 그대로.

    #165 는 배정이 어휘 우연으로 정해지는 것을 끝냈다. 그것만으로는 설계가
    달라지지 않는다: 선언이 적재에서 버려지거나 화면 생성에 닿지 않으면
    제품은 말했는데 설계는 못 들은 채로 간다.

    G0 실측(F-05):

        배정      6/6 intake          work 단계가 비어 있었다
        화면      3개                 집중 세션 화면이 없었다
        verifies  jr-intake 에 21건   나머지 두 화면은 0건
        흐름      6개가 전부 같은 경로

    fixture 를 손으로 짓지 않고 `projects/focus-pilot/inputs.json` 을 읽는다 —
    손으로 지으면 "실제 입력에서도 되는가" 를 재지 못한다.
    """

    PILOT = Path(__file__).resolve().parent.parent / "projects" / "focus-pilot"

    def features(self) -> list[dict]:
        loaded = product_inputs.load(self.PILOT / "inputs.json")
        return list(loaded.features)

    def journey(self):
        return journey.user_journey(self.features())

    def test_the_pilot_input_declares_every_stage(self):
        """입력이 말하지 않으면 아래 시험들은 아무것도 재지 못한다."""
        stages = {f["feature_id"]: journey.stage_of(f) for f in self.features()}
        self.assertNotIn(journey.STAGE_UNKNOWN, stages.values(),
                         f"단계를 밝히지 않은 feature 가 있다: {stages}")

    def test_the_focus_session_screen_exists(self):
        """G0 에서 **아예 없었던** 화면. 집중 타이머의 세션이 도는 자리다."""
        _flows, screens = self.journey()
        ids = [s["screen_id"] for s in screens]
        self.assertIn("jr-work", ids, f"반복 작업 화면이 없다: {ids}")

    def test_the_declaration_survives_loading(self):
        """적재가 선언을 버리면 여기서 걸린다.

        `_records()` 는 기록을 다시 짓는다 — 옮겨 적지 않은 칸은 조용히
        사라진다. 실측: `ui` 가 그렇게 사라지고 있었다.
        """
        for entry in self.features():
            self.assertIn(journey.STAGE_FIELD, entry,
                          f"{entry['feature_id']}: 선언이 적재에서 사라졌다")

    def test_acceptance_criteria_do_not_pile_onto_one_screen(self):
        """**쏠림이 드러난다.** G0 에서는 21개가 전부 한 화면에 실렸다.

        임계값을 두지 않는다 — "몇 건까지 괜찮은가" 는 이 층이 답할 수 있는
        질문이 아니다. 재는 것은 **한 화면이 전부를 지고 있는가** 뿐이다.
        """
        _flows, screens = self.journey()
        counts = {s["screen_id"]: len(s["verifies"]) for s in screens}
        total = sum(counts.values())
        self.assertTrue(total, "완료 조건이 하나도 실리지 않았다")
        self.assertNotEqual(
            max(counts.values()), total,
            f"한 화면이 완료 조건 전부를 지고 있다: {counts}")
        carrying = [sid for sid, n in counts.items() if n]
        self.assertGreater(len(carrying), 1,
                           f"완료 조건을 진 화면이 하나뿐이다: {counts}")

    def test_flows_do_not_all_take_the_same_path(self):
        """G0 에서는 6개 흐름의 steps 가 전부 같았다."""
        flows, _screens = self.journey()
        paths = {tuple(f["steps"]) for f in flows}
        self.assertGreater(len(paths), 1,
                           f"흐름 {len(flows)}개가 전부 같은 경로다: {paths}")

    def test_every_flow_ends_where_its_feature_is_observed(self):
        """흐름의 끝은 그 기능의 효과가 보이는 화면이다 — 임의의 화면이 아니다."""
        flows, screens = self.journey()
        ids = {s["screen_id"] for s in screens}
        for flow in flows:
            with self.subTest(flow=flow["flow_id"]):
                self.assertIn(flow["steps"][-1], ids)
                self.assertEqual(flow["steps"][0], "jr-entry")


class DifferentProductsGetDifferentDesignsTest(unittest.TestCase):
    """**서로 다른 제품이 서로 다른 설계를 받는가** (G0 실측 F-06).

    G0 에서 1인 CRM 과 집중 타이머의 DesignSpec 은 `accessibility_rules` ·
    `responsive_rules` · `states` · `design_tokens` · `constraints` 가 전부
    같았고, 두 제품을 가른 칸은 `brand_tone` 하나뿐이었다 — 그것도 각자
    **첫 feature 의 user_task 를 그대로 옮긴 것**이라 좋은 이유가 아니었다.

    화면 쪽 증상이 더 뚜렷했다. 집중 타이머의 세션 화면이

        primary_action = '변경 저장'
        purpose        = '넣어 둔 것을 고치고 처리한다'

    였다. 집중도 타이머도 세션도 없다 — 단계별 상수(`_SCREEN_SHAPES`)에서
    나온 CRM 형 문구다.
    """

    def timer(self) -> list[dict]:
        return [
            feature("f-onboard", "첫 진입 안내",
                    "처음 열었을 때 무엇을 하는 곳인지 알고 바로 첫 세션을 시작한다",
                    journey_stage="entry"),
            feature("f-setup", "세션 설정",
                    "이번에 집중할 할 일 하나와 집중할 시간을 정한다",
                    journey_stage="intake"),
            dict(feature("f-run", "집중 세션 실행",
                         "정한 시간 동안 집중하면서 얼마나 남았는지 확인한다",
                         journey_stage="work"), primary=True),
            #: **한 화면에 둘 이상이어야 순서가 드러난다.** 화면마다 하나면
            #: 뒤집어도 달라질 것이 없고, 그러면 순서 시험이 아무것도 재지
            #: 않는다 (리뷰 실측: 정렬을 지워도 통과했다).
            feature("f-complete", "완료와 회고",
                    "끝난 세션에 대해 한 줄로 무엇을 했는지 남긴다",
                    journey_stage="work"),
            feature("f-history", "기록 확인",
                    "지금까지 무엇에 얼마나 집중했는지 되돌아본다",
                    journey_stage="overview"),
        ]

    def crm(self) -> list[dict]:
        return [
            feature("c-login", "계정 로그인",
                    "이메일로 로그인해 내 고객 목록을 연다", journey_stage="entry"),
            feature("c-add", "고객 등록",
                    "새 고객의 연락처와 메모를 적어 둔다", journey_stage="intake"),
            feature("c-note", "상담 기록",
                    "고객과 나눈 이야기를 그때그때 남긴다", journey_stage="work"),
            feature("c-find", "고객 검색",
                    "이름으로 고객을 찾아 지난 기록을 본다", journey_stage="overview"),
        ]

    def actions(self, features: list[dict]) -> dict:
        _flows, screens = journey.user_journey(features)
        return {s["screen_id"]: s["primary_action"] for s in screens}

    def purposes(self, features: list[dict]) -> dict:
        _flows, screens = journey.user_journey(features)
        return {s["screen_id"]: s["purpose"] for s in screens}

    def test_two_products_share_no_screen_action(self):
        """G0 에서는 네 화면의 주 행동이 **전부** 같았다."""
        timer, crm = self.actions(self.timer()), self.actions(self.crm())
        shared = {sid for sid in timer if timer[sid] == crm.get(sid)}
        self.assertEqual(shared, set(),
                         f"두 제품이 같은 주 행동을 받는다: {shared}")

    def test_two_products_share_no_screen_purpose(self):
        timer, crm = self.purposes(self.timer()), self.purposes(self.crm())
        shared = {sid for sid in timer if timer[sid] == crm.get(sid)}
        self.assertEqual(shared, set(),
                         f"두 제품이 같은 화면 목적을 받는다: {shared}")

    def test_the_work_screen_speaks_the_products_words(self):
        """집중 타이머의 세션 화면이 이 제품의 말로 적힌다."""
        actions = self.actions(self.timer())
        self.assertEqual(actions["jr-work"], "집중 세션 실행")
        self.assertNotEqual(actions["jr-work"], "변경 저장",
                            "여정 단계의 일반 동사가 그대로 나온다")

    def test_a_screen_with_no_feature_keeps_the_neutral_wording(self):
        """말한 것이 없으면 지어내지 않는다.

        feature 가 하나도 실리지 않은 화면(여기서는 intake/work 가 비었다)은
        상수 문구를 그대로 쓴다 — 없는 말을 만들어 내는 것보다 낫다.
        """
        only_entry = [feature("f-x", "들어오기", "제품에 들어온다",
                              journey_stage="entry")]
        purposes = self.purposes(only_entry)
        self.assertEqual(purposes["jr-overview"],
                         journey._SCREEN_SHAPES["overview"]["purpose"])

    def test_screen_wording_does_not_depend_on_input_order(self):
        """**목록을 뒤집어도 화면의 말이 그대로여야 한다.**

        앞선 판은 `_primary` 가 입력 순서의 첫 번째를 집었다. 리뷰 실측:
        파일럿 입력을 뒤집자 `jr-work` 의 주 행동이 '집중 세션 실행' 에서
        '완료와 회고' 로 바뀌었다 — `value_proposition` 에서 없앤 병을
        같은 변경에서 화면 쪽에 새로 넣은 것이다.
        """
        forward = self.timer()
        backward = list(reversed(forward))
        self.assertNotEqual(forward, backward, "뒤집을 것이 없다")
        self.assertEqual(self.actions(forward), self.actions(backward),
                         "목록 순서가 주 행동을 바꾼다")
        self.assertEqual(self.purposes(forward), self.purposes(backward),
                         "목록 순서가 화면 목적을 바꾼다")

    def test_the_product_says_which_action_is_primary(self):
        """제품이 말하면 그것이 주 행동이다 — 정렬 우연이 아니라."""
        feats = [
            feature("f-b-late", "나중 이름", "두 번째 일을 한다",
                    journey_stage="work"),
            feature("f-a-early", "앞선 이름", "첫 번째 일을 한다",
                    journey_stage="work"),
        ]
        #: 아무도 말하지 않으면 feature_id 순 — 결정적이되 제품의 뜻은 아니다.
        self.assertEqual(self.actions(feats)["jr-work"], "앞선 이름")
        #: 제품이 말하면 그 말이 이긴다.
        spoken = [dict(feats[0], primary=True), feats[1]]
        self.assertEqual(self.actions(spoken)["jr-work"], "나중 이름")

    def test_product_components_appear_on_the_screen(self):
        """제품이 말한 부품이 화면에 실린다 (F-06).

        G0 에서는 카탈로그가 열 개 고정이라 집중 타이머에 타이머도 진행
        표시도 세션 카드도 없었다.
        """
        feats = [feature("f-run", "집중 세션 실행", "정한 시간 동안 집중한다",
                         journey_stage="work")]
        feats[0]["ui_components"] = [
            {"component_id": "session-timer", "kind": "timer"},
            {"component_id": "progress-ring", "kind": "progress"}]
        _flows, screens = journey.user_journey(feats)
        work = next(s for s in screens if s["screen_id"] == "jr-work")
        for name in ("session-timer", "progress-ring"):
            self.assertIn(name, work["components"])

    def test_a_product_that_says_nothing_gets_no_invented_components(self):
        """말하지 않으면 지어내지 않는다 — 시스템 부품만 남는다."""
        feats = [feature("f-x", "무언가", "무언가를 한다", journey_stage="work")]
        _flows, screens = journey.user_journey(feats)
        work = next(s for s in screens if s["screen_id"] == "jr-work")
        self.assertEqual(work["components"],
                         list(journey._SCREEN_SHAPES["work"]["components"]))


class ThePilotSurvivesTheVisualAxisTest(DesignTestBase):
    """파일럿 입력이 **게이트까지** 살아서 간다.

    task #167 2차가 초록으로 통과했는데 파일럿은 DesignSpec 을 만들지도
    못했다 — 제품 부품이 화면에는 실리고 카탈로그에는 오르지 않아
    `[visual] 카탈로그에 없는 컴포넌트를 쓴다` 로 막혔다. 어떤 시험도
    파일럿을 visual 축까지 태우지 않아서 아무도 몰랐다.

    **조립을 시험 안에서 다시 구현하지 않는다.** 그러면 `draft()` 의 배선을
    지워도 시험이 통과한다 (자체 변이 실측). `draft()` 를 부른다.
    """

    PILOT = Path(__file__).resolve().parent.parent / "projects" / "focus-pilot"

    def setUp(self) -> None:
        super().setUp()
        loaded = product_inputs.load(self.PILOT / "inputs.json")
        self.features = [dict(item) for item in loaded.features]
        body = dict(
            PRODUCT_BODY,
            scope=[item["name"] for item in self.features],
            acceptance_criteria=[line for item in self.features
                                 for line in item["acceptance"]],
            features=[dict(item) for item in self.features],
            insights=insight_for(self.features),
        )
        self.company.transition(self.project_id, state.DISCOVERY)
        self.save(contracts.OPPORTUNITY_BRIEF)
        self.company.transition(self.project_id, state.VALIDATION)
        self.save(contracts.VALIDATION_REPORT)
        self.save(contracts.PRODUCT_SPEC, **body)
        self.company.transition(self.project_id, state.PRODUCT_READY)
        self.company.transition(self.project_id, state.DESIGNING)

    def test_the_pilot_passes_the_visual_axis(self):
        """**2차가 여기서 죽었어야 했다.**"""
        body = self.lead.draft(self.project_id)
        verdict = quality.visual_verdict(body)
        self.assertTrue(verdict.ok,
                        f"파일럿이 visual 축을 넘지 못한다: {list(verdict.reasons)}")

    def test_every_screen_component_is_in_the_catalogue(self):
        body = self.lead.draft(self.project_id)
        known = {c["component_id"] for c in body["components"]}
        used = {name for s in body["screen_specs"] for name in s["components"]}
        self.assertEqual(sorted(used - known), [],
                         "화면이 카탈로그에 없는 부품을 쓴다")

    def test_the_product_components_reach_the_catalogue(self):
        """제품이 말한 부품이 시스템에 오른다 — 화면에만 실리지 않는다."""
        body = self.lead.draft(self.project_id)
        known = {c["component_id"] for c in body["components"]}
        declared = {c["component_id"]
                    for c in journey.declared_components(self.features)}
        self.assertTrue(declared, "파일럿이 부품을 말하지 않는다")
        self.assertEqual(sorted(declared - known), [],
                         "제품이 말한 부품이 카탈로그에 없다")

    def test_no_two_catalogue_components_share_a_kind(self):
        """critic 이 보는 것 — 같은 종류가 둘이면 어느 것을 쓸지 알 수 없다."""
        body = self.lead.draft(self.project_id)
        kinds: dict[str, list[str]] = {}
        for component in body["components"]:
            kinds.setdefault(component["kind"], []).append(
                component["component_id"])
        clashing = {k: sorted(v) for k, v in kinds.items() if len(v) > 1}
        self.assertEqual(clashing, {}, f"같은 종류가 여럿이다: {clashing}")

    def test_a_component_without_a_kind_is_refused(self):
        """종류 없는 부품은 카탈로그에 오를 수 없다 — 조용히 버리지 않는다."""
        bad = feature("f-x", "무언가", "무언가를 한다", journey_stage="work")
        bad["ui_components"] = ["kind-없음"]
        with self.assertRaises(journey.JourneyError):
            journey.user_journey([bad])


class JourneyGateFitTest(unittest.TestCase):
    """여정 산출물이 Design Gate 의 판정 축을 실제로 넘는가.

    #75 가 이 산출물을 DesignLead 에 배선한다 — 게이트에서 죽는 산출물을
    넘겨주면 배선이 아니라 폭탄이다.
    """

    def setUp(self) -> None:
        self.features = _journey_features()
        self.flows, self.screens = journey.user_journey(self.features)
        self.spec = {
            "user_flows": self.flows,
            "screen_specs": self.screens,
            "responsive_rules": ["compact 에서 1열"],
            "accessibility_rules": ["명도 대비 4.5:1"],
        }
        self.product = {"features": self.features}

    def test_intent_axis_passes(self):
        verdict = quality.intent_verdict(self.spec, self.product)
        self.assertTrue(verdict.ok, verdict.report())

    def test_ux_axis_passes(self):
        verdict = quality.ux_verdict(self.spec, self.product)
        self.assertTrue(verdict.ok, verdict.report())

    def test_screens_fill_the_screen_contract(self):
        for screen in self.screens:
            self.assertEqual(
                [], contracts.design.SCREEN.problems(screen), screen)
            self.assertTrue(str(screen["layout"]).strip())
            self.assertTrue(str(screen["primary_action"]).strip())

    def test_flows_fill_the_flow_contract(self):
        for flow in self.flows:
            self.assertEqual([], contracts.design.FLOW.problems(flow), flow)

    def test_components_are_reused_across_screens(self):
        used = [set(screen["components"]) for screen in self.screens]
        reused = set.intersection(*used)
        self.assertTrue(reused, "여러 화면이 같은 컴포넌트를 써야 시스템이다")


class JourneyWiringTest(DesignTestBase):
    """#75 — draft() 와 fixture 가 여정 기반 화면 생성을 실제로 쓴다.

    supporting feature 1개를 포함한 10-feature ProductSpec 위에서 본다.
    화면 개수는 문서가 아니라 여기서 단언한다.
    """

    def setUp(self) -> None:
        super().setUp()
        self.features = _journey_features()
        # f-archive ("끝난 항목을 정리해 치운다" — work 단계) 를 supporting 으로.
        # work 단계는 f-edit / f-assign (user_facing) 이 이미 열므로 화면
        # 구성은 네 단계 그대로다.
        self.supporting_id = "f-archive"
        self.features = [
            dict(item, ui="supporting")
            if item["feature_id"] == self.supporting_id else item
            for item in self.features
        ]
        body = dict(
            PRODUCT_BODY,
            scope=[item["name"] for item in self.features],
            acceptance_criteria=[line for item in self.features
                                 for line in item["acceptance"]],
            features=[dict(item) for item in self.features],
            insights=insight_for(self.features),
        )
        self.company.transition(self.project_id, state.DISCOVERY)
        self.save(contracts.OPPORTUNITY_BRIEF)
        self.company.transition(self.project_id, state.VALIDATION)
        self.save(contracts.VALIDATION_REPORT)
        self.save(contracts.PRODUCT_SPEC, **body)
        self.company.transition(self.project_id, state.PRODUCT_READY)
        self.company.transition(self.project_id, state.DESIGNING)

    def product_spec(self) -> dict:
        return self.company.artifact(self.project_id, contracts.PRODUCT_SPEC)

    def test_draft_screens_come_from_the_journey(self):
        """화면 수는 feature 수의 배수가 아니라 실제로 쓰인 단계 수다."""
        body = self.lead.draft(self.project_id)
        screen_ids = [s["screen_id"] for s in body["screen_specs"]]
        self.assertEqual(
            ["jr-entry", "jr-intake", "jr-work", "jr-overview"], screen_ids)
        self.assertEqual(4, len(screen_ids), "10-feature 에 화면은 4개다")
        self.assertNotEqual(3 * len(self.features), len(screen_ids),
                            "기능당 3화면이면 여전히 곱셈이다")
        self.assertEqual(len(self.features), len(body["user_flows"]),
                         "흐름은 여전히 feature 마다 하나다")

    def test_the_three_screen_path_is_not_called_anymore(self):
        """criterion 1 — lead 도 fixture 도 skills.ux_flows 로 화면을 만들지
        않는다. 함수 자체는 지난 기록을 읽는 쪽이 남아 있어 지우지 않는다."""
        for path in (ROOT / "company" / "design" / "lead.py",
                     ROOT / "tests" / "company_fixtures.py"):
            called = {
                ast.unparse(node.func)
                for node in ast.walk(ast.parse(
                    path.read_text(encoding="utf-8")))
                if isinstance(node, ast.Call)
            }
            with self.subTest(path=path.name):
                self.assertFalse(
                    {"skills.ux_flows", "skills._screens_for",
                     "design_skills.ux_flows"} & called)

    def test_the_fixture_shares_the_generation_path(self):
        """criterion 2 — fixture 와 실물이 같은 화면·흐름을 낸다."""
        fixture = design_body(self.features)
        draft = self.lead.draft(self.project_id)
        self.assertEqual(fixture["screen_specs"], draft["screen_specs"])
        self.assertEqual(fixture["user_flows"], draft["user_flows"])
        self.assertEqual(fixture["interactions"], draft["interactions"])
        self.assertEqual(fixture["components"], draft["components"])

    def test_ten_features_with_a_supporting_one_pass_gate_and_review(self):
        """criterion 3 — 게이트 세 축과 리뷰 다섯 관점을 다 넘는다."""
        body = self.lead.draft(self.project_id)
        self.assertEqual([], quality.problems(body, self.product_spec()))
        result = review.review(body, self.product_spec())
        self.assertTrue(result.ok, result.report())

    def test_the_supporting_feature_is_not_dropped(self):
        """criterion 4 — 전용 화면이 없어도 사슬은 공유 화면으로 이어진다."""
        self.lead.design(self.project_id)
        self.assertEqual([], self.lead.dropped_features(self.project_id))
        links = self.lead.trace(self.project_id)[self.supporting_id]
        self.assertTrue(links["flows"] and links["screens"]
                        and links["components"] and links["interactions"])

    def test_an_unverified_supporting_acceptance_blocks_the_gate(self):
        """실패 케이스 — supporting 의 완료 조건을 어느 화면도 확인하지
        않으면 intent 축이 막는다. 전용 화면이 없다고 확인이 사라지면
        그 기능은 조용히 증발한 것이다."""
        body = self.lead.draft(self.project_id)
        dropped = {
            line
            for item in self.features
            if item["feature_id"] == self.supporting_id
            for line in item["acceptance"]
        }
        for screen in body["screen_specs"]:
            screen["verifies"] = [line for line in screen["verifies"]
                                  if line not in dropped]
        found = quality.problems(body, self.product_spec())
        self.assertTrue(any(
            self.supporting_id in reason and "완료 조건" in reason
            for reason in found), found)

    def test_layout_variety_beyond_the_journey_stages_is_still_caught(self):
        """리뷰 한도를 단계 수(4)로 옮겼다 — 그 밖은 여전히 잡는지 변이로
        확인한다. 잡지 못하면 한도 완화가 아니라 검사 삭제다."""
        body = self.lead.draft(self.project_id)
        mutated = [dict(screen, layout=f"layout-{i}")
                   for i, screen in enumerate(body["screen_specs"])]
        mutated.append(dict(mutated[0], screen_id="jr-extra",
                            purpose="다섯째 즉흥 화면", layout="layout-4"))
        body["screen_specs"] = mutated
        findings = review.review(body, self.product_spec()).by_perspective(
            review.CONSISTENCY)
        self.assertTrue(any("여러 갈래" in f.detail for f in findings),
                        findings)


class FeatureUiContractTest(unittest.TestCase):
    """criterion 4 — ui 는 선택 필드이고 의미적 의도까지만 말한다."""

    def test_old_records_without_ui_still_pass(self):
        record = feature("f-a", "a", "a 를 한다")
        self.assertNotIn("ui", record)
        self.assertEqual([], contracts.FEATURE.problems(record))

    def test_both_ui_intents_pass(self):
        for intent in ("user_facing", "supporting"):
            record = dict(feature("f-a", "a", "a 를 한다"), ui=intent)
            self.assertEqual([], contracts.FEATURE.problems(record))

    def test_a_surface_name_is_not_a_ui_intent(self):
        # Product 는 Page/Dialog 같은 surface 를 정하지 않는다.
        record = dict(feature("f-a", "a", "a 를 한다"), ui="screen")
        problems = contracts.FEATURE.problems(record)
        self.assertTrue(problems)
        self.assertIn("허용되지 않는다", problems[0])

    def test_the_product_schema_version_did_not_move(self):
        self.assertEqual(3, product_contract.SPEC.schema_version)

    def test_a_product_spec_with_ui_marked_features_passes(self):
        marked = [dict(item, ui="supporting" if item["feature_id"] == "f-notify"
                       else "user_facing")
                  for item in FEATURE_RECORDS]
        payload = sample(contracts.PRODUCT_SPEC, 7, features=marked,
                         insights=insight_for(marked))
        self.assertEqual([], contracts.problems(payload))


class _RecordingRunner:
    """C2 의 Runner 계약만 만족하는 통제된 구현."""

    def __init__(self) -> None:
        self.submitted: list[adapter.EngineeringRequest] = []

    def submit(self, request: adapter.EngineeringRequest) -> str:
        self.submitted.append(request)
        return f"{adapter.RUN_ID_PREFIX}{len(self.submitted)}"

    def collect(self, engineering_run_id: str) -> adapter.RunOutcome:
        tasks = len(self.submitted[-1].tasks)
        return adapter.RunOutcome(
            engineering_run_id=engineering_run_id,
            completed=True,
            tasks_total=tasks,
            tasks_completed=tasks,
            tests_passed=True,
            fingerprint="fp-design-handoff",
        )


if __name__ == "__main__":
    unittest.main()
