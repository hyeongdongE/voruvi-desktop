"""Root receipt parsing is bounded and cannot be replaced by Worker stdout."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from deploy.authority import launch_client


class LaunchReceiptTests(unittest.TestCase):
    def test_missing_start_receipt_is_not_an_ack(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(launch_client, "METADATA_ROOT", Path(directory)):
            self.assertIsNone(launch_client._receipt("ln_" + "a" * 32,
                                                      ".start.json"))

    def test_wrong_launch_identity_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(launch_client, "METADATA_ROOT", Path(directory)):
            home = Path(directory) / "launches"
            home.mkdir()
            path = home / ("ln_" + "a" * 32 + ".start.json")
            path.write_text(json.dumps({"schema_version": 1,
                                        "launch_id": "ln_" + "b" * 32}))
            path.chmod(0o600)
            real = launch_client.os.fstat

            def root_stat(fd):
                value = real(fd)
                return type("Stat", (), {"st_mode": value.st_mode,
                    "st_uid": 0, "st_nlink": value.st_nlink,
                    "st_size": value.st_size})()

            with patch.object(launch_client.os, "fstat", side_effect=root_stat):
                with self.assertRaisesRegex(launch_client.LaunchError,
                                            "identity mismatch"):
                    launch_client._receipt("ln_" + "a" * 32, ".start.json")


if __name__ == "__main__":
    unittest.main()
