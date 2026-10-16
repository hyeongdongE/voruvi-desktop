"""감사 기록이 낡지 않게 지킨다.

`evolution/audits/ACP-0025-0029-post-apply-audit.md` 는 "지금 canonical 은
이전 LKG + 승인된 ACP-0025~0029 뿐" 이라고 적는다. 그 기록이 가리키는 것들이
사라지거나 어긋나면 기록은 조용히 거짓이 된다 — 그때 우는 것이 이 파일이다.

## 숫자를 **기록에서 읽는다**

앞선 판은 hunk 수를 이 파일 안 상수로 베껴 두고 그 상수만 disk 와 맞췄다.
그래서 **기록 쪽 숫자가 거짓이어도 조용했다** — 실제로 그 구멍 때문에
변이 수 하나가 틀린 채 리뷰까지 갔다(독립 리뷰 실측). 지금은 기록의 표를
파싱해서 그것을 disk 와 맞춘다. 베낀 상수는 두지 않는다.

## 무엇을 검사하지 **않는가**

일시적인 상태는 넣지 않는다. `trust_root` 가 지금 불일치인지, 지문이
무엇인지, 어떤 LKG 가 최신인지 — **전부 promotion 한 번으로 바뀐다.**
그런 것을 영구 시험에 넣으면 시험이 스스로 거짓이 되고, 다음 사람은 초록을
되찾으려고 기록을 고치게 된다.

변이 수도 불변이 아니다(그때 그 하네스로 잰 값이다). 그래서 여기서 보는 것은
표의 **산술**까지이고, 수치 자체가 맞는지는 사람이 하네스를 다시 돌려 본다.
기록도 그렇게 적고 있다.
"""

from __future__ import annotations

import pathlib
import re
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
RECORD = (REPO_ROOT / "evolution" / "audits"
          / "ACP-0025-0029-post-apply-audit.md")
PROPOSALS = REPO_ROOT / "evolution" / "proposals"

#: `| ACP-0025 | 무엇을 | 적용됨 | 3 |`
APPLIED_ROW = re.compile(
    r"^\|\s*(ACP-\d{4})\s*\|[^|]*\|\s*([^|]+?)\s*\|\s*(\d+)\s*\|\s*$", re.M)
#: `| ACP-0029 | 2/2 | 0/5 |`
REWIND_ROW = re.compile(
    r"^\|\s*(ACP-\d{4})\s*\|\s*(\d+)/(\d+)\s*\|\s*\**(\d+)/(\d+)\**\s*\|\s*$",
    re.M)
#: `| ACP-0027 | 16 | 14 | 2 |`
MUTATION_ROW = re.compile(
    r"^\|\s*(ACP-\d{4})\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|\s*$", re.M)
TOTAL_LINE = re.compile(r"되감은 hunk 총계\s*:\s*(\d+)")
UNEXPLAINED_LINE = re.compile(r"설명되지 않는 변경\s*:\s*(\d+)건")


def body() -> str:
    return RECORD.read_text(encoding="utf-8")


def section(title: str) -> str:
    """`## <title>` 아래 다음 `## ` 까지.

    절로 잘라 읽는다. 문서 전체에 정규식을 걸면 **열 수가 같은 다른 표**가
    함께 잡힌다 — 적용 표(4열)와 변이 표(4열)가 그랬고, 나중 것이 앞의 것을
    덮어써서 대조군이 죽었다(실측).
    """
    text = body()
    start = text.find(f"## {title}")
    if start < 0:
        raise AssertionError(f"'{title}' 절을 찾지 못했다")
    rest = text.find("\n## ", start + 1)
    return text[start:rest if rest > 0 else len(text)]


def hunk_files(tag: str) -> list:
    """그 ACP 가 실제로 가진 diff 파일.

    이름 규칙이 둘이다 — ACP-0026 이후는 `-hunk-`, ACP-0025 는 아니다.
    그래서 접두사로만 모은다.
    """
    return sorted(PROPOSALS.glob(f"{tag}-*.diff"))


class TheRecordExistsTest(unittest.TestCase):
    def test_the_audit_record_is_in_the_repository(self) -> None:
        self.assertTrue(
            RECORD.is_file(),
            f"감사 기록이 없다 — {RECORD.relative_to(REPO_ROOT)}")

    def test_it_says_it_is_an_audit_and_changed_nothing(self) -> None:
        """기록이 스스로 무엇인지 밝히는가. 그것이 이 문서의 권한 범위다."""
        text = body()
        self.assertIn("감사 기록", text)
        self.assertIn("고치지 않았다", text)


