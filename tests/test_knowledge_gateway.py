"""Knowledge Gateway — lifecycle, provenance, promotion 판정.

RAW → CANDIDATE → VALIDATED → CANONICAL 이 실제로 관문인지 본다. provider 가
"내가 썼으니 canonical" 이라고 말할 수 있으면 §16 이 깨진 것이다.
"""

import unittest

from knowledge import schema
from knowledge.errors import (
    CandidateRejected,
    KnowledgeUnavailable,
    SecretDetected,
)
from tests.knowledge_fixtures import KnowledgeCase, note_text


class LifecycleTest(KnowledgeCase):
    def test_candidate_is_not_canonical(self):
        submitted = self.gateway.submit_candidate(
            note_text("a-concept"), writer="codex", provider="codex",
            kind="new", reason="첫 후보", base_version=0, base_hash="")
        self.assertEqual(submitted["status"], "CANDIDATE")
        with self.assertRaises(KnowledgeUnavailable):
            self.gateway.read("a-concept")
        self.assertFalse((self.vault_path / "wiki/concepts/a-concept.md").exists())

    def test_validate_then_promote(self):
        submitted = self.gateway.submit_candidate(
            note_text("a-concept"), writer="codex", provider="codex",
            kind="new", reason="첫 후보", base_version=0, base_hash="")
        report = self.gateway.validate_candidate(submitted["candidate_id"])
        self.assertTrue(report["ok"], report["problems"])
        result = self.gateway.promote(submitted["candidate_id"])
        self.assertEqual(result["version"], 1)
        self.assertEqual(self.gateway.read("a-concept")["status"], "canonical")

    def test_promote_twice_is_refused(self):
        submitted = self.gateway.submit_candidate(
            note_text("a-concept"), writer="codex", provider="codex",
            kind="new", reason="첫 후보", base_version=0, base_hash="")
        self.gateway.promote(submitted["candidate_id"])
        with self.assertRaises(CandidateRejected):
            self.gateway.promote(submitted["candidate_id"])

    def test_read_returns_version_and_hash(self):
        """§11 의 전제 — 읽을 때 version 과 hash 를 받아야 쓸 때 되돌릴 수 있다."""
        self.canonical("a-concept")
        record = self.gateway.read("a-concept")
        self.assertEqual(record["version"], 1)
        self.assertEqual(record["content_hash"], record["disk_hash"])
        self.assertFalse(record["external_edit"])

    def test_read_section_only(self):
        self.canonical("a-concept", claims=["주장 하나가 여기 있다."])
        record = self.gateway.read("a-concept", section="## Current Synthesis")
        self.assertIn("주장 하나", record["content"])
        self.assertNotIn("## Sources", record["content"])


class ProvenanceTest(KnowledgeCase):
    def test_unverifiable_source_prefix_is_refused(self):
        submitted = self.gateway.submit_candidate(
            note_text("a-concept", sources=["https://example.com/page"]),
            writer="codex", provider="codex", kind="new", reason="x",
            base_version=0, base_hash="")
        report = self.gateway.validate_candidate(submitted["candidate_id"])
        self.assertFalse(report["ok"])
        self.assertTrue(any("확인할 수 없는 source" in p
                            for p in report["problems"]))

    def test_missing_repo_file_is_refused(self):
        submitted = self.gateway.submit_candidate(
            note_text("a-concept", sources=["repo:does/not/exist.md"]),
            writer="codex", provider="codex", kind="new", reason="x",
            base_version=0, base_hash="")
        report = self.gateway.validate_candidate(submitted["candidate_id"])
        self.assertTrue(any("저장소 파일이 없다" in p
                            for p in report["problems"]))

    def test_missing_evidence_is_refused(self):
        """Wiki 가 없는 Evidence 를 근거로 주장할 수 없다."""
        submitted = self.gateway.submit_candidate(
            note_text("a-concept", sources=["evidence:ev_does_not_exist"]),
            writer="codex", provider="codex", kind="new", reason="x",
            base_version=0, base_hash="")
        report = self.gateway.validate_candidate(submitted["candidate_id"])
        self.assertTrue(any("Evidence 가 없다" in p
                            for p in report["problems"]))

    def test_missing_wiki_reference_is_refused(self):
        submitted = self.gateway.submit_candidate(
            note_text("a-concept", sources=["wiki:no-such-note"]),
            writer="codex", provider="codex", kind="new", reason="x",
            base_version=0, base_hash="")
        report = self.gateway.validate_candidate(submitted["candidate_id"])
        self.assertTrue(any("Wiki note 가 없다" in p
                            for p in report["problems"]))

    def test_existing_wiki_reference_is_accepted(self):
        self.canonical("base-concept")
        submitted = self.gateway.submit_candidate(
            note_text("a-concept", sources=["wiki:base-concept"]),
            writer="codex", provider="codex", kind="new", reason="x",
            base_version=0, base_hash="")
        report = self.gateway.validate_candidate(submitted["candidate_id"])
        self.assertTrue(report["ok"], report["problems"])


