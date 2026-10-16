from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from supervisor.adapters.claude_code import _status as claude_status
from supervisor.adapters.codex import (
    CodexAdapter,
    _status as codex_status,
    permission_policy,
)
from supervisor.providers import provider_runtime
from supervisor.adapters.base import Outcome


class ReadOnlyReportContinuationTest(unittest.TestCase):
    session = "01a138b5-7839-77d2-8080-244d5941dc98"

    def adapter(self, budget=2):
        adapter = CodexAdapter(binary="true", result_schema={"type": "object"})
        adapter.report_continuations = budget
        return adapter

    def partial(self, text='{"coverage":17}', session=None, status="INTERRUPTED", code=0):
        return Outcome(ok=False, text=text, status=status, exit_code=code,
                       provider_session_ref=session or self.session)

    def execute(self, adapter, outcomes, *, sources=None, permissions=("Read",)):
        agent = SimpleNamespace(permissions=permissions, human_only=[], instructions="")
        with patch("harness.fingerprint.worktree_fingerprint",
                   side_effect=sources, return_value="exact-source"), patch.object(
                       adapter, "_run_once", side_effect=outcomes) as run:
            outcome = adapter.run(agent=agent, repo=Path("/fixture"),
                                  prompt="exact canonical task", timeout=900)
        return outcome, run

    def test_partial_report_continues_same_session_without_blessing_partial(self):
        completed = Outcome(ok=True, text='{"coverage":75}',
                            provider_session_ref=self.session)
        out, run = self.execute(self.adapter(), [self.partial(), completed])
        self.assertTrue(out.ok)
        self.assertEqual(2, run.call_count)
        self.assertEqual("", run.call_args_list[0].kwargs["_resume_session"])
        self.assertEqual(self.session, run.call_args_list[1].kwargs["_resume_session"])
        self.assertIn("do not restart", run.call_args_list[1].kwargs["prompt"])
        self.assertEqual(["INTERRUPTED", "COMPLETED"],
                         [x["status"] for x in out.raw["report_continuations"]])

    def test_budget_is_finite_and_partial_remains_ineligible(self):
        out, run = self.execute(self.adapter(1), [self.partial(), self.partial('{"coverage":20}')])
        self.assertFalse(out.ok)
        self.assertEqual("INTERRUPTED", out.status)
        self.assertEqual(2, run.call_count)

    def test_total_deadline_not_reset_by_continuation(self):
        with patch("supervisor.adapters.codex.time.monotonic",
                   side_effect=[0, 0, 1000, 1001]):
            out, run = self.execute(self.adapter(), [self.partial()])
        self.assertEqual("TIMEOUT", out.status)
        self.assertEqual(1, run.call_count)

    def test_default_has_no_automatic_continuation(self):
        out, run = self.execute(self.adapter(0), [self.partial()])
        self.assertFalse(out.ok)
        self.assertEqual(1, run.call_count)
        self.assertNotIn("_resume_session", run.call_args.kwargs)

    def test_same_partial_no_progress_stops(self):
        out, run = self.execute(self.adapter(), [self.partial(), self.partial()])
        self.assertFalse(out.ok)
        self.assertEqual(2, run.call_count)
        self.assertIn("progress", out.error)

    def test_wrong_session_is_rejected_even_if_completed(self):
        out, _ = self.execute(self.adapter(), [self.partial(), Outcome(
            ok=True, provider_session_ref="01a138b5-7839-77d2-8080-244d5941dc99")])
        self.assertFalse(out.ok)
        self.assertIn("different session", out.error)

    def test_source_change_rejects_completed_output(self):
        out, run = self.execute(self.adapter(), [Outcome(ok=True)],
                                sources=["A", "A", "B"])
        self.assertFalse(out.ok)
        self.assertEqual(1, run.call_count)
        self.assertIn("source changed", out.error)

    def test_failure_quota_cancel_and_missing_session_are_not_resumed(self):
        for out in (self.partial(status="USAGE_LIMIT"),
                    self.partial(status="CANCELLED", code=130),
                    self.partial(code=1), self.partial(session="invalid"),
                    self.partial(text="unstructured")):
            with self.subTest(status=out.status, code=out.exit_code, text=out.text):
                result, run = self.execute(self.adapter(), [out])
                self.assertFalse(result.ok)
                self.assertEqual(1, run.call_count)

    def test_write_permission_and_excessive_budget_denied_before_execution(self):
        for budget, permissions in ((2, ("Read", "Write")), (6, ("Read",)),
                                    (-1, ("Read",)), (True, ("Read",))):
            out, run = self.execute(self.adapter(budget), [], permissions=permissions)
            self.assertEqual("UNSUPPORTED", out.status)
            self.assertEqual(0, run.call_count)

    @patch("supervisor.adapters.codex.subprocess.Popen")
    def test_resume_argv_keeps_closed_controls_and_exact_uuid(self, popen):
        proc = popen.return_value; proc.returncode = 0
        proc.communicate.return_value = (json.dumps(
            {"type": "thread.started", "thread_id": self.session}), "")
        original = Path.read_text
        def read(path, *args, **kwargs):
            if path.name == "last.json":
                return json.dumps({"status": "COMPLETED", "result": {"coverage":75}})
            return original(path, *args, **kwargs)
        with tempfile.TemporaryDirectory() as directory, patch.object(Path, "read_text", read):
            out = self.adapter()._run_once(
                agent=SimpleNamespace(permissions=["Read"], human_only=[], instructions=""),
                repo=Path(directory), prompt="continue", timeout=60,
                _resume_session=self.session)
        argv = popen.call_args.args[0]
        self.assertEqual(["resume", self.session, "--", argv[-1]], argv[-4:])
        self.assertIn("--output-schema", argv)
        self.assertIn("--ignore-user-config", argv)
        self.assertEqual("read-only", argv[argv.index("--sandbox")+1])
        self.assertIn('approval_policy="never"', argv)
        self.assertNotIn("--last", argv)
        self.assertTrue(out.ok)


