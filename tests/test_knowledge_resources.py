"""Owned connections must release handles without losing transaction semantics."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from knowledge.ledger import Ledger


class LedgerLifetimeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.ledger=Ledger(self.temp.name)

    def test_context_commits_and_releases_the_connection(self):
        with self.ledger.connect() as conn:
            conn.execute('CREATE TABLE resource_probe (value TEXT)')
            conn.execute("INSERT INTO resource_probe VALUES ('kept')")
        self.addCleanup(conn.close)
        with self.assertRaises(sqlite3.ProgrammingError):conn.execute('SELECT 1')
        with self.ledger.connect(read_only=True) as reader:
            self.assertEqual(reader.execute('SELECT value FROM resource_probe').fetchone()[0],'kept')

    def test_context_rolls_back_and_releases_on_exception(self):
        with self.ledger.connect() as conn:conn.execute('CREATE TABLE resource_probe (value TEXT)')
        with self.assertRaisesRegex(RuntimeError,'synthetic failure'):
            with self.ledger.connect() as writer:
                writer.execute("INSERT INTO resource_probe VALUES ('discarded')")
                raise RuntimeError('synthetic failure')
        self.addCleanup(writer.close)
        with self.assertRaises(sqlite3.ProgrammingError):writer.execute('SELECT 1')
        with self.ledger.connect(read_only=True) as reader:
            self.assertEqual(reader.execute('SELECT COUNT(*) FROM resource_probe').fetchone()[0],0)

    def test_read_only_context_closes_without_allowing_writes(self):
        with self.ledger.connect():pass
        with self.ledger.connect(read_only=True) as reader:
            with self.assertRaises(sqlite3.OperationalError):reader.execute('CREATE TABLE forbidden (value)')
        self.addCleanup(reader.close)
        with self.assertRaises(sqlite3.ProgrammingError):reader.execute('SELECT 1')

    def test_explicit_connection_stays_open_until_its_owner_closes_it(self):
        conn=self.ledger.connect()
        self.addCleanup(conn.close)
        self.assertEqual(conn.execute('SELECT 1').fetchone()[0],1)
        conn.close()


class ControlStoreLifetimeTests(unittest.TestCase):
    def test_failed_store_initialization_closes_the_owned_connection(self):
        from company import db
        from company_session import store
        from unittest.mock import patch
        original=sqlite3.connect
        with tempfile.TemporaryDirectory() as directory:
            for module,connect in ((db,lambda:db.connect(Path(directory)/'company')),(store,store.SessionStore(Path(directory)/'session').connect)):
                opened=[]
                def capture(*args,**kwargs):
                    conn=original(*args,**kwargs);opened.append(conn);return conn
                try:
                    with patch.object(module,'SCHEMA','INVALID SQL'),patch.object(module.sqlite3,'connect',side_effect=capture):
                        with self.assertRaises(sqlite3.DatabaseError):connect()
                    self.assertEqual(len(opened),1)
                    with self.assertRaises(sqlite3.ProgrammingError):opened[0].execute('SELECT 1')
                finally:
                    for conn in opened:conn.close()

    def test_session_and_company_contexts_commit_then_close(self):
        from company import db
        from company_session.store import SessionStore
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            for connect in (SessionStore(root/'session').connect,lambda:db.connect(root/'company')):
                with connect() as conn:
                    conn.execute('CREATE TABLE resource_probe (value)')
                    conn.execute('INSERT INTO resource_probe VALUES (7)')
                self.addCleanup(conn.close)
                with self.assertRaises(sqlite3.ProgrammingError):conn.execute('SELECT 1')
                with connect() as reader:
                    self.assertEqual(reader.execute('SELECT value FROM resource_probe').fetchone()[0],7)

    def test_session_and_company_contexts_roll_back_then_close(self):
        from company import db
        from company_session.store import SessionStore
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            for connect in (SessionStore(root/'session').connect,lambda:db.connect(root/'company')):
                with connect() as setup:setup.execute('CREATE TABLE resource_probe (value)')
                with self.assertRaisesRegex(RuntimeError,'abort'):
                    with connect() as conn:
                        conn.execute('INSERT INTO resource_probe VALUES (8)')
                        raise RuntimeError('abort')
                self.addCleanup(conn.close)
                with self.assertRaises(sqlite3.ProgrammingError):conn.execute('SELECT 1')
                with connect() as reader:
                    self.assertEqual(reader.execute('SELECT COUNT(*) FROM resource_probe').fetchone()[0],0)
