"""Stage C6.6 — Design Reference & Quality Integration.

    Design Lead -> Reference Router -> ReferenceDigest -> Design Harness
                -> DesignSpec -> Engineering Adapter

여기서 거듭 확인하는 것 셋:

    **필요한 곳만 연다.** 대시보드를 만들면서 랜딩 페이지를 참고하면
    화면마다 언어가 달라진다.

    **원문은 넘기지 않는다.** 눈앞에 화면이 있으면 원칙이 아니라 모양을
    따라 그리게 된다.

    **디자인 시스템이 먼저다.** 레퍼런스도 shadcn 도 그 위에 얹힌다.

외부 참고처(Mobbin / Landbook)는 이 환경에 연결이 없다. 연결된 척하지 않고
`FixtureReferenceProvider` 로 파이프라인만 검증한다.
"""

from __future__ import annotations

import unittest

from company import contracts, db, state
from company.adapters import engineering as adapter
from company.design import (DesignLead, implementation, router, rules, sources)
from company.design import review as design_review
from company.orchestrator import Orchestrator
from tests.support import TempRepo
from tests.test_company_contracts import sample

FEATURES = ["대시보드에서 지표 보기", "알림 설정하기"]

PRODUCT_BODY = dict(
    problem="지표를 보려면 매번 여러 곳을 열어야 한다",
    scope=list(FEATURES),
    acceptance_criteria=["대시보드에서 지표를 본다", "알림을 설정한다"],
    non_goals=["결제"],
    target_user="운영 담당자",
    value_proposition="한 곳에서 본다",
)


def raw(reference_id: str, source: str, **overrides) -> sources.RawReference:
    """원문이 긴 레퍼런스 하나. `body` 는 다음 단계로 넘어가면 안 된다."""
    base = dict(
        reference_id=reference_id,
        source=source,
        title="단계별 온보딩",
        body="원문 전문 " * 200 + "RAW_BODY_MARKER",
        url=f"https://example.invalid/{reference_id}",
        observed_pattern="한 번에 하나씩 묻는 온보딩",
        principles={"density": "comfortable"},
        adopt=("한 단계씩 질문한다", "진행 상태를 보여준다"),
        avoid=("브랜드", "색상 체계", "정확한 레이아웃", "카피"),
        risks=("단계가 늘면 이탈이 는다",),
    )
    base.update(overrides)
    return sources.RawReference(**base)


def fixture_provider(name: str, count: int = 3) -> sources.FixtureReferenceProvider:
    return sources.FixtureReferenceProvider(
        name=name,
        catalog=tuple(raw(f"{name}-{i}", name) for i in range(1, count + 1)),
    )


def connected(count: int = 3) -> dict:
    return sources.provider_map(*(
        fixture_provider(name, count) for name in sources.EXTERNAL_SOURCES))


# ==================================================== Reference Router

class RouterTest(unittest.TestCase):
    def test_product_ui_opens_saasui(self):
        plan = router.plan(router.PRODUCT_UI)
        self.assertEqual(plan.external, (sources.SAASUI,))
        self.assertIn(sources.LOCAL_RULES, plan.internal)

    def test_landing_page_opens_lapa_ninja(self):
        plan = router.plan(router.LANDING_PAGE)
        self.assertEqual(plan.external, (sources.LAPA_NINJA,))

    def test_marketing_page_opens_landbook(self):
        self.assertEqual(
            router.plan(router.MARKETING_PAGE).external, (sources.LAPA_NINJA,))

    def test_design_system_opens_no_visual_reference(self):
        """시스템을 정하는 일은 남의 사례를 보는 일이 아니다."""
        plan = router.plan(router.DESIGN_SYSTEM)
        self.assertEqual(plan.external, ())
        self.assertIn(sources.COMPANY_SYSTEM, plan.internal)
        self.assertIn(sources.SHADCN, plan.internal)

    def test_creative_landing_may_add_codrops_on_purpose(self):
        plan = router.plan(router.CREATIVE_LANDING,
                           extra_sources=(sources.CODROPS,))
        self.assertEqual(set(plan.external),
                         {sources.LAPA_NINJA, sources.CODROPS})

    def test_product_ui_may_not_add_a_landing_source(self):
        """제품 화면에 랜딩 참고를 섞지 않는다."""
        with self.assertRaises(router.RoutingError):
            router.plan(router.PRODUCT_UI, extra_sources=(sources.LAPA_NINJA,))

    def test_an_unknown_task_type_is_refused(self):
        with self.assertRaises(router.RoutingError):
            router.plan("WHATEVER")

    def test_figma_is_not_a_reference_source(self):
        """Figma 는 작업 공간이자 핸드오프 경로다. 참고처가 아니다."""
        self.assertNotIn(sources.FIGMA, sources.ALL_SOURCES)
        for external, _ in router.ROUTES.values():
            self.assertNotIn("figma", external)

    def test_shadcn_is_internal_not_a_visual_reference(self):
        self.assertIn(sources.SHADCN, sources.INTERNAL_SOURCES)
        self.assertNotIn(sources.SHADCN, sources.EXTERNAL_SOURCES)


