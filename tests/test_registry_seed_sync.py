"""Regression: saving an Agent must not invalidate its own seed identity."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from registry.store import Store


class RegistrySeedSyncCase(unittest.TestCase):
    def test_serialized_optional_default_does_not_replace_manifest(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp) / "agents"
            first = Store(home)
            agent = first.get("code-reviewer")
            self.assertIsNotNone(agent)
            first.save(agent)
            reread = Store(home)
            self.assertFalse(any("code-reviewer" in note and "갈아 끼웠다" in note
                                 for note in reread.sync_notes))
            self.assertEqual(reread.get("code-reviewer").agent_id,
                             "code-reviewer")


if __name__ == "__main__":
    unittest.main()
