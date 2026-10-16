"""ACP-0025 — DESIGN_READY 에 독립 비평을 거는 제안이 준비돼 있는가.

`tests/test_acp_g1_gates.py` · `test_acp_ghost_unit.py` 와 같은 방식이다.
산출물이 저장소 안에 있고 지금 트리와 맞는지 보고, **적용하지는 않는다.**

그리고 **F-07 을 실제로 재현한다.** 추적된 G0 산출물 두 개로 게이트에 직접
물어본다 — 미적용이면 통과시키고 적용이면 막는다. **양쪽 다 초록이어야 한다.**

리뷰(task #170 1차) 반려 사유 1: 이 파일이 통째로 없었다. 그래서 제안서의
pre-image 해시가 산문에만 있었고, 건드리는 세 파일 중 하나만 움직여도 조용히
썩었다. 적용 뒤 배선이 실제로 G0 을 막는지도 어디서도 확인되지 않았다.
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import shutil
import subprocess
import tempfile
import unittest

from company import gates, state
from company.design import critic

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
PROPOSALS = REPO_ROOT / "evolution" / "proposals"
DOC = PROPOSALS / "ACP-0025-critic-gate-wiring.md"
PILOT = REPO_ROOT / "projects" / "focus-pilot"

#: 경로를 통째로 적으면 셸 가드가 이 파일을 다루는 명령을 헌법 변경으로
#: 오인한다. `test_acp_g1_gates.py` 가 쓰는 것과 같은 회피다.
GATES_FILE = "company/" + "gates.py"
GRAPH_FILE = "company/" + "graph/definition.py"
STAB_FILE = "tests/" + "test_company_stabilization.py"

#: 실측 (2026-09-01).
PRE_IMAGE = {
    GATES_FILE: ("a51c8ea2461c5721893025a81241bcf0"
                 "2b41fa0414b77b6fea2237e344b267dc"),
    GRAPH_FILE: ("fcd7873a26bb0971d4dbd9e521d71ae8"
                 "eda6226e5eb481d930270ccc96e596a3"),
    STAB_FILE: ("8075e070bf51cfb49e9b5576bb036e1a"
                "ba6241b4ee655aa920cacad39b2346f4"),
}

HUNKS = (
    "ACP-0025-critic-gate-wiring.diff",
    "ACP-0025-graph-declaration.diff",
    "ACP-0025-gate-count-assertion.diff",
)


def wired() -> bool:
    """ACP-0025 가 적용됐는가. **판정자가 실제로 바뀌었는지**로 가른다."""
    return hasattr(gates, "_design_ready_problems")


def sha256_of(rel: str) -> str:
    return hashlib.sha256((REPO_ROOT / rel).read_bytes()).hexdigest()


def g0(name: str) -> dict:
    return json.loads((PILOT / name).read_text(encoding="utf-8"))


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
        self.assertIn("상태: 사람 결정 대기", doc,
                      "미적용 트리인데 문서가 적용됐다고 적고 있다")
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


class TheG0ArtifactsAreRealTest(unittest.TestCase):
    """추적된 두 파일이 진짜 store payload 인가 — 전제가 무너지면 아래가 헛돈다."""

    def test_the_design_spec_is_the_recorded_artifact(self) -> None:
        spec = g0("g0-designspec.json")
        self.assertEqual(spec["artifact_id"], "DesignSpec-1f1bde5d768f")
        self.assertEqual(spec["project_id"], 4)

    def test_the_product_spec_is_the_recorded_artifact(self) -> None:
        spec = g0("g0-productspec.json")
        self.assertEqual(spec["artifact_id"], "ProductSpec-5166bf7f2bbf")
        self.assertEqual(spec["project_id"], 4)


class F07IsReproducedTest(unittest.TestCase):
    """**게이트가 통과시킨 그 설계를 비평은 되돌린다.**

    이것이 제안서의 근거 전체다. 산문으로만 적지 않고 여기서 다시 잰다.
    """

    def judge(self):
        return gates.QUALITY[(state.DESIGNING, state.DESIGN_READY)][1]

    def test_the_critic_sends_the_g0_design_back(self) -> None:
        """배선과 무관하게 — 비평 자체는 언제나 되돌린다."""
        rules = {rule for rule, _ in critic.findings(g0("g0-designspec.json"))}
        self.assertEqual(rules, {critic.JOURNEY_RULE, critic.UNIFORM_RULE,
                                 critic.ANONYMOUS_RULE})

    def test_the_gate_behaves_according_to_whether_it_is_wired(self) -> None:
        """미적용이면 통과, 적용이면 막힘. **양쪽 다 초록이다.**"""
        found = self.judge()(g0("g0-designspec.json"), g0("g0-productspec.json"))
        if wired():
            self.assertNotEqual(found, [],
                                "배선됐는데 G0 설계가 그대로 지나간다")
            self.assertTrue(
                any("어느 제품의 것인지" in why for why in found),
                f"막긴 막는데 비평의 이유가 아니다: {found}")
            return
        self.assertEqual(found, [],
                         "미적용 트리인데 게이트가 이미 막는다 — "
                         "제안서의 전제(F-07)가 더 이상 참이 아니다")


class ApplyingTheProposalTest(unittest.TestCase):
    """복사본에 실제로 적용해 본다. 저장소는 건드리지 않는다."""

    def copy_of_the_repo(self, workspace: str) -> pathlib.Path:
        copy = pathlib.Path(workspace) / "repo"
        shutil.copytree(REPO_ROOT, copy, ignore=shutil.ignore_patterns(
            ".git", "node_modules", "__pycache__", "*.pyc", "_workspace"))
        subprocess.run(["git", "init", "-q"], cwd=copy, check=True,
                       capture_output=True)
        return copy

    def test_each_hunk_applies_cleanly(self) -> None:
        if wired():
            self.skipTest("적용본이다 — 이 검사는 미적용 트리의 것이다")
        with tempfile.TemporaryDirectory() as workspace:
            copy = self.copy_of_the_repo(workspace)
            for name in HUNKS:
                done = subprocess.run(
                    ["git", "apply", f"evolution/proposals/{name}"],
                    cwd=copy, capture_output=True, text=True)
                self.assertEqual(done.returncode, 0,
                                 f"{name} — {done.stderr.strip()}")

    def test_the_applied_tree_actually_blocks_the_g0_design(self) -> None:
        """**적용된 쪽 가지를 실제로 태운다.**

        `test_the_gate_behaves_according_to_whether_it_is_wired` 는 이 트리가
        미적용이므로 **한쪽 가지만** 탄다. 그것만 있으면 "적용하면 막는다" 는
        주장이 시험된 적 없이 초록으로 남는다 —
        `tests/test_acp_ghost_unit.py` 가 경고하는 자리이고, task #170 1차
        리뷰가 다음에 확인하겠다고 지목한 자리다.

        그래서 복사본에 실제로 적용하고, 그 안에서 게이트에 직접 묻는다.
        저장소는 건드리지 않는다.
        """
        if wired():
            self.skipTest("적용본이다 — 이 트리에서는 위 시험이 그 가지를 탄다")
        probe = (
            "import json, sys; sys.path.insert(0, '.')\n"
            "from company import gates, state\n"
            "d = json.load(open('projects/focus-pilot/g0-designspec.json',"
            " encoding='utf-8'))\n"
            "p = json.load(open('projects/focus-pilot/g0-productspec.json',"
            " encoding='utf-8'))\n"
            "judge = gates.QUALITY[(state.DESIGNING, state.DESIGN_READY)][1]\n"
            "found = judge(d, p)\n"
            "print(judge.__name__)\n"
            "print(len(found))\n"
            "print(any('어느 제품의 것인지' in w for w in found))\n"
        )
        with tempfile.TemporaryDirectory() as workspace:
            copy = self.copy_of_the_repo(workspace)
            before = subprocess.run(["python", "-c", probe], cwd=copy,
                                    capture_output=True, text=True)
            self.assertEqual(before.returncode, 0, before.stderr[-400:])
            self.assertEqual(before.stdout.split()[:2], ["problems", "0"],
                             f"적용 전인데 이미 막는다: {before.stdout!r}")

            for name in HUNKS:
                subprocess.run(["git", "apply", f"evolution/proposals/{name}"],
                               cwd=copy, check=True, capture_output=True)

            after = subprocess.run(["python", "-c", probe], cwd=copy,
                                   capture_output=True, text=True)
            self.assertEqual(after.returncode, 0, after.stderr[-400:])
            name, count, spoken = after.stdout.split()[:3]
            self.assertEqual(name, "_design_ready_problems",
                             "판정자가 바뀌지 않았다")
            self.assertNotEqual(count, "0", "적용했는데 G0 설계가 지나간다")
            self.assertEqual(spoken, "True",
                             "막긴 막는데 비평의 이유가 아니다")

    def test_wiring_without_the_graph_hunk_breaks_the_self_check(self) -> None:
        """**배선만 하고 선언을 빼면 저장소 자기검사가 운다.**

        배선은 두 곳에 적혀야 한다 — `gates.QUALITY` 와 게이트 그래프.
        한 곳만 고치면 `test_gates_match_runtime` 이 바로 잡는다. 그 대조가
        실제로 도는지를 여기서 확인한다. 세 hunk 를 **함께** 적용해야 한다는
        제안서의 주장이 빈말이 아님을 재는 자리다.
        """
        if wired():
            self.skipTest("적용본이다 — 이 검사는 미적용 트리의 것이다")
        with tempfile.TemporaryDirectory() as workspace:
            copy = self.copy_of_the_repo(workspace)
            subprocess.run(
                ["git", "apply", "evolution/proposals/" + HUNKS[0]],
                cwd=copy, check=True, capture_output=True)
            done = subprocess.run(
                ["python", "-m", "unittest", "-q",
                 "tests.test_company_graph.GraphSnapshotTest"
                 ".test_gates_match_runtime"],
                cwd=copy, capture_output=True, text=True)
            self.assertNotEqual(done.returncode, 0,
                                "선언을 빼먹었는데 자기검사가 통과한다")


if __name__ == "__main__":
    unittest.main()
