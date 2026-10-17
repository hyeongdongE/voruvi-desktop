"""Real existing Gateway/native composition tests, no Company/Provider authority."""
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest


class DesktopEngineTests(unittest.TestCase):
    def setUp(self):
        from desktop_engine.service import DesktopEngine, EngineError
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.error=EngineError
        self.engine=DesktopEngine(self.root/'profile')
        self.source=self.root/'TEST-reference.md'
        self.content='# TEST reference\nExact source hashes must stay attached to every result.\nRaw references never authorize execution.\n'
        self.source.write_bytes(self.content.encode('utf-8'))

    def invoke(self,method,params=None):return self.engine.dispatch(method,params or {})

    def test_existing_gateway_records_raw_source_candidate_and_exact_hash_without_promotion(self):
        before=self.engine.gateway.status()['canonical']
        result=self.invoke('knowledge.import',{'path':str(self.source),'consent':True})
        item=result['sources'][0]
        self.assertEqual(item['content_hash'],hashlib.sha256(self.source.read_bytes()).hexdigest())
        self.assertEqual(item['status'],'RAW');self.assertEqual(item['verification'],'NOT_RUN')
        self.assertTrue(item['candidates'])
        self.assertEqual(self.engine.gateway.status()['canonical'],before)
        read=self.invoke('knowledge.read',{'source_id':item['source_id']})
        self.assertEqual(read['content'],self.content);self.assertEqual(read['integrity'],'CURRENT')
        reopened=type(self.engine)(self.root/'profile')
        self.assertEqual(reopened.dispatch('knowledge.list',{})['sources'][0]['source_id'],item['source_id'])
        with self.engine.gateway.ledger.connect(read_only=True) as conn:
            self.assertIsNone(conn.execute("SELECT name FROM sqlite_master WHERE name='company_evidence_provenance'").fetchone())

    def test_consent_secret_and_duplicate_fail_without_fake_success(self):
        with self.assertRaises(self.error):self.invoke('knowledge.import',{'path':str(self.source),'consent':False})
        self.source.write_text('TEST synthetic key '+ 'sk-proj-'+'Z'*32)
        with self.assertRaises(self.error) as raised:self.invoke('knowledge.import',{'path':str(self.source),'consent':True})
        self.assertEqual(raised.exception.code,'SECRET_DETECTED')
        self.assertNotIn('Z'*32,str(raised.exception))
        self.assertEqual(self.invoke('knowledge.list')['sources'],[])
        self.source.write_bytes(self.content.encode('utf-8'))
        self.invoke('knowledge.import',{'path':str(self.source),'consent':True})
        with self.assertRaises(self.error) as raised:self.invoke('knowledge.import',{'path':str(self.source),'consent':True})
        self.assertEqual(raised.exception.code,'DUPLICATE_SOURCE')
        self.assertEqual(len(self.invoke('knowledge.list')['sources']),1)

    def test_scope_tamper_and_unknown_operations_fail_closed(self):
        source=self.invoke('knowledge.import',{'path':str(self.source),'consent':True})['sources'][0]
        other=type(self.engine)(self.root/'other-profile')
        with self.assertRaises(self.error):other.dispatch('knowledge.read',{'source_id':source['source_id']})
        with self.engine.gateway.ledger.connect(read_only=True) as conn:
            row=self.engine.gateway.ledger.source(conn,source['content_hash'])
        path=self.engine.gateway.vault.resolve(row['path']);path.chmod(0o600);path.write_text('TEST changed bytes')
        with self.assertRaises(self.error) as raised:self.invoke('knowledge.read',{'source_id':source['source_id']})
        self.assertEqual(raised.exception.code,'STALE')
        for method in ['knowledge.promote','company.approve','shell.execute']:
            with self.subTest(method=method),self.assertRaises(self.error):self.invoke(method)

    def test_draft_restores_exact_text_and_preview_is_not_execution_authority(self):
        draft={'instruction':'  TEST preserve exact request\n','criteria':['Exact original fields'],
               'goal':'quality','priority':'normal','outputs':['report'],'reference_ids':[]}
        self.invoke('draft.save',draft)
        restored=type(self.engine)(self.root/'profile').dispatch('draft.load',{})
        self.assertEqual(restored['instruction'],draft['instruction'])
        preview=self.invoke('plan.preview',{'instruction':draft['instruction'],'criteria':draft['criteria']})
        self.assertEqual(preview['execution_status'],'BLOCKED')
        self.assertEqual(preview['cost'],'UNKNOWN');self.assertEqual(preview['duration'],'UNKNOWN')
        status=self.invoke('app.status')
        self.assertFalse(status['capabilities']['execution']);self.assertFalse(status['capabilities']['billing'])
        self.assertEqual(status['account']['status'],'LOCAL_OS_PROFILE')

    def test_unselected_unsafe_files_and_bad_payloads_are_not_processed(self):
        bad=self.root/'auth.json';bad.write_text('{}')
        with self.assertRaises(self.error):self.invoke('knowledge.import',{'path':str(bad),'consent':True})
        with self.assertRaises(self.error):self.invoke('draft.save',{'instruction':42})
        with self.assertRaises(self.error):self.invoke('knowledge.read',{'source_id':'missing','path':str(self.source)})

    def test_rpc_is_bounded_allowlisted_and_does_not_emit_private_paths(self):
        run=subprocess.run([sys.executable,'-B','-m','desktop_engine','--state-dir',str(self.root/'rpc')],
            input=json.dumps({'id':1,'method':'app.status','params':{}})+'\n'+
                  json.dumps({'id':2,'method':'shell.execute','params':{'command':'forbidden'}})+'\n',
            capture_output=True,text=True,encoding='utf-8',timeout=20)
        self.assertEqual(run.returncode,0,run.stderr or run.stdout)
        lines=[json.loads(line) for line in run.stdout.splitlines()]
        self.assertTrue(lines[0]['ready']);self.assertTrue(lines[1]['ok']);self.assertFalse(lines[2]['ok'])
        self.assertNotIn(str(self.root),run.stdout)

    def test_filename_secrets_rejected_before_any_staging_write(self):
        bad=self.root/('sk-proj-'+'Q'*32+'.txt');bad.write_text(self.content)
        with self.assertRaises(self.error) as raised:self.invoke('knowledge.import',{'path':str(bad),'consent':True})
        self.assertEqual(raised.exception.code,'SECRET_DETECTED')
        self.assertEqual(self.invoke('knowledge.list')['sources'],[])
        self.assertEqual(list(self.engine.root.glob('import-*')),[])

    def test_incomplete_profile_is_never_reinitialized(self):
        for kind in ['db-only','vault-only','missing-identity','corrupt-identity']:
            path=self.root/kind;path.mkdir()
            if kind=='db-only':(path/'knowledge.sqlite3').touch()
            elif kind=='vault-only':
                (path/'knowledge-vault').mkdir();(path/'knowledge-vault'/'marker').write_text('TEST untouched')
            else:
                type(self.engine)(path)
                if kind=='missing-identity':(path/'identity.json').unlink()
                else:(path/'identity.json').write_text('{broken')
            with self.subTest(kind=kind):
                with self.assertRaises(self.error) as raised:type(self.engine)(path)
                self.assertEqual(raised.exception.code,'PROFILE_INCOMPLETE')
            if kind=='vault-only':self.assertEqual((path/'knowledge-vault'/'marker').read_text(),'TEST untouched')

    def test_hardlinks_and_replaced_profile_files_are_rejected(self):
        import os
        hard=self.root/'TEST-hard.md';os.link(self.source,hard)
        with self.assertRaises(self.error):self.invoke('knowledge.import',{'path':str(hard),'consent':True})
        hard.unlink()
        self.invoke('draft.save',{'instruction':'TEST draft'})
        (self.engine.root/'draft.json').unlink()
        os.link(self.source,self.engine.root/'draft.json')
        with self.assertRaises(self.error):self.invoke('draft.load')

    @unittest.skipIf(sys.platform=='win32','POSIX symlink boundary; Windows reparse tested by native integration')
    def test_profile_and_raw_symlink_rejected(self):
        link=self.root/'profile-link';link.symlink_to(self.engine.root,target_is_directory=True)
        with self.assertRaises(self.error):type(self.engine)(link)
        item=self.invoke('knowledge.import',{'path':str(self.source),'consent':True})['sources'][0]
        with self.engine.gateway.ledger.connect(read_only=True) as conn:row=self.engine.gateway.ledger.source(conn,item['content_hash'])
        raw=self.engine.gateway.vault.resolve(row['path']);raw.unlink();raw.symlink_to(self.source)
        with self.assertRaises(self.error):self.invoke('knowledge.read',{'source_id':item['source_id']})

    def test_live_profile_swap_cannot_rebind_cached_workspace_identity(self):
        other=self.root/'swap-other';type(self.engine)(other)
        original=self.root/'profile-original'
        self.engine.root.rename(original);other.rename(self.engine.root)
        with self.assertRaises(self.error) as raised:self.invoke('app.status')
        self.assertEqual(raised.exception.code,'STALE')

    def test_accepted_multibyte_draft_roundtrips_and_bad_persisted_types_fail(self):
        draft={'instruction':'한'*20000,'criteria':'확인'*10000,'outputs':['산출'*200]*50,'reference_ids':[]}
        self.invoke('draft.save',draft)
        self.assertEqual(self.invoke('draft.load')['instruction'],draft['instruction'])
        self.assertEqual(type(self.engine)(self.engine.root).dispatch('draft.load',{})['criteria'],draft['criteria'])
        (self.engine.root/'draft.json').write_text(json.dumps({'instruction':42}))
        with self.assertRaises(self.error):self.invoke('draft.load')

    def test_selected_hash_change_is_rejected_before_ingest(self):
        expected=hashlib.sha256(self.source.read_bytes()).hexdigest()
        self.source.write_text(self.content.replace('Exact','Wrong'))
        with self.assertRaises(self.error) as raised:
            self.invoke('knowledge.import',{'path':str(self.source),'consent':True,'expected_hash':expected})
        self.assertEqual(raised.exception.code,'STALE')
        self.assertEqual(self.invoke('knowledge.list')['sources'],[])

    def test_maximum_accepted_source_survives_json_framed_read(self):
        content='\n'*(4*1024*1024);self.source.write_bytes(content.encode('utf-8'))
        item=self.invoke('knowledge.import',{'path':str(self.source),'consent':True})['sources'][0]
        request={'id':1,'method':'knowledge.read','params':{'source_id':item['source_id']}}
        run=subprocess.run([sys.executable,'-B','-m','desktop_engine','--state-dir',str(self.engine.root)],
            input=json.dumps(request)+'\n',capture_output=True,text=True,encoding='utf-8',timeout=30)
        self.assertEqual(run.returncode,0,run.stderr)
        response=json.loads(run.stdout.splitlines()[1]);self.assertTrue(response['ok'])
        self.assertEqual(response['data']['content'],content)


class PortableWorkRequestImportTests(unittest.TestCase):
    def test_pure_request_contract_does_not_load_posix_execution(self):
        code="""
import importlib.abc,sys
class Unsupported(importlib.abc.MetaPathFinder):
 def find_spec(self,fullname,*args):
  if fullname=='fcntl':raise ModuleNotFoundError('Native Windows has no fcntl')
sys.meta_path.insert(0,Unsupported())
from web_control_plane.work_request import structure_request
assert structure_request('TEST preserve fields')[0]
assert 'harness.promotion' not in sys.modules
"""
        run=subprocess.run([sys.executable,'-B','-c',code],capture_output=True,text=True,encoding='utf-8')
        self.assertEqual(run.returncode,0,run.stderr)
