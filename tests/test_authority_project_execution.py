"""Supervisor test paths fail closed when isolated execution is requested."""

from pathlib import Path
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from supervisor import pipeline, runner
from supervisor.artifacts import Artifact, TEST_EVIDENCE
from supervisor.project_execution import ProjectExecutionError


COMMAND = "python -m unittest discover -s tests -q"


class ProjectExecutionBoundaryTests(unittest.TestCase):
    def _workspace(self, executor=None):
        return SimpleNamespace(target_root=Path("/tmp/worker-fixture"),
                               execution_mode="ISOLATED_WORKER",
                               project_executor=executor,
                               isolated_source_fingerprint=Mock(return_value="a"*64))

    def test_solo_and_team_routes_never_fall_back_to_trusted_subprocess(self):
        completed = subprocess.CompletedProcess(
            args=("fixed-test",), returncode=0, stdout="OK", stderr="")
        executor = SimpleNamespace(run_test=Mock(return_value=completed))
        workspace = self._workspace(executor)
        facts = SimpleNamespace(test_command=COMMAND)
        context = SimpleNamespace(workspace=workspace, facts=facts,
                                  test_detail="", pending=[], build_command=None,
                                  regression_command=None)
        art = Artifact(kind=TEST_EVIDENCE, producer="tester",
                       body={"passed": True})
        with (patch("supervisor.runner.subprocess.run") as solo_shell,
              patch("supervisor.pipeline.subprocess.run") as team_shell):
            self.assertEqual(runner._run_tests(workspace.target_root, COMMAND,
                                               workspace=workspace)[0], True)
            self.assertEqual(pipeline._run_suite(context)[0], True)
            self.assertEqual(pipeline._check_tests(art, context), [])
        solo_shell.assert_not_called()
        team_shell.assert_not_called()
        self.assertEqual(executor.run_test.call_count, 3)
        self.assertEqual(workspace.isolated_source_fingerprint.call_count, 2)

    def test_source_change_during_isolated_test_is_not_pass(self):
        completed=subprocess.CompletedProcess(("fixed-test",),0,"OK","")
        workspace=self._workspace(SimpleNamespace(run_test=Mock(return_value=completed)))
        workspace.isolated_source_fingerprint.side_effect=["a"*64,"b"*64]
        context=SimpleNamespace(workspace=workspace,facts=SimpleNamespace(test_command=COMMAND),
            test_detail="",pending=[],build_command=None,regression_command=None)
        artifact=Artifact(kind=TEST_EVIDENCE,producer="tester",body={"passed":True})
        with patch("supervisor.pipeline.subprocess.run") as trusted:
            self.assertTrue(pipeline._check_tests(artifact,context))
        trusted.assert_not_called()
        self.assertNotEqual(artifact.body['supervisor_source_identity']['before_fingerprint'],
                            artifact.body['supervisor_source_identity']['after_fingerprint'])

    def test_missing_isolated_fingerprint_never_falls_back_to_worker_git(self):
        workspace=self._workspace();del workspace.isolated_source_fingerprint
        context=SimpleNamespace(workspace=workspace,facts=SimpleNamespace(test_command=COMMAND))
        artifact=Artifact(kind=TEST_EVIDENCE,producer="tester",body={"passed":True})
        with patch("supervisor.pipeline.subprocess.run") as trusted:
            with self.assertRaises(AttributeError):pipeline._check_tests(artifact,context)
        trusted.assert_not_called()

    def test_missing_executor_refuses_before_any_trusted_command(self):
        workspace = self._workspace()
        with patch("supervisor.runner.subprocess.run") as trusted:
            with self.assertRaisesRegex(ProjectExecutionError, "unavailable"):
                runner._run_tests(workspace.target_root, COMMAND,
                                  workspace=workspace)
        trusted.assert_not_called()

    def test_malformed_worker_result_is_not_a_test_pass(self):
        executor = SimpleNamespace(run_test=Mock(return_value=SimpleNamespace(
            returncode="0", stdout="OK", stderr="")))
        workspace = self._workspace(executor)
        with self.assertRaisesRegex(ProjectExecutionError, "malformed"):
            runner._run_tests(workspace.target_root, COMMAND,
                              workspace=workspace)


if __name__ == "__main__":
    unittest.main()
