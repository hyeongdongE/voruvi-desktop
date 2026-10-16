"""Lifecycle preservation — content mutation != lifecycle transition.

이 파일이 막는 것은 하나다.

    superseded  →  ordinary update  →  canonical      (금지)
    superseded  →  ordinary update  →  superseded     (요구)

실제로 운영에서 일어났던 버그다. `q-obsidian-headless-sync` 가 reader banner 를
붙이는 평범한 update 하나로 canonical 로 되살아났고, revision chain 에
`v3:supersede → v4:update(부활) → v5:supersede(복구)` 가 남았다.

왜 P0 인가: Codex 와 Claude 가 둘 다 Brain 을 쓰므로, 폐기된 결정이 단순 수정만으로
다시 canonical 이 되면 retrieval 과 Context Planner 가 낡은 정책을 현재 정책으로
공급한다.
"""

import ast
import unittest
from pathlib import Path

from knowledge import schema
from knowledge.errors import LifecycleViolation, WriteConflict
from knowledge.gateway import LIFECYCLE_NEUTRAL
from tests.knowledge_fixtures import KnowledgeCase, note_text

ROOT = Path(__file__).resolve().parents[1]


class LifecycleCase(KnowledgeCase):
    """disposable fixture 만 쓴다. production note 를 실험하지 않는다."""

    def superseded_pair(self, subject="old-note", replacement="new-note"):
        self.canonical(subject)
        self.canonical(replacement)
        self.gateway.supersede(subject, by=replacement, writer="claude",
                               provider="claude", reason="근거가 바뀌었다")
        return self.gateway.read(subject)

    KEEP = "__keep_frontmatter__"

    def _edited(self, note_id, status, claim):
        record = self.gateway.read(note_id)
        note = schema.parse(
            (self.vault_path / record["path"]).read_text(encoding="utf-8"))
        note.body = note.body.rstrip() + f"\n\n{claim}\n"
        if status is None:
            note.meta.pop("status", None)
        elif status != self.KEEP:
            note.meta["status"] = status
        return record, note

    def ordinary_update(self, note_id, *, status=KEEP, provider="codex",
                        claim="갱신된 주장 한 줄이다."):
        """평범한 내용 수정. lifecycle 전이를 요청하지 않는다.

        현실 경로다: 사람이나 provider 는 `read` → 편집 → `propose` 를 하므로
        frontmatter 에는 디스크의 status 가 실려 온다.
        """
        record, note = self._edited(note_id, status, claim)
        submitted = self.gateway.submit_candidate(
            schema.render(note), writer=provider, provider=provider,
            kind="update", reason="ordinary content update",
            base_version=record["version"], base_hash=record["content_hash"])
        return self.gateway.promote(submitted["candidate_id"])

    def commit_directly(self, note_id, *, status=KEEP, provider="codex",
                        claim="갱신된 주장 한 줄이다."):
        """`commit()` 을 직접 부른다.

        candidate 경로로는 status 를 **뺄 수 없다** — `schema.validate` 가
        필수 field 로 요구하기 때문이다. status 생략이 뜻을 갖는 자리는
        lifecycle 결정이 실제로 일어나는 이 층뿐이다.
        """
        record, note = self._edited(note_id, status, claim)
        return self.gateway.commit(
            schema.render(note), base_version=record["version"],
            base_hash=record["content_hash"], writer=provider,
            provider=provider, operation="update")


class T1CanonicalOrdinaryUpdateTest(LifecycleCase):
    def test_canonical_stays_canonical(self):
        self.canonical("a-concept")
        result = self.ordinary_update("a-concept")
        self.assertEqual(result["version"], 2)
        self.assertEqual(self.gateway.read("a-concept")["status"], "canonical")

    def test_a_revision_was_created(self):
        self.canonical("a-concept")
        self.ordinary_update("a-concept")
        self.assertEqual([r["version"] for r in
                          self.gateway.revisions("a-concept")], [1, 2])


class T2SupersededOrdinaryUpdateTest(LifecycleCase):
    """**주 회귀 테스트.** 이것이 깨지면 폐기된 지식이 되살아난다."""

    def test_superseded_stays_superseded(self):
        self.superseded_pair()
        result = self.ordinary_update("old-note")
        self.assertEqual(result["status"], "superseded")
        self.assertEqual(self.gateway.read("old-note")["status"], "superseded")

    def test_a_revision_was_still_created(self):
        before = self.superseded_pair()
        result = self.ordinary_update("old-note")
        self.assertEqual(result["version"], before["version"] + 1)

    def test_the_content_change_actually_landed(self):
        self.superseded_pair()
        self.ordinary_update("old-note", claim="이 줄이 실제로 저장돼야 한다.")
        self.assertIn("이 줄이 실제로 저장돼야 한다",
                      self.gateway.read("old-note")["content"])

    def test_the_file_on_disk_says_superseded(self):
        record = self.superseded_pair()
        self.ordinary_update("old-note")
        note = schema.parse(
            (self.vault_path / record["path"]).read_text(encoding="utf-8"))
        self.assertEqual(note.meta["status"], "superseded")


