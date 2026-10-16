"""이 저장소의 실제 파일에 대한 경계 검사.

Memory 는 늘어나는 자산이고 CLAUDE.md 는 매 세션 상시 로드되는 문서다.
둘이 섞이면 세션 비용이 기억 개수에 비례해 늘어난다. 그 경계를 테스트로 고정한다.

앞의 테스트들이 임시 저장소에서 동작을 검증한다면, 이 파일은 **실제 저장소가
그 규칙을 지키고 있는지** 확인한다.
"""

import unittest
from pathlib import Path

from harness import db, memory

ROOT = Path(__file__).resolve().parents[1]
CLAUDE_MD = ROOT / "CLAUDE.md"
DETAIL_DOC = ROOT / "docs" / "HARNESS.md"

#: CLAUDE.md 의 상한. 기억이 새어 들어오면 가장 먼저 이 숫자가 깨진다.
#: (실제로 한 번 깨졌다 — 하네스가 커지면서 설명 절을 계속 덧붙인 결과였다.
#:  상한을 올리는 대신 상세를 docs/HARNESS.md 로 옮겼다.)
CLAUDE_MD_MAX_BYTES = 12_000


class ClaudeMdBoundaryTest(unittest.TestCase):
    def setUp(self):
        self.text = CLAUDE_MD.read_text(encoding="utf-8")
        self.detail = DETAIL_DOC.read_text(encoding="utf-8")
        self.memories = memory.load_all(ROOT)

    def test_repo_has_memories_to_check_against(self):
        """비교 대상이 없으면 아래 검사들이 공허하다."""
        self.assertTrue(self.memories, "memory/ 에 기억이 하나도 없다")

    def test_no_memory_claim_appears_in_the_docs(self):
        """기억의 내용이 문서로 흘러들면 안 된다 — 상시 로드본도, 참조본도."""
        for record in self.memories:
            for label, text in (("CLAUDE.md", self.text), ("HARNESS.md", self.detail)):
                with self.subTest(slug=record.slug, doc=label):
                    self.assertNotIn(record.claim, text)

    def test_no_memory_slug_appears_in_the_docs(self):
        for record in self.memories:
            for label, text in (("CLAUDE.md", self.text), ("HARNESS.md", self.detail)):
                with self.subTest(slug=record.slug, doc=label):
                    self.assertNotIn(record.slug, text)

    def test_claude_md_stays_bounded(self):
        self.assertLess(
            len(self.text.encode("utf-8")), CLAUDE_MD_MAX_BYTES,
            "CLAUDE.md 가 커졌다. 기억이 섞여 들어오지 않았는지 확인하라",
        )

    def test_claude_md_points_at_the_detail_doc(self):
        """상시 로드본은 색인이어야 한다. 색인이 가리키는 곳이 없으면 색인이 아니다."""
        self.assertIn("docs/HARNESS.md", self.text)
        self.assertTrue(DETAIL_DOC.is_file())

    def test_the_detail_doc_describes_the_systems(self):
        """설명은 있어야 하고 내용은 없어야 한다 — 설명이 어디에도 없으면 못 쓴다."""
        for topic in ("memory/", "Context Manager", "Evolver", "capability.yaml"):
            with self.subTest(topic=topic):
                self.assertIn(topic, self.detail)

    def test_the_detail_doc_is_not_loaded_every_session(self):
        """참조 문서는 필요할 때 읽는 것이다 — 상시 로드본이 참조본을 통째로 담으면
        분리한 의미가 없다."""
        self.assertNotIn(self.detail[:500], self.text)
        self.assertLess(len(self.text), len(self.detail))


class MemoryStoreIntegrityTest(unittest.TestCase):
    """실제 memory/ 디렉터리가 규칙을 지키고 있는지."""

    def setUp(self):
        self.conn = db.connect(ROOT)
        self.addCleanup(self.conn.close)
        self.memories = memory.load_all(ROOT)

    def test_every_memory_lives_under_its_kind_directory(self):
        for record in self.memories:
            with self.subTest(slug=record.slug):
                self.assertEqual(
                    record.path(ROOT).parent.name, record.kind
                )

    def test_every_stored_memory_still_has_verifiable_evidence(self):
        """근거가 사라진 기억은 더 이상 검증된 기억이 아니다."""
        for record in self.memories:
            if record.status != "active":
                continue
            with self.subTest(slug=record.slug):
                verified, failed = memory.verify_evidence(
                    self.conn, ROOT, record.evidence_type, record.evidence_ref
                )
                self.assertEqual(failed, [], f"{record.slug}: {failed}")
                self.assertTrue(verified)

    def test_every_procedural_memory_has_repeated_evidence(self):
        for record in self.memories:
            if record.kind != "procedural":
                continue
            with self.subTest(slug=record.slug):
                self.assertIn(record.evidence_type, memory.PROCEDURAL_EVIDENCE)
                refs = list(memory.REF.finditer(record.evidence_ref))
                self.assertGreaterEqual(len(refs), memory.MIN_REPETITIONS)

    def test_index_matches_the_files(self):
        """DB 색인이 파일과 어긋나 있으면 검색 결과를 믿을 수 없다."""
        indexed = {
            row["slug"] for row in self.conn.execute("SELECT slug FROM memories")
        }
        self.assertEqual({m.slug for m in self.memories}, indexed)

    def test_confidence_matches_what_the_evidence_supports(self):
        """파일의 confidence 를 손으로 올려 적을 수 없다."""
        for record in self.memories:
            if record.status != "active":
                continue
            with self.subTest(slug=record.slug):
                verified, _ = memory.verify_evidence(
                    self.conn, ROOT, record.evidence_type, record.evidence_ref
                )
                expected = memory.derive_confidence(record.evidence_type, verified)
                self.assertAlmostEqual(record.confidence, expected, places=2)


if __name__ == "__main__":
    unittest.main()
