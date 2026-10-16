from __future__ import annotations

import unittest

from context_efficiency.benchmark import BenchmarkRun, compare
from context_efficiency.lifecycle import LifecycleBlocked, SessionLifecycle
from context_efficiency.models import ContextItem, ContextPackage, ContextRequest, ContextTier
from context_efficiency.roi import MCPROIPolicy, SubagentROIGate
from context_efficiency.skills import MissingSkillCoverage, SkillRouter, SkillSpec
from context_efficiency.telemetry import ContextTelemetry
from context_efficiency.test_planner import TestPlanError, TestPlanner


def package(provider="codex"):
    return ContextPackage("cs", 2, provider, "head", "branch", [
        ContextItem("goal", "goal", "g", ContextTier.HOT, "shared", 2, True),
        ContextItem("req", "active_requirement", "r", ContextTier.HOT, "shared", 2, True),
        ContextItem("security", "active_security_finding", "f", ContextTier.HOT, "shared", 2, True),
        ContextItem("old", "debug_history", "resolved", ContextTier.COLD, "shared", 2),
        ContextItem("dup1", "note", "same", ContextTier.WARM, "shared", 2),
        ContextItem("dup2", "note", "same", ContextTier.WARM, "shared", 2),
    ])


class FakePlanner:
    def plan(self, request): return package(request.provider)
    def expand(self, package, **kwargs): return package