class BudgetTest(unittest.TestCase):
    def test_the_limits_are_what_they_say(self):
        self.assertEqual(router.MAX_REFERENCE_SOURCES_PER_TASK, 2)
        self.assertEqual(router.MAX_REFERENCES_PER_TASK, 3)

    def test_more_than_two_sources_is_blocked(self):
        original = router.ROUTES[router.CREATIVE_LANDING]
        original_optional = router.OPTIONAL[router.CREATIVE_LANDING]
        router.ROUTES[router.CREATIVE_LANDING] = (
            (sources.LAPA_NINJA, sources.CODROPS), original[1])
        router.OPTIONAL[router.CREATIVE_LANDING] = (
            sources.CODROPS, sources.UIGUANA)
        try:
            with self.assertRaises(router.RoutingError) as ctx:
                router.plan(router.CREATIVE_LANDING,
                            extra_sources=(sources.UIGUANA,))
            self.assertIn("2곳까지만", str(ctx.exception))
        finally:
            router.ROUTES[router.CREATIVE_LANDING] = original
            router.OPTIONAL[router.CREATIVE_LANDING] = original_optional

    def test_never_more_than_three_references(self):
        """한 작업에서 20개를 긁어 오는 일을 막는다."""
        routing = router.route(
            router.CREATIVE_LANDING, "질의", connected(count=10),
            extra_sources=(sources.CODROPS,))
        self.assertLessEqual(
            len(routing.digests), router.MAX_REFERENCES_PER_TASK)

    def test_the_budget_is_shared_across_sources(self):
        routing = router.route(
            router.CREATIVE_LANDING, "질의", connected(count=3),
            extra_sources=(sources.CODROPS,))
        self.assertEqual(len(routing.digests), router.MAX_REFERENCES_PER_TASK)

    def test_asking_for_more_than_the_cap_is_clamped(self):
        routing = router.route(
            router.PRODUCT_UI, "질의", connected(count=10), limit=99)
        self.assertLessEqual(
            len(routing.digests), router.MAX_REFERENCES_PER_TASK)

    def test_a_shortfall_is_proposed_not_auto_expanded(self):
        routing = router.route(router.PRODUCT_UI, "질의", connected(count=1))
        self.assertEqual(len(routing.digests), 1)
        self.assertTrue(any("자동 확장하지 않는다" in note
                            for note in routing.notes))


# ==================================================== ReferenceDigest

class DigestTest(unittest.TestCase):
    def digest(self) -> dict:
        return router.compress(raw("m-1", sources.SAASUI), router.PRODUCT_UI)

    def test_a_reference_becomes_a_digest(self):
        entry = self.digest()
        for name in ("reference_id", "source", "task_type", "reference_type",
                     "observed_pattern", "why_relevant", "adopt_principles",
                     "avoid_copying", "risks", "related_screen_or_flow"):
            with self.subTest(field=name):
                self.assertIn(name, entry)

    def test_the_digest_keeps_the_contract(self):
        payload = contracts.new(
            contracts.DESIGN_SPEC, 1, flows=[], screens=[], constraints=[],
            reference_digests=[self.digest()])
        self.assertEqual(
            [p for p in contracts.problems(payload) if "reference" in p], [])

    def test_adopt_and_avoid_are_separate(self):
        entry = self.digest()
        self.assertTrue(entry["adopt_principles"])
        self.assertTrue(entry["avoid_copying"])
        self.assertNotEqual(entry["adopt_principles"], entry["avoid_copying"])

    def test_a_reference_without_avoid_gets_the_default(self):
        """무엇을 베끼지 않을지 없으면 '다 가져와도 된다' 는 말과 같다."""
        entry = router.compress(
            raw("m-9", sources.SAASUI, avoid=()), router.PRODUCT_UI)
        self.assertEqual(
            tuple(entry["avoid_copying"]), router.DEFAULT_AVOID)

    def test_provenance_survives(self):
        entry = self.digest()
        self.assertEqual(entry["source"], sources.SAASUI)
        self.assertTrue(entry["url"])

    def test_the_raw_body_does_not(self):
        """원문이 Context 를 타고 흐르면 비용이 늘고 화면을 따라 그리게 된다."""
        self.assertNotIn("RAW_BODY_MARKER", repr(self.digest()))


