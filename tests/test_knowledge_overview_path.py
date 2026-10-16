"""Overview path — the documented Wiki structure must be the one in use.

`_system/WIKI_SCHEMA.md` is declared the single truth for how the Vault is
laid out. When it names a path the implementation never writes, an agent that
trusts the contract and an agent that reads the disk disagree, and the way
that disagreement ends is a second overview page.

These tests pin one canonical path and check that the initializer, the schema,
the index and the documentation all name it.
"""

from __future__ import annotations

import unittest
from pathlib import Path

from knowledge import lint as lint_mod
from knowledge import schema
from knowledge.bootstrap import OVERVIEW, initialize
from tests.knowledge_fixtures import REPO, KnowledgeCase

#: 하나뿐인 canonical overview 경로. 문서도 구현도 이것을 가리켜야 한다.
CANONICAL_OVERVIEW = "wiki/concepts/overview.md"

DOCS = (Path(REPO) / "docs/second-brain/SCHEMA.md",
        Path(REPO) / "docs/second-brain/OPERATIONS.md")


class OverviewPathTest(KnowledgeCase):
    """O1-O8"""

    def overview_row(self) -> dict:
        with self.gateway.ledger.connect() as conn:
            return dict(self.gateway.ledger.note(conn, "overview"))

    # ------------------------------------------------------------------ O1

    def test_o1_schema_and_path_for_agree(self):
        """type 이 정하는 경로가 canonical 경로다."""
        note = schema.parse(OVERVIEW.format(TODAY=schema.today()))
        self.assertEqual(schema.path_for(note), CANONICAL_OVERVIEW)

    def test_o1_documentation_names_the_path_the_code_writes(self):
        """문서가 구현이 쓰지 않는 경로를 계약으로 내세우지 않는다."""
        note = schema.parse(OVERVIEW.format(TODAY=schema.today()))
        self.assertEqual(schema.path_for(note), CANONICAL_OVERVIEW)
        for doc in DOCS:
            text = doc.read_text(encoding="utf-8")
            with self.subTest(doc=doc.name):
                self.assertNotIn("wiki/overview.md", text,
                                 f"{doc.name} 가 구현이 쓰지 않는 경로를 계약으로 내건다")

    def test_o1_the_human_tree_nests_overview_under_concepts(self):
        """SCHEMA.md 의 Vault 그림에서 overview 가 concepts/ 아래에 있다.

        이 문서는 계약을 두 번 적지 않는다고 스스로 밝히므로 경로 문자열이
        아니라 **그림의 구조**를 본다.
        """
        lines = (Path(REPO) / "docs/second-brain/SCHEMA.md").read_text(
            encoding="utf-8").splitlines()
        overview = next(i for i, line in enumerate(lines)
                        if "overview.md" in line and "│" in line)
        concepts = next(i for i in range(overview - 1, -1, -1)
                        if "concepts/" in lines[i])
        between = [line for line in lines[concepts + 1:overview] if line.strip()]
        self.assertEqual(between, [],
                         "overview.md 가 concepts/ 바로 아래에 있지 않다")
        self.assertGreater(lines[overview].index("overview.md"),
                           lines[concepts].index("concepts/"),
                           "overview.md 가 concepts/ 보다 더 들여쓰여 있지 않다")

    def test_o1_operations_names_the_canonical_path(self):
        text = (Path(REPO) / "docs/second-brain/OPERATIONS.md").read_text(
            encoding="utf-8")
        self.assertIn(CANONICAL_OVERVIEW, text)

    def test_o1_the_agent_facing_contract_names_the_canonical_path(self):
        """Vault 안 `_system/WIKI_SCHEMA.md` 가 agent 에게 주는 계약."""
        from knowledge.bootstrap import WIKI_SCHEMA
        self.assertIn(CANONICAL_OVERVIEW, WIKI_SCHEMA)
        self.assertNotIn("wiki/overview.md", WIKI_SCHEMA)
        written = self.gateway.vault.read("_system/WIKI_SCHEMA.md")
        self.assertIn(CANONICAL_OVERVIEW, written)
        self.assertNotIn("wiki/overview.md", written)

    def test_reindex_from_vault_still_sees_the_overview(self):
        """note_paths() 는 생성 파일만 건너뛴다 — overview 는 note 다."""
        self.assertIn(CANONICAL_OVERVIEW, self.gateway.vault.note_paths())

    # ------------------------------------------------------------------ O2

    def test_o2_initializer_writes_the_canonical_path(self):
        row = self.overview_row()
        self.assertEqual(row["path"], CANONICAL_OVERVIEW)
        self.assertTrue((self.vault_path / CANONICAL_OVERVIEW).is_file())

    # ------------------------------------------------------------------ O3

    def test_o3_note_id_and_type_are_unchanged(self):
        row = self.overview_row()
        self.assertEqual(row["note_id"], "overview")
        self.assertEqual(row["type"], "concept")
        self.assertEqual(row["status"], "canonical")

    # ------------------------------------------------------------------ O4

    def test_o4_index_points_at_the_same_overview(self):
        self.gateway.rebuild_index()
        text = self.gateway.vault.read("wiki/index.md")
        self.assertIn("[[overview]]", text)
        report = lint_mod.lint(self.gateway, axes=("index",))
        self.assertEqual([f for f in report.to_dict()["findings"]
                          if f["note_id"] == "overview"], [])

    # ------------------------------------------------------------------ O5

    def test_o5_reinitialising_does_not_create_a_second_overview(self):
        """`init` 은 되풀이해도 안전하다 — overview 도 예외가 아니다."""
        initialize(REPO, self.vault_path, db_path=self.db_path)
        found = sorted(p.relative_to(self.vault_path).as_posix()
                       for p in self.vault_path.rglob("overview.md"))
        self.assertEqual(found, [CANONICAL_OVERVIEW])

    def test_o5_reinitialising_does_not_rewrite_the_overview_note(self):
        """두 번째 init 이 새 revision 을 만들지 않는다."""
        before = self.overview_row()
        result = initialize(REPO, self.vault_path, db_path=self.db_path)
        after = self.overview_row()
        self.assertFalse(result["overview_created"])
        self.assertEqual(after["version"], before["version"])
        self.assertEqual(after["content_hash"], before["content_hash"])

    # ------------------------------------------------------------------ O8

    def test_o8_reinitialising_preserves_written_content(self):
        """사람이 쓴 overview 를 init 이 template 으로 되돌리지 않는다."""
        path = self.vault_path / CANONICAL_OVERVIEW
        note = schema.parse(path.read_text(encoding="utf-8"))
        note.body = note.body.replace(
            "# AI Company — Overview",
            "# AI Company — Overview\n\n손으로 덧붙인 문장이 여기 있다.")
        self.gateway.commit(schema.render(note),
                            base_version=int(self.overview_row()["version"]),
                            base_hash=self.overview_row()["content_hash"],
                            writer="human", provider="human",
                            operation="update", summary="사람이 고쳤다")
        kept = path.read_text(encoding="utf-8")
        initialize(REPO, self.vault_path, db_path=self.db_path)
        self.assertEqual(path.read_text(encoding="utf-8"), kept)

    # ---------------------------------------------------------------- O6/O7

    def test_o6_schema_lint_passes_for_the_overview(self):
        report = lint_mod.lint(self.gateway, axes=("schema",))
        self.assertEqual([f for f in report.to_dict()["findings"]
                          if f["note_id"] == "overview"], [])

    def test_o7_links_lint_reports_no_error_for_the_overview(self):
        report = lint_mod.lint(self.gateway, axes=("links",))
        errors = [f for f in report.to_dict()["findings"]
                  if f["note_id"] == "overview" and f["severity"] == "error"]
        self.assertEqual(errors, [])

    def test_the_vault_layout_agrees_with_the_schema(self):
        """layout 이 가리키는 overview 와 schema 가 쓰는 overview 가 같은 파일."""
        relative = self.gateway.vault.relative(
            self.gateway.vault.layout.overview)
        self.assertEqual(relative, CANONICAL_OVERVIEW)


