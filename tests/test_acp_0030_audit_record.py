"""ACP-0030 감사 기록이 낡지 않게 지킨다.

`evolution/audits/ACP-0030-post-apply-audit.md` 는 "지금 canonical 과 이전
LKG 의 차이는 승인된 ACP-0030 뿐" 이라고 적는다. 그 기록이 가리키는 것들이
사라지거나 어긋나면 기록은 조용히 거짓이 된다 — 그때 우는 것이 이 파일이다.

## 숫자를 **기록에서 읽는다**

`tests/test_acp_audit_record.py` 가 배운 것을 그대로 따른다. hunk 수를 이
파일 안 상수로 베껴 두면 **기록 쪽 숫자가 거짓이어도 조용하다.** 그래서 표를
파싱해 disk 와 맞춘다. 베낀 상수는 두지 않는다.

## 무엇을 검사하지 **않는가**

일시적인 상태 — `trust_root` 불일치 여부, 지문, 최신 LKG 이름. 전부
promotion 한 번으로 바뀐다. 그런 것을 영구 시험에 넣으면 시험이 스스로
거짓이 되고, 다음 사람은 초록을 되찾으려고 기록을 고치게 된다.
"""

from __future__ import annotations

import pathlib
import re
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
RECORD = (REPO_ROOT / "evolution" / "audits"
          / "ACP-0030-post-apply-audit.md")
PROPOSALS = REPO_ROOT / "evolution" / "proposals"

#: `| ACP-0030 | 무엇을 | 적용됨 | 9 |`
APPLIED_ROW = re.compile(
    r"^\|\s*(ACP-\d{4})\s*\|[^|]*\|\s*([^|]+?)\s*\|\s*(\d+)\s*\|\s*$", re.M)
#: `| ACP-0030 | 9/9 | **5/5** |`
REWIND_ROW = re.compile(
    r"^\|\s*(ACP-\d{4})\s*\|\s*(\d+)/(\d+)\s*\|\s*\**(\d+)/(\d+)\**\s*\|\s*$",
    re.M)
#: `| ACP-0030 | 1 | 19 | 0 |`
MUTATION_ROW = re.compile(
    r"^\|\s*(ACP-\d{4})\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|\s*$", re.M)
TOTAL_LINE = re.compile(r"되감은 hunk 총계\s*:\s*(\d+)")
UNEXPLAINED_LINE = re.compile(r"설명되지 않는 변경\s*:\s*(\d+)건")


def body() -> str:
    return RECORD.read_text(encoding="utf-8")


def section(title: str) -> str:
    """`## <title>` 아래 다음 `## ` 까지.

    문서 전체에 정규식을 걸면 **열 수가 같은 다른 표**가 함께 잡힌다 —
    적용 표(4열)와 변이 표(4열)가 그렇다. 절로 잘라 읽는다.
    """
    text = body()
    start = text.index(f"## {title}")
    rest = text.index("\n## ", start + 1) if "\n## " in text[start + 1:] else len(text)
    tail = text.find("\n## ", start + 1)
    return text[start:tail if tail != -1 else len(text)]


class TheRecordStillPointsAtRealThingsTest(unittest.TestCase):

    def test_the_record_exists(self):
        self.assertTrue(RECORD.is_file(), f"{RECORD} 이 없다")

    def test_every_named_proposal_and_hunk_is_on_disk(self):
        """기록이 이름을 댄 ACP 의 hunk 가 실제로 그 수만큼 있는가."""
        rows = APPLIED_ROW.findall(section("적용된 ACP"))
        self.assertTrue(rows, "적용 표를 읽지 못했다")
        for acp, status, count in rows:
            with self.subTest(acp=acp):
                self.assertEqual(status.strip(), "적용됨")
                doc = list(PROPOSALS.glob(f"{acp}-*.md"))
                self.assertTrue(doc, f"{acp} 제안서가 없다")
                hunks = list(PROPOSALS.glob(f"{acp}-hunk-*.diff"))
                self.assertEqual(
                    len(hunks), int(count),
                    f"{acp}: 기록은 hunk {count}개라는데 disk 에는 "
                    f"{len(hunks)}개다")

    def test_the_rewind_table_adds_up(self):
        """되감은 hunk 의 합이 기록이 적은 총계와 같은가."""
        rows = REWIND_ROW.findall(section("trust-root 차이의 회계"))
        self.assertTrue(rows, "되감기 표를 읽지 못했다")
        for acp, done, planned, _hit, _total in rows:
            with self.subTest(acp=acp):
                self.assertEqual(done, planned,
                                 f"{acp}: hunk 를 다 되감지 못했다")
        total = TOTAL_LINE.search(body())
        self.assertIsNotNone(total, "되감은 hunk 총계 줄이 없다")
        self.assertEqual(sum(int(r[1]) for r in rows), int(total.group(1)),
                         "표의 합과 적어 둔 총계가 다르다")

    def test_the_last_rewind_lands_on_the_old_snapshot(self):
        """마지막 줄에서 전부 일치해야 '설명되지 않는 변경 0건' 이 참이다."""
        rows = REWIND_ROW.findall(section("trust-root 차이의 회계"))
        _acp, _d, _p, hit, total = rows[-1]
        self.assertEqual(hit, total,
                         "마지막까지 되감았는데 이전 LKG 와 일치하지 않는다")
        unexplained = UNEXPLAINED_LINE.search(body())
        self.assertIsNotNone(unexplained, "설명되지 않는 변경 줄이 없다")
        self.assertEqual(unexplained.group(1), "0",
                         "설명되지 않는 변경이 있다고 적혀 있다")

    def test_the_mutation_table_adds_up(self):
        """대조군 + 죽은 변이 + 산 변이가 서로 어긋나지 않는가.

        수치가 **맞는지**는 재보지 않는다 — 그때 그 하네스로 잰 값이다.
        여기서 보는 것은 대조군이 1이고 산 변이가 0이라는 산술뿐이다.
        """
        rows = MUTATION_ROW.findall(section("적용 후 실측"))
        self.assertTrue(rows, "변이 표를 읽지 못했다")
        for acp, control, died, lived in rows:
            with self.subTest(acp=acp):
                self.assertEqual(control, "1", f"{acp}: 대조군이 1이 아니다")
                self.assertEqual(lived, "0",
                                 f"{acp}: 살아남은 변이가 있다고 적혀 있다")
                self.assertGreater(int(died), 0, f"{acp}: 죽은 변이가 0이다")

    def test_the_named_targets_still_exist(self):
        """회계 대상으로 이름을 댄 신뢰 파일이 아직 그 자리에 있는가."""
        named = re.findall(r"`(company/[\w/]+\.py)`", section("trust-root 차이의 회계"))
        self.assertTrue(named, "대상 파일 이름을 읽지 못했다")
        for rel in named:
            with self.subTest(target=rel):
                self.assertTrue((REPO_ROOT / rel).is_file(),
                                f"{rel} 이 없다 — 기록이 가리키는 것이 사라졌다")


if __name__ == "__main__":
    unittest.main()
