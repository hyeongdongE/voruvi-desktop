"""Worker result is data; only the existing promotion API may register it."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from deploy.authority.source_snapshot import capture
from deploy.authority.worker_launcher_entry import LauncherError, build_exec
from deploy.authority.worker_workspace import (
    IsolatedProjectExecutor, WorkspaceError, cleanup, collect, create_launch_request,
    create_project_execution_request,
    mark_success_cleanable, prepare, promote_registered, register_candidate,
)
from supervisor.workspace import Workspace


def _git(root, *args):
    subprocess.run(("git", *args), cwd=root, check=True, capture_output=True)


class WorkerWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.canonical = self.base / "canonical"
        self.canonical.mkdir()
        _git(self.canonical, "init", "-q")
        (self.canonical / "app.py").write_text("old\n")
        _git(self.canonical, "add", "app.py")
        _git(self.canonical, "-c", "user.email=test@example.invalid", "-c",
             "user.name=Test", "commit", "-qm", "initial")
        self.snapshot = self.base / "snapshot"
        capture(self.canonical, self.snapshot)
        self.workspaces = self.base / "workspaces"
        self.workspaces.mkdir()
        self.workspaces.chmod(0o711)
        self.trusted = self.base / "trusted"
        self.trusted.mkdir()
        self.trusted.chmod(0o700)
        self.metadata = self.trusted / "workspaces"
        self.metadata.mkdir()
        self.metadata.chmod(0o700)
        (self.trusted / "launches").mkdir(mode=0o700)

    def _prepare(self):
        return prepare(canonical_root=self.canonical, snapshot=self.snapshot,
                       workspace_root=self.workspaces,
                       trusted_metadata_root=self.metadata, task_id=7,
                       execution_unit_id="eu_fixture", worker_uid=os.getuid() + 1000)

    def test_snapshot_binding_and_changed_bytes(self):
        record = self._prepare()
        self.assertEqual(record["task_id"], 7)
        self.assertEqual(record["execution_unit_id"], "eu_fixture")
        source = Path(record["source"])
        (source / "app.py").write_text("new\n")
        (source / "feature.py").write_text("added\n")
        (source / "nested").mkdir()
        (source / "nested" / "more.py").write_text("nested\n")
        result, changes = collect(canonical_root=self.canonical,
                                  metadata_root=self.metadata,
                                  workspace_id=record["workspace_id"])
        self.assertEqual(changes, {"app.py": b"new\n", "feature.py": b"added\n",
                                   "nested/more.py": b"nested\n"})
        self.assertEqual(result["source_fingerprint"], record["source_fingerprint"])
        self.assertEqual((self.canonical / "app.py").read_text(), "old\n")

    def test_isolated_supervisor_analysis_uses_trusted_snapshot_not_worker_git(self):
        record = self._prepare()
        workspace = Workspace(target_root=Path(record["source"]),
            state_root=self.base / "supervisor-state",
            execution_mode="ISOLATED_WORKER",
            isolated_metadata_root=self.metadata,
            isolated_workspace_id=record["workspace_id"],
            canonical_root=self.canonical)
        with patch("supervisor.analyze._tracked", side_effect=AssertionError(
                "trusted Git touched Worker clone")), patch(
                "supervisor.analyze._head", side_effect=AssertionError(
                    "trusted Git touched Worker clone")):
            facts = workspace.analyze()
        self.assertEqual(facts.tracked_names, frozenset({"app.py"}))
        self.assertEqual(facts.root, Path(record["source"]))

    def test_isolated_test_fingerprint_reads_bounded_bytes_and_modes_not_git(self):
        record=self._prepare();source=Path(record['source'])
        workspace=Workspace(target_root=source,state_root=self.base/'state',
            execution_mode='ISOLATED_WORKER',isolated_metadata_root=self.metadata,
            isolated_workspace_id=record['workspace_id'],canonical_root=self.canonical)
        with patch('subprocess.run',side_effect=AssertionError('No trusted Worker Git')):
            first=workspace.isolated_source_fingerprint()
            (source/'app.py').write_text('changed\n')
            second=workspace.isolated_source_fingerprint()
            (source/'app.py').chmod(0o600)
            third=workspace.isolated_source_fingerprint()
            self.assertEqual(len(first),64);self.assertNotEqual(first,second);self.assertNotEqual(second,third)
            (source/'outside.py').symlink_to(self.canonical/'app.py')
            with self.assertRaisesRegex(WorkspaceError,'symlink'):
                workspace.isolated_source_fingerprint()

    def test_canonical_change_after_launch_is_stale(self):
        record = self._prepare()
        (Path(record["source"]) / "app.py").write_text("new\n")
        (self.canonical / "app.py").write_text("concurrent\n")
        with self.assertRaisesRegex(WorkspaceError, "STALE_SOURCE"):
            collect(canonical_root=self.canonical, metadata_root=self.metadata,
                    workspace_id=record["workspace_id"])
        self.assertIn('"STALE_PRESERVE"',
                      (self.metadata / (record["workspace_id"] + ".json")).read_text())

    def test_symlink_escape_is_rejected(self):
        record = self._prepare()
        (Path(record["source"]) / "escape.py").symlink_to(self.canonical / "app.py")
        with self.assertRaisesRegex(WorkspaceError, "symlink"):
            collect(canonical_root=self.canonical, metadata_root=self.metadata,
                    workspace_id=record["workspace_id"])

    def test_protected_path_is_rejected(self):
        record = self._prepare()
        forbidden = Path(record["source"]) / "_workspace"
        forbidden.mkdir()
        (forbidden / "harness.db").write_text("forged")
        with self.assertRaisesRegex(WorkspaceError, "reserved"):
            collect(canonical_root=self.canonical, metadata_root=self.metadata,
                    workspace_id=record["workspace_id"])

    def test_secret_addition_is_rejected_before_candidate_registration(self):
        record = self._prepare()
        (Path(record["source"]) / "credentials.json").write_text("secret")
        with self.assertRaisesRegex(WorkspaceError, "private Worker output"):
            collect(canonical_root=self.canonical, metadata_root=self.metadata,
                    workspace_id=record["workspace_id"])

    def test_oversized_worker_output_is_rejected_before_registration(self):
        record = self._prepare()
        (Path(record["source"]) / "payload.bin").write_bytes(b"large")
        with patch("deploy.authority.worker_workspace.MAX_RESULT_FILE_BYTES", 4):
            with self.assertRaisesRegex(WorkspaceError, "admission limit"):
                collect(canonical_root=self.canonical, metadata_root=self.metadata,
                        workspace_id=record["workspace_id"])

    def test_worker_writable_workspace_root_is_rejected(self):
        self.workspaces.chmod(0o777)
        with self.assertRaisesRegex(WorkspaceError, "trusted-owned"):
            self._prepare()

    def test_mode_change_is_rejected(self):
        record = self._prepare()
        (Path(record["source"]) / "app.py").chmod(0o755)
        with self.assertRaisesRegex(WorkspaceError, "mode change"):
            collect(canonical_root=self.canonical, metadata_root=self.metadata,
                    workspace_id=record["workspace_id"])

    def test_registration_uses_existing_promotion_api(self):
        record = self._prepare()
        (Path(record["source"]) / "app.py").write_text("new\n")
        with patch("harness.promotion.register") as register:
            register.return_value.candidate_id = "cand_fixture"
            candidate = register_candidate(canonical_root=self.canonical,
                metadata_root=self.metadata, workspace_id=record["workspace_id"],
                review_task_id=7)
        self.assertEqual(candidate.candidate_id, "cand_fixture")
        self.assertEqual(register.call_args.args[0], {"app.py": b"new\n"})
        self.assertEqual(register.call_args.kwargs["review_task_id"], 7)
        provenance = register.call_args.kwargs["execution_provenance"]
        self.assertEqual(provenance["origin"], "ISOLATED_WORKER")
        self.assertEqual(provenance["workspace_id"], record["workspace_id"])
        self.assertEqual(provenance["source_fingerprint"], record["source_fingerprint"])

    def test_no_changes_does_not_register(self):
        record = self._prepare()
        with patch("harness.promotion.register") as register:
            with self.assertRaisesRegex(WorkspaceError, "no Worker source changes"):
                register_candidate(canonical_root=self.canonical,
                    metadata_root=self.metadata, workspace_id=record["workspace_id"],
                    review_task_id=7)
        register.assert_not_called()

    def test_canonical_change_after_candidate_registration_blocks_promotion(self):
        record = self._prepare()
        (Path(record["source"]) / "app.py").write_text("worker\n")
        with patch("harness.promotion.register") as register:
            register.return_value.candidate_id = "cand_fixture"
            register_candidate(canonical_root=self.canonical,
                metadata_root=self.metadata, workspace_id=record["workspace_id"],
                review_task_id=7)
        (self.canonical / "app.py").write_text("other writer\n")
        with patch("harness.promotion.promote") as promote:
            with self.assertRaisesRegex(WorkspaceError, "STALE_SOURCE"):
                promote_registered(canonical_root=self.canonical,
                    metadata_root=self.metadata, workspace_id=record["workspace_id"],
                    test_module="tests.test_fixture")
        promote.assert_not_called()

    def test_fixed_launcher_rejects_arbitrary_provider_and_binding(self):
        record = self._prepare()
        with self.assertRaisesRegex(WorkspaceError, "provider not allowlisted"):
            create_launch_request(metadata_root=self.metadata,
                workspace_id=record["workspace_id"], provider="bash", prompt="task")
        request = create_launch_request(metadata_root=self.metadata,
            workspace_id=record["workspace_id"], provider="codex", prompt="task",
            sandbox="read-only", web_search="disabled")
        self.assertEqual(request["environment_profile"], "worker-provider-v1")
        self.assertEqual(request["invocation_mode"], "noninteractive")

        def account(name):
            if name == "trusted":
                return SimpleNamespace(pw_uid=os.getuid(), pw_gid=os.getgid())
            return SimpleNamespace(pw_uid=os.getuid() + 1000,
                                   pw_gid=os.getgid() + 1000,
                                   pw_dir="/var/lib/worker")

        with patch("deploy.authority.worker_launcher_entry.pwd.getpwnam",
                   side_effect=account):
            with self.assertRaisesRegex(LauncherError, "invalid launch ID"):
                build_exec("../../bash", metadata_root=self.trusted,
                    workspace_root=self.workspaces,
                    trusted_name="trusted", worker_name="worker")
            result = build_exec(request["launch_id"], metadata_root=self.trusted,
                workspace_root=self.workspaces,
                provider_binaries={"codex": Path("/usr/bin/true")},
                trusted_name="trusted", worker_name="worker")
            self.assertEqual(result[1][0], "/usr/bin/true")
            self.assertEqual(result[3], Path(record["source"]))
            self.assertEqual(result[1][result[1].index("--sandbox") + 1], "read-only")
            self.assertEqual(result[2]["HOME"], "/var/lib/worker")
            self.assertEqual(result[2]["XDG_CONFIG_HOME"], "/var/lib/worker/.config")
            self.assertEqual(result[2]["TMPDIR"], "/var/lib/worker/tmp")
            for forbidden in ("PYTHONPATH", "SSH_AUTH_SOCK", "SUDO_USER",
                              "HUMAN_PRINCIPAL_TOKEN", "OPERATOR_SESSION"):
                self.assertNotIn(forbidden, result[2])
            path = self.trusted / "launches" / (request["launch_id"] + ".json")
            path.chmod(0o664)
            with self.assertRaisesRegex(LauncherError, "untrusted launch manifest"):
                build_exec(request["launch_id"], metadata_root=self.trusted,
                    workspace_root=self.workspaces,
                    provider_binaries={"codex": Path("/usr/bin/true")},
                    trusted_name="trusted", worker_name="worker")

    def test_project_command_is_fixed_and_never_shell_interpreted(self):
        record = self._prepare()
        for command in (
            "python -m unittest discover -s tests -q; id",
            "python -m unittest discover -s tests -q && true",
            "python -c 'print(1)'",
        ):
            with self.assertRaisesRegex(WorkspaceError, "reviewed migration"):
                create_project_execution_request(metadata_root=self.metadata,
                    workspace_id=record["workspace_id"], execution_kind="test",
                    command=command)
        request = create_project_execution_request(metadata_root=self.metadata,
            workspace_id=record["workspace_id"], execution_kind="test",
            command="python -m unittest discover -s tests -q")

        def account(name):
            if name == "trusted":
                return SimpleNamespace(pw_uid=os.getuid(), pw_gid=os.getgid())
            return SimpleNamespace(pw_uid=os.getuid() + 1000,
                                   pw_gid=os.getgid() + 1000,
                                   pw_dir="/var/lib/worker")

        with (patch("deploy.authority.worker_launcher_entry.pwd.getpwnam",
                    side_effect=account),
              patch("deploy.authority.worker_launcher_entry.PROJECT_COMMANDS",
                    {"python_unittest_discover_tests":
                        (Path("/usr/bin/true"), ("-m", "unittest", "discover",
                                                 "-s", "tests", "-q"))})):
            result = build_exec(request["launch_id"], metadata_root=self.trusted,
                workspace_root=self.workspaces,
                trusted_name="trusted", worker_name="worker")
            self.assertEqual(result[1], ["/usr/bin/true", "-m", "unittest",
                                         "discover", "-s", "tests", "-q"])
            self.assertEqual(result[3], Path(record["source"]))
            launch_file = self.trusted / "launches" / (request["launch_id"] + ".json")
            body = launch_file.read_text()
            launch_file.write_text(body.replace("python_unittest_discover_tests",
                                                "arbitrary_shell"))
            with self.assertRaisesRegex(LauncherError, "fixed trusted preset"):
                build_exec(request["launch_id"], metadata_root=self.trusted,
                    workspace_root=self.workspaces,
                    trusted_name="trusted", worker_name="worker")

    def test_isolated_test_executor_binds_clone_and_source_identity(self):
        record = self._prepare()
        executor = IsolatedProjectExecutor(canonical_root=self.canonical,
            metadata_root=self.metadata, workspace_id=record["workspace_id"])
        context = SimpleNamespace(target_root=Path(record["source"]))
        output = SimpleNamespace(ok=True, returncode=0, output="Ran 1 test\nOK",
                                 timed_out=False, output_limit_exceeded=False,
                                 start_ack={"pid": 1}, terminal_receipt={"returncode": 0})
        with patch("deploy.authority.launch_client.run", return_value=output) as run:
            result = executor.run_test(
                command="python -m unittest discover -s tests -q",
                timeout=60, workspace=context)
        self.assertEqual(result.returncode, 0)
        self.assertIn("OK", result.stdout)
        run.assert_called_once()
        failed = SimpleNamespace(ok=False, returncode=7, output="test failed",
                                 timed_out=False, output_limit_exceeded=False,
                                 start_ack={"pid": 1}, terminal_receipt={"returncode": 7})
        with patch("deploy.authority.launch_client.run", return_value=failed):
            result = executor.run_test(
                command="python -m unittest discover -s tests -q",
                timeout=60, workspace=context)
        self.assertEqual(result.returncode, 7)
        missing = SimpleNamespace(ok=True, returncode=0, output="unproven",
                                  timed_out=False, output_limit_exceeded=False,
                                  start_ack=None, terminal_receipt=None)
        with patch("deploy.authority.launch_client.run", return_value=missing):
            result = executor.run_test(
                command="python -m unittest discover -s tests -q",
                timeout=60, workspace=context)
        self.assertEqual(result.returncode, 125)
        (self.canonical / "app.py").write_text("concurrent\n")
        with patch("deploy.authority.launch_client.run") as run:
            with self.assertRaisesRegex(WorkspaceError, "STALE_SOURCE"):
                executor.run_test(
                    command="python -m unittest discover -s tests -q",
                    timeout=60, workspace=context)
        run.assert_not_called()

    def test_cleanup_preserves_failed_or_unproven_workspace(self):
        record = self._prepare()
        with self.assertRaisesRegex(WorkspaceError, "Evidence not safe"):
            cleanup(self.metadata, self.workspaces, record["workspace_id"])
        self.assertTrue(Path(record["workspace"]).exists())
        (Path(record["source"]) / "app.py").write_text("new\n")
        with patch("harness.promotion.register") as register:
            register.return_value.candidate_id = "cand_fixture"
            register_candidate(canonical_root=self.canonical,
                metadata_root=self.metadata, workspace_id=record["workspace_id"],
                review_task_id=7)
        with patch("harness.promotion.promote") as promote:
            promote.return_value = SimpleNamespace(promotion_id="promo_fixture",
                                                   decision="PROMOTED")
            promote_registered(canonical_root=self.canonical,
                metadata_root=self.metadata, workspace_id=record["workspace_id"],
                test_module="tests.test_fixture")
        mark_success_cleanable(self.metadata, record["workspace_id"],
                               evidence_ref="ev_fixture")
        final = cleanup(self.metadata, self.workspaces, record["workspace_id"])
        self.assertEqual(final["disposition"], "CLEANED")
        self.assertFalse(Path(record["workspace"]).exists())
        self.assertTrue((self.metadata / (record["workspace_id"] + ".json")).exists())


if __name__ == "__main__":
    unittest.main()