class ContextBudgetTest(unittest.TestCase):
    def test_the_router_result_carries_no_raw_body(self):
        routing = router.route(router.PRODUCT_UI, "질의", connected())
        self.assertNotIn("RAW_BODY_MARKER", repr(routing))
        self.assertTrue(routing.digests)

    def test_provenance_is_still_readable(self):
        routing = router.route(router.PRODUCT_UI, "질의", connected())
        self.assertTrue(routing.provenance)
        self.assertTrue(all(sources.SAASUI in p for p in routing.provenance))


# ============================================ 연결되지 않은 외부 참고처

class UnconnectedSourceTest(unittest.TestCase):
    def test_this_environment_has_no_external_provider(self):
        """연결되지 않은 것을 연결됐다고 하지 않는다."""
        for name, provider in sources.unconnected().items():
            with self.subTest(source=name):
                self.assertFalse(provider.available())
                self.assertEqual(provider.state(), sources.UNAVAILABLE)

    def test_an_unconnected_source_is_reported_not_swallowed(self):
        routing = router.route(
            router.PRODUCT_UI, "질의", sources.unconnected())
        self.assertEqual(routing.digests, [])
        self.assertTrue(any(sources.SAASUI in why for why in routing.skipped))
        self.assertEqual(routing.states[sources.SAASUI], sources.UNAVAILABLE)

    def test_a_missing_provider_is_reported(self):
        routing = router.route(router.PRODUCT_UI, "질의", {})
        self.assertTrue(any("Provider 가 없다" in why for why in routing.skipped))

    def test_design_still_works_without_any_reference(self):
        """참고처가 없다고 디자인이 멈추지는 않는다."""
        routing = router.route(router.PRODUCT_UI, "질의", sources.unconnected())
        self.assertEqual(routing.digests, [])


# ==================================================== Local Design Rules

class LocalRulesTest(unittest.TestCase):
    def test_accessibility_covers_the_required_perspectives(self):
        for topic in ("키보드", "포커스", "대비", "터치 영역",
                      "폼 레이블", "오류 안내", "보조 기술"):
            with self.subTest(topic=topic):
                self.assertIn(topic, rules.ACCESSIBILITY_TOPICS)

    def test_generated_rules_name_their_perspective(self):
        self.assertEqual(rules.missing_topics(rules.accessibility_rules()), [])

    def test_a_thin_rule_set_reports_what_is_missing(self):
        missing = rules.missing_topics(["대비: 4.5:1 이상"])
        self.assertIn("키보드", missing)
        self.assertNotIn("대비", missing)

    def test_the_rules_stay_short(self):
        """길어지면 아무도 읽지 않고, 읽지 않는 규칙은 규칙이 아니다."""
        for rule in rules.accessibility_rules():
            with self.subTest(rule=rule[:20]):
                self.assertLess(len(rule), 120)


# ============================================== shadcn 구현 매핑

class ImplementationMappingTest(unittest.TestCase):
    def components(self) -> list[dict]:
        return [
            {"component_id": "button-primary", "kind": "button",
             "tokens": ["accent", "body"]},
            {"component_id": "modal-confirm", "kind": "modal",
             "tokens": ["surface", "title"]},
            {"component_id": "odd-thing", "kind": "unknown-kind",
             "tokens": ["surface"]},
        ]

    def test_a_design_component_gets_an_implementation_candidate(self):
        mapped = implementation.apply(self.components())
        by_id = {c["component_id"]: c for c in mapped}
        self.assertEqual(by_id["button-primary"]["primitive"], "shadcn/ui Button")
        self.assertEqual(by_id["modal-confirm"]["primitive"], "shadcn/ui Dialog")

    def test_an_unknown_kind_gets_no_invented_candidate(self):
        """비슷해 보이는 것을 억지로 붙이면 엔지니어링이 정답으로 읽는다."""
        mapped = implementation.apply(self.components())
        by_id = {c["component_id"]: c for c in mapped}
        self.assertEqual(by_id["odd-thing"]["primitive"],
                         implementation.NO_DIRECT_PRIMITIVE)

    def test_the_mapping_never_touches_tokens(self):
        """디자인 시스템이 먼저다. shadcn 은 구현 바닥일 뿐이다."""
        before = self.components()
        after = implementation.apply(before)
        for original, mapped in zip(before, after):
            with self.subTest(component=original["component_id"]):
                self.assertEqual(mapped["tokens"], original["tokens"])

    def test_it_reports_when_the_system_would_be_overwritten(self):
        found = implementation.overrides_design_system(
            [{"component_id": "x", "kind": "button", "tokens": ["#ff00aa"]}],
            {"accent", "body"})
        self.assertTrue(found)

    def test_handoff_lines_carry_intent_candidate_and_tokens(self):
        lines = implementation.handoff_lines(
            implementation.apply(self.components()))
        joined = " ".join(lines)
        self.assertIn("shadcn/ui Dialog", joined)
        self.assertIn("accent", joined)


