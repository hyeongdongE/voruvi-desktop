"""Week 2. Exercise new SQLite files, closed copies of 47.9 data and isolation."""
import base64
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from automation_engine.workspace import action, migrate_copy, PAGE
from desktop_engine.personal_workspace import PersonalWorkspace, uid


def pack(rows):
    data = ("거래처,주문번호,주문행,금액\n" + rows).encode()
    return base64.b64encode(data).decode()


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.db = self.home / 'automation.sqlite3'

    def call(self, op, **body):
        return action(self.db, op, body)

    def listing(self, view='tasks', page=0, task=None):
        return self.call('list', view=view, page=page, task=task)

    def create(self):
        return self.call('create', title='주간 매출', goal='금액 확인')['id']

    def execute(self, key, rows="가,001,1,25\n"):
        return self.call('inspect', task={'id': key, 'revision': 1}, files=[pack(rows)])

    def test_101_runs_and_reopen(self):
        self.assertEqual(self.listing()['counts'], dict(tasks=0,archive=0,inbox=0,history=0))
        key = self.create()
        for i in range(101):
            self.assertEqual(self.execute(key,f"비공개상호,SECRET-ORDER,1,{i}\n")['state'],'READY')
        runs = [item for p in range(101//PAGE+1)
                for item in self.listing('history',p,key)['items']]
        self.assertEqual(len({item['id'] for item in runs}),101)
        self.assertEqual(runs[0]['summary']['total'],'100.00')
        self.assertEqual(runs[-1]['summary']['total'],'0.00')
        self.assertEqual(self.listing()['items'][0]['executions'],101)
        for raw in (b'SECRET-ORDER','비공개상호'.encode()):
            self.assertNotIn(raw, self.db.read_bytes())

    def test_history_retains_old_title_and_rejects_stale_edit(self):
        key = self.create()
        self.execute(key)
        self.call('edit', id=key,revision=1,title='월간 매출',goal='변경')
        with self.assertRaisesRegex(ValueError,'STALE'):
            self.execute(key)
        self.assertEqual(self.listing('history')['items'][0]['title'],'주간 매출')
        self.call('archive', id=key, revision=2, archived=True)
        self.assertEqual(self.listing('archive')['size'],1)
        with self.assertRaises(ValueError):
            self.call('inspect', task={'id':key,'revision':3}, files=[pack('가,1,1,10')])
        self.call('archive', id=key, revision=3, archived=False)
        self.assertEqual(self.listing()['items'][0]['title'],'월간 매출')

    def test_concurrent_edits_have_one_winner(self):
        key=self.create()
        def try_edit(title):
            try:
                self.call('edit',id=key,revision=1,title=title,goal='검사')
                return 'ok'
            except ValueError as error:
                return str(error)
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(try_edit,['월','금']),['ok','STALE'])

    def test_quick_and_inbox(self):
        self.call('inspect', task=None, files=[pack('가,01,1,99')])
        self.assertEqual(self.listing('history')['size'],0)
        key=self.create()
        self.execute(key,'가,01,1,10\n가,01,1,10')
        self.execute(key,'나,02,1,NaN')
        pending=self.listing('inbox')
        self.assertEqual(pending['size'],2)
        run=pending['items'][0]
        self.assertEqual(run['state'],'BLOCKED')
        self.call('ack',id=run['id'])
        with self.assertRaisesRegex(ValueError,'STALE'):
            self.call('ack',id=run['id'])
        self.assertEqual(self.listing('inbox')['size'],1)
        history=self.listing('history')
        self.assertEqual(history['size'],2)
        self.assertEqual(history['items'][0]['state'],'BLOCKED')
        self.assertIsNotNone(history['items'][0]['acknowledged'])

    def test_copy_migration_rollback_and_no_grants(self):
        original=self.home/'original.sqlite3'
        old=PersonalWorkspace(original)
        for rev in range(2):
            old.action('create',dict(revision=rev,title=f'테스트 {rev}',goal='검사'))
        copy=self.home/'closed-copy.sqlite3'
        shutil.copyfile(original,copy)
        with sqlite3.connect(copy) as legacy:
            data=json.loads(legacy.execute('SELECT data FROM personal_workspace').fetchone()[0])
            data['works'][0].update(grants=['private'],reviews=['private'],paths=['private'])
            legacy.execute("UPDATE personal_workspace SET data=?",(json.dumps(data),))
        legacy.close()
        before=copy.read_bytes()
        result=migrate_copy(self.db,copy)
        self.assertEqual(result['count'],2)
        self.assertEqual(self.listing()['counts'],dict(tasks=2,archive=0,inbox=0,history=0))
        self.assertNotIn(b'private',self.db.read_bytes())
        self.assertEqual(copy.read_bytes(),before)
        with self.assertRaisesRegex(ValueError,'DUPLICATE'):
            migrate_copy(self.db,copy)
        self.assertEqual(self.call('undo',batch=result['batch'])['count'],2)
        result=migrate_copy(self.db,copy)
        self.execute(result['id'])
        with self.assertRaisesRegex(ValueError,'USED'):
            self.call('undo',batch=result['batch'])
        self.assertEqual(self.listing()['size'],2)
        self.assertEqual(copy.read_bytes(),before)

    def test_partial_import_rolls_back(self):
        snapshot=self.home/'old.sqlite3'
        data={'works':[dict(id=uid(),title='a',goal='b'),dict(id=uid(),title='',goal='b')]}
        with sqlite3.connect(snapshot) as db:
            db.execute("CREATE TABLE personal_workspace(id INTEGER PRIMARY KEY,data TEXT)")
            db.execute("INSERT INTO personal_workspace VALUES(1,?)",(json.dumps(data),))
        db.close()
        with self.assertRaises(ValueError):
            migrate_copy(self.db,snapshot)
        self.assertEqual(self.listing()['size'],0)

    def test_no_renderer_authority_and_no_history_injection(self):
        for op,body in [('create',dict(title='a',goal='b',grants=True)),
                        ('inspect',dict(files=[],task=None,state='READY')),
                        ('run',dict(command='none')),
                        ('import',dict(record={'schema':'other'}))]:
            with self.assertRaises(ValueError):
                self.call(op,**body)
        self.assertEqual(self.listing()['size'],0)

    def test_future_database_unmodified(self):
        with sqlite3.connect(self.db) as db:
            db.execute('PRAGMA user_version=99')
        db.close()
        before=self.db.read_bytes()
        with self.assertRaisesRegex(ValueError,'VERSION'):
            self.listing()
        self.assertEqual(before,self.db.read_bytes())
