"""OS-preparation code tests. Simulated root metadata is NOT cross-UID proof."""
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from deploy.authority import prepare_worker_os as prep, preflight


def archive(entries):
    buffer=io.BytesIO()
    with tarfile.open(fileobj=buffer,mode='w:gz') as tar:
        for name,data,kind in entries:
            item=tarfile.TarInfo(name);item.mode=0o755
            if kind=='symlink':item.type=tarfile.SYMTYPE;item.linkname=data;tar.addfile(item)
            else:
                item.size=len(data);tar.addfile(item,io.BytesIO(data))
    return buffer.getvalue()


def valid_package():
    return [(n,b'\x7fELFTEST','file') for n in ('bin/codex','bin/codex-code-mode-host','codex-path/rg','codex-resources/bwrap')]+[
        ('codex-package.json',json.dumps({'version':prep.CODEX_VERSION}).encode(),'file')]


class OSPreparationTests(unittest.TestCase):
    def test_nonroot_apply_stops_before_reading_or_changing_anything(self):
        with patch.object(prep.os,'geteuid',return_value=1001),patch.object(prep,'checked_file') as read,patch.object(prep.subprocess,'run') as run:
            with self.assertRaisesRegex(prep.PreparationError,'Administrator'):
                prep.prepare(Path('/unused'),apply=True)
        read.assert_not_called();run.assert_not_called()

    def test_pinned_public_file_rejects_wrong_hash_link_fifo_and_hardlink(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);leaf=root/'public';leaf.write_bytes(b'TEST')
            sha=hashlib.sha256(b'TEST').hexdigest();self.assertEqual(prep.checked_file(leaf,sha),b'TEST')
            with self.assertRaises(prep.PreparationError):prep.checked_file(leaf,'0'*64)
            link=root/'link';link.symlink_to(leaf)
            with self.assertRaises(OSError):prep.checked_file(link,sha)
            fifo=root/'fifo';os.mkfifo(fifo)
            with self.assertRaises(prep.PreparationError):prep.checked_file(fifo,sha)
            os.link(leaf,root/'hardlink')
            with self.assertRaises(prep.PreparationError):prep.checked_file(leaf,sha)

    def test_native_package_preserves_layout_without_any_execution(self):
        with patch.object(prep.subprocess,'run') as run:
            result=prep.codex_members(archive(valid_package()))
        run.assert_not_called();self.assertTrue(result['bin/codex'][0].startswith(b'\x7fELF'))
        self.assertEqual(result['bin/codex'][1],0o555)

    def test_archive_traversal_symlinks_and_duplicate_paths_denied(self):
        for extra in [('../escape',b'x','file'),('/absolute',b'x','file'),
                      ('bin/link','/etc/passwd','symlink'),('bin/codex',b'x','file'),('bin//ambiguous',b'x','file')]:
            with self.subTest(path=extra[0]),self.assertRaises(prep.PreparationError):
                prep.codex_members(archive(valid_package()+[extra]))

    def test_wrong_version_missing_helpers_and_non_native_entry_denied(self):
        original=valid_package()
        wrong=[(n,json.dumps({'version':'0.0.0'}).encode() if n=='codex-package.json' else d,k) for n,d,k in original]
        script=[(n,b'#!/bin/sh' if n=='bin/codex' else d,k) for n,d,k in original]
        for entries in (original[1:],wrong,script):
            with self.assertRaises(prep.PreparationError):prep.codex_members(archive(entries))

    def test_existing_nonroot_or_mutable_installation_parent_denied(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(prep.PreparationError):prep._root_chain(Path(d))

    def test_identity_drift_is_not_repaired_or_added_to_existing_groups(self):
        worker=SimpleNamespace(pw_uid=2001,pw_gid=2001,pw_dir=str(prep.HOME_PATH),pw_shell='/usr/sbin/nologin')
        trusted=SimpleNamespace(pw_uid=1001)
        with patch.object(prep.pwd,'getpwnam',side_effect=[worker,trusted]),patch.object(prep.os,'getgrouplist',return_value=[2001,27]),patch.object(prep.subprocess,'run') as run:
            with self.assertRaisesRegex(prep.PreparationError,'identity conflicts'):prep._account()
        run.assert_not_called()

    def test_dry_run_never_creates_account_or_installs_or_executes_cli(self):
        with tempfile.TemporaryDirectory() as d,patch.object(prep,'checked_file',side_effect=[b'\x7fELFTEST',b'archive']),patch.object(prep,'codex_members',return_value={'bin/codex':(b'TEST',0o555)}),patch.object(prep,'_account',return_value=None),patch.object(prep,'_private_home'),patch.object(prep,'_root_chain'),patch.object(prep,'_existing_version',return_value=False),patch.object(prep,'_install') as install,patch.object(prep.subprocess,'run') as run:
            result=prep.prepare(Path(d))
        self.assertEqual(result['status'],'PLAN_ONLY');self.assertEqual(result['actual_ai_calls'],0)
        self.assertEqual(result['live'],'BLOCKED');install.assert_not_called();run.assert_not_called()

    def test_mock_administrator_apply_has_only_one_fixed_useradd_and_no_provider_run(self):
        # Mock ownership/UID, temporary home only: not an actual OS preparation.
        with tempfile.TemporaryDirectory() as d:
            home=Path(d)/'worker-home'
            worker=SimpleNamespace(pw_uid=2001,pw_gid=2001)
            with patch.object(prep.os,'geteuid',return_value=0),patch.object(prep,'HOME_PATH',home),\
                 patch.object(prep,'checked_file',side_effect=[b'\x7fELFTEST',b'archive']),\
                 patch.object(prep,'codex_members',return_value={'bin/codex':(b'TEST',0o555)}),\
                 patch.object(prep,'_account',side_effect=[None,worker]),patch.object(prep,'_private_home'),\
                 patch.object(prep,'_root_chain'),patch.object(prep,'_existing_version',return_value=False),\
                 patch.object(prep,'_install',return_value='SIMULATED'),patch.object(prep.os,'chown') as chown,\
                 patch.object(prep.subprocess,'run') as run:
                value=prep.prepare(Path(d),apply=True)
            self.assertEqual(home.stat().st_mode&0o777,0o700)
            self.assertEqual(chown.call_count,6)
            self.assertEqual(chown.call_args.args,(home,2001,2001))
            for relative in ('tmp','.cache','.config','.local','.local/share'):
                self.assertEqual((home/relative).stat().st_mode&0o777,0o700)
            self.assertEqual(run.call_count,1)
            self.assertEqual(run.call_args.args[0],['/usr/sbin/useradd','--system','--user-group','--no-create-home',
                '--home-dir',str(home),'--shell','/usr/sbin/nologin','aicompany-worker'])
            self.assertEqual(value['actual_ai_calls'],0);self.assertEqual(value['live'],'BLOCKED')
            self.assertEqual(value['worker_uid_tests'],'NOT_RUN')

    def test_install_conflict_is_detected_before_any_account_creation(self):
        with tempfile.TemporaryDirectory() as d,patch.object(prep.os,'geteuid',return_value=0),\
             patch.object(prep,'checked_file',side_effect=[b'\x7fELFTEST',b'archive']),\
             patch.object(prep,'codex_members',return_value={'bin/codex':(b'TEST',0o555)}),\
             patch.object(prep,'_account',return_value=None),patch.object(prep,'_private_home'),\
             patch.object(prep,'_root_chain'),patch.object(prep,'_existing_version',side_effect=prep.PreparationError('conflict')),\
             patch.object(prep.subprocess,'run') as run:
            with self.assertRaisesRegex(prep.PreparationError,'conflict'):prep.prepare(Path(d),apply=True)
        run.assert_not_called()

    def test_exact_existing_install_is_idempotent_not_overwritten(self):
        with patch.object(prep,'_existing_version',return_value=True),patch.object(prep,'_make_root_dirs') as create:
            self.assertEqual(prep._install(Path('/not-used'),{}),'ALREADY_PRESENT_EXACT_BYTES_AND_MODES')
        create.assert_not_called()

    def probe_fixture(self, payload):
        # Only mocks administrative calls; no root, Worker or system files.
        with tempfile.TemporaryDirectory() as d:
            home=Path(d);worker=SimpleNamespace(pw_uid=2001,pw_gid=2001)
            with patch.object(prep.os,'geteuid',return_value=0),patch.object(prep,'HOME_PATH',home),\
                 patch.object(prep,'checked_file',side_effect=[b'\x7fELFTEST',b'archive']),\
                 patch.object(prep,'codex_members',return_value={'bin/codex':(b'TEST',0o555)}),\
                 patch.object(prep,'_account',return_value=worker),patch.object(prep,'_private_home'),\
                 patch.object(prep,'_root_chain'),patch.object(prep,'_existing_version',return_value=True),\
                 patch.object(prep,'_install',return_value='SIMULATED'),\
                 patch.object(prep.subprocess,'run',return_value=SimpleNamespace(stdout=json.dumps(payload),returncode=0)) as run:
                value=prep.prepare(home,apply=True,probe=True)
            self.assertEqual(run.call_args.args[0][:7],['/usr/sbin/runuser','-u','aicompany-worker','--','/usr/bin/python3','-s','-E'])
            self.assertEqual(set(run.call_args.kwargs['env']),{'PATH','HOME','LANG'})
            return value

    def test_probe_mock_pass_is_filesystem_only_wrong_uid_cannot_pass(self):
        value=self.probe_fixture({'schema_version':1,'euid':2001,'pass':True})
        self.assertEqual(value['worker_uid_tests'],'FILESYSTEM_PASS_ONLY')
        self.assertEqual(value['live'],'BLOCKED');self.assertEqual(value['gate'],'NOT_EVALUATED')
        value=self.probe_fixture({'schema_version':1,'euid':0,'pass':True})
        self.assertEqual(value['worker_uid_tests'],'FAIL')

    def test_malformed_or_stringified_probe_is_not_a_permission_proof(self):
        for payload in ([],{'schema_version':1,'euid':2001,'pass':'true'}):
            with self.assertRaises(prep.PreparationError):self.probe_fixture(payload)

    def test_same_uid_private_file_is_readable_not_customer_credential_isolation(self):
        with tempfile.TemporaryDirectory() as d:
            leaf=Path(d)/'TEST-NOT-A-CREDENTIAL';leaf.write_text('TEST ONLY');leaf.chmod(0o600)
            code='import os,sys; f=open(sys.argv[1]); assert f.read()=="TEST ONLY"; print(os.geteuid())'
            result=subprocess.run([sys.executable,'-I','-c',code,str(leaf)],capture_output=True,text=True,timeout=3,
                env={'PATH':'/usr/bin:/bin','HOME':'/nonexistent'})
        self.assertEqual(result.returncode,0);self.assertEqual(int(result.stdout),os.geteuid())
        self.assertIn('DO_NOT_PROVISION',preflight.provider_readiness()['credential_isolation'])

    def test_cross_uid_probe_does_not_inherit_operator_environment(self):
        with patch.object(preflight.os,'geteuid',return_value=0),patch.object(preflight.shutil,'which',return_value='/usr/sbin/runuser'),patch.object(preflight.subprocess,'run',return_value=SimpleNamespace(returncode=1,stdout='{"pass":false}')) as run:
            result=preflight._worker_probe(Path('/repo'),'aicompany-worker',{'uid':2001},Path('/workspace'),Path('/operator-home'))
        self.assertEqual(result['status'],'FAIL');self.assertEqual(set(run.call_args.kwargs['env']),{'PATH','HOME','LANG'})
        self.assertEqual(run.call_args.kwargs['cwd'],'/')


if __name__=='__main__':unittest.main()