class SecretTest(KnowledgeCase):
    def test_secret_candidate_is_refused_at_submit(self):
        """Vault 에 들어가기 전에 막는다 — candidate 표에도 남기지 않는다."""
        content = note_text("a-concept",
                            extra_body="token: ghp_0123456789abcdefghij0123")
        with self.assertRaises(SecretDetected):
            self.gateway.submit_candidate(
                content, writer="codex", provider="codex", kind="new",
                reason="x", base_version=0, base_hash="")
        self.assertEqual(self.gateway.candidates(), [])


class PathTest(KnowledgeCase):
    def test_type_change_requires_supersede(self):
        """type 을 바꾸면 경로가 바뀐다. 조용히 옮기지 않는다."""
        self.canonical("a-concept")
        record = self.gateway.read("a-concept")
        submitted = self.gateway.submit_candidate(
            note_text("a-concept", type="decision"), writer="codex",
            provider="codex", kind="update", reason="type 변경",
            base_version=record["version"], base_hash=record["content_hash"])
        report = self.gateway.validate_candidate(submitted["candidate_id"])
        self.assertTrue(any("supersede" in p for p in report["problems"]))

    def test_note_id_must_match_frontmatter(self):
        content = note_text("a-concept")
        submitted = self.gateway.submit_candidate(
            content, writer="codex", provider="codex", kind="new",
            reason="x", base_version=0, base_hash="")
        with self.gateway.ledger.connect() as conn:
            conn.execute("UPDATE knowledge_candidates SET note_id='other' "
                         "WHERE candidate_id=?", (submitted["candidate_id"],))
            conn.commit()
        report = self.gateway.validate_candidate(submitted["candidate_id"])
        self.assertTrue(any("note_id" in p for p in report["problems"]))


class SupersedeTest(KnowledgeCase):
    def test_supersede_keeps_the_page(self):
        """대체된 것도 이력이다. 지우지 않는다 (§18)."""
        self.canonical("old-concept")
        self.canonical("new-concept")
        self.gateway.supersede("old-concept", by="new-concept", writer="claude",
                               provider="claude", reason="근거가 바뀌었다")
        record = self.gateway.read("old-concept")
        self.assertEqual(record["status"], "superseded")
        self.assertTrue((self.vault_path / "wiki/concepts/old-concept.md").exists())
        self.assertIn("## Superseded Claims", record["content"])

    def test_supersede_requires_existing_target(self):
        self.canonical("old-concept")
        with self.assertRaises(KnowledgeUnavailable):
            self.gateway.supersede("old-concept", by="missing", writer="codex",
                                   provider="codex", reason="x")