class ContextControlTest(unittest.TestCase):
    def test_compaction_preserves_requirement_and_security_finding(self):
        result = SessionLifecycle(FakePlanner()).compact(package(), resolved_ids={"old"})
        ids = {item.item_id for item in result.package.items}
        self.assertTrue({"goal", "req", "security"} <= ids)
        self.assertNotIn("old", ids)
        self.assertEqual(1, len(ids & {"dup1", "dup2"}))
        self.assertEqual("REBUILD_CONTEXT_PACKAGE", result.provider_action)

    def test_claude_compaction_maps_to_compact_but_keeps_same_invariants(self):
        result = SessionLifecycle(FakePlanner()).compact(package("claude"))
        self.assertEqual("/compact", result.provider_action)
        self.assertIn("security", {item.item_id for item in result.package.items})

    def test_session_rotate_requires_durable_critical_state(self):
        lifecycle = SessionLifecycle(FakePlanner())
        with self.assertRaisesRegex(LifecycleBlocked, "missing persisted state"):
            lifecycle.rotate(provider="codex", request=ContextRequest(provider="codex"),
                             persisted={"checkpoint_id": "cp"})
        persisted = {key: [] for key in (
            "decisions", "tests", "evidence", "completed", "current", "next",
            "findings", "blockers")}
        persisted.update({"checkpoint_id": "cp", "git": {"head": "head"}})
        result = lifecycle.rotate(provider="claude",
                                  request=ContextRequest(provider="claude"),
                                  persisted=persisted)
        self.assertEqual("/clear", result.provider_action)
        self.assertIn("req", {item.item_id for item in result.package.items})

    def test_security_skill_cannot_be_omitted(self):
        router = SkillRouter([SkillSpec("backend", frozenset({"backend"}),
                                         frozenset({"backend"}), "backend/SKILL.md")])
        with self.assertRaisesRegex(MissingSkillCoverage, "security"):
            router.route(task_type="backend", text="auth endpoint",
                         required_capabilities={"backend", "security"})

    def test_skill_router_loads_only_matching_core_and_defers_references(self):
        router = SkillRouter([
            SkillSpec("auth", frozenset({"auth"}), frozenset({"security"}),
                      "auth/SKILL.md", ("auth/references/oauth.md",), 10),
            SkillSpec("ios", frozenset({"ios"}), frozenset({"mobile"}),
                      "ios/SKILL.md"),
        ])
        routed = router.route(task_type="backend", text="auth change",
                              required_capabilities={"security"})
        payload = router.provider_payload(routed)
        self.assertEqual(["auth"], [item["name"] for item in payload])
        self.assertNotIn("oauth contents", str(payload))

    def test_test_planner_cannot_drop_required_full_regression(self):
        planner = TestPlanner()
        with self.assertRaisesRegex(TestPlanError, "full regression"):
            planner.plan(targeted=("unit",), full_regression_required=True)
        plan = planner.plan(targeted=("unit",), integration=("module",),
                            regression=("full",), full_regression_required=True)
        self.assertEqual(["targeted", "integration", "regression"],
                         [stage.kind for stage in plan])

    def test_failure_loop_isolated_then_related_then_final_regression(self):
        planner = TestPlanner()
        plan = planner.plan(targeted=("unit",), regression=("full",),
                            full_regression_required=True)
        retry = planner.after_failure(plan, "targeted", ("one",), ("module",))
        self.assertEqual(["isolated", "related", "regression"],
                         [stage.kind for stage in retry])

    def test_subagent_gate_rejects_small_and_duplicate_but_allows_independent(self):
        gate = SubagentROIGate()
        self.assertFalse(gate.evaluate(scope="tiny", independence=.1,
                                       parallel_benefit=.1, isolation_benefit=.1,
                                       expected_cost=1, merge_overhead=1).allowed)
        first = gate.evaluate(scope="security", independence=2,
                              parallel_benefit=2, isolation_benefit=2,
                              expected_cost=1, merge_overhead=1)
        self.assertTrue(first.allowed)
        self.assertEqual("DUPLICATE_SCOPE", gate.evaluate(
            scope="security", independence=3, parallel_benefit=3,
            isolation_benefit=3, expected_cost=0, merge_overhead=0).reason)

    def test_mcp_policy_prefers_local_and_deduplicates_remote(self):
        policy = MCPROIPolicy()
        self.assertEqual("USE_LOCAL_TOOL", policy.route(
            operation="git", target="repo").reason)
        self.assertTrue(policy.route(operation="notion", target="page",
                                     remote_required=True).allowed)
        self.assertEqual("DUPLICATE_MCP_CALL", policy.route(
            operation="notion", target="page", remote_required=True).reason)

    def test_telemetry_rejects_source_content_and_marks_measurement_kind(self):
        telemetry = ContextTelemetry("run", 1, "codex")
        with self.assertRaisesRegex(ValueError, "metadata-only"):
            telemetry.record("read", {"source_code": "secret"})
        with self.assertRaisesRegex(ValueError, "metadata-only"):
            telemetry.record("read", {"nested": {"diff": "secret"}})
        telemetry.metric("tokens", 100, kind="ESTIMATED")
        self.assertEqual("ESTIMATED", telemetry.snapshot()["measurements"]["tokens"])

    def test_token_reduction_cannot_pass_with_assurance_regression(self):
        assurance = {field: 1 for field in (
            "task_success", "functional_correctness", "requirement_coverage",
            "tests_pass", "regression_pass", "security_findings_detected",
            "evidence_valid", "handoff_correct")}
        assurance["missed_defects"] = 0
        before = BenchmarkRun(1000, 4, 3, 10, 0, 0, 100, assurance)
        worse = dict(assurance); worse["evidence_valid"] = 0
        after = BenchmarkRun(100, 0, 1, 3, 0, 0, 50, worse)
        result = compare(before, after)
        self.assertFalse(result.passed)
        self.assertIn("evidence_valid", result.assurance_regressions)

    def test_waste_reduction_with_equal_assurance_passes(self):
        assurance = {field: 1 for field in (
            "task_success", "functional_correctness", "requirement_coverage",
            "tests_pass", "regression_pass", "security_findings_detected",
            "evidence_valid", "handoff_correct")}
        assurance["missed_defects"] = 0
        before = BenchmarkRun(1000, 4, 3, 10, 1, 1, 100, assurance)
        after = BenchmarkRun(500, 1, 2, 8, 0, 0, 80, assurance)
        self.assertTrue(compare(before, after).passed)


if __name__ == "__main__": unittest.main()
