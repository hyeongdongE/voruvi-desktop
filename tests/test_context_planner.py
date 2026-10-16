from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from context_efficiency.models import ContextItem, ContextRequest, ContextTier
from context_efficiency.planner import ContextPlanner, ExpansionDenied


class Source:
    def __init__(self, state): self.state = state
    def load(self): return self.state


def state():
    return {
        "session": {"company_session_id": "cs_x", "state_version": 7,
                    "goal": "preserve assurance"},
        "git": {"head": "abc", "branch": "feature/x", "dirty": True,
                "changed_files": ["pkg/a.py", "pkg/b.py", "other/c.py"]},
        "requirements": [
            {"requirement_id": "r1", "status": "ACTIVE", "text": "cache pkg"},
            {"requirement_id": "r2", "status": "RESOLVED", "text": "old"},
        ],
        "active_tasks": [{"id": 3, "objective": "edit pkg/a.py"}],
        "decisions": [
            {"decision_id": "d1", "topic": "architecture", "decision": "canonical wins"},
            {"decision_id": "d2", "topic": "old", "decision": "discarded"},
        ],
        "blockers": [{"id": 4, "reason": "authority"}],
        "active_findings": [{"id": 8, "category": "security", "detail": "open"}],
        "contracts": [{"id": "c1", "text": "pkg contract"}],
        "evidence": [{"evidence_id": "ev1", "status": "PASS",
                      "artifact_path": "raw.log"}],
        "provider_verification": [{"boundary": "permission_mapping",
                                   "provider": "codex", "status": "VERIFIED"}],
        "latest_checkpoint": {"checkpoint_id": "cp_x", "phase": "A",
                              "state_version": 6},
    }


class ContextPlannerTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "pkg").mkdir()
        (self.root / "pkg" / "a.py").write_text("VALUE = 1\n", encoding="utf-8")
        self.source = Source(state())
        self.planner = ContextPlanner(self.source, self.root)

    def tearDown(self): self.temp.cleanup()

    def test_default_projection_is_hot_plus_warm_not_full_git_state(self):
        package = self.planner.plan(ContextRequest(
            provider="codex", task_id=3, requirement_ids=("r1",), paths=("pkg",),
            required_skills=("backend",), required_evidence=("ev1", "tests")))
        visible = package.provider_view()
        kinds = {item["kind"] for item in visible["items"]}
        self.assertIn("goal", kinds)
        self.assertIn("active_requirement", kinds)
        self.assertIn("blocker", kinds)
        self.assertIn("evidence_requirement", kinds)
        self.assertIn("evidence", kinds)
        self.assertIn("active_security_finding", kinds)
        self.assertIn("permission_boundary", kinds)
        diff = next(item for item in visible["items"]
                    if item["kind"] == "recent_diff_paths")
        self.assertEqual(["pkg/a.py", "pkg/b.py"], diff["value"])
        self.assertNotIn("other/c.py", str(visible))

    def test_critical_context_cannot_be_demoted_to_cold(self):
        with self.assertRaisesRegex(ValueError, "critical context"):
            ContextItem("r1", "active_requirement", {}, ContextTier.COLD,
                        "shared", 1)

    def test_progressive_file_expansion_is_explicit_and_audited(self):
        package = self.planner.plan(ContextRequest(provider="codex"))
        before = package.projected_bytes
        expanded = self.planner.expand(package, kind="file", target="pkg/a.py")
        self.assertIn("VALUE = 1", str(expanded.provider_view()))
        self.assertGreater(expanded.projected_bytes, before)
        self.assertEqual("file", expanded.expansion_history[-1]["kind"])

    def test_expansion_rejects_repository_escape(self):
        package = self.planner.plan(ContextRequest(provider="codex"))
        with self.assertRaisesRegex(ExpansionDenied, "escapes"):
            self.planner.expand(package, kind="file", target="../secret")

    def test_expansion_rejects_stale_canonical_state(self):
        package = self.planner.plan(ContextRequest(provider="codex"))
        self.source.state["session"]["state_version"] = 8
        with self.assertRaisesRegex(ExpansionDenied, "state changed"):
            self.planner.expand(package, kind="file", target="pkg/a.py")

    def test_evidence_expansion_resolves_canonical_provenance(self):
        package = self.planner.plan(ContextRequest(provider="codex"))
        expanded = self.planner.expand(package, kind="evidence", target="ev1")
        item = next(item for item in expanded.items
                    if item.item_id == "expand:evidence:ev1")
        self.assertEqual("raw.log", item.value["artifact_path"])

    def test_warm_can_be_omitted_without_losing_required_hot_state(self):
        package = self.planner.plan(ContextRequest(
            provider="claude", requirement_ids=("r1",),
            required_evidence=("full regression",)))
        view = package.provider_view(include_warm=False)
        kinds = {item["kind"] for item in view["items"]}
        self.assertIn("goal", kinds)
        self.assertIn("active_requirement", kinds)
        self.assertIn("evidence_requirement", kinds)
        self.assertIn("blocker", kinds)
        self.assertNotIn("checkpoint", kinds)


if __name__ == "__main__": unittest.main()
