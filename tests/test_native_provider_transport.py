"""Real LOCAL fake CLI processes, not vendor/authentication/LIVE AI proof."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from supervisor.adapters.base import bounded_native_process, diagnose_customer_local
from supervisor.adapters.claude_code import ClaudeCodeAdapter
from supervisor.adapters.codex import CodexAdapter


class NativeProcessTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='ai-native-TEST-')
        self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)

    def binary(self,code):
        path=self.root/'fake-cli'
        path.write_text('#!'+sys.executable+'\n'+code);path.chmod(0o700)
        return path

    def run_native(self,code,**kwargs):
        binary=self.binary(code)
        return bounded_native_process([str(binary)],cwd=self.root,env=os.environ.copy(),**kwargs)

    def test_large_bidirectional_pipes_no_deadlock_and_no_argv_prompt(self):
        done,status=self.run_native("import sys\nsys.stdout.write('o'*100000);sys.stdout.flush()\n"
            "data=sys.stdin.buffer.read();print(len(data))\n",input_bytes=b'i'*200000,timeout=3)
        self.assertEqual(status,'COMPLETED');self.assertEqual(done.returncode,0)
        self.assertTrue(done.stdout.endswith('200000\n'));self.assertNotIn('iiii',str(done.args))

    def test_output_bound_terminates_noisy_program(self):
        done,status=self.run_native("import os\nwhile True:os.write(1,b'x'*4096)\n",timeout=2,output_limit=6000)
        self.assertEqual(status,'OUTPUT_LIMIT');self.assertEqual(len(done.stdout.encode()),6000)

    def test_timeout_even_if_child_closes_output(self):
        _,status=self.run_native("import os,time\nos.close(1);os.close(2);time.sleep(10)\n",timeout=.15)
        self.assertEqual(status,'TIMEOUT')

    def test_cancel_and_revoke_before_spawn_do_not_start_cli(self):
        with patch('supervisor.adapters.base.subprocess.Popen',side_effect=AssertionError('no process')):
            _,status=bounded_native_process(['unapproved'],cwd=self.root,env={},cancelled=lambda:True)
            self.assertEqual(status,'CANCELLED')
            def denied():raise ValueError('revoked')
            _,status=bounded_native_process(['unapproved'],cwd=self.root,env={},validate=denied)
            self.assertEqual(status,'BLOCKED')

    def test_revoke_during_execution_stops_process(self):
        started=time.monotonic()
        def validate():
            if time.monotonic()-started>.15:raise ValueError('revoked')
        _,status=self.run_native('import time\ntime.sleep(10)\n',timeout=2,validate=validate)
        self.assertEqual(status,'BLOCKED')

    def test_callback_failure_stops_native_process(self):
        def failed(_):raise RuntimeError('consumer gone')
        _,status=self.run_native("import time\nprint('event',flush=True);time.sleep(10)\n",timeout=2,on_line=failed)
        self.assertEqual(status,'BLOCKED')

    def test_cancel_stops_same_group_child_not_claimed_as_os_isolation(self):
        observed=[]
        code="""import subprocess,sys,time,signal
child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(10)'])
def finish(*_):
    child.wait(timeout=1);sys.exit(0)
signal.signal(signal.SIGTERM,finish)
print(child.pid,flush=True)
time.sleep(10)
"""
        _,status=self.run_native(code,timeout=2,on_line=observed.append,cancelled=lambda:bool(observed))
        self.assertEqual(status,'CANCELLED');self.assertEqual(len(observed),1)
        with self.assertRaises(ProcessLookupError):os.kill(int(observed[0]),0)

    def test_invalid_resource_settings_fail_before_execution(self):
        for args in ({'input_bytes':b'x'*1048577},{'timeout':float('nan')},{'output_limit':0}):
            with self.assertRaises(ValueError):self.run_native('raise AssertionError()',**args)

    def test_closed_stdin_is_not_successful_complete_input_delivery(self):
        done,status=self.run_native("print('success without reading stdin')\n",input_bytes=b'x'*200000,timeout=2)
        self.assertEqual(status,'BLOCKED');self.assertLess(done.native_input_bytes_written,200000)


class NativeDiagnosticTests(unittest.TestCase):
    setUp=NativeProcessTests.setUp
    binary=NativeProcessTests.binary

    def diagnostic(self,code,provider='claude',**kwargs):
        binary=self.binary(code)
        return diagnose_customer_local(provider,binary=binary,
            expected_sha256=hashlib.sha256(binary.read_bytes()).hexdigest(),consent_local_probe=True,**kwargs)

    def test_explicit_consent_and_exact_hash_required_before_start(self):
        binary=self.binary('raise AssertionError("must not run")')
        for consent,hashed in ((False,'a'*64),(True,'a'*64),(True,'')):
            with self.assertRaises(ValueError),patch('supervisor.adapters.base.subprocess.Popen',side_effect=AssertionError()):
                diagnose_customer_local('claude',binary=binary,expected_sha256=hashed,consent_local_probe=consent)

    def test_claude_auth_status_is_redacted_local_observation_not_permission(self):
        result=self.diagnostic("""import sys,json
