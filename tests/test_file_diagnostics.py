"""Failure-only diagnostics; synthetic data and original exception semantics."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock
from knowledge.vault import Vault

PREFIX='AI_SUPERVISOR_FILE_DIAGNOSTIC_V1 '
class FileDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.vault=Vault(self.root);(self.root/'wiki').mkdir();self.target=self.root/'wiki/index.md';self.target.write_text('TEST ORIGINAL',encoding='utf-8')
    def denied(self):
        error=PermissionError(13,'TEST PRIVATE path username SECRET SID S-1-5-21-TEST');error.winerror=5;return error
    def records(self,stream):
        return [json.loads(line[len(PREFIX):]) for line in stream.getvalue().splitlines() if line.startswith(PREFIX)]
    def test_success_keeps_hash_content_and_has_no_diagnostics(self):
        stream=io.StringIO();real=os.replace
        with contextlib.redirect_stderr(stream),mock.patch('knowledge.vault.os.replace',wraps=real) as replace:
            digest=self.vault.atomic_write('wiki/index.md','TEST NEW')
        self.assertEqual(digest,hashlib.sha256(b'TEST NEW').hexdigest());self.assertEqual(self.target.read_text(),'TEST NEW');self.assertEqual(stream.getvalue(),'');self.assertEqual(replace.call_count,1)
    def test_replace_denial_logs_post_failure_without_retry_and_preserves_original(self):
        error=self.denied();stream=io.StringIO()
        with contextlib.redirect_stderr(stream),mock.patch('knowledge.vault.os.replace',side_effect=error) as replace:
            with self.assertRaises(PermissionError) as raised:self.vault.atomic_write('wiki/index.md','TEST SECRET CONTENT')
        self.assertIs(raised.exception,error);self.assertEqual(replace.call_count,1);self.assertEqual(self.target.read_text(),'TEST ORIGINAL');self.assertEqual(list(self.target.parent.glob('.index.md.*.tmp')),[])
        records=self.records(stream);self.assertEqual(len(records),1,'replacement failure must emit one typed diagnostic')
        record=records[0];self.assertEqual(record['stage'],'ATOMIC_REPLACE');self.assertEqual(record['operation'],'REPLACE');self.assertEqual(record['target_role'],'WIKI_INDEX');self.assertEqual(record['error']['winerror'],5);self.assertEqual(record['error']['errno'],13);self.assertEqual(record['error']['type'],'PermissionError');self.assertEqual(record['metadata_timing'],'POST_FAILURE');self.assertFalse(record['metadata_proves_failure_instant']);self.assertEqual(record['handle_occupancy'],'UNKNOWN');self.assertTrue(record['writer_closed']);self.assertRegex(record['operation_id'],r'^[a-f0-9]{32}$');self.assertTrue(record['source']['exists']);self.assertTrue(record['target']['exists']);self.assertGreaterEqual(record['collected_monotonic_ms'],record['monotonic_ms'])
        for private in [str(self.root),'PRIVATE','username','SECRET','S-1-5-21','TEST ORIGINAL','TEST SECRET CONTENT']:
            self.assertNotIn(private,stream.getvalue())
    def test_diagnostic_stream_failure_never_masks_original_exception(self):
        error=self.denied();stream=mock.Mock();stream.write.side_effect=RuntimeError('PRIVATE DIAGNOSTIC SINK')
        with contextlib.redirect_stderr(stream),mock.patch('knowledge.vault.os.replace',side_effect=error):
            with self.assertRaises(PermissionError) as raised:self.vault.atomic_write('wiki/index.md','TEST NEW')
        self.assertIs(raised.exception,error);self.assertEqual(self.target.read_text(),'TEST ORIGINAL');self.assertTrue(stream.write.called,'failure diagnostic emission attempted')


class PartialDiagnosticsTests(unittest.TestCase):
    setUp=FileDiagnosticsTests.setUp
    denied=FileDiagnosticsTests.denied
    records=FileDiagnosticsTests.records
    def test_unreadable_target_and_security_are_unknown_without_exception_text(self):
        from knowledge import file_diagnostics as d
        real=d._file_metadata;error=self.denied();stream=io.StringIO()
        def metadata(path):
            if Path(path)==self.target:raise PermissionError('PRIVATE METADATA SID S-1-5')
            return real(path)
        with contextlib.redirect_stderr(stream),mock.patch('knowledge.vault.os.replace',side_effect=error),mock.patch.object(d,'_file_metadata',side_effect=metadata),mock.patch.object(d,'_windows_security',side_effect=RuntimeError('PRIVATE TOKEN')):
            with self.assertRaises(PermissionError) as raised:self.vault.atomic_write('wiki/index.md','TEST NEW')
        self.assertIs(raised.exception,error);record=self.records(stream)[0];self.assertTrue(record['source']['exists']);self.assertEqual(record['target']['exists'],'UNKNOWN');self.assertEqual(record['process']['integrity'],'UNKNOWN');self.assertEqual(record['acl']['target_delete'],'UNKNOWN');self.assertNotIn('PRIVATE',stream.getvalue());self.assertEqual(self.target.read_text(),'TEST ORIGINAL')
    def test_post_failure_metadata_does_not_claim_the_target_existed_at_failure(self):
        error=self.denied();stream=io.StringIO()
        def external_transition(*args):self.target.unlink();raise error
        with contextlib.redirect_stderr(stream),mock.patch('knowledge.vault.os.replace',side_effect=external_transition):
            with self.assertRaises(PermissionError):self.vault.atomic_write('wiki/index.md','TEST NEW')
        record=self.records(stream)[0];self.assertFalse(record['target']['exists']);self.assertEqual(record['metadata_timing'],'POST_FAILURE');self.assertFalse(record['metadata_proves_failure_instant'])
    def test_clock_rollback_keeps_actual_utc_and_monotonic_collection_order(self):
        from knowledge import file_diagnostics as d
        stream=io.StringIO();error=self.denied()
        with contextlib.redirect_stderr(stream),mock.patch('knowledge.vault.os.replace',side_effect=error),mock.patch.object(d.time,'time_ns',side_effect=[2000000000,1000000000]),mock.patch.object(d.time,'monotonic_ns',side_effect=[5000000,6000000]):
            with self.assertRaises(PermissionError):self.vault.atomic_write('wiki/index.md','TEST NEW')
        record=self.records(stream)[0];self.assertEqual(record['failure_observed_utc_ms'],2000);self.assertEqual(record['collected_utc_ms'],1000);self.assertEqual(record['monotonic_ms'],5);self.assertIn('collected_monotonic_ms',record);self.assertEqual(record['collected_monotonic_ms'],6)
    def test_arbitrary_filename_and_exception_subclass_do_not_become_log_fields(self):
        class PRIVATE_EXCEPTION_NAME(OSError):pass
        path=self.root/'wiki/PRIVATE-USER-SECRET.md';path.write_text('PRIVATE FILE CONTENT');error=PRIVATE_EXCEPTION_NAME(13,'PRIVATE EXCEPTION MESSAGE');stream=io.StringIO()
        with contextlib.redirect_stderr(stream),mock.patch('knowledge.vault.os.replace',side_effect=error):
            with self.assertRaises(OSError) as raised:self.vault.atomic_write('wiki/PRIVATE-USER-SECRET.md','PRIVATE NEW CONTENT')
        self.assertIs(raised.exception,error);record=self.records(stream)[0];self.assertEqual(record['target_role'],'VAULT_OTHER');self.assertEqual(record['error']['type'],'OSError');self.assertNotIn('PRIVATE',stream.getvalue())

@unittest.skipUnless(os.name=='nt','actual Windows filesystem denial controls')
class NativeFileDiagnosticsTests(unittest.TestCase):
    setUp=FileDiagnosticsTests.setUp
    records=FileDiagnosticsTests.records
    def test_readonly_target_denial_uses_actual_os_and_preserves_target(self):
        import ctypes
        k=ctypes.WinDLL('kernel32',use_last_error=True);k.GetFileAttributesW.argtypes=[ctypes.c_wchar_p];k.GetFileAttributesW.restype=ctypes.c_ulong;k.SetFileAttributesW.argtypes=[ctypes.c_wchar_p,ctypes.c_ulong]
        original=k.GetFileAttributesW(str(self.target));self.assertNotEqual(original,0xffffffff);self.assertTrue(k.SetFileAttributesW(str(self.target),original|1));stream=io.StringIO()
        try:
            with contextlib.redirect_stderr(stream):
                with self.assertRaises(PermissionError) as raised:self.vault.atomic_write('wiki/index.md','TEST NEW')
        finally:self.assertTrue(k.SetFileAttributesW(str(self.target),original))
        record=self.records(stream)[0];self.assertEqual(record['error']['winerror'],raised.exception.winerror);self.assertTrue(record['target']['readonly']);self.assertEqual(record['process']['token_role'],'PRIMARY');self.assertIn(record['process']['integrity'],['MEDIUM','HIGH']);self.assertEqual(record['acl']['scope'],'DACL_POST_FAILURE_ONLY');self.assertEqual(self.target.read_text(),'TEST ORIGINAL');self.assertEqual(list(self.target.parent.glob('.index.md.*.tmp')),[])
    def test_open_target_handle_denial_is_unknown_occupancy_and_preserves_target(self):
        import ctypes
        from ctypes import wintypes as w
        k=ctypes.WinDLL('kernel32',use_last_error=True);k.CreateFileW.argtypes=[w.LPCWSTR,w.DWORD,w.DWORD,ctypes.c_void_p,w.DWORD,w.DWORD,w.HANDLE];k.CreateFileW.restype=w.HANDLE;k.CloseHandle.argtypes=[w.HANDLE]
        handle=k.CreateFileW(str(self.target),0x80000000,3,None,3,128,None);self.assertNotIn(handle,[None,ctypes.c_void_p(-1).value]);stream=io.StringIO()
        try:
            with contextlib.redirect_stderr(stream):
                with self.assertRaises(PermissionError) as raised:self.vault.atomic_write('wiki/index.md','TEST NEW')
        finally:k.CloseHandle(handle)
        record=self.records(stream)[0];self.assertEqual(record['error']['winerror'],raised.exception.winerror);self.assertIn(raised.exception.winerror,[5,32]);self.assertEqual(record['handle_occupancy'],'UNKNOWN');self.assertEqual(self.target.read_text(),'TEST ORIGINAL');self.assertEqual(list(self.target.parent.glob('.index.md.*.tmp')),[])

if __name__=='__main__':unittest.main()
