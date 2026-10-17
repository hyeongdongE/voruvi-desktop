"""Native connection ownership and existing bootstrap binding contract."""
from pathlib import Path
import sqlite3
import tempfile
import unittest
from desktop_engine.service import DesktopEngine
from knowledge.bootstrap import initialize

class DesktopConnectionTests(unittest.TestCase):
    def test_connections_close_and_rollback_without_changing_ledger_transactions(self):
        with tempfile.TemporaryDirectory() as temporary:
            engine=DesktopEngine(Path(temporary)/'profile')
            with engine.gateway.ledger.connect() as connection:
                connection.execute('CREATE TABLE desktop_test_connection(value INTEGER)')
            with self.assertRaises(sqlite3.ProgrammingError):connection.execute('SELECT 1')
            with self.assertRaises(RuntimeError):
                with engine.gateway.ledger.connect() as connection:
                    connection.execute('INSERT INTO desktop_test_connection VALUES(1)')
                    raise RuntimeError('TEST rollback')
            with engine.gateway.ledger.connect(read_only=True) as connection:
                self.assertEqual(connection.execute('SELECT COUNT(*) FROM desktop_test_connection').fetchone()[0],0)
            connection=engine.gateway.ledger.connect();connection.close();connection.close()

    def test_injected_bootstrap_checks_all_bindings_before_writing(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary);engine=DesktopEngine(root/'profile')
            valid={'repository':engine.repository,'vault_path':engine.vault,'db_path':engine.gateway.ledger.path,'company_session_id':None,'gateway':engine.gateway}
            for key,value in [('repository',root/'wrong-repo'),('vault_path',root/'wrong-vault'),('db_path',root/'wrong.sqlite3'),('company_session_id','cs_TEST_wrong')]:
                with self.subTest(binding=key),self.assertRaises(ValueError):initialize(**{**valid,key:value})
            self.assertFalse((root/'wrong-repo').exists());self.assertFalse((root/'wrong-vault').exists());self.assertFalse((root/'wrong.sqlite3').exists())
            initialize(**valid)