class LinkTest(KnowledgeCase):
    def test_link_goes_through_candidate(self):
        """link 는 내용 변경이다. 직접 쓰지 않는다."""
        self.canonical("a-concept")
        self.canonical("b-concept")
        submitted = self.gateway.link("a-concept", "b-concept", writer="codex",
                                      provider="codex", reason="관련")
        self.assertEqual(submitted["status"], "CANDIDATE")
        self.assertEqual(self.gateway.related("a-concept")["links"], [])
        self.gateway.promote(submitted["candidate_id"])
        self.assertEqual(self.gateway.related("a-concept")["links"],
                         ["b-concept"])
        self.assertEqual(self.gateway.related("b-concept")["backlinks"],
                         ["a-concept"])

    def test_link_to_missing_note_is_refused(self):
        self.canonical("a-concept")
        with self.assertRaises(KnowledgeUnavailable):
            self.gateway.link("a-concept", "nope", writer="codex",
                              provider="codex")

    def test_duplicate_link_is_a_noop(self):
        self.canonical("a-concept")
        self.canonical("b-concept")
        self.gateway.promote(self.gateway.link(
            "a-concept", "b-concept", writer="codex",
            provider="codex")["candidate_id"])
        again = self.gateway.link("a-concept", "b-concept", writer="codex",
                                  provider="codex")
        self.assertTrue(again["already"])


class IndexTest(KnowledgeCase):
    def test_index_file_lists_every_note(self):
        self.canonical("a-concept")
        self.canonical("d-one", type="decision")
        text = (self.vault_path / "wiki/index.md").read_text(encoding="utf-8")
        self.assertIn("[[a-concept]]", text)
        self.assertIn("[[d-one]]", text)
        self.assertIn("## decision", text)

    def test_log_is_append_only(self):
        """과거 entry 를 다시 쓰지 않는다 (§62)."""
        before = (self.vault_path / "wiki/log.md").read_text(encoding="utf-8")
        self.canonical("a-concept")
        after = (self.vault_path / "wiki/log.md").read_text(encoding="utf-8")
        self.assertTrue(after.startswith(before))
        self.assertGreater(len(after), len(before))

    def test_log_entries_are_parseable(self):
        self.canonical("a-concept")
        text = (self.vault_path / "wiki/log.md").read_text(encoding="utf-8")
        entries = [line for line in text.splitlines()
                   if line.startswith("## [")]
        self.assertTrue(entries)
        for line in entries:
            self.assertRegex(line, r"^## \[\d{4}-\d{2}-\d{2}\] \w[\w-]* \| ")


class RevisionTest(KnowledgeCase):
    def test_revision_lineage_is_preserved(self):
        """§57 — 누가 어떤 version 에서 무엇으로 바꿨는지 남는다."""
        self.canonical("a-concept")
        record = self.gateway.read("a-concept")
        submitted = self.gateway.submit_candidate(
            note_text("a-concept", claims=["두 번째 주장이 추가되었다."]),
            writer="claude", provider="claude", kind="correction",
            reason="독립 검증에서 발견", base_version=record["version"],
            base_hash=record["content_hash"])
        self.gateway.promote(submitted["candidate_id"])
        revisions = self.gateway.revisions("a-concept")
        self.assertEqual([r["version"] for r in revisions], [1, 2])
        second = revisions[1]
        self.assertEqual(second["previous_version"], 1)
        self.assertEqual(second["previous_hash"], record["content_hash"])
        self.assertEqual(second["provider"], "claude")
        self.assertEqual(second["operation"], "correction")
        self.assertEqual(second["company_session_id"], "cs_test")
        self.assertEqual(second["candidate_id"], submitted["candidate_id"])


class RebuildTest(KnowledgeCase):
    def test_ledger_can_be_rebuilt_from_vault(self):
        """ledger 를 잃어도 canonical 지식은 Markdown 에 남아 있다."""
        self.canonical("a-concept")
        with self.gateway.ledger.connect() as conn:
            conn.execute("DELETE FROM knowledge_notes")
            conn.execute("DELETE FROM knowledge_revisions")
            conn.commit()
        result = self.gateway.reindex_from_vault()
        self.assertIn("a-concept", result["adopted"])
        self.assertEqual(self.gateway.read("a-concept")["version"], 1)

    def test_rebuild_does_not_claim_history(self):
        self.canonical("a-concept")
        with self.gateway.ledger.connect() as conn:
            conn.execute("DELETE FROM knowledge_notes")
            conn.execute("DELETE FROM knowledge_revisions")
            conn.commit()
        self.gateway.reindex_from_vault()
        revisions = self.gateway.revisions("a-concept")
        self.assertEqual(len(revisions), 1)
        self.assertEqual(revisions[0]["operation"], "rebuild")


