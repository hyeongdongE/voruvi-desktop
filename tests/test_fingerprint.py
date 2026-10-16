import subprocess
import unittest

from harness import fingerprint

from tests.support import TempRepo


class FingerprintTest(unittest.TestCase):
    def setUp(self):
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)

    def test_stable_across_calls(self):
        self.repo.write("a.py", "print(1)\n")
        first = fingerprint.worktree_fingerprint(self.repo.root)
        second = fingerprint.worktree_fingerprint(self.repo.root)
        self.assertEqual(first, second)

    def test_changes_when_content_changes(self):
        self.repo.write("a.py", "print(1)\n")
        before = fingerprint.worktree_fingerprint(self.repo.root)
        self.repo.write("a.py", "print(2)\n")
        self.assertNotEqual(before, fingerprint.worktree_fingerprint(self.repo.root))

    def test_changes_when_file_added(self):
        self.repo.write("a.py", "print(1)\n")
        before = fingerprint.worktree_fingerprint(self.repo.root)
        self.repo.write("b.py", "print(1)\n")
        self.assertNotEqual(before, fingerprint.worktree_fingerprint(self.repo.root))

    def test_ignores_gitignored_paths(self):
        """_workspace/ 안의 DB 가 바뀌었다고 코드 지문이 흔들리면 안 된다."""
        self.repo.write(".gitignore", "_workspace/\n")
        self.repo.write("a.py", "print(1)\n")
        before = fingerprint.worktree_fingerprint(self.repo.root)
        self.repo.write("_workspace/harness.db", "noise")
        self.assertEqual(before, fingerprint.worktree_fingerprint(self.repo.root))

    def test_head_ref_without_commits(self):
        self.assertEqual(fingerprint.head_ref(self.repo.root), "no-commits")

    def test_head_ref_after_commit(self):
        self.repo.write("a.py", "print(1)\n")
        subprocess.run(["git", "add", "-A"], cwd=self.repo.root, check=True,
                       capture_output=True)
        subprocess.run(["git", "commit", "-m", "chore: init"], cwd=self.repo.root,
                       check=True, capture_output=True)
        self.assertEqual(len(fingerprint.head_ref(self.repo.root)), 40)


if __name__ == "__main__":
    unittest.main()
