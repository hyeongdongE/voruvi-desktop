"""Bounded, disposable HTTP diagnostics. Not production telemetry or T4."""
import argparse
from contextlib import contextmanager, ExitStack
from datetime import datetime, timezone
import hmac
import json
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
import unittest
from unittest.mock import patch
import uuid


class AuthTrace:
    def __init__(self):
        self.events=[];self._lock=threading.Lock();self._local=threading.local()
        self._fixtures={};self._requests=0;self.test_id=None

    @staticmethod
    def error_code(value):
        return value if isinstance(value,str) and re.fullmatch(r'[A-Z_]{1,64}',value) else None

    @staticmethod
    def endpoint(path):return path.split('?',1)[0]

    def _fixture(self,store):
        if store is None:return None
        with self._lock:
            return self._fixtures.setdefault(str(store.path),'fixture-'+str(len(self._fixtures)+1))

    def _record(self,event,**fields):
        with self._lock:
            self.events.append({'sequence':len(self.events)+1,'event':event,'test_id':self.test_id,
                'process_id':os.getpid(),'thread_id':threading.get_ident(),
                'time_utc':datetime.now(timezone.utc).isoformat(),'monotonic':time.monotonic(),
                'request_id':getattr(self._local,'request_id',None),**fields})

    @contextmanager
    def capture(self):
        from web_control_plane import operator_auth as auth, server
        authenticate=auth.OperatorAuthStore.authenticate;send=server.MonitorHandler._send
        def observed_auth(store,token):
            state={'fixture_id':self._fixture(store),'token_present':bool(token)}
            try:
                sid=store._credential_session_id(token)
                # Read-only URI cannot create a missing DB or change auth state.
                with sqlite3.connect(store.path.absolute().as_uri()+'?mode=ro',uri=True) as conn:
                    conn.row_factory=sqlite3.Row
                    row=conn.execute('SELECT * FROM operator_sessions WHERE session_id=?',(sid,)).fetchone()
                state['session_exists']=row is not None
                if row:
                    remaining=(auth._parse_time(row['expires_at'])-auth._utcnow()).total_seconds()
                    state.update(revoked=row['revoked_at'] is not None,expired=remaining<=0,
                        ttl_remaining_seconds=round(remaining,3),
                        credential_matches=hmac.compare_digest(row['credential_hash'],auth._hash_secret(token)))
            except Exception as exc:state['precheck']=type(exc).__name__
            try:result=authenticate(store,token)
            except Exception as exc:
                self._record('AUTH_REJECT',stage=type(exc).__name__,**state);raise
            self._record('AUTH_ACCEPT',stage='authenticated',**state)
            return result
        def observed_request(original):
            def handle(handler):
                with self._lock:
                    self._requests+=1;self._local.request_id='request-'+str(self._requests)
                self._record('HTTP_BEGIN',method=handler.command,endpoint=self.endpoint(handler.path),
                    fixture_id=self._fixture(handler.server.auth_store),
                    cookie_present=bool(handler.headers.get('Cookie')),
                    csrf_present=bool(handler.headers.get('X-CSRF-Token')))
                try:return original(handler)
                finally:self._local.request_id=None
            return handle
        def observed_send(handler,status,value,**kwargs):
            self._record('HTTP_RESPONSE',method=handler.command,endpoint=self.endpoint(handler.path),status=status,
                error_code=self.error_code(value.get('error')) if isinstance(value,dict) else None)
            return send(handler,status,value,**kwargs)
        with ExitStack() as stack:
            stack.enter_context(patch.object(auth.OperatorAuthStore,'authenticate',observed_auth))
            stack.enter_context(patch.object(server.MonitorHandler,'_send',observed_send))
            for method in ['do_GET','do_POST']:
                stack.enter_context(patch.object(server.MonitorHandler,method,
                    observed_request(getattr(server.MonitorHandler,method))))
            yield self


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--suite',choices=['runtime','http'],required=True)
    args=parser.parse_args(argv)
    if os.geteuid()==0:parser.error('Use the ordinary WSL development user, not root')
    from development.windows_regression import GROUPS
    names,expected=(GROUPS['user-runtime'] if args.suite=='runtime' else (['tests.test_auth_stability'],8))
    trace=AuthTrace()
    class Result(unittest.TestResult):
        def startTest(self,test):
            trace.test_id=test.id();trace._record('TEST_BEGIN');super().startTest(test)
    result=Result()
    with trace.capture():unittest.defaultTestLoader.loadTestsFromNames(names).run(result)
    os.umask(0o077)
    output=Path(__file__).resolve().parents[1]/'_workspace/auth-stability'/uuid.uuid4().hex
    output.mkdir(parents=True,mode=0o700)
    summary={'suite':args.suite,'run':result.testsRun,'expected':expected,
        'failures':[test.id() for test,_ in result.failures],'errors':[test.id() for test,_ in result.errors],
        'skipped':len(result.skipped),'successful':result.wasSuccessful() and result.testsRun==expected and not result.skipped,
        'historical_cause':'NOT_DETERMINED_BY_RUNNER',
        'full_T4':'NOT_RUN','credential_values_emitted':False,'trace':str(output/'events.json')}
    (output/'events.json').write_text(json.dumps(trace.events,indent=2))
    (output/'summary.json').write_text(json.dumps(summary,indent=2))
    print(json.dumps(summary))
    return 0 if summary['successful'] else 1


if __name__=='__main__':raise SystemExit(main())
