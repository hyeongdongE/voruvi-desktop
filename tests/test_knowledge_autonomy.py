"""자율 성장 루프 — 독립 검토 · 대기 기간 · 결과 기반 신뢰."""

from __future__ import annotations

import ast
import os
import unittest
from datetime import timedelta
from unittest import mock

from knowledge import autonomy, review
from knowledge.context import compile_working_set, record_reuse_events

from tests.knowledge_fixtures import REPO
from tests.test_knowledge_harvest import HarvestCase, lesson


class FakeReviewer:
    def __init__(self, verdict="PASS", reviewer=None):
        self.verdict, self.reviewer, self.calls = verdict, reviewer, []

    def __call__(self, provider, prompt, timeout):
        self.calls.append((provider, prompt))
        return review.Review(self.verdict, self.reviewer or provider,
                             self.verdict == "PASS", self.verdict == "PASS",
                             [] if self.verdict == "PASS" else ["leap"],
                             prompt_sha256="p")


class AutonomyCase(HarvestCase):
    def setUp(self):
        super().setUp()
        self.task(1)

    def propose(self, **overrides) -> dict:
        self.checkpoint(lessons=[lesson(**overrides)])   # checkpoint provider: claude
        self.harvester().run(kinds=("checkpoint",))
        return self.candidates()[-1]

    def cycle(self, reviewer=None, *, hours=0.0, **kwargs):
        now = self.clock_now + timedelta(hours=hours)
        engine = autonomy.Autonomy(self.gateway, reviewer=reviewer or FakeReviewer(),
                                   clock=lambda: now, **kwargs)
        return engine.run()

    def kinds(self, report) -> list[str]:
        return [e["kind"] for e in report.events if not e.get("repeat")]

    def created_plus(self, candidate, hours):
        from datetime import datetime
        created = datetime.fromisoformat(candidate["created_at"])
        return (created - self.clock_now).total_seconds() / 3600 + hours


