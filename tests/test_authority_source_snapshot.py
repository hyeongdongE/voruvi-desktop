"""Dirty-source capture for Worker execution is exact and excludes state."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from deploy.authority import source_snapshot
from deploy.authority.source_snapshot import (
    SnapshotError, capture, source_identity, verify_snapshot,
)


def _git(root: Path, *args: str) -> None:
    subprocess.run(("git", *args), cwd=root, check=True, capture_output=True)


class SourceSnapshotTests(unittest.TestCase):
    def _repo(self, root: Path) -> Path:
        repo = root / "repo"
        repo.mkdir()
        _git(repo, "init", "-q")
        (repo / "source.txt").write_text("committed", encoding="utf-8")
        state = repo / "_workspace"
        state.mkdir()
        (state / "harness.db").write_text("private state", encoding="utf-8")
        _git(repo, "add", "source.txt", "_workspace/harness.db")
        _git(repo, "-c", "user.email=test@example.invalid", "-c",
             "user.name=Test", "commit", "-qm", "baseline")
        (repo / "source.txt").write_text("dirty tracked", encoding="utf-8")
        (repo / "untracked.py").write_text("dirty untracked", encoding="utf-8")
        return repo

    def test_dirty_tracked_and_untracked_bytes_are_exact_without_state(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo = self._repo(root)
            expected = source_identity(repo)
            manifest = capture(repo, root / "snapshot")
            snapshot = root / "snapshot"
            self.assertEqual(manifest["source_sha256"], expected["source_sha256"])
            self.assertEqual(manifest["head"], expected["head"])
            self.assertEqual((snapshot / "source.txt").read_text(), "dirty tracked")
            self.assertEqual((snapshot / "untracked.py").read_text(), "dirty untracked")
            self.assertFalse((snapshot / "_workspace").exists())
            stored = json.loads((snapshot / "source-snapshot-manifest.json").read_text())
            self.assertEqual(stored["files"], expected["files"])
            self.assertEqual(verify_snapshot(snapshot, expected=expected), stored)

    def test_snapshot_tampering_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo = self._repo(root)
            snapshot = root / "snapshot"
            capture(repo, snapshot)
            (snapshot / "source.txt").write_text("changed", encoding="utf-8")
            with self.assertRaisesRegex(SnapshotError, "differs"):
                verify_snapshot(snapshot)

    def test_same_source_has_same_fingerprint_and_excluded_state_does_not_change_it(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo = self._repo(root)
            first = source_identity(repo)
            (repo / "_workspace" / "harness.db").write_text("new private state")
            second = source_identity(repo)
            self.assertEqual(first["source_sha256"], second["source_sha256"])
            self.assertEqual(first["head"], second["head"])

    def test_mode_change_changes_fingerprint(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo = self._repo(root)
            before = source_identity(repo)["source_sha256"]
            (repo / "source.txt").chmod(0o755)
            self.assertNotEqual(before, source_identity(repo)["source_sha256"])

    def test_snapshot_extra_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo = self._repo(root)
            snapshot = root / "snapshot"
            capture(repo, snapshot)
            (snapshot / "unapproved.py").write_text("extra", encoding="utf-8")
            with self.assertRaisesRegex(SnapshotError, "extra files"):
                verify_snapshot(snapshot)

    def test_source_change_during_identity_inspection_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo = self._repo(root)
            original = source_snapshot._digest
            calls = 0

            def changing_digest(base, paths):
                nonlocal calls
                result = original(base, paths)
                calls += 1
                if calls == 1:
                    (repo / "source.txt").write_text("raced", encoding="utf-8")
                return result

            with patch.object(source_snapshot, "_digest", side_effect=changing_digest):
                with self.assertRaisesRegex(SnapshotError, "source changed"):
                    source_identity(repo)

    def test_sensitive_untracked_file_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo = self._repo(root)
            (repo / "credentials.json").write_text("secret", encoding="utf-8")
            with self.assertRaisesRegex(SnapshotError, "unsafe source path"):
                capture(repo, root / "snapshot")
            self.assertFalse((root / "snapshot").exists())

    def test_provider_native_session_path_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo = self._repo(root)
            session = repo / ".claude" / "projects"
            session.mkdir(parents=True)
            (session / "history.jsonl").write_text("private", encoding="utf-8")
            with self.assertRaisesRegex(SnapshotError, "unsafe source path"):
                source_identity(repo)

    def test_symlink_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo = self._repo(root)
            (repo / "link.py").symlink_to("source.txt")
            with self.assertRaisesRegex(SnapshotError, "symlink"):
                source_identity(repo)

    def test_hardlink_to_protected_state_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo = self._repo(root)
            os.link(repo / "_workspace" / "harness.db", repo / "leak.txt")
            with self.assertRaisesRegex(SnapshotError, "hard-linked"):
                source_identity(repo)

    def test_destination_inside_canonical_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo = self._repo(root)
            with self.assertRaisesRegex(SnapshotError, "outside canonical"):
                capture(repo, repo / "snapshot")
            self.assertFalse((repo / "snapshot").exists())


if __name__ == "__main__":
    unittest.main()
