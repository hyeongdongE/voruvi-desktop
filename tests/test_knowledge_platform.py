"""Read-only imports work without POSIX locks; privileged writes still fail closed."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace


class AuthFixtureResourceTests(unittest.TestCase):
    def test_broad_auth_permissions_never_issue_credentials_or_write_evidence(self):
        from tests.test_web_operator_auth import AuthFixture
        from web_control_plane.operator_auth import AuthStoreError
        with tempfile.TemporaryDirectory() as directory:
            fixture=AuthFixture(Path(directory));fixture.path.touch();fixture.path.chmod(0o666)
            before=fixture.path.read_bytes()
            with patch.object(fixture.store,'_connect') as connect,patch.object(fixture.store,'_record_witness') as witness:
                with self.assertRaisesRegex(AuthStoreError,'permissions are too broad'):
                    fixture.issue()
                connect.assert_not_called();witness.assert_not_called()
            self.assertEqual(fixture.path.read_bytes(),before)

    def test_auth_witness_fixture_commits_and_closes_its_owned_connection(self):
        import sqlite3
        from tests.test_web_operator_auth import auth_witness_fixture
        original=sqlite3.connect;opened=[]
        def capture(*args,**kwargs):
            connection=original(*args,**kwargs);opened.append(connection)
            self.addCleanup(connection.close)
            return connection
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);registry=root/'principals.json';registry.write_text('{}',encoding='utf-8')
            try:
                with patch('tests.test_web_operator_auth.sqlite3.connect',side_effect=capture):
                    auth_witness_fixture(root,'cs_fixture',registry)
                self.assertEqual(len(opened),1)
                with self.assertRaises(sqlite3.ProgrammingError):opened[0].execute('SELECT 1')
                from contextlib import closing
                with closing(original(root/'_workspace/harness.db')) as reader:
                    self.assertEqual(reader.execute('SELECT company_session_id FROM company_sessions').fetchone()[0],'cs_fixture')
            finally:
                for connection in opened:connection.close()


class OptionalPosixTests(unittest.TestCase):
    def test_control_plane_imports_without_fcntl_or_optional_knowledge(self):
        script='''
import importlib.abc, sys
class Missing(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, *args):
        if fullname == "fcntl" or fullname == "knowledge" or fullname.startswith("knowledge."):
            raise ModuleNotFoundError(fullname)
sys.meta_path.insert(0, Missing())
from harness import promotion, customer_runner, trust_root_adoption
assert promotion.fcntl is None
assert customer_runner.fcntl is None
assert not any(m == "knowledge" or m.startswith("knowledge.") for m in sys.modules)
'''
        result=subprocess.run([sys.executable,'-c',script],cwd=Path(__file__).resolve().parents[1],capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr.decode('utf-8',errors='replace'))

    def test_missing_source_lock_support_rejects_before_creating_files(self):
        from harness import promotion
        with tempfile.TemporaryDirectory() as directory,patch.object(promotion,'fcntl',None):
            root=Path(directory)
            with self.assertRaisesRegex(promotion.PromotionError,'lock|POSIX'):
                promotion._acquire_source_cas(root,'a'*64)
            self.assertEqual(list(root.iterdir()),[])

    def test_missing_runner_isolation_rejects_before_creating_state(self):
        from harness import customer_runner
        with tempfile.TemporaryDirectory() as directory,patch.object(customer_runner,'fcntl',None):
            state=Path(directory)/'unavailable'
            with self.assertRaisesRegex(RuntimeError,'POSIX|isolation'):
                customer_runner.State(state)
            self.assertFalse(state.exists())

    def test_browser_execution_without_its_lock_is_refused_before_mutation(self):
        from company import browser_quality
        with tempfile.TemporaryDirectory() as directory,patch.object(browser_quality,'fcntl',None),patch.object(browser_quality.subprocess,'Popen') as popen:
            root=Path(directory)
            with self.assertRaisesRegex(browser_quality.BrowserQAError,'LOCK_UNAVAILABLE'):
                browser_quality.capture_browser(root,app_root=root,start_argv=['forbidden'],plan={})
            self.assertEqual(list(root.iterdir()),[]);popen.assert_not_called()

    def test_missing_unix_transport_never_falls_back_to_tcp(self):
        from web_control_plane import server
        with tempfile.TemporaryDirectory() as directory,patch.object(server.UnixMonitorServer,'address_family',None),patch.object(server,'MonitorServer') as tcp:
            with self.assertRaisesRegex(OSError,'Unix monitor transport unavailable'):
                server.serve(builder=lambda:{},unix_socket=str(Path(directory)/'monitor.sock'))
            tcp.assert_not_called();self.assertEqual(list(Path(directory).iterdir()),[])

    def test_monitor_import_does_not_require_unix_socket_support(self):
        script="import socket;delattr(socket,'AF_UNIX') if hasattr(socket,'AF_UNIX') else None;from web_control_plane import server"
        result=subprocess.run([sys.executable,'-c',script],cwd=Path(__file__).resolve().parents[1],capture_output=True)
        self.assertEqual(result.returncode,0,result.stderr.decode('utf-8',errors='replace'))

    def test_bound_file_reader_without_posix_isolation_opens_nothing(self):
        from knowledge import workspace
        with patch.object(workspace,'os',SimpleNamespace(name='nt',open=unittest.mock.Mock())) as unavailable:
            with self.assertRaisesRegex(ValueError,'POSIX'):
                workspace.read_markdown(Path.cwd(),'note.md')
            unavailable.open.assert_not_called()

    def test_managed_mutation_without_posix_support_never_accesses_db_or_authority(self):
        from knowledge import managed
        from knowledge.errors import KnowledgeUnavailable
        target=managed.ManagedSources.__new__(managed.ManagedSources)
        target.gateway=unittest.mock.Mock()
        authorize=unittest.mock.Mock()
        with patch.object(managed,'os',SimpleNamespace(name='nt')):
            with self.assertRaisesRegex(KnowledgeUnavailable,'POSIX'):
                target.mutate(action='import',expected_revision='unused',receipt_id='unused',authorize=authorize,files=[])
        target.gateway.ledger.connect.assert_not_called();authorize.assert_not_called()


class TrustedGitTests(unittest.TestCase):
    def test_fixed_windows_installation_has_no_inherited_path_or_git_settings(self):
        from harness import fingerprint
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);exe=root/'program/Git/cmd/git.exe';exe.parent.mkdir(parents=True);exe.write_bytes(b'synthetic')
            with patch.object(fingerprint,'_windows_locations',return_value=(root/'program',root/'windows')),patch.dict(os.environ,{'PATH':'untrusted','GIT_CONFIG_COUNT':'1'}):
                actual,env=fingerprint._windows_git()
            self.assertEqual(actual,exe)
            self.assertNotIn('PATH',env);self.assertNotIn('GIT_CONFIG_COUNT',env)
            self.assertEqual(env['SYSTEMROOT'],str(root/'windows'))
            self.assertEqual(env['GIT_CONFIG_GLOBAL'],os.devnull)

    def test_windows_reparse_component_is_refused(self):
        from harness import fingerprint
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);exe=root/'program/Git/cmd/git.exe';exe.parent.mkdir(parents=True);exe.write_bytes(b'synthetic')
            original=Path.lstat
            def lstat(path,*args,**kwargs):
                if path==exe.parent:return SimpleNamespace(st_mode=0o40700,st_file_attributes=0x400)
                return original(path,*args,**kwargs)
            with patch.object(fingerprint,'_windows_locations',return_value=(root/'program',root/'windows')),patch.object(Path,'lstat',lstat):
                with self.assertRaisesRegex(OSError,'Reparse'):fingerprint._windows_git()

    def test_unavailable_windows_git_never_falls_back_or_dispatches(self):
        from harness import fingerprint
        with patch.object(fingerprint,'os',SimpleNamespace(name='nt',devnull='NUL')),patch.object(fingerprint,'_windows_git',side_effect=OSError('unavailable')),patch.object(fingerprint.subprocess,'run') as run:
            with self.assertRaisesRegex(OSError,'unavailable'):fingerprint._git('ls-files',cwd=Path.cwd())
            run.assert_not_called()

    def test_posix_binary_arguments_and_environment_remain_scrubbed(self):
        from harness import fingerprint
        with patch.object(fingerprint,'os',SimpleNamespace(name='posix',devnull='/dev/null')),patch.object(fingerprint.subprocess,'run',return_value=SimpleNamespace(stdout='fixed')) as run:
            self.assertEqual(fingerprint._git('ls-files',cwd=Path.cwd()),'fixed')
        args,kwargs=run.call_args
        self.assertEqual(args[0],['/usr/bin/git','-c','core.fsmonitor=false','-c','core.hooksPath=/dev/null','ls-files'])
        self.assertEqual(kwargs['env'],{'PATH':'/usr/bin:/bin','HOME':'/nonexistent','GIT_CONFIG_NOSYSTEM':'1','GIT_CONFIG_GLOBAL':'/dev/null','GIT_OPTIONAL_LOCKS':'0'})
        self.assertEqual(fingerprint.EXCLUDED_PREFIXES,('memory/','_workspace/harness.db'))
