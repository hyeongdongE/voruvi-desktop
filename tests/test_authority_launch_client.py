"""The trusted launch client accepts only opaque IDs and bounds child work."""

import unittest
from unittest.mock import patch

from deploy.authority import launch_client


class LaunchClientTests(unittest.TestCase):
    def test_public_api_rejects_arbitrary_command_shaped_input(self):
        for value in ("/bin/sh", "ln_" + "a" * 32 + ";id", "../../etc/passwd"):
            with self.assertRaises(launch_client.LaunchError):
                launch_client.run(value, timeout=30)

    def test_fixed_runner_collects_bounded_output(self):
        result = launch_client._execute(
            ("/usr/bin/printf", "fixture-output"), "ln_" + "a" * 32, 2)
        # A successful process exit without root launcher receipts is not an
        # authenticated Worker execution result.
        self.assertFalse(result.ok)
        self.assertIsNone(result.start_ack)
        self.assertIsNone(result.terminal_receipt)
        self.assertEqual(result.output, "fixture-output")
        self.assertEqual(len(result.output_sha256), 64)

    def test_root_receipts_are_required_for_success(self):
        launch_id = "ln_" + "d" * 32

        def receipt(_launch_id, suffix):
            if suffix == ".start.json":
                return {"schema_version": 1, "launch_id": launch_id}
            return {"schema_version": 1, "launch_id": launch_id,
                    "returncode": 0}

        with patch.object(launch_client, "_receipt", side_effect=receipt):
            result = launch_client._execute(
                ("/usr/bin/printf", "fixture-output"), launch_id, 2)
        self.assertTrue(result.ok)
        self.assertEqual(result.output, "fixture-output")

    def test_output_limit_kills_process_group(self):
        with patch.object(launch_client, "MAX_OUTPUT_BYTES", 4):
            result = launch_client._execute(
                ("/usr/bin/printf", "too-much-output"), "ln_" + "b" * 32, 2)
        self.assertFalse(result.ok)
        self.assertTrue(result.output_limit_exceeded)
        self.assertEqual(result.output, "too-")

    def test_timeout_is_not_success(self):
        result = launch_client._execute(
            ("/usr/bin/sleep", "0.2"), "ln_" + "c" * 32, 0.02)
        self.assertFalse(result.ok)
        self.assertTrue(result.timed_out)


if __name__ == "__main__":
    unittest.main()
