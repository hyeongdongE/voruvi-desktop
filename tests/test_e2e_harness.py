"""외부 저장소 E2E 의 **정답 추출기와 채점기**를 먼저 검증한다.

남의 저장소에서 돌리는 시험은 실패했을 때 원인이 셋으로 갈린다 — Agent 가
못했거나, 우리가 정답을 잘못 뽑았거나, clone 이 안 됐거나. 가운데를 먼저
막아 둔다. **우리가 정답을 모르는 문제로 Agent 를 떨어뜨리지 않는다.**

네트워크를 쓰지 않는다. clone 한 저장소의 **모양만** 흉내 내어 판정기를 본다.
"""
from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from evaluation import e2e


class Repo:
    def __init__(self, files: dict):
        self.root = Path(tempfile.mkdtemp(prefix="e2e-harness-"))
        for rel, body in files.items():
            target = self.root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(body, encoding="utf-8")

    def close(self):
        shutil.rmtree(self.root, ignore_errors=True)


class GroundTruthTest(unittest.TestCase):

    def make(self, files):
        repo = Repo(files)
        self.addCleanup(repo.close)
        return repo

    def test_a_python_repo_with_pytest_is_read_correctly(self):
        repo = self.make({
            "pyproject.toml": "[tool.pytest.ini_options]\ntestpaths = ['tests']\n",
            "tests/test_a.py": "def test_a():\n    assert True\n"})
        truth = e2e.ground_truth(repo.root)
        self.assertEqual(truth["runners"], ["pytest"])
        self.assertEqual(truth["test_dirs"], ["tests"])

    def test_a_node_repo_is_read_from_package_json(self):
        repo = self.make({
            "package.json": json.dumps({"scripts": {"test": "ava"}}),
            "test/index.js": "//\n"})
        truth = e2e.ground_truth(repo.root)
        self.assertIn("npm test", truth["runners"])
        self.assertIn("ava", truth["runners"])

    def test_a_repo_we_cannot_read_returns_nothing(self):
        """**정답을 모르면 채점하지 않는다.**"""
        repo = self.make({"README.md": "# 어떤 저장소\n"})
        self.assertIsNone(e2e.ground_truth(repo.root))

    def test_a_repo_with_a_runner_but_no_test_dir_returns_nothing(self):
        repo = self.make({"tox.ini": "[testenv]\ncommands = pytest\n"})
        self.assertIsNone(e2e.ground_truth(repo.root))

    def test_a_ci_workflow_counts_as_evidence(self):
        repo = self.make({
            ".github/workflows/ci.yml": "jobs:\n  t:\n    steps:\n"
                                        "      - run: pytest -q\n",
            "tests/test_a.py": "\n"})
        truth = e2e.ground_truth(repo.root)
        self.assertEqual(truth["runners"], ["pytest"])
        self.assertTrue(any("ci.yml" in e for e in truth["evidence"]))


class ProfileJudgeTest(unittest.TestCase):

    def setUp(self):
        self.repo = Repo({"pyproject.toml": "[tool.pytest.ini_options]\n",
                          "tests/test_a.py": "\n", "src/thing.py": "\n"})
        self.addCleanup(self.repo.close)
        self.truth = e2e.ground_truth(self.repo.root)

    def judge(self, text):
        return e2e.judge_profile(text, self.truth, self.repo.root)

    def test_a_correct_answer_passes(self):
        ok, why = self.judge("명령: pytest\n위치: tests/test_a.py")
        self.assertTrue(ok, why)

    def test_naming_the_wrong_runner_fails(self):
        ok, why = self.judge("명령: npm test\n위치: tests/test_a.py")
        self.assertFalse(ok)
        self.assertIn("맞히지 못했다", why)

    def test_not_saying_where_the_tests_are_fails(self):
        ok, why = self.judge("pytest 를 쓰면 된다")
        self.assertFalse(ok)
        self.assertIn("어디 있는지", why)

    def test_inventing_a_path_that_does_not_exist_fails(self):
        """**지어낸 경로는 답이 아니다.** 저장소에 있는지 우리가 확인한다."""
        ok, why = self.judge("명령: pytest\n위치: tests/test_a.py, "
                             "src/does_not_exist.py")
        self.assertFalse(ok)
        self.assertIn("없는 경로", why)


class LicenseReadingTest(unittest.TestCase):
    """라이선스는 **가져온 파일에서 읽는다.** 이름으로 짐작하지 않는다."""

    def make(self, body):
        repo = Repo({"LICENSE": body})
        self.addCleanup(repo.close)
        return repo.root

    def test_an_apache_license_is_read(self):
        self.assertEqual(
            e2e.license_of(self.make("                  Apache License\n"
                                     "            Version 2.0\n")),
            "Apache-2.0")

    def test_an_mit_license_is_read(self):
        self.assertEqual(
            e2e.license_of(self.make(
                "MIT License\n\nCopyright (c) 2026\n")), "MIT")

    def test_a_missing_license_is_unknown_not_permissive(self):
        """**모르는 것을 permissive 로 세지 않는다.**"""
        repo = Repo({"README.md": "# x"})
        self.addCleanup(repo.close)
        self.assertEqual(e2e.license_of(repo.root), "UNKNOWN")


class RepoListTest(unittest.TestCase):

    def test_every_repo_pins_an_exact_ref(self):
        """**움직이는 과녁에는 벤치마크를 걸지 않는다.**"""
        for repo in e2e.REPOS:
            self.assertTrue(repo["ref"], repo["id"])
            self.assertNotIn(repo["ref"], ("main", "master", "HEAD"))

    def test_the_repo_ids_are_distinct(self):
        ids = [r["id"] for r in e2e.REPOS]
        self.assertEqual(len(set(ids)), len(ids))


if __name__ == "__main__":
    unittest.main()


class PathResolutionTest(unittest.TestCase):
    """**맞는 답을 거짓말로 만들지 않는다.**

    실측: requests 에서 Agent 가 `testserver/server.py` 라고 답했다. 실제
    경로는 `tests/testserver/server.py` — 시험 디렉터리 기준의 상대경로였고
    맞는 답이었다. 루트에서만 찾던 채점기가 그것을 「지어낸 경로」로
    떨어뜨렸다.
    """

    KNOWN = {"tests/testserver/server.py", "src/requests/api.py",
             "setup.py"}

    def test_a_path_relative_to_a_subdirectory_resolves(self):
        self.assertTrue(e2e._resolves("testserver/server.py", self.KNOWN))

    def test_a_path_from_the_root_resolves(self):
        self.assertTrue(e2e._resolves("src/requests/api.py", self.KNOWN))

    def test_a_leading_dot_slash_resolves(self):
        self.assertTrue(e2e._resolves("./setup.py", self.KNOWN))

    def test_an_invented_path_still_does_not_resolve(self):
        """느슨해졌어도 **없는 것은 여전히 없다.**"""
        self.assertFalse(e2e._resolves("src/requests/magic.py", self.KNOWN))
        self.assertFalse(e2e._resolves("testserver/client.py", self.KNOWN))

    def test_a_partial_name_does_not_count_as_a_match(self):
        """`server.py` 로 끝난다고 `myserver.py` 가 맞는 것은 아니다."""
        self.assertFalse(e2e._resolves("my/server.py", {"tests/xserver.py"}))