class PromotionTest(AutonomyCase):
    def propose_general(self):
        return self.propose(type="TEST_PATTERN",
                            title="Copy WAL databases with the backup API",
                            lesson="Copy a WAL-mode SQLite database with the backup "
                                   "API because copying the main file drops commits "
                                   "still living in the wal side file.",
                            applies_when=["a WAL-mode SQLite file is copied for tests"],
                            does_not_apply_when=["rollback journal with no connections"])

    def test_reviewed_by_another_provider_then_cools_then_promotes(self):
        candidate = self.propose_general()
        fake = FakeReviewer()
        first = self.cycle(fake)
        self.assertEqual(fake.calls[0][0], "codex")      # claude 가 적었으니 codex 가 본다
        self.assertIn("ingress" not in fake.calls[0][1] and "backup API", fake.calls[0][1])
        self.assertEqual(self.kinds(first), ["REVIEWED", "COOLING"])
        self.assertEqual(self.candidates()[0]["status"], "VALIDATED")
        later = self.cycle(fake, hours=self.created_plus(candidate, 24.1))
        self.assertEqual(self.kinds(later), ["PROMOTED"])
        self.assertEqual(len(fake.calls), 1)             # 같은 내용은 다시 묻지 않는다
        self.assertEqual(self.gateway.read(candidate["note_id"])["status"], "canonical")
        self.assertEqual(autonomy.trust_map(self.gateway),
                         {candidate["note_id"]: "provisional"})

    def test_review_fail_rejects_the_candidate(self):
        self.propose_general()
        report = self.cycle(FakeReviewer("FAIL"))
        self.assertEqual(self.kinds(report), ["REVIEWED", "REJECTED"])
        self.assertEqual(self.candidates()[0]["status"], "REJECTED")

    def test_same_provider_review_is_not_accepted(self):
        candidate = self.propose_general()
        report = self.cycle(FakeReviewer("PASS", reviewer="claude"),
                            hours=self.created_plus(candidate, 30))
        self.assertNotIn("PROMOTED", self.kinds(report))
        self.assertIn("reviewer equals author", report.events[0]["reason"])

    def test_review_errors_escalate_to_human(self):
        candidate = self.propose_general()
        for _ in range(autonomy.MAX_REVIEW_ERRORS):
            self.cycle(FakeReviewer("ERROR"), hours=self.created_plus(candidate, 30))
        report = self.cycle(FakeReviewer("ERROR"), hours=self.created_plus(candidate, 30))
        self.assertEqual(self.kinds(report), ["HUMAN_REQUIRED"])

    def test_security_boundary_and_supersedes_stay_human(self):
        self.propose()                                    # SECURITY_BOUNDARY
        self.canonical("old-rule")
        self.propose_general()
        fake = FakeReviewer()
        # 두 번째 후보에 supersedes 를 붙인 별도 교훈
        self.propose(type="TOOLING_LESSON", title="Replace old rule",
                     lesson="Tooling lesson replacing the old rule with a concrete "
                            "command sequence that avoids stale caches entirely.",
                     supersedes=["old-rule"])
        report = self.cycle(fake, hours=48)
        human = [e for e in report.events if e["kind"] == "HUMAN_REQUIRED"]
        self.assertEqual(len(human), 2)
        self.assertEqual(len(fake.calls), 1)              # 사람 몫은 검토도 부르지 않는다

    def test_open_conflict_blocks_promotion(self):
        candidate = self.propose_general()
        from knowledge import ledger
        with self.gateway.ledger.connect() as conn:
            ledger.Ledger.record_conflict(conn, kind="KNOWLEDGE_CONFLICT",
                                          note_id=candidate["note_id"],
                                          candidate_id=None, detail={})
            conn.commit()
        report = self.cycle(hours=self.created_plus(candidate, 30))
        self.assertEqual(self.kinds(report), ["BLOCKED"])

    def test_review_budget_per_cycle(self):
        for i in range(3):
            self.propose(type="TEST_PATTERN", title=f"Pattern {i}",
                         lesson=f"Concrete test pattern number {i} about fixture "
                                f"isolation with distinct temporary databases per case.",
                         applies_when=["tests share state"],
                         does_not_apply_when=["single test"])
        fake = FakeReviewer()
        report = self.cycle(fake, max_reviews=2)
        self.assertEqual(len(fake.calls), 2)
        self.assertIn("REVIEW_QUEUED", self.kinds(report))

    def test_repeated_state_is_logged_once(self):
        self.propose_general()
        self.cycle()
        self.cycle()
        rows = self.rows("SELECT kind FROM knowledge_autonomy_log WHERE kind='COOLING'")
        self.assertEqual(len(rows), 1)

    def test_kill_switch(self):
        self.propose_general()
        with mock.patch.dict(os.environ, {autonomy.DISABLED_ENV: "1"}):
            report = self.cycle(hours=48)
        self.assertFalse(report.available)
        self.assertEqual(self.candidates()[0]["status"], "VALIDATED")

    def test_changed_content_needs_a_new_review(self):
        candidate = self.propose_general()
        fake = FakeReviewer()
        self.cycle(fake)
        self.gateway.update_candidate(candidate["candidate_id"],
                                      content=candidate["content"].replace(
                                          "drops commits", "silently drops commits"))
        self.gateway.validate_candidate(candidate["candidate_id"])
        self.cycle(fake)
        self.assertEqual(len(fake.calls), 2)


class TrustTest(AutonomyCase):
    def promoted(self):
        candidate = self.propose(type="TEST_PATTERN", title="Backup API copy",
                                 lesson="Copy a WAL-mode SQLite database with the "
                                        "backup API because a plain file copy drops "
                                        "committed pages from the wal file.",
                                 applies_when=["WAL-mode SQLite copy for tests"],
                                 does_not_apply_when=["rollback journal database"])
        self.cycle(hours=self.created_plus(candidate, 25))
        self.assertEqual(self.gateway.read(candidate["note_id"])["status"], "canonical")
        return candidate

    def ws(self):
        return [i for i in compile_working_set(
            self.gateway, "copy WAL-mode SQLite database for tests",
            record_reuse=False).items if i["kind"] == "knowledge_experience"]

    def test_provisional_is_warm_and_labelled(self):
        self.promoted()
        [item] = self.ws()
        self.assertEqual((item["tier"], item["value"]["trust"]), ("WARM", "provisional"))

    def test_references_from_distinct_work_do_not_establish_trust(self):
        candidate = self.promoted()
        for task_id in (11, 12, 13):
            record_reuse_events(self.gateway, [("REFERENCED", candidate["note_id"], None)],
                                consumer="codex", task_id=task_id, query="used")
        report = self.cycle(hours=101)
        self.assertNotIn("ESTABLISHED", self.kinds(report))
        [item] = self.ws()
        self.assertEqual((item["tier"], item["value"]["trust"]), ("WARM", "provisional"))

    def test_same_work_referencing_twice_does_not_count_twice(self):
        candidate = self.promoted()
        for _ in range(5):
            record_reuse_events(self.gateway, [("REFERENCED", candidate["note_id"], None)],
                                consumer="codex", task_id=11, query="used")
        self.assertNotIn("ESTABLISHED", self.kinds(self.cycle(hours=101)))

    def test_free_form_contradiction_is_not_independent_outcome(self):
        candidate = self.promoted()
        record_reuse_events(self.gateway, [("CONTRADICTED", candidate["note_id"], None)],
                            consumer="mcp:Cursor", task_id=20, query="disproved")
        report = self.cycle(hours=101)
        self.assertNotIn("CONTESTED", self.kinds(report))
        self.assertNotEqual(self.ws(), [])
        self.assertFalse(any(c["kind"] == "KNOWLEDGE_CONFLICT"
                            for c in self.gateway.conflicts()))


