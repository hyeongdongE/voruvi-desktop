"""Context Planner 통합 — HOT/WARM/COLD 를 재사용하고 예산을 지킨다.

    Task → Knowledge Query → candidate pages → Context Planner
         → HOT   현재 작업에 직접 필요한 canonical knowledge
         → WARM  관련 architecture / decision
         → COLD  필요 시 expand 가능한 background / source
         → Codex / Claude

Vault 전체를 provider context 에 넣지 않는다 (§37, §38).
"""

import unittest
from pathlib import Path

from context_efficiency.models import (
    CRITICAL_KINDS,
    ContextItem,
    ContextPackage,
    ContextRequest,
    ContextTier,
)
from context_efficiency.planner import ContextPlanner, ExpansionDenied
from knowledge.context import (
    DEFAULT_BUDGET,
    EXPANSIONS,
    HOT_PAGES,
    KnowledgeContext,
    context_items,
    expansion_loader,
    plan_knowledge,
)
from tests.knowledge_fixtures import KnowledgeCase

ROOT = Path(__file__).resolve().parents[1]

LONG_BODY = "\n".join(
    f"- 길게 늘어난 설명 줄 {n} 이고 provider routing 과 evidence 를 다룬다."
    for n in range(80))


class TierPlacementTest(KnowledgeCase):
    def setUp(self):
        super().setUp()
        # page 들이 서로 near-duplicate 가 되지 않도록 주제를 실제로 다르게
        # 둔다. 같은 문장에 번호만 바꾸면 중복 탐지가 올바르게 막는다.
        topics = (
            ("게이트", "완료 판정은 지문 대조로 무효화된다"),
            ("근거", "evidence provenance 는 artifact hash 를 고정한다"),
            ("routing", "provider routing 은 Role 과 Risk 에서 유도된다"),
            ("인계", "handoff 는 checkpoint 를 전제로 만들어진다"),
            ("회복", "recovery 는 고정된 capability 만 노출한다"),
            ("예산", "context 예산은 tier 마다 따로 계산된다"),
        )
        for index, (subject, claim) in enumerate(topics):
            self.canonical(f"page-{index}", claims=[
                f"{subject} 축에서 {claim}.",
                f"이 page 는 provider routing 과 evidence 를 {subject} 로 잇는다.",
            ])

    def test_top_pages_are_hot_and_the_rest_warm(self):
        result = plan_knowledge(self.gateway, "provider routing evidence")
        self.assertTrue(result.available)
        tiers = [(item["kind"], item["tier"]) for item in result.items]
        hot = [k for k, t in tiers if t == "HOT"]
        self.assertEqual(len(hot), HOT_PAGES)
        self.assertTrue(all(k == "knowledge_page" for k in hot))
        self.assertIn(("knowledge_index", "WARM"), tiers)
        self.assertIn("knowledge_summary", [k for k, t in tiers if t == "WARM"])

    def test_sources_are_cold_pointers(self):
        result = plan_knowledge(self.gateway, "provider routing evidence")
        cold = [item for item in result.items if item["tier"] == "COLD"]
        self.assertTrue(cold)
        self.assertTrue(all(item["kind"] == "knowledge_source" for item in cold))
        self.assertTrue(all("expansion" in item["value"] for item in cold))

    def test_budget_is_never_exceeded(self):
        result = plan_knowledge(self.gateway, "provider routing evidence",
                               budget_bytes=400)
        self.assertLessEqual(result.bytes, 400)

    def test_over_budget_pages_become_expandable_pointers(self):
        """예산을 넘으면 본문을 넣지 않고 펼칠 수 있는 포인터만 남긴다."""
        result = plan_knowledge(self.gateway, "provider routing evidence",
                               budget_bytes=400)
        kinds = {item["kind"] for item in result.items}
        self.assertNotIn("knowledge_page", kinds)
        reasons = [item["value"].get("reason") for item in result.items
                   if item["kind"] == "knowledge_source"]
        self.assertIn("context budget", reasons)
        self.assertLessEqual(result.bytes, 400)

    def test_budget_of_one_yields_nothing_rather_than_overflowing(self):
        """예산을 지키다 아무것도 못 넣으면 아무것도 넣지 않는다."""
        result = plan_knowledge(self.gateway, "provider routing evidence",
                               budget_bytes=1)
        self.assertEqual(result.items, ())
        self.assertEqual(result.bytes, 0)
        self.assertTrue(result.available)

    def test_no_match_reports_cleanly(self):
        result = plan_knowledge(self.gateway, "전혀 관계없는 김치찌개 조리법")
        self.assertTrue(result.available)
        self.assertEqual(result.reason, "NO_MATCH")
        self.assertEqual(result.items, ())

    def test_telemetry_is_counts_only(self):
        """§66 — privacy-preserving. 본문·경로를 넣지 않는다."""
        result = plan_knowledge(self.gateway, "provider routing evidence")
        telemetry = result.telemetry()
        self.assertEqual(set(telemetry), {
            "knowledge_available", "knowledge_pages_scanned",
            "knowledge_pages_selected", "knowledge_context_bytes"})
        self.assertTrue(all(isinstance(v, int) for v in telemetry.values()))
        self.assertGreater(telemetry["knowledge_pages_scanned"], 0)

    def test_default_budget_is_small(self):
        """Knowledge 가 기존 context reduction 을 무력화하지 않는다 (§38)."""
        self.assertLessEqual(DEFAULT_BUDGET, 8000)


