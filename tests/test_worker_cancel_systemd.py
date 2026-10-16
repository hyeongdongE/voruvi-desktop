"""Actual development-UID systemd/pidfd test, explicitly NOT Worker996 proof."""
import json
import os
from pathlib import Path
import selectors
import subprocess
import time
import unittest
import uuid
from unittest.mock import patch

from deploy.authority import validate_worker_isolation as validation
from harness.verification_sandbox import environment


class DevelopmentCancellationTest(unittest.TestCase):
    def test_real_detached_child_stop_and_kernel_exit_witnesses(self):
        self.assertNotEqual(os.getuid(),0,"Run as ordinary developer, never root")
        unit='ai-worker-validation-'+uuid.uuid4().hex+'.service'
        env=environment();handles={};proc=None;proof=None

        def state(name):
            self.assertEqual(name,unit)
            done=subprocess.run(['/usr/bin/systemctl','--user','show',name,*['--property='+k for k in (
                'Id','LoadState','ActiveState','SubState','MainPID','ControlGroup','InvocationID','Result')]],
                env=env,capture_output=True,text=True,timeout=5,check=True)
            return dict(line.split('=',1) for line in done.stdout.splitlines() if '=' in line)

        def control(action,name):
            self.assertEqual((action,name),('stop',unit))
            return subprocess.run(['/usr/bin/systemctl','--user','stop',name],env=env,
                capture_output=True,text=True,timeout=5,check=True)

        command=['/usr/bin/systemd-run','--user','--wait','--pipe','--quiet','--service-type=exec','--unit='+unit]
        for prop in ('MemoryMax=134217728','MemorySwapMax=0','TasksMax=8','CPUQuota=50%',
                     'RuntimeMaxSec=12','TimeoutStopSec=1','KillMode=control-group','NoNewPrivileges=yes'):
            command.append('--property='+prop)
        # Match the existing sandbox runner: verbosity2 prints a partial stderr
        # line before invoking the fixture. Structured stdout must frame itself.
        command += ['/usr/bin/python3','-I','-u','-c',validation.PAYLOADS['cancel_detached']+'\nunittest.main(verbosity=2)\n']
        output=bytearray();selector=selectors.DefaultSelector()
        try:
            proc=subprocess.Popen(command,env=env,cwd='/',stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,stderr=subprocess.STDOUT,close_fds=True)
            selector.register(proc.stdout,selectors.EVENT_READ);deadline=time.monotonic()+8
            markers={}
            while time.monotonic()<deadline and len(markers)<2:
                for key,_ in selector.select(.05):
                    data=os.read(key.fd,4096)
                    if not data:
                        self.fail('Fixture exited before detached readiness: '+output.decode())
                    output.extend(data)
                self.assertLess(len(output),32768)
                for line in bytes(output).split(b'\n')[:-1]:
                    for prefix in (b'CANCEL_PARENT_READY',b'DETACHED_CHILD_READY'):
                        if line.startswith(prefix+b':'):
                            markers[prefix]=json.loads(line.split(b':',1)[1])
            self.assertEqual(len(markers),2,'Missing live fixture process markers')
            group=Path('/sys/fs/cgroup'+state(unit)['ControlGroup'])
            with patch.object(validation,'_unit_state',side_effect=state),patch.object(validation,'_control',side_effect=control):
                proof,handles=validation.prepare_cancellation(unit,group,markers[b'CANCEL_PARENT_READY'],
                    markers[b'DETACHED_CHILD_READY'],expected_uid=os.getuid())
                validation.request_cancellation(proof,handles)
                validation.observe_cancellation(proof,handles)
            proc.wait(timeout=5)
            self.assertTrue(validation.cancellation_verified(proof,expected_unit=unit,
                expected_uid=os.getuid(),expected_group=str(group),expected_observer_uid=os.getuid()),json.dumps(proof))
            self.assertEqual(proof['before']['detached_child']['session_id'],proof['before']['detached_child']['pid'])
            self.assertTrue(all(p['pidfd_exited'] for p in proof['after']['processes']))
            # The actual wait-client code is recorded, not used as cancellation proof.
            root=Path(__file__).resolve().parents[1]
            path=root/'_workspace/mvp-worker-cancellation'/('dev-'+uuid.uuid4().hex)
            path.mkdir(parents=True)
            with (path/'trace.json').open('x') as f:
                json.dump({'scope':'DEVELOPMENT_UID_NOT_WORKER996','actor_uid':os.getuid(),
                    'wait_returncode':proc.returncode,'proof':proof,'actual_ai_calls':0,
                    'normal_task_completion':False,'gate':'NOT_EVALUATED'},f,indent=2)
            print('Development cancellation trace:',path/'trace.json','wait_returncode=',proc.returncode)
        finally:
            selector.close()
            subprocess.run(['/usr/bin/systemctl','--user','stop',unit],env=env,capture_output=True,timeout=5,check=False)
            if proc is not None:
                if proc.poll() is None:proc.kill();proc.wait(timeout=5)
                proc.stdout.close()
            for fd in handles.values():os.close(fd)
