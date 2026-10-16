"""Local migration checks in disposable Git repos; no real uploads or auth."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from development import migration_audit as audit


def command(root,*args):
    return subprocess.run(['git','-c','core.hooksPath=/dev/null',*args],cwd=root,
                          capture_output=True,check=True).stdout


class ContentTests(unittest.TestCase):
    def test_redacts_prefix_and_assignment_candidates(self):
        secret='gh'+'p_'+'A'*32
        value=audit.inspect(('token="'+secret+'"').encode())
        self.assertTrue(any(x['kind']=='SECRET_CANDIDATE' for x in value))
        self.assertNotIn(secret,json.dumps(value))

    def test_utf16_credentials_are_not_missed(self):
        secret='gh'+'p_'+'B'*32
        self.assertTrue(any(x['kind']=='SECRET_CANDIDATE' for x in audit.inspect(secret.encode('utf-16'))))

    def test_sqlite_and_binary_contents_also_receive_redacted_ascii_scan(self):
        secret=('gh'+'p_'+'C'*32).encode()
        for header in (b'SQLite format 3\0',b'BINARY\0'):
            result=audit.inspect(header+secret)
            self.assertTrue(any(x['kind']=='SECRET_CANDIDATE' for x in result))
            self.assertNotIn(secret.decode(),json.dumps(result))

    def test_lfs_and_binary_have_no_fake_clearance(self):
        self.assertEqual(audit.inspect(b'\0binary')[0]['kind'],'OPAQUE_BINARY_REVIEW')
        self.assertEqual(audit.inspect(b'version https://git-lfs.github.com/spec/v1\n')[0]['kind'],'LFS_PAYLOAD_NOT_SCANNED')

    def test_credential_examples_and_runtime_paths_are_distinct(self):
        self.assertEqual(audit.path_risk('.env'),'CREDENTIAL_FILE_REVIEW')
        self.assertIsNone(audit.path_risk('.env.example'))
        self.assertEqual(audit.path_risk('notes/data.txt'),None)
        self.assertEqual(audit.path_risk('state/harness.db'),'RUNTIME_OR_EVIDENCE_DATA')
        self.assertEqual(audit.path_risk('docs/evidence/result.json'),'RUNTIME_OR_EVIDENCE_DATA')

    def test_linked_vault_and_hardlink_are_not_followed(self):
        with tempfile.TemporaryDirectory() as folder,tempfile.TemporaryDirectory() as outside:
            root=Path(folder);other=Path(outside);(other/'note.md').write_text('PRIVATE_TEST')
            (root/'linked').symlink_to(other,target_is_directory=True)
            with self.assertRaises((OSError,ValueError)):audit.read_worktree(root,'linked/note.md')
            os.link(other/'note.md',root/'hard.md')
            with self.assertRaises(ValueError):audit.read_worktree(root,'hard.md')


class RepositoryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='migration-audit-TEST-');self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);command(self.root,'init','-q')
        command(self.root,'config','user.name','TEST');command(self.root,'config','user.email','test@example.invalid')
        self.write('source.py','VALUE=1\n');self.commit()

    def write(self,path,text):
        p=self.root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(text)

    def commit(self):
        command(self.root,'add','--all');command(self.root,'commit','-qm','TEST fixture')

    def test_clean_is_only_heuristic_clearance_never_upload_authority(self):
        r=audit.audit(self.root)
        self.assertEqual(r['readiness'],'NO_AUTOMATED_BLOCKERS_REQUIRES_REVIEW')
        self.assertFalse(r['push_authorized']);self.assertTrue(r['index_and_status_unchanged'])

    def test_deleted_history_secret_survives_and_index_is_unchanged(self):
        secret='gh'+'p_'+'D'*32
        self.write('old.txt',secret);self.commit();(self.root/'old.txt').unlink();self.commit()
        before=(self.root/'.git/index').read_bytes();r=audit.audit(self.root)
        self.assertEqual((self.root/'.git/index').read_bytes(),before)
        found=[f for f in r['findings'] if f['scope']=='git_blob' and f['kind']=='SECRET_CANDIDATE']
        self.assertTrue(found);self.assertTrue(found[0]['commits']);self.assertIn('old.txt',found[0]['paths'])
        self.assertEqual(r['readiness'],'BLOCKED');self.assertNotIn(secret,json.dumps(r))

    def test_staged_secret_cannot_hide_behind_clean_worktree_bytes(self):
        secret='gh'+'p_'+'E'*32
        self.write('staged.txt',secret);command(self.root,'add','staged.txt');self.write('staged.txt','clean')
        r=audit.audit(self.root)
        self.assertTrue(any(f['kind']=='SECRET_CANDIDATE' and f.get('in_index') for f in r['findings']))
        self.assertEqual(r['readiness'],'BLOCKED')

    def test_annotated_tag_secret_is_scanned_without_printing_message(self):
        secret='gh'+'p_'+'F'*32
        command(self.root,'tag','-a','test-tag','-m',secret)
        r=audit.audit(self.root)
        self.assertTrue(any(f['scope']=='tag_metadata' and f['kind']=='SECRET_CANDIDATE' for f in r['findings']))
        self.assertNotIn(secret,json.dumps(r))

    def test_ignored_runtime_is_not_read_but_historical_runtime_still_blocks(self):
        self.write('_workspace/data.db','OLD_TEST_RUNTIME');self.commit()
        self.write('.gitignore','_workspace/\n');self.commit()
        self.write('_workspace/untracked-auth.json','DO_NOT_READ')
        r=audit.audit(self.root)
        self.assertTrue(any(f['scope']=='history' and f['kind']=='RUNTIME_OR_EVIDENCE_DATA' for f in r['findings']))
        self.assertFalse(any(f['path']=='_workspace/untracked-auth.json' for f in r['findings']))
        self.assertEqual(r['inventory']['ignored'],1)

    def test_committed_symlink_does_not_read_external_target(self):
        with tempfile.TemporaryDirectory() as outside:
            other=Path(outside)/'secret';other.write_text('DO_NOT_READ')
            (self.root/'linked').symlink_to(other);self.commit()
            r=audit.audit(self.root)
            self.assertTrue(any(f['kind']=='SYMLINK_TARGET_REVIEW' for f in r['findings']))
            self.assertTrue(any(f['kind']=='CONTENT_NOT_SCANNED' for f in r['findings']))

    def test_real_ignore_rules_exclude_data_but_not_source_or_examples(self):
        rules=(Path(__file__).resolve().parents[1]/'.gitignore').read_text()
        self.write('.gitignore',rules)
        excluded=('.env','.codex/auth.json','_workspace/company.db','docs/evidence/run.json','dist/package.whl')
        included=('.env.example','knowledge/schema.py','web_control_plane/static/app.js','AGENTS.md')
        for path in excluded+included:
            self.write(path,'TEST')
            done=subprocess.run(['git','check-ignore','--no-index','-q',path],cwd=self.root,capture_output=True)
            self.assertEqual(done.returncode,0 if path in excluded else 1,path)
