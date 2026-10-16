"""Stage C6.7 — Free Design Stack 연결.

새 Architecture 를 만들지 않는다. C6.6 의 `ReferenceRouter` /
`ReferenceDigest` / `DesignSpec` / Design Gate / Engineering Adapter 를 그대로
쓰고, **무료 도구를 실제로 물린다.**

## 여기 있는 레퍼런스는 실제로 가져온 것이다

아래 `REAL_*` 는 2026-08 에 공개 페이지에서 실제로 읽은 내용이다. 지어낸
예시가 아니다. 공식 API 가 없는 갤러리라 `ManualReferenceProvider` 로 넣는다 -
스크래퍼를 만들지 않고, 찾는 일과 쓰는 일을 나눈다.

## 외부는 Enhancement 이지 의존이 아니다

마지막 절이 그것을 확인한다: 외부가 **전부** 막혀도 Local Rules + Company
Design System 만으로 DesignSpec 이 나오고 엔지니어링까지 간다.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from company import contracts, db, state
from company.adapters import engineering as adapter
from company.design import (DesignLead, implementation, mcp, motion, router,
                            rules, sources)
from company.orchestrator import Orchestrator
from tests.support import TempRepo
from tests.test_company_contracts import sample

ROOT = Path(__file__).resolve().parents[1]

# ------------------------------------------- 실제로 가져온 레퍼런스

#: SaaSUI 공개 페이지에서 읽은 것 (2026-08).
REAL_SAASUI = sources.RawReference(
    reference_id="saasui-nav-2026",
    source=sources.SAASUI,
    title="SaaS 내비게이션 패턴",
    body="(원문은 압축 후 버린다)",
    url="https://www.saasui.design/blog/saas-navigation-ux-patterns",
    observed_pattern=(
        "접히는 사이드바로 주 내비게이션을 두고, 상단바에는 검색·계정·알림 같은 "
        "전역 맥락만 둔다"),
    principles={"density": "comfortable", "hierarchy": "strong"},
    adopt=(
        "주 내비게이션과 전역 맥락을 다른 자리에 둔다",
        "섹션이 깊어지면 사이드바에 하위 내비게이션을 붙인다",
    ),
    avoid=("브랜드", "색상 체계", "정확한 레이아웃", "카피"),
    risks=("사이드바가 좁은 화면에서 본문을 밀어낸다",),
)

REAL_SAASUI_EMPTY = sources.RawReference(
    reference_id="saasui-empty-2026",
    source=sources.SAASUI,
    title="빈 상태 패턴",
    body="(원문은 압축 후 버린다)",
    url="https://www.saasui.design/",
    observed_pattern=(
        "빈 대시보드는 막다른 길이 아니라 안내하는 자리다. 무엇이 들어가는지, "
        "왜 중요한지, 그리고 채울 행동 하나를 준다"),
    principles={"hierarchy": "strong"},
    adopt=("빈 상태에서 다음 행동 하나를 분명히 준다",),
    avoid=("일러스트 스타일", "카피"),
)

#: Lapa Ninja 공개 페이지에서 읽은 것 (2026-08).
REAL_LAPA = sources.RawReference(
    reference_id="lapa-hero-2026",
    source=sources.LAPA_NINJA,
    title="SaaS 랜딩 히어로 구성",
    body="(원문은 압축 후 버린다)",
    url="https://www.lapa.ninja/category/saas/",
    reference_type="landing",
    observed_pattern=(
        "첫 화면에서 헤드라인·서브헤드라인·주 CTA 로 가치를 즉시 전하고, "
        "아래로 내려가며 점진적으로 정보를 드러낸다"),
    principles={"density": "spacious", "hierarchy": "strong"},
    adopt=(
        "첫 화면에서 가치를 한 문장으로 말한다",
        "정보를 한 번에 쏟지 않고 단계적으로 드러낸다",
    ),
    avoid=("브랜드", "색상 체계", "정확한 레이아웃", "카피"),
)

#: Codrops 공개 튜토리얼에서 읽은 것 (2026-08).
REAL_CODROPS_MOTION = sources.RawReference(
    reference_id="codrops-stagger-2026",
    source=sources.CODROPS,
    title="Stagger reveal",
    body="(원문은 압축 후 버린다)",
    url="https://tympanus.net/codrops/2020/06/17/making-stagger-reveal-animations-for-text/",
    reference_type="motion",
    observed_pattern="목록 항목을 짧은 간격으로 순차 등장시킨다 (약 0.02~0.3s 간격)",
    motion_intent=motion.HIERARCHY,
    motion_pattern="staggered_reveal",
    principles={"motion": "functional"},
    adopt=("순차 등장으로 읽는 순서를 만든다",),
    avoid=("정확한 타이밍 수치", "데모의 그래픽"),
    risks=("항목이 많으면 마지막까지 기다리게 된다",),
)

FEATURES = ["대시보드에서 할 일 보기", "할 일 추가하기"]

PRODUCT_BODY = dict(
    problem="할 일이 여러 곳에 흩어져 있다",
    scope=list(FEATURES),
    acceptance_criteria=["대시보드에서 할 일을 본다", "할 일을 추가한다"],
    non_goals=["팀 협업"],
    target_user="혼자 일하는 사람",
    value_proposition="한 화면에서 오늘 할 일을 본다",
)


def provider_with(*records) -> dict:
    """실제로 가져온 것을 넣은 수동 Provider 묶음."""
    providers = sources.manual()
    for record in records:
        providers[record.source].add(record)
    return providers


# ==================================================== Router

class FreeStackRouterTest(unittest.TestCase):
    def test_mobile_product_ui_opens_uiguana(self):
        self.assertEqual(
            router.plan(router.PRODUCT_UI_MOBILE).external, (sources.UIGUANA,))

    def test_web_product_ui_opens_saasui(self):
        self.assertEqual(
            router.plan(router.PRODUCT_UI).external, (sources.SAASUI,))

    def test_landing_and_marketing_open_lapa_ninja(self):
        for task_type in (router.LANDING_PAGE, router.MARKETING_PAGE,
                          router.CREATIVE_LANDING):
            with self.subTest(task_type=task_type):
                self.assertEqual(
                    router.plan(task_type).external, (sources.LAPA_NINJA,))

    def test_motion_opens_codrops_with_animejs_inside(self):
        plan = router.plan(router.MOTION)
        self.assertEqual(plan.external, (sources.CODROPS,))
        self.assertIn(sources.ANIMEJS, plan.internal)

    def test_design_system_opens_nothing_external(self):
        plan = router.plan(router.DESIGN_SYSTEM)
        self.assertEqual(plan.external, ())
        self.assertIn(sources.SHADCN, plan.internal)

    def test_product_ui_never_reaches_a_landing_source(self):
        """랜딩의 언어와 제품의 언어는 다르다."""
        for task_type in (router.PRODUCT_UI, router.PRODUCT_UI_MOBILE):
            for name in (sources.LAPA_NINJA, sources.CODROPS):
                with self.subTest(task_type=task_type, source=name):
                    self.assertNotIn(name, router.ROUTES[task_type][0])
                    with self.assertRaises(router.RoutingError):
                        router.plan(task_type, extra_sources=(name,))

    def test_design_system_never_reaches_an_external_source(self):
        with self.assertRaises(router.RoutingError):
            router.plan(router.DESIGN_SYSTEM, extra_sources=(sources.SAASUI,))

    def test_only_the_routed_source_is_asked(self):
        """모든 Source 를 동시에 부르지 않는다."""
        providers = provider_with(REAL_SAASUI, REAL_LAPA, REAL_CODROPS_MOTION)
        routing = router.route(router.PRODUCT_UI, "대시보드", providers)
        self.assertEqual(set(routing.states), {sources.SAASUI})


class MotionBudgetTest(unittest.TestCase):
    def test_motion_has_its_own_smaller_budget(self):
        self.assertEqual(router.MAX_MOTION_REFERENCES_PER_TASK, 2)
        self.assertEqual(router.budget_for(router.MOTION), 2)
        self.assertEqual(router.budget_for(router.PRODUCT_UI), 3)

    def test_motion_references_are_capped_at_two(self):
        many = sources.manual()
        for index in range(5):
            many[sources.CODROPS].add(sources.RawReference(
                reference_id=f"c-{index}", source=sources.CODROPS,
                title="t", body="b", motion_pattern="fade_in",
                motion_intent=motion.FEEDBACK))
        routing = router.route(router.MOTION, "전환", many)
        self.assertEqual(len(routing.digests),
                         router.MAX_MOTION_REFERENCES_PER_TASK)


# ==================================================== Motion

class MotionPolicyTest(unittest.TestCase):
    def test_motion_needs_one_of_four_purposes(self):
        self.assertEqual(
            set(motion.PURPOSES),
            {"comprehension", "feedback", "hierarchy", "continuity"})

    def test_no_purpose_means_no_motion_reference(self):
        """목적이 없으면 그 움직임은 장식이다."""
        for purpose in (None, "", "예뻐서", "wow"):
            with self.subTest(purpose=purpose):
                self.assertEqual(
                    motion.decide(purpose), motion.NO_MOTION_REFERENCE)

    def test_a_real_purpose_is_kept(self):
        self.assertEqual(motion.decide(motion.FEEDBACK), motion.FEEDBACK)

    def test_a_motion_spec_carries_intent_pattern_and_hint(self):
        spec = motion.spec(motion.HIERARCHY, "staggered_reveal")
        self.assertEqual(spec["motion_intent"], motion.HIERARCHY)
        self.assertEqual(spec["motion_pattern"], "staggered_reveal")
        self.assertIn("anime", spec["implementation_hint"])

    def test_an_unjustified_spec_is_refused(self):
        with self.assertRaises(motion.MotionError):
            motion.spec("예뻐서", "fade_in")

    def test_every_motion_spec_carries_a_reduced_motion_fallback(self):
        spec = motion.spec(motion.CONTINUITY, "shared_element")
        self.assertTrue(any("reduced-motion" in rule
                            for rule in spec["guardrails"]))

    def test_an_unknown_pattern_gets_no_invented_hint(self):
        self.assertEqual(motion.hint_for("무슨패턴"), "")
        self.assertEqual(motion.spec(motion.FEEDBACK, "무슨패턴")["implementation_hint"], "")

    def test_a_spec_without_guardrails_is_reported(self):
        found = motion.problems([{"motion_intent": motion.FEEDBACK}])
        self.assertTrue(any("동작 축소" in reason for reason in found))

    def test_animejs_is_an_implementation_candidate_not_the_contract(self):
        """Anime.js 코드가 Design Contract 의 정본이 되면 안 된다."""
        spec = motion.spec(motion.FEEDBACK, "fade_in")
        # 힌트를 지워도 의도와 패턴은 남는다.
        spec["implementation_hint"] = ""
        self.assertEqual(motion.problems([spec]), [])

    def test_a_real_codrops_reference_becomes_a_motion_digest(self):
        routing = router.route(
            router.MOTION, "목록 등장", provider_with(REAL_CODROPS_MOTION))
        self.assertEqual(len(routing.digests), 1)
        entry = routing.digests[0]
        self.assertEqual(entry["motion_intent"], motion.HIERARCHY)
        self.assertEqual(entry["motion_pattern"], "staggered_reveal")
        self.assertIn("anime.stagger", entry["implementation_hint"])
        self.assertEqual(entry["reference_type"], "motion")


# ==================================================== MCP 연결 상태

class McpStatusTest(unittest.TestCase):
    def test_the_probe_reads_and_never_writes(self):
        """`.mcp.json` 은 헌법 파일이다. 에이전트가 쓰지 않는다."""
        source = (ROOT / "company" / "design" / "mcp.py").read_text(
            encoding="utf-8")
        for forbidden in ("write_text(", "open(", "mkdir("):
            with self.subTest(call=forbidden):
                self.assertNotIn(forbidden, source)

    def test_an_unconfigured_environment_says_so(self):
        empty = TempRepo()
        self.addCleanup(empty.cleanup)
        state_map = mcp.configured(empty.root)
        self.assertEqual(state_map["shadcn"], mcp.NOT_CONFIGURED)

    def test_it_prints_exactly_what_a_human_must_run(self):
        empty = TempRepo()
        self.addCleanup(empty.cleanup)
        text = mcp.setup_instructions(empty.root)
        self.assertIn("shadcn", text)
        self.assertIn("npx shadcn@latest mcp init", text)

    def test_a_configured_server_is_detected(self):
        repo = TempRepo()
        self.addCleanup(repo.cleanup)
        repo.write(".mcp.json", '{"mcpServers": {"shadcn": {"command": "npx"}}}')
        self.assertEqual(mcp.configured(repo.root)["shadcn"], mcp.CONFIGURED)
        self.assertEqual(mcp.missing(repo.root), [])

    def test_configured_is_not_the_same_as_working(self):
        self.assertIn("CONFIGURED 는", mcp.report(ROOT))

    def test_figma_is_optional(self):
        self.assertFalse(mcp.BY_NAME["figma"].required)
        self.assertTrue(mcp.BY_NAME["shadcn"].required)


# ==================================================== shadcn 매핑

class ShadcnMappingTest(unittest.TestCase):
    def test_a_design_component_maps_to_a_candidate(self):
        mapped = implementation.apply(
            [{"component_id": "b", "kind": "button", "tokens": ["accent"]}])
        self.assertEqual(mapped[0]["primitive"], "shadcn/ui Button")

    def test_no_suitable_primitive_is_said_out_loud(self):
        mapped = implementation.apply(
            [{"component_id": "x", "kind": "타임라인", "tokens": ["surface"]}])
        self.assertEqual(mapped[0]["primitive"],
                         implementation.NO_DIRECT_PRIMITIVE)

    def test_the_mapping_never_replaces_our_tokens(self):
        """shadcn 기본 디자인이 제품 디자인 시스템이 되면 안 된다."""
        before = [{"component_id": "c", "kind": "card",
                   "tokens": ["surface", "body", "16"]}]
        after = implementation.apply(before)
        self.assertEqual(after[0]["tokens"], before[0]["tokens"])

    def test_unmapped_components_are_left_out_of_the_handoff(self):
        lines = implementation.handoff_lines(implementation.apply(
            [{"component_id": "x", "kind": "타임라인", "tokens": ["surface"]}]))
        self.assertEqual(lines, [])


# ============================================ 외부 실패 시 계속 진행

class FallbackTest(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        self.conn = db.connect(self.repo.root)
        self.addCleanup(self.conn.close)
        self.company = Orchestrator(self.conn)
        self.project_id = self.company.create_project("할 일 관리")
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

    def test_every_external_source_down_still_produces_a_design_spec(self):
        """외부는 Enhancement 이지 Single Point of Failure 가 아니다."""
        spec = self.lead.design(
            self.project_id, providers=sources.unconnected())
        self.assertEqual(spec["reference_digests"], [])
        self.assertTrue(spec["accessibility_rules"])
        self.assertTrue(spec["design_tokens"])
        self.company.transition(self.project_id, state.DESIGN_READY)
        self.assertEqual(
            self.company.state_of(self.project_id), state.DESIGN_READY)

    def test_the_fallback_design_still_reaches_engineering(self):
        self.lead.design(self.project_id, providers=sources.unconnected())
        self.company.transition(self.project_id, state.DESIGN_READY)
        self.company.transition(self.project_id, state.BUILDING)
        engineering = adapter.EngineeringAdapter(self.company, _NullRunner())
        request = engineering.build_request(self.project_id)
        self.assertTrue(request.tasks)

    def test_a_source_with_no_results_is_distinguished_from_one_that_is_down(self):
        empty = sources.manual()
        routing = router.route(router.PRODUCT_UI, "질의", empty)
        self.assertEqual(routing.states[sources.SAASUI], sources.NO_RESULTS)

        routing = router.route(
            router.PRODUCT_UI, "질의", sources.unconnected())
        self.assertEqual(routing.states[sources.SAASUI], sources.UNAVAILABLE)

    def test_a_missing_motion_reference_does_not_break_ux(self):
        spec = self.lead.design(
            self.project_id, task_type=router.PRODUCT_UI,
            providers=sources.unconnected())
        self.assertTrue(spec["interactions"])
        self.assertTrue(spec["responsive_rules"])

    def test_figma_being_unavailable_never_fails_the_gate(self):
        """Figma 는 선택이다. 없다고 디자인이 막히면 안 된다."""
        self.assertNotIn(sources.FIGMA, sources.ALL_SOURCES)
        self.lead.design(self.project_id, providers=sources.unconnected())
        self.company.transition(self.project_id, state.DESIGN_READY)


# ==================================================== Synthetic E2E

class SyntheticE2ETest(FallbackTest):
    """작은 SaaS 할 일 관리자 하나로 실제 레퍼런스까지 태워 본다."""

    def test_real_references_flow_into_the_design_and_on_to_engineering(self):
        providers = provider_with(REAL_SAASUI, REAL_SAASUI_EMPTY, REAL_LAPA)

        spec = self.lead.design(
            self.project_id, task_type=router.PRODUCT_UI, providers=providers)

        # 제품 화면이므로 SaaSUI 만 열렸다. 랜딩 참고는 섞이지 않았다.
        self.assertEqual(self.lead.last_routing.external, (sources.SAASUI,))
        used = {entry["source"] for entry in spec["reference_digests"]}
        self.assertEqual(used, {sources.SAASUI})

        # 실제로 읽은 패턴이 digest 로 들어갔고, 원문은 남지 않았다.
        patterns = " ".join(
            entry["observed_pattern"] for entry in spec["reference_digests"])
        self.assertIn("사이드바", patterns)
        self.assertNotIn("원문은 압축 후 버린다", repr(spec))

        # 출처는 남는다.
        urls = {entry["url"] for entry in spec["reference_digests"]}
        self.assertTrue(all("saasui.design" in url for url in urls))

        # 게이트를 통과하고 엔지니어링까지 간다.
        self.company.transition(self.project_id, state.DESIGN_READY)
        self.company.transition(self.project_id, state.BUILDING)
        engineering = adapter.EngineeringAdapter(self.company, _NullRunner())
        criteria = " ".join(
            c for entry in engineering.build_request(self.project_id).tasks
            for c in entry["acceptance_criteria"])
        self.assertIn("구현 참고", criteria)
        self.assertIn("shadcn/ui", criteria)

    def test_the_landing_task_reaches_lapa_ninja(self):
        providers = provider_with(REAL_SAASUI, REAL_LAPA)
        routing = router.route(router.LANDING_PAGE, "랜딩", providers)
        self.assertEqual(
            {entry["source"] for entry in routing.digests},
            {sources.LAPA_NINJA})
        self.assertIn("헤드라인", routing.digests[0]["observed_pattern"])

    def test_the_design_system_still_outranks_the_references(self):
        """레퍼런스가 우리 시각 언어를 덮으면 안 된다."""
        providers = provider_with(REAL_LAPA)   # spacious 를 주장한다
        body = self.lead.draft(
            self.project_id, reference_hints=["밀도 높게"],
            task_type=router.LANDING_PAGE, providers=providers)
        self.assertEqual(body["visual_direction"]["spacing_density"], "compact")

    def test_local_rules_are_always_applied(self):
        spec = self.lead.design(
            self.project_id, providers=provider_with(REAL_SAASUI))
        self.assertEqual(
            rules.missing_topics(spec["accessibility_rules"]), [])


class _NullRunner:
    def submit(self, request) -> str:
        return f"{adapter.RUN_ID_PREFIX}1"

    def collect(self, engineering_run_id: str):
        raise AssertionError("이 테스트는 실행하지 않는다")


if __name__ == "__main__":
    unittest.main()