class T3StatusOmittedTest(LifecycleCase):
    def test_omitted_status_preserves_superseded(self):
        self.superseded_pair()
        self.commit_directly("old-note", status=None)
        self.assertEqual(self.gateway.read("old-note")["status"], "superseded")

    def test_omitted_status_preserves_canonical(self):
        self.canonical("a-concept")
        self.commit_directly("a-concept", status=None)
        self.assertEqual(self.gateway.read("a-concept")["status"], "canonical")

    def test_a_status_less_candidate_is_rejected_by_schema(self):
        """후보 경로에서는 status 를 뺄 수 없다 — 그 자체가 안전 속성이다."""
        from knowledge.errors import CandidateRejected
        self.superseded_pair()
        with self.assertRaises(CandidateRejected):
            self.ordinary_update("old-note", status=None)
        self.assertEqual(self.gateway.read("old-note")["status"], "superseded")

    def test_candidate_marker_is_not_a_lifecycle_claim(self):
        """template 기본값 `candidate` 로 기존 note 를 고쳐도 전이가 아니다."""
        self.superseded_pair()
        self.ordinary_update("old-note", status=LIFECYCLE_NEUTRAL)
        self.assertEqual(self.gateway.read("old-note")["status"], "superseded")


class T4StatusMatchesTest(LifecycleCase):
    def test_declaring_the_same_status_is_allowed(self):
        self.superseded_pair()
        result = self.ordinary_update("old-note", status="superseded")
        self.assertEqual(result["status"], "superseded")

    def test_declaring_canonical_on_a_canonical_note_is_allowed(self):
        self.canonical("a-concept")
        result = self.ordinary_update("a-concept", status="canonical")
        self.assertEqual(result["status"], "canonical")


class T5SilentResurrectionTest(LifecycleCase):
    """선택한 정책: **거부**. 조용히 무시하지 않는다.

    무시하면 제출한 것과 저장된 것이 말없이 달라진다 — 이 버그와 같은 종류다.
    """

    def test_requesting_canonical_on_a_superseded_note_is_refused(self):
        self.superseded_pair()
        with self.assertRaises(LifecycleViolation):
            self.ordinary_update("old-note", status="canonical")

    def test_the_note_is_untouched_after_the_refusal(self):
        before = self.superseded_pair()
        with self.assertRaises(LifecycleViolation):
            self.ordinary_update("old-note", status="canonical")
        after = self.gateway.read("old-note")
        self.assertEqual(after["status"], "superseded")
        self.assertEqual(after["version"], before["version"])
        self.assertEqual(after["content_hash"], before["content_hash"])

    def test_the_error_is_not_folded_into_write_conflict(self):
        """재시도하면 되는 경우와 안 되는 경우를 구분해야 한다."""
        self.superseded_pair()
        with self.assertRaises(LifecycleViolation) as caught:
            self.ordinary_update("old-note", status="canonical")
        self.assertEqual(caught.exception.code, "LIFECYCLE_VIOLATION")
        self.assertNotIsInstance(caught.exception, WriteConflict)

    def test_archived_request_is_also_refused(self):
        self.superseded_pair()
        with self.assertRaises(LifecycleViolation):
            self.ordinary_update("old-note", status="archived")

    def test_low_level_commit_cannot_resurrect_either(self):
        """CLI 를 우회해 commit 을 직접 불러도 막힌다."""
        record = self.superseded_pair()
        content = (self.vault_path / record["path"]).read_text(encoding="utf-8")
        note = schema.parse(content)
        note.meta["status"] = "canonical"
        with self.assertRaises(LifecycleViolation):
            self.gateway.commit(
                schema.render(note), base_version=record["version"],
                base_hash=record["content_hash"], writer="codex",
                provider="codex", operation="update")


