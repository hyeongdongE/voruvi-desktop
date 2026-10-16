from __future__ import annotations

import contextlib
import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from company_session.store import SessionStore
from context_efficiency.cli import main
from context_efficiency.models import ContextRequest
from context_efficiency.runtime import ContextEfficiencyLayer


class ContextRuntimeTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        (self.root / "README.md").write_text("base\n", encoding="utf-8")
        subprocess.run(["git", "add", "README.md"], cwd=self.root, check=True)
        subprocess.run(["git", "-c", "user.name=Test", "-c",
                        "user.email=test@example.invalid", "commit", "-qm", "base"],
                       cwd=self.root, check=True)
        made = SessionStore(self.root).create("efficient context", provider="codex")
        self.sid = made["session"]["company_session_id"]

    def tearDown(self): self.temp.cleanup()

    def test_runtime_reads_canonical_session_and_builds_provider_view(self):
        layer = ContextEfficiencyLayer(self.root, self.sid, run_id="run",
                                       task_id=None, provider="codex")
        package = layer.planner.plan(ContextRequest(provider="codex"))
        self.assertEqual(self.sid, package.company_session_id)
        self.assertEqual("efficient context", package.provider_view()["items"][0]["value"])

    def test_plan_cli_outputs_projection_not_native_session_state(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = main(["--root", str(self.root), "plan", "--session", self.sid,
                         "--provider", "claude", "--hot-only",
                         "--evidence", "tests"])
        payload = json.loads(output.getvalue())
        self.assertEqual(0, code)
        self.assertEqual(self.sid, payload["company_session_id"])
        self.assertNotIn("provider_session_ref", output.getvalue())
        self.assertIn("evidence_requirement",
                      {item["kind"] for item in payload["items"]})

    def test_log_summary_cli_never_hides_nonzero_exit(self):
        log = self.root / "failure.log"
        log.write_text("quiet output\n", encoding="utf-8")
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            main(["--root", str(self.root), "log-summary", "failure.log",
                  "--exit-code", "2", "--command", "test"])
        payload = json.loads(output.getvalue())
        self.assertEqual(2, payload["exit_code"])
        self.assertIn("NON_ZERO_EXIT", payload["critical_lines"][0])


if __name__ == "__main__": unittest.main()
