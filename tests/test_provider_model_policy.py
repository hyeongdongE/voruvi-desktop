"""Model-bound evaluation grants; synthetic usage, real persistent SQLite."""
import hashlib
import json
import tempfile
import time
import unittest
from pathlib import Path

from personal_tools.model import ToolError
from personal_tools.provider_ledger import ProviderLedger

SCOPE='VORUVI_BETA47_2_EVALUATION'
MODEL='synthetic-model'


class ProviderModelPolicyTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.ledger=ProviderLedger(self.root)
        self.grant={'id':'model-policy-test','approved':True,'provider':'claude','model':MODEL,'scope':SCOPE,'calls':3,'totalMicroUsd':30000,'requestMicroUsd':10000,'expiresAt':time.time()+600}

    def reserve(self,rid='one',grant=None):
        return self.ledger.action('reserve',{'requestId':rid,'owner':'owner','digest':hashlib.sha256(rid.encode()).hexdigest(),'maxMicroUsd':10000,'grant':grant or self.grant})

    def args(self,row):return {'requestId':row['requestId'],'owner':'owner','attemptId':row['attemptId']}

    def dispatch(self,row):return self.ledger.action('dispatch',self.args(row))

    def settle(self,row,model=MODEL,cost=0.001,outcome='COMPLETED',usage=True):
        value={'reportedModel':model or 'UNKNOWN','providerEstimatedUSD':cost,'models':[] if model is None else [{'model':model,'tokens':{}}]} if usage else None
        return self.ledger.action('settle',{**self.args(row),'outcome':outcome,'usage':value})

    def test_missing_model_or_wrong_evaluation_scope_never_reserves(self):
        variants=[{k:v for k,v in self.grant.items() if k!=field} for field in ['model','scope']]
        variants.append({k:v for k,v in self.grant.items() if k not in {'model','scope'}})
        variants += [{**self.grant,'model':v} for v in ['','UNKNOWN','auto','sonnet','https://invalid.example']]
        variants += [{**self.grant,'scope':'PREVIOUS_EVALUATION'}]
        for grant in variants:
            with self.subTest(grant=grant),self.assertRaises(ToolError):self.reserve(grant=grant)
        self.assertEqual(self.ledger.action('status',{})['requests'],[])

    def test_changing_model_under_same_approval_is_not_a_new_grant(self):
        self.reserve()
        with self.assertRaises(ToolError) as error:self.reserve('two',{**self.grant,'model':'other-model'})
        self.assertEqual(error.exception.code,'GRANT_CHANGED')
        self.assertEqual(self.ledger.action('status',{})['heldMicroUsd'],10000)

    def test_matching_observed_model_is_required_for_applicable_result(self):
        row=self.reserve();self.dispatch(row);result=self.settle(row)
        self.assertTrue(result['applyAllowed'])
        self.assertEqual(result['approvedModel'],MODEL);self.assertEqual(result['modelId'],MODEL)
        self.assertEqual(result['modelPolicyState'],'MATCH');self.assertEqual(result['evaluationScope'],SCOPE)
        self.assertEqual(result['actualCost'],'UNKNOWN')

    def test_prior_mismatch_blocks_already_reserved_dispatch_and_other_inflight_result(self):
        first=self.reserve();second=self.reserve('two');third=self.reserve('three')
        self.dispatch(first);self.dispatch(second);self.settle(first,'other-model')
        with self.assertRaises(ToolError):self.dispatch(third)
        self.assertFalse(self.settle(second)['applyAllowed'])

    def test_conflicting_init_model_is_not_hidden_by_matching_usage_model(self):
        row=self.reserve();self.dispatch(row)
        result=self.ledger.action('settle',{**self.args(row),'outcome':'COMPLETED','usage':{'reportedModel':'other-model','providerEstimatedUSD':0.001,'models':[{'model':MODEL,'tokens':{}}]}})
        self.assertFalse(result['applyAllowed']);self.assertEqual(result['modelPolicyState'],'MISMATCH')

    def test_wrong_model_retains_cost_and_freezes_allowance_after_restart(self):
        row=self.reserve();self.dispatch(row);result=self.settle(row,'other-model',0.003)
        self.assertFalse(result['applyAllowed']);self.assertEqual(result['estimatedCost'],0.003)
        self.assertEqual(result['heldMicroUsd'],10000);self.assertEqual(result['modelPolicyState'],'MISMATCH')
        self.ledger=ProviderLedger(self.root)
        with self.assertRaises(ToolError) as error:self.reserve('two')
        self.assertEqual(error.exception.code,'MODEL_POLICY_BLOCKED')

    def test_unknown_model_does_not_apply_or_become_a_free_call(self):
        row=self.reserve();self.dispatch(row);result=self.settle(row,None)
        self.assertFalse(result['applyAllowed']);self.assertEqual(result['modelPolicyState'],'UNKNOWN')
        self.assertEqual(result['heldMicroUsd'],10000);self.assertEqual(result['estimatedCost'],0.001)
        self.assertEqual(result['actualCost'],'UNKNOWN')

    def test_missing_init_model_does_not_apply_even_with_matching_usage(self):
        row=self.reserve();self.dispatch(row)
        result=self.ledger.action('settle',{**self.args(row),'outcome':'COMPLETED','usage':{'providerEstimatedUSD':0.001,'models':[{'model':MODEL}]}})
        self.assertFalse(result['applyAllowed']);self.assertEqual(result['modelPolicyState'],'UNKNOWN')
        self.assertEqual(result['heldMicroUsd'],10000)

    def test_cancellation_after_revoked_reservation_is_a_safe_noop_not_accounting_failure(self):
        row=self.reserve();self.ledger.action('revoke',{'grantId':self.grant['id']})
        result=self.settle(row,outcome='CANCELLED',usage=False)
        self.assertTrue(result['duplicate']);self.assertFalse(result['applyAllowed'])
        self.assertEqual(result['heldMicroUsd'],0);self.assertEqual(result['failureReason'],'GRANT_REVOKED')
        with self.assertRaises(ToolError):self.settle(row)

    def test_late_usage_cannot_erase_prior_model_mismatch_or_timeout(self):
        row=self.reserve();self.dispatch(row);self.settle(row,outcome='TIMEOUT',usage=False)
        first=self.settle(row,'other-model',cost=None)
        self.assertFalse(first['applyAllowed']);self.assertEqual(first['modelPolicyState'],'MISMATCH')
        late=self.settle(row)
        self.assertFalse(late['applyAllowed']);self.assertEqual(late['modelPolicyState'],'MISMATCH')
        self.assertEqual(late['failureReason'],'TIMEOUT');self.assertEqual(late['heldMicroUsd'],10000)
        with self.assertRaises(ToolError):self.reserve('two')

    def test_legacy_model_less_grant_is_preserved_but_cannot_dispatch(self):
        row=self.reserve()
        with self.ledger.connection() as c:
            legacy={k:v for k,v in self.grant.items() if k not in {'model','scope'}}
            c.execute('UPDATE grants SET policy=?',(json.dumps(legacy),))
            old=json.loads(c.execute('SELECT metadata FROM requests').fetchone()[0])
            for k in ['approvedModel','evaluationScope','modelPolicyState']:old.pop(k,None)
            c.execute('UPDATE requests SET metadata=?',(json.dumps(old),));c.commit()
        before=self.ledger.path.read_bytes();restart=ProviderLedger(self.root)
        self.assertEqual(restart.action('lookup',{'requestId':'one'})['state'],'RESERVED')
        with self.assertRaises(ToolError):restart.action('dispatch',self.args(row))
        self.assertEqual(self.ledger.path.read_bytes(),before)

    def test_multiple_observed_models_cannot_pass_single_model_approval(self):
        row=self.reserve();self.dispatch(row)
        result=self.ledger.action('settle',{**self.args(row),'outcome':'COMPLETED','usage':{'reportedModel':'synthetic-model','providerEstimatedUSD':0.002,'models':[{'model':MODEL},{'model':'other-model'}]}})
        self.assertFalse(result['applyAllowed']);self.assertEqual(result['modelPolicyState'],'MISMATCH')

    def test_revocation_releases_unstarted_reservation_and_cannot_be_reenabled(self):
        row=self.reserve();first=self.ledger.action('revoke',{'grantId':self.grant['id']})
        self.assertTrue(first['revoked']);self.assertEqual(self.ledger.action('revoke',{'grantId':self.grant['id']}),first)
        self.assertEqual(self.ledger.action('status',{})['heldMicroUsd'],0)
        self.assertIn(self.grant['id'],self.ledger.action('status',{})['revokedApprovals'])
        with self.assertRaises(ToolError):self.dispatch(row)
        with self.assertRaises(ToolError):self.reserve('two')
        with self.assertRaises(ToolError):self.reserve('two',{**self.grant,'calls':4})

    def test_unused_native_allowance_can_be_durably_revoked_without_reserving_a_call(self):
        self.ledger.action('revoke',{'grantId':self.grant['id'],'grant':self.grant})
        state=ProviderLedger(self.root).action('status',{})
        self.assertEqual(state['requests'],[]);self.assertEqual(state['heldMicroUsd'],0)
        self.assertIn(self.grant['id'],state['revokedApprovals'])
        with self.assertRaises(ToolError):self.reserve()

    def test_success_note_cannot_be_committed_after_native_revocation(self):
        row=self.reserve();self.dispatch(row);self.settle(row);self.ledger.action('revoke',{'grantId':self.grant['id']})
        with self.assertRaises(ToolError):self.ledger.action('note',{**self.args(row),'analysisState':'PLANNING','reason':None})

    def test_success_note_cannot_be_committed_after_another_request_model_mismatch(self):
        first=self.reserve();second=self.reserve('two');self.dispatch(first);self.dispatch(second)
        self.settle(second);self.settle(first,'other-model')
        with self.assertRaises(ToolError):self.ledger.action('note',{**self.args(second),'analysisState':'PLANNING','reason':None})

    def test_revocation_during_dispatch_preserves_cost_and_rejects_late_result(self):
        row=self.reserve();self.dispatch(row);self.ledger.action('revoke',{'grantId':self.grant['id']})
        self.ledger=ProviderLedger(self.root);result=self.settle(row)
        self.assertFalse(result['applyAllowed']);self.assertEqual(result['heldMicroUsd'],10000)
        self.assertEqual(result['estimatedCost'],0.001);self.assertEqual(result['failureReason'],'GRANT_REVOKED')
        with self.assertRaises(ToolError):self.reserve('two')

    def test_legacy_grants_can_be_revoked_without_migration_or_new_approval(self):
        row=self.reserve()
        with self.ledger.connection() as c:
            legacy={k:v for k,v in self.grant.items() if k not in {'model','scope'}}
            c.execute('UPDATE grants SET policy=?',(json.dumps(legacy),));c.commit()
        self.ledger.action('revoke',{'grantId':self.grant['id']})
        with self.ledger.connection() as c:
            self.assertEqual(c.execute('PRAGMA user_version').fetchone()[0],1)
            stored=json.loads(c.execute('SELECT policy FROM grants').fetchone()[0])
            self.assertEqual({k:v for k,v in stored.items() if k!='revokedAt'},legacy)
        with self.assertRaises(ToolError):self.dispatch(row)

    def test_revocation_serializes_with_parallel_reservations_and_preserves_reason(self):
        from concurrent.futures import ThreadPoolExecutor
        self.grant.update(calls=10,totalMicroUsd=100000)
        self.reserve('before-race')
        def reserve(i):
            try:self.reserve('parallel-'+str(i));return True
            except ToolError:return False
        with ThreadPoolExecutor(max_workers=5) as pool:
            futures=[pool.submit(reserve,i) for i in range(8)]
            self.ledger.action('revoke',{'grantId':self.grant['id']})
            [f.result() for f in futures]
        state=ProviderLedger(self.root).action('status',{})
        self.assertEqual(state['heldMicroUsd'],0)
        self.assertGreaterEqual(len(state['requests']),1)
        self.assertTrue(all(r['state']=='CANCELLED' and r['failureReason']=='GRANT_REVOKED' for r in state['requests']))
        with self.assertRaises(ToolError):self.reserve('after-revoke')
