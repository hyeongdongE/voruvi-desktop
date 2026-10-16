"""Real HTTP, scoped queries, immutable versions and authenticated consent."""
import json
from http.client import HTTPConnection
import tempfile
import threading
import unittest
from pathlib import Path

from company_session.store import SCHEMA as SESSION_SCHEMA
from tests.test_verification_contract import VerificationFixture
from tests.test_web_operator_auth import AuthFixture
from web_control_plane.verification import VerificationAdapter
from web_control_plane.server import serve
from web_control_plane.snapshot import SnapshotBuilder, SnapshotScope


class ProductWebFixture:
    def __init__(self, *, isolated=False):
        self.f=VerificationFixture(with_session=isolated)
        if isolated:
            from tests.test_verification_execution import allow_profile, test_source
            allow_profile(self.f);test_source(self.f)
        self.f.conn.executescript(SESSION_SCHEMA)
        self.temp=tempfile.TemporaryDirectory(prefix='verification-auth-')
        self.auth=AuthFixture(Path(self.temp.name))
        config=json.loads(self.auth.registry_path.read_text())
        config['principals'][0]['allowed_scopes'].append('harness.task.start')
        self.auth.registry_path.write_text(json.dumps(config))
        self.auth.bootstrap()
        self.adapter=VerificationAdapter(self.f.root,company_session_id=self.f.sid,auth_store=self.auth.store)
        self.builder=SnapshotBuilder(self.f.root,SnapshotScope(self.f.sid,self.f.goal,self.f.pid))
        self.server=serve(builder=self.builder,auth_store=self.auth.store,verification_adapter=self.adapter,port=0,poll_interval=100)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()

    def grant(self,projects=None,scopes=None):
        return self.auth.issue(company_session_id=self.f.sid,project_ids=[self.f.pid] if projects is None else projects,
            scopes=scopes or ['auth.read','harness.task.create','harness.task.start'],task_ids=[])

    def close(self):
        self.server.shutdown();self.server.server_close();self.thread.join();self.f.close();self.temp.cleanup()


