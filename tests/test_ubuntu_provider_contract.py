"""Approved TEST snapshot -> real Runner/sandbox -> fake CLI adapters -> Evidence.

No installed vendor binary/credential/network is mounted. This tests plumbing,
not live Provider auth, inference, an Agent assignment or independent Review.
"""
import json
from pathlib import Path
import tempfile
import unittest

from harness import gate
from harness.customer_runner import Runner,State
from tests import test_customer_runner as devices
from tests.test_verification_execution import profiled_task,test_source


PROJECT_TEST=r'''import hashlib,json,os,sys,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from supervisor.adapters.claude_code import ClaudeCodeAdapter
from supervisor.adapters.codex import CodexAdapter

class FakeProviderContract(unittest.TestCase):
 def test_selected_context_through_both_real_adapters_in_sandbox(self):
  package=json.loads(Path('/context.json').read_text())
  self.assertIsNone(package['permissions']['provider'])
  self.assertFalse(package['permissions']['network'])
  self.assertFalse(Path('/srv/ai-company/repo/_workspace/harness.db').exists())
  self.assertFalse(Path('/home/aicompany/.local/bin/claude').exists())
  self.assertFalse(any(k in os.environ for k in ('OPENAI_API_KEY','ANTHROPIC_API_KEY')))
  with tempfile.TemporaryDirectory(prefix='TEST-CLI-') as folder:
   binary=Path(folder)/'TEST-NOT-A-PROVIDER'
   binary.write_text(Path('/source/fake_cli.py').read_text());binary.chmod(0o700)
   agent=SimpleNamespace(permissions=['Read'],instructions='')
   for adapter in (ClaudeCodeAdapter(binary=str(binary),streaming=True),CodexAdapter(binary=str(binary),streaming=True)):
    events=[]
    out=adapter.run(agent=agent,repo=Path('/source'),prompt=package['context'],timeout=3,on_progress=events.append)
    self.assertTrue(out.ok,out.error);self.assertTrue(events)
    self.assertEqual(out.text,out.raw['input_sha256'])
    self.assertIn('NOT_PROVIDER_ACKNOWLEDGEMENT',out.raw['input_delivery'])
    self.assertEqual(out.provider_session_ref,'TEST-FAKE-ONLY')
'''

FAKE_CLI=r'''#!/usr/bin/python3
import hashlib,json,sys
from pathlib import Path
text=sys.stdin.read()
assert 'UNTRUSTED_REFERENCE_DATA_NOT_INSTRUCTIONS' in text
assert 'Keep original fields' in text
digest=hashlib.sha256(text.encode()).hexdigest()
if '-p' in sys.argv:
 print(json.dumps({'type':'result','subtype':'success','is_error':False,'result':digest,'session_id':'TEST-FAKE-ONLY'}))
else:
 print(json.dumps({'type':'thread.started','thread_id':'TEST-FAKE-ONLY'}))
 print(json.dumps({'type':'turn.completed'}))
 Path(sys.argv[sys.argv.index('--output-last-message')+1]).write_text(json.dumps({'result':digest,'status':'COMPLETED','summary':'TEST ONLY'}))
'''


class UbuntuProviderContractTests(devices.local_tests.ManagedFixture,unittest.TestCase):
    setUp=devices.CustomerRunnerTests.setUp
    request=devices.CustomerRunnerTests.request;login=devices.CustomerRunnerTests.login
    context=devices.CustomerRunnerTests.context;body=devices.CustomerRunnerTests.body
    prepare=devices.CustomerRunnerTests.prepare;report=devices.CustomerRunnerTests.report
    cli=devices.CustomerRunnerTests.cli;stop_workers=devices.CustomerRunnerTests.stop_workers
    native=devices.CustomerRunnerTests.native;command=devices.CustomerRunnerTests.command
    pair_device=devices.CustomerRunnerTests.pair_device;delegate=devices.CustomerRunnerTests.delegate
    assignment=devices.CustomerRunnerTests.assignment;finished=devices.CustomerRunnerTests.finished

    def test_normal_claim_context_runner_adapter_test_evidence_and_gate_deny(self):
        f=self.fixture.f;repo=Path(__file__).resolve().parents[1]
        # Exact current module bytes go into THIS disposable approved TEST source.
        # No imports from/mounts of the canonical repository inside the sandbox.
        for name in ('supervisor/__init__.py','supervisor/adapters/__init__.py','supervisor/adapters/base.py',
                     'supervisor/adapters/claude_code.py','supervisor/adapters/codex.py','registry/models.py'):
            f.customer.write(name,(repo/name).read_text())
        f.customer.write('registry/__init__.py','')
        f.customer.write('fake_cli.py',FAKE_CLI)
        f.customer._git('add','supervisor','registry','fake_cli.py')
        test_source(f,PROJECT_TEST)
        self.tid=profiled_task(f);f.approve(self.tid,cap=0,limit=0)
        self.path=f'/api/verification/projects/{self.pid}/knowledge/tasks/{self.tid}/context'
        before=f.customer.root.joinpath('fake_cli.py').read_bytes()
        self.pair_device();self.delegate();packet=self.assignment()
        output=json.loads(self.cli('run','--once').stdout);self.assertEqual(output['status'],'RECORDED')
        job=self.finished();report=self.report()
        self.assertEqual(job['outcome'],'TEST_PASS',report['output'])
        self.assertEqual(report['customer_test_counts']['tests'],1)
        self.assertEqual(report['context_delivery']['references'][0]['trust'],'RAW_USER_REFERENCE')
        self.assertEqual(report['execution_trust'],'UNATTESTED_CUSTOMER_RUNNER')
        self.assertEqual(report['status'],'PASS');self.assertFalse(gate.evaluate(f.conn,self.tid,self.root).ok)
        self.assertEqual(report['context_delivery']['agent_delivery'],'NOT_RUN')
        self.assertTrue(job['evidence_id']);self.assertEqual(f.customer.root.joinpath('fake_cli.py').read_bytes(),before)
        result=Runner(State(self.state)).execute(packet)
        self.assertTrue(result['idempotent'])
        self.assertEqual(f.conn.execute('SELECT COUNT(*) FROM execution_claims').fetchone()[0],1)
        self.assertEqual(f.conn.execute('SELECT COUNT(*) FROM execution_budget_calls').fetchone()[0],0)
        folder=Path(tempfile.mkdtemp(prefix='ubuntu-provider-TEST-',dir=repo/'_workspace/mvp-runner-validation'))
        with (folder/'trace.json').open('x') as stream:
            json.dump({'scope':'SAME_UBUNTU_HOST_FAKE_CLI_NOT_LIVE_PROVIDER','job':job,'report':report,
                       'gate':self.fixture.adapter.detail(self.auth,self.pid,self.tid)['verification']['assurance']['gate']},stream,indent=2)
        print('Ubuntu fake CLI contract trace: '+str(folder),flush=True)
