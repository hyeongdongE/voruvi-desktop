"""TEST-tool static/negative checks are NOT actual UID996 isolation evidence."""
import ast
from pathlib import Path
import unittest
from unittest.mock import patch
from deploy.authority import validate_worker_isolation as validation


class WorkerIsolationValidationTests(unittest.TestCase):
    def test_nonzero_exit_is_not_proof_of_timeout_or_memory_limit(self):
        for case, reason in (("timeout","timeout"),("memory","oom-kill")):
            self.assertFalse(validation.check_case(case,1,None,False,"exit-code"))
            self.assertFalse(validation.check_case(case,0,None,False,reason))
            self.assertTrue(validation.check_case(case,1,None,False,reason))

    def test_empty_failure_and_cancellation_do_not_become_execution_success(self):
        good={"tests":1,"skipped":0,"failures":0,"errors":0}
        self.assertFalse(validation.check_case('pass',0,None,False,'success'))
        self.assertFalse(validation.check_case('empty',1,good,False,'exit-code'))
        self.assertFalse(validation.check_case('failure',1,good,False,'exit-code'))
        self.assertFalse(validation.check_case('cancel_detached',1,None,False,'exit-code'))
    def test_nonroot_run_stops_before_preparation_or_systemd(self):
        with patch.object(validation.os,"geteuid",return_value=1001), \
             patch.object(validation,"pinned_files") as files, patch.object(validation.subprocess,"Popen") as run:
            with self.assertRaisesRegex(ValueError,"Administrator"):
                validation.validate(run=True)
        files.assert_not_called();run.assert_not_called()

    def test_plan_does_not_create_or_execute_anything(self):
        with patch.object(validation.tempfile,"mkdtemp") as folder, patch.object(validation.subprocess,"Popen") as run:
            result = validation.validate()
        self.assertEqual(result["actual_worker_tests"],"NOT_RUN")
        self.assertEqual(result["canonical_launcher"],"NOT_INSTALLED_NOT_TESTED")
        self.assertEqual(result["actual_ai_calls"],0)
        folder.assert_not_called();run.assert_not_called()

    def test_runtime_hash_mismatch_not_blessed(self):
        with patch.dict(validation.PINS,{"verification_sandbox.py":"0"*64}):
            with self.assertRaisesRegex(ValueError,"changed"):
                validation.pinned_files()

    def test_only_random_fixed_test_unit_and_literal_cases_allowed(self):
        for unit in ("ai-company-web.service","ai-worker-validation-../../ssh.service","ai-worker-validation-foo.service"):
            with self.assertRaises(ValueError): validation.unit_command(unit,Path('/run/TEST'),"pass")
        with self.assertRaises(ValueError):
            validation.unit_command("ai-worker-validation-"+"a"*32+".service",Path('/run/TEST'),"/bin/sh")

    def test_fixed_uid_resource_namespace_and_full_cgroup_teardown_properties(self):
        argv=validation.unit_command("ai-worker-validation-"+"a"*32+".service",Path('/run/TEST'),"pass")
        for prop in ("User=996","Group=988","MemoryMax=268435456","CPUQuota=50%","KillMode=control-group",
                     "RuntimeMaxSec=30","PrivateNetwork=yes","PrivateTmp=yes","ProtectHome=yes","ProtectSystem=strict"):
            self.assertIn('--property='+prop,argv)
        self.assertNotIn('--user',argv)
        self.assertEqual(argv[-2:],['/run/TEST/bootstrap.py','/run/TEST/pass'])

    def test_embedded_code_parses_and_has_no_real_provider_or_credentials(self):
        ast.parse(validation.BOOTSTRAP)
        for body in validation.PAYLOADS.values(): ast.parse(body)
        for forbidden in ('claude','codex','OPENAI_API_KEY','ANTHROPIC_API_KEY'):
            self.assertNotIn(forbidden,validation.BOOTSTRAP)
        self.assertIn('same_uid_0600_readable',validation.BOOTSTRAP)
        self.assertIn('os.setsid()',validation.PAYLOADS['cancel_detached'])
