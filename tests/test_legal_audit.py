"""법무·출처 감사 — **가져오지 않았다는 것을 증명하는 자리.**

감사가 통과했다는 말이 「깨끗하다」가 되려면 감사가 실제로 무는지 먼저
보여야 한다. 그리고 한 가지를 더 못 박는다 — **감사는 결론을 내리지 않는다.**
라이선스 해석은 법적 판단이라 사람이 한다(§2.D). 여기서 나오는 것은 사실과
`human_required` 뿐이다.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from evaluation import legal_audit as la


def ledger(*lines) -> Path:
    body = ["| id | 이름 | URL | license | 소유자 | 상업사용 | copyleft | usage |",
            "|---|---|---|---|---|---|---|---|", *lines]
    path = Path(tempfile.mkdtemp()) / "LEDGER.md"
    path.write_text("\n".join(body) + "\n", encoding="utf-8")
    return path


class LedgerReadingTest(unittest.TestCase):

    def test_the_real_ledger_is_read_whole(self):
        """**절반만 읽고 «깨끗하다» 고 말하지 않는다.**

        실측: 칸 수로 거르는 판이 있었고, 절마다 표 모양이 달라 74줄 중
        18줄만 읽혔다. 나머지 56줄은 검사 없이 통과한 셈이었다.
        """
        rows = la.ledger_rows()
        self.assertGreater(len(rows), 60)
        raw = la.LEDGER.read_text(encoding="utf-8")
        counted = sum(1 for line in raw.splitlines()
                      if line.strip().startswith("| S-"))
        self.assertEqual(len(rows), counted)

    def test_every_row_has_an_address(self):
        for row in la.ledger_rows():
            self.assertTrue(row["url"], row["id"])

    def test_a_malformed_row_is_an_error_not_a_silent_skip(self):
        with self.assertRaises(ValueError):
            la.ledger_rows(ledger("| S-99 | 이름 |"))


class RuleTest(unittest.TestCase):

    def test_reusing_an_unknown_license_is_reported(self):
        rows = la.ledger_rows(ledger(
            "| S-99 | 어떤 것 | https://x | UNKNOWN | 누구 | — | — | ADAPTED |"))
        problems = la.ledger_problems(rows)
        self.assertTrue(any("S-99" in p for p in problems), problems)

    def test_reusing_copyleft_is_reported(self):
        rows = la.ledger_rows(ledger(
            "| S-98 | k6 | https://x | AGPL-3.0 | 누구 | — | 있음 | REUSED |"))
        self.assertTrue(la.ledger_problems(rows))

    def test_a_parenthesised_note_does_not_hide_reuse(self):
        """**«ADAPTED (일부)» 도 가져온 것이다.**"""
        self.assertTrue(la.is_reuse("ADAPTED (일부)"))
        self.assertTrue(la.is_reuse("reused"))
        self.assertFalse(la.is_reuse("OBSERVED (재사용 금지)"))

    def test_observing_copyleft_is_allowed(self):
        rows = la.ledger_rows(ledger(
            "| S-97 | k6 | https://x | AGPL-3.0 | 누구 | — | 있음 | OBSERVED |"))
        self.assertEqual(la.ledger_problems(rows), [])


class ShippedStateTest(unittest.TestCase):

    def test_no_source_currently_supplies_code(self):
        """**지금 우리 코드에 남의 코드는 없다.**"""
        data = la.audit()
        self.assertEqual(data["reused_code_paths"], [])

    def test_no_manifest_cites_a_source_that_is_not_in_the_ledger(self):
        self.assertEqual(la.reference_problems(la.ledger_rows()), [])

    def test_no_foreign_copyright_headers_in_our_tree(self):
        self.assertEqual(la.vendored(), [])

    def test_the_missing_license_is_reported_as_a_blocker(self):
        """**L-1 은 열린 채로 보여야 한다.** 조용히 넘어가면 배포 사고다."""
        data = la.audit()
        if data["our_license"]["ok"]:
            self.skipTest("라이선스가 정해졌다 — L-1 이 닫혔다")
        self.assertEqual(data["verdict"], "human_required")
        self.assertTrue(any("L-1" in b for b in data["blockers"]))

    def test_the_audit_never_decides_on_its_own(self):
        """판정 어휘에 «허용» 이 없다. **사람이 답한다.**"""
        self.assertIn(la.audit()["verdict"], ("clean", "human_required"))


if __name__ == "__main__":
    unittest.main()