class T6ExplicitSupersedeTest(LifecycleCase):
    def test_supersede_still_transitions(self):
        self.canonical("old-note")
        self.canonical("new-note")
        result = self.gateway.supersede("old-note", by="new-note",
                                        writer="claude", provider="claude",
                                        reason="근거가 바뀌었다")
        self.assertEqual(result["status"], "superseded")
        self.assertEqual(self.gateway.read("old-note")["status"], "superseded")

    def test_supersede_is_idempotent_on_an_already_superseded_note(self):
        """운영에서 실제로 필요했던 경로다 (복구 시 두 번 불렀다)."""
        self.superseded_pair()
        result = self.gateway.supersede("old-note", by="new-note",
                                        writer="claude", provider="claude",
                                        reason="다시 한 번")
        self.assertEqual(result["status"], "superseded")

    def test_supersede_keeps_the_page_and_its_marker(self):
        record = self.superseded_pair()
        self.assertTrue((self.vault_path / record["path"]).is_file())
        self.assertIn("## Superseded Claims",
                      self.gateway.read("old-note")["content"])


class T7NoReactivationApiTest(unittest.TestCase):
    """superseded → canonical 되살리기 API 는 **없다. 만들지 않았다.**"""

    def test_no_reactivate_or_unsupersede_surface_exists(self):
        source = (ROOT / "knowledge" / "gateway.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        names = {node.name for node in ast.walk(tree)
                 if isinstance(node, ast.FunctionDef)}
        for forbidden in ("reactivate", "unsupersede", "restore_canonical",
                          "recanonicalize", "undelete"):
            self.assertNotIn(forbidden, names)

    def test_cli_exposes_no_reactivation_command(self):
        source = (ROOT / "knowledge" / "cli.py").read_text(encoding="utf-8")
        for forbidden in ("reactivate", "unsupersede", "recanonicalize"):
            self.assertNotIn(forbidden, source)


class T8RevisionLineageTest(LifecycleCase):
    def test_lineage_is_append_only_across_a_lifecycle_preserving_update(self):
        before = self.superseded_pair()
        self.ordinary_update("old-note")
        revisions = self.gateway.revisions("old-note")

        self.assertEqual([r["version"] for r in revisions],
                         list(range(1, len(revisions) + 1)))
        last = revisions[-1]
        self.assertEqual(last["previous_version"], before["version"])
        self.assertEqual(last["previous_hash"], before["content_hash"])
        self.assertNotEqual(last["new_hash"], last["previous_hash"])

    def test_earlier_revisions_are_not_rewritten(self):
        self.superseded_pair()
        snapshot = [dict(r) for r in self.gateway.revisions("old-note")]
        self.ordinary_update("old-note")
        after = self.gateway.revisions("old-note")
        for original, current in zip(snapshot, after):
            self.assertEqual(original, current)

    def test_provenance_columns_survive(self):
        self.superseded_pair()
        self.ordinary_update("old-note", provider="claude")
        last = self.gateway.revisions("old-note")[-1]
        self.assertEqual(last["writer"], "claude")
        self.assertEqual(last["provider"], "claude")
        self.assertEqual(last["company_session_id"], "cs_test")
        self.assertTrue(last["candidate_id"])
        self.assertTrue(last["created_at"])


class T9ConcurrencyUnchangedTest(LifecycleCase):
    def test_stale_write_is_still_rejected_on_a_superseded_note(self):
        record = self.superseded_pair()
        self.ordinary_update("old-note")            # version moves on
        note = schema.parse(
            (self.vault_path / record["path"]).read_text(encoding="utf-8"))
        with self.assertRaises(WriteConflict):
            self.gateway.commit(
                schema.render(note), base_version=record["version"],
                base_hash=record["content_hash"], writer="codex",
                provider="codex", operation="update")

    def test_stale_hash_is_still_rejected(self):
        record = self.superseded_pair()
        note = schema.parse(
            (self.vault_path / record["path"]).read_text(encoding="utf-8"))
        with self.assertRaises(WriteConflict):
            self.gateway.commit(
                schema.render(note), base_version=record["version"],
                base_hash="0" * 64, writer="codex", provider="codex",
                operation="update")

    def test_lifecycle_check_does_not_let_a_stale_writer_win(self):
        """stale provider 가 lifecycle 까지 덮어쓰면 안 된다."""
        record = self.superseded_pair()
        self.ordinary_update("old-note")
        note = schema.parse(
            (self.vault_path / record["path"]).read_text(encoding="utf-8"))
        note.meta["status"] = "canonical"
        with self.assertRaises((WriteConflict, LifecycleViolation)):
            self.gateway.commit(
                schema.render(note), base_version=record["version"],
                base_hash=record["content_hash"], writer="codex",
                provider="codex", operation="update")
        self.assertEqual(self.gateway.read("old-note")["status"], "superseded")