if __name__ == "__main__":
    unittest.main()


class LifecycleDocumentationTest(KnowledgeCase):
    """문서가 **검증된 구현**을 적는가. 없는 동작을 계약으로 만들지 않는가.

    실행되지 않는 문서는 조용히 낡는다. 그래서 lifecycle 규칙을 적은 곳과
    그 규칙을 집행하는 코드를 같은 테스트가 함께 본다.
    """

    def contract(self) -> str:
        """agent 가 읽는 계약 — Vault 안의 것을 읽는다."""
        return self.gateway.vault.read("_system/WIKI_SCHEMA.md")

    def explanation(self) -> str:
        return (Path(REPO) / "docs/second-brain/SCHEMA.md").read_text(
            encoding="utf-8")

    # ------------------------------------------------- 적힌 것이 참인가

    def test_ordinary_update_preserves_status_as_documented(self):
        self.canonical("a-concept")
        self.canonical("b-concept")
        self.gateway.supersede("a-concept", by="b-concept", writer="codex",
                               provider="codex", reason="b 가 대체한다")
        with self.gateway.ledger.connect() as conn:
            before = dict(self.gateway.ledger.note(conn, "a-concept"))
        self.assertEqual(before["status"], "superseded")
        note = self.gateway.vault.read_note(before["path"])
        note.body += "\n한 줄 덧붙인다.\n"
        self.gateway.commit(schema.render(note),
                            base_version=int(before["version"]),
                            base_hash=before["content_hash"],
                            writer="codex", provider="codex",
                            operation="update", summary="내용만 고친다")
        with self.gateway.ledger.connect() as conn:
            after = dict(self.gateway.ledger.note(conn, "a-concept"))
        self.assertEqual(after["status"], "superseded")
        self.assertGreater(int(after["version"]), int(before["version"]))
        self.assertIn("저장된 lifecycle 을 보존", self.contract())

    def test_conflicting_status_raises_the_documented_error(self):
        from knowledge.errors import LifecycleViolation
        self.canonical("a-concept")
        self.canonical("b-concept")
        self.gateway.supersede("a-concept", by="b-concept", writer="codex",
                               provider="codex", reason="b 가 대체한다")
        with self.gateway.ledger.connect() as conn:
            row = dict(self.gateway.ledger.note(conn, "a-concept"))
        note = self.gateway.vault.read_note(row["path"])
        note.meta["status"] = "canonical"
        with self.assertRaises(LifecycleViolation):
            self.gateway.commit(schema.render(note),
                                base_version=int(row["version"]),
                                base_hash=row["content_hash"],
                                writer="codex", provider="codex",
                                operation="update", summary="되살리기 시도")
        self.assertIn("LIFECYCLE_VIOLATION", self.contract())

    def test_candidate_is_lifecycle_neutral_as_documented(self):
        from knowledge.gateway import LIFECYCLE_NEUTRAL
        self.assertEqual(LIFECYCLE_NEUTRAL, "candidate")
        self.assertIn("status: candidate", self.contract())
        self.canonical("a-concept")
        with self.gateway.ledger.connect() as conn:
            row = dict(self.gateway.ledger.note(conn, "a-concept"))
        note = self.gateway.vault.read_note(row["path"])
        note.meta["status"] = LIFECYCLE_NEUTRAL
        result = self.gateway.commit(
            schema.render(note), base_version=int(row["version"]),
            base_hash=row["content_hash"], writer="codex", provider="codex",
            operation="update", summary="template 기본값을 그대로 둔 후보")
        self.assertEqual(result["status"], "canonical")

    def test_new_note_defaults_to_canonical_as_documented(self):
        self.canonical("a-concept")
        with self.gateway.ledger.connect() as conn:
            row = dict(self.gateway.ledger.note(conn, "a-concept"))
        self.assertEqual(row["status"], "canonical")
        self.assertIn("status 를 주지 않으면 canonical", self.contract())

    # --------------------------------------- 없는 동작을 적지 않았는가

    def test_no_reactivation_operation_is_documented_or_implemented(self):
        from knowledge.gateway import Gateway
        for name in ("reactivate", "resurrect", "uncancel", "restore"):
            self.assertFalse(hasattr(Gateway, name), name)
        self.assertIn("없다", self.contract())
        self.assertNotIn("reactivate", self.contract().lower())
        self.assertNotIn("reactivate", self.explanation().lower())

    def test_supersede_is_the_documented_transition_surface(self):
        from knowledge.gateway import Gateway
        self.assertTrue(callable(Gateway.supersede))
        self.assertIn("supersede", self.contract())

    def test_reconcile_is_documented_as_a_separate_authority(self):
        """reconcile 을 일반 write 와 같은 규칙으로 적지 않는다."""
        for text in (self.contract(), self.explanation()):
            self.assertIn("reconcile", text)
        self.assertIn("external-edit", self.explanation())

    def test_provider_neutrality_is_documented(self):
        contract = self.contract()
        self.assertIn("Codex", contract)
        self.assertIn("Claude", contract)
        self.assertIn("append-only", contract)

    def test_the_two_documents_do_not_restate_the_same_rule(self):
        """§13 — 계약은 한 곳, 설명은 다른 곳. 복붙 drift 를 만들지 않는다."""
        explanation = self.explanation()
        self.assertIn("_system/WIKI_SCHEMA.md", explanation)
        # 설명 문서는 규칙표를 그대로 옮기지 않는다.
        self.assertNotIn("저장된 lifecycle 을 보존", explanation)