class ProviderRuntimeTest(unittest.TestCase):
    def test_default_is_codex_after_migration_gate_passes(self):
        self.assertEqual("codex", provider_runtime().name)

    def test_codex_is_first_class_when_selected(self):
        self.assertEqual("codex", provider_runtime("codex").name)

    def test_dual_provider_factory(self):
        self.assertEqual("claude-code", provider_runtime("claude").name)

    def test_usage_limit_is_not_capability_failure(self):
        self.assertEqual("USAGE_LIMIT", codex_status(1, {}, "usage limit reached"))
        self.assertEqual("USAGE_LIMIT", claude_status(1, {}, "rate limit"))

    def test_timeout_and_cancel_are_distinct(self):
        self.assertEqual("TIMEOUT", claude_status(124, {}, ""))
        self.assertEqual("CANCELLED", codex_status(130, {}, ""))

    def test_outdated_codex_is_unsupported_not_task_failure(self):
        self.assertEqual(
            "UNSUPPORTED",
            codex_status(1, {}, "model requires a newer version of Codex"))

    def test_codex_artifact_prose_is_not_provider_failure_evidence(self):
        for prose in ("quota / rate limit recovery", "usage limit and cancel handling",
                      "requires a newer version of codex", {"note": "quota cancellation"}):
            with self.subTest(prose=prose):
                self.assertEqual("COMPLETED", codex_status(
                    0, {"status": "COMPLETED", "result": prose}, ""))
                self.assertEqual("FAILED", codex_status(1, {"result": prose}, ""))
        self.assertEqual("USAGE_LIMIT", codex_status(
            0, {"status": "USAGE_LIMIT", "result": "actual structured limit"}, ""))
        self.assertEqual("USAGE_LIMIT", codex_status(1, {}, "rate limit exceeded"))
        self.assertEqual("CANCELLED", codex_status(130, {"result": "normal prose"}, ""))


