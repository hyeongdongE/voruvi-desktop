"""Knowledge E2E — K1..K6.

    K1  source ingest         Raw Source → Summary → Concept → Index → Log
    K2  incremental update    두 번째 source 가 기존 concept page 를 갱신한다
    K3  contradiction         충돌이 surface 된다. silent overwrite 없음
    K4  query                 index → Wiki → selective source
    K5  query write-back      재사용 가치 있는 것만 후보로
    K6  lint                  orphan / broken link / missing source / conflict / duplicate
"""

import unittest

from knowledge import ingest as ingest_mod
from knowledge import lint as lint_mod
from knowledge import query as query_mod
from knowledge.errors import DuplicateSource, SecretDetected
from tests.knowledge_fixtures import KnowledgeCase, note_text

POLICY_SOURCE = """# Provider Policy Audit

AI Company 는 Codex 를 primary worker 로 쓰고 Claude 는 scarce verifier 다.
HIGH risk 자체는 Claude 호출 조건이 아니다. Gate 결정이 독립 검증을 요구할 때만 부른다.
Evidence 는 provider output 을 결정론적으로 검증한 뒤에만 accept 된다.
"""

PROFILE_SOURCE = """# Execution Profiles

Codex 는 ExecutionProfile 로 실행 강도를 정하고 STANDARD_IMPLEMENTATION 이 기본이다.
CHEAP_EXPLORATION 은 repo.analyze 처럼 읽기만 하는 역할에 쓴다.
Provider independence 는 Role 과 Risk 를 provider 이름에서 분리한다는 뜻이다.
"""

CONTRA_SOURCE = """# Routing Revision Proposal

HIGH 작업은 항상 Claude 독립 검증이 필요하다. 모든 HIGH risk task 는 반드시 Claude 를 호출한다.
"""


class IngestTest(KnowledgeCase):
    """K1"""

    def ingest(self, name, text, **kwargs):
        return ingest_mod.ingest(self.gateway, self.write_source(name, text),
                                 writer="codex", provider="codex", **kwargs)

    def test_ingest_creates_summary_index_and_log(self):
        before = (self.vault_path / "wiki/log.md").read_text(encoding="utf-8")
        result = self.ingest("policy.md", POLICY_SOURCE, origin="audit")
        self.assertTrue(result.source_id)
        self.assertIn(result.summary_note, result.created)

        record = self.gateway.read(result.summary_note)
        self.assertEqual(record["type"], "source-summary")
        self.assertEqual(record["sources"], [f"source:{result.source_id}"])

        index = (self.vault_path / "wiki/index.md").read_text(encoding="utf-8")
        self.assertIn(f"[[{result.summary_note}]]", index)

        log = (self.vault_path / "wiki/log.md").read_text(encoding="utf-8")
        self.assertTrue(log.startswith(before))
        self.assertIn("ingest | policy.md", log)

    def test_source_is_immutable_after_ingest(self):
        """§19 — LLM 이 원본을 '더 보기 좋게' 고칠 수 없다."""
        result = self.ingest("policy.md", POLICY_SOURCE)
        stored = self.vault_path / result.source_path
        self.assertTrue(stored.is_file())
        self.assertEqual(stored.stat().st_mode & 0o222, 0)

    def test_manifest_records_provenance(self):
        result = self.ingest("policy.md", POLICY_SOURCE, origin="audit note")
        manifest = (self.vault_path / "_system/manifests/sources.jsonl"
                    ).read_text(encoding="utf-8")
        self.assertIn(result.source_id, manifest)
        self.assertIn(result.content_hash, manifest)
        self.assertIn("audit note", manifest)

    def test_same_content_is_not_ingested_twice(self):
        self.ingest("policy.md", POLICY_SOURCE)
        with self.assertRaises(DuplicateSource):
            self.ingest("policy-copy.md", POLICY_SOURCE)

    def test_inbox_file_is_consumed(self):
        path = self.gateway.vault.layout.inbox / "note.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(POLICY_SOURCE, encoding="utf-8")
        ingest_mod.ingest(self.gateway, path, writer="codex", provider="codex")
        self.assertFalse(path.exists())

    def test_secret_source_is_refused(self):
        with self.assertRaises(SecretDetected):
            self.ingest("leak.md",
                        "# Leak\n\ntoken: ghp_0123456789abcdefghij0123\n")

    def test_binary_source_records_provenance_only(self):
        path = self.write_source("diagram.png", "not really a png")
        result = ingest_mod.ingest(self.gateway, path, writer="codex",
                                   provider="codex")
        self.assertEqual(result.source_type, "image")
        self.assertTrue(result.source_path.startswith("raw/assets/"))
        self.assertEqual(result.claims, [])

    def test_extraction_is_deterministic(self):
        first = ingest_mod.extract_claims(POLICY_SOURCE)
        second = ingest_mod.extract_claims(POLICY_SOURCE)
        self.assertEqual(first, second)

    def test_headings_are_not_claims(self):
        claims = ingest_mod.extract_claims(POLICY_SOURCE)
        self.assertNotIn("Provider Policy Audit", claims)


