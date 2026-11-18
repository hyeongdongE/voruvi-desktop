"""Real subprocess/SQLite crash tests. No external transport or credentials."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from personal_tools.model import ToolError
from personal_tools.provider_ledger import ProviderLedger

CHILD=r'''
import json,sys
from personal_tools.provider_ledger import ProviderLedger
l=ProviderLedger(sys.argv[1]);mode=sys.argv[2];p=json.loads(sys.argv[3])
if mode=='uncommitted-settle':
 with l.connection() as c:
  c.execute('BEGIN IMMEDIATE');l.settle(c,p)
  print('UNCOMMITTED',flush=True);sys.stdin.readline()
elif mode=='reserve':
 try:print(json.dumps(l.action('reserve',p)),flush=True)
 except Exception as e:print(json.dumps({'error':getattr(e,'code',type(e).__name__)}),flush=True)
elif mode=='crash-after':
 r=l.action(p['operation'],p['body']);print(json.dumps(r),flush=True)
 sys.stdin.readline()
'''


class ProviderLedgerProcessTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.ledger=ProviderLedger(self.root)
        self.grant={'id':'synthetic-process-grant','approved':True,'provider':'claude','model':'synthetic-model','scope':'VORUVI_BETA47_2_EVALUATION','calls':2,'totalMicroUsd':20000,'requestMicroUsd':10000,'expiresAt':time.time()+600}

    def body(self,rid='one'):
        return {'requestId':rid,'owner':'synthetic-owner','digest':hashlib.sha256(rid.encode()).hexdigest(),'maxMicroUsd':10000,'grant':self.grant}

    def child(self,mode,body):
        p=subprocess.Popen([sys.executable,'-B','-c',CHILD,str(self.root),mode,json.dumps(body)],cwd=Path(__file__).parents[1],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf8',env={**os.environ,'PYTHONIOENCODING':'utf-8'})
        self.addCleanup(lambda:self.stop(p))
        return p

    @staticmethod
    def stop(p):
        if p.poll() is None:p.kill()
        p.communicate(timeout=15)

    def barrier(self,p):
        # A bounded reader makes a broken child fail, rather than hanging CI.
        with ThreadPoolExecutor(max_workers=1) as pool:
            future=pool.submit(p.stdout.readline)
            try:line=future.result(timeout=15)
            except TimeoutError:self.stop(p);raise
        self.assertTrue(line,p.stderr.read() if p.poll() is not None else 'child exited before barrier')
        return line

    def row_args(self,row):
        return {'requestId':row['requestId'],'owner':'synthetic-owner','attemptId':row['attemptId']}

    def expire(self):
        with self.ledger.connection() as c:c.execute('UPDATE requests SET lease_until=?',(time.time()-1,));c.commit()

    def test_kill_after_reserve_refunds_only_after_expiry_and_never_reuses_request(self):
        p=self.child('crash-after',{'operation':'reserve','body':self.body()});row=json.loads(self.barrier(p));self.stop(p)
        self.assertEqual(ProviderLedger(self.root).action('status',{})['heldMicroUsd'],10000)
        self.expire();self.assertEqual(self.ledger.action('recover',{})['recovered'],1)
        self.assertEqual(self.ledger.action('status',{})['heldMicroUsd'],0)
        self.assertFalse(self.ledger.action('reserve',self.body())['new'])
        with self.assertRaises(ToolError):self.ledger.action('dispatch',self.row_args(row))

    def test_kill_after_dispatch_retains_unknown_cost_and_fences_late_reply(self):
        row=self.ledger.action('reserve',self.body())
        p=self.child('crash-after',{'operation':'dispatch','body':self.row_args(row)});self.barrier(p);self.stop(p)
        self.expire();self.ledger.action('recover',{})
        result=self.ledger.action('settle',{**self.row_args(row),'outcome':'COMPLETED','usage':{'reportedModel':'synthetic-model','providerEstimatedUSD':0.001,'models':[{'model':'synthetic-model','tokens':{}}]}})
        self.assertFalse(result['applyAllowed']);self.assertEqual(result['heldMicroUsd'],10000)
        self.assertEqual(result['failureReason'],'LEASE_EXPIRED');self.assertEqual(result['actualCost'],'UNKNOWN')

    def test_kill_during_uncommitted_settlement_rolls_back_entire_transaction(self):
        row=self.ledger.action('reserve',self.body());self.ledger.action('dispatch',self.row_args(row))
        body={**self.row_args(row),'outcome':'COMPLETED','usage':{'reportedModel':'synthetic-model','providerEstimatedUSD':0.003,'models':[{'model':'synthetic-model','tokens':{}}]}}
        p=self.child('uncommitted-settle',body);self.assertEqual(self.barrier(p).strip(),'UNCOMMITTED');self.stop(p)
        restart=ProviderLedger(self.root);r=restart.action('lookup',{'requestId':'one'})
        self.assertEqual(r['state'],'DISPATCHED');self.assertEqual(r['heldMicroUsd'],10000);self.assertEqual(r['estimatedCost'],'UNKNOWN')
        self.assertTrue(restart.action('settle',body)['applyAllowed'])
        self.assertTrue(restart.action('settle',body)['duplicate'])

    def test_kill_after_settlement_preserves_exactly_one_durable_charge(self):
        row=self.ledger.action('reserve',self.body());self.ledger.action('dispatch',self.row_args(row))
        body={**self.row_args(row),'outcome':'COMPLETED','usage':{'reportedModel':'synthetic-model','providerEstimatedUSD':0.001,'models':[{'model':'synthetic-model','tokens':{}}]}}
        p=self.child('crash-after',{'operation':'settle','body':body});self.barrier(p);self.stop(p)
        restart=ProviderLedger(self.root);self.assertTrue(restart.action('settle',body)['duplicate'])
        status=restart.action('status',{});self.assertEqual(len(status['requests']),1);self.assertEqual(status['heldMicroUsd'],10000)
        self.assertEqual(status['requests'][0]['actualCost'],'UNKNOWN')

    def test_parallel_processes_cannot_oversubscribe_one_request_budget(self):
        self.grant['totalMicroUsd']=10000
        processes=[self.child('reserve',self.body('parallel-'+str(i))) for i in range(6)]
        replies=[json.loads(p.communicate(timeout=20)[0]) for p in processes]
        self.assertEqual(sum(r.get('new',False) for r in replies),1)
        self.assertEqual(sum(r.get('error')=='BUDGET_EXCEEDED' for r in replies),5)
        self.assertEqual(ProviderLedger(self.root).action('status',{})['heldMicroUsd'],10000)

    def test_expired_native_approval_blocks_dispatch_after_restart(self):
        row=self.ledger.action('reserve',self.body())
        # Time advances past the persisted, immutable approval. No grant rewriting.
        from unittest.mock import patch
        with patch('personal_tools.provider_ledger.time.time',return_value=self.grant['expiresAt']+1):
            with self.assertRaises(ToolError):ProviderLedger(self.root).action('dispatch',self.row_args(row))
        self.assertEqual(self.ledger.action('lookup',{'requestId':'one'})['state'],'RESERVED')