class T10ProviderNeutralityTest(LifecycleCase):
    def test_both_providers_preserve_superseded(self):
        for provider in ("codex", "claude"):
            with self.subTest(provider=provider):
                case = f"old-{provider}"
                self.canonical(case)
                self.canonical(f"new-{provider}")
                self.gateway.supersede(case, by=f"new-{provider}",
                                       writer=provider, provider=provider,
                                       reason="바뀌었다")
                self.ordinary_update(case, provider=provider)
                self.assertEqual(self.gateway.read(case)["status"],
                                 "superseded")

    def test_both_providers_are_refused_resurrection(self):
        for provider in ("codex", "claude"):
            with self.subTest(provider=provider):
                case = f"old-{provider}"
                self.canonical(case)
                self.canonical(f"new-{provider}")
                self.gateway.supersede(case, by=f"new-{provider}",
                                       writer=provider, provider=provider,
                                       reason="바뀌었다")
                with self.assertRaises(LifecycleViolation):
                    self.ordinary_update(case, status="canonical",
                                         provider=provider)

    def test_lifecycle_code_has_no_provider_branch(self):
        source = (ROOT / "knowledge" / "gateway.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        target = next(node for node in ast.walk(tree)
                      if isinstance(node, ast.FunctionDef)
                      and node.name == "_effective_status")
        dumped = ast.dump(target)
        for provider in ("'codex'", "'claude'", "'human'"):
            self.assertNotIn(provider, dumped)


class RealReproductionTest(LifecycleCase):
    """§12 — 실제로 났던 사건을 그대로 재연한다.

        canonical → supersede → ordinary update

    옛 동작: v4 에서 canonical 로 부활.
    요구 동작: superseded 유지.
    """

    def test_the_production_sequence_no_longer_resurrects(self):
        self.canonical("q-fixture-headless", type="question", sources=[],
                       content=note_text("q-fixture-headless", type="question",
                                         sources=[]))
        self.canonical("decision-fixture-transport", type="decision")

        self.gateway.supersede("q-fixture-headless",
                               by="decision-fixture-transport",
                               writer="claude", provider="claude",
                               reason="전송 결정이 이것을 대체한다")
        self.assertEqual(self.gateway.read("q-fixture-headless")["status"],
                         "superseded")

        # 그때 했던 그대로 — reader banner 를 붙이는 평범한 update
        self.ordinary_update("q-fixture-headless",
                             claim="> **SUPERSEDED.** 과거 검토 기록이다.")

        record = self.gateway.read("q-fixture-headless")
        self.assertEqual(record["status"], "superseded",
                         "ordinary update resurrected a superseded note")
        self.assertIn("SUPERSEDED", record["content"])

    def test_only_one_supersede_is_needed_now(self):
        """옛 버그는 복구를 위해 supersede 를 두 번 부르게 만들었다."""
        self.canonical("q-fixture-headless", type="question", sources=[],
                       content=note_text("q-fixture-headless", type="question",
                                         sources=[]))
        self.canonical("decision-fixture-transport", type="decision")
        self.gateway.supersede("q-fixture-headless",
                               by="decision-fixture-transport",
                               writer="claude", provider="claude",
                               reason="대체")
        self.ordinary_update("q-fixture-headless")
        operations = [r["operation"] for r in
                      self.gateway.revisions("q-fixture-headless")]
        self.assertEqual(operations.count("supersede"), 1)
        self.assertEqual(operations[-1], "update")


class NewNoteBehaviourUnchangedTest(LifecycleCase):
    """§6B — 새 note 생성 동작을 깨지 않는다."""

    def test_a_new_note_still_becomes_canonical(self):
        result = self.canonical("fresh-note")
        self.assertEqual(result["status"], "canonical")
        self.assertEqual(result["version"], 1)

    def test_candidate_frontmatter_does_not_block_a_new_note(self):
        """template 은 `status: candidate` 로 쓴다. 그대로 승격돼야 한다."""
        content = note_text("fresh-note", status="candidate")
        submitted = self.gateway.submit_candidate(
            content, writer="codex", provider="codex", kind="new",
            reason="new", base_version=0, base_hash="")
        self.assertEqual(self.gateway.promote(
            submitted["candidate_id"])["status"], "canonical")

    def test_an_explicit_status_on_a_new_note_is_honoured(self):
        result = self.gateway.commit(
            note_text("fresh-note"), base_version=0, base_hash="",
            writer="harness", provider="harness", operation="new",
            status="canonical")
        self.assertEqual(result["status"], "canonical")


if __name__ == "__main__":
    unittest.main()
