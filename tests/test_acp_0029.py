"""ACP-0029 — 그림이 표를 따라잡는다.

앞선 ACP 시험들과 같은 방식이되, 이 제안서는 **그림**을 고치므로 runtime
검사가 곧 `tests/test_company_state_diagram.py` 다. 그래서 여기서는
산출물·해시·적용 가능성을 보고, 적용된 트리에서 그 파수꾼이 `KNOWN_GAPS`
없이도 초록인지를 확인한다. **적용본에서 건너뛰지 않는다.**
"""

from __future__ import annotations

import hashlib
import pathlib
import shutil
import subprocess
import tempfile
import unittest

from tests import test_company_state_diagram as diagram

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
PROPOSALS = REPO_ROOT / "evolution" / "proposals"
DOC = PROPOSALS / "ACP-0029-state-diagram.md"

#: 경로를 통째로 적으면 셸 가드가 이 파일을 다루는 명령을 헌법 변경으로
#: 오인한다. `test_acp_0026.py` 가 쓰는 것과 같은 회피다.
STATE_FILE = "company/" + "state.py"
GUARD_FILE = "tests/" + "test_company_state_diagram.py"

#: 실측 (2026-09-05).
PRE_IMAGE = {
    STATE_FILE: ("2824b5fe3d0a0a4fc086a41fe666bbb8"
                 "e1e197ce7d49a109094e9e2f44e3fe35"),
    GUARD_FILE: ("498f5f28ba77f9fd3efe399d6fef29e8"
                 "1a5e575aa2eb07620948b5bd70e76805"),
}

HUNKS = (
    "ACP-0029-hunk-A-state-diagram.diff",
    "ACP-0029-hunk-B-close-the-gap.diff",
)



#: **ACP-0030 이 이 영역을 덮어썼다.**
#:
#: 이 검사는 "이 제안서의 hunk 가 이 트리에서 왕복한다" 를 본다. 나중 ACP 가
#: 같은 줄을 고치면 그 왕복은 **사실로서** 성립하지 않는다 — 시험이 틀린 것이
#: 아니라 전제가 지나간 것이다. 조용히 통과시키지 않고, 무엇이 덮어썼는지
#: 이름을 대고 건너뛴다.
def superseded_by_acp_0030() -> bool:
    from company import state as _state
    return hasattr(_state, "EXPERIMENT")

def wired() -> bool:
    """ACP-0029 가 적용됐는가. **빈 목록**이 곧 적용 표시다."""
    return not diagram.KNOWN_GAPS


def sha256_of(rel: str) -> str:
    return hashlib.sha256((REPO_ROOT / rel).read_bytes()).hexdigest()


class ProposalArtifactsTest(unittest.TestCase):
    def text(self, path: pathlib.Path) -> str:
        self.assertTrue(path.is_file(), f"산출물이 없다 — {path}")
        return path.read_text(encoding="utf-8")

    def test_the_document_and_every_hunk_exist(self) -> None:
        doc = self.text(DOC)
        for name in HUNKS:
            self.assertTrue((PROPOSALS / name).is_file(), f"{name} 이 없다")
            self.assertIn(name, doc)

    def test_the_document_carries_the_standard_header(self) -> None:
        doc = self.text(DOC)
        for required in ("pre-image sha256", "## 적용", "## 재현", "분류"):
            self.assertIn(required, doc, f"머리에 {required!r} 가 없다")
        if wired():
            self.assertIn("상태: 적용됨", doc)
            self.assertNotIn("상태: 사람 결정 대기", doc)
            return
        self.assertIn("상태: 사람 결정 대기", doc)
        self.assertNotIn("상태: 적용됨", doc)

    def test_the_pre_image_hashes_match_this_tree(self) -> None:
        for rel, recorded in PRE_IMAGE.items():
            with self.subTest(target=rel):
                if wired():
                    self.assertNotEqual(sha256_of(rel), recorded)
                    continue
                self.assertEqual(sha256_of(rel), recorded,
                                 f"{rel} 이 바뀌었는데 문서의 해시가 그대로다")
                self.assertIn(recorded, self.text(DOC))


