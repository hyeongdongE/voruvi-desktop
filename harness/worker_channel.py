"""One-job local IPC adapter, not another scheduler, Harness or Authority.

No listening socket/service is created. An administrator may provide an inherited
SOCK_SEQPACKET pair to a frozen guardian and the canonical control process for a
development test. Every packet uses Linux SCM_CREDENTIALS (SO_PEERCRED alone is
insufficient after fork/setuid). No command, host path, UID or Provider is input.
Production is NOT enabled by the existence of this module.
"""
from __future__ import annotations

import base64
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import socket
import stat
import struct
import tempfile

from . import verification_sandbox as sandbox

MAX_MESSAGE = 24*1024*1024
CHUNK = 32000


def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()


class Channel:
    def __init__(self, sock, peer_uid):
        if sock.type != socket.SOCK_SEQPACKET or sock.family != socket.AF_UNIX:
            raise ValueError('Inherited local sequenced IPC only')
        self.sock = sock
        self.peer_uid = peer_uid
        sock.setsockopt(socket.SOL_SOCKET,socket.SO_PASSCRED,1)
        sock.settimeout(6)

    def send(self, value):
        body = json.dumps(value,ensure_ascii=False,separators=(',',':')).encode()
        if not 0 < len(body) <= MAX_MESSAGE:
            raise ValueError('Bounded Worker message required')
        for offset in range(0,len(body),CHUNK):
            packet = struct.pack('!II',len(body),offset)+body[offset:offset+CHUNK]
            if self.sock.send(packet) != len(packet):
                raise ValueError('Incomplete sequenced message')

    def receive(self):
        body = bytearray(); total = None
        while total is None or len(body) < total:
            packet,anc,flags,_ = self.sock.recvmsg(CHUNK+8,socket.CMSG_SPACE(struct.calcsize('3i')))
            if not packet:
                raise ValueError('Worker channel disconnected; execution lease lost')
            credentials = [struct.unpack('3i',data) for level,kind,data in anc
                           if level == socket.SOL_SOCKET and kind == socket.SCM_CREDENTIALS and len(data)==12]
            if flags or len(credentials)!=1 or credentials[0][1] != self.peer_uid or len(packet)<=8:
                raise ValueError('Authenticated packet identity/size mismatch')
            length,offset = struct.unpack('!II',packet[:8])
            if not 0 < length <= MAX_MESSAGE or offset != len(body) or total not in (None,length):
                raise ValueError('Worker message order/length mismatch')
            total = length; body.extend(packet[8:])
            if len(body)>total:
                raise ValueError('Worker message exceeds declared length')
        return json.loads(body)


