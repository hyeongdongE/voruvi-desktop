import json
import unittest

import tool


class SummarizeTest(unittest.TestCase):
    def test_counts_success_and_failure_separately(self):
        lines = [
            json.dumps({"agent": "a", "tool": "Bash", "success": True}),
            json.dumps({"agent": "a", "tool": "Bash", "success": False}),
        ]
        counts = tool.summarize(lines)
        self.assertEqual(counts[("a", "Bash", "ok")], 1)
        self.assertEqual(counts[("a", "Bash", "err")], 1)

    def test_blank_lines_are_ignored(self):
        self.assertEqual(len(tool.summarize(["", "  "])), 0)

    def test_missing_fields_do_not_crash(self):
        counts = tool.summarize([json.dumps({})])
        self.assertEqual(counts[("?", "?", "err")], 1)

    def test_render_is_csv_with_header(self):
        text = tool.render(tool.summarize(
            [json.dumps({"agent": "a", "tool": "b", "success": True})]
        ))
        self.assertTrue(text.startswith("agent,tool,outcome,count\n"))


if __name__ == "__main__":
    unittest.main()