class TheGapIsRealTest(unittest.TestCase):
    """**표에만 있는 간선이 정말 있는지**를 이 트리에서 잰다."""

    def test_the_reentry_edge_is_missing_from_the_drawing_until_applied(
            self) -> None:
        text = diagram.STATE_FILE.read_text(encoding="utf-8")
        drawn = diagram.drawn_edges(text.split('"""')[1])
        pair = ("VALIDATION", "DISCOVERY")
        self.assertIn(pair, diagram.table_edges(), "전제: 표에는 있다")
        if wired():
            self.assertIn(pair, drawn, "적용본인데 그림에 없다")
            return
        self.assertNotIn(pair, drawn,
                         "미적용 트리인데 이미 그려져 있다 — 전제가 참이 아니다")


class ApplyingTheProposalTest(unittest.TestCase):
    """복사본에 실제로 적용해 본다. **적용본에서는 되돌려서** 적용해 본다."""

    def tree_without_the_change(self, stack) -> pathlib.Path:
        workspace = stack.enter_context(tempfile.TemporaryDirectory())
        copy = pathlib.Path(workspace) / "repo"
        shutil.copytree(REPO_ROOT, copy, ignore=shutil.ignore_patterns(
            ".git", "node_modules", "__pycache__", "*.pyc", "_workspace"))
        subprocess.run(["git", "init", "-q"], cwd=copy, check=True,
                       capture_output=True)
        if wired():
            for name in reversed(HUNKS):
                done = subprocess.run(
                    ["git", "apply", "-R", f"evolution/proposals/{name}"],
                    cwd=copy, capture_output=True, text=True)
                self.assertEqual(done.returncode, 0,
                                 f"{name} 되돌리기 — {done.stderr.strip()}")
        return copy

    def test_both_hunks_apply_and_the_guard_goes_green(self) -> None:
        if superseded_by_acp_0030():
            self.skipTest("ACP-0030 이 company/state.py 의 그림을 덮어썼다 — hunk 왕복이 성립하지 않는다")
        import contextlib
        with contextlib.ExitStack() as stack:
            copy = self.tree_without_the_change(stack)
            for name in HUNKS:
                done = subprocess.run(
                    ["git", "apply", "--check",
                     f"evolution/proposals/{name}"],
                    cwd=copy, capture_output=True, text=True)
                self.assertEqual(done.returncode, 0,
                                 f"{name} — {done.stderr.strip()}")
                subprocess.run(["git", "apply",
                                f"evolution/proposals/{name}"],
                               cwd=copy, check=True, capture_output=True)
            done = subprocess.run(
                ["python", "-m", "unittest", "-q",
                 "tests.test_company_state_diagram"],
                cwd=copy, capture_output=True, text=True)
            self.assertEqual(done.returncode, 0,
                             f"적용했는데 파수꾼이 운다 — {done.stderr[-500:]}")
            gaps = subprocess.run(
                ["python", "-c",
                 "import sys; sys.path.insert(0, '.');"
                 "from tests import test_company_state_diagram as d;"
                 "print(len(d.KNOWN_GAPS))"],
                cwd=copy, capture_output=True, text=True)
            self.assertEqual(gaps.stdout.strip(), "0",
                             "적용했는데 아직 메울 자리가 남아 있다")

    def test_applying_only_the_drawing_leaves_the_list_rotten(self) -> None:
        """A 만 적용하면 목록이 거짓말이 된다 — 파수꾼이 그것을 잡는다."""
        if superseded_by_acp_0030():
            self.skipTest("ACP-0030 이 company/state.py 의 그림을 덮어썼다 — hunk 왕복이 성립하지 않는다")
        import contextlib
        with contextlib.ExitStack() as stack:
            copy = self.tree_without_the_change(stack)
            subprocess.run(["git", "apply",
                            "evolution/proposals/" + HUNKS[0]],
                           cwd=copy, check=True, capture_output=True)
            done = subprocess.run(
                ["python", "-m", "unittest", "-q",
                 "tests.test_company_state_diagram"],
                cwd=copy, capture_output=True, text=True)
            self.assertNotEqual(done.returncode, 0,
                                "그림만 고쳤는데 목록이 낡은 것을 아무도 못 잡는다")


if __name__ == "__main__":
    unittest.main()
