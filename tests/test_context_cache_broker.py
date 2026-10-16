from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from context_efficiency.broker import ToolOutputBroker
from context_efficiency.cache import CacheContext, ContextReadCache


class ReadCacheTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "a.py").write_text("alpha\n", encoding="utf-8")
        self.events = []
        self.cache = ContextReadCache(self.root,
                                      lambda name, data: self.events.append((name, data)))
        self.context = CacheContext("head-a", "branch-a", "req-a", "scope-a",
                                    "contract-a", "dep-a")

    def tearDown(self): self.temp.cleanup()

    def read(self, context=None):
        return self.cache.read(task_id=1, provider="codex", path="a.py",
                               context=context or self.context)

    def test_unchanged_duplicate_provider_read_is_a_hit(self):
        first, second = self.read(), self.read()
        self.assertFalse(first.hit)
        self.assertTrue(second.hit)
        self.assertEqual(len("alpha\n"), second.provider_bytes_saved)

    def test_file_content_change_invalidates_even_when_scope_is_same(self):
        first = self.read()
        (self.root / "a.py").write_text("bravo\n", encoding="utf-8")
        second = self.read()
        self.assertFalse(second.hit)
        self.assertEqual("FILE_HASH_CHANGED", second.invalidation_reason)
        self.assertNotEqual(first.content_hash, second.content_hash)

    def test_every_semantic_context_axis_invalidates(self):
        axes = [
            CacheContext("head-b", "branch-a", "req-a", "scope-a", "contract-a", "dep-a"),
            CacheContext("head-a", "branch-b", "req-a", "scope-a", "contract-a", "dep-a"),
            CacheContext("head-a", "branch-a", "req-b", "scope-a", "contract-a", "dep-a"),
            CacheContext("head-a", "branch-a", "req-a", "scope-b", "contract-a", "dep-a"),
            CacheContext("head-a", "branch-a", "req-a", "scope-a", "contract-b", "dep-a"),
            CacheContext("head-a", "branch-a", "req-a", "scope-a", "contract-a", "dep-b"),
        ]
        reasons = []
        for changed in axes:
            self.cache.records.clear(); self.read(); reasons.append(self.read(changed).invalidation_reason)
        self.assertEqual({"GIT_HEAD_CHANGED", "BRANCH_CHANGED", "REQUIREMENT_CHANGED",
                          "TASK_SCOPE_CHANGED", "CONTRACT_CHANGED", "DEPENDENCY_CHANGED"},
                         set(reasons))

    def test_provider_claim_without_hash_is_never_trusted(self):
        with self.assertRaisesRegex(ValueError, "no content hash"):
            self.cache.trust_claim(path="a.py", claimed_hash=None)


class ToolOutputBrokerTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.broker = ToolOutputBroker(self.root, "logs")

    def tearDown(self): self.temp.cleanup()

    def test_large_success_is_summarized_but_raw_evidence_is_preserved(self):
        script = "print('noise\\n' * 1000); print('Ran 12 tests in 0.2s'); print('OK')"
        result = self.broker.run([sys.executable, "-c", script], log_name="ok.log")
        self.assertEqual(0, result.exit_code)
        self.assertEqual(12, result.passed)
        self.assertGreater(result.raw_bytes, 5000)
        self.assertTrue((self.root / result.raw_log_path).is_file())
        self.assertLess(len(str(result.to_dict())), result.raw_bytes)

    def test_nonzero_failure_can_never_be_hidden_by_empty_output(self):
        result = self.broker.run([sys.executable, "-c", "raise SystemExit(7)"],
                                 log_name="empty-fail.log")
        self.assertEqual(7, result.exit_code)
        self.assertIn("NON_ZERO_EXIT", result.critical_lines[0])

    def test_failure_and_exception_are_in_summary_and_expandable(self):
        script = "print('before'); print('ERROR test_bad'); print('Traceback detail'); raise SystemExit(1)"
        result = self.broker.run([sys.executable, "-c", script], log_name="fail.log")
        self.assertTrue(any("ERROR" in line for line in result.critical_lines))
        expanded = self.broker.expand(result, pattern="ERROR", context=1)
        self.assertIn("before", expanded)
        self.assertIn("Traceback", expanded)

    def test_timeout_is_failure_evidence(self):
        result = self.broker.run([sys.executable, "-c", "import time; time.sleep(2)"],
                                 log_name="timeout.log", timeout=0.01)
        self.assertEqual(124, result.exit_code)
        self.assertTrue(result.timed_out)
        self.assertTrue(any("TIMEOUT" in line for line in result.critical_lines))


if __name__ == "__main__": unittest.main()