# ==================================================== 통합

class DesignPipelineBase(unittest.TestCase):
    """작은 합성 ProductSpec 하나로 DESIGNING 까지 간다.

    테스트는 담지 않는다 - 담으면 상속받는 쪽에서 부모 테스트가 다른
    setUp 으로 다시 돌아 엉뚱한 곳에서 깨진다.
    """

    def setUp(self) -> None:
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        self.conn = db.connect(self.repo.root)
        self.addCleanup(self.conn.close)
        self.company = Orchestrator(self.conn)
        self.project_id = self.company.create_project("SaaS 대시보드")
        self.lead = DesignLead(self.company)
        self.at_designing()

    def save(self, artifact_type: str, **overrides) -> dict:
        payload = sample(artifact_type, self.project_id, **overrides)
        body = {k: v for k, v in payload.items()
                if k not in ("artifact_id", "project_id", "schema_version",
                             "artifact_type", "created_at")}
        return self.company.save_artifact(self.project_id, artifact_type, **body)

    def at_designing(self) -> None:
        self.company.transition(self.project_id, state.DISCOVERY)
        self.save(contracts.OPPORTUNITY_BRIEF)
        self.company.transition(self.project_id, state.VALIDATION)
        self.save(contracts.VALIDATION_REPORT)
        self.save(contracts.PRODUCT_SPEC, **PRODUCT_BODY)
        self.company.transition(self.project_id, state.PRODUCT_READY)
        self.company.transition(self.project_id, state.DESIGNING)