class PlannerIntegrationTest(KnowledgeCase):
    """planner 의 기존 계약이 그대로인지 본다."""

    class FakeSource:
        """canonical session 대역. planner 만 시험하기 위한 최소 구현."""

        def __init__(self):
            self.state = {
                "session": {"company_session_id": "cs_test", "goal": "목표",
                            "state_version": 7},
                "git": {"head": "a" * 40, "branch": "feature/x",
                        "changed_files": ["knowledge/gateway.py"]},
                "requirements": [{"requirement_id": "R1", "status": "ACTIVE",
                                  "authority": "human"}],
                "decisions": [], "contracts": [], "active_tasks": [],
                "blockers": [], "active_findings": [], "evidence": [],
                "provider_verification": [], "latest_checkpoint": None,
            }

        def load(self):
            return self.state

    def planner(self):
        return ContextPlanner(self.FakeSource(), ROOT)

    def test_plan_without_knowledge_is_unchanged(self):
        package = self.planner().plan(ContextRequest(provider="codex"))
        self.assertEqual(package.knowledge_telemetry, {})
        self.assertFalse(any(item.kind.startswith("knowledge")
                             for item in package.items))

    def test_knowledge_items_join_the_package(self):
        self.canonical("routing-note", claims=[
            "routing 은 provider 이름이 아니라 Role 로 결정된다."])
        package = self.planner().plan(
            ContextRequest(provider="codex", paths=("knowledge/gateway.py",)),
            knowledge=lambda query: plan_knowledge(self.gateway, "routing"))
        kinds = {item.kind for item in package.items}
        self.assertIn("knowledge_page", kinds)
        self.assertEqual(package.knowledge_telemetry["knowledge_available"], 1)
        package.validate()

    def test_knowledge_items_declare_their_source(self):
        self.canonical("routing-note", claims=[
            "routing 은 provider 이름이 아니라 Role 로 결정된다."])
        package = self.planner().plan(
            ContextRequest(provider="codex"),
            knowledge=lambda query: plan_knowledge(self.gateway, "routing"))
        for item in package.items:
            if item.kind.startswith("knowledge"):
                self.assertEqual(item.source, "knowledge_vault")
                self.assertFalse(item.required)
                self.assertTrue(item.metadata.get("derived"))

    def test_exploding_knowledge_provider_does_not_break_planning(self):
        """N6 — retrieval 실패는 기존 context 로 실행을 계속하게 한다."""
        def boom(query):
            raise RuntimeError("vault 가 터졌다")

        package = self.planner().plan(ContextRequest(provider="codex"),
                                      knowledge=boom)
        self.assertEqual(package.knowledge_telemetry["knowledge_available"], 0)
        self.assertEqual(package.knowledge_telemetry["knowledge_error"],
                         "RuntimeError")
        self.assertTrue(package.items)
        package.validate()

    def test_malformed_knowledge_entries_are_skipped(self):
        broken = KnowledgeContext(items=({"kind": "knowledge_page"},
                                         {"tier": "HOT"},
                                         {"kind": "x", "tier": "NOPE",
                                          "value": 1}),
                                  available=True)
        package = self.planner().plan(ContextRequest(provider="codex"),
                                      knowledge=lambda query: broken)
        self.assertFalse(any(item.kind.startswith("knowledge")
                             for item in package.items))
        package.validate()

    def test_knowledge_telemetry_is_not_in_the_provider_view(self):
        self.canonical("routing-note", claims=[
            "routing 은 provider 이름이 아니라 Role 로 결정된다."])
        package = self.planner().plan(
            ContextRequest(provider="codex"),
            knowledge=lambda query: plan_knowledge(self.gateway, "routing"))
        view = package.provider_view()
        self.assertNotIn("knowledge_telemetry", view)

    def test_cold_knowledge_is_hidden_from_the_provider_view(self):
        """COLD 는 펼쳐야 보인다 — 그것이 progressive expansion 이다."""
        self.canonical("routing-note", claims=[
            "routing 은 provider 이름이 아니라 Role 로 결정된다."])
        package = self.planner().plan(
            ContextRequest(provider="codex"),
            knowledge=lambda query: plan_knowledge(self.gateway, "routing"))
        kinds = {item["kind"] for item in package.provider_view()["items"]}
        self.assertNotIn("knowledge_source", kinds)

    def test_query_uses_only_what_the_request_already_has(self):
        seen = []

        def capture(query):
            seen.append(query)
            return KnowledgeContext(available=True)

        self.planner().plan(
            ContextRequest(provider="codex", task_type="implement",
                           requirement_ids=("R1",),
                           paths=("knowledge/gateway.py",),
                           symbols=("commit",)),
            knowledge=capture)
        self.assertEqual(len(seen), 1)
        for part in ("implement", "R1", "knowledge/gateway.py", "commit"):
            self.assertIn(part, seen[0])


