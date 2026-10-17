"""Wiki Schema — provider-independent 계약이 실제로 집행되는가."""

import unittest

from knowledge import schema
from knowledge.errors import SchemaViolation, SecretDetected
from knowledge.search import Scorer, rank, stem, tokenize


class FrontmatterTest(unittest.TestCase):
    def test_roundtrip_is_stable(self):
        """render → parse → render 가 같은 바이트여야 한다.

        흔들리면 content hash 가 흔들리고 외부 편집 탐지가 오탐으로 가득 찬다.
        """
        text = schema.render(schema.Note({
            "id": "a-note", "type": "concept", "status": "canonical",
            "created": "2026-09-22", "updated": "2026-09-22",
            "sources": ["repo:README.md"], "tags": ["x", "y"],
        }, "# A Note\n\n요약.\n\n## Sources\n\n- `repo:README.md`\n"))
        self.assertEqual(text, schema.render(schema.parse(text)))

    def test_single_list_value_normalizes(self):
        note = schema.parse("---\nid: x\nsources: repo:README.md\n---\n\n# X\n")
        self.assertEqual(note.meta["sources"], ["repo:README.md"])

    def test_field_order_is_deterministic(self):
        first = schema.render(schema.Note(
            {"tags": ["b"], "id": "x", "type": "concept"}, "# X\n"))
        second = schema.render(schema.Note(
            {"id": "x", "type": "concept", "tags": ["b"]}, "# X\n"))
        self.assertEqual(first, second)

    def test_no_frontmatter_is_body_only(self):
        note = schema.parse("# Plain\n\nbody\n")
        self.assertEqual(note.meta, {})
        self.assertTrue(note.body.startswith("# Plain"))

    def test_unterminated_frontmatter_is_not_parsed_as_meta(self):
        note = schema.parse("---\nid: x\n\n# X\n")
        self.assertEqual(note.meta, {})


class SectionTest(unittest.TestCase):
    BODY = ("# T\n\n요약\n\n## One\n\nfirst\n\n### Deep\n\ndeeper\n\n"
            "## Two\n\nsecond\n")

    def test_section_stops_at_same_level(self):
        note = schema.Note({}, self.BODY)
        self.assertIn("first", note.section("## One"))
        self.assertIn("deeper", note.section("## One"))
        self.assertNotIn("second", note.section("## One"))

    def test_missing_section_is_empty(self):
        self.assertEqual(schema.Note({}, self.BODY).section("## None"), "")

    def test_claims_split_sentences(self):
        note = schema.Note({}, "# T\n\n## Claims\n\n"
                               "- 첫 번째 주장이다. 두 번째 주장이다.\n")
        self.assertEqual(len(note.claims()), 2)

    def test_claims_skip_short_lines(self):
        note = schema.Note({}, "# T\n\n## Claims\n\n- 짧다\n- 충분히 긴 주장 한 줄이다.\n")
        self.assertEqual(len(note.claims()), 1)