class IncrementalTest(KnowledgeCase):
    """K2 — 두 번째 source 가 별도 요약만 쌓지 않는다."""

    def setUp(self):
        super().setUp()
        self.canonical("provider-independence", claims=[
            "Codex 는 primary worker 이고 Claude 는 scarce independent verifier 다.",
            "Role 과 Risk 는 provider 이름과 분리되어 정의된다.",
        ])

    def ingest(self, name, text):
        return ingest_mod.ingest(self.gateway, self.write_source(name, text),
                                 writer="codex", provider="codex")

    def test_existing_concept_page_is_updated(self):
        result = self.ingest("profiles.md", PROFILE_SOURCE)
        self.assertIn("provider-independence", result.updated)
        record = self.gateway.read("provider-independence")
        self.assertEqual(record["version"], 2)
        self.assertIn(f"source:{result.source_id}", record["sources"])
        self.assertIn(result.summary_note, record["content"])

    def test_original_claims_are_not_deleted(self):
        """§18 — 새 source 가 왔다고 기존 내용을 지우지 않는다."""
        self.ingest("profiles.md", PROFILE_SOURCE)
        content = self.gateway.read("provider-independence")["content"]
        self.assertIn("scarce independent verifier", content)
        self.assertIn("Role 과 Risk", content)

    def test_unrelated_source_does_not_touch_the_page(self):
        result = self.ingest("kitchen.md",
                             "# Lunch\n\n오늘 점심은 김치찌개와 계란말이였다.\n")
        self.assertNotIn("provider-independence", result.updated)
        self.assertEqual(self.gateway.read("provider-independence")["version"], 1)

    def test_resaying_the_same_thing_is_skipped(self):
        """정보 변화가 없는 page 는 갱신하지 않는다 (§28 후단)."""
        same = ("# Restatement\n\n"
                "Codex 는 primary worker 이고 Claude 는 scarce independent "
                "verifier 다. Role 과 Risk 는 provider 이름과 분리되어 정의된다.\n")
        result = self.ingest("restate.md", same)
        self.assertNotIn("provider-independence", result.updated)
        self.assertTrue(any(s.get("note_id") == "provider-independence"
                            for s in result.skipped))


class ContradictionTest(KnowledgeCase):
    """K3"""

    def setUp(self):
        super().setUp()
        ingest_mod.ingest(self.gateway,
                          self.write_source("policy.md", POLICY_SOURCE),
                          writer="codex", provider="codex")

    def test_conflicting_source_surfaces_a_conflict(self):
        result = ingest_mod.ingest(
            self.gateway, self.write_source("revision.md", CONTRA_SOURCE),
            writer="claude", provider="claude")
        self.assertTrue(result.conflicts)
        self.assertEqual(result.conflicts[0]["kind"], "KNOWLEDGE_CONFLICT")
        kinds = [c["kind"] for c in self.gateway.conflicts()]
        self.assertIn("KNOWLEDGE_CONFLICT", kinds)

    def test_source_record_still_lands(self):
        """§18 — 기존 synthesis 를 challenge 하는 source 도 Vault 에 들어온다."""
        result = ingest_mod.ingest(
            self.gateway, self.write_source("revision.md", CONTRA_SOURCE),
            writer="claude", provider="claude")
        self.assertIn(result.summary_note, result.created)

    def test_nothing_was_overwritten(self):
        before = self.gateway.read("src-policy")["content_hash"]
        ingest_mod.ingest(self.gateway,
                          self.write_source("revision.md", CONTRA_SOURCE),
                          writer="claude", provider="claude")
        self.assertEqual(self.gateway.read("src-policy")["content_hash"], before)


class QueryTest(KnowledgeCase):
    """K4, K5"""

    def setUp(self):
        super().setUp()
        self.result = ingest_mod.ingest(
            self.gateway, self.write_source("policy.md", POLICY_SOURCE),
            writer="codex", provider="codex")
        self.canonical("provider-independence", claims=[
            "Codex 는 primary worker 이고 Claude 는 scarce independent verifier 다.",
            "HIGH risk 자체는 Claude 호출 조건이 아니다.",
        ], sources=[f"source:{self.result.source_id}"])

    def test_route_is_index_then_wiki(self):
        answer = query_mod.query(self.gateway, "HIGH risk 와 Claude 호출 조건")
        self.assertEqual(answer.route[:2], ["index", "wiki"])
        self.assertTrue(answer.pages)
        self.assertNotIn("source", answer.route)

    def test_sources_expand_only_when_asked(self):
        answer = query_mod.query(self.gateway, "HIGH risk 와 Claude 호출 조건",
                                 verify_sources=True)
        self.assertIn("source", answer.route)
        expanded = [s for s in answer.sources if s["expanded"]]
        self.assertTrue(expanded)
        self.assertTrue(any("raw/sources/" in s.get("path", "")
                            for s in expanded))

    def test_budget_is_respected(self):
        answer = query_mod.query(self.gateway, "provider", budget_bytes=200)
        self.assertLessEqual(answer.bytes, 200)

    def test_pages_carry_version_for_writeback(self):
        answer = query_mod.query(self.gateway, "independent verification")
        for page in answer.pages:
            self.assertIn("version", page)
            self.assertIn("content_hash", page)

    def test_single_page_answer_is_not_written_back(self):
        """K5 — 일회성 답은 저장하지 않는다 (§32)."""
        answer = query_mod.query(self.gateway, "provider-independence",
                                 limit=1)
        self.assertFalse(answer.writeback["suggest"])

    def test_multi_page_connection_is_a_candidate(self):
        answer = query_mod.query(
            self.gateway, "HIGH risk 와 Claude 호출 조건")
        self.assertGreaterEqual(len(answer.pages), 2)
        self.assertTrue(answer.writeback["suggest"])
        self.assertEqual(answer.writeback["proposed_type"], "synthesis")

    def test_covered_connection_is_not_suggested_again(self):
        answer = query_mod.query(
            self.gateway, "HIGH risk 와 Claude 호출 조건")
        links = "\n".join(f"- [[{note_id}]]"
                          for note_id in answer.writeback["proposed_links"])
        self.canonical(
            "synth-routing", type="synthesis",
            content=note_text(
                "synth-routing", type="synthesis",
                claims=["두 page 를 엮으면 HIGH 와 독립 검증의 관계가 드러난다."],
                sources=answer.writeback["proposed_sources"] or ["repo:README.md"],
                extra_body=f"## Related\n\n{links}\n"))
        again = query_mod.query(
            self.gateway, "HIGH risk 와 Claude 호출 조건")
        self.assertFalse(again.writeback["suggest"])
        self.assertIn("synth-routing", again.writeback["covered_by"])


