"""Uninitialized operational stores stay unchanged and never report ready."""
import argparse
import contextlib
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest import mock

from company.__main__ import _bootstrap
from harness import cli


class StartupDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.path = self.root / '_workspace/harness.db'

    def seed_unrelated_database(self):
        self.path.parent.mkdir()
        with contextlib.closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute('CREATE TABLE preserved(value TEXT)')
            conn.execute("INSERT INTO preserved VALUES('synthetic existing state')")
        return hashlib.sha256(self.path.read_bytes()).hexdigest()

    def test_harness_existing_non_harness_store_is_reported_without_schema_writes(self):
        before = self.seed_unrelated_database()
        output = io.StringIO()
        with mock.patch.object(cli.db, 'db_path', return_value=self.path), mock.patch.object(cli, '_root', return_value=self.root), mock.patch.object(cli.fingerprint, 'worktree_fingerprint', return_value='synthetic'), mock.patch.object(cli.db, 'connect', side_effect=AssertionError('No writable bootstrap')), contextlib.redirect_stdout(output):
            code = cli.cmd_status(argparse.Namespace())
        self.assertNotEqual(code, 0)
        data = json.loads(output.getvalue())
        self.assertEqual(data['state'], 'UNINITIALIZED')
        self.assertFalse(data['ready'])
        self.assertIsNone(data['goal'])
        self.assertEqual(before, hashlib.sha256(self.path.read_bytes()).hexdigest())

    def test_company_bootstrap_does_not_create_a_missing_store(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = _bootstrap(['--root', str(self.root), '--provider', 'codex'])
        self.assertNotEqual(code, 0)
        self.assertEqual(json.loads(output.getvalue())['state'], 'UNINITIALIZED')
        self.assertFalse(self.path.exists())

    def test_harness_missing_store_is_not_success_and_is_not_created(self):
        output = io.StringIO()
        with mock.patch.object(cli.db, 'db_path', return_value=self.path), mock.patch.object(cli, '_root', return_value=self.root), mock.patch.object(cli.fingerprint, 'worktree_fingerprint', return_value='synthetic'), contextlib.redirect_stdout(output):
            code = cli.cmd_status(argparse.Namespace())
        self.assertNotEqual(code, 0)
        data = json.loads(output.getvalue())
        self.assertEqual(data['reason'], 'HARNESS_STORE_ABSENT')
        self.assertFalse(data['ready'])
        self.assertFalse(self.path.exists())

    def test_partial_schema_is_distinct_from_missing_or_ready_without_writes(self):
        self.path.parent.mkdir()
        with contextlib.closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute('CREATE TABLE company_sessions(x INTEGER)')
            conn.execute('CREATE TABLE goals(x INTEGER)')
        before = hashlib.sha256(self.path.read_bytes()).hexdigest()
        for command in ('company', 'harness'):
            output = io.StringIO()
            with self.subTest(command=command), contextlib.redirect_stdout(output):
                if command == 'company':
                    code = _bootstrap(['--root', str(self.root)])
                else:
                    with mock.patch.object(cli.db, 'db_path', return_value=self.path), mock.patch.object(cli, '_root', return_value=self.root), mock.patch.object(cli.fingerprint, 'worktree_fingerprint', return_value='synthetic'):
                        code = cli.cmd_status(argparse.Namespace())
                self.assertNotEqual(code, 0)
                self.assertEqual(json.loads(output.getvalue())['state'], 'INCOMPATIBLE_SCHEMA')
                self.assertEqual(before, hashlib.sha256(self.path.read_bytes()).hexdigest())

    def test_company_bootstrap_preserves_an_existing_unrelated_database(self):
        before = self.seed_unrelated_database()
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = _bootstrap(['--root', str(self.root), '--provider', 'codex'])
        self.assertNotEqual(code, 0)
        self.assertFalse(json.loads(output.getvalue())['ready'])
        self.assertEqual(before, hashlib.sha256(self.path.read_bytes()).hexdigest())

    def test_company_does_not_mislabel_a_corrupt_store_as_uninitialized(self):
        self.path.parent.mkdir()
        self.path.write_bytes(b'not a SQLite database')
        with self.assertRaises(sqlite3.DatabaseError):
            _bootstrap(['--root', str(self.root), '--provider', 'codex'])

    def test_active_but_incomplete_company_store_cannot_trigger_schema_bootstrap(self):
        self.path.parent.mkdir()
        with contextlib.closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute('CREATE TABLE company_sessions(company_session_id TEXT, status TEXT)')
            conn.execute("INSERT INTO company_sessions VALUES('synthetic','ACTIVE')")
        before = hashlib.sha256(self.path.read_bytes()).hexdigest()
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = _bootstrap(['--root', str(self.root)])
        self.assertNotEqual(code, 0)
        self.assertEqual(json.loads(output.getvalue())['state'], 'INCOMPATIBLE_SCHEMA')
        self.assertEqual(before, hashlib.sha256(self.path.read_bytes()).hexdigest())
        from company_session.cli import main as session_main
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = session_main(['--root', str(self.root), 'bootstrap'])
        self.assertNotEqual(code, 0)
        self.assertEqual(json.loads(output.getvalue())['error'], 'INCOMPATIBLE_SCHEMA')
        self.assertEqual(before, hashlib.sha256(self.path.read_bytes()).hexdigest())
