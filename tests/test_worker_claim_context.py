"""Canonical DEV integration; actual processes, NOT a UID996/LIVE attestation."""
import copy
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

from deploy.authority import validate_worker_isolation as validation
from deploy.authority.worker_profile import DedicatedProfile
from harness import gate, verification_sandbox as sandbox
from harness import worker_channel as wire
from harness.dedicated_worker_delivery import DedicatedWorkerDelivery
from tests import test_local_context_delivery as local_tests
from tests.test_worker_cancellation_evidence import fixture, UNIT


class JanitorTests(unittest.TestCase):
    def run_cleanup(self, *, state, group, exited=True, error=None, proof=None):
        with patch.object(validation,'_control',side_effect=error,return_value=subprocess.CompletedProcess([],0)), \
             patch.object(validation,'_unit_state',return_value=state), \
             patch.object(validation,'_cgroup_snapshot',return_value=group), \
             patch.object(validation,'_pidfd_ready',return_value=exited):
            return validation.janitor_cleanup(UNIT,Path('/sys/fs/cgroup/TEST'),proof or fixture(),{100:10,101:11,102:12})

    def test_gc_error_requires_fresh_state_and_full_original_proof(self):
        p=fixture();state=dict(p['after']['systemd'],LoadState='not-found',InvocationID='',ControlGroup='')
        error=subprocess.CalledProcessError(5,['systemctl','stop',UNIT])
        result=self.run_cleanup(state=state,group=p['after']['cgroup'],error=error)
        self.assertTrue(result['ok']);self.assertEqual(result['status'],'ALREADY_REMOVED_AFTER_VERIFIED_CANCELLATION')
        self.assertEqual(result['error_type'],'CalledProcessError')
        self.assertFalse(self.run_cleanup(state=state,group=p['after']['cgroup'],error=error,proof={'missing':True})['ok'])

    def test_timeout_or_live_member_or_loaded_failure_cannot_be_ignored(self):
        p=fixture();state=p['after']['systemd'];group=p['after']['cgroup']
        for error in (subprocess.TimeoutExpired(['systemctl'],5),subprocess.CalledProcessError(1,['systemctl'])):
            self.assertFalse(self.run_cleanup(state=state,group=group,error=error)['ok'])
        self.assertFalse(self.run_cleanup(state=state,group=group,exited=False)['ok'])
        self.assertFalse(self.run_cleanup(state=state,group=dict(group,status='POPULATED',pids=[102]))['ok'])

    def test_manager_unavailable_is_unknown_not_gc(self):
        with patch.object(validation,'_control',return_value=subprocess.CompletedProcess([],0)), \
             patch.object(validation,'_unit_state',side_effect=ValueError('unavailable')):
            self.assertFalse(validation.janitor_cleanup(UNIT,Path('/TEST'),fixture(),{})['ok'])


class PacketTests(unittest.TestCase):
    def pair(self,uid=None):
        a,b=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET)
        self.addCleanup(a.close);self.addCleanup(b.close)
        return wire.Channel(a,os.getuid() if uid is None else uid),wire.Channel(b,os.getuid())

    def test_authenticated_chunked_message(self):
        a,b=self.pair();value={'data':'x'*150000};errors=[]
        def send():
            try:a.send(value)
            except Exception as exc:errors.append(exc)
        thread=threading.Thread(target=send);thread.start()
        self.assertEqual(b.receive(),value);thread.join(3);self.assertFalse(errors)

    def test_root_peer_required_by_production_client(self):
        a,b=self.pair(uid=0);b.send({'not':'root'})
        if os.getuid()!=0:
            with self.assertRaisesRegex(ValueError,'identity'):a.receive()

    def test_reordered_packet_and_disconnected_channel_rejected(self):
        import struct
        a,b=self.pair();b.sock.send(struct.pack('!II',4,1)+b'null')
        with self.assertRaisesRegex(ValueError,'order'):a.receive()
        b.sock.close()
        with self.assertRaisesRegex(ValueError,'disconnected'):a.receive()

    def test_ordinary_account_cannot_instantiate_root_profile(self):
        with self.assertRaisesRegex(ValueError,'Administrator'):DedicatedProfile(Path('/TEST'))

    def test_guardian_plan_and_nonroot_path_do_not_launch_or_mutate(self):
        from deploy.authority import validate_claim_worker as admin
        with patch.object(admin.subprocess,'Popen') as start,patch.object(admin.tempfile,'mkdtemp') as mkdir:
            self.assertEqual(admin.validate()['status'],'PLAN_ONLY')
            with self.assertRaisesRegex(ValueError,'administrator'):admin.validate(run=True)
        start.assert_not_called();mkdir.assert_not_called()

    def test_frozen_runtime_pins_match_and_never_import_mutable_root_code(self):
        import hashlib
        from deploy.authority import validate_claim_worker as admin
        root=Path(__file__).resolve().parents[1]
        self.assertTrue(admin.PINS)
        for name,expected in admin.PINS.items():
            self.assertEqual(hashlib.sha256((root/name).read_bytes()).hexdigest(),expected,name)
        with tempfile.TemporaryDirectory() as name:
            frozen=Path(name)
            admin.freeze(frozen)
            self.assertTrue((frozen/'deploy/__init__.py').is_file())
            for path,expected in admin.PINS.items():
                self.assertEqual(hashlib.sha256((frozen/path).read_bytes()).hexdigest(),expected)
                self.assertEqual((frozen/path).stat().st_mode&0o777,0o555)