assert sys.argv[1:] in (['--version'],['auth','status'])
if sys.argv[1:] == ['--version']:print('2.1.268 (Claude Code)')
else:print(json.dumps({'loggedIn':True,'authMethod':'claude.ai','email':'private@example.test',
'configDirectory':'/private/customer/home','access_token':'DO_NOT_RETURN'}))
""")
        self.assertEqual(result['binary']['version'],'2.1.268')
        self.assertEqual(result['diagnostic']['authentication'],'AUTHENTICATED_REPORTED')
        self.assertEqual(result['diagnostic']['auth_method'],'claude.ai')
        self.assertFalse(result['launch_allowed']);self.assertEqual(result['status'],'BLOCKED')
        for secret in ('private@example','/private/customer','DO_NOT_RETURN','access_token'):
            self.assertNotIn(secret,json.dumps(result))

    def test_expired_claude_auth_requires_customer_native_reauthentication(self):
        result=self.diagnostic("""import sys
if sys.argv[1:] == ['--version']:print('2.1.268 (Claude Code)')
else:print('{"loggedIn":false,"authMethod":"none"}');sys.exit(1)
""")
        self.assertEqual(result['diagnostic']['authentication'],'REAUTHENTICATION_REQUIRED')
        self.assertFalse(result['automatic_api_fallback'])

    def test_api_auth_is_not_mislabelled_subscription_or_free(self):
        result=self.diagnostic("""import sys
if sys.argv[1:] == ['--version']:print('2.1.268 (Claude Code)')
else:print('{"loggedIn":true,"authMethod":"api_key"}')
""")
        self.assertEqual(result['diagnostic']['auth_method'],'api_key')
        self.assertEqual(result['diagnostic']['billing'],'UNKNOWN')
        self.assertEqual(result['diagnostic']['model_invocations_requested'],0)

    def test_codex_official_cli_status_does_not_grant_commercial_entitlement(self):
        result=self.diagnostic("""import sys
assert sys.argv[1:] in (['--version'],['login','status'])
print('codex-cli 0.113.0' if sys.argv[1:] == ['--version'] else 'Logged in using ChatGPT')
""",provider='codex')
        self.assertEqual(result['diagnostic']['auth_method'],'chatgpt')
        self.assertEqual(result['diagnostic']['commercial_entitlement'],'NOT_VERIFIED')
        self.assertFalse(result['launch_allowed'])

    def test_unknown_version_does_not_probe_auth_or_return_raw_output(self):
        result=self.diagnostic("import sys\nassert sys.argv[1:]==['--version']\nprint('secret-invalid-version')\n")
        self.assertEqual(result['binary']['version'],'UNKNOWN')
        self.assertNotIn('auth_probe',result['diagnostic']);self.assertNotIn('secret-invalid',json.dumps(result))

    def test_malformed_auth_data_does_not_become_authenticated(self):
        for payload in ('[]','{"authMethod":[]}','{"authMethod":"none","loggedIn":true}'):
            result=self.diagnostic("import sys\nprint('2.1.268 (Claude Code)' if sys.argv[1:]==['--version'] else "+repr(payload)+")\n")
            self.assertEqual(result['diagnostic']['authentication'],'UNKNOWN')

    def test_binary_change_discards_observation(self):
        with self.assertRaises(ValueError):self.diagnostic("""from pathlib import Path
import sys
path=Path(sys.argv[0]);path.write_text(path.read_text()+'\\n# mutation')
print('2.1.268 (Claude Code)')
""")

    def test_codex_api_status_does_not_expose_key_or_assume_subscription(self):
        result=self.diagnostic("""import sys
print('codex-cli 0.113.0' if sys.argv[1:] == ['--version'] else 'Logged in using an API key - sk-TEST-private')
""",provider='codex')
        self.assertEqual(result['diagnostic']['authentication'],'UNKNOWN')
        self.assertNotIn('sk-TEST',json.dumps(result));self.assertFalse(result['automatic_api_fallback'])


class ClaudeStreamingTests(unittest.TestCase):
    setUp=NativeProcessTests.setUp
    binary=NativeProcessTests.binary

    def adapter(self,code):
        return ClaudeCodeAdapter(binary=str(self.binary(code)),streaming=True)

    def run_adapter(self,adapter,**kwargs):
        return adapter.run(agent=SimpleNamespace(permissions=['Read'],instructions=''),
            repo=self.root,prompt='private Context '+('x'*80000),timeout=3,**kwargs)

    def test_real_stdin_progress_and_terminal_result_binding(self):
        events=[]
        adapter=self.adapter("""import sys,json,time
