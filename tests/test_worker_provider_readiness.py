"""Read-only OS metadata observations, never actual cross-UID/LIVE proof."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from deploy.authority import preflight


class WorkerProviderReadinessTests(unittest.TestCase):
    def test_group_writable_leaf_and_parent_are_separate_blockers(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);binary=root/'codex.js'
            binary.write_text('TEST NOT A PROVIDER');binary.chmod(0o775)
            result=preflight._provider_file(binary)
            self.assertEqual(result['state'],'UNSAFE_FOR_WORKER')
            self.assertIn('EXECUTABLE_GROUP_OR_OTHER_WRITABLE',result['issues'])
            binary.chmod(0o755)
            result=preflight._provider_file(binary)
            self.assertEqual(result['state'],'UNSAFE_FOR_WORKER')
            self.assertNotIn('EXECUTABLE_GROUP_OR_OTHER_WRITABLE',result['issues'])
            self.assertIn('MUTABLE_OR_NON_ROOT_PARENT',result['issues'])

    def test_symlink_missing_and_non_executable_fail_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);target=root/'cli';target.write_text('TEST');target.chmod(0o700)
            link=root/'entry';link.symlink_to(target)
            result=preflight._provider_file(link)
            self.assertIn('ENTRY_SYMLINK_NOT_FIXED_LAUNCHER_TARGET',result['issues'])
            target.chmod(0o600)
            self.assertIn('NOT_REGULAR_EXECUTABLE',preflight._provider_file(target)['issues'])
            self.assertEqual(preflight._provider_file(root/'missing')['state'],'MISSING')
            self.assertEqual(target.read_text(),'TEST')

    def test_no_execution_no_auth_probe_no_file_content_and_no_implicit_grant(self):
        with patch.object(preflight,'_identity',return_value=None), \
             patch.object(preflight.shutil,'which',return_value=None), \
             patch.object(preflight.subprocess,'run') as run, \
             patch.object(preflight.subprocess,'Popen') as popen, \
             patch.object(Path,'read_bytes',side_effect=AssertionError('No file reads')), \
             patch.object(Path,'read_text',side_effect=AssertionError('No credential reads')):
            result=preflight.provider_readiness()
        run.assert_not_called();popen.assert_not_called()
        self.assertEqual(result['worker']['state'],'MISSING')
        self.assertFalse(result['launch_allowed']);self.assertEqual(result['actual_provider_execution'],'NOT_RUN')
        self.assertEqual(result['gate'],'NOT_EVALUATED_BY_DIAGNOSTIC')
        self.assertTrue(all(p['authentication']=='NOT_PROBED' for p in result['providers']))

    def test_root_or_privileged_or_trusted_worker_identity_rejected(self):
        for uid,groups in ((0,[]),(123,['docker']),(1001,[])):
            identity={'uid':uid,'gid':uid,'groups':groups,'privileged_groups':groups}
            with patch.object(preflight,'_identity',side_effect=[identity,{'uid':1001}]), \
                 patch.object(preflight.shutil,'which',return_value=None):
                result=preflight.provider_readiness()
            self.assertEqual(result['worker']['state'],'REJECTED_IDENTITY')
            self.assertFalse(result['launch_allowed'])

    def test_public_projection_has_no_path_uid_group_or_credential_data(self):
        result=preflight.public_provider_readiness()
        self.assertEqual(result['scope'],'THIS_CONTROL_PLANE_SERVER_NOT_CUSTOMER_DEVICE')
        text=json.dumps(result)
        for forbidden in ('resolved_path','/home/','/srv/','privileged_groups','"uid"','"gid"','"identity"'):
            self.assertNotIn(forbidden,text)
        self.assertFalse(result['launch_allowed'])

    def test_installed_account_and_files_never_imply_launcher_tests_or_authentication(self):
        identity={'uid':996,'gid':988,'groups':[],'privileged_groups':[]}
        def observed(path):
            return {'state':'MISSING' if path==preflight.INSTALLED_LAUNCHER else 'PRESENT_UNVERIFIED'}
        with patch.object(preflight,'_identity',side_effect=[identity,{'uid':1001}]), \
             patch.object(preflight,'_provider_file',side_effect=observed), \
             patch.object(preflight.shutil,'which',return_value=None):
            result=preflight.provider_readiness()
        self.assertEqual(result['os_preparation'],'FILES_PRESENT_ACCESS_PROOF_SEPARATE')
        self.assertEqual(result['launcher_validation'],'BLOCKED_NOT_INSTALLED')
        self.assertEqual(result['dedicated_uid_test'],'NOT_RUN')
        self.assertEqual(result['next_action'],'ADMINISTRATOR_TEST_EXECUTION_REQUIRED')
        self.assertFalse(result['launch_allowed'])
        self.assertEqual(result['actual_provider_execution'],'NOT_RUN')


if __name__=='__main__':unittest.main()