class DevelopmentProfile(DedicatedProfile):
    """Same observer/finish, real USER manager. Never exposed by any API."""
    def __init__(self):
        self.unit=None;self.handles={};self.processes={};self.invocation=None;self.group=None;self.last_stop=None
        self.worker_uid=os.getuid();self.worker_gid=os.getgid()
        self.group_prefix=f'/user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service/app.slice/'

    def command(self,unit,default,env):
        self.unit=unit
        return default,env

    def control(self,*args):
        if args[1]!=self.unit:raise ValueError('Exact test unit required')
        done=subprocess.run(['/usr/bin/systemctl','--user',*args],env=sandbox.environment(),
                            capture_output=True,timeout=5)
        if args[0]=='stop':self.last_stop={'returncode':done.returncode,'unit':self.unit}
        return done


class CanonicalWorkerIntegrationTests(unittest.TestCase):
    def setUp(self):
        # Reuse all existing authenticated Web/Gateway/Task/Contract fixtures.
        self.t=local_tests.LocalContextDeliveryTests('test_real_context_package_sandbox_receipt_evidence_gate')
        self.t.setUp();self.addCleanup(self.t.doCleanups)
        self.a,self.b=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET)
        self.addCleanup(self.a.close);self.addCleanup(self.b.close)
        self.spool=tempfile.TemporaryDirectory(prefix='canonical-worker-DEV-')
        self.addCleanup(self.spool.cleanup)

    def bridge(self, transform=None):
        delivery=DedicatedWorkerDelivery.connect(self.t.delivery(),self.a)
        # Explicit DEV-only override. The actual production adapter requires
        # root SCM credentials AND UID996 lifetime witnesses. No false proof.
        delivery.transport.channel.peer_uid=os.getuid()
        delivery.transport.expected_worker=(os.getuid(),os.getgid())
        delivery.runner_identity.update(worker_uid=os.getuid(),worker_gid=os.getgid(),scope='DEV_NOT_UID996')
        errors=[];results=[]
        def runner(source,**kwargs):
            if transform:return transform(source,kwargs)
            return sandbox.run(source,**kwargs,_service=DevelopmentProfile())
        def server():
            try:results.append(wire.serve_once(self.b,runtime=None,spool=self.spool.name,_test_runner=runner))
            except Exception as exc:errors.append(exc)
        thread=threading.Thread(target=server,daemon=True);thread.start()
        self.addCleanup(lambda:thread.join(8))
        return delivery,thread,results,errors

    def test_actual_canonical_task_context_ipc_sandbox_evidence_gate_denied(self):
        delivery,thread,results,errors=self.bridge()
        outcome=self.t.dispatch(delivery);thread.join(8)
        self.assertFalse(errors,errors)
        report=self.t.report()
        self.assertEqual(outcome.outcome,'TEST_PASS',report)
        self.assertEqual(report['worker_cleanup']['worker_uid'],os.getuid())
        self.assertTrue(report['worker_cleanup']['verified'])
        self.assertFalse(report['normal_task_completion'])
        self.assertEqual(report['execution_trust'],'UNATTESTED_CUSTOMER_RUNNER')
        self.assertTrue(report['evidence_id'] if 'evidence_id' in report else report['run_id'])
        verdict=gate.evaluate(self.t.fixture.f.conn,self.t.tid,self.t.root)
        self.assertFalse(verdict.ok);self.assertNotIn('test',verdict.evidence)
        self.assertNotIn('review',verdict.evidence)
        self.assertEqual(report['context_receipt']['context_received'],report['context_delivery']['package_sha256'])
        self.assertEqual(self.t.dispatch(delivery).outcome,'RACE_LOST')
        provenance=dict(self.t.fixture.f.conn.execute(
            'SELECT evidence_id,artifact_hash,producer,status FROM company_evidence_provenance WHERE task_id=? AND run_id=?',
            (self.t.tid,str(report['run_id']))).fetchone())
        self.assertEqual(provenance['producer'],'harness.verification_execution')
        import uuid
        trace=Path(__file__).resolve().parents[1]/'_workspace/mvp-canonical-worker'/('dev-'+uuid.uuid4().hex)
        trace.mkdir(parents=True)
        with (trace/'trace.json').open('x') as f:json.dump({'scope':'ACTUAL_DEV_UID_NOT_996',
            'report':report,'evidence':provenance,'fixture_stores':'DISPOSABLE_NOT_PRODUCTION',
            'gate':{'ok':verdict.ok,'reasons':verdict.reasons},'actual_ai_calls':0},f,indent=2)
        print('Canonical Worker DEV trace:',trace/'trace.json')

    def test_context_hash_commit_path_and_command_substitution_rejected(self):
        # Generate an actual package through canonical Claim/Unit/Context path,
        # then exercise the very same validation used by the Root guardian.
        captured=[]
        def check(source,kwargs):
            package=json.loads(kwargs['context_file'].read_text());value=wire.request(source,package);captured.append(value)
            for mutate in ('hash','commit','command','path'):
                v=copy.deepcopy(value)
                if mutate=='hash':v['package']['context']='changed'
                elif mutate=='commit':v['package']['project_source_fingerprint']='0'*64
                elif mutate=='command':v['argv']=['/bin/sh']
                else:v['files']['../../escape']=v['files'].pop(next(iter(v['files'])))
                if mutate in ('commit','path'):
                    v['package']['package_sha256']=wire.digest({k:x for k,x in v['package'].items() if k!='package_sha256'})
                    v['request_sha256']=wire.digest({k:x for k,x in v.items() if k!='request_sha256'})
                with self.assertRaises(ValueError):wire.validate_request(v)
            return {'status':'FAIL','output':'TEST contract negatives','worker_cleanup':{'verified':False},'unit':None}
        delivery,thread,_,errors=self.bridge(check)
        self.t.dispatch(delivery);thread.join(8)
        self.assertFalse(errors,errors);self.assertEqual(len(captured),1)

    def test_lost_guardian_keeps_existing_budget_unknown(self):
        delivery=DedicatedWorkerDelivery.connect(self.t.delivery(),self.a)
        self.b.close()
        outcome=self.t.dispatch(delivery)
        self.assertEqual(outcome.outcome,'TEST_UNKNOWN',self.t.report())
        self.assertEqual(self.t.fixture.f.conn.execute('SELECT status FROM execution_budget_reservations').fetchone()[0],'UNKNOWN')
        self.assertFalse(gate.evaluate(self.t.fixture.f.conn,self.t.tid,self.t.root).ok)

    def test_revocation_during_actual_profile_never_produces_pass(self):
        started=threading.Event()
        def runner(source,kwargs):
            profile=DevelopmentProfile();observe=profile.observe
            def witnessed(unit):
                observe(unit)
                if profile.handles:started.set()
            profile.observe=witnessed
            return sandbox.run(source,**kwargs,_service=profile)
        delivery,thread,_,errors=self.bridge(runner);original=delivery.revalidate
        def revoke(*args):
            if started.is_set():delivery.disconnect()
            return original(*args)
        with patch.object(delivery,'revalidate',side_effect=revoke):result=self.t.dispatch(delivery)
        thread.join(8)
        self.assertFalse(errors,errors)
        self.assertTrue(started.is_set(),'Revocation must happen after actual kernel Worker observation')
        self.assertEqual(result.outcome,'TEST_BLOCKED',self.t.report())
        self.assertTrue(self.t.report()['worker_cleanup']['verified'])
        self.assertEqual(self.t.fixture.f.conn.execute('SELECT COUNT(*) FROM runs').fetchone()[0],0)


