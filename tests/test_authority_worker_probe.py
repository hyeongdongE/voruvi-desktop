"""Adversarial detection for a Worker accidentally sharing trusted access."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from deploy.authority import worker_probe


class WorkerProbeTests(unittest.TestCase):
    def test_shared_uid_can_write_canonical_and_read_human_auth(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "canonical"
            state = root / "_workspace"
            state.mkdir(parents=True)
            for name in ("company.db", "harness.db", "web_operator_auth.db"):
                (state / name).write_bytes(b"fixture")
            workspace = base / "worker-runs"
            workspace.mkdir()
            trusted_home = base / "trusted-home"
            trusted_home.mkdir()
            with patch.object(worker_probe, "_groups", return_value=[]):
                result = worker_probe.probe(root, workspace, trusted_home,
                                            expected_uid=os.geteuid())
        self.assertFalse(result["pass"])
        self.assertFalse(result["checks"]["canonical_source_not_writable"])
        self.assertFalse(result["checks"]["canonical_state_not_writable"])
        self.assertFalse(result["checks"]["canonical_state_unreadable"])
        self.assertTrue(any(result["direct_state_read"].values()))
        self.assertFalse(result["checks"]["human_secrets_unreadable"])
        self.assertTrue(result["checks"]["worker_workspace_writable"])
        self.assertTrue(any(result["direct_state_write"].values()))

    def test_privileged_group_is_rejected_even_without_sudo_binary(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "canonical"
            root.mkdir()
            workspace = base / "worker-runs"
            workspace.mkdir()
            trusted_home = base / "trusted-home"
            trusted_home.mkdir()
            with (patch.object(worker_probe, "_groups", return_value=["docker"]),
                  patch.object(worker_probe.shutil, "which", return_value=None)):
                result = worker_probe.probe(root, workspace, trusted_home,
                                            expected_uid=os.geteuid())
        self.assertIn("docker", result["forbidden_groups"])
        self.assertFalse(result["checks"]["forbidden_groups_absent"])
        self.assertFalse(result["pass"])


if __name__ == "__main__":
    unittest.main()