def request(source, package):
    files = {}; total = 0
    source = Path(source)
    if source.is_symlink():
        raise ValueError('Snapshot root cannot be a link')
    for current,dirs,names in os.walk(source,followlinks=False):
        if any((Path(current)/name).is_symlink() for name in dirs):
            raise ValueError('Snapshot directory link')
        for name in names:
            path = Path(current)/name
            with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
                info = os.fstat(f.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or info.st_size>1048576:
                    raise ValueError('Bounded regular committed files only')
                data = f.read(1048577)
            total += len(data)
            if total>16777216 or len(files)>=1000:
                raise ValueError('Snapshot exceeds fixed profile limits')
            files[path.relative_to(source).as_posix()] = base64.b64encode(data).decode('ascii')
    value = {'schema_version':1,'profile':sandbox.PROFILE_ID,'package':package,'files':files}
    value['request_sha256'] = digest(value)
    validate_request(value)
    return value


def validate_request(value):
    if (set(value) != {'schema_version','profile','package','files','request_sha256'}
            or value['schema_version']!=1 or value['profile']!=sandbox.PROFILE_ID):
        raise ValueError('One fixed deterministic profile only; no argv/host path/Provider')
    unsigned = {k:v for k,v in value.items() if k!='request_sha256'}
    if digest(unsigned) != value['request_sha256']:
        raise ValueError('Request integrity mismatch')
    p = value['package']; raw = {k:v for k,v in p.items() if k!='package_sha256'}
    if (digest(raw)!=p['package_sha256'] or hashlib.sha256(p['context'].encode()).hexdigest()!=p['context_sha256']
            or p['permissions'] != {'profile':sandbox.profile_definition(),'source':'READ_ONLY',
                'network':False,'provider':None,'arbitrary_commands':False}
            or not p['execution_id'].startswith('ec_') or not p['execution_unit_id']
            or type(p['task_id']) is not int or type(p['project_id']) is not int
            or p['contract_task_id'] != p['task_id'] or type(p['contract_version']) is not int
            or p['contract_version']<=0 or not p['contract_series_task_id']
            or not p['scope_id'] or not p['contract_hash'] or not p['target_commit']):
        raise ValueError('Exact Context/Task/Claim/profile binding required')
    now = datetime.now(timezone.utc)
    if not datetime.fromisoformat(p['issued_at']) <= now < datetime.fromisoformat(p['expires_at']):
        raise ValueError('Context lease expired or not yet valid')
    if (datetime.fromisoformat(p['expires_at'])-datetime.fromisoformat(p['issued_at'])).total_seconds()>120:
        raise ValueError('Context lease exceeds fixed maximum')
    encoded = json.dumps(p).encode()
    if len(encoded)>131072 or not isinstance(value['files'],dict) or not 0<len(value['files'])<=1000:
        raise ValueError('Context/source exceeds fixed profile limits')
    fp = hashlib.sha256(); total = 0; files = {}
    for name,encoded in sorted(value['files'].items()):
        path = PurePosixPath(name)
        if (not name or path.is_absolute() or '..' in path.parts or str(path)!=name or '\\' in name
                or path.parts[0] in ('.git','_workspace','.claude','.codex') or len(name)>1024):
            raise ValueError('Unsafe snapshot relative path')
        data = base64.b64decode(encoded,validate=True); total+=len(data)
        if len(data)>1048576 or total>16777216:
            raise ValueError('Snapshot byte budget exceeded')
        fp.update(name.encode());fp.update(b'\0');fp.update(hashlib.sha256(data).digest());fp.update(b'\n')
        files[name] = data
    if fp.hexdigest()!=p['project_source_fingerprint'] or not any(n.startswith('tests/') for n in files):
        raise ValueError('Approved Commit snapshot fingerprint mismatch')
    return files


class WorkerChannel:
    """Authenticated one-execution transport; no root helper discovery/fallback."""
    def __init__(self, sock):
        self.channel = Channel(sock,0)
        self.used = False
        # Trusted local policy, never supplied by the message or customer.
        # DEV tests may explicitly override it; administrator execution does not.
        self.expected_worker = (996,988)

    def run(self, source, *, cancelled, context_file, context_hash, validate_context):
        if self.used:
            raise ValueError('Worker channel/Claim cannot be reused after restart')
        self.used = True
        validate_context()
        package = json.loads(Path(context_file).read_text())
        if package['package_sha256']!=context_hash:
            raise ValueError('Context hash substitution')
        value = request(source,package)
        try:
            return self.exchange(value,context_hash,cancelled,validate_context)
        except (OSError,ValueError,KeyError,TypeError) as exc:
            # Once delivery may have begun, loss of the privileged witness is
            # NOT proof of teardown/refund. Existing Harness holds UNKNOWN.
            return {'status':'UNKNOWN','unit':None,'output':'','context_receipt':None,
                    'worker_request_sha256':value['request_sha256'],
                    'reason':'Worker transport evidence unavailable: '+type(exc).__name__,
                    'execution_trust':'UNATTESTED_CUSTOMER_RUNNER','normal_task_completion':False}

    def exchange(self,value,context_hash,cancelled,validate_context):
        self.channel.send(value)
        sequence = 0
        while True:
            msg = self.channel.receive()
            if msg.get('request_sha256') != value['request_sha256']:
                raise ValueError('Worker result/request substitution')
            if msg.get('kind')=='lease' and msg.get('sequence')==sequence:
                state = 'ACTIVE'
                try:
                    validate_context()
                    if cancelled(): state='CANCELLED'
                except (ValueError,PermissionError):
                    state='REVOKED'
                self.channel.send({'kind':'lease','sequence':sequence,'state':state,
                                   'request_sha256':value['request_sha256']})
                sequence+=1
            elif msg.get('kind')=='result':
                result = msg['result']
                if cancelled() and result['status']=='PASS':
                    raise ValueError('Cancelled execution cannot become a PASS')
                if (result.get('context_receipt') or {}).get('context_received')!=context_hash and result['status']=='PASS':
                    raise ValueError('Missing exact Context receipt')
                cleanup = result.get('worker_cleanup') or {}
                if (cleanup.get('verified') is not True or
                        (cleanup.get('worker_uid'),cleanup.get('worker_gid'))!=self.expected_worker):
                    result['status']='UNKNOWN'
                try:
                    validate_context()
                except (ValueError,PermissionError):
                    if result['status']!='UNKNOWN':result['status']='BLOCKED'
                    result['context_error']='Current canonical input/authority lease no longer valid'
                result.update(execution_trust='UNATTESTED_CUSTOMER_RUNNER',
                    worker_execution_scope='ADMINISTRATOR_DEVELOPMENT_ONLY_NOT_PRODUCTION',
                    worker_request_sha256=value['request_sha256'],normal_task_completion=False)
                return result
            else:
                raise ValueError('Unexpected/replayed Worker protocol message')


def serve_once(sock, *, runtime, spool, _test_runner=None, _diagnostics=None):
    """Inherited socket ONLY; not an exposed Root command execution service.

    _test_runner is a unit-test seam, never a request field or CLI option.
    Installed/production enrollment and policy are deliberately not provided.
    """
    if _test_runner is None and os.geteuid()!=0:
        raise ValueError('Manual administrator frozen guardian required')
    peer = Channel(sock,1001)
    if _diagnostics is not None:_diagnostics['phase']='AWAITING_REQUEST'
    peer.sock.settimeout(60)  # Disposable canonical fixture setup, not a lease.
    value = peer.receive(); peer.sock.settimeout(6)
    files = validate_request(value)
    if _diagnostics is not None:_diagnostics['phase']='REQUEST_VALIDATED'
    package = value['package']; sequence = 0; state = 'ACTIVE'
    def lease():
        nonlocal sequence,state
        if datetime.now(timezone.utc)>=datetime.fromisoformat(package['expires_at']):
            raise ValueError('Execution Context lease expired')
        peer.send({'kind':'lease','sequence':sequence,'request_sha256':value['request_sha256']})
        answer = peer.receive()
        if (set(answer)!={'kind','sequence','request_sha256','state'} or answer['kind']!='lease'
                or answer['sequence']!=sequence or answer['request_sha256']!=value['request_sha256']
                or answer['state'] not in ('ACTIVE','CANCELLED','REVOKED')):
            raise ValueError('Live canonical admission lease mismatch')
        sequence+=1;state=answer['state']
        if state=='REVOKED':raise ValueError('Canonical authorization revoked')
    # Root freezes bytes received over authenticated control IPC. Worker output
    # cannot rewrite this package, snapshot or the frozen runtime. Never reads
    # a caller-supplied host pathname as root.
    base = Path(tempfile.mkdtemp(prefix='job-',dir=spool))
    if _test_runner is None: os.chown(base,0,988)
    base.chmod(0o750)
    source=base/'source';source.mkdir(mode=0o750)
    if _test_runner is None:os.chown(source,0,988)
    for name,data in files.items():
        dest=source/name;dest.parent.mkdir(parents=True,exist_ok=True)
        for parent in dest.relative_to(source).parents:
            folder=source/parent
            if _test_runner is None:os.chown(folder,0,988)
            folder.chmod(0o750)
        with dest.open('xb') as stream:stream.write(data)
        if _test_runner is None:os.chown(dest,0,988)
        dest.chmod(0o440)
    context=base/'context.json'
    with context.open('x') as stream:json.dump(package,stream)
    if _test_runner is None:os.chown(context,0,988)
    context.chmod(0o440)
    if _diagnostics is not None:_diagnostics['phase']='LEASE_CHECK'
    lease()
    if _test_runner is None:
        from deploy.authority.worker_profile import DedicatedProfile
        service=DedicatedProfile(runtime)
        if _diagnostics is not None:_diagnostics['phase']='EXECUTION_PREPARING'
        try:
            result=sandbox.run(source,context_file=context,context_hash=package['package_sha256'],
                validate_context=lease,cancelled=lambda:state=='CANCELLED',_service=service)
        finally:
            # Also runs on guardian SIGTERM/deadline or an unexpected exception.
            # A failed cleanup can never be replaced with an optimistic receipt.
            if _diagnostics is not None:_diagnostics['unit']=service.unit
            cleanup=getattr(service,'last_cleanup',None)
            if service.unit is not None and cleanup is None:
                try:cleanup=service.abort()
                except BaseException as exc:
                    cleanup={'verified':False,'error_type':type(exc).__name__,'unit':service.unit}
            if _diagnostics is not None:
                _diagnostics.update(unit=service.unit,worker_cleanup=cleanup)
    else:
        result=_test_runner(source,context_file=context,context_hash=package['package_sha256'],
            validate_context=lease,cancelled=lambda:state=='CANCELLED')
    peer.send({'kind':'result','request_sha256':value['request_sha256'],'result':result})
    return result