class SchemaAdapterTest(KnowledgeCase):
    def test_canonical_schema_is_single_truth(self):
        """AGENTS.md 와 CLAUDE.md 는 규칙을 담지 않고 가리킨다 (§1)."""
        schema_text = (self.vault_path / "_system/WIKI_SCHEMA.md").read_text(
            encoding="utf-8")
        for name in ("AGENTS.md", "CLAUDE.md"):
            adapter = (self.vault_path / "_system" / name).read_text(
                encoding="utf-8")
            self.assertIn("_system/WIKI_SCHEMA.md", adapter)
            self.assertLess(len(adapter), len(schema_text) / 3,
                            f"{name} 가 얇은 adapter 가 아니다")

    def test_every_page_type_has_a_directory(self):
        for page_type in schema.PAGE_TYPES:
            self.assertIn(page_type, schema.PAGE_DIRECTORIES)


if __name__ == "__main__":
    unittest.main()


class SessionLineageTest(KnowledgeCase):
    """revision 은 어느 Company Session 에서 쓰였는지 남긴다 (§57)."""

    def test_explicit_session_is_respected(self):
        self.canonical("a-concept")
        self.assertEqual(self.gateway.revisions("a-concept")[0]
                         ["company_session_id"], "cs_test")

    def test_active_session_is_found_read_only(self):
        with self.gateway.ledger.connect() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS company_sessions ("
                "company_session_id TEXT PRIMARY KEY, goal_id INTEGER,"
                "goal TEXT, status TEXT, state_version INTEGER,"
                "created_at TEXT, updated_at TEXT)")
            conn.execute("INSERT OR REPLACE INTO company_sessions VALUES"
                         "('cs_active',NULL,'g','ACTIVE',1,'t','t')")
            conn.commit()
        self.assertEqual(self.gateway.active_company_session(), "cs_active")

    def test_missing_session_table_is_not_an_error(self):
        """세션을 못 찾아도 write 가 실패하지 않는다."""
        import tempfile
        from pathlib import Path

        from knowledge.gateway import Gateway
        with tempfile.TemporaryDirectory() as temp:
            gateway = Gateway(self.gateway.root, vault=self.vault_path,
                              db_path=Path(temp) / "empty.db")
            self.assertIsNone(gateway.active_company_session())


class EvidenceListingTest(KnowledgeCase):
    """`evidence` 는 읽기 전용 조회다 (§27 의 Wiki → Evidence 연결용)."""

    def test_listing_is_empty_without_company_evidence(self):
        self.assertEqual(self.gateway.company_evidence(), [])

    def test_listing_returns_recorded_evidence(self):
        with self.gateway.ledger.connect() as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS company_artifacts ("
                "artifact_id TEXT PRIMARY KEY, company_session_id TEXT,"
                "task_id INTEGER, path TEXT, sha256 TEXT, kind TEXT,"
                "provider TEXT, created_at TEXT)")
            conn.execute(
                "CREATE TABLE IF NOT EXISTS company_evidence_provenance ("
                "evidence_id TEXT PRIMARY KEY, company_session_id TEXT,"
                "task_id INTEGER, run_id TEXT, provider TEXT, model TEXT,"
                "producer TEXT, artifact_id TEXT, artifact_hash TEXT,"
                "git_commit TEXT, created_at TEXT, validator TEXT, status TEXT)")
            conn.execute("INSERT INTO company_artifacts VALUES"
                         "('a1','cs_test',NULL,'README.md','h','evidence',"
                         "'codex','t')")
            conn.execute("INSERT INTO company_evidence_provenance VALUES"
                         "('ev_1','cs_test',NULL,NULL,'codex',NULL,'codex-root',"
                         "'a1','h','abc','t',NULL,'VERIFIED')")
            conn.commit()
        rows = self.gateway.company_evidence()
        self.assertEqual(rows[0]["evidence_id"], "ev_1")
        self.assertEqual(rows[0]["path"], "README.md")

    def test_listing_does_not_write(self):
        before = self.gateway.company_evidence()
        self.gateway.company_evidence()
        self.assertEqual(before, self.gateway.company_evidence())
