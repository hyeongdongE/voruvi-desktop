"""Git 격리와 rollback 테스트 — 실제 git worktree 를 쓴다.

가짜 git 을 흉내 내지 않는다. 임시 저장소에 진짜 커밋을 만들고 진짜 worktree 를
붙여 본다. 그래야 "commit hash 를 기록한다" 가 실제로 되는지 알 수 있다.
"""

import json
import subprocess
import unittest
from pathlib import Path

from harness import db, evolve, isolate, states, tasks

from tests.support import TempRepo

PASSING = (
    "import unittest\n\n\n"
    "class T(unittest.TestCase):\n"
    "    def test_a(self):\n        self.assertTrue(True)\n"
    "    def test_b(self):\n        self.assertTrue(True)\n"
)
FAILING = (
    "import unittest\n\n\n"
    "class T(unittest.TestCase):\n"
    "    def test_a(self):\n        self.assertTrue(True)\n"
    "    def test_b(self):\n        self.fail('후보가 깨뜨렸다')\n"
)
EXTRA = PASSING + (
    "\nclass More(unittest.TestCase):\n"
    "    def test_c(self):\n        self.assertTrue(True)\n"
)
COMMAND = "python -m unittest discover -s tests -t . -q"


class GitRepo(TempRepo):
    """커밋이 있는 임시 저장소."""

    def commit_all(self, message: str) -> str:
        self._git("add", "-A")
        self._git("commit", "-m", message)
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=str(self.root),
            capture_output=True, text=True, check=True,
        ).stdout.strip()


class IsolationTestBase(unittest.TestCase):
    def setUp(self):
        self.repo = GitRepo()
        self.addCleanup(self.repo.cleanup)
        self.addCleanup(isolate.remove, self.repo.root, "p-0001")
        self.repo.write(".gitignore", "_workspace/\n")
        self.repo.write("tests/__init__.py", "")
        self.repo.write("tests/test_thing.py", PASSING)
        self.commit = self.repo.commit_all("chore: init")


class WorktreeTest(IsolationTestBase):
    def test_head_commit_is_real(self):
        self.assertEqual(isolate.head_commit(self.repo.root), self.commit)
        self.assertEqual(len(self.commit), 40)

    def test_worktree_is_created_outside_the_repository(self):
        iso = isolate.create(self.repo.root, "p-0001")
        try:
            self.assertTrue(iso.path.is_dir())
            self.assertTrue((iso.path / "tests" / "test_thing.py").is_file())
            with self.assertRaises(ValueError):
                iso.path.relative_to(self.repo.root)
        finally:
            isolate.remove(self.repo.root, "p-0001")

    def test_worktree_does_not_disturb_the_code_fingerprint(self):
        """저장소 안에 만들면 실험할 때마다 진행 중 task 의 근거가 STALE 이 된다."""
        from harness import fingerprint

        before = fingerprint.worktree_fingerprint(self.repo.root)
        iso = isolate.create(self.repo.root, "p-0001")
        try:
            self.assertEqual(
                before, fingerprint.worktree_fingerprint(self.repo.root)
            )
        finally:
            isolate.remove(self.repo.root, "p-0001")

    def test_changes_in_the_worktree_do_not_touch_the_repository(self):
        iso = isolate.create(self.repo.root, "p-0001")
        try:
            (iso.path / "tests" / "test_thing.py").write_text(FAILING, "utf-8")
            self.assertEqual(
                (self.repo.root / "tests" / "test_thing.py").read_text("utf-8"),
                PASSING,
            )
        finally:
            isolate.remove(self.repo.root, "p-0001")

    def test_remove_is_idempotent(self):
        isolate.create(self.repo.root, "p-0001")
        isolate.remove(self.repo.root, "p-0001")
        isolate.remove(self.repo.root, "p-0001")   # 두 번 불러도 조용해야 한다
        self.assertFalse(isolate.worktree_path(self.repo.root, "p-0001").exists())

    def test_missing_commits_are_reported_not_guessed(self):
        empty = TempRepo()
        self.addCleanup(empty.cleanup)
        with self.assertRaises(isolate.IsolationError) as ctx:
            isolate.create(empty.root, "p-0001")
        self.assertIn("커밋이 없어", str(ctx.exception))


class CompareTest(IsolationTestBase):
    def compare(self, candidate_source):
        iso = isolate.create(self.repo.root, "p-0001")
        self.addCleanup(isolate.remove, self.repo.root, "p-0001")

        def apply(worktree: Path):
            (worktree / "tests" / "test_thing.py").write_text(
                candidate_source, encoding="utf-8"
            )

        return isolate.compare(self.repo.root, iso, COMMAND, apply)

    def test_identical_candidate_shows_no_change(self):
        result = self.compare(PASSING)
        self.assertEqual(result["regressions"], [])
        self.assertFalse(result["improved"])
        self.assertEqual(result["baseline"]["passed"], result["candidate"]["passed"])

    def test_breaking_candidate_is_reported_as_regression(self):
        result = self.compare(FAILING)
        self.assertTrue(result["regressions"])
        self.assertFalse(result["improved"])
        self.assertGreater(
            result["candidate"]["failures"], result["baseline"]["failures"]
        )

    def test_adding_tests_is_reported_as_improvement(self):
        result = self.compare(EXTRA)
        self.assertEqual(result["regressions"], [])
        self.assertTrue(result["improved"])
        self.assertGreater(
            result["candidate"]["passed"], result["baseline"]["passed"]
        )

    def test_result_records_the_base_commit(self):
        result = self.compare(PASSING)
        self.assertEqual(result["base_commit"], self.commit)

    def test_baseline_repository_is_untouched_after_comparison(self):
        self.compare(FAILING)
        self.assertEqual(
            (self.repo.root / "tests" / "test_thing.py").read_text("utf-8"), PASSING
        )