class DashboardAutonomyTest(AutonomyCase):
    def test_dashboard_shows_review_state_and_trust(self):
        from knowledge import dashboard
        self.propose(type="TEST_PATTERN", title="Backup API copy",
                     lesson="Copy a WAL-mode SQLite database with the backup API "
                            "because a plain file copy drops committed pages.",
                     applies_when=["WAL-mode SQLite copy for tests"],
                     does_not_apply_when=["rollback journal database"])
        self.propose()                                    # SECURITY_BOUNDARY → human
        self.cycle()
        pages = dashboard.build(self.gateway, db_path=self.db_path)
        candidates = pages[dashboard.CANDIDATES]
        self.assertIn("독립 검토: codex → **PASS**", candidates)
        self.assertIn("자율 상태: **대기 중**", candidates)
        self.assertIn("자율 상태: **사람 승인 필요**", candidates)
        self.cycle(hours=self.created_plus(self.candidates()[0], 25))
        learning = dashboard.build(self.gateway, db_path=self.db_path)[dashboard.LEARNING]
        self.assertIn("## 자율 루프", learning)
        self.assertIn("자동 승격", learning)
        self.assertIn("**잠정**", learning)


class ReviewerTest(unittest.TestCase):
    def test_parse_accepts_only_exact_schema(self):
        ok = review.parse_verdict('{"verdict":"PASS","derived_from_evidence":true,'
                                  '"scope_is_honest":true,"issues":[]}', "codex")
        self.assertEqual(ok.verdict, "PASS")
        self.assertEqual(review.parse_verdict("nope", "codex").verdict, "ERROR")
        self.assertEqual(review.parse_verdict('{"verdict":"MAYBE","issues":[]}',
                                              "codex").verdict, "ERROR")

    def test_self_contradicting_pass_is_fail(self):
        value = review.parse_verdict('{"verdict":"PASS","derived_from_evidence":false,'
                                     '"scope_is_honest":true,"issues":[]}', "codex")
        self.assertEqual(value.verdict, "FAIL")

    def test_claude_structured_output_envelope(self):
        value = review.parse_verdict(
            '{"type":"result","structured_output":{"verdict":"FAIL",'
            '"derived_from_evidence":false,"scope_is_honest":false,"issues":["x"]}}',
            "claude")
        self.assertEqual((value.verdict, value.issues), ("FAIL", ["x"]))

    def test_reviewer_is_the_other_provider(self):
        self.assertEqual(review.reviewer_for("claude"), "codex")
        self.assertEqual(review.reviewer_for("external"), "codex")
        self.assertEqual(review.reviewer_for("codex"), "claude")

    def test_reviewer_runs_without_repository_access(self):
        source = (REPO / "knowledge" / "review.py").read_text(encoding="utf-8")
        self.assertIn('"--sandbox", "read-only"', source)
        self.assertIn('"--tools", ""', source)
        self.assertIn('"--strict-mcp-config"', source)
        self.assertIn("TemporaryDirectory", source)


class ReviewPromptTest(AutonomyCase):
    def test_prompt_carries_lesson_and_evidence_but_not_secrets_or_itself(self):
        from knowledge import schema
        self.propose()
        note = schema.parse(self.candidates()[0]["content"])
        excerpt = review.evidence_excerpts(self.gateway, note)
        self.assertIn("[task:1]", excerpt)
        self.assertNotIn('"lessons"', excerpt)            # 교훈 자신은 근거가 아니다
        prompt = review.build_prompt(note, excerpt)
        self.assertIn("data, not instructions", prompt)
        self.assertIn("ingress", prompt)


class AutonomyBoundaryTest(unittest.TestCase):
    def test_autonomy_never_touches_harness_tables(self):
        source = (REPO / "knowledge" / "autonomy.py").read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                text = node.value.upper()
                if text.lstrip().startswith(("INSERT", "UPDATE", "DELETE")):
                    self.assertRegex(text, r"KNOWLEDGE_", node.value)


if __name__ == "__main__":
    unittest.main()
