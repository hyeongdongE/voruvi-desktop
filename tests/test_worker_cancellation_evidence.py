"""Cancellation proof adversarial tests. Synthetic records are NOT UID996 proof."""
import copy
import os
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch
from deploy.authority import validate_worker_isolation as validation

UNIT = "ai-worker-validation-" + "c" * 32 + ".service"
CG = "/system.slice/" + UNIT


def fixture():
    def process(pid,parent,session,inner,namespace):
        return {"pid":pid,"parent_pid":parent,"session_id":session,"start_ticks":pid*10,
            "state":"S","uids":[996]*4,"ns_pids":[pid,inner],"pid_namespace":namespace,"cgroup":CG}
    main=process(100,1,100,100,"pid:[7]")
    parent=process(101,100,100,4,"pid:[8]")
    child=process(102,101,102,5,"pid:[8]")
    processes=[main,parent,child]
    state={"Id":UNIT,"LoadState":"loaded","ActiveState":"active","SubState":"running","MainPID":"100",
           "ControlGroup":CG,"InvocationID":"a"*32,"Result":"success"}
    def marker(p,ppid,sid):
        return {"ns_pid":p['ns_pids'][-1],"parent_ns_pid":ppid,"session_id":sid,
                "start_ticks":p['start_ticks'],"pid_namespace":p['pid_namespace']}
    group={"path":"/sys/fs/cgroup"+CG,"status":"POPULATED","populated":1,"directory_identity":[29,55],"pids":[100,101,102]}
    proof={"schema_version":2,"unit":UNIT,"stage":"OBSERVED_BEFORE_CLEANUP","outcome":"UNKNOWN",
        "witness_method":"LINUX_PIDFD_AND_CGROUP_V2",
        "observer":{"pid":999,"uids":[0]*4,"cgroup":"/observer-outside-unit"},
        "before":{"recorded_ns":10,"systemd":state,"cgroup":group,"processes":processes,
          "main":main,"parent":parent,"detached_child":child,"boot_id":"TEST_BOOT",
          "parent_marker":marker(parent,1,0),"child_marker":marker(child,4,5)},
        "request_revalidation":{"recorded_ns":15,"systemd":copy.deepcopy(state),"processes":copy.deepcopy(processes)},
        "stop_request":{"unit":UNIT,"action":"stop","invocation_id":"a"*32,"submitted_ns":20,
          "finished_ns":30,"acknowledged":True,"status":"ACKNOWLEDGED","returncode":0},
        "after":{"recorded_ns":40,"boot_id":"TEST_BOOT",
          "systemd":dict(state,MainPID="0",ActiveState="inactive",SubState="dead"),
          "cgroup":dict(group,status="EMPTY",populated=0,pids=[]),
          "processes":[{"pid":p['pid'],"start_ticks":p['start_ticks'],"pidfd_exited":True,
                         "post_identity":None,"pid_reused":False} for p in processes]}}
    return proof


