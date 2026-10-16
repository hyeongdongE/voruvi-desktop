"""Read-only deployment preflight must not claim OS isolation prematurely."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from deploy.authority import preflight


class AuthorityPreflightTests(unittest.TestCase):
    def test_all_known_subprocess_sites_are_classified_and_unresolved_stay_failed(self):
        root = Path(__file__).resolve().parents[1]
        result = preflight._execution_boundary(root)
        self.assertEqual(23, len(result["classified_sites"]))
        self.assertFalse(any(site["classification"] == "UNCLASSIFIED"
                             for site in result["classified_sites"]))
        self.assertEqual(9, len(result["unresolved_sites"]))
        self.assertIn({"site":"supervisor/adapters/base.py:bounded_native_process",
                       "classification":"REQUIRES_CALLER_ISOLATION"},result['unresolved_sites'])
        self.assertIn({"site":"supervisor/adapters/codex.py:_run_once",
                       "classification":"LEGACY_ONLY_TO_REMOVE"},result['classified_sites'])
        self.assertEqual("FAIL", result["status"])

    def test_known_trusted_test_execution_is_reported_not_certified(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            runner = root / "supervisor" / "runner.py"
            runner.parent.mkdir()
            runner.write_text("import subprocess\n"
                              "def _run_tests(root, command):\n"
                              "    return subprocess.run(command, cwd=root, shell=True)\n")
            result = preflight._execution_boundary(root)
        self.assertEqual(result["status"], "FAIL")
        self.assertTrue(any("runner.py" in site for site in
                            result["known_trusted_subprocess_sites"]))
        self.assertEqual(result["privilege_inversion_adversarial_proof"], "NOT_RUN")

    def test_missing_worker_and_live_provider_are_explicit(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with (patch.object(preflight, "_identity", return_value=None),
                  patch.object(preflight, "_processes", return_value={
                      "codex": [42], "claude": [], "web": [], "dispatcher": []}),
                  patch.object(preflight, "_git", side_effect=[" M company/cli.py",
                                                              "a" * 40, "main"])):
                result = preflight.inspect(root)
        self.assertFalse(result["preflight_clear"])
        self.assertIn("WORKER_ACCOUNT_NOT_INSTALLED", result["warnings"])
        self.assertIn("PROVIDER_SESSIONS_REQUIRE_CHECKPOINT", result["warnings"])
        self.assertIn("EXACT_SOURCE_SNAPSHOT_NOT_STAGED", result["warnings"])
        self.assertNotIn("cutover_ready", result)

    def test_privileged_existing_account_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with (patch.object(preflight, "_identity", return_value={
                      "uid": 1000, "gid": 1000, "groups": ["sudo"],
                      "privileged_groups": ["sudo"]}),
                  patch.object(preflight, "_processes", return_value={
                      "codex": [], "claude": [], "web": [], "dispatcher": []}),
                  patch.object(preflight, "_git", side_effect=["", "a" * 40, "main"])):
                result = preflight.inspect(root, worker_name="aiworker")
        self.assertIn("WORKER_HAS_PRIVILEGED_GROUP", result["warnings"])
        self.assertFalse(result["preflight_clear"])

    def test_worker_writable_trusted_root_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with (patch.object(preflight, "_identity", return_value={
                      "uid": 1000, "gid": 1000, "groups": [],
                      "privileged_groups": []}),
                  patch.object(preflight, "_path", return_value={
                      "exists": True, "uid": 1000, "gid": 1000,
                      "mode": "0o700"}),
                  patch.object(preflight, "_processes", return_value={
                      "codex": [], "claude": [], "web": [], "dispatcher": []}),
                  patch.object(preflight, "_git", side_effect=["", "a" * 40, "main"])):
                result = preflight.inspect(root)
        self.assertIn("WORKER_CAN_WRITE_TRUSTED_ROOT", result["warnings"])
        self.assertIn("WORKER_CAN_WRITE_PROTECTED_STATE", result["warnings"])


if __name__ == "__main__":
    unittest.main()
