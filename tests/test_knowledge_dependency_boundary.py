"""Runtime dependency isolation and fail-closed read-only projections."""
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from datetime import datetime, timedelta, timezone


class HarnessIsolationTests(unittest.TestCase):
    def test_ordinary_harness_import_and_context_presence_need_no_knowledge(self):
        code = """
import importlib.abc, sqlite3, sys
class Unavailable(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, *args):
        if fullname == 'knowledge' or fullname.startswith('knowledge.'):
            raise ModuleNotFoundError('Knowledge intentionally unavailable')
sys.meta_path.insert(0, Unavailable())
from harness import verification_execution, customer_runner
conn = sqlite3.connect(':memory:')
assert verification_execution.customer_context_exists(conn, 1) is False
conn.execute('CREATE TABLE knowledge_reuse (task_id, consumer, stage, note_id)')
conn.execute("INSERT INTO knowledge_reuse VALUES (1, 'customer-context-v1:scope', 'REFERENCED', NULL)")
assert verification_execution.customer_context_exists(conn, 1) is True
assert not any(x == 'knowledge' or x.startswith('knowledge.') for x in sys.modules)
"""
        result = subprocess.run([sys.executable, '-c', code], capture_output=True,
                                text=True, cwd=Path(__file__).resolve().parents[1])
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_context_callback_runtime_failure_rejects_execution(self):
        from harness.verification_execution import LocalContextDelivery
        from harness.verification_contract import ContractError, digest
        def unavailable():
            raise RuntimeError('prepared Context unavailable')
        body = {'provider_view_sha256': hashlib.sha256(b'body').hexdigest()}
        compiled = SimpleNamespace(text='header\nbody', before_execution=unavailable)
        with tempfile.TemporaryDirectory() as folder:
            delivery = LocalContextDelivery(folder, {**body, 'integrity_hash': digest(body)},
                compiled, authorize=lambda: None,
                expires_at=(datetime.now(timezone.utc)+timedelta(minutes=1)).isoformat(),
                knowledge_config_hash='config')
            with self.assertRaises(ContractError):
                delivery.check()


class ProjectionCurrentnessTests(unittest.TestCase):
    def setUp(self):
        from knowledge.task_context import TaskContexts
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.conn = sqlite3.connect(':memory:')
        self.conn.row_factory = sqlite3.Row
        self.addCleanup(self.conn.close)
        self.conn.executescript("""
CREATE TABLE events(id INTEGER, task_id INTEGER, source TEXT, tool TEXT, detail TEXT);
CREATE TABLE company_evidence_provenance(evidence_id TEXT, artifact_hash TEXT, artifact_id TEXT, task_id INTEGER);
CREATE TABLE company_artifacts(artifact_id TEXT, path TEXT);
""")
        path = self.root/'_workspace/verification/synthetic.json'
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({'task_id': 1, 'context_delivery': {'scope_id': 'scope'},
            'status': 'PASS', 'run_id': 1, 'claim_id': 'synthetic-claim',
            'execution_unit_id': 'synthetic-unit'}))
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        self.conn.execute('INSERT INTO events VALUES (1,1,?,?,?)',
            ('verification','execution.result',json.dumps({'evidence_id':'synthetic-evidence'})))
        self.conn.execute('INSERT INTO company_evidence_provenance VALUES (?,?,?,1)',
            ('synthetic-evidence',sha,'synthetic-artifact'))
        self.conn.execute('INSERT INTO company_artifacts VALUES (?,?)',
            ('synthetic-artifact',str(path.relative_to(self.root))))
        self.records = TaskContexts(SimpleNamespace(root=self.root), 'scope')

    def project(self, **kwargs):
        try:
            return self.records.deliveries(self.conn, 1, **kwargs)[0]
        except Exception as exc:
            self.fail('Projection must fail closed without a Harness dependency: '+repr(exc))

    def test_missing_currentness_is_stale(self):
        self.assertEqual(self.project()['freshness'], 'STALE')

    def test_only_exact_true_can_mark_current(self):
        for answer, expected in [(True,'CURRENT'),(False,'STALE'),(1,'STALE'),(None,'STALE')]:
            with self.subTest(answer=answer):
                self.assertEqual(self.project(currentness=lambda *_: answer)['freshness'],expected)

    def test_unavailable_currentness_is_stale(self):
        def unavailable(*args):
            raise RuntimeError('source unavailable')
        self.assertEqual(self.project(currentness=unavailable)['freshness'], 'STALE')

    def test_modified_evidence_is_not_projected(self):
        (self.root/'_workspace/verification/synthetic.json').write_text('{}')
        self.assertEqual(self.records.deliveries(self.conn, 1), [])


class RunnerStateBoundaryTests(unittest.TestCase):
    def test_private_state_roundtrip_and_hardlink_rejection(self):
        from harness.customer_runner import State
        with tempfile.TemporaryDirectory() as folder:
            if os.name!='posix':
                with self.assertRaisesRegex(RuntimeError,'POSIX file isolation'):
                    State(Path(folder)/'state')
                self.assertEqual(list(Path(folder).iterdir()),[])
                return
            root=Path(folder)/'state'; state=State(root)
            state.write('test.json', {'synthetic':True})
            self.assertEqual(state.read('test.json'), {'synthetic':True})
            os.link(root/'test.json',root/'linked.json')
            with self.assertRaises((OSError,ValueError,RuntimeError)):
                state.read('test.json')

    def test_ancestor_symlink_and_public_directory_are_rejected(self):
        from harness.customer_runner import State
        with tempfile.TemporaryDirectory() as folder:
            if os.name!='posix':
                with self.assertRaisesRegex(RuntimeError,'POSIX file isolation'):
                    State(Path(folder)/'linked'/'state')
                self.assertEqual(list(Path(folder).iterdir()),[])
                return
            root=Path(folder); (root/'actual').mkdir(mode=0o700)
            (root/'linked').symlink_to(root/'actual',target_is_directory=True)
            with self.assertRaises((OSError,ValueError,RuntimeError)):
                State(root/'linked'/'state')
            public=root/'public';public.mkdir(mode=0o755)
            public.chmod(0o755)  # Explicit unsafe fixture even under the runner private umask.
            with self.assertRaises((OSError,ValueError,RuntimeError)):
                State(public)