class CancellationEvidenceTests(unittest.TestCase):
    def verified(self,proof):
        return validation.cancellation_verified(proof,expected_unit=UNIT)

    def test_client_zero_and_nonzero_need_the_same_complete_exit_proof(self):
        for code in (0,-15,1):
            self.assertTrue(validation.check_case('cancel_detached',code,None,True,'success',
                cancellation=fixture(),expected_unit=UNIT))
        for code in (0,1):
            self.assertFalse(validation.check_case('cancel_detached',code,None,True,'success'))

    def test_requested_alone_and_legacy_observation_do_not_pass(self):
        old={'cancel_requested':True,'returncode':0,'unit_result':'success','cgroup_empty_or_removed':True}
        self.assertFalse(self.verified(old))
        self.assertFalse(self.verified(None))

    def test_worker_self_report_is_not_independent_kernel_controller_proof(self):
        p=fixture();p['observer']['uids']=[996]*4;self.assertFalse(self.verified(p))
        p=fixture();p['observer']['pid']=101;self.assertFalse(self.verified(p))
        p=fixture();p['observer']['cgroup']=CG;self.assertFalse(self.verified(p))
        p=fixture();p['witness_method']='STDOUT_ONLY';self.assertFalse(self.verified(p))

    def test_stop_failed_or_timed_out_even_if_final_cleanup_succeeded(self):
        for status in ('FAILED','TIMEOUT','UNKNOWN'):
            p=fixture();p['stop_request'].update(status=status,acknowledged=False)
            self.assertFalse(self.verified(p))

    def test_systemctl_stop_failure_and_timeout_are_persisted_not_suppressed(self):
        for exc,status in ((subprocess.CalledProcessError(1,['systemctl','stop',UNIT]),'FAILED'),
                           (subprocess.TimeoutExpired(['systemctl','stop',UNIT],5),'TIMEOUT')):
            p=fixture()
            with patch.object(validation,'_unit_state',return_value=p['before']['systemd']), \
                 patch.object(validation,'_pidfd_ready',return_value=False), \
                 patch.object(validation,'_process_identity',side_effect=p['before']['processes']), \
                 patch.object(validation,'_control',side_effect=exc):
                validation.request_cancellation(p,{100:10,101:11,102:12})
            self.assertFalse(p['stop_request']['acknowledged']);self.assertEqual(p['stop_request']['status'],status)

    def test_no_stop_after_pidfd_exit_or_membership_race(self):
        for race in ('pidfd_exit','membership'):
            p=fixture();live=copy.deepcopy(p['before']['processes'])
            if race=='membership':live[-1]['cgroup']='/other-unit'
            with patch.object(validation,'_unit_state',return_value=p['before']['systemd']), \
                 patch.object(validation,'_pidfd_ready',return_value=race=='pidfd_exit'), \
                 patch.object(validation,'_process_identity',side_effect=live), \
                 patch.object(validation,'_control') as stop:
                with self.assertRaises(ValueError):validation.request_cancellation(p,{100:10,101:11,102:12})
            stop.assert_not_called()

    def test_closed_pidfd_is_not_silently_treated_as_an_exit_witness(self):
        fd=os.pidfd_open(os.getpid());os.close(fd)
        with self.assertRaisesRegex(ValueError,'descriptor'):validation._pidfd_ready(fd)

    def test_missing_witnesses_or_stage_fail_closed(self):
        for key in ('before','after','stop_request','request_revalidation'):
            p=fixture();p.pop(key);self.assertFalse(self.verified(p))
        p=fixture();p['stage']='JANITOR_CLEANED';self.assertFalse(self.verified(p))
        for key in ('parent_marker','child_marker','main','processes','boot_id'):
            p=fixture();p['before'].pop(key);self.assertFalse(self.verified(p))

    def test_live_main_parent_or_child_and_populated_cgroup_fail(self):
        for i in range(3):
            p=fixture();p['after']['processes'][i]['pidfd_exited']=False;self.assertFalse(self.verified(p))
        p=fixture();p['after']['cgroup'].update(status='POPULATED',populated=1,pids=[102]);self.assertFalse(self.verified(p))
        p=fixture();p['after']['systemd']['MainPID']='100';self.assertFalse(self.verified(p))

    def test_pid_reuse_requires_old_pidfd_exit_and_never_signals_new_pid(self):
        p=fixture();end=p['after']['processes'][2]
        end.update(pid_reused=True,post_identity=dict(p['before']['detached_child'],start_ticks=999999,state='R',cgroup='/other'))
        with patch.object(validation.os,'kill',side_effect=AssertionError('Never signal reported PIDs')):
            self.assertTrue(self.verified(p))
        end['pidfd_exited']=False;self.assertFalse(self.verified(p))

    def test_contradictory_ready_fd_but_same_live_process_is_not_accepted(self):
        p=fixture();p['after']['processes'][2]['post_identity']=dict(p['before']['detached_child'],state='R')
        self.assertFalse(self.verified(p))

    def test_other_unit_invocation_group_uid_or_boot_rejected(self):
        for obj,key,value in (('stop_request','unit','ai-company-web.service'),
                              ('stop_request','invocation_id','b'*32),('after','boot_id','other')):
            p=fixture();p[obj][key]=value;self.assertFalse(self.verified(p))
        p=fixture();p['before']['processes'][0]['uids']=[0]*4;self.assertFalse(self.verified(p))
        p=fixture();p['after']['cgroup']['path']='/sys/fs/cgroup/other';self.assertFalse(self.verified(p))
        p=fixture();p['after']['systemd']['InvocationID']='b'*32;self.assertFalse(self.verified(p))

    def test_missing_or_non_detached_marker_and_parent_relationship_rejected(self):
        p=fixture();p['before']['child_marker']['session_id']=4;self.assertFalse(self.verified(p))
        p=fixture();p['before']['child_marker']['start_ticks']+=1;self.assertFalse(self.verified(p))
        p=fixture();p['before']['child_marker']['parent_ns_pid']=9;self.assertFalse(self.verified(p))

    def test_cgroup_removed_is_positive_evidence_but_replaced_or_unknown_is_not(self):
        p=fixture();p['after']['cgroup']={'path':'/sys/fs/cgroup'+CG,'status':'REMOVED','pids':[]}
        self.assertTrue(self.verified(p))
        p=fixture();p['after']['cgroup']['directory_identity']=[29,99];self.assertFalse(self.verified(p))
        p=fixture();p['after']['cgroup']['status']='UNKNOWN';self.assertFalse(self.verified(p))

    def test_explicit_unloaded_unit_is_distinct_from_unavailable_manager(self):
        p=fixture();p['after']['systemd'].update(LoadState='not-found',MainPID='0',ControlGroup='',InvocationID='')
        self.assertTrue(self.verified(p))
        p['after']['systemd']={};self.assertFalse(self.verified(p))

    def test_normal_completion_counts_or_natural_exit_cannot_be_cancellation(self):
        counts={'tests':1,'skipped':0,'failures':0,'errors':0}
        self.assertFalse(validation.check_case('cancel_detached',0,counts,True,'success',cancellation=fixture(),expected_unit=UNIT))
        p=fixture();p['request_revalidation']['systemd']['ActiveState']='inactive';self.assertFalse(self.verified(p))
        with patch.object(validation,'_unit_state',return_value=dict(p['before']['systemd'],ActiveState='inactive')), \
             patch.object(validation,'_control') as stop:
            with self.assertRaisesRegex(ValueError,'raced'):validation.request_cancellation(p,{})
        stop.assert_not_called()

    def test_prior_five_verdicts_are_unchanged(self):
        good={'tests':1,'skipped':0,'failures':0,'errors':0}
        bad=dict(good,failures=1);empty=dict(good,tests=0)
        for args in [('pass',0,good,False,'success'),('failure',1,bad,False,'exit-code'),
                     ('empty',1,empty,False,'exit-code'),('timeout',1,None,False,'timeout'),('memory',1,None,False,'oom-kill')]:
            self.assertTrue(validation.check_case(*args))
        for case in ('timeout','memory'):
            self.assertFalse(validation.check_case(case,1,None,False,'exit-code'))

    def test_cancel_only_plan_cannot_claim_full_six_pass(self):
        p=validation.validate(cases=('cancel_detached',))
        self.assertEqual(p['actual_worker_tests'],'NOT_RUN');self.assertEqual(p['full_six_case_verdict'],'NOT_REEVALUATED')
        self.assertEqual(p['cases'],['cancel_detached'])

    def test_real_development_uid_pidfd_tracks_process_exit(self):
        proc=subprocess.Popen(['/usr/bin/python3','-I','-c','import time;time.sleep(20)'],
            stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
            env={'PATH':'/usr/bin:/bin','HOME':'/nonexistent'})
        fd=None
        try:
            identity=validation._process_identity(proc.pid);self.assertEqual(identity['uids'][0],os.getuid())
            fd=os.pidfd_open(proc.pid);self.assertFalse(validation._pidfd_ready(fd))
            proc.terminate();proc.wait(timeout=5);self.assertTrue(validation._pidfd_ready(fd))
        finally:
            if proc.poll() is None:proc.kill();proc.wait()
            if fd is not None:os.close(fd)