class LintTest(KnowledgeCase):
    """K6"""

    def axes(self, report, axis):
        return [f for f in report.to_dict()["findings"] if f["axis"] == axis]

    def test_clean_vault_has_no_errors(self):
        self.canonical("a-concept")
        self.canonical("b-concept")
        self.gateway.promote(self.gateway.link(
            "a-concept", "b-concept", writer="codex",
            provider="codex")["candidate_id"])
        report = lint_mod.lint(self.gateway, axes=("links", "index", "schema"))
        errors = [f for f in report.to_dict()["findings"]
                  if f["severity"] == "error"]
        self.assertEqual(errors, [], errors)

    def test_broken_link_is_found(self):
        self.canonical("a-concept",
                       extra_body="## Related\n\n- [[nope-missing]]\n")
        report = lint_mod.lint(self.gateway, axes=("links",))
        self.assertTrue(any("broken link" in f["detail"]
                            for f in self.axes(report, "links")))

    def test_orphan_is_found(self):
        self.canonical("lonely-concept")
        report = lint_mod.lint(self.gateway, axes=("links",))
        self.assertTrue(any("orphan" in f["detail"]
                            for f in self.axes(report, "links")))

    def test_missing_index_entry_is_found(self):
        self.canonical("a-concept")
        self.gateway.vault.atomic_write("wiki/index.md", "# Index\n")
        report = lint_mod.lint(self.gateway, axes=("index",))
        self.assertTrue(any("index.md 에 항목이 없다" in f["detail"]
                            for f in self.axes(report, "index")))

    def test_index_pointing_at_missing_page_is_found(self):
        self.gateway.vault.atomic_write(
            "wiki/index.md", "# Index\n\n- [[ghost-page]] — 없는 page\n")
        report = lint_mod.lint(self.gateway, axes=("index",))
        self.assertTrue(any("없는 page" in f["detail"]
                            for f in self.axes(report, "index")))

    def test_sourceless_claim_is_found(self):
        """canonical 이 된 뒤 source 참조가 사라진 경우를 잡는다."""
        self.canonical("a-concept")
        path = self.vault_path / "wiki/concepts/a-concept.md"
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace("sources:\n  - repo:README.md\n", ""),
                        encoding="utf-8")
        report = lint_mod.lint(self.gateway, axes=("provenance",))
        self.assertTrue(any("source 가 없다" in f["detail"]
                            for f in self.axes(report, "provenance")))

    def test_unresolved_conflict_is_found(self):
        self.canonical("review-routing",
                       claims=["HIGH risk 자체는 Claude 호출 조건이 아니다."])
        submitted = self.gateway.submit_candidate(
            note_text("routing-revision",
                      claims=["모든 HIGH risk task 는 반드시 Claude 를 호출한다."]),
            writer="claude", provider="claude", kind="new", reason="x",
            base_version=0, base_hash="")
        self.gateway.validate_candidate(submitted["candidate_id"])
        report = lint_mod.lint(self.gateway, axes=("contradictions",))
        self.assertTrue(self.axes(report, "contradictions"))

    def test_duplicate_page_is_found(self):
        self.canonical("a-concept")
        duplicate = note_text("a-concept").replace("a-concept", "a-copy")
        self.gateway.commit(duplicate, base_version=0, base_hash="",
                            writer="codex", provider="codex", operation="new")
        report = lint_mod.lint(self.gateway, axes=("duplicates",))
        self.assertTrue(self.axes(report, "duplicates"))

    def test_external_edit_is_found(self):
        self.canonical("a-concept")
        path = self.vault_path / "wiki/concepts/a-concept.md"
        path.write_text(path.read_text(encoding="utf-8") + "\n손으로 덧붙였다.\n",
                        encoding="utf-8")
        report = lint_mod.lint(self.gateway, axes=("external",))
        self.assertTrue(any("EXTERNAL_EDIT_DETECTED" in f["detail"]
                            for f in self.axes(report, "external")))

    def test_open_question_is_reported_as_a_gap(self):
        """§34 — 자료로 해결되지 않은 것을 표시한다. web search 는 하지 않는다."""
        self.canonical("q-headless", type="question", sources=[],
                       content=note_text("q-headless", type="question",
                                         sources=[]))
        report = lint_mod.lint(self.gateway, axes=("gaps",))
        self.assertTrue(any("Open Question" in f["detail"]
                            for f in self.axes(report, "gaps")))

    def test_lint_does_not_modify_the_vault(self):
        """보고만 한다. 자동 destructive correction 을 하지 않는다 (§33)."""
        self.canonical("a-concept",
                       extra_body="## Related\n\n- [[nope-missing]]\n")
        path = self.vault_path / "wiki/concepts/a-concept.md"
        before = path.read_text(encoding="utf-8")
        lint_mod.lint(self.gateway)
        self.assertEqual(path.read_text(encoding="utf-8"), before)

    def test_targeted_lint_only_checks_given_notes(self):
        self.canonical("a-concept",
                       extra_body="## Related\n\n- [[nope-missing]]\n")
        self.canonical("b-concept")
        report = lint_mod.lint(self.gateway, axes=("links",),
                               note_ids=("b-concept",))
        self.assertEqual(report.checked["notes"], 1)
        self.assertFalse(any(f["note_id"] == "a-concept"
                             for f in report.to_dict()["findings"]))

    def test_every_axis_runs(self):
        self.canonical("a-concept")
        for axis in lint_mod.AXES:
            with self.subTest(axis=axis):
                lint_mod.lint(self.gateway, axes=(axis,))


