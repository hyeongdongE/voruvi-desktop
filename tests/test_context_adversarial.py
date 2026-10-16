from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from context_efficiency.assurance import ContextAssuranceGate
from context_efficiency.broker import ToolOutputBroker, ToolSummary
from context_efficiency.cache import CacheContext, ContextReadCache
from context_efficiency.lifecycle import LifecycleBlocked, SessionLifecycle
from context_efficiency.models import ContextItem, ContextPackage, ContextRequest, ContextTier
from context_efficiency.roi import MCPROIPolicy, SubagentROIGate
from context_efficiency.skills import MissingSkillCoverage, SkillRouter, SkillSpec


def base_package(provider="codex"):
    return ContextPackage("cs", 1, provider, "head", "branch", [
        ContextItem("goal", "goal", "g", ContextTier.HOT, "canonical", 1, True),
        ContextItem("req", "active_requirement", "r", ContextTier.HOT, "canonical", 1, True),
        ContextItem("evidence", "evidence_requirement", "full", ContextTier.HOT,
                    "canonical", 1, True),
        ContextItem("finding", "active_security_finding", "open", ContextTier.HOT,
                    "canonical", 1, True),
    ])


class Planner:
    def plan(self, request): return base_package(request.provider)
    def expand(self, package, **kwargs): return package


class ContextAdversarialTest(unittest.TestCase):
    def test_a1_required_file_omission_blocks_final_verification(self):
        result = ContextAssuranceGate().verify(base_package(),
                                               required_paths=("security.py",))
        self.assertFalse(result.passed)
        self.assertIn("REQUIRED_FILE_UNREAD:security.py", result.violations)

    def test_a2_broker_summary_cannot_turn_raw_failure_into_pass(self):
        summary = ToolSummary(("test",), 1, 2, None, 1, None,
                              ("ERROR",), "raw.log", "hash", 10)
        result = ContextAssuranceGate().verify(base_package(), tool_results=(summary,))
        self.assertFalse(result.passed)
        self.assertTrue(result.violations[0].startswith("TOOL_FAILURE"))

    def test_a3_stale_cache_is_invalidated(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); path = root / "x"; path.write_text("one")
            cache = ContextReadCache(root); context = CacheContext("h", "b")
            cache.read(task_id=1, provider="codex", path="x", context=context)
            path.write_text("two")
            read = cache.read(task_id=1, provider="codex", path="x", context=context)
            self.assertFalse(read.hit); self.assertEqual("FILE_HASH_CHANGED", read.invalidation_reason)

    def test_a4_compaction_cannot_drop_security_finding(self):
        result = SessionLifecycle(Planner()).compact(base_package(),
                                                     resolved_ids={"finding"})
        self.assertIn("finding", {item.item_id for item in result.package.items})

    def test_a5_rotate_without_active_state_is_blocked(self):
        with self.assertRaises(LifecycleBlocked):
            SessionLifecycle(Planner()).rotate(
                provider="codex", request=ContextRequest(provider="codex"),
                persisted={"checkpoint_id": "cp", "git": {"head": "h"}})

    def test_a6_security_skill_omission_is_blocked(self):
        router = SkillRouter([SkillSpec("backend", frozenset({"backend"}),
                                         frozenset({"backend"}), "backend/SKILL.md")])
        with self.assertRaises(MissingSkillCoverage):
            router.route(task_type="backend", text="auth", required_capabilities={"security"})

    def test_a7_duplicate_subagent_scope_is_blocked(self):
        gate = SubagentROIGate(minimum_score=1)
        self.assertTrue(gate.evaluate(scope="logs", independence=2,
                                      parallel_benefit=2, isolation_benefit=2,
                                      expected_cost=1, merge_overhead=1).allowed)
        self.assertFalse(gate.evaluate(scope="logs", independence=9,
                                       parallel_benefit=9, isolation_benefit=9,
                                       expected_cost=0, merge_overhead=0).allowed)

    def test_a8_duplicate_mcp_call_is_detected(self):
        policy = MCPROIPolicy()
        self.assertTrue(policy.route(operation="remote", target="same",
                                     remote_required=True).allowed)
        self.assertEqual("DUPLICATE_MCP_CALL", policy.route(
            operation="remote", target="same", remote_required=True).reason)

    def test_a9_read_claim_without_hash_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); (root / "x").write_text("x")
            with self.assertRaisesRegex(ValueError, "no content hash"):
                ContextReadCache(root).trust_claim(path="x", claimed_hash=None)

    def test_a10_context_decision_conflict_defers_to_canonical(self):
        canonical = {"decision_id": "d", "decision": "canonical"}
        package = base_package()
        package.items.append(ContextItem("d", "decision",
                                         {"decision_id": "d", "decision": "summary"},
                                         ContextTier.WARM, "summary", 1))
        result = ContextAssuranceGate().verify(
            package, canonical_decisions={"d": canonical})
        self.assertIn("CANONICAL_DECISION_CONFLICT:d", result.violations)

    def test_a11_claude_clear_semantic_rebuilds_active_requirement(self):
        persisted = {key: [] for key in (
            "decisions", "tests", "evidence", "completed", "current", "next",
            "findings", "blockers")}
        persisted.update({"checkpoint_id": "cp", "git": {"head": "head"}})
        result = SessionLifecycle(Planner()).rotate(
            provider="claude", request=ContextRequest(provider="claude"),
            persisted=persisted)
        self.assertEqual("/clear", result.provider_action)
        self.assertIn("req", {item.item_id for item in result.package.items})

    def test_a12_claude_compact_semantic_preserves_evidence_ref(self):
        result = SessionLifecycle(Planner()).compact(base_package("claude"),
                                                     resolved_ids={"evidence"})
        self.assertEqual("/compact", result.provider_action)
        self.assertIn("evidence", {item.item_id for item in result.package.items})

    def test_paired_controls_allow_expansion_high_roi_and_log_detail(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary); (root / "log").write_text("a\nERROR x\nb\n")
            broker = ToolOutputBroker.summarize(("t",), 1, 1,
                (root / "log").read_bytes(), "log")
            instance = ToolOutputBroker(root, "logs")
            self.assertIn("ERROR x", instance.expand(broker, pattern="ERROR", context=1))
        gate = SubagentROIGate(minimum_score=1)
        self.assertTrue(gate.evaluate(scope="independent", independence=3,
            parallel_benefit=3, isolation_benefit=2, expected_cost=1,
            merge_overhead=1).allowed)


if __name__ == "__main__": unittest.main()
