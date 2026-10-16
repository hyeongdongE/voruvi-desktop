"""Code-side Provider routing contract; not an actual cross-UID permission proof."""

from pathlib import Path
import json
import hashlib
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

from supervisor.adapters.isolated_worker import IsolatedWorkerAdapter
from supervisor.providers import provider_runtime
from supervisor import pipeline


class IsolatedProviderTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.source = self.root / "source"
        self.source.mkdir()
        self.record = {"source": str(self.source),
                       "canonical_root": str(self.root),
                       "task_id": 7, "execution_unit_id": "u0007-a1-test",
                       "worker_uid": 2001,
                       "head": "head", "source_fingerprint": "a" * 64}
        self.runtime = IsolatedWorkerAdapter("codex", canonical_root=self.root,
            metadata_root=self.root, workspace_id="wrk_fixture")
        self.agent = SimpleNamespace(permissions=["Read"], human_only=[],
                                     instructions="", agent_id="worker")

    def test_unavailable_launcher_does_not_fall_back_to_legacy(self):
        with patch.object(self.runtime, "available", return_value=False), \
             patch("supervisor.adapters.codex.CodexAdapter.run") as legacy:
            outcome = self.runtime.run(agent=self.agent, repo=self.source,
                                       prompt="task", timeout=30)
        self.assertEqual(outcome.status, "NOT_RUN")
        legacy.assert_not_called()

    def test_success_requires_root_start_and_terminal_receipts(self):
        result = SimpleNamespace(start_ack=None, terminal_receipt=None,
            timed_out=False, output_limit_exceeded=False, returncode=0,
            output="", output_sha256="digest", duration_ms=1, launch_id="ln_fixture")
        with patch.object(self.runtime, "available", return_value=True), \
             patch("supervisor.adapters.isolated_worker.worker_workspace._read_record",
                   return_value=self.record), \
             patch("supervisor.adapters.isolated_worker.source_identity",
                   return_value={"head": "head", "source_sha256": "a" * 64}), \
             patch("supervisor.adapters.isolated_worker.worker_workspace.create_launch_request",
                   return_value={"launch_id": "ln_fixture"}) as create, \
             patch("supervisor.adapters.isolated_worker.launch_client.run",
                   return_value=result):
            outcome = self.runtime.run(agent=self.agent, repo=self.source,
                                       prompt="task", timeout=30)
        self.assertEqual(outcome.status, "INVALID_RUNTIME_RESULT")
        self.assertEqual(create.call_args.kwargs["sandbox"], "read-only")

    def test_worker_workspace_and_permission_binding_rejects_before_launch(self):
        with patch.object(self.runtime, "available", return_value=True), \
             patch("supervisor.adapters.isolated_worker.worker_workspace._read_record",
                   return_value=self.record), \
             patch("supervisor.adapters.isolated_worker.launch_client.run") as launch:
            outcome = self.runtime.run(agent=self.agent, repo=self.root,
                                       prompt="task", timeout=30)
        self.assertEqual(outcome.status, "NOT_RUN")
        launch.assert_not_called()

    def test_provider_factory_can_select_isolated_without_changing_default(self):
        isolation = {"canonical_root": self.root, "metadata_root": self.root,
                     "workspace_id": "wrk_fixture"}
        self.assertIsInstance(provider_runtime("codex", isolation=isolation),
                              IsolatedWorkerAdapter)
        self.assertNotIsInstance(provider_runtime("codex"), IsolatedWorkerAdapter)

    def test_mutation_validator_never_writes_worker_clone_as_trusted_uid(self):
        context = SimpleNamespace(workspace=SimpleNamespace(
            execution_mode="ISOLATED_WORKER"))
        problems = pipeline._check_test_gap(None, context)
        self.assertIn("Worker-side execution preset", problems[0])

    def fixture_result(self, provider="codex", output=None):
        if output is None:
            output = (json.dumps({"type": "result", "subtype": "success",
                      "is_error": False, "result": "TEST ONLY", "session_id": "TEST"})
                      if provider == "claude" else '\n'.join(json.dumps(e) for e in (
                          {"type": "thread.started", "thread_id": "TEST"},
                          {"type": "item.completed", "item": {"type": "agent_message", "text": "TEST ONLY"}},
                          {"type": "turn.completed"})))
        return SimpleNamespace(start_ack={"schema_version": 1,
            "launch_id": "ln_fixture", "workspace_id": "wrk_fixture",
            "task_id": 7, "execution_unit_id": "u0007-a1-test", "worker_uid": 2001,
            "source_fingerprint": "a"*64, "provider": provider,
            "pid": 99, "process_start_key": "starttime:123"},
            terminal_receipt={"schema_version": 1, "launch_id": "ln_fixture", "returncode": 0},
            timed_out=False, output_limit_exceeded=False, returncode=0,
            output=output, output_sha256=hashlib.sha256(output.encode()).hexdigest(),
            duration_ms=1, launch_id="ln_fixture")

    def run_fixture(self, result, provider="codex", callback=None):
        runtime = IsolatedWorkerAdapter(provider, canonical_root=self.root,
            metadata_root=self.root, workspace_id="wrk_fixture")
        def launch(*args, on_start=None, **kwargs):
            if on_start is not None and result.start_ack is not None:
                on_start(result.start_ack)
            return result
        with patch.object(runtime, "available", return_value=True), \
             patch("supervisor.adapters.isolated_worker.worker_workspace._read_record", return_value=self.record), \
             patch("supervisor.adapters.isolated_worker.source_identity", return_value={"head": "head", "source_sha256": "a"*64}), \
             patch("supervisor.adapters.isolated_worker.worker_workspace.create_launch_request", return_value={"launch_id": "ln_fixture"}), \
             patch("supervisor.adapters.isolated_worker.launch_client.run", side_effect=launch):
            return runtime.run(agent=self.agent, repo=self.source, prompt="TEST", timeout=1, on_started=callback)

    def test_exact_mock_receipt_and_structured_terminal_required_not_actual_worker_proof(self):
        for provider in ("claude", "codex"):
            with self.subTest(provider=provider):
                receipts = []
                outcome = self.run_fixture(self.fixture_result(provider), provider, receipts.append)
                self.assertTrue(outcome.ok, outcome.error)
                self.assertEqual(outcome.text, "TEST ONLY")
                self.assertEqual(len(receipts), 1)
                self.assertEqual(outcome.raw["independent_review"], "NOT_ESTABLISHED")
                self.assertEqual(outcome.raw["teardown"], "CROSS_UID_CONTAINMENT_NOT_PROVEN")

    def test_wrong_start_binding_never_reaches_assignment_callback(self):
        for key, value in {"launch_id": "another", "workspace_id": "other", "task_id": 8,
                "execution_unit_id": "other", "source_fingerprint": "b"*64, "worker_uid": 0,
                "provider": "claude", "pid": True, "process_start_key": ""}.items():
            with self.subTest(field=key):
                result = self.fixture_result(); result.start_ack[key] = value
                receipts = []; outcome = self.run_fixture(result, callback=receipts.append)
                self.assertFalse(outcome.ok);self.assertEqual(receipts, [])

    def test_wrong_terminal_or_result_identity_is_rejected(self):
        for key, value in (("launch_id", "other"), ("returncode", 1), ("returncode", False)):
            result = self.fixture_result();result.terminal_receipt[key] = value
            self.assertEqual(self.run_fixture(result).status, "INVALID_RUNTIME_RESULT")
        result = self.fixture_result();result.launch_id = "other"
        self.assertEqual(self.run_fixture(result).status, "INVALID_RUNTIME_RESULT")

    def test_claude_errors_malformed_and_empty_results_cannot_be_success(self):
        for output in ('SECRET not JSON', '[]', '{"result":"SECRET"}',
                json.dumps({"type":"result","subtype":"error_during_execution","is_error":True,"result":"SECRET"}),
                json.dumps({"type":"result","subtype":"success","is_error":0,"result":"SECRET"}),
                json.dumps({"type":"result","subtype":"success","is_error":False,"result":""})):
            outcome=self.run_fixture(self.fixture_result("claude",output),"claude")
            self.assertFalse(outcome.ok);self.assertNotIn("SECRET",str(outcome))

    def test_codex_failure_after_message_missing_terminal_and_wrong_order_rejected(self):
        good = self.fixture_result().output
        for output in (good+'\n'+json.dumps({"type":"turn.failed","error":"SECRET"}),
                       good.rsplit('\n',1)[0], '\n'.join(reversed(good.splitlines())),
                       good+'\nSECRET',good+'\n{"type":"turn.started"}',
                       good+'\n{"type":"turn.completed"}',
                       '{"type":"turn.completed"}', 'SECRET'):
            outcome=self.run_fixture(self.fixture_result(output=output))
            self.assertFalse(outcome.ok);self.assertNotIn("SECRET",str(outcome))

    def test_transport_timeout_output_limit_and_exit_failure_override_success_body(self):
        for field, value, expected in (("timed_out",True,"TIMEOUT"),
                ("output_limit_exceeded",True,"INVALID_RUNTIME_RESULT"),
                ("returncode",1,"PROVIDER_EXCEPTION")):
            result=self.fixture_result();setattr(result,field,value)
            result.terminal_receipt['returncode']=result.returncode
            outcome=self.run_fixture(result)
            self.assertFalse(outcome.ok);self.assertEqual(outcome.status,expected)


if __name__ == "__main__":
    unittest.main()