class ExternalEditTest(KnowledgeCase):
    """§14 — 사람의 Obsidian 편집은 provider 변경보다 높다."""

    def test_provider_write_is_refused_after_external_edit(self):
        from knowledge.errors import ExternalEdit
        self.canonical("a-concept")
        record = self.gateway.read("a-concept")
        path = self.vault_path / "wiki/concepts/a-concept.md"
        path.write_text(path.read_text(encoding="utf-8")
                        + "\n사람이 손으로 덧붙인 문장이다.\n", encoding="utf-8")
        with self.assertRaises(ExternalEdit):
            self.gateway.commit(
                note_text("a-concept", claims=["provider 가 쓴 결론이다."]),
                base_version=record["version"],
                base_hash=record["content_hash"], writer="codex",
                provider="codex", operation="update")
        self.assertIn("사람이 손으로", path.read_text(encoding="utf-8"))

    def test_read_reports_and_records_external_edit(self):
        self.canonical("a-concept")
        path = self.vault_path / "wiki/concepts/a-concept.md"
        path.write_text(path.read_text(encoding="utf-8") + "\n손 편집.\n",
                        encoding="utf-8")
        record = self.gateway.read("a-concept")
        self.assertTrue(record["external_edit"])
        self.assertIn("EXTERNAL_EDIT_DETECTED",
                      [c["kind"] for c in self.gateway.conflicts()])

    def test_reconcile_accepts_human_revision(self):
        self.canonical("a-concept")
        path = self.vault_path / "wiki/concepts/a-concept.md"
        path.write_text(path.read_text(encoding="utf-8")
                        + "\n사람이 정리한 결론이다.\n", encoding="utf-8")
        result = self.gateway.reconcile("a-concept")
        self.assertTrue(result["changed"])
        self.assertEqual(result["version"], 2)
        revisions = self.gateway.revisions("a-concept")
        self.assertEqual(revisions[-1]["operation"], "external-edit")
        self.assertEqual(revisions[-1]["writer"], "human")
        self.assertIsNone(revisions[-1]["provider"])
        self.assertIn("사람이 정리한 결론",
                      self.gateway.read("a-concept")["content"])
        self.assertEqual(self.gateway.conflicts(), [])

    def test_reconcile_without_change_is_a_noop(self):
        self.canonical("a-concept")
        result = self.gateway.reconcile("a-concept")
        self.assertFalse(result["changed"])

    def test_untracked_vault_file_is_not_clobbered(self):
        from knowledge.errors import ExternalEdit
        self.gateway.vault.atomic_write(
            "wiki/concepts/hand-made.md",
            note_text("hand-made", status="canonical"))
        with self.assertRaises(ExternalEdit):
            self.gateway.commit(note_text("hand-made", claims=["기계 결론."]),
                                base_version=0, base_hash="", writer="codex",
                                provider="codex", operation="new")