class ValidateTest(unittest.TestCase):
    def good(self, **meta):
        base = {"id": "x-note", "type": "concept", "status": "canonical",
                "created": "2026-09-22", "updated": "2026-09-22",
                "sources": ["repo:README.md"]}
        base.update(meta)
        return schema.Note(base, "# X\n\n요약\n\n## Sources\n\n- `repo:README.md`\n")

    def test_valid_note_has_no_problems(self):
        self.assertEqual(schema.validate(self.good()), [])

    def test_missing_required_field(self):
        note = self.good()
        del note.meta["status"]
        self.assertTrue(any("status" in p for p in schema.validate(note)))

    def test_bad_slug_rejected(self):
        self.assertTrue(any("kebab" in p
                            for p in schema.validate(self.good(id="Not_Slug"))))

    def test_unknown_type_rejected(self):
        self.assertTrue(any("page type" in p
                            for p in schema.validate(self.good(type="blog"))))

    def test_unknown_field_rejected(self):
        """schema 밖 field 를 받으면 두 provider 가 서로 다른 field 를 쓴다."""
        self.assertTrue(any("schema 밖" in p
                            for p in schema.validate(self.good(mood="good"))))

    def test_bad_date_rejected(self):
        self.assertTrue(any("YYYY-MM-DD" in p
                            for p in schema.validate(self.good(created="2026/09/22"))))

    def test_provenance_required_for_concept(self):
        note = self.good()
        note.meta["sources"] = []
        self.assertTrue(any("provenance" in p for p in schema.validate(note)))

    def test_question_may_have_no_source(self):
        note = schema.Note(
            {"id": "q-x", "type": "question", "status": "candidate",
             "created": "2026-09-22", "updated": "2026-09-22"},
            "# Q\n\n질문.\n")
        self.assertEqual(schema.validate(note), [])

    def test_assert_valid_raises_schema_violation(self):
        with self.assertRaises(SchemaViolation):
            schema.assert_valid(self.good(type="blog"))

    def test_path_is_derived_from_type(self):
        self.assertEqual(schema.path_for(self.good()),
                         "wiki/concepts/x-note.md")
        self.assertEqual(
            schema.path_for(self.good(id="d-x", type="decision")),
            "wiki/decisions/d-x.md")


class SecretTest(unittest.TestCase):
    CASES = (
        "sk-proj-" + "Q" * 32,
        "sk-svcacct-" + "Q" * 32,
        "sk-ant-api03-0123456789abcdefghij",
        "ghp_0123456789abcdefghij0123",
        "AKIA0123456789ABCDEF",
        "password = hunter2hunter2",
        "-----BEGIN PRIVATE KEY-----",
    )

    def test_each_secret_shape_is_caught(self):
        for value in self.CASES:
            with self.subTest(value=value[:12]):
                self.assertTrue(schema.scan_secrets(f"# T\n\n{value}\n"))

    def test_ordinary_text_is_not_a_secret(self):
        self.assertEqual(schema.scan_secrets(
            "# T\n\nAPI key 는 Vault 에 넣지 않는다.\n"), [])

    def test_secret_raises_secret_detected_not_schema_violation(self):
        """두 거부를 한 낱말로 접지 않는다 — 하나는 고칠 일이고 하나는 사고다."""
        note = schema.Note(
            {"id": "x", "type": "concept", "status": "canonical",
             "created": "2026-09-22", "updated": "2026-09-22",
             "sources": ["repo:README.md"]},
            "# X\n\nghp_0123456789abcdefghij0123\n\n## Sources\n\n- `repo:README.md`\n")
        with self.assertRaises(SecretDetected):
            schema.assert_valid(note)


class SearchTest(unittest.TestCase):
    def test_particles_are_stripped(self):
        self.assertEqual(stem("작업은"), "작업")
        self.assertEqual(stem("검증이"), "검증")
        self.assertEqual(stem("필요하다"), "필요")

    def test_short_stem_is_not_over_analyzed(self):
        """'차이' → '차' 같은 과분석을 하지 않는다."""
        self.assertEqual(stem("차이"), "차이")

    def test_ascii_is_untouched(self):
        self.assertEqual(stem("provider"), "provider")

    def test_stopwords_removed(self):
        self.assertNotIn("the", tokenize("the provider"))

    def test_rarity_is_corpus_size_independent(self):
        small = Scorer([["a", "b"], ["a", "c"], ["c", "d"]])
        large = Scorer([["a", "b"], ["a", "c"], ["c", "d"]] * 10)
        self.assertAlmostEqual(small.rarity("a"), large.rarity("a"), places=6)

    def test_rank_drops_below_threshold(self):
        hits = rank("obsidian sync", {"a": "provider routing policy",
                                      "b": "obsidian sync headless"})
        self.assertEqual([key for key, _ in hits], ["b"])

    def test_rank_is_deterministic(self):
        documents = {"a": "provider policy", "b": "provider policy"}
        self.assertEqual(rank("provider", documents), rank("provider", documents))


if __name__ == "__main__":
    unittest.main()
