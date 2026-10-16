"""Fixed UID996 transport for the EXISTING deterministic sandbox execution loop.

Staged, NOT installed/enabled. No DB, Provider, shell, authentication or Task
authority here. Only an administrator-started, frozen process can use it. The
canonical control process must retain the live admission/cancellation lease.
"""
from __future__ import annotations

import os
import json
from pathlib import Path
import re
import subprocess
import time

from .validate_worker_isolation import _cgroup_snapshot, _pidfd_ready, _process_identity
from .launch_client import _root_owned_executable

ENV = {'PATH':'/usr/bin:/bin','HOME':'/nonexistent','LANG':'C.UTF-8'}
UNIT = re.compile(r'ai-verification-[0-9a-f]{32}\.service\Z')


class DedicatedProfile:
    """Internal service-manager port; never accepts a caller-supplied command."""
    worker_uid = 996
    worker_gid = 988
    group_prefix = '/system.slice/'
    def __init__(self, runtime):
        if os.getuid() != 0 or os.geteuid() != 0:
            raise ValueError('Administrator-owned frozen transport required; no sudo fallback')
        self.runtime = Path(runtime)
        for name in ('verification_sandbox.py','verification_test_runner.py'):
            _root_owned_executable(self.runtime/name)
        self.unit = None
        self.handles = {}
        self.processes = {}
        self.invocation = None
        self.group = None
        self.last_stop = None

    def command(self, unit, default, env):
        if self.unit is not None or not UNIT.fullmatch(unit):
            raise ValueError('One exact generated unit per profile instance')
        self.unit = unit
        # The shared sandbox constructs source/context arguments; keep only its
        # fixed --worker tail, and substitute the administrator-frozen runtime.
        offset = default.index('--worker')
        tail = default[offset:]
        if len(tail) != 4:
            raise ValueError('Dedicated execution requires a bound Context package')
        # Diagnostic identity survives a guardian SIGKILL/outer hard timeout.
        # PREPARED is not evidence of execution or cleanup. Never overwrite it.
        record=self.runtime.parent/'active-worker-unit.json'
        with os.fdopen(os.open(record,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'w') as f:
            json.dump({'schema_version':1,'unit':unit,'guardian_pid':os.getpid(),
                       'phase':'PREPARED_NOT_EXECUTION_OR_CLEANUP_PROOF','worker_uid':996},f)
            f.flush();os.fsync(f.fileno())
        argv = ['/usr/bin/systemd-run','--wait','--pipe','--quiet','--service-type=exec','--unit='+unit]
        from harness.verification_sandbox import LIMITS
        for prop in ('User=996','Group=988','SupplementaryGroups=',
                f'MemoryMax={LIMITS["memory_bytes"]}','MemorySwapMax=0',f'TasksMax={LIMITS["tasks"]}',
                f'CPUQuota={LIMITS["cpu_percent"]}%',f'RuntimeMaxSec={LIMITS["wall_seconds"]}',
                'TimeoutStopSec=2','KillMode=control-group','OOMPolicy=kill','NoNewPrivileges=yes',
                'PrivateNetwork=yes','PrivateTmp=yes','ProtectHome=yes','ProtectSystem=strict','UMask=0077'):
            argv.append('--property='+prop)
        return argv + ['/usr/bin/python3.12','-I',str(self.runtime/'verification_sandbox.py'),*tail],dict(ENV)

    def control(self, *args):
        if len(args) < 2 or args[1] != self.unit or args[0] not in ('show','stop','is-active','reset-failed'):
            raise ValueError('Only this profile exact-unit controls')
        try:
            done = subprocess.run(['/usr/bin/systemctl',*args],env=ENV,stdin=subprocess.DEVNULL,
                                  capture_output=True,timeout=5)
        except (OSError,subprocess.SubprocessError) as exc:
            if args[0]=='stop':
                self.stop_error=type(exc).__name__
            raise
        if args[0] == 'stop':
            self.last_stop = {'unit':self.unit,'returncode':done.returncode,'at_ns':time.monotonic_ns()}
        return done

    def state(self):
        done = self.control('show',self.unit,*['--property='+name for name in
            ('Id','LoadState','ActiveState','MainPID','InvocationID','ControlGroup')])
        if len(done.stdout) > 16384:
            raise ValueError('Unit observation exceeded bound')
        data = dict(line.split('=',1) for line in done.stdout.decode().splitlines() if '=' in line)
        if data.get('Id') != self.unit or (done.returncode and data.get('LoadState') != 'not-found'):
            raise ValueError('Exact manager identity unavailable')
        return data

    def observe(self, unit):
        if unit != self.unit:
            raise ValueError('Worker unit substitution')
        state = self.state()
        if state.get('LoadState') == 'not-found' or state.get('MainPID') == '0' or state.get('ActiveState')!='active':
            return
        group = '/sys/fs/cgroup' + self.group_prefix + unit
        if state.get('ControlGroup') != self.group_prefix+unit or not re.fullmatch('[0-9a-f]{32}',state.get('InvocationID','')):
            raise ValueError('Worker cgroup/invocation binding mismatch')
        if self.invocation is not None and state['InvocationID'] != self.invocation:
            raise ValueError('Unit restarted during execution')
        self.invocation = state['InvocationID']; self.group = group
        snapshot = _cgroup_snapshot(Path(group))
        identity=snapshot.get('directory_identity')
        if identity is not None:
            if getattr(self,'group_identity',identity)!=identity:
                raise ValueError('Worker cgroup was replaced')
            self.group_identity=identity
        for pid in snapshot['pids']:
            try:
                identity = _process_identity(pid)
                if identity['uids'] != [self.worker_uid]*4 or identity['cgroup'] != self.group_prefix+unit:
                    raise ValueError('Actual Worker UID/cgroup differs')
                key = (pid,identity['start_ticks'])
                if key not in self.handles:
                    fd = os.pidfd_open(pid)
                    if _process_identity(pid)['start_ticks'] != key[1]:
                        os.close(fd)
                        raise ValueError('PID reused while anchoring Worker')
                    self.handles[key] = fd; self.processes[key] = identity
            except FileNotFoundError:
                continue  # A naturally exited member is not an exit witness.

    def finish(self, unit):
        proof = {'unit':unit,'invocation_id':self.invocation,'worker_uid':self.worker_uid,'worker_gid':self.worker_gid,
                 'method':'KERNEL_PIDFD_CGROUP_V2','verified':False,'last_stop':self.last_stop}
        try:
            if unit != self.unit or not self.group or not self.handles:
                raise ValueError('Actual Worker lifetime was not observed')
            if getattr(self,'stop_error',None):
                raise ValueError('Earlier exact-unit stop failed/timed out; no success promotion')
            deadline = time.monotonic()+3
            while True:
                group = _cgroup_snapshot(Path(self.group))
                if group.get('directory_identity',getattr(self,'group_identity',None)) != getattr(self,'group_identity',None):
                    raise ValueError('Cgroup inode changed during teardown')
                exited = [{'pid':key[0],'start_ticks':key[1],'pidfd_exited':_pidfd_ready(fd)}
                          for key,fd in self.handles.items()]
                if all(p['pidfd_exited'] for p in exited) and group['status'] in ('EMPTY','REMOVED'):
                    break
                if time.monotonic() >= deadline:
                    raise ValueError('Worker member/descendant remains or teardown is unknown')
                time.sleep(.02)
            state = self.state()
            gone = state.get('LoadState') == 'not-found' and not state.get('InvocationID') and not state.get('ControlGroup')
            stopped = (state.get('LoadState') == 'loaded' and state.get('ActiveState') in ('inactive','failed')
                       and state.get('InvocationID') == self.invocation)
            if state.get('MainPID') != '0' or not (gone or stopped):
                raise ValueError('Manager does not corroborate exact-unit exit')
            # A janitor nonzero is acceptable only for explicit GC with the
            # independent pidfd/cgroup witnesses above. Never ignore timeout.
            if not self.last_stop or (self.last_stop['returncode'] != 0 and not gone):
                raise ValueError('Exact-unit stop was not acknowledged or demonstrably GC')
            proof.update(verified=True,processes=exited,cgroup=group,systemd=state,
                         observed_processes=list(self.processes.values()))
        except (OSError,ValueError,subprocess.SubprocessError) as exc:
            proof['error_type'] = type(exc).__name__
        finally:
            for fd in self.handles.values(): os.close(fd)
            self.handles.clear()
        self.last_cleanup=proof
        return proof

    def abort(self):
        """Last-resort exact-unit stop after an interrupted execution loop."""
        if self.unit is None:
            return {'verified':False,'reason':'NO_UNIT_WAS_STARTED'}
        try:
            # Preserve whatever kernel witnesses can still be observed. A
            # missing lifetime witness stays UNKNOWN, even after stop succeeds.
            self.observe(self.unit)
        except (OSError,ValueError,subprocess.SubprocessError):
            pass
        try:
            self.control('stop',self.unit)
        except (OSError,ValueError,subprocess.SubprocessError):
            self.stop_error='ABORT_STOP_FAILED'
        return self.finish(self.unit)