class AtomicWriteTest(KnowledgeCase):
    """§13, §50 — 중간 쓰기 상태를 아무도 읽지 않는다."""

    def test_no_temp_file_survives_a_commit(self):
        self.canonical("a-concept")
        leftovers = [p.name for p in
                     (self.vault_path / "wiki/concepts").iterdir()
                     if p.name.endswith(".tmp")]
        self.assertEqual(leftovers, [])

    def test_failed_write_leaves_no_partial_file(self):
        from knowledge.errors import WriteConflict
        self.canonical("a-concept")
        before = (self.vault_path / "wiki/concepts/a-concept.md").read_text(
            encoding="utf-8")
        with self.assertRaises(WriteConflict):
            self.gateway.commit(note_text("a-concept", claims=["다른 결론."]),
                                base_version=99, base_hash="x" * 64,
                                writer="codex", provider="codex",
                                operation="update")
        self.assertEqual(
            (self.vault_path / "wiki/concepts/a-concept.md").read_text(
                encoding="utf-8"), before)
        leftovers = [p.name for p in
                     (self.vault_path / "wiki/concepts").iterdir()
                     if p.name.endswith(".tmp")]
        self.assertEqual(leftovers, [])

    def test_temp_file_shares_the_target_directory(self):
        """다른 파일시스템에 만들면 `os.replace` 가 atomic rename 이 아니다."""
        digest, temp = self.gateway.vault.stage("wiki/concepts/x.md", "body")
        try:
            from pathlib import Path
            self.assertEqual(Path(temp).parent,
                             self.vault_path / "wiki" / "concepts")
            self.assertTrue(digest)
        finally:
            self.gateway.vault.discard_staged(temp)


if __name__ == "__main__":
    unittest.main()


class ConflictResolutionTest(KnowledgeCase):
    """해소할 수 없는 queue 는 queue 가 아니다 (§17)."""

    def open_conflict(self):
        """WRITE_CONFLICT 하나를 실제 경합으로 만든다."""
        from knowledge.errors import WriteConflict
        self.canonical("contested")
        record = self.gateway.read("contested")
        first = self.gateway.submit_candidate(
            note_text("contested", claims=["첫 결론이다."]), writer="codex",
            provider="codex", kind="update", reason="a",
            base_version=record["version"], base_hash=record["content_hash"])
        second = self.gateway.submit_candidate(
            note_text("contested", claims=["둘째 결론이다."]), writer="claude",
            provider="claude", kind="update", reason="b",
            base_version=record["version"], base_hash=record["content_hash"])
        self.gateway.promote(first["candidate_id"])
        with self.assertRaises(WriteConflict):
            self.gateway.promote(second["candidate_id"])
        return self.gateway.conflicts()

    def test_resolve_closes_one_conflict(self):
        opened = self.open_conflict()
        self.assertTrue(opened)
        result = self.gateway.resolve_conflict(opened[0]["conflict_id"],
                                               resolution="사람이 확인했다")
        self.assertEqual(result["status"], "RESOLVED")
        remaining = [c["conflict_id"] for c in self.gateway.conflicts()]
        self.assertNotIn(opened[0]["conflict_id"], remaining)

    def test_resolve_requires_a_reason(self):
        opened = self.open_conflict()
        with self.assertRaises(ValueError):
            self.gateway.resolve_conflict(opened[0]["conflict_id"],
                                          resolution="  ")

    def test_resolve_does_not_touch_the_note(self):
        """닫는 것은 report 다. 지식이 아니다."""
        opened = self.open_conflict()
        before = self.gateway.read("contested")
        self.gateway.resolve_conflict(opened[0]["conflict_id"], resolution="확인")
        after = self.gateway.read("contested")
        self.assertEqual(before["content_hash"], after["content_hash"])
        self.assertEqual(before["version"], after["version"])

    def test_recheck_closes_stale_write_conflicts(self):
        """기록된 base 보다 note 가 앞서면 그 경합은 지나간 일이다."""
        self.canonical("contested")
        record = self.gateway.read("contested")
        stale = self.gateway.submit_candidate(
            note_text("contested", claims=["뒤늦은 결론이다."]), writer="claude",
            provider="claude", kind="update", reason="b",
            base_version=record["version"], base_hash=record["content_hash"])
        winner = self.gateway.submit_candidate(
            note_text("contested", claims=["먼저 온 결론이다."]), writer="codex",
            provider="codex", kind="update", reason="a",
            base_version=record["version"], base_hash=record["content_hash"])
        self.gateway.promote(winner["candidate_id"])
        from knowledge.errors import WriteConflict
        with self.assertRaises(WriteConflict):
            self.gateway.promote(stale["candidate_id"])
        self.assertTrue(self.gateway.conflicts())
        result = self.gateway.recheck_conflicts()
        self.assertTrue(result["closed"])
        self.assertEqual(result["still_open"], [])

    def test_recheck_keeps_live_knowledge_conflicts(self):
        """재현되는 것은 건드리지 않는다 — 자동 destructive correction 이 아니다."""
        self.canonical("review-routing",
                       claims=["HIGH risk 자체는 Claude 호출 조건이 아니다."])
        submitted = self.gateway.submit_candidate(
            note_text("routing-revision",
                      claims=["모든 HIGH risk task 는 반드시 Claude 를 호출한다."],
                      extra_body="## Contradictions\n\n"
                                 "- [[review-routing]] 과 갈린다.\n"),
            writer="claude", provider="claude", kind="new",
            reason="모순을 명시한다", base_version=0, base_hash="")
        self.gateway.promote(submitted["candidate_id"], accept_conflict=True)
        result = self.gateway.recheck_conflicts()
        kinds = [k["kind"] for k in result["still_open"]]
        self.assertIn("KNOWLEDGE_CONFLICT", kinds)

    def test_recheck_closes_resolved_external_edits(self):
        self.canonical("a-concept")
        path = self.vault_path / "wiki/concepts/a-concept.md"
        original = path.read_text(encoding="utf-8")
        path.write_text(original + "\n손 편집.\n", encoding="utf-8")
        self.gateway.read("a-concept")
        self.assertTrue(self.gateway.conflicts())
        path.write_text(original, encoding="utf-8", newline='')
        result = self.gateway.recheck_conflicts()
        self.assertTrue(result["closed"])
        self.assertEqual(self.gateway.conflicts(), [])

    def test_recheck_keeps_live_external_edits(self):
        self.canonical("a-concept")
        path = self.vault_path / "wiki/concepts/a-concept.md"
        path.write_text(path.read_text(encoding="utf-8") + "\n손 편집.\n",
                        encoding="utf-8")
        self.gateway.read("a-concept")
        result = self.gateway.recheck_conflicts()
        self.assertEqual([k["kind"] for k in result["still_open"]],
                         ["EXTERNAL_EDIT_DETECTED"])

    def test_missing_conflict_is_a_typed_error(self):
        from knowledge.errors import KnowledgeUnavailable
        with self.assertRaises(KnowledgeUnavailable):
            self.gateway.resolve_conflict("kc_nope", resolution="x")