class TheAppliedTableIsTrueTest(unittest.TestCase):
    """기록이 명명한 ACP 가 실재하고 **적용된 상태**인가."""

    def setUp(self) -> None:
        self.rows = APPLIED_ROW.findall(section("적용된 ACP"))
        self.assertTrue(self.rows, "적용된 ACP 표를 읽지 못했다")

    def test_the_table_lists_every_proposal_it_claims(self) -> None:
        """표가 비거나 줄어들면 아래 검사들이 조용히 무의미해진다."""
        self.assertGreaterEqual(len(self.rows), 5,
                                f"표가 너무 짧다 — {self.rows}")

    def test_every_named_proposal_has_exactly_one_document(self) -> None:
        """문서가 둘이면 어느 것을 믿을지 이 시험이 정할 수 없다."""
        for tag, _status, _n in self.rows:
            with self.subTest(acp=tag):
                docs = sorted(PROPOSALS.glob(f"{tag}-*.md"))
                self.assertEqual(
                    len(docs), 1,
                    f"{tag} 문서가 {len(docs)}개다 — {[d.name for d in docs]}")

    def test_every_named_proposal_is_applied(self) -> None:
        """하나라도 미적용으로 돌아가면 기록의 전제가 무너진다."""
        for tag, status, _n in self.rows:
            with self.subTest(acp=tag):
                self.assertEqual(status, "적용됨",
                                 f"{tag} 를 기록은 {status!r} 로 적었다")
                doc = sorted(PROPOSALS.glob(f"{tag}-*.md"))[0]
                self.assertRegex(
                    doc.read_text(encoding="utf-8"), r"상태:\s*적용됨",
                    f"{tag} 문서가 적용됨 상태가 아니다 — 기록이 거짓이 된다")

    def test_each_claimed_hunk_count_matches_the_diffs_on_disk(self) -> None:
        """**기록이 적은 숫자**를 disk 와 맞춘다 — 베낀 상수가 아니다."""
        for tag, _status, claimed in self.rows:
            with self.subTest(acp=tag):
                self.assertEqual(
                    len(hunk_files(tag)), int(claimed),
                    f"{tag}: 기록은 {claimed}개라는데 실제 diff 는 "
                    f"{len(hunk_files(tag))}개다")

    def test_every_diff_is_non_empty(self) -> None:
        """빈 diff 는 되감을 것이 없다는 뜻이고, 회계를 거짓으로 만든다."""
        for tag, _status, _n in self.rows:
            for path in hunk_files(tag):
                with self.subTest(hunk=path.name):
                    self.assertGreater(path.stat().st_size, 0,
                                       f"{path.name} 이 비었다")


class TheRewindAccountingIsConsistentTest(unittest.TestCase):
    """되감기 회계가 스스로 앞뒤가 맞는가."""

    def setUp(self) -> None:
        self.text = section("trust-root 5개 차이의 회계")
        self.rewind = REWIND_ROW.findall(self.text)
        self.applied = {t: int(n) for t, _s, n
                        in APPLIED_ROW.findall(section("적용된 ACP"))}
        self.assertTrue(self.rewind, "되감기 표를 읽지 못했다")

    def test_each_rewind_row_uses_all_of_that_proposals_hunks(self) -> None:
        """`2/2` 처럼 **전부** 되감아야 회계가 성립한다."""
        for tag, done, total, _m, _d in self.rewind:
            with self.subTest(acp=tag):
                self.assertEqual(done, total,
                                 f"{tag}: {done}/{total} — 일부만 되감았다")
                self.assertEqual(
                    int(total), self.applied.get(tag),
                    f"{tag}: 되감기 표({total})와 적용 표"
                    f"({self.applied.get(tag)})가 다르다")

    def test_the_total_is_the_sum_of_the_rows(self) -> None:
        found = TOTAL_LINE.search(self.text)
        self.assertIsNotNone(found, "되감은 hunk 총계 줄이 없다")
        self.assertEqual(
            int(found.group(1)), sum(int(t) for _a, _d, t, _m, _n in self.rewind),
            "총계가 표의 합과 다르다")

    def test_the_last_row_restores_everything_and_says_so(self) -> None:
        """마지막 줄이 전부 복원이어야 '설명되지 않는 변경 0건' 이 참이다."""
        _tag, _d, _t, matched, of = self.rewind[-1]
        self.assertEqual(matched, of,
                         f"마지막 되감기가 {matched}/{of} 다 — 전부 복원이 아니다")
        found = UNEXPLAINED_LINE.search(self.text)
        self.assertIsNotNone(found, "설명되지 않는 변경 줄이 없다")
        self.assertEqual(
            found.group(1), "0",
            "마지막 줄은 전부 복원인데 설명되지 않는 변경이 0건이 아니다")


class TheMutationTableAddsUpTest(unittest.TestCase):
    """수치가 맞는지는 못 본다. **산술**은 본다."""

    def test_dead_plus_alive_is_the_total(self) -> None:
        rows = MUTATION_ROW.findall(section("변이 — 세 ACP 의 보장이 살아 있는가"))
        self.assertTrue(rows, "변이 표를 읽지 못했다")
        for tag, total, dead, alive in rows:
            with self.subTest(acp=tag):
                self.assertEqual(
                    int(dead) + int(alive), int(total),
                    f"{tag}: {dead} + {alive} != {total}")

    def test_the_record_admits_the_counts_are_measurements(self) -> None:
        """불변이 아니라고 적혀 있어야 다음 사람이 시험을 오해하지 않는다."""
        self.assertIn("불변이 아니다", body())


class TheRecordPinsItsOwnFingerprintTest(unittest.TestCase):
    """기록이 **언제의** 트리를 잰 것인지 밝히는가.

    지문 값 자체는 검사하지 않는다 — promotion 이 지문을 바꾸는 것이 정상이고,
    값을 못박으면 이 시험이 promotion 직후 거짓이 된다.
    """

    def test_it_declares_a_pre_promotion_verification_fingerprint(self) -> None:
        text = body()
        self.assertIn("pre-promotion verification fingerprint", text)
        self.assertRegex(text, r"[0-9a-f]{12}",
                         "어느 지문에서 잰 것인지 적혀 있지 않다")

    def test_it_says_promotion_does_not_invalidate_it(self) -> None:
        """이 문장이 없으면 다음 사람이 지문이 바뀐 것을 보고 기록을 버린다."""
        text = body()
        self.assertIn("stale", text)
        self.assertIn("정상", text)


if __name__ == "__main__":
    unittest.main()