assert 'private Context' not in ' '.join(sys.argv)
assert '--disallowedTools' in sys.argv and '--verbose' in sys.argv
data=sys.stdin.read();assert data.startswith('private Context') and len(data)>80000
print(json.dumps({'type':'system','secret':'not-a-progress-field'}),flush=True)
time.sleep(.1)
print(json.dumps({'type':'result','subtype':'success','is_error':False,'result':'TEST output',
'session_id':'test-native-session','num_turns':1}))
""")
        outcome=self.run_adapter(adapter,on_progress=events.append)
        self.assertTrue(outcome.ok);self.assertEqual(outcome.provider_session_ref,'test-native-session')
        self.assertEqual(outcome.raw['input_transport'],'STDIN');self.assertEqual(len(events),2)
        self.assertEqual(outcome.raw['input_bytes_written'],len(('private Context '+'x'*80000).encode()))
        self.assertIn('NOT_PROVIDER_ACKNOWLEDGEMENT',outcome.raw['input_delivery'])
        self.assertEqual(set(events[0]),{'event','sequence'});self.assertEqual(outcome.text,'TEST output')

    def test_progress_cancel_overrides_even_an_early_success_result(self):
        events=[]
        adapter=self.adapter("import sys,time\nsys.stdin.read()\nprint('{\"type\":\"result\",\"subtype\":\"success\"}',flush=True)\ntime.sleep(10)\n")
        outcome=self.run_adapter(adapter,on_progress=events.append,cancelled=lambda:bool(events))
        self.assertFalse(outcome.ok);self.assertEqual(outcome.status,'CANCELLED')

    def test_stale_context_blocks_before_cli_process(self):
        adapter=self.adapter('raise AssertionError("not authorized")')
        def stale():raise ValueError('Knowledge changed')
        with patch('supervisor.adapters.base.subprocess.Popen',side_effect=AssertionError()):
            outcome=self.run_adapter(adapter,validate=stale)
        self.assertFalse(outcome.ok);self.assertEqual(outcome.status,'BLOCKED')

    def test_usage_limit_and_malformed_json_are_not_success(self):
        for emitted,expected in (('{"type":"result","result":"usage limit reached"}','USAGE_LIMIT'),('[]','FAILED')):
            outcome=self.run_adapter(self.adapter('import sys\nsys.stdin.read()\nprint('+repr(emitted)+')\n'))
            self.assertFalse(outcome.ok);self.assertEqual(outcome.status,expected)

    def test_no_permissions_or_legacy_callbacks_do_not_execute(self):
        adapter=self.adapter('raise AssertionError()')
        with patch('supervisor.adapters.base.subprocess.Popen',side_effect=AssertionError()):
            outcome=adapter.run(agent=SimpleNamespace(permissions=[],instructions=''),repo=self.root,prompt='x',timeout=2)
            self.assertEqual(outcome.status,'UNSUPPORTED')
            adapter.streaming=False
            self.assertEqual(self.run_adapter(adapter,cancelled=lambda:False).status,'UNSUPPORTED')

    def test_oversized_context_is_rejected_before_native_launch(self):
        adapter=self.adapter('raise AssertionError()')
        with patch('supervisor.adapters.base.subprocess.Popen',side_effect=AssertionError()):
            result=adapter.run(agent=SimpleNamespace(permissions=['Read'],instructions=''),repo=self.root,
                prompt='x'*1048577,timeout=2)
        self.assertFalse(result.ok);self.assertEqual(result.status,'BLOCKED')

    def test_malformed_usage_is_unknown_not_a_zero_charge_assertion(self):
        emitted=json.dumps({'type':'result','subtype':'success','modelUsage':{'model':{'costUSD':'NaN'}},
            'num_turns':{},'duration_ms':[]})
        outcome=self.run_adapter(self.adapter('import sys\nsys.stdin.read()\nprint('+repr(emitted)+')\n'))
        self.assertEqual(outcome.raw['usage_status'],'NOT_AVAILABLE');self.assertEqual(outcome.turns,0)
        self.assertEqual(outcome.duration_ms,0)

    def test_auth_failure_requires_native_reauthentication_without_retry(self):
        outcome=self.run_adapter(self.adapter("import sys\nsys.stdin.read()\nprint('{\"type\":\"result\",\"result\":\"authentication_error: oauth token expired\",\"is_error\":true}')\nsys.exit(1)\n"))
        self.assertFalse(outcome.ok);self.assertTrue(outcome.raw['reauthentication_required'])


class CodexStreamingTests(unittest.TestCase):
    setUp=NativeProcessTests.setUp
    binary=NativeProcessTests.binary

    def run_code(self,code,**kwargs):
        adapter=CodexAdapter(binary=str(self.binary(code)),streaming=True)
        return adapter.run(agent=SimpleNamespace(permissions=['Read'],instructions=''),repo=self.root,
            prompt='PRIVATE TEST CONTEXT',timeout=2,**kwargs)

    def test_stdin_events_terminal_result_and_metadata(self):
        events=[]
        out=self.run_code('''import sys,json
from pathlib import Path
assert 'PRIVATE TEST CONTEXT' not in ' '.join(sys.argv)
assert sys.argv[-1]=='-' and '--ignore-user-config' in sys.argv
text=sys.stdin.read();assert text.startswith('PRIVATE TEST CONTEXT')
print(json.dumps({'type':'thread.started','thread_id':'TEST-thread'}),flush=True)
print(json.dumps({'type':'turn.completed','usage':{'input_tokens':10}}),flush=True)
Path(sys.argv[sys.argv.index('--output-last-message')+1]).write_text(json.dumps({'result':'TEST output','status':'COMPLETED','summary':''}))
''',on_progress=events.append)
        self.assertTrue(out.ok);self.assertEqual(out.text,'TEST output');self.assertEqual(out.provider_session_ref,'TEST-thread')
        self.assertEqual(out.raw['input_transport'],'STDIN');self.assertGreater(out.raw['input_bytes_written'],20)
        self.assertEqual([e['event'] for e in events],['thread.started','turn.completed'])
        self.assertEqual(out.raw['usage_status'],'NOT_AVAILABLE')

    def test_missing_terminal_or_result_is_not_success(self):
        for code in ("import sys\nsys.stdin.read()\nprint('{\"type\":\"turn.completed\"}')\n",
            "import sys,json\nfrom pathlib import Path\nsys.stdin.read()\nPath(sys.argv[sys.argv.index('--output-last-message')+1]).write_text(json.dumps({'status':'COMPLETED','result':'TEST'}))\n"):
            self.assertFalse(self.run_code(code).ok)

    def test_progress_cancellation_is_not_completed(self):
        events=[]
        out=self.run_code("import sys,time\nsys.stdin.read()\nprint('{\"type\":\"turn.started\"}',flush=True)\ntime.sleep(10)\n",
            on_progress=events.append,cancelled=lambda:bool(events))
        self.assertFalse(out.ok);self.assertEqual(out.status,'CANCELLED')

    def test_stale_context_never_spawns_cli(self):
        def stale():raise ValueError('Knowledge changed')
        with patch('supervisor.adapters.base.subprocess.Popen',side_effect=AssertionError()):
            out=self.run_code('raise AssertionError()',validate=stale)
        self.assertFalse(out.ok);self.assertEqual(out.status,'BLOCKED')

    def test_usage_limit_is_not_an_api_fallback(self):
        out=self.run_code("import sys\nsys.stdin.read()\nprint('{\"type\":\"turn.failed\",\"error\":\"usage limit\"}')\nsys.exit(1)\n")
        self.assertFalse(out.ok);self.assertEqual(out.status,'USAGE_LIMIT')

    def test_timeout_and_oversized_result_are_not_success(self):
        out=self.run_code("import sys,time\nsys.stdin.read()\ntime.sleep(10)\n")
        self.assertEqual(out.status,'TIMEOUT')
        out=self.run_code("import sys\nfrom pathlib import Path\nsys.stdin.read()\nPath(sys.argv[sys.argv.index('--output-last-message')+1]).write_bytes(b'x'*1000001)\n")
        self.assertFalse(out.ok);self.assertEqual(out.status,'BLOCKED')

    def test_stream_transport_cannot_retry_report_automatically(self):
        adapter=CodexAdapter(binary=str(self.binary('raise AssertionError()')),streaming=True)
        adapter.report_continuations=1
        with patch('supervisor.adapters.base.subprocess.Popen',side_effect=AssertionError()):
            out=adapter.run(agent=SimpleNamespace(permissions=['Read'],instructions=''),repo=self.root,prompt='TEST',timeout=2)
        self.assertEqual(out.status,'UNSUPPORTED')

    def test_contradictory_terminal_and_auth_failure_cannot_pass(self):
        for reason in ('actual turn failure','authentication_error: oauth token expired'):
            code="import sys,json\nfrom pathlib import Path\nsys.stdin.read()\nprint(json.dumps({'type':'turn.completed'}))\nprint(json.dumps({'type':'turn.failed','error':"+repr(reason)+"}))\nPath(sys.argv[sys.argv.index('--output-last-message')+1]).write_text(json.dumps({'status':'COMPLETED','result':'contradiction'}))\n"
            out=self.run_code(code);self.assertFalse(out.ok)
            self.assertEqual(out.raw['reauthentication_required'],'authentication_error' in reason)
