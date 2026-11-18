import base64
import csv
import io
import json
from pathlib import Path
import tempfile
import time
import unittest

from personal_tools.factory import ToolFactory
from personal_tools.factory_verify import verify_csv
from personal_tools.model import ToolError


def source(name, text):
    return {'name': name, 'data': base64.b64encode(text.encode('utf-8')).decode('ascii')}


class FactoryTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.factory = ToolFactory(Path(self.temp.name))
        self.inputs = [source('one.csv', '번호,금액,이름\n001,0.1,가\n002,0.2,나\n'),
                       source('two.csv', '번호,금액,이름\n002,0.2,나\n003,0.3,다\n')]

    def tearDown(self):
        self.temp.cleanup()

    def preview(self, **extra):
        return self.factory.action('preview', {'text': '여러 CSV 파일을 합치고 중복을 제거해 줘', 'inputs': self.inputs, **extra})

    def confirm(self, preview, **extra):
        return self.factory.action('confirm', {'token': preview['token'], 'requestId': 'op-1', 'approved': True, **extra})

    def test_problem_structure_and_unsupported_requests(self):
        p = self.factory.action('analyze', {'text': 'CSV 파일을 합치고 중복을 제거해 줘'})
        self.assertTrue(p['supported']); self.assertEqual(p['aiCalls'], 0)
        self.assertIn('permissions', p); self.assertIn('success', p)
        for text in ['다 정리해 줘', '사진 이름을 바꿔 줘', 'CSV 합치고 이메일로 보내 줘', 'CSV 합치고 금액을 두 배로 계산해 줘']:
            self.assertFalse(self.factory.action('analyze', {'text': text})['supported'])

    def test_preview_independent_check_approval_register_and_restart(self):
        p = self.preview()
        self.assertEqual(p['state'], 'AWAITING_APPROVAL')
        self.assertEqual(p['summary'], {'inputRows':4, 'outputRows':3, 'duplicates':1})
        self.assertTrue(all(c['passed'] for c in p['checks']))
        self.assertEqual(p['totals']['금액'], {'input':'0.8','output':'0.6','removed':'0.2'})
        self.assertEqual(self.factory.action('status', {})['tools'], [])
        r = self.confirm(p)
        self.assertEqual(r['state'], 'COMPLETED'); self.assertEqual(r['tool']['version'], 1)
        self.factory = ToolFactory(Path(self.temp.name))
        s = self.factory.action('status', {})
        self.assertEqual(len(s['tools']), 1); self.assertEqual(len(s['runs']), 1)
        output = self.factory.action('output', {'runId': r['id']})
        rows = list(csv.reader(io.StringIO(base64.b64decode(output['data']).decode('utf-8-sig'))))
        self.assertEqual(rows[1][0], '001'); self.assertEqual(len(rows), 4)

    def test_requires_explicit_approval(self):
        p = self.preview()
        for approved in [False, None, 'true', 1]:
            with self.assertRaises(ToolError):
                self.factory.action('confirm', {'token':p['token'],'requestId':'op','approved':approved})
        self.assertEqual(self.factory.action('status', {})['tools'], [])

    def test_reuse_new_input_without_new_problem(self):
        first = self.confirm(self.preview())
        p = self.preview(toolId=first['tool']['id'], version=1)
        r = self.confirm(p, requestId='op-2')
        self.assertEqual(r['tool']['id'], first['tool']['id'])
        self.assertEqual(r['tool']['uses'], 2)
        self.assertEqual(r['tool']['version'], 1)

    def test_key_conflict_does_not_silently_drop_different_rows(self):
        self.inputs[1] = source('two.csv', '번호,금액,이름\n002,9,다른값\n')
        with self.assertRaisesRegex(ToolError, '다른 값'):
            self.preview(keys=['번호'])
        self.assertEqual(self.factory.action('status', {})['tools'], [])

    def test_header_mapping_reorders_and_explicit_aliases(self):
        self.inputs[1] = source('two.csv', '이름,금액,번호\n나,0.2,002\n다,0.3,003\n')
        self.assertEqual(self.preview()['summary']['outputRows'],3)
        self.inputs[1] = source('two.csv', '이름,가격,번호\n나,0.2,002\n다,0.3,003\n')
        with self.assertRaises(ToolError): self.preview()
        p = self.preview(mappings=[{}, {'번호':'번호','금액':'가격','이름':'이름'}])
        self.assertEqual(p['summary']['outputRows'],3)

    def test_saved_schema_changed_types_and_missing_columns_block(self):
        r = self.confirm(self.preview())
        self.inputs = [source('bad.csv', '번호,금액,이름\n001,모름,가\n')]
        with self.assertRaisesRegex(ToolError, '자료형'): self.preview(toolId=r['tool']['id'],version=1)
        self.inputs = [source('bad.csv', '번호,이름\n001,가\n')]
        with self.assertRaises(ToolError): self.preview(toolId=r['tool']['id'],version=1)

    def test_version_update_restore_and_old_preview_rejected(self):
        r = self.confirm(self.preview())
        tool = r['tool']['id']
        old = self.preview(toolId=tool,version=1)
        changed = self.preview(toolId=tool,version=1,keys=['번호'],update=True)
        updated = self.confirm(changed,requestId='op-2')
        self.assertEqual(updated['tool']['version'],2)
        with self.assertRaises(ToolError): self.confirm(old,requestId='old')
        restored = self.factory.action('restore', {'toolId':tool,'version':2,'target':1,'requestId':'restore','approved':True})
        self.assertEqual(restored['version'],3)
        self.assertEqual(len(restored['revisions']),3)
        self.assertEqual(len(self.factory.action('status', {})['runs']),2)

    def test_confirm_idempotent_and_payload_conflict(self):
        p=self.preview(); first=self.confirm(p)
        self.assertEqual(first,self.confirm(p))
        with self.assertRaises(ToolError): self.confirm(self.preview())
        self.assertEqual(len(self.factory.action('status', {})['runs']),1)

    def test_preview_cancel_and_expiry_are_safe(self):
        p=self.preview();self.factory.action('cancel', {'token':p['token']})
        with self.assertRaises(ToolError):self.confirm(p)
        p=self.preview();self.factory.pending[p['token']]['expires']=0
        with self.assertRaises(ToolError):self.confirm(p)

    def test_no_paths_or_executable_definitions_or_unknown_fields(self):
        for params in [{'text':'CSV 합쳐줘','inputs':self.inputs,'command':'whoami'},
                       {'text':'CSV 합쳐줘','inputs':[{'name':'../a.csv','data':self.inputs[0]['data']}]},
                       {'text':'CSV 합쳐줘','inputs':[{'name':'a.csv','path':'C:/secret'}]}]:
            with self.assertRaises(ToolError): self.factory.action('preview',params)
        with self.assertRaises(ToolError): self.factory.action('shell.execute',{})

    def test_malformed_empty_duplicate_headers_and_formula_cells(self):
        for text in ['', 'a,a\n1,2', 'a,b\n1', 'a,b\n1,2,3', 'a,b\n=HYPERLINK("bad"),2', 'a,b\n@SUM(1),2']:
            self.inputs=[source('bad.csv',text)]
            with self.assertRaises(ToolError):self.preview()

    def test_independent_verifier_rejects_tampered_rows_and_totals(self):
        p=self.preview();job=self.factory.pending[p['token']]
        self.assertTrue(verify_csv(job['parts'], job['definition']['rules'], job['bytes'])['passed'])
        for output in [b'a,b\n1,2', job['bytes'].replace(b'0.3',b'0.9'), job['bytes']+b'001,0.1,x\r\n']:
            self.assertFalse(verify_csv(job['parts'],job['definition']['rules'],output)['passed'])

    def test_failed_atomic_commit_preserves_prior_tool_and_result(self):
        from unittest.mock import patch
        r=self.confirm(self.preview());p=self.preview(toolId=r['tool']['id'],version=1)
        with patch.object(self.factory,'_insert_run',side_effect=OSError('injected')):
            with self.assertRaises(OSError):self.confirm(p,requestId='op-2')
        fresh=ToolFactory(Path(self.temp.name)).action('status',{})
        self.assertEqual(fresh['tools'][0]['uses'],1);self.assertEqual(len(fresh['runs']),1)

    def test_delete_requires_approval_and_removes_only_tool_owned_rows(self):
        r=self.confirm(self.preview());tool=r['tool']['id']
        with self.assertRaises(ToolError):self.factory.action('delete',{'toolId':tool,'version':1,'approved':False})
        deletion={'toolId':tool,'version':1,'epoch':1,'approved':True,'requestId':'delete-1'}
        self.factory.action('delete',deletion)
        self.assertTrue(self.factory.action('delete',deletion)['deleted'])
        s=self.factory.action('status',{});self.assertEqual(s['tools'],[]);self.assertEqual(s['runs'],[])
        self.assertEqual(len(s['trash']),1)
        with self.assertRaises(ToolError):self.factory.action('output',{'runId':r['id']})
        self.factory.action('recover',{'toolId':tool,'version':1,'epoch':2,'approved':True,'requestId':'recover-1'})
        s=self.factory.action('status',{});self.assertEqual(len(s['tools']),1);self.assertEqual(len(s['runs']),1)
        self.assertEqual(s['tools'][0]['version'],1);self.assertEqual(s['tools'][0]['epoch'],3)

    def test_durable_confirmation_receipt_and_no_receipt_is_not_a_commit(self):
        p=self.preview();body={'token':p['token'],'requestId':'receipt','approved':True}
        self.assertEqual(self.factory.action('receipt',body),{'found':False})
        result=self.factory.action('confirm',body)
        other=ToolFactory(Path(self.temp.name))
        self.assertEqual(other.action('receipt',body),{'found':True,'result':result})
        self.assertNotIn(p['token'],self.factory.pending)
        with self.assertRaises(ToolError):other.action('receipt',{**body,'token':'a'*32})

    def test_permanent_purge_keeps_only_idempotent_deletion_receipt(self):
        r=self.confirm(self.preview());tool=r['tool']['id']
        self.factory.action('delete',{'toolId':tool,'version':1,'epoch':1,'approved':True,'requestId':'trash'})
        body={'toolId':tool,'version':1,'epoch':2,'approved':True,'requestId':'purge'}
        self.assertTrue(self.factory.action('purge',body)['purged'])
        self.assertTrue(self.factory.action('purge',body)['purged'])
        s=self.factory.action('status',{});self.assertEqual(s['trash'],[])
        with self.factory.connection() as c:
            self.assertEqual(c.execute('SELECT count(*) FROM runs').fetchone()[0],0)
            self.assertEqual(c.execute('SELECT count(*) FROM versions').fetchone()[0],0)
            receipts=[json.loads(row['result']) for row in c.execute('SELECT result FROM operations')]
            self.assertTrue(all('definition' not in json.dumps(item) for item in receipts))

    def test_saved_recipe_does_not_depend_on_future_language_recognition(self):
        from unittest.mock import patch
        r=self.confirm(self.preview())
        with patch('personal_tools.factory.analyze',side_effect=AssertionError('Do not re-interpret saved requests')):
            p=self.factory.action('preview',{'toolId':r['tool']['id'],'version':1,'inputs':self.inputs})
        self.assertEqual(p['state'],'AWAITING_APPROVAL')

    def test_idle_expiry_callback_clears_unapproved_raw_data(self):
        from unittest.mock import patch
        callbacks=[]
        class Timer:
            def __init__(self,seconds,fn):callbacks.append(fn)
            def start(self):pass
            def cancel(self):pass
        with patch('personal_tools.factory.threading.Timer',Timer):
            p=self.preview()
        callbacks[0]()
        self.assertNotIn(p['token'],self.factory.pending)

    def test_receipt_is_bound_to_action_as_well_as_payload(self):
        r=self.confirm(self.preview());body={'toolId':r['tool']['id'],'version':1,'epoch':1,'approved':True,'requestId':'same-op'}
        self.factory.action('delete',body)
        with self.assertRaises(ToolError):self.factory.action('recover',body)

    def make_legacy(self,folder,trash=False):
        import sqlite3
        from personal_tools.factory import V1_SCHEMA,V1_TRASH_SCHEMA,APP_ID
        from contextlib import closing
        self.confirm(self.preview())
        folder.mkdir();target=folder/'factory.sqlite3'
        with self.factory.connection() as old, closing(sqlite3.connect(target)) as c:
            for sql in V1_TRASH_SCHEMA if trash else V1_SCHEMA:c.execute(sql)
            for table,cols in [('tools',['id','version','definition','uses','created']+(['deleted'] if trash else [])),('versions',['tool_id','version','definition','created']),('runs',['id','tool_id','version','metadata','output']),('operations',['id','digest','result'])]:
                for row in old.execute('SELECT '+','.join(cols)+' FROM '+table):c.execute('INSERT INTO '+table+' VALUES('+','.join('?' for _ in cols)+')',tuple(row))
            c.execute(f'PRAGMA application_id={APP_ID}');c.execute('PRAGMA user_version=1');c.commit()
        return target

    def test_exact_legacy_schema_migrates_additively_and_preserves_rows_outputs_receipts(self):
        from personal_tools.factory import digest
        folder=Path(self.temp.name)/'v1';self.make_legacy(folder)
        # Original v1 receipts used digest(body), not action-scoped digests.
        import sqlite3
        from contextlib import closing
        body={'token':'a'*32,'requestId':'legacy','approved':True}
        with closing(sqlite3.connect(folder/'factory.sqlite3')) as c:
            result={'state':'COMPLETED','legacy':True}
            c.execute('INSERT INTO operations VALUES(?,?,?)',('legacy',digest(body),json.dumps(result)));c.commit()
        migrated=ToolFactory(folder);state=migrated.action('status',{})
        self.assertEqual(len(state['tools']),1);self.assertEqual(len(state['runs']),1)
        self.assertEqual(state['tools'][0]['epoch'],1)
        self.assertEqual(migrated.action('receipt',body)['result'],result)
        output=migrated.action('output',{'runId':state['runs'][0]['id']})
        self.assertIn('001,0.1',base64.b64decode(output['data']).decode('utf-8-sig'))

    def test_interrupted_legacy_migration_rolls_back_to_exact_old_schema(self):
        from unittest.mock import patch
        folder=Path(self.temp.name)/'migration-fail';self.make_legacy(folder)
        with patch.object(ToolFactory,'_schema',side_effect=OSError('injected')):
            with self.assertRaises(OSError):ToolFactory(folder)
        import sqlite3
        from contextlib import closing
        with closing(sqlite3.connect(folder/'factory.sqlite3')) as c:
            self.assertEqual(c.execute('PRAGMA user_version').fetchone()[0],1)
            self.assertEqual(len(c.execute('PRAGMA table_info(tools)').fetchall()),5)
        self.assertEqual(len(ToolFactory(folder).action('status',{})['runs']),1)

    def test_many_trash_recover_cycles_do_not_change_rule_version_or_bloat_history(self):
        r=self.confirm(self.preview());tool=r['tool']['id']
        for i in range(55):
            self.factory.action('delete',{'toolId':tool,'version':1,'epoch':2*i+1,'approved':True,'requestId':f'd{i}'})
            self.factory.action('recover',{'toolId':tool,'version':1,'epoch':2*i+2,'approved':True,'requestId':f'r{i}'})
        t=self.factory.action('status',{})['tools'][0]
        self.assertEqual(t['version'],1);self.assertEqual(len(t['revisions']),1);self.assertEqual(t['epoch'],111)
        with self.assertRaises(ToolError):self.factory.action('delete',{'toolId':tool,'version':1,'epoch':1,'approved':True,'requestId':'stale-delete'})
        p=self.preview(toolId=tool,version=1,update=True,keys=['번호'])
        self.assertEqual(self.confirm(p,requestId='update-after-recovery')['tool']['version'],2)

    def test_receipt_limit_never_blocks_trash_recovery(self):
        r=self.confirm(self.preview());tool=r['tool']['id']
        with self.factory.connection() as c:
            c.executemany('INSERT INTO operations VALUES(?,?,?)',[(f'filler-{i}','x','{}') for i in range(1999)])
            c.executemany('INSERT INTO receipt_clock VALUES(?,?,?)',[(f'filler-{i}',time.time(),'confirm') for i in range(1999)]);c.commit()
        self.factory.action('delete',{'toolId':tool,'version':1,'epoch':1,'approved':True,'requestId':'at-limit-delete'})
        self.factory.action('recover',{'toolId':tool,'version':1,'epoch':2,'approved':True,'requestId':'at-limit-recover'})
        s=self.factory.action('status',{});self.assertEqual(len(s['runs']),1);self.assertEqual(s['tools'][0]['uses'],1)

    def test_foreign_database_is_not_migrated(self):
        import sqlite3
        from contextlib import closing
        directory=Path(self.temp.name)/'foreign';directory.mkdir();db=directory/'factory.sqlite3'
        with closing(sqlite3.connect(db)) as c:
            c.execute('CREATE TABLE user_data(value TEXT)');c.commit()
        original=db.read_bytes()
        with self.assertRaises(ToolError):ToolFactory(directory)
        self.assertEqual(db.read_bytes(),original)

    def test_token_cannot_register_twice_with_a_different_request(self):
        p=self.preview();self.confirm(p)
        with self.assertRaises(ToolError):self.confirm(p,requestId='another')

    def test_unknown_extra_intent_is_blocked(self):
        for s in ['CSV 합치고 비밀번호를 읽어줘','CSV 합치고 원본 파일 이름도 바꿔줘','CSV 합치고 첫 행만 남겨줘','CSV 합쳐줘']:
            self.assertFalse(self.factory.action('analyze',{'text':s})['supported'])

    def test_formula_headers_rejected_and_numeric_precision_is_not_rounded(self):
        self.inputs=[source('bad.csv','=HYPERLINK,금액\nx,1')]
        with self.assertRaises(ToolError):self.preview()
        self.inputs=[source('amount.csv','번호,금액\n001,0.1234567890123')]
        with self.assertRaisesRegex(ToolError,'검사'):self.preview()

    def test_process_exit_during_result_commit_keeps_previous_state(self):
        import subprocess,sys
        self.confirm(self.preview())
        program='''import sys,os\nfrom pathlib import Path\nfrom personal_tools.factory import ToolFactory\nf=ToolFactory(Path(sys.argv[1]))\np=f.action("preview",{"text":"CSV 합치고 중복을 제거해 줘","inputs":__import__("json").loads(sys.argv[2])})\noriginal=f._insert_run\ndef stop(c,r,b):\n original(c,r,b)\n os._exit(17)\nf._insert_run=stop\nf.action("confirm",{"token":p["token"],"requestId":"interrupted","approved":True})\n'''
        child=subprocess.run([sys.executable,'-c',program,self.temp.name,json.dumps(self.inputs)],capture_output=True,timeout=15)
        self.assertEqual(child.returncode,17,child.stderr)
        status=ToolFactory(Path(self.temp.name)).action('status',{})
        self.assertEqual(len(status['tools']),1);self.assertEqual(len(status['runs']),1)

    def test_concurrent_rule_changes_only_one_version_can_commit(self):
        from concurrent.futures import ThreadPoolExecutor
        r=self.confirm(self.preview());tool=r['tool']['id']
        other=ToolFactory(Path(self.temp.name))
        first=self.preview(toolId=tool,version=1,update=True,keys=['번호'])
        second=other.action('preview',{'toolId':tool,'version':1,'update':True,'inputs':self.inputs,'keys':['번호']})
        def apply(pair):
            f,p,op=pair
            try:return f.action('confirm',{'token':p['token'],'requestId':op,'approved':True})['state']
            except ToolError as error:return error.code
        with ThreadPoolExecutor(2) as pool:results=list(pool.map(apply,[(self.factory,first,'writer-1'),(other,second,'writer-2')]))
        self.assertCountEqual(results,['COMPLETED','STALE'])
        status=self.factory.action('status',{});self.assertEqual(status['tools'][0]['version'],2);self.assertEqual(len(status['runs']),2)

    def test_existing_desktop_engine_routes_without_mutating_legacy_state(self):
        from desktop_engine.service import DesktopEngine,EngineError
        engine=DesktopEngine(Path(self.temp.name)/'desktop')
        before=engine.dispatch('local.state.read',{})
        p=engine.dispatch('factory.preview',{'text':'CSV 합치고 중복을 제거해 줘','inputs':self.inputs})
        engine.dispatch('factory.confirm',{'token':p['token'],'requestId':'native-engine','approved':True})
        self.assertEqual(engine.dispatch('local.state.read',{}),before)
        with self.assertRaises(EngineError):engine.dispatch('factory.shell',{'command':'whoami'})

    def test_saved_result_tampering_is_inconclusive_and_cannot_export(self):
        r=self.confirm(self.preview())
        with self.factory.connection() as c:c.execute('UPDATE runs SET output=? WHERE id=?',(b'tampered',r['id']));c.commit()
        self.assertEqual(self.factory.action('status',{})['runs'][0]['state'],'INCONCLUSIVE')
        with self.assertRaises(ToolError):self.factory.action('output',{'runId':r['id']})


if __name__ == '__main__': unittest.main()