def fixture_locations(t):
    """Prove the reused fixture's DBs/auth/knowledge are disposable, not live."""
    from knowledge.managed import home
    tmp=Path(tempfile.gettempdir()).resolve()
    paths={'company_root':t.fixture.f.root,'project_source':t.fixture.f.customer.root,
           'auth_root':t.fixture.auth.root,'managed_knowledge':home(t.root)}
    for name,path in paths.items():
        if not Path(path).resolve().is_relative_to(tmp):
            raise ValueError('Non-disposable fixture path: '+name)
    for conn,path in ((t.fixture.f.company,t.fixture.f.root/'_workspace/company.db'),
                      (t.fixture.f.conn,t.fixture.f.root/'_workspace/harness.db')):
        main=next(row for row in conn.execute('PRAGMA database_list') if row[1]=='main')
        if Path(main[2]).resolve()!=path.resolve():raise ValueError('Fixture DB binding mismatch')
    return {k:str(v) for k,v in paths.items()}


def administrator_scenario(fd, *, output_root=None):
    """One disposable canonical scenario, run ONLY as control UID1001.

    Root does not import/run this repository fixture. The frozen guardian drops
    privileges in a child before exec and retains the other socket endpoint.
    """
    if os.getuid()!=1001 or os.geteuid()!=1001:
        raise ValueError('Canonical fixture must run as control UID1001, never root')
    t=local_tests.LocalContextDeliveryTests('test_real_context_package_sandbox_receipt_evidence_gate')
    try:
        t.setUp()
        locations=fixture_locations(t)
        with socket.socket(fileno=fd) as sock:
            delivery=DedicatedWorkerDelivery.connect(t.delivery(),sock)
            result=t.dispatch(delivery);report=t.report()
            verdict=gate.evaluate(t.fixture.f.conn,t.tid,t.root)
            if (result.outcome!='TEST_PASS' or not report.get('worker_cleanup',{}).get('verified')
                    or report['worker_cleanup']['worker_uid']!=996 or verdict.ok
                    or 'test' in verdict.evidence or 'review' in verdict.evidence):
                raise ValueError('Actual Worker test or unchanged Gate denial not established: '+json.dumps(report))
            import uuid
            trace=(Path(output_root) if output_root else
                   Path(__file__).resolve().parents[1]/'_workspace/mvp-canonical-worker')/('uid996-'+uuid.uuid4().hex)
            trace.mkdir(parents=True)
            data={'scope':'ACTUAL_UID996_DISPOSABLE_CANONICAL_TEST_NOT_PRODUCTION',
                  'report':report,'fixture_locations':locations,
                  'gate':{'ok':verdict.ok,'evidence':verdict.evidence,'reasons':verdict.reasons},
                  'actual_ai_calls':0,'canonical_launcher':'DEVELOPMENT_TRANSPORT_ONLY_NOT_INSTALLED',
                  'credential_isolation':'NOT_PROVEN','full_six_case_verdict':'NOT_REEVALUATED'}
            with (trace/'trace.json').open('x') as f:json.dump(data,f,indent=2)
            print(json.dumps({'trace':str(trace/'trace.json'),'task_id':t.tid,'claim_id':report['claim_id'],
                'execution_unit_id':report['execution_unit_id'],'run_id':report['run_id'],
                'context_id':report['context_delivery']['context_id'],'status':report['status'],
                'worker_uid':report['worker_cleanup']['worker_uid'],'gate':'DENY',
                'evidence_events':[dict(r) for r in t.fixture.f.conn.execute(
                    "SELECT detail FROM events WHERE task_id=? AND source='verification' AND tool='execution.result'",(t.tid,))]}),flush=True)
    finally:t.doCleanups()