class SyncTransportLintTest(KnowledgeCase):
    """전송 계층이 Vault 에 남긴 것을 드러낸다.

    Syncthing 을 transport 로 붙이면서 생긴 사각이다 — 충돌 사본과 다른
    장치가 만든 파일은 ledger 에 없으므로 다른 모든 축이 지나친다.
    """

    def axis(self, report):
        return [f for f in report.to_dict()["findings"] if f["axis"] == "sync"]

    def test_clean_vault_has_no_sync_findings(self):
        self.canonical("a-concept")
        self.assertEqual(self.axis(lint_mod.lint(self.gateway, axes=("sync",))),
                         [])

    def test_sync_conflict_copy_is_an_error(self):
        self.canonical("a-concept")
        source = self.vault_path / "wiki/concepts/a-concept.md"
        copy = source.with_name(
            "a-concept.sync-conflict-20260922-120000-ABCDEFG.md")
        copy.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
        findings = self.axis(lint_mod.lint(self.gateway, axes=("sync",)))
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["severity"], "error")
        self.assertEqual(findings[0]["note_id"], "a-concept")
        self.assertIn("sync-conflict", findings[0]["detail"])

    def test_conflict_copy_is_never_deleted(self):
        """§13 — 사람이 쓴 내용이다. lint 는 보고만 한다."""
        self.canonical("a-concept")
        source = self.vault_path / "wiki/concepts/a-concept.md"
        copy = source.with_name(
            "a-concept.sync-conflict-20260922-120000-ABCDEFG.md")
        copy.write_text("고유한 내용", encoding="utf-8")
        lint_mod.lint(self.gateway)
        self.assertTrue(copy.is_file())
        self.assertEqual(copy.read_text(encoding="utf-8"), "고유한 내용")

    def test_foreign_wiki_file_is_a_warning(self):
        """다른 장치가 만든 note 는 canonical 이 아니다."""
        self.canonical("a-concept")
        (self.vault_path / "wiki/concepts/from-windows.md").write_text(
            "# From Windows\n\n사람이 Obsidian 에서 만들었다.\n", encoding="utf-8")
        findings = self.axis(lint_mod.lint(self.gateway, axes=("sync",)))
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["severity"], "warning")
        self.assertIn("ledger 에 없는", findings[0]["detail"])

    def test_generated_files_are_not_foreign(self):
        """index.md 와 log.md 는 ledger 에 없는 것이 정상이다."""
        self.canonical("a-concept")
        self.assertTrue((self.vault_path / "wiki/index.md").is_file())
        self.assertTrue((self.vault_path / "wiki/log.md").is_file())
        self.assertEqual(self.axis(lint_mod.lint(self.gateway, axes=("sync",))),
                         [])

    def test_syncthing_own_artifacts_are_not_reported(self):
        self.canonical("a-concept")
        for name in (".stfolder", ".stversions"):
            (self.vault_path / name).mkdir(exist_ok=True)
        (self.vault_path / ".stversions" / "old.md").write_text(
            "옛 판", encoding="utf-8")
        (self.vault_path / ".stignore").write_text(".obsidian\n",
                                                   encoding="utf-8")
        self.assertEqual(self.axis(lint_mod.lint(self.gateway, axes=("sync",))),
                         [])

    def test_raw_inbox_files_are_not_reported(self):
        """사람 입력의 정상 경로다 — 경고하지 않는다."""
        self.canonical("a-concept")
        inbox = self.vault_path / "raw/inbox/human-notes"
        inbox.mkdir(parents=True, exist_ok=True)
        (inbox / "thought.md").write_text("생각", encoding="utf-8")
        self.assertEqual(self.axis(lint_mod.lint(self.gateway, axes=("sync",))),
                         [])

    def test_sync_axis_is_skipped_for_targeted_lint(self):
        """note 를 지정한 lint 는 Vault 전체를 훑지 않는다."""
        self.canonical("a-concept")
        source = self.vault_path / "wiki/concepts/a-concept.md"
        source.with_name("a-concept.sync-conflict-20260922-120000-A.md"
                         ).write_text("x", encoding="utf-8")
        report = lint_mod.lint(self.gateway, note_ids=("a-concept",))
        self.assertEqual(self.axis(report), [])

    def test_external_axis_and_sync_axis_see_different_things(self):
        """ledger 에 있는 note 의 변경 vs ledger 에 없는 파일."""
        self.canonical("a-concept")
        source = self.vault_path / "wiki/concepts/a-concept.md"
        source.write_text(source.read_text(encoding="utf-8") + "\n손 편집\n",
                          encoding="utf-8")
        source.with_name("a-concept.sync-conflict-20260922-120000-A.md"
                         ).write_text("다른 내용", encoding="utf-8")
        report = lint_mod.lint(self.gateway, axes=("external", "sync"))
        axes = {f["axis"] for f in report.to_dict()["findings"]}
        self.assertEqual(axes, {"external", "sync"})