# ------------------------------------------------------------------ rollback

SKILL = """---
name: demo
description: 데모
---

# 데모

## 절차

1. 한다
"""


class RollbackTest(unittest.TestCase):
    def setUp(self):
        self.repo = GitRepo()
        self.addCleanup(self.repo.cleanup)
        self.repo.write(".gitignore", "_workspace/\n")
        self.repo.write(".claude/skills/demo/SKILL.md", SKILL)
        self.repo.write("tests/__init__.py", "")
        self.repo.write("tests/test_smoke.py", PASSING)
        for name in ("proposals", "candidates", "experiments", "promoted",
                     "rejected", "archive"):
            (self.repo.root / "evolution" / name).mkdir(parents=True, exist_ok=True)
        self.commit = self.repo.commit_all("chore: init")

        self.conn = db.connect(self.repo.root)
        self.addCleanup(self.conn.close)
        goal_id = tasks.create_goal(self.conn, "목표")
        for objective in ("a", "b"):
            task_id = tasks.create_task(
                self.conn, goal_id, objective, acceptance_criteria=["기준"]
            )
            tasks.refresh_ready(self.conn, goal_id)
            for target in (states.RUNNING, states.VERIFYING, states.REVIEWING,
                           states.COMPLETED):
                tasks.transition(self.conn, task_id, target, "orchestrator")
            tasks.add_finding(
                self.conn, task_id, "test_quality", "major",
                f"{objective}: 실패 케이스 테스트가 없다",
            )

        self.proposal = evolve.analyze(
            self.conn, self.repo.root, ".claude/skills/demo"
        )[0][0]
        evolve.scaffold(self.repo.root, self.proposal)
        self.result = evolve.apply_promotion(
            self.conn, self.repo.root, self.proposal.ref
        )

    def skill(self) -> str:
        return (self.repo.root / ".claude/skills/demo/SKILL.md").read_text("utf-8")

    def test_promotion_records_the_four_rollback_fields(self):
        for key in ("candidate_id", "eval_result", "promotion_reason", "commit_hash"):
            self.assertIn(key, self.result, key)
        self.assertEqual(self.result["candidate_id"], self.proposal.ref)
        self.assertEqual(self.result["commit_hash"], self.commit)
        self.assertIn("gates", self.result["eval_result"])

    def test_rollback_restores_the_previous_version(self):
        self.assertNotEqual(self.skill(), SKILL)
        evolve.rollback(
            self.conn, self.repo.root, self.proposal.ref, "실사용에서 혼란을 줌"
        )
        self.assertEqual(self.skill(), SKILL)

    def test_rollback_is_itself_recorded(self):
        record = evolve.rollback(
            self.conn, self.repo.root, self.proposal.ref, "회귀 발견"
        )
        self.assertEqual(record["reason"], "회귀 발견")
        self.assertEqual(
            record["reverted_promotion"]["commit_hash"], self.commit
        )
        archived = list(
            (self.repo.root / "evolution" / "archive").glob("*-rolled-back-*.json")
        )
        self.assertEqual(len(archived), 1)

    def test_promotion_record_is_marked_not_erased(self):
        """되돌렸다는 사실도 이력이다. 승격 기록을 지우면 안 된다."""
        evolve.rollback(self.conn, self.repo.root, self.proposal.ref, "이유")
        promoted = json.loads(
            (self.repo.root / "evolution" / "promoted"
             / f"{self.proposal.ref}.json").read_text(encoding="utf-8")
        )
        self.assertFalse(promoted["applied"])
        self.assertTrue(promoted["rolled_back"])
        self.assertEqual(promoted["rollback_reason"], "이유")
        self.assertEqual(promoted["promotion_reason"], self.result["promotion_reason"])

    def test_rolling_back_twice_is_refused(self):
        evolve.rollback(self.conn, self.repo.root, self.proposal.ref, "이유")
        with self.assertRaises(PermissionError):
            evolve.rollback(self.conn, self.repo.root, self.proposal.ref, "또")

    def test_rollback_without_promotion_is_refused(self):
        with self.assertRaises(PermissionError):
            evolve.rollback(self.conn, self.repo.root, "p-9999", "이유")

    def test_reopened_proposal_can_be_experimented_again(self):
        """되돌린 뒤에는 다시 실험할 수 있어야 한다 — 닫힌 채로 두면 고칠 수 없다."""
        evolve.rollback(self.conn, self.repo.root, self.proposal.ref, "이유")
        record = evolve.experiment(
            self.conn, self.repo.root, self.proposal.ref, run_tests=False
        )
        self.assertIn(record.verdict, ("promote", "reject"))


if __name__ == "__main__":
    unittest.main()