class CodexPermissionMappingTest(unittest.TestCase):
    @patch("supervisor.adapters.codex.subprocess.Popen")
    def test_real_failed_cli_event_is_diagnostic_not_report_prose(self, popen):
        proc = popen.return_value
        proc.returncode = 1
        proc.communicate.return_value = (
            json.dumps({"type": "turn.failed", "error": {"message": "rate limit exceeded"}}), "")
        agent = SimpleNamespace(permissions=["Read"], human_only=[], instructions="")
        original = Path.read_text
        def read_text(path, *args, **kwargs):
            if path.name == "last.json":
                return json.dumps({"status": "FAILED", "result": "ordinary report prose"})
            return original(path, *args, **kwargs)
        with tempfile.TemporaryDirectory() as temporary, patch.object(Path, "read_text", read_text):
            out = CodexAdapter(binary="true").run(
                agent=agent, repo=Path(temporary), prompt="fixture", timeout=1)
        self.assertFalse(out.ok)
        self.assertEqual("USAGE_LIMIT", out.status)

    @patch("supervisor.adapters.codex.subprocess.Popen")
    def test_large_unicode_prompt_uses_complete_stdin_not_argv_or_truncation(self, popen):
        import subprocess
        proc = popen.return_value
        proc.returncode = 0
        proc.communicate.return_value = ("", "")
        agent = SimpleNamespace(permissions=["Read"], human_only=[],
                                instructions="independent reviewer")
        prompt = "요구사항\n" * 30000 + "EXACT FINAL SOURCE ID"
        original = Path.read_text

        def read_text(path, *args, **kwargs):
            if path.name == "last.json":
                return json.dumps({"result": "fixture", "status": "COMPLETED",
                                   "summary": "transport test, not governed proof"})
            return original(path, *args, **kwargs)

        with tempfile.TemporaryDirectory() as temporary, patch.object(Path, "read_text", read_text):
            out = CodexAdapter(binary="true").run(
                agent=agent, repo=Path(temporary), prompt=prompt, timeout=17)
        self.assertTrue(out.ok)
        argv = popen.call_args.args[0]
        self.assertEqual(["--", "-"], argv[-2:])
        self.assertNotIn(prompt, argv)
        self.assertEqual(subprocess.PIPE, popen.call_args.kwargs["stdin"])
        sent = proc.communicate.call_args.kwargs["input"]
        self.assertTrue(sent.startswith(agent.instructions + "\n\nTASK\n" + prompt))
        self.assertIn("EXACT FINAL SOURCE ID", sent)
        self.assertIn("Codex canonical read-tool mapping", sent)
        self.assertEqual(17, proc.communicate.call_args.kwargs["timeout"])

    @patch("supervisor.adapters.codex.subprocess.Popen")
    def test_large_structured_artifact_is_not_silently_truncated(self, popen):
        proc = popen.return_value
        proc.pid = 123
        proc.returncode = 0
        proc.communicate.side_effect = lambda timeout: ("", "")
        agent = SimpleNamespace(permissions=["Read"], human_only=[], instructions="")
        payload = {"api_contract": {"paths": {"/items": {"get": {}}}},
                   "data_model": {"ddl": ["CREATE TABLE items(id INTEGER)"]},
                   "decisions": [{"id": "ADR-1", "detail": "x" * 25000}]}
        original = Path.read_text

        def read_text(path, *args, **kwargs):
            if path.name == "last.json":
                return json.dumps({"result": json.dumps(payload),
                                   "status": "COMPLETED", "summary": "done"})
            return original(path, *args, **kwargs)

        with tempfile.TemporaryDirectory() as temporary, patch.object(
                Path, "read_text", read_text):
            out = CodexAdapter(binary="true").run(
                agent=agent, repo=Path(temporary), prompt="x", timeout=1)
        self.assertTrue(out.ok)
        self.assertEqual(payload, json.loads(out.text))

    def test_read_permissions_are_closed_read_only_without_network(self):
        policy = permission_policy(["Read", "Glob", "Grep"])
        self.assertTrue(policy["supported"])
        self.assertEqual("read-only", policy["sandbox"])
        self.assertFalse(policy["filesystem_write"])
        self.assertFalse(policy["command_network"])
        self.assertEqual("disabled", policy["web_search"])
        self.assertEqual("never", policy["approval_policy"])

    def test_write_does_not_grant_git_write_network_or_approval(self):
        policy = permission_policy(["Read", "Edit", "Write"])
        self.assertEqual("workspace-write", policy["sandbox"])
        self.assertTrue(policy["filesystem_write"])
        self.assertFalse(policy["git_write"])
        self.assertFalse(policy["command_network"])
        self.assertEqual("never", policy["approval_policy"])

    def test_bash_does_not_widen_filesystem_or_network(self):
        policy = permission_policy(["Read", "Bash"])
        self.assertTrue(policy["command_execution"])
        self.assertEqual("read-only", policy["sandbox"])
        self.assertFalse(policy["filesystem_write"])
        self.assertFalse(policy["command_network"])

    def test_web_search_does_not_open_command_network(self):
        policy = permission_policy(["Read", "WebSearch"])
        self.assertEqual("live", policy["web_search"])
        self.assertFalse(policy["command_network"])

    def test_web_fetch_fails_closed(self):
        policy = permission_policy(["Read", "WebFetch"])
        self.assertFalse(policy["supported"])
        self.assertIn("WebFetch", policy["reason"])

    def test_human_only_permission_never_reaches_codex(self):
        agent = SimpleNamespace(permissions=["Read"],
                                human_only=["repo.destructive"],
                                instructions="")
        out = CodexAdapter(binary="true").run(
            agent=agent, repo=Path("/tmp"), prompt="x", timeout=1)
        self.assertFalse(out.ok)
        self.assertEqual("HUMAN_REQUIRED", out.status)

    @patch("supervisor.adapters.codex.subprocess.Popen")
    def test_noninteractive_cli_uses_explicit_closed_controls(self, popen):
        proc = popen.return_value
        proc.pid = 123
        proc.returncode = 0
        proc.communicate.side_effect = lambda timeout: ("", "")
        agent = SimpleNamespace(permissions=["Read", "Edit", "Write"],
                                human_only=[], instructions="")

        original = Path.read_text
        def read_text(path, *args, **kwargs):
            if path.name == "last.json":
                return json.dumps({"result": "ok", "status": "COMPLETED",
                                   "summary": "ok"})
            return original(path, *args, **kwargs)

        with tempfile.TemporaryDirectory() as temporary, patch.object(
                Path, "read_text", read_text):
            repo = Path(temporary)
            out = CodexAdapter(binary="true", model="profile-model",
                               reasoning="high").run(
                agent=agent, repo=repo, prompt="x", timeout=1)

        self.assertTrue(out.ok)
        argv = popen.call_args.args[0]
        self.assertIn("--ignore-user-config", argv)
        self.assertEqual("workspace-write", argv[argv.index("--sandbox") + 1])
        self.assertNotIn("--approve-for-me", argv)
        joined = " ".join(argv)
        self.assertIn('approval_policy="never"', joined)
        self.assertIn("sandbox_workspace_write.network_access=false", joined)
        self.assertIn('web_search="disabled"', joined)
        self.assertIn("profile-model", argv)
        self.assertIn('model_reasoning_effort="high"', joined)
        self.assertIn("shell_environment_policy.ignore_default_excludes=false", joined)
        self.assertEqual(repo, popen.call_args.kwargs["cwd"])

    @patch("supervisor.adapters.codex.subprocess.Popen")
    def test_read_only_agent_gets_actual_codex_read_tool_mapping(self, popen):
        proc = popen.return_value
        proc.pid = 123
        proc.returncode = 0
        proc.communicate.return_value = ("", "")
        agent = SimpleNamespace(permissions=["Read", "Glob", "Grep"],
                                human_only=[], instructions="")
        original = Path.read_text

        def read_text(path, *args, **kwargs):
            if path.name == "last.json":
                return json.dumps({"result": "ok", "status": "COMPLETED",
                                   "summary": "ok"})
            return original(path, *args, **kwargs)

        with tempfile.TemporaryDirectory() as temporary, patch.object(
                Path, "read_text", read_text):
            out = CodexAdapter(binary="true").run(
                agent=agent, repo=Path(temporary), prompt="Inspect request", timeout=1)
        self.assertTrue(out.ok)
        argv = popen.call_args.args[0]
        self.assertEqual("read-only", argv[argv.index("--sandbox") + 1])
        self.assertIn("tools.exec_command", argv[-1])
        self.assertIn("read-only", argv[-1])

    @patch("supervisor.adapters.codex.subprocess.Popen")
    def test_declared_failure_has_reason_even_on_zero_process_exit(self, popen):
        proc = popen.return_value
        proc.pid = 123
        proc.returncode = 0
        proc.communicate.return_value = ("", "")
        agent = SimpleNamespace(permissions=["Read"], human_only=[], instructions="")
        original = Path.read_text

        def read_text(path, *args, **kwargs):
            if path.name == "last.json":
                return json.dumps({"result": "cannot read canonical request",
                                   "status": "HUMAN_REQUIRED", "summary": "blocked"})
            return original(path, *args, **kwargs)

        with tempfile.TemporaryDirectory() as temporary, patch.object(
                Path, "read_text", read_text):
            out = CodexAdapter(binary="true").run(
                agent=agent, repo=Path(temporary), prompt="Inspect request", timeout=1)
        self.assertFalse(out.ok)
        self.assertEqual("HUMAN_REQUIRED", out.status)
        self.assertEqual("Codex declared HUMAN_REQUIRED", out.error)

    @patch("supervisor.adapters.codex.subprocess.Popen")
    def test_structured_result_object_is_returned_as_json(self, popen):
        proc = popen.return_value
        proc.pid = 123
        proc.returncode = 0
        proc.communicate.side_effect = lambda timeout: ("", "")
        agent = SimpleNamespace(permissions=["Read"], human_only=[], instructions="")
        result_schema = {"type": "object", "additionalProperties": False,
                         "required": ["verdict"], "properties": {
                             "verdict": {"type": "string", "enum": ["PASS", "FAIL"]}}}
        original = Path.read_text

        def read_text(path, *args, **kwargs):
            if path.name == "last.json":
                return json.dumps({"result": {"verdict": "FAIL"},
                                   "status": "COMPLETED", "summary": "blocked"})
            return original(path, *args, **kwargs)

        with tempfile.TemporaryDirectory() as temporary, patch.object(
                Path, "read_text", read_text):
            out = CodexAdapter(binary="true", result_schema=result_schema).run(
                agent=agent, repo=Path(temporary), prompt="x", timeout=1)
        self.assertEqual({"verdict": "FAIL"}, json.loads(out.text))

    @patch("supervisor.adapters.codex.subprocess.Popen")
    def test_actual_image_is_attached_and_content_bound(self, popen):
        proc = popen.return_value
        proc.pid = 123
        proc.returncode = 0
        proc.communicate.side_effect = lambda timeout: ("", "")
        agent = SimpleNamespace(permissions=["Read"], human_only=[], instructions="")
        original = Path.read_text

        def read_text(path, *args, **kwargs):
            if path.name == "last.json":
                return json.dumps({"result": "ok", "status": "COMPLETED",
                                   "summary": "ok"})
            return original(path, *args, **kwargs)

        with tempfile.TemporaryDirectory() as temporary, patch.object(
                Path, "read_text", read_text):
            repo = Path(temporary)
            image = repo / "capture.png"
            image.write_bytes(b"real capture bytes")
            out = CodexAdapter(binary="true").run(
                agent=agent, repo=repo, prompt="Inspect the actual image",
                timeout=1, image_paths=(image,))
        self.assertTrue(out.ok)
        argv = popen.call_args.args[0]
        self.assertEqual(str(image), argv[argv.index("--image") + 1])
        self.assertEqual("--", argv[-2])
        self.assertTrue(argv[-1].startswith("Inspect the actual image"))
        self.assertEqual("capture.png", out.raw["attached_images"][0]["repo_path"])
        self.assertEqual(64, len(out.raw["attached_images"][0]["sha256"]))

    @patch("supervisor.adapters.codex.subprocess.Popen")
    def test_changed_image_during_review_fails_closed(self, popen):
        proc = popen.return_value
        proc.pid = 123
        proc.returncode = 0
        agent = SimpleNamespace(permissions=["Read"], human_only=[], instructions="")
        original = Path.read_text

        def read_text(path, *args, **kwargs):
            if path.name == "last.json":
                return json.dumps({"result": "PASS", "status": "COMPLETED",
                                   "summary": "ok"})
            return original(path, *args, **kwargs)

        with tempfile.TemporaryDirectory() as temporary, patch.object(
                Path, "read_text", read_text):
            repo = Path(temporary)
            image = repo / "capture.png"
            image.write_bytes(b"before")
            def mutate(timeout):
                image.write_bytes(b"after")
                return ("", "")
            proc.communicate.side_effect = mutate
            out = CodexAdapter(binary="true").run(
                agent=agent, repo=repo, prompt="Review", timeout=1,
                image_paths=(image,))
        self.assertFalse(out.ok)
        self.assertEqual("IMAGE_EVIDENCE_CHANGED_DURING_REVIEW", out.status)


if __name__ == "__main__": unittest.main()