class VerificationWebTests(unittest.TestCase):
    def setUp(self):
        self.fixture=ProductWebFixture();self.addCleanup(self.fixture.close)
        self.pid=self.fixture.f.pid
        self.cookie=None;self.csrf=None

    def request(self,method,path,body=None):
        conn=HTTPConnection('127.0.0.1',self.fixture.server.server_port,timeout=5)
        headers={'Origin':f'http://127.0.0.1:{self.fixture.server.server_port}','Content-Type':'application/json'}
        if self.cookie:headers['Cookie']=self.cookie
        if self.csrf:headers['X-CSRF-Token']=self.csrf
        conn.request(method,path,json.dumps(body) if body is not None else None,headers)
        response=conn.getresponse();data=json.loads(response.read());cookie=response.getheader('Set-Cookie');code=response.status;conn.close()
        return code,data,cookie

    def login(self,**grant):
        issued=self.fixture.grant(**grant)
        code,body,cookie=self.request('POST','/api/auth/exchange',{'exchange_code':issued['exchange_code']})
        self.assertEqual(code,200);self.cookie=cookie.split(';')[0];self.csrf=body['csrf_token']

    def context(self):
        code,body,_=self.request('GET',f'/api/verification/projects/{self.pid}')
        self.assertEqual(code,200,body);return body

    def draft(self,parent=None,key='draft_1234567890123456'):
        context=self.context()
        body={'idempotency_key':key,'expected_revision':context['expected_revision'],'instruction':'Verify the existing app',
              'criteria':['VALUE equals 1'],'target_commit':context['target_commit'],'parent_task_id':parent}
        return self.request('POST',f'/api/verification/projects/{self.pid}/drafts',body)

    def approval(self,tid,item,**extra):
        body={'idempotency_key':'approve_1234567890123456','expected_revision':item['contract_hash'],'max_micros':60,'project_limit_micros':100,**extra}
        return self.request('POST',f'/api/verification/projects/{self.pid}/tasks/{tid}/approve',body)

    def test_unauthenticated_and_unscoped_global_reads_denied(self):
        self.assertEqual(self.request('GET','/api/verification')[0],401)
        for path in ('/api/snapshot','/api/tasks/1','/api/organization','/api/office','/api/events'):
            self.assertEqual(self.request('GET',path)[0],403,path)

    def test_other_project_not_visible_in_project_sql_or_task_detail(self):
        self.login(projects=[self.pid+100])
        self.assertEqual(self.request('GET','/api/verification')[1],{'projects':[]})
        self.assertEqual(self.request('GET',f'/api/verification/projects/{self.pid}')[0],403)
        self.assertEqual(self.request('GET',f'/api/verification/projects/{self.pid}/tasks/1')[0],403)

    def test_connection_catalog_is_scoped_read_only_and_not_platform_api_funding(self):
        self.login()
        before=self.fixture.f.conn.total_changes
        first=self.context();second=self.context();catalog=first['provider_connections']
        self.assertEqual(first['expected_revision'],second['expected_revision'])
        self.assertEqual(self.fixture.f.conn.total_changes,before)
        self.assertFalse(catalog['platform_funded_api_default']);self.assertIsNone(catalog['default_ai_connection_id'])
        self.assertEqual(catalog['management_fee']['monthly_amount'],19900)
        self.assertEqual(catalog['management_fee']['status'],'PRICE_HYPOTHESIS')
        self.assertFalse(catalog['management_fee']['unlimited_model_usage_included'])
        self.assertEqual(len(catalog['options']),4)
        self.assertTrue(all(not o['connect_available'] and not o['connected'] for o in catalog['options']))
        self.assertEqual(catalog['current_test_path']['execution_cost_type'],'DETERMINISTIC')
        self.assertEqual(catalog['current_test_path']['provider_invocations'],0)
        self.assertEqual(self.fixture.f.conn.execute('SELECT COUNT(*) FROM execution_claims').fetchone()[0],0)
        self.assertEqual(self.request('GET',f'/api/verification/projects/{self.pid+1}')[0],403)

    def test_client_subscription_or_payer_label_cannot_authorize_a_connection(self):
        self.login();context=self.context()
        body={'idempotency_key':'connection_label_123456789','expected_revision':context['expected_revision'],
              'instruction':'Verify','criteria':['Value equals 1'],'target_commit':context['target_commit'],
              'parent_task_id':None,'execution_cost_type':'CUSTOMER_SUBSCRIPTION','payer':'CUSTOMER'}
        self.assertEqual(self.request('POST',f'/api/verification/projects/{self.pid}/drafts',body)[0],400)
        self.assertEqual(self.request('POST',f'/api/verification/projects/{self.pid}/connections',body)[0],404)
        self.assertEqual(self.fixture.f.conn.execute('SELECT COUNT(*) FROM tasks').fetchone()[0],0)

    def test_create_approve_reload_and_successor_version(self):
        self.login();code,draft,_=self.draft();self.assertEqual(code,201,draft)
        tid=draft['task_id'];code,approved,_=self.approval(tid,draft['contract']);self.assertEqual(code,200,approved)
        detail=self.request('GET',f'/api/verification/projects/{self.pid}/tasks/{tid}')[1]
        self.assertEqual(detail['verification']['status'],'NOT_VERIFIED')
        self.assertEqual(detail['task']['acceptance_criteria'],['VALUE equals 1'])
        successor=self.draft(parent=tid,key='successor_1234567890123')[1]
        self.assertEqual(successor['contract']['version'],2)
        old=self.request('GET',f'/api/verification/projects/{self.pid}/tasks/{tid}')[1]
        self.assertEqual(old['verification']['status'],'STALE')

    def test_same_approval_retry_is_idempotent(self):
        self.login();draft=self.draft()[1]
        first=self.approval(draft['task_id'],draft['contract'])
        second=self.approval(draft['task_id'],draft['contract'])
        self.assertEqual(first[:2],second[:2]);self.assertEqual(first[0],200)
        self.assertEqual(self.fixture.f.company.execute('SELECT COUNT(*) FROM approvals').fetchone()[0],1)

    def test_source_changed_after_draft_denies_approval(self):
        self.login();draft=self.draft()[1]
        self.fixture.f.customer.write('app.py','VALUE=2\n')
        self.assertEqual(self.approval(draft['task_id'],draft['contract'])[0],409)
        detail=self.request('GET',f'/api/verification/projects/{self.pid}/tasks/{draft["task_id"]}')[1]
        self.assertEqual(detail['verification']['status'],'STALE')

    def test_wrong_contract_hash_denied(self):
        self.login();draft=self.draft()[1]
        self.assertEqual(self.approval(draft['task_id'],draft['contract'],expected_revision='f'*64)[0],409)

    def test_same_receipt_cannot_be_replayed_at_a_different_task_url(self):
        self.login();first=self.draft()[1];second=self.draft(key='second_1234567890123456')[1]
        self.assertEqual(self.approval(first['task_id'],first['contract'])[0],200)
        self.assertEqual(self.approval(second['task_id'],first['contract'])[0],409)

    def test_create_scope_cannot_approve(self):
        self.login(scopes=['auth.read','harness.task.create']);draft=self.draft()[1]
        self.assertEqual(self.approval(draft['task_id'],draft['contract'])[0],403)

    def test_csrf_and_caller_identity_fail_closed(self):
        self.login();draft=self.draft()[1];self.csrf='incorrect'
        self.assertEqual(self.approval(draft['task_id'],draft['contract'])[0],401)
        self.login()
        self.assertEqual(self.approval(draft['task_id'],draft['contract'],actor='founder')[0],400)

    def test_unknown_provider_price_blocks_without_claim_or_cost(self):
        self.login();draft=self.draft()[1];self.approval(draft['task_id'],draft['contract'])
        body={'idempotency_key':'request_1234567890123456','expected_revision':draft['contract']['contract_hash']}
        code,result,_=self.request('POST',f'/api/verification/projects/{self.pid}/tasks/{draft["task_id"]}/request',body)
        self.assertEqual(code,409);self.assertIn('NOT_AVAILABLE',result['detail'])
        self.assertEqual(self.fixture.f.conn.execute('SELECT COUNT(*) FROM execution_claims').fetchone()[0],0)

    def test_arbitrary_source_root_field_is_not_accepted(self):
        self.login();context=self.context()
        body={'idempotency_key':'arbitrary_123456789012345','expected_revision':context['expected_revision'],
              'instruction':'Verify','criteria':['Value equals 1'],'target_commit':context['target_commit'],
              'parent_task_id':None,'source_root':'/etc'}
        self.assertEqual(self.request('POST',f'/api/verification/projects/{self.pid}/drafts',body)[0],400)

    def test_criteria_edit_does_not_reuse_old_runs_or_approval(self):
        self.login();first=self.draft()[1];self.approval(first['task_id'],first['contract'])
        successor=self.draft(parent=first['task_id'],key='edit_123456789012345678')[1]
        detail=self.request('GET',f'/api/verification/projects/{self.pid}/tasks/{successor["task_id"]}')[1]
        self.assertEqual(detail['verification']['status'],'NOT_APPROVED')
        self.assertEqual(detail['runs'],[])
        self.assertEqual(detail['verification']['previous_requests'][0]['id'],first['task_id'])

    def test_current_failure_is_not_hidden_as_unverified_or_success(self):
        from harness import tasks
        self.login();draft=self.draft()[1];self.approval(draft['task_id'],draft['contract'])
        tasks.record_run(self.fixture.f.conn,draft['task_id'],'test','fail',self.fixture.f.customer.root,summary='Test-owned negative check')
        detail=self.request('GET',f'/api/verification/projects/{self.pid}/tasks/{draft["task_id"]}')[1]
        self.assertEqual(detail['verification']['status'],'FAILED')

    def test_core_gate_alone_cannot_claim_full_completion(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        self.login();draft=self.draft()[1];self.approval(draft['task_id'],draft['contract'])
        with patch('web_control_plane.verification.gate.evaluate',return_value=SimpleNamespace(ok=True,evidence={},reasons=[])), patch('web_control_plane.verification.validate.evaluate',return_value=SimpleNamespace(ok=False,checks=[])):
            detail=self.request('GET',f'/api/verification/projects/{self.pid}/tasks/{draft["task_id"]}')[1]
        self.assertEqual(detail['verification']['status'],'NOT_VERIFIED')