class DesignPipelineTest(DesignPipelineBase):
    """레퍼런스가 디자인까지 흐르는지."""

    def test_a_product_ui_task_routes_to_mobbin_and_passes_the_gate(self):
        spec = self.lead.design(
            self.project_id, task_type=router.PRODUCT_UI,
            providers=connected())
        self.assertEqual(self.lead.last_routing.external, (sources.SAASUI,))
        self.assertEqual(len(spec["reference_digests"]),
                         router.MAX_REFERENCES_PER_TASK)
        self.company.transition(self.project_id, state.DESIGN_READY)
        self.assertEqual(
            self.company.state_of(self.project_id), state.DESIGN_READY)

    def test_a_landing_task_routes_to_landbook(self):
        self.lead.draft(self.project_id, task_type=router.LANDING_PAGE,
                        providers=connected())
        self.assertEqual(self.lead.last_routing.external, (sources.LAPA_NINJA,))

    def test_the_design_spec_keeps_no_raw_reference(self):
        spec = self.lead.design(
            self.project_id, task_type=router.PRODUCT_UI, providers=connected())
        self.assertNotIn("RAW_BODY_MARKER", repr(spec))
        self.assertTrue(spec["reference_digests"])

    def test_the_existing_design_system_wins_over_a_reference(self):
        """외부 참고 때문에 우리 시각 언어가 화면마다 바뀌면 안 된다."""
        loud = sources.provider_map(sources.FixtureReferenceProvider(
            name=sources.SAASUI,
            catalog=(raw("m-1", sources.SAASUI,
                         principles={"density": "compact"}),)))
        with_reference = self.lead.draft(
            self.project_id, reference_hints=["읽기 좋은 매거진처럼"],
            providers=loud)
        # hint 가 정한 spacious 가 레퍼런스의 compact 로 덮이지 않는다.
        self.assertEqual(
            with_reference["visual_direction"]["spacing_density"], "spacious")

    def test_conflicting_references_fail_the_review(self):
        conflicting = sources.provider_map(sources.FixtureReferenceProvider(
            name=sources.SAASUI,
            catalog=(raw("m-1", sources.SAASUI, principles={"density": "compact"}),
                     raw("m-2", sources.SAASUI, principles={"density": "spacious"}))))
        body = self.lead.draft(self.project_id, providers=conflicting)
        result = design_review.review(
            body, self.company.artifact(self.project_id, contracts.PRODUCT_SPEC))
        findings = result.by_perspective(design_review.REFERENCE)
        self.assertTrue(findings)
        self.assertTrue(any("density" in f.detail for f in findings))

    def test_a_reference_that_copies_everything_fails_the_review(self):
        copying = sources.provider_map(sources.FixtureReferenceProvider(
            name=sources.SAASUI,
            catalog=(raw("m-1", sources.SAASUI, adopt=(), avoid=("",)),)))
        body = self.lead.draft(self.project_id, providers=copying)
        body["reference_digests"][0]["avoid_copying"] = []
        body["reference_digests"][0]["adopt_principles"] = []
        result = design_review.review(
            body, self.company.artifact(self.project_id, contracts.PRODUCT_SPEC))
        findings = result.by_perspective(design_review.REFERENCE)
        self.assertTrue(any("베끼지 않을지" in f.detail for f in findings))

    def test_a_reference_pointing_nowhere_fails_the_review(self):
        body = self.lead.draft(self.project_id, providers=connected())
        body["reference_digests"][0]["related_screen_or_flow"] = "없는-화면"
        result = design_review.review(
            body, self.company.artifact(self.project_id, contracts.PRODUCT_SPEC))
        self.assertTrue(any(
            "없는 화면" in f.detail
            for f in result.by_perspective(design_review.REFERENCE)))

    def test_no_reference_means_no_reference_findings(self):
        body = self.lead.draft(self.project_id, providers=sources.unconnected())
        result = design_review.review(
            body, self.company.artifact(self.project_id, contracts.PRODUCT_SPEC))
        self.assertEqual(result.by_perspective(design_review.REFERENCE), [])


class HandoffTest(DesignPipelineBase):
    """DesignSpec 이 엔지니어링에서 그대로 쓰이는지."""

    def setUp(self) -> None:
        super().setUp()
        self.lead.design(self.project_id, providers=connected())
        self.company.transition(self.project_id, state.DESIGN_READY)
        self.company.transition(self.project_id, state.BUILDING)

    def test_the_design_spec_carries_implementation_candidates(self):
        spec = self.company.artifact(self.project_id, contracts.DESIGN_SPEC)
        mapped = [c for c in spec["components"] if c.get("primitive")]
        self.assertTrue(mapped)

    def test_the_lead_can_hand_off_readable_lines(self):
        lines = self.lead.handoff(self.project_id)
        self.assertTrue(lines)
        self.assertTrue(any("shadcn/ui" in line for line in lines))

    def test_engineering_receives_the_implementation_hints(self):
        """엔지니어링이 컴포넌트를 처음부터 고르게 두지 않는다."""
        engineering = adapter.EngineeringAdapter(self.company, _NullRunner())
        request = engineering.build_request(self.project_id)
        criteria = " ".join(
            c for entry in request.tasks for c in entry["acceptance_criteria"])
        self.assertIn("구현 참고", criteria)
        self.assertIn("shadcn/ui", criteria)

    def test_shadcn_does_not_overwrite_the_design_system(self):
        spec = self.company.artifact(self.project_id, contracts.DESIGN_SPEC)
        token_names = {
            name for group in contracts.design.TOKEN_GROUPS
            for name in spec["design_tokens"][group]
        }
        self.assertEqual(
            implementation.overrides_design_system(spec["components"], token_names),
            [])

    def test_design_constraints_still_reach_engineering(self):
        engineering = adapter.EngineeringAdapter(self.company, _NullRunner())
        request = engineering.build_request(self.project_id)
        criteria = " ".join(
            c for entry in request.tasks for c in entry["acceptance_criteria"])
        self.assertIn("디자인 제약", criteria)


class _NullRunner:
    def submit(self, request) -> str:
        return f"{adapter.RUN_ID_PREFIX}1"

    def collect(self, engineering_run_id: str):
        raise AssertionError("이 테스트는 실행하지 않는다")


if __name__ == "__main__":
    unittest.main()
