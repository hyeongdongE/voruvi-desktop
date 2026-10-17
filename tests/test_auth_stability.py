"""Real disposable HTTP authentication contracts; no Provider/operational data."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from http.client import HTTPConnection
import json
import threading
import unittest
from unittest.mock import patch

from tests.test_verification_web import ProductWebFixture


class AuthStabilityHTTPTests(unittest.TestCase):
    def setUp(self):
        self.fixture=ProductWebFixture()
        self.addCleanup(self.fixture.close)

    def request(self,method,path,*,cookie=None,csrf=None,body=None,host='127.0.0.1'):
        port=self.fixture.server.server_port
        headers={'Host':f'{host}:{port}','Origin':f'http://{host}:{port}',
                 'Content-Type':'application/json'}
        if cookie:headers['Cookie']=cookie
        if csrf:headers['X-CSRF-Token']=csrf
        conn=HTTPConnection('127.0.0.1',port,timeout=10)
        try:
            conn.request(method,path,json.dumps(body) if body is not None else None,headers)
            response=conn.getresponse()
            return response.status,json.loads(response.read()),response.getheader('Set-Cookie')
        finally:conn.close()

    def login(self,**extra):
        grant=self.fixture.grant(scopes=extra.pop('scopes',['auth.read']),**extra)
        code,body,cookie=self.request('POST','/api/auth/exchange',body={'exchange_code':grant['exchange_code']})
        self.assertEqual(code,200)
        return cookie.split(';',1)[0],body['csrf_token'],body['operator_session']

    def test_immediate_parallel_access_and_relogin_keep_valid_sessions(self):
        first,_,_=self.login()
        def read(_):return self.request('GET','/api/auth/session',cookie=first)[0]
        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(list(pool.map(read,range(8))),[200]*8)
        second,_,_=self.login()
        for cookie in [first,second]:
            self.assertEqual(self.request('GET','/api/verification',cookie=cookie)[0],200)

    def test_one_use_exchange_concurrency_has_one_winner(self):
        grant=self.fixture.grant(scopes=['auth.read'])
        barrier=threading.Barrier(2)
        def exchange(_):
            barrier.wait(timeout=5)
            return self.request('POST','/api/auth/exchange',body={'exchange_code':grant['exchange_code']})[0]
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(exchange,range(2))),[200,401])

    def test_missing_invalid_revoked_and_other_fixture_credentials_are_denied(self):
        self.assertEqual(self.request('GET','/api/auth/session')[0],401)
        self.assertEqual(self.request('GET','/api/auth/session',cookie='aicp_operator=invalid')[0],401)
        cookie,_,session=self.login()
        self.fixture.auth.store.revoke_session(session['session_id'])
        self.assertEqual(self.request('GET','/api/verification',cookie=cookie)[0],401)
        from tests.test_web_operator_auth import AuthFixture
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder:
            other=AuthFixture(Path(folder));other.bootstrap()
            grant=other.issue();token,_=other.store.exchange(grant['exchange_code'])
            self.assertEqual(self.request('GET','/api/auth/session',cookie='aicp_operator='+token)[0],401)

    def test_expiry_is_server_enforced_without_waiting_or_cookie_removal(self):
        cookie,csrf,session=self.login()
        after=datetime.fromisoformat(session['expires_at'])+timedelta(seconds=1)
        with patch('web_control_plane.operator_auth._utcnow',return_value=after):
            self.assertEqual(self.request('GET','/api/auth/session',cookie=cookie)[0],401)
            self.assertEqual(self.request('POST','/api/auth/csrf',cookie=cookie,csrf=csrf)[0],401)

    def test_scope_project_and_company_bindings_remain_distinct(self):
        cookie,_,_=self.login()
        path=f'/api/verification/projects/{self.fixture.f.pid}/knowledge/tasks/1/context'
        self.assertEqual(self.request('GET',path,cookie=cookie)[0],403)
        cookie,_,_=self.login(projects=[self.fixture.f.pid+1000])
        self.assertEqual(self.request('GET',f'/api/verification/projects/{self.fixture.f.pid}',cookie=cookie)[0],403)
        grant=self.fixture.auth.issue(company_session_id='other-development-session',scopes=['auth.read'])
        self.assertEqual(self.request('POST','/api/auth/exchange',body={'exchange_code':grant['exchange_code']})[0],401)

    def test_csrf_rotation_rejects_old_write_but_keeps_shared_session_reads(self):
        cookie,old,_=self.login(scopes=['auth.read','harness.task.create'])
        code,body,_=self.request('POST','/api/auth/csrf',cookie=cookie)
        self.assertEqual(code,200)
        path=f'/api/verification/projects/{self.fixture.f.pid}/drafts'
        for csrf in [None,old]:
            self.assertEqual(self.request('POST',path,cookie=cookie,csrf=csrf,body={})[0],401)
        self.assertEqual(self.request('GET','/api/auth/session',cookie=cookie)[0],200)
        self.assertEqual(self.request('POST',path,cookie=cookie,csrf=body['csrf_token'],body={})[0],400)

    def test_server_restart_reuses_committed_session_store(self):
        cookie,_,_=self.login()
        old=self.fixture.server
        old.shutdown();old.server_close();self.fixture.thread.join(timeout=3)
        from web_control_plane.server import serve
        from web_control_plane.operator_auth import OperatorAuthStore
        store=OperatorAuthStore(self.fixture.auth.path,principals=self.fixture.auth.store.registry,
                                canonical_root=self.fixture.auth.store.company_root)
        self.fixture.server=serve(builder=self.fixture.builder,auth_store=store,
            verification_adapter=self.fixture.adapter,port=0,poll_interval=100)
        self.fixture.thread=threading.Thread(target=self.fixture.server.serve_forever,daemon=True)
        self.fixture.thread.start()
        self.assertEqual(self.request('GET','/api/auth/session',cookie=cookie)[0],200)
        self.assertEqual(self.request('GET','/api/auth/session',cookie=cookie,host='localhost')[0],200)

    def test_post_body_cannot_poison_next_authenticated_request(self):
        cookie,_,_=self.login()
        cases=[('POST',f'/api/verification/projects/{self.fixture.f.pid}/drafts',401),
               ('POST','/api/auth/csrf',200),('PUT','/api/auth/session',405),
               ('PATCH','/api/auth/session',405),('DELETE','/api/auth/session',405)]
        for method,path,status in cases:
            with self.subTest(method=method,path=path):
                conn=HTTPConnection('127.0.0.1',self.fixture.server.server_port,timeout=5)
                try:
                    headers={'Cookie':cookie,'Origin':f'http://127.0.0.1:{self.fixture.server.server_port}',
                             'Content-Type':'application/json'}
                    conn.request(method,path,'{}',headers)
                    first=conn.getresponse();first.read()
                    self.assertEqual(first.status,status)
                    conn.request('GET','/api/auth/session',headers={'Cookie':cookie})
                    second=conn.getresponse();second.read()
                    self.assertEqual(second.status,200)
                    self.assertEqual(first.getheader('Connection'),'close')
                finally:conn.close()
