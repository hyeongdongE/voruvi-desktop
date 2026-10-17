"""Disposable real Company HTTP fixture controlled only by parent stdio tests."""
import json,sys,uuid
from unittest.mock import patch
from tests.test_verification_web import ProductWebFixture
from harness.dispatcher import ReadyTaskDispatcher

fixture=ProductWebFixture(isolated=True)
from tests.dynamic_agent_fixture import install
agent_store=install(fixture.f)
fixture_id='TEST-'+uuid.uuid4().hex
original=fixture.server.RequestHandlerClass
class Handler(original):
    def _send(self,status,payload,**kwargs):
        if self.path=='/api/health' and isinstance(payload,dict):
            payload={**payload,'development_fixture_id':fixture_id}
        return super()._send(status,payload,**kwargs)
fixture.server.RequestHandlerClass=Handler
def emit(value):print(json.dumps(value),flush=True)
try:
    issued=fixture.grant()
    # This private pipe is consumed by the test parent. Never print this message
    # or exchange credential in tool output, app logs or persisted evidence.
    emit({'base_url':'http://127.0.0.1:'+str(fixture.server.server_port),
          'fixture_id':fixture_id,'exchange_code':issued['exchange_code'],'project_id':fixture.f.pid})
    for line in sys.stdin:
        request=json.loads(line)
        if request['action']=='dispatch':
            with patch('harness.dispatcher._invoke_supervisor',side_effect=AssertionError('LIVE forbidden')):
                result=ReadyTaskDispatcher(fixture.f.root).dispatch_once(task_id=request['task_id'])
            emit({'outcome':result.outcome,
                  'evidence_count':fixture.f.conn.execute('SELECT COUNT(*) FROM company_evidence_provenance WHERE task_id=?',(request['task_id'],)).fetchone()[0],
                  'provider_calls':fixture.f.conn.execute('SELECT COUNT(*) FROM execution_budget_calls').fetchone()[0]})
        elif request['action']=='reauth':emit({'exchange_code':fixture.grant()['exchange_code']})
        elif request['action']=='approval-count':emit({'count':fixture.f.company.execute('SELECT COUNT(*) FROM approvals').fetchone()[0]})
        elif request['action']=='register-alternative':
            from registry.integrity import sign
            agent=agent_store.get('repo-analyst');agent.agent_id='zz-local-alternative-reader';agent.name='추가한 로컬 도우미'
            agent.verification.signature=sign(agent,key_file=agent_store.home/'local.key');agent_store.save(agent)
            emit({'registered':agent.agent_id})
        elif request['action']=='stop':break
        else:emit({'error':'UNSUPPORTED'})
finally:fixture.close()
