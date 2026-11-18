import hashlib
import json
import tempfile
import time
import unittest
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from personal_tools.model import ToolError
from personal_tools.provider_ledger import ProviderLedger


class ProviderLedgerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.ledger = ProviderLedger(self.root)
        self.grant = {'id': 'evaluation-47', 'approved': True, 'provider': 'claude', 'model':'synthetic-model', 'scope':'VORUVI_BETA47_2_EVALUATION', 'calls': 2, 'totalMicroUsd': 20000, 'requestMicroUsd': 10000, 'expiresAt': time.time()+600}

    def reserve(self, request='r1', **extra):
        return self.ledger.action('reserve', {'requestId': request, 'owner': 'app1', 'digest': hashlib.sha256(request.encode()).hexdigest(), 'maxMicroUsd': 10000, 'grant': self.grant, **extra})

    def dispatch(self, row):
        return self.ledger.action('dispatch', {'requestId': row['requestId'], 'attemptId': row['attemptId'], 'owner': 'app1'})

    def settle(self, row, **extra):
        return self.ledger.action('settle', {'requestId': row['requestId'], 'attemptId': row['attemptId'], 'owner': 'app1', 'outcome': 'COMPLETED', 'usage': {'reportedModel':'synthetic-model','providerEstimatedUSD': 0.001, 'internalModelRequests': 1, 'models': [{'model':'synthetic-model','tokens':{}}]}, **extra})

    def test_duplicate_reservation_and_settlement_do_not_duplicate_cost(self):
        row = self.reserve()
        self.assertFalse(self.reserve()['new'])
        self.dispatch(row)
        self.assertTrue(self.settle(row)['applyAllowed'])
        self.assertTrue(self.settle(row)['duplicate'])
        status = self.ledger.action('status', {})
        self.assertEqual(status['heldMicroUsd'], 10000)
        self.assertEqual(status['requests'][0]['costState'], 'ESTIMATED')
        self.assertEqual(status['requests'][0]['actualCost'], 'UNKNOWN')

    def test_real_sqlite_concurrent_requests_cannot_exceed_session_budget(self):
        self.grant['totalMicroUsd'] = 10000
        def attempt(i):
            try:
                self.reserve('r'+str(i))
                return True
            except ToolError:
                return False
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(sum(pool.map(attempt, range(8))), 1)

    def test_restart_preserves_reservation_and_does_not_redispatch_same_request(self):
        row = self.reserve(); self.dispatch(row)
        restarted = ProviderLedger(self.root)
        lookup = restarted.action('lookup', {'requestId': 'r1'})
        self.assertEqual(lookup['state'], 'DISPATCHED')
        self.assertFalse(self.reserve()['new'])
        self.reserve('r2')
        with self.assertRaises(ToolError): self.reserve('r3')
        with self.assertRaises(ToolError): self.dispatch(row)

    def test_cancel_before_dispatch_refunds_but_never_reuses_request_id(self):
        row = self.reserve()
        result = self.settle(row, outcome='CANCELLED', usage=None)
        self.assertEqual(result['heldMicroUsd'], 0)
        self.assertFalse(self.reserve()['new'])
        self.reserve('r2'); self.reserve('r3')

    def test_dispatched_failure_and_unknown_usage_keep_budget(self):
        row = self.reserve(); self.dispatch(row)
        result = self.settle(row, outcome='CANCELLED', usage=None)
        self.assertEqual(result['state'], 'UNCERTAIN')
        self.assertEqual(result['heldMicroUsd'], 10000)
        self.assertEqual(result['costState'], 'UNKNOWN')
        self.assertFalse(result['applyAllowed'])

    def test_late_usage_settles_cost_without_applying_stale_proposal(self):
        row = self.reserve(); self.dispatch(row)
        self.settle(row, outcome='TIMEOUT', usage=None)
        result = self.settle(row)
        self.assertEqual(result['costState'], 'ESTIMATED')
        self.assertFalse(result['applyAllowed'])
        self.assertEqual(result['heldMicroUsd'], 10000)

    def test_expired_lease_recovery_retains_dispatch_hold_and_releases_unstarted(self):
        row = self.reserve(); self.dispatch(row); self.reserve('r2')
        with self.ledger.connection() as c:
            c.execute('UPDATE requests SET lease_until=?', (time.time()-1,)); c.commit()
        self.ledger.action('recover', {})
        status = self.ledger.action('status', {})
        self.assertEqual(status['heldMicroUsd'], 10000)
        self.assertEqual({r['state'] for r in status['requests']}, {'UNCERTAIN', 'CANCELLED'})
        self.assertFalse(self.settle(row)['applyAllowed'])

    def test_invalid_or_changed_native_grant_and_overrun_block(self):
        with self.assertRaises(ToolError): self.reserve(maxMicroUsd=10001)
        row = self.reserve()
        changed = {**self.grant, 'totalMicroUsd': 99999}
        with self.assertRaises(ToolError): self.reserve('r2', grant=changed)
        self.dispatch(row)
        result = self.settle(row, usage={'reportedModel':'synthetic-model','providerEstimatedUSD': 0.03})
        self.assertFalse(result['applyAllowed'])
        self.assertEqual(result['heldMicroUsd'], 30000)
        with self.assertRaises(ToolError): self.reserve('r2')

    def test_invalid_settlement_rolls_back_and_unknown_is_not_zero(self):
        row = self.reserve(); self.dispatch(row)
        with self.assertRaises(ToolError): self.settle(row, usage={'reportedModel':'synthetic-model','providerEstimatedUSD': float('nan')})
        self.assertEqual(self.ledger.action('lookup', {'requestId': 'r1'})['state'], 'DISPATCHED')
        result = self.settle(row, usage={'models': []})
        self.assertFalse(result['applyAllowed'])
        self.assertEqual(result['costState'], 'UNKNOWN')

    def test_stale_attempt_and_changed_duplicate_are_rejected(self):
        row = self.reserve()
        with self.assertRaises(ToolError): self.reserve(digest='a'*64)
        with self.assertRaises(ToolError): self.settle({**row, 'attemptId': 'wrong'})

    def test_no_prompt_or_credential_fields_and_foreign_database_is_not_modified(self):
        with self.assertRaises(ToolError): self.reserve(prompt='sensitive')
        self.reserve()
        content=json.dumps(self.ledger.action('status', {}))
        self.assertNotIn('original_request', content)
        foreign=self.root/'foreign'; foreign.mkdir()
        import sqlite3
        path=foreign/'provider.sqlite3'
        with closing(sqlite3.connect(path)) as c: c.execute('CREATE TABLE secret(value TEXT)'); c.commit()
        before=path.read_bytes()
        with self.assertRaises(ToolError): ProviderLedger(foreign)
        self.assertEqual(path.read_bytes(), before)

    def test_live_owner_is_not_recovered_and_settlement_is_immutable(self):
        row=self.reserve(); self.dispatch(row)
        self.ledger.action('recover', {})
        self.assertEqual(self.ledger.action('lookup', {'requestId': 'r1'})['state'], 'DISPATCHED')
        self.settle(row)
        with self.assertRaises(ToolError): self.settle(row, usage={'reportedModel':'synthetic-model','providerEstimatedUSD': 0.002})

    def test_expired_owner_dispatch_is_fenced_and_late_cost_keeps_call_accounting(self):
        first=self.reserve();self.dispatch(first)
        second=self.reserve('r2')
        with self.ledger.connection() as c:c.execute('UPDATE requests SET lease_until=?',(time.time()-1,));c.commit()
        self.ledger.action('recover',{})
        with self.assertRaises(ToolError):self.dispatch(second)
        self.assertFalse(self.settle(first)['applyAllowed'])
        self.reserve('r3')
        self.assertEqual(self.ledger.action('status',{})['heldMicroUsd'],20000)
        with self.assertRaises(ToolError):self.reserve('r4')

    def test_analysis_failure_is_separate_from_cost_settlement(self):
        row=self.reserve();self.dispatch(row);self.settle(row)
        result=self.ledger.action('note',{'requestId':'r1','owner':'app1','attemptId':row['attemptId'],'analysisState':'REJECTED','reason':'INVALID_PROPOSAL'})
        self.assertEqual(result['failureReason'],'INVALID_PROPOSAL')
        self.assertEqual(result['state'],'SETTLED');self.assertEqual(result['heldMicroUsd'],10000)

    def test_terminal_analysis_note_cannot_be_upgraded_and_late_usage_keeps_timeout(self):
        row=self.reserve();self.dispatch(row);self.settle(row)
        body={'requestId':'r1','owner':'app1','attemptId':row['attemptId'],'analysisState':'REJECTED','reason':'INVALID_PROPOSAL'}
        first=self.ledger.action('note',body)
        self.assertEqual(self.ledger.action('note',body)['failureReason'],first['failureReason'])
        with self.assertRaises(ToolError):self.ledger.action('note',{**body,'analysisState':'PLANNING','reason':None})
        with self.assertRaises(ToolError):self.ledger.action('note',{**body,'reason':'PROPOSAL_FAILED'})
        second=self.reserve('r2');self.dispatch(second);self.settle(second,outcome='TIMEOUT',usage=None)
        late=self.settle(second)
        self.assertEqual(late['failureReason'],'TIMEOUT');self.assertEqual(late['analysisState'],'REJECTED')
        with self.assertRaises(ToolError):self.ledger.action('note',{'requestId':'r2','owner':'app1','attemptId':second['attemptId'],'analysisState':'PLANNING','reason':None})

    def test_known_request_overrun_freezes_grant_even_with_remaining_total(self):
        self.grant.update(calls=3,totalMicroUsd=50000)
        row=self.reserve();self.dispatch(row);self.settle(row,usage={'reportedModel':'synthetic-model','providerEstimatedUSD':0.011})
        with self.assertRaises(ToolError):ProviderLedger(self.root).action('reserve',{'requestId':'second','owner':'app2','digest':'b'*64,'maxMicroUsd':10000,'grant':self.grant})