class StaleSupersedesLintTest(KnowledgeCase):
    """stale 축이 link 의 **뜻**을 구분하는가.

    현재 canonical page 가 자기가 대체한 page 를 가리키는 것은 역사 관계이고
    (§18), 다른 page 가 대체된 지식에 그냥 기대는 것은 stale 이다. 둘을 같은
    경고로 내보내면 진짜 stale 이 역사 경고들 사이에 묻힌다.
    """

    def stale(self, **kwargs):
        report = lint_mod.lint(self.gateway, axes=("stale",), **kwargs)
        return [f for f in report.to_dict()["findings"] if f["axis"] == "stale"]

    def edges(self, **kwargs):
        """(가리키는 page, 가리켜진 page) 쌍으로 본다."""
        out = []
        for finding in self.stale(**kwargs):
            detail = finding["detail"]
            if "[[" not in detail:
                continue
            target = detail[detail.index("[[") + 2:detail.index("]]")]
            out.append((finding["note_id"], target))
        return sorted(out)

    def supersede(self, old: str, *, by: str) -> dict:
        return self.gateway.supersede(old, by=by, writer="codex",
                                      provider="codex",
                                      reason=f"{by} 로 대체됐다")

    def related(self, *targets: str) -> str:
        return "## Related\n\n" + "".join(f"- [[{t}]]\n" for t in targets)

    # ------------------------------------------------------------------ L1

    def test_declared_supersedes_edge_is_not_stale(self):
        """L1 — 대체한 쪽이 대체된 쪽을 가리키는 것은 정상이다."""
        self.canonical("q-old-question", type="question")
        self.canonical("decision-new", type="decision",
                       supersedes=["q-old-question"],
                       extra_body=self.related("q-old-question"))
        self.supersede("q-old-question", by="decision-new")
        self.assertEqual(self.edges(), [])

    # ------------------------------------------------------------------ L2

    def test_ordinary_link_to_superseded_page_is_still_stale(self):
        """L2 — 선언 없이 대체된 지식에 기대는 것은 여전히 경고다."""
        self.canonical("q-old-question", type="question")
        self.canonical("decision-new", type="decision",
                       extra_body=self.related("q-old-question"))
        self.supersede("q-old-question", by="decision-new")
        self.assertEqual(self.edges(),
                         [("decision-new", "q-old-question")])

    # ------------------------------------------------------------------ L3

    def test_mixed_relations_are_told_apart(self):
        """L3 — 선언한 것만 빠지고, 나머지는 남는다."""
        self.canonical("q-old-a", type="question")
        self.canonical("q-old-b", type="question")
        self.canonical("decision-new", type="decision",
                       supersedes=["q-old-a"],
                       extra_body=self.related("q-old-a", "q-old-b"))
        self.canonical("decision-other", type="decision",
                       claims=["두 번째 결정은 전송 계층 장애 경계만 정한다.",
                               "이 page 는 첫 번째 결정과 다른 범위를 다룬다."],
                       extra_body=self.related("q-old-b"))
        self.supersede("q-old-a", by="decision-new")
        self.supersede("q-old-b", by="decision-other")
        self.assertEqual(self.edges(),
                         [("decision-new", "q-old-b"),
                          ("decision-other", "q-old-b")])

    # ------------------------------------------------------------------ L4

    def test_exemption_does_not_travel_to_another_page(self):
        """L4 — 예외는 edge 하나의 것이지 superseded page 의 것이 아니다."""
        self.canonical("q-old-question", type="question")
        self.canonical("decision-new", type="decision",
                       supersedes=["q-old-question"],
                       extra_body=self.related("q-old-question"))
        self.canonical("concept-bystander",
                       extra_body=self.related("q-old-question"))
        self.supersede("q-old-question", by="decision-new")
        self.assertEqual(self.edges(),
                         [("concept-bystander", "q-old-question")])

    # ------------------------------------------------------------------ L5

    def test_multiple_declared_targets_are_all_exempt(self):
        """L5 — 하나의 결정이 여러 page 를 대체할 수 있다."""
        self.canonical("q-old-a", type="question")
        self.canonical("q-old-b", type="question")
        self.canonical("decision-new", type="decision",
                       supersedes=["q-old-a", "q-old-b"],
                       extra_body=self.related("q-old-a", "q-old-b"))
        self.supersede("q-old-a", by="decision-new")
        self.supersede("q-old-b", by="decision-new")
        self.assertEqual(self.edges(), [])

    # ------------------------------------------------------------------ L6

    def test_body_link_without_declaration_still_warns(self):
        """L6 — 본문 link 가 frontmatter 선언을 대신하지 않는다."""
        self.canonical("q-old-a", type="question")
        self.canonical("q-old-b", type="question")
        self.canonical("decision-new", type="decision",
                       supersedes=["q-old-a"],
                       extra_body=self.related("q-old-a", "q-old-b"))
        self.supersede("q-old-a", by="decision-new")
        self.supersede("q-old-b", by="decision-new")
        self.assertEqual(self.edges(),
                         [("decision-new", "q-old-b")])

    def test_declaration_without_a_link_reports_nothing_either_way(self):
        """선언만 있고 본문 link 가 없으면 stale 축이 볼 edge 자체가 없다."""
        self.canonical("q-old-question", type="question")
        self.canonical("decision-new", type="decision",
                       supersedes=["q-old-question"])
        self.supersede("q-old-question", by="decision-new")
        self.assertEqual(self.edges(), [])

    # ------------------------------------------------------------------ L7

    def test_broken_link_axis_is_unchanged(self):
        """L7 — 없는 page 를 supersedes 로 선언해도 broken link 는 그대로다."""
        self.canonical("decision-new", type="decision",
                       supersedes=["ghost-page"],
                       extra_body=self.related("ghost-page"))
        report = lint_mod.lint(self.gateway, axes=("links",))
        broken = [f for f in report.to_dict()["findings"]
                  if f["axis"] == "links" and "broken link" in f["detail"]]
        self.assertEqual([f["note_id"] for f in broken], ["decision-new"])

    # ------------------------------------------------------------------ L8

    def test_provenance_axis_is_unchanged(self):
        """L8 — 역사 edge 예외가 source 없는 주장을 덮지 않는다."""
        self.canonical("q-old-question", type="question")
        self.canonical("decision-new", type="decision",
                       supersedes=["q-old-question"],
                       extra_body=self.related("q-old-question"))
        self.supersede("q-old-question", by="decision-new")
        path = self.vault_path / "wiki/decisions/decision-new.md"
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace("sources:\n  - repo:README.md\n", "", 1),
                        encoding="utf-8")
        report = lint_mod.lint(self.gateway, axes=("provenance",))
        self.assertTrue(any(f["note_id"] == "decision-new"
                            and "source 가 없다" in f["detail"]
                            for f in report.to_dict()["findings"]))

    # ------------------------------------------------------------------ L9

    def test_sync_and_external_axes_are_unchanged(self):
        """L9 — 전송 계층 축은 이 변경을 모른다."""
        self.canonical("q-old-question", type="question")
        self.canonical("decision-new", type="decision",
                       supersedes=["q-old-question"],
                       extra_body=self.related("q-old-question"))
        self.supersede("q-old-question", by="decision-new")
        path = self.vault_path / "wiki/decisions/decision-new.md"
        path.write_text(path.read_text(encoding="utf-8") + "\n손 편집\n",
                        encoding="utf-8")
        path.with_name("decision-new.sync-conflict-20260922-120000-A.md"
                       ).write_text("다른 내용", encoding="utf-8")
        report = lint_mod.lint(self.gateway, axes=("external", "sync"))
        axes = {f["axis"] for f in report.to_dict()["findings"]}
        self.assertEqual(axes, {"external", "sync"})

    # ------------------------------------------------------------------ L10

    def test_known_production_shape_has_no_false_positive(self):
        """L10 — `decision-syncthing-transport` → `q-obsidian-headless-sync`.

        실제 Vault 를 건드리지 않고 같은 모양을 일회용 fixture 로 세운다.
        """
        self.canonical("q-obsidian-headless-sync", type="question")
        self.canonical("decision-syncthing-transport", type="decision",
                       supersedes=["q-obsidian-headless-sync"],
                       related=["q-obsidian-headless-sync"],
                       extra_body=self.related("q-obsidian-headless-sync"))
        self.supersede("q-obsidian-headless-sync",
                       by="decision-syncthing-transport")
        self.assertEqual(self.stale(), [])

    # ------------------------------------------------------- 그 밖의 불변량

    def test_targeted_lint_reaches_the_declaration(self):
        """대체된 page 하나만 lint 해도 referrer 의 선언을 읽는다."""
        self.canonical("q-old-question", type="question")
        self.canonical("decision-new", type="decision",
                       supersedes=["q-old-question"],
                       extra_body=self.related("q-old-question"))
        self.supersede("q-old-question", by="decision-new")
        self.assertEqual(self.edges(note_ids=("q-old-question",)), [])

    def test_stale_axis_does_not_modify_the_vault(self):
        """§33 — 이 축은 읽기만 한다."""
        self.canonical("q-old-question", type="question")
        self.canonical("decision-new", type="decision",
                       supersedes=["q-old-question"],
                       extra_body=self.related("q-old-question"))
        self.supersede("q-old-question", by="decision-new")
        before = {p: p.read_bytes()
                  for p in sorted(self.vault_path.rglob("*")) if p.is_file()}
        lint_mod.lint(self.gateway, axes=("stale",))
        after = {p: p.read_bytes()
                 for p in sorted(self.vault_path.rglob("*")) if p.is_file()}
        self.assertEqual(after, before)