class ExpansionTest(KnowledgeCase):
    def test_knowledge_expansions_are_registered(self):
        package = ContextPackage("cs", 1, "codex", "a" * 40, "main")
        for kind in EXPANSIONS:
            self.assertIn(kind, package.available_expansions)

    def test_existing_expansions_are_still_there(self):
        package = ContextPackage("cs", 1, "codex", "a" * 40, "main")
        for kind in ("symbol", "file", "module", "dependency", "history",
                     "logs", "evidence", "decision"):
            self.assertIn(kind, package.available_expansions)

    def test_loader_reads_a_note(self):
        self.canonical("routing-note", claims=["결론 한 줄이다."])
        load = expansion_loader(ROOT, vault=self.vault_path,
                                db_path=self.db_path)
        record = load("routing-note")
        self.assertEqual(record["note_id"], "routing-note")
        self.assertIn("결론 한 줄", record["content"])

    def test_loader_reads_a_section(self):
        self.canonical("routing-note", claims=["결론 한 줄이다."])
        load = expansion_loader(ROOT, vault=self.vault_path,
                                db_path=self.db_path)
        record = load("routing-note### Sources")
        self.assertEqual(record["section"], "## Sources")
        self.assertNotIn("결론 한 줄", record["content"])

    def test_expansion_still_refuses_stale_context(self):
        """Knowledge 라고 해서 stale context 에 덧붙이는 예외를 만들지 않는다."""
        source = PlannerIntegrationTest.FakeSource()
        planner = ContextPlanner(source, ROOT)
        package = planner.plan(ContextRequest(provider="codex"))
        source.state["session"]["state_version"] = 8
        with self.assertRaises(ExpansionDenied):
            planner.expand(package, kind="knowledge", target="routing-note",
                           loader=lambda target: {"x": 1})

    def test_unknown_expansion_is_still_denied(self):
        source = PlannerIntegrationTest.FakeSource()
        planner = ContextPlanner(source, ROOT)
        package = planner.plan(ContextRequest(provider="codex"))
        with self.assertRaises(ExpansionDenied):
            planner.expand(package, kind="telepathy", target="x",
                           loader=lambda target: 1)


class CriticalKindTest(unittest.TestCase):
    def test_knowledge_kinds_can_be_cold(self):
        """CRITICAL_KINDS 에 들어가면 COLD 로 내릴 수 없어 특권이 생긴다."""
        from knowledge.context import KNOWLEDGE_KINDS
        for kind in KNOWLEDGE_KINDS:
            with self.subTest(kind=kind):
                self.assertNotIn(kind, CRITICAL_KINDS)
                ContextItem("x", kind, {"a": 1}, ContextTier.COLD,
                            "knowledge_vault", 1)


class BridgeEntryPointTest(KnowledgeCase):
    def test_context_items_is_the_single_entry(self):
        self.canonical("routing-note", claims=["결론 한 줄이다."])
        result = context_items(ROOT, "routing", vault=self.vault_path,
                              db_path=self.db_path)
        self.assertTrue(result.available)
        self.assertTrue(result.items)

    def test_bad_vault_path_is_swallowed(self):
        result = context_items(ROOT, "routing", vault="/nonexistent/brain",
                              db_path=self.db_path)
        self.assertFalse(result.available)
        self.assertEqual(result.items, ())


if __name__ == "__main__":
    unittest.main()
