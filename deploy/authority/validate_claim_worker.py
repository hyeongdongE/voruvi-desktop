"""Administrator-only ONE canonical development scenario, no service activation.

Default PLAN_ONLY. Freeze/hash-check this file before root --run. It freezes
only pinned stdlib transport/runtime files, then starts the disposable canonical
fixture as UID1001. Root never imports mutable repository code. No sudoers,
listener, Provider, credentials, baseline, operational dispatcher or deployment.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import pwd
import resource
import re
import select
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import time

ROOT=Path('/srv/ai-company/repo')
# Updated only after source/regression verification; never inferred at runtime.
PINS = {
    'harness/__init__.py':'c11db6614147cba233edd4f7e2ff95b2dcd9063ef2d9eec130c363d442488dba',
    'harness/verification_sandbox.py':'6d3f2c15f0f2e0daf1b3c4ba37605c5c9b385b469d2ee50453e934dde87e4c35',
    'harness/verification_test_runner.py':'69870d8448e5ca71f32681b7a8d0f15c66079d733453ff67fd412bed3e5e7884',
    'harness/worker_channel.py':'98af0949bba1ad86de7aee1e4dc70ca40ec9034f089aef90cebd3453726d1f7f',
    'deploy/authority/worker_profile.py':'61b471b5069333fc6b3ddee0801ec251e39bdac814aaa1b44f429909da7fc1f8',
    'deploy/authority/validate_worker_isolation.py':'955575d1f07aae770ea38d1dd2b6507fa693686f419bfd8c23af04431ac05c58',
    'deploy/authority/launch_client.py':'44ff2e0306b8acc2e8201b746891186ddaae3082addb45f4ee405b9c4e20305f',
    'deploy/authority/worker_launcher_entry.py':'b1b60ea19fdc0c3b190994e20b12a1ccf9bf2082389b1423fab873a2389ec732',
}
FIXTURE_MANIFEST_SHA256 = 'aae2e1eac318099d39e8f0a7aa171555f9e2c25cc69f0cc79c59d6b43e9086f9'


class GuardianStopped(BaseException):
    """Cooperative outer timeout/cancel; unwinds sandbox finally, never PASS."""


def freeze_fixture(base):
    path=ROOT/'deploy/authority/claim_fixture_sources.json'
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
        info=os.fstat(f.fileno());body=f.read(131073)
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or len(body)>131072
            or hashlib.sha256(body).hexdigest()!=FIXTURE_MANIFEST_SHA256):
        raise ValueError('Reviewed fixture manifest mismatch')
    value=json.loads(body)
    if set(value)!={'schema_version','files'} or value['schema_version']!=1 or not 0<len(value['files'])<=512:
        raise ValueError('Bounded explicit fixture code list required')
    target=base/'fixture-code';target.mkdir(mode=0o755);total=0
    for relative,expected in value['files'].items():
        rel=Path(relative)
        if rel.is_absolute() or '..' in rel.parts or str(rel)!=relative or rel.suffix!='.py':
            raise ValueError('Only explicit relative Python fixture sources')
        with os.fdopen(os.open(ROOT/rel,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
            info=os.fstat(f.fileno());data=f.read(1048577)
        total+=len(data)
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or len(data)>1048576 or total>16777216
                or hashlib.sha256(data).hexdigest()!=expected):
            raise ValueError('Fixture code changed: '+relative)
        dest=target/rel;dest.parent.mkdir(parents=True,exist_ok=True)
        for parent in dest.relative_to(target).parents:(target/parent).chmod(0o755)
        with dest.open('xb') as f:f.write(data)
        dest.chmod(0o444)
    return target


def fixture_command(base, code, *, _development=False, info_fd=None):
    """Read-only frozen Python; no live /srv,/home,/run or service sockets."""
    # Root guardian and CP must share a USER namespace: otherwise Root UID0 is
    # translated to overflow UID65534 in SCM_CREDENTIALS, which must NOT be
    # accepted as authenticated Root. Root bwrap sets up mount/PID/net isolation;
    # the fixed setpriv binary drops to1001 before any fixture Python executes.
    namespaces=(['--unshare-all','--unshare-user','--disable-userns','--assert-userns-disabled']
                if _development else ['--unshare-pid','--unshare-net','--unshare-ipc','--unshare-uts'])
    args=['/usr/bin/bwrap',*namespaces,
          '--die-with-parent','--new-session','--cap-drop','ALL']
    if info_fd is not None:args.extend(['--info-fd',str(info_fd)])
    if not _development:
        for cap in ('CAP_SETUID','CAP_SETGID','CAP_SETPCAP'):args.extend(['--cap-add',cap])
    args.extend(['--clearenv',
          '--setenv','PATH','/usr/bin:/bin','--setenv','HOME','/nonexistent',
          '--setenv','LANG','C.UTF-8','--setenv','GIT_CONFIG_NOSYSTEM','1',
          '--setenv','GIT_CONFIG_GLOBAL','/dev/null','--setenv','GIT_TERMINAL_PROMPT','0',
          # Explicit PRIVATE parents before child mounts. Implicit parents can
          # inherit Root's restrictive umask and become untraversable to1001.
          '--perms','0755','--dir','/usr','--perms','0755','--dir','/lib64',
          '--proc','/proc','--dev','/dev','--size','134217728','--perms','1777','--tmpfs','/tmp'])
    for origin,destination in (('/usr/bin','/usr/bin'),('/usr/lib','/usr/lib'),
            ('/lib64/ld-linux-x86-64.so.2','/lib64/ld-linux-x86-64.so.2'),
            (str(base/'fixture-code'),'/fixture-code')):
        args.extend(['--ro-bind',origin,destination])
    args.extend(['--symlink','usr/lib','/lib','--symlink','usr/bin','/bin',
                 '--bind',str(base/'fixture-results'),'/results','--chdir','/fixture-code',
                 '--remount-ro','/','--'])
    if not _development:
        args.extend(['/usr/bin/setpriv','--reuid=1001','--regid=1001','--clear-groups',
                     '--bounding-set=-all','--inh-caps=-all','--ambient-caps=-all','--no-new-privs'])
    return args+['/usr/bin/python3.12','-I','-S','-B','-c',code]


def observe_fixture(proc, info):
    """Anchor bwrap's reported namespace init, not a claimed fixture PASS.

    Missing/late evidence stays UNKNOWN. PID namespace init exit is a kernel
    containment witness; main bwrap exit alone is NOT a descendant witness.
    """
    proof={'status':'UNKNOWN','method':'PIDFD_PRIVATE_PID_NAMESPACE_INIT'};handles=[]
    try:
        deadline=time.monotonic()+5
        while True:
            raw=os.pread(info.fileno(),4097,0)
            if len(raw)>4096:raise ValueError('Bwrap info exceeds bound')
            try:value=json.loads(raw)
            except (ValueError,UnicodeError):value=None
            if value is not None:break
            if proc.poll() is not None or time.monotonic()>=deadline:
                raise ValueError('No live namespace-init witness')
            time.sleep(.01)
        pid=value['child-pid']
        if type(pid) is not int or pid<=1 or pid==proc.pid:raise ValueError('Invalid namespace PID')
        # Open first, then recheck identity. Never signal an unanchored PID.
        handle=os.pidfd_open(pid);handles.append(handle)
        status=dict(line.split(':',1) for line in Path(f'/proc/{pid}/status').read_text().splitlines() if ':' in line)
        namespace=os.readlink(f'/proc/{pid}/ns/pid')
        ticks=Path(f'/proc/{pid}/stat').read_text().rsplit(')',1)[1].split()[19]
        if (int(status['PPid'])!=proc.pid or status['NSpid'].split()[-1]!='1'
                or namespace==os.readlink('/proc/self/ns/pid') or select.select([handle],[],[],0)[0]):
            raise ValueError('Private child namespace init not anchored')
        proof.update(status='OBSERVED',pid=pid,start_ticks=ticks,pid_namespace=namespace)
    except (OSError,ValueError,KeyError,TypeError) as exc:
        proof['error_type']=type(exc).__name__
        for handle in handles:os.close(handle)
        handles=[]
    except BaseException:
        for handle in handles:os.close(handle)
        raise
    return proof,handles


def stop_fixture(proc, witness=None):
    """Bounded teardown of only the new bwrap fixture session/PID namespace."""
    proof,handles=witness or ({'status':'UNKNOWN'},[])
    record={'pid':proc.pid,'main_exited':False,'status':'UNKNOWN','descendants':'UNKNOWN',
            'namespace_witness':dict(proof)}
    try:
        if proc.poll() is None:
            try:os.killpg(proc.pid,signal.SIGTERM)
            except ProcessLookupError:pass
            try:proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                try:os.killpg(proc.pid,signal.SIGKILL)
                except ProcessLookupError:pass
                proc.wait(timeout=5)
        exited=proc.poll() is not None
        record.update(main_exited=exited)
        if exited and handles and proof['status']=='OBSERVED':
            ready=select.select(handles,[],[],3)[0]
            record['namespace_init_pidfd_exited']=len(ready)==len(handles)
            if record['namespace_init_pidfd_exited']:
                record.update(status='EXITED',descendants='VERIFIED_NAMESPACE_TERMINATED')
    except (OSError,subprocess.SubprocessError) as exc:
        record['error_type']=type(exc).__name__
    finally:
        for handle in handles:os.close(handle)
    return record


def safe_detail(value):
    value=re.sub(r'/(?:root|home)/[^\s\"\']+', '<private-path>',str(value))
    value=re.sub(r'(?i)(bearer\s+|(?:token|password|api_key|secret)\s*[=:]\s*)[^\s\"\']+',r'\1<redacted>',value)
    return value


def capture_output(stream):
    """Bounded head+tail on EVERY outcome, including original Python stderr."""
    size=os.fstat(stream.fileno()).st_size
    head=os.pread(stream.fileno(),min(size,65536),0)
    tail=os.pread(stream.fileno(),min(max(size-65536,0),65536),max(65536,size-65536))
    text=safe_detail((head+(b'\n<output truncated>\n' if size>131072 else b'')+tail).decode('utf-8','replace'))
    return {'bytes':size,'truncated':size>131072,'text':text}


def freeze(base):
    if not PINS:raise ValueError('Reviewed runtime pins not supplied; fail closed')
    for relative,expected in PINS.items():
        source=ROOT/relative
        with os.fdopen(os.open(source,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
            info=os.fstat(f.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or not 0<info.st_size<=131072:
                raise ValueError('Invalid bounded frozen source')
            body=f.read(131073)
        if hashlib.sha256(body).hexdigest()!=expected:
            raise ValueError('Source changed: '+relative+'; require fresh fixed pins')
        target=base/relative;target.parent.mkdir(parents=True,exist_ok=True)
        for parent in target.relative_to(base).parents:
            (base/parent).chmod(0o755)  # Only this new Root-owned bundle.
        with target.open('xb') as f:f.write(body)
        target.chmod(0o555)
    # These packages were namespace packages in the repository. Root must not
    # merge their imports with another installed package outside this bundle.
    for name in ('deploy/__init__.py','deploy/authority/__init__.py'):
        target=base/name
        with target.open('xb') as f:f.write(b'"""Frozen development transport only."""\n')
        target.chmod(0o555)


def validate(*,run=False):
    if not run:return {'status':'PLAN_ONLY','actual_uid996_claim_context':'NOT_RUN',
                       'production_launcher':'NOT_INSTALLED_NOT_ENABLED','actual_ai_calls':0}
    if os.getuid()!=0 or os.geteuid()!=0:
        raise ValueError('Separate administrator execution required; no privilege workaround')
    w=pwd.getpwnam('aicompany-worker');c=pwd.getpwnam('aicompany')
    if (w.pw_uid,w.pw_gid,c.pw_uid,c.pw_gid)!=(996,988,1001,1001):
        raise ValueError('OS identities differ; stop without changing accounts')
    base=Path(tempfile.mkdtemp(prefix='ai-canonical-worker-',dir='/run'));base.chmod(0o755)
    freeze(base)
    freeze_fixture(base)
    results=base/'fixture-results';results.mkdir(mode=0o700);os.chown(results,1001,1001)
    # The new Root-owned bundle is the sole non-stdlib import root in guardian.
    sys.path.insert(0,str(base))
    from harness.worker_channel import serve_once
    from deploy.authority.launch_client import _root_owned_executable
    for executable in ('/usr/bin/bwrap','/usr/bin/setpriv','/usr/bin/python3.12'):
        _root_owned_executable(Path(executable))
    spool=base/'jobs';spool.mkdir(mode=0o755)
    # SO_PASSCRED records each sender after setuid; socket creation credentials
    # would misleadingly say root for both endpoints. No network listener.
    parent,child=socket.socketpair(socket.AF_UNIX,socket.SOCK_SEQPACKET)
    parent.setsockopt(socket.SOL_SOCKET,socket.SO_PASSCRED,1)
    child.setsockopt(socket.SOL_SOCKET,socket.SO_PASSCRED,1)
    user_ns=os.readlink('/proc/self/ns/user')
    code=("import os,sys;print('FIXTURE_STAGE=PYTHON_STARTED',file=sys.stderr,flush=True);"
          "assert os.getuid()==os.geteuid()==1001 and os.getgid()==1001 and not os.getgroups();"
          f"assert os.readlink('/proc/self/ns/user')=={user_ns!r};"
          "assert int(next(l.split(':')[1].strip() for l in open('/proc/self/status') if l.startswith('CapEff:')),16)==0;"
          "assert os.stat('/tmp').st_mode & 0o7777 == 0o1777 and os.access('/tmp',os.W_OK);"
          "fd=os.dup(0);null=os.open('/dev/null',os.O_RDONLY);os.dup2(null,0);os.close(null);"
          "assert not any(os.path.exists(p) for p in ('/srv','/home','/run'));"
          "print('FIXTURE_STAGE=IDENTITY_AND_IPC_FD_READY',file=sys.stderr,flush=True);"
          "sys.path.insert(0,'/fixture-code');"
          "from tests.test_worker_claim_context import administrator_scenario;"
          "print('FIXTURE_STAGE=IMPORT_READY',file=sys.stderr,flush=True);"
          "administrator_scenario(fd,output_root='/results')")
    output_file=tempfile.TemporaryFile();error_file=tempfile.TemporaryFile();info_file=tempfile.TemporaryFile()
    def child_limits():
        # Includes the disposable canonical SQLite stores, not just stdout.
        resource.setrlimit(resource.RLIMIT_FSIZE,(33554432,33554432))
        resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    proc=None;witness=None;diagnostics={};result={'status':'FAIL','artifact_directory':str(base),'actual_ai_calls':0,
        'production_launcher':'NOT_INSTALLED_NOT_ENABLED','credential_isolation':'NOT_PROVEN',
        'full_six_case_verdict':'NOT_REEVALUATED','fixture_manifest_sha256':FIXTURE_MANIFEST_SHA256,
        'fixture_isolation':'FROZEN_READ_ONLY_CODE_NO_HOST_STORES_PRIVATE_PID_NET_TMP'}
    interrupted=False
    def stop(signum, frame):
        nonlocal interrupted
        if interrupted:return  # Allow the bounded finally cleanup to finish.
        interrupted=True;signal.alarm(0)
        raise GuardianStopped('Signal/deadline '+str(signum))
    previous={s:signal.signal(s,stop) for s in (signal.SIGTERM,signal.SIGINT,signal.SIGALRM)}
    signal.alarm(150)
    try:
        proc=subprocess.Popen(fixture_command(base,code,info_fd=info_file.fileno()),cwd='/',
            user=0,group=0,extra_groups=[],stdin=child,
            stdout=output_file,stderr=error_file,pass_fds=(info_file.fileno(),),
            start_new_session=True,preexec_fn=child_limits,
            env={'PATH':'/usr/bin:/bin','HOME':'/nonexistent','LANG':'C.UTF-8'})
        child.close()
        witness=observe_fixture(proc,info_file)
        report=serve_once(parent,runtime=base/'harness',spool=spool,_diagnostics=diagnostics)
        proc.wait(timeout=20)
        result.update(worker=report)
        if (proc.returncode==0 and report['status']=='PASS'
                and report.get('worker_cleanup',{}).get('verified')
                and report['worker_cleanup']['worker_uid']==996):
            result['status']='PASS'
    except BaseException as exc:
        result['status']='UNKNOWN' if diagnostics.get('unit') else 'BLOCKED'
        result['failure']={'type':type(exc).__name__,'detail':safe_detail(exc)[:1000]}
    finally:
        signal.alarm(0);parent.close();child.close()
        result['fixture_cleanup']=stop_fixture(proc,witness) if proc is not None else {'main_exited':True,'status':'NOT_STARTED','descendants':'NOT_STARTED'}
        result['guardian_diagnostics']=diagnostics
        result['fixture_process_exited']=result['fixture_cleanup']['main_exited']
        result['control_exit']=proc.returncode if proc is not None else None
        # Collect BEFORE closing anonymous files, also after guardian/IPC errors.
        result['fixture_stdout']=capture_output(output_file)
        result['fixture_stderr']=capture_output(error_file)
        result['control_fixture_output']=result['fixture_stdout']['text']
        result['fixture_bwrap_info']=capture_output(info_file)
        result['worker_unit_state']=('PREPARED_OR_STARTED' if diagnostics.get('unit') else
                                    'NOT_REQUESTED' if diagnostics.get('phase') in
                                    ('AWAITING_REQUEST','REQUEST_VALIDATED','LEASE_CHECK') else 'UNKNOWN')
        stages=re.findall(r'^FIXTURE_STAGE=([A-Z_]+)$',result['fixture_stderr']['text'],re.M)
        result['fixture_last_stage']=stages[-1] if stages else 'NO_PYTHON_MARKER'
        result['failure_origin_hint']=('EXEC_START_FAILED' if proc is None else
            'PRE_PYTHON_BWRAP_OR_SETPRIV' if not stages else 'FIXTURE_OR_IPC')
        # Hints/markers and an ACK are diagnostic data, never Authority/cleanup.
        if (not result['fixture_process_exited'] or
                result['fixture_cleanup']['descendants']=='UNKNOWN' or diagnostics.get('unit') and
                not (diagnostics.get('worker_cleanup') or {}).get('verified')):
            result['status']='UNKNOWN'
        if any(result[k]['truncated'] for k in ('fixture_stdout','fixture_stderr','fixture_bwrap_info')):
            result['status']='UNKNOWN';result['output_limit_exceeded']=True
        output_file.close();error_file.close();info_file.close()
        with os.fdopen(os.open(base/'result.json',os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'w') as f:
            json.dump(result,f,indent=2)
        for s,handler in previous.items():signal.signal(s,handler)
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--run',action='store_true')
    result=validate(run=parser.parse_args().run);print(json.dumps(result,indent=2))
    raise SystemExit(0 if result['status'] in ('PASS','PLAN_ONLY') else 1)
