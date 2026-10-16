"""그림과 표가 어긋나면 운다.

`company/state.py` 의 docstring 에는 상태 기계 그림이 있고, 같은 파일 아래에
`ALLOWED` 표가 있다. 그림은 사람이 읽고 표는 코드가 읽는다. **둘이 어긋나도
지금까지 아무도 울지 않았다** — ACP-0026 이 `VALIDATION -> DISCOVERY` 간선을
더했을 때 표만 바뀌고 그림은 그대로였다.

이 파일은 그 둘을 맞춰 본다. 그림을 완벽히 해석하지는 않는다 — 세로줄
(`│` `▼` `┘`)로 이어지는 간선은 예술이라 읽지 않고, 대신 **왜 안 읽는지를
적어 둔 목록**에 둔다. 목록에 없고 그림에도 없는 간선이 생기면 그때 운다.

읽는 범위는 **docstring 전체**다. 그림 아래 산문에도 화살표가 있고
(`PIVOT ─▶ DISCOVERY`, `SCALE ─▶ MEASURING`), 그것도 "적혀 있다" 로 친다.
사람에게 보이는 것이 목적이지 그림틀 안에 있는 것이 목적이 아니다.
"""

from __future__ import annotations

import pathlib
import re
import unittest

from company import state

STATE_FILE = pathlib.Path(__file__).resolve().parent.parent / "company"
STATE_FILE = STATE_FILE / "state.py"

#: 그림이 **가로로** 그리지 않는 간선과 그 이유.
#:
#: 여기 있는 것은 "그림이 틀렸다" 가 아니라 "이 시험이 못 읽는다" 다. 그림은
#: 세로줄로 잇고 있고, 그것까지 해석하려면 이 시험이 아스키 아트 해석기가
#: 된다 — 그러면 시험이 그림보다 먼저 낡는다.
NOT_READ_VERTICALLY = {
    ("DESIGN_READY", "BUILDING"): "│ 와 ▼ 로 내려 긋는다",
    ("BUILDING", "BUILD_READY"): "│ 와 ┘ 로 돌아 긋는다",
    ("LAUNCHED", "MEASURING"): "│ 와 ▼ 로 내려 긋는다",
}

#: 표에는 있는데 그림에 **아직 없는** 간선.
#:
#: 비어 있는 것이 정상이다. 여기 무언가 있다는 것은 곧 "그림이 낡았다" 는
#: 뜻이고, 그 줄에 누가 언제 지울지가 적혀 있어야 한다.
KNOWN_GAPS: dict = {}


def drawn_edges(text: str) -> set[tuple[str, str]]:
    """그림에서 **가로로** 그려진 간선을 읽는다.

    읽는 모양은 셋뿐이다:

    - `A ─▶ B ─▶ C`      이어지는 사슬
    - `A ─┬─▶ B`         갈래의 첫 줄 (`A` 가 갈래의 뿌리가 된다)
    - `├─▶ C` `└─▶ D`    같은 뿌리에 붙는 다음 줄들
    - `A ◀─ B ◀─ C`      거꾸로 그린 사슬 (`B -> A`, `C -> B`)
    """
    names = set(state.ALL)
    edges: set[tuple[str, str]] = set()
    root: str | None = None

    for line in text.splitlines():
        if "─▶" not in line and "◀─" not in line:
            continue

        #: 갈래의 뿌리는 `─┬` **앞**의 마지막 상태 이름이다.
        if "┬" in line:
            head = line.split("┬")[0]
            found = [word for word in re.findall(r"[A-Z_]+", head)
                     if word in names]
            root = found[-1] if found else None

        #: 이 줄이 갈래의 이어짐이면 **첫 이름만** 뿌리에 붙인다. 그리고
        #: 줄을 버리지 않고 아래 사슬 해석으로 흘려보낸다 — `├─▶ PIVOT ─▶
        #: DISCOVERY` 처럼 갈래 뒤에 사슬이 이어지는 모양이 실제로 쓰이고
        #: 있어서(`company/ARCHITECTURE.md`), 여기서 끊으면 그 뒤에 매단
        #: **없는 길이 조용히 통과한다** (독립 리뷰 실측).
        stripped = line.strip()
        if stripped.startswith(("├", "└")) and root is not None:
            for word in re.findall(r"[A-Z_]+", stripped):
                if word in names:
                    edges.add((root, word))
                    break

        #: 가로 사슬. 화살표 방향대로 이웃을 잇는다.
        chain = [piece for piece in re.split(r"(─▶|◀─)", line)]
        sequence: list[str] = []
        for piece in chain:
            if piece in ("─▶", "◀─"):
                sequence.append(piece)
                continue
            found = [word for word in re.findall(r"[A-Z_]+", piece)
                     if word in names]
            sequence.append(found[-1] if found else "")
        for index, piece in enumerate(sequence):
            if piece not in ("─▶", "◀─"):
                continue
            left = sequence[index - 1] if index else ""
            right = sequence[index + 1] if index + 1 < len(sequence) else ""
            if not left or not right:
                continue
            edges.add((left, right) if piece == "─▶" else (right, left))
    return edges


def table_edges() -> set[tuple[str, str]]:
    return {(source, target)
            for source, targets in state.ALLOWED.items()
            for target in targets}


class DiagramMatchesTheTableTest(unittest.TestCase):
    def setUp(self) -> None:
        text = STATE_FILE.read_text(encoding="utf-8")
        self.docstring = text.split('"""')[1]
        self.drawn = drawn_edges(self.docstring)
        self.table = table_edges()

    def test_the_parser_reads_something(self) -> None:
        """해석기가 아무것도 못 읽으면 아래 두 시험이 조용히 무의미해진다."""
        self.assertGreaterEqual(
            len(self.drawn), 10,
            f"그림에서 읽어 낸 간선이 너무 적다 — {sorted(self.drawn)}")

    def test_nothing_is_drawn_that_the_table_does_not_allow(self) -> None:
        """그림에만 있는 길은 **없는 길**이다. 읽는 사람을 속인다."""
        invented = sorted(self.drawn - self.table)
        self.assertEqual(
            invented, [],
            f"그림에는 있는데 ALLOWED 에는 없는 간선: {invented}")

    def test_every_allowed_edge_is_drawn_or_declared(self) -> None:
        """표에만 있는 길은 **안 보이는 길**이다. 그것이 ACP-0026 이었다."""
        missing = self.table - self.drawn
        undeclared = sorted(missing - set(NOT_READ_VERTICALLY)
                            - set(KNOWN_GAPS))
        self.assertEqual(
            undeclared, [],
            f"표에는 있는데 그림에도 목록에도 없는 간선: {undeclared}")

    def test_the_declared_lists_do_not_rot(self) -> None:
        """이미 그려졌거나 사라진 간선이 목록에 남아 있으면 목록이 거짓말이다."""
        for pair, why in {**NOT_READ_VERTICALLY, **KNOWN_GAPS}.items():
            with self.subTest(edge=pair):
                self.assertIn(pair, self.table,
                              f"표에 없는 간선이 목록에 남아 있다 ({why})")
                self.assertNotIn(
                    pair, self.drawn,
                    f"이미 그려져 있는데 목록에 남아 있다 ({why})")


if __name__ == "__main__":
    unittest.main()
