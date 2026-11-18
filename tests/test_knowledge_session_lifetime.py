"""Canonical session journal handles must not invalidate their own handoff."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from company_session.store import GitState, SessionStore


class SessionJournalTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.git('init','-q')
        self.git('-c','user.name=Test','-c','user.email=test@example.invalid','commit','--allow-empty','-qm','synthetic fixture')

    def git(self,*args):
        return subprocess.run(['git',*args],cwd=self.root,check=True,capture_output=True)

    def test_open_and_closed_session_handles_have_the_same_git_state(self):
        store=SessionStore(self.root)
        store.create('synthetic session',provider='codex')
        before=GitState.inspect(self.root)
        self.assertIn('_workspace/harness.db',before.changed_files)
        with store.connect() as conn:
            conn.execute('BEGIN IMMEDIATE')
            self.assertTrue((self.root/'_workspace/harness.db-wal').exists())
            self.assertEqual(GitState.inspect(self.root),before)

    def test_tracked_journals_and_other_database_paths_are_still_visible(self):
        workspace=self.root/'_workspace';workspace.mkdir()
        tracked=workspace/'harness.db-wal';tracked.write_bytes(b'original')
        self.git('add','_workspace/harness.db-wal')
        self.git('-c','user.name=Test','-c','user.email=test@example.invalid','commit','-qm','tracked fixture')
        tracked.write_bytes(b'changed')
        (workspace/'other.db-wal').write_bytes(b'visible')
        (workspace/'harness.db-wal.backup').write_bytes(b'visible')
        state=GitState.inspect(self.root)
        self.assertTrue(state.dirty)
        for path in ('_workspace/harness.db-wal','_workspace/other.db-wal','_workspace/harness.db-wal.backup'):
            self.assertIn(path,state.changed_files)
