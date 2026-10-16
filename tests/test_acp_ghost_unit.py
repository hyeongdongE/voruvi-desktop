"""ACP-0020 — 접힌 goal 이 실행 자리를 놓게 하는 제안이 준비돼 있는가.

`tests/test_durable.py::PendingPolicyPatchTest` 와 같은 방식이다. 산출물이 저장소
안에 있고 지금 트리와 맞는지 보고, **적용하지는 않는다.**

한 가지가 더 있다. 산출물이 있다는 것과 그 산출물이 **무언가를 고친다**는 것은
다르다. 그래서 결함을 임시 저장소에서 실제로 재현하고, 적용 여부에 따라 재현
결과가 뒤집히는 것까지 본다. 조건부인 이유는 사람이 언제 적용할지 모르기
때문이다 — 적용 전에도 적용 후에도 이 파일은 초록이어야 한다.

canonical `harness/` 는 읽기만 한다. 재현은 전부 `TempRepo` 안에서 돈다.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import os
import subprocess
import unittest
from pathlib import Path

from harness import cli as harness_cli
from harness import db as harness_db
from harness import durable
from harness import governor
from harness import states
from harness import tasks as harness_tasks
from tests.support import TempRepo

REPO_ROOT = Path(__file__).resolve().parent.parent
PROPOSALS = REPO_ROOT / "evolution" / "proposals"

DOC = PROPOSALS / "ACP-0020-abandon-releases-execution-seats.md"
HUNK_A = PROPOSALS / "ACP-0020-hunk-A-abandon-releases-seats.diff"
HUNK_B = PROPOSALS / "ACP-0020-hunk-B-overrun-names-judged-pid.diff"

TARGET_A = "harness/" + "cli.py"
TARGET_B = "harness/" + "governor.py"

#: 실측 (2026-08-27). 적용되면 달라진다 — 그때는 아래 시험이 '적용본' 쪽으로 간다.
PRE_IMAGE_A = ("8713517684f962c94e38106dd59d9b52"
               "461c0cf8fa0caf8d453e8a1a78f414fc")
PRE_IMAGE_B = ("29d247d286a09bdc1bc71eb4e42ee6c7"
               "3339c16fc1bd3e88b40a3f3e37f2f532")


def sha256_of(rel: str) -> str:
    return hashlib.sha256((REPO_ROOT / rel).read_bytes()).hexdigest()


def applied(rel: str, marker: str) -> bool:
    """이 트리에 이미 적용돼 있는가. 표식 한 줄로 가른다."""
    return marker in (REPO_ROOT / rel).read_text(encoding="utf-8")


#: 적용 여부를 가르는 표식. 사람이 적용하면 이 문자열이 대상 파일에 생긴다.
MARKER_A = "실행 자리를 비우려고 BLOCKED 로 보낸 task"
MARKER_B = 'judged = entry.get("anchor_pid")'


class ProposalArtifactsTest(unittest.TestCase):
    """산출물이 있고, 지금 트리와 맞고, 실제로 적용 가능한가."""

    def text(self, path: Path) -> str:
        self.assertTrue(path.is_file(), f"산출물이 없다 — {path}")
        return path.read_text(encoding="utf-8")

    def test_document_and_both_hunks_exist(self) -> None:
        doc = self.text(DOC)
        for name in (HUNK_A.name, HUNK_B.name):
            self.assertIn(name, doc, f"문서가 {name} 을 가리키지 않는다")

    def test_document_carries_the_standard_header(self) -> None:
        doc = self.text(DOC)
        for required in ("pre-image sha256", "## 적용", TARGET_A, TARGET_B):
            self.assertIn(required, doc, f"머리에 {required!r} 가 없다")
        #: **상태 문구는 트리를 따라간다.** 무조건 "사람 결정 대기" 를 요구하면,
        #: 적용된 뒤에도 문서가 거짓을 유지해야 통과한다 — 시험이 기록을 낡은
        #: 채로 붙들어 두는 셈이다. 이 파일이 이미 쓰는 `applied()` 갈래를
        #: 여기서도 쓴다.
        if applied(TARGET_A, MARKER_A):
            self.assertIn("상태: 적용됨", doc,
                          "적용본인데 문서가 아직 미적용이라고 적고 있다")
            self.assertNotIn("상태: 사람 결정 대기", doc)
            return
        self.assertIn("상태: 사람 결정 대기", doc,
                      "미적용 트리인데 문서가 적용됐다고 적고 있다")
        self.assertNotIn("상태: 적용됨", doc)

    def test_pre_image_hashes_match_this_tree(self) -> None:
        """적용 전이면 해시가 문서와 같아야 한다. 적용 후면 표식이 있어야 한다."""
        for rel, recorded, marker in ((TARGET_A, PRE_IMAGE_A, MARKER_A),
                                      (TARGET_B, PRE_IMAGE_B, MARKER_B)):
            with self.subTest(target=rel):
                if applied(rel, marker):
                    self.assertNotEqual(
                        sha256_of(rel), recorded,
                        f"{rel} 이 적용본인데 pre-image 해시와 같다")
                    continue
                self.assertEqual(
                    sha256_of(rel), recorded,
                    f"{rel} 이 바뀌었는데 문서의 pre-image sha256 이 그대로다")
                self.assertIn(recorded, self.text(DOC))

    def test_each_hunk_applies_cleanly(self) -> None:
        """`git apply --check` 를 실제로 돌린다. 적용본에서는 역방향으로 확인한다."""
        for path, rel, marker in ((HUNK_A, TARGET_A, MARKER_A),
                                  (HUNK_B, TARGET_B, MARKER_B)):
            with self.subTest(hunk=path.name):
                argv = ["git", "apply", "--check"]
                if applied(rel, marker):
                    argv.append("--reverse")
                done = subprocess.run(
                    [*argv, str(path)], cwd=str(REPO_ROOT),
                    capture_output=True, text=True)
                self.assertEqual(
                    done.returncode, 0,
                    f"{path.name} 이 적용되지 않는다 — {done.stderr.strip()}")

    def test_each_marker_lives_in_its_own_hunk(self) -> None:
        """표식과 패치가 묶여 있어야 한다.

        `applied()` 는 표식 한 줄로 적용 여부를 가른다. 그 표식이 정작 패치에
        없으면 조건부 시험이 영원히 '적용 전' 분기만 타면서 조용히 통과한다.
        """
        for path, marker in ((HUNK_A, MARKER_A), (HUNK_B, MARKER_B)):
            with self.subTest(hunk=path.name):
                self.assertIn(marker, self.text(path),
                              f"{path.name} 이 자기 표식을 담고 있지 않다")

    def test_each_hunk_touches_exactly_one_file(self) -> None:
        """두 hunk 는 독립이다. 하나만 적용할 수 있어야 한다."""
        for path, rel in ((HUNK_A, TARGET_A), (HUNK_B, TARGET_B)):
            with self.subTest(hunk=path.name):
                headers = [l for l in self.text(path).splitlines()
                           if l.startswith("--- a/")]
                self.assertEqual(headers, [f"--- a/{rel}"])

    def test_document_records_the_measurement_and_the_excluded_guesses(self) -> None:
        """근거가 없으면 제안이 아니라 의견이다."""
        doc = self.text(DOC)
        for fact in ("live_units", "#119", "104분", "anchor_pid"):
            self.assertIn(fact, doc, f"실측 {fact!r} 가 문서에 없다")
        self.assertIn("배제된 가설", doc, "틀린 가설을 배제한 근거가 없다")
        self.assertIn("reclaim", doc, "reclaim 가설을 배제한 기록이 없다")

    def test_the_proposal_is_not_applied_by_this_repository_itself(self) -> None:
        """에이전트는 적용하지 않는다. 적용은 사람의 결정이다."""
        doc = self.text(DOC)
        self.assertIn("에이전트는 적용하지 않았다", doc)


class GhostSeatReproductionTest(unittest.TestCase):
    """결함을 임시 저장소에서 **실제로** 재현한다.

    산출물이 있다는 것과 그것이 무언가를 고친다는 것은 다르다. 여기서 보는 것은
    "접은 뒤에도 자리가 남아 있는가" 하나뿐이고, 적용 여부에 따라 답이 뒤집힌다.
    """

    def setUp(self) -> None:
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        self.repo.write(".gitignore", "_workspace/\n")
        self.conn = harness_db.connect(self.repo.root)
        self.addCleanup(self.conn.close)

    def run_cli(self, *argv: str) -> int:
        origin = os.getcwd()
        os.chdir(self.repo.root)
        try:
            sink = io.StringIO()
            with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
                return harness_cli.main(list(argv))
        finally:
            os.chdir(origin)

    def a_started_task(self) -> tuple[int, int]:
        goal_id = harness_tasks.create_goal(self.conn, "임시 goal")
        task_id = harness_tasks.create_task(
            self.conn, goal_id=goal_id, objective="자리를 하나 쥔다",
            acceptance_criteria=["아무것도 아니다"],
            validation={"test_command": "python -c 'pass'"})
        harness_tasks.refresh_ready(self.conn, goal_id)
        self.assertEqual(self.run_cli("task", "start", str(task_id)), 0)
        return goal_id, task_id

    def status_of(self, task_id: int) -> str:
        return harness_tasks.resolve_task(self.conn, task_id)["status"]

    def test_a_started_task_occupies_an_execution_seat(self) -> None:
        """전제 확인 — 이것이 성립하지 않으면 아래 시험은 아무 말도 하지 않는다."""
        _, task_id = self.a_started_task()
        self.assertEqual(self.status_of(task_id), states.RUNNING)
        self.assertIsNotNone(durable.unit_for_task(task_id, root=self.repo.root))
        seats = governor.occupancy(self.conn, root=self.repo.root)
        self.assertIn(task_id, seats["db_running"])

    def test_abandoning_a_goal_leaves_or_frees_the_seat(self) -> None:
        """**적용 전이면 자리가 남고, 적용 후면 비워진다.**"""
        goal_id, task_id = self.a_started_task()
        self.assertEqual(
            self.run_cli("goal", "abandon", "--id", str(goal_id),
                         "--reason", "재적재한다"), 0)

        status = self.status_of(task_id)
        unit = durable.unit_for_task(task_id, root=self.repo.root)
        seats = governor.occupancy(self.conn, root=self.repo.root)

        if applied(TARGET_A, MARKER_A):
            self.assertEqual(status, states.BLOCKED,
                             "적용본인데 task 가 RUNNING 으로 남았다")
            self.assertIsNone(unit, "적용본인데 실행 단위가 놓이지 않았다")
            self.assertNotIn(task_id, seats["db_running"])
            return

        # 적용 전 — 이것이 F-18 이 재현되는 모습이다.
        self.assertEqual(status, states.RUNNING,
                         "적용 전인데 task 가 이미 정리됐다 — 재현이 성립하지 않는다")
        self.assertIsNotNone(unit, "적용 전인데 실행 단위가 이미 놓였다")
        self.assertIn(task_id, seats["db_running"],
                      "접힌 goal 의 task 가 자리를 쥐고 있어야 재현이다")

    def test_blocking_the_task_directly_always_frees_the_seat(self) -> None:
        """메커니즘은 이미 있다 — `goal abandon` 이 그것을 부르지 않을 뿐이다.

        이 시험은 적용 전후 모두 같은 답이어야 한다. 배제된 가설 2("reclaim 이
        필요하다")가 틀렸다는 근거가 여기 있다.
        """
        _, task_id = self.a_started_task()
        self.assertEqual(
            self.run_cli("task", "block", str(task_id), "--reason", "닫는다"), 0)
        self.assertEqual(self.status_of(task_id), states.BLOCKED)
        self.assertIsNone(durable.unit_for_task(task_id, root=self.repo.root))
        seats = governor.occupancy(self.conn, root=self.repo.root)
        self.assertNotIn(task_id, seats["db_running"])

    def test_liveness_names_the_pid_it_actually_judged(self) -> None:
        """배제된 가설 1 의 근거 — 판정은 **자기가 본 pid** 를 적는다.

        닻의 **존재**를 단언하지 않는다. `session_anchor()` 는 조상 사슬 모양에
        달렸고 `durable` 자신이 `None` 을 정상 결과로 선언한다 — 고아 프로세스로
        스위트를 돌리면(`nohup`·`setsid`) 닻이 없다. 그것을 단언하면 같은 코드가
        실행 방식에 따라 다른 결과를 내고, `tests/test_durable.py` 가 `orphan()`
        헬퍼로 이미 없앤 의존을 되살리는 것이다.

        여기서 재는 것은 **규칙**이다 — `judged = anchor_pid or pid`.
        ACP-0020 hunk B 가 폭주 진단문에 심으려는 바로 그 규칙이고, 닻이 있든
        없든 성립한다.
        """
        _, task_id = self.a_started_task()
        entry = durable.unit_for_task(task_id, root=self.repo.root)
        self.assertIsNotNone(entry)

        judged = entry.get("anchor_pid") or entry.get("pid")
        self.assertTrue(judged, "판정할 pid 가 기록에 없다")
        verdict = durable.liveness(entry)
        self.assertEqual(verdict.verdict, durable.ALIVE)
        self.assertIn(str(judged), verdict.reason,
                      "판정 문장이 실제로 본 pid 를 적지 않는다")

        # 닻이 있을 때만: 취득 pid 와 판정 pid 가 다를 수 있고, 그때 진단문이
        # 취득 pid 를 적으면 조사가 틀린 곳으로 간다 (hunk B 가 고치는 것).
        if entry.get("anchor_pid") and entry["anchor_pid"] != entry["pid"]:
            self.assertNotEqual(str(judged), str(entry["pid"]))


if __name__ == "__main__":
    unittest.main()
