"""Narrow Linux outbound client for the existing Harness profile, not an engine.

No canonical DB, Human Approval, inbound listener or AI login is used here.
Remote reports remain untrusted at the control plane. Use source installation;
no packaged installer or cross-platform isolation is claimed.
"""
from __future__ import annotations

import argparse
try:
    import fcntl
except ImportError:
    fcntl = None
import hashlib
import json
import os
from pathlib import Path
import secrets
import signal
import stat
import sys
import tempfile
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler

from . import verification_sandbox as sandbox
from .verification_execution import capture_commit
from .fingerprint import worktree_fingerprint, head_ref
from contextlib import contextmanager
from .verification_contract import digest


# Keep the component-wise security boundary independent of optional Knowledge.
@contextmanager
def _state_directory(path, *, create=False, private_root=None):
    """Walk each absolute component without symlinks; never chmod ancestors."""
    fd=os.open(path.anchor,os.O_RDONLY|os.O_DIRECTORY)
    try:
        walked=Path(path.anchor)
        for part in path.parts[1:]:
            try:
                child=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
            except FileNotFoundError:
                if not create: raise
                try: os.mkdir(part,mode=0o700,dir_fd=fd)
                except FileExistsError: pass
                child=os.open(part,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=fd)
            os.close(fd);fd=child
            walked/=part
            if private_root is not None and (walked==private_root or private_root in walked.parents):
                info=os.fstat(fd)
                if info.st_uid!=os.geteuid() or info.st_mode & 0o077:
                    raise ValueError("Runner ancestor is not private")
        info=os.fstat(fd)
        if info.st_uid!=os.geteuid() or info.st_mode & 0o077:
            raise ValueError("Runner directory is not private")
        yield fd
    finally:
        os.close(fd)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError('Runner refuses credential forwarding redirects')


class State:
    def __init__(self, path):
        if fcntl is None or os.name != 'posix':
            raise RuntimeError('POSIX file isolation unavailable; Runner state is refused')
        self.root=Path(path).absolute()
        if self.root!=self.root.resolve():raise ValueError('Exact non-symlink state directory required')
        self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        # Existing component-wise O_NOFOLLOW/private-directory boundary.
        with _state_directory(self.root,private_root=self.root):pass

    def read(self,name):
        with _state_directory(self.root,private_root=self.root) as fd:
            try:handle=os.open(name,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=fd)
            except FileNotFoundError:return None
            with os.fdopen(handle,'rb') as stream:
                info=os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or info.st_uid!=os.geteuid() or info.st_mode&0o077 or info.st_size>150000:
                    raise ValueError('Unsafe Runner state file')
                return json.loads(stream.read())

    def write(self,name,value):
        data=json.dumps(value,sort_keys=True,ensure_ascii=False).encode()
        with _state_directory(self.root,private_root=self.root) as fd:
            temp='pending_'+secrets.token_hex(16)
            handle=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=fd)
            try:
                with os.fdopen(handle,'wb') as stream:stream.write(data);stream.flush();os.fsync(stream.fileno())
                os.replace(temp,name,src_dir_fd=fd,dst_dir_fd=fd);os.fsync(fd)
            finally:
                try:os.unlink(temp,dir_fd=fd)
                except FileNotFoundError:pass

    def lock(self):
        with _state_directory(self.root,private_root=self.root) as fd:
            lock=os.open('process.lock',os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600,dir_fd=fd)
        try:
            info=os.fstat(lock)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or info.st_uid!=os.geteuid() or info.st_mode&0o077:
                raise ValueError('Unsafe Runner process lock')
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BaseException:os.close(lock);raise
        return lock


class Runner:
    def __init__(self, state):
        self.state=state;self.config=state.read('connection.json')
        if not self.config:raise ValueError('Initialize and pair this Runner first')
        self.stopped=False
        self.opener=build_opener(NoRedirect())

    def post(self,action,body,*,authenticated=True):
        origin=self.config['server'];parts=urlsplit(origin)
        allowed_http=parts.scheme=='http' and parts.hostname in {'127.0.0.1','::1','localhost'}
        if (parts.scheme!='https' and not allowed_http) or parts.username or parts.password or parts.query or parts.fragment or parts.path not in {'','/'}:
            raise ValueError('Exact HTTPS server origin required (HTTP only for loopback development)')
        headers={'Content-Type':'application/json'}
        if authenticated:
            if not self.config.get('credential'):raise ValueError('Runner authentication required')
            headers['Authorization']='Bearer '+self.config['credential']
        request=Request(origin.rstrip('/')+'/api/local-runner/'+action,
                        data=json.dumps(body).encode(),headers=headers,method='POST')
        with self.opener.open(request,timeout=4) as response:
            data=response.read(150001)
            if len(data)>150000:raise ValueError('Runner response too large')
            return json.loads(data)

    def pair(self,code):
        result=self.post('exchange',{'pairing_code':code,'device_secret':self.config['device_secret']},authenticated=False)
        if (result['runner_id']!=self.config['runner_id'] or result['project_id']!=self.config['project_id']
                or result['company_id']+'/'+result['principal_id']!=self.config['owner']):
            raise ValueError('Pairing target differs from local Project/device consent')
        self.config.update(credential=result['credential'],expires_at=result['expires_at'],principal_id=result['principal_id'])
        self.config.pop('device_secret',None)
        self.state.write('connection.json',self.config)
        return {k:v for k,v in result.items() if k!='credential'}

    def validate_package(self,packet):
        value=dict(packet);claimed=value.pop('package_sha256',None)
        if digest(value)!=claimed:raise ValueError('Context package hash mismatch')
        if (packet['project_id']!=self.config['project_id'] or packet['runner_id']!=self.config['runner_id']
                or packet.get('runner_identity',{}).get('owner')!=self.config['owner']
                or packet.get('runner_identity',{}).get('runner_id')!=self.config['runner_id']
                or packet['runner_kind']!='CUSTOMER_DEVICE_DETERMINISTIC_UNATTESTED'
                or packet['permissions']!={'profile':sandbox.profile_definition(),'source':'READ_ONLY',
                                          'network':False,'provider':None,'arbitrary_commands':False}
                or hashlib.sha256(packet['context'].encode()).hexdigest()!=packet['context_sha256']):
            raise ValueError('Wrong device/Project or unsupported execution permissions/profile')
        if datetime.now(timezone.utc)>=datetime.fromisoformat(packet['expires_at']):raise ValueError('Stale execution package')
        eid=packet['execution_id']
        if not isinstance(eid,str) or len(eid)!=35 or not eid.startswith('ec_') or any(c not in '0123456789abcdef' for c in eid[3:]):
            raise ValueError('Invalid execution identity')
        return claimed

    def prepare_provider(self,packet,provider,*,binary=None):
        """Read-only input preflight; no Provider launch or authentication."""
        claimed=self.validate_package(packet)
        source=Path(self.config['project_root'])
        if source!=source.resolve() or head_ref(source)!=packet['target_commit'] or worktree_fingerprint(source)!=packet['project_source_fingerprint']:
            raise ValueError('Local source changed before Provider preparation')
        target={'execution_id':packet['execution_id'],'package_sha256':claimed}
        if self.post('lease',target)['status']!='CURRENT':raise ValueError('Current canonical authorization required')
        from supervisor.adapters.base import prepare_customer_local
        result=prepare_customer_local(provider,binary=binary,package=packet)
        result['task_input']['status']='CURRENT_INPUTS_RECHECKED_PROVIDER_EXECUTION_BLOCKED'
        return result

    def execute(self,packet):
        claimed=self.validate_package(packet);eid=packet['execution_id']
        name='execution_'+eid+'.json';prior=self.state.read(name)
        target={'execution_id':eid,'package_sha256':claimed}
        basis={'source_fingerprint':packet['project_source_fingerprint'],'commit':packet['target_commit'],
               'profile_hash':packet['permissions']['profile']['sha256']}
        if prior:
            if prior['package_sha256']!=claimed:raise ValueError('Conflicting duplicate execution')
            if prior['state']=='STARTED':
                # Crash/ambiguous start: never run the same job a second time.
                prior['report']={'status':'UNKNOWN','exit_code':None,'duration_seconds':0,'output':'Restart after ambiguous execution; no replay',
                    'customer_test_counts':None,'context_receipt':None,'unit':None,**basis}
                prior['state']='RESULT';self.state.write(name,prior)
            return self.post('result',{**target,'report':prior['report']})
        source=Path(self.config['project_root'])
        if source!=source.resolve() or head_ref(source)!=packet['target_commit'] or worktree_fingerprint(source)!=packet['project_source_fingerprint']:
            raise ValueError('Local source is not the exact approved Commit/fingerprint')
        with tempfile.TemporaryDirectory(prefix='ai-customer-verification-') as folder:
            snapshot=Path(folder)/'source';snapshot.mkdir(mode=0o700)
            capture_commit(source,snapshot,{'target_commit':packet['target_commit'],'source_fingerprint':packet['project_source_fingerprint']})
            path=Path(folder)/'context.json';path.write_text(json.dumps(packet));path.chmod(0o400)
            journal={**target,'state':'STARTED'};self.state.write(name,journal)
            if self.post('start',target)['status']!='START_ALLOWED':raise ValueError('Execution start was not granted')
            checked=0
            cancellation_requested=False
            def validate():
                nonlocal checked,cancellation_requested
                if self.stopped:raise ValueError('Runner interrupted; stop isolated process')
                if time.monotonic()-checked<.4:return
                try:
                    status=self.post('lease',target)['status']
                    if status=='CANCEL':cancellation_requested=True;return
                    if status!='CURRENT':raise ValueError('Execution cancelled or stale')
                    if datetime.now(timezone.utc)>=datetime.fromisoformat(packet['expires_at']):raise ValueError('Package expired')
                    checked=time.monotonic()
                except Exception as exc:raise ValueError('Runner authorization/network lease lost') from exc
            result=sandbox.run(snapshot,context_file=path,context_hash=claimed,validate_context=validate,
                               cancelled=lambda:self.stopped or cancellation_requested)
            if (head_ref(source)!=packet['target_commit'] or worktree_fingerprint(source)!=packet['project_source_fingerprint']) and result['status']=='PASS':
                result['status']='BLOCKED'
            report={k:result.get(k) for k in ('status','exit_code','duration_seconds','output','customer_test_counts','context_receipt','unit')}
            report['output']=report['output'].encode()[:8192].decode(errors='replace')
            journal.update(state='RESULT',report={**report,**basis});self.state.write(name,journal)
        return self.post('result',{**target,'report':journal['report']})

    def run(self,*,once=False,share_provider_status=False):
        lock=self.state.lock()
        try:
            if sys.platform!='linux' or not sandbox.readiness()['available']:
                raise ValueError('Supported Linux Bubblewrap/systemd isolation unavailable; no host-shell fallback')
            deadline=time.monotonic()+20
            while not self.stopped:
                body={}
                if share_provider_status:
                    from supervisor.adapters.base import validate_provider_observations
                    body={'provider_observations':validate_provider_observations(self.state.read('provider-observations.json') or [])}
                reply=self.post('poll',body)
                if reply['status']=='ASSIGNED':
                    result=self.execute(reply['package'])
                    if once:return result
                elif once and time.monotonic()>deadline:return {'status':'IDLE'}
                time.sleep(.4)
        finally:os.close(lock)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['init','pair','run','inspect-provider','diagnose-provider']);parser.add_argument('--state',required=True)
    parser.add_argument('--server');parser.add_argument('--project',type=int);parser.add_argument('--project-root');parser.add_argument('--owner')
    parser.add_argument('--label',default='My Linux Runner');parser.add_argument('--once',action='store_true')
    parser.add_argument('--provider',choices=['claude','codex']);parser.add_argument('--binary')
    parser.add_argument('--expected-sha256');parser.add_argument('--consent-local-probe',action='store_true')
    parser.add_argument('--remember-local-status',action='store_true')
    parser.add_argument('--share-provider-status',action='store_true')
    args=parser.parse_args(argv);state=State(args.state)
    if args.action=='init':
        if state.read('connection.json'):raise ValueError('State already exists; use a new directory for a new pairing request')
        if not args.server or not args.project or args.project<1 or not args.project_root or not args.owner:raise ValueError('Server, exact owner, Project and explicit local source folder required')
        source=Path(args.project_root).absolute()
        if source!=source.resolve() or not (source/'.git').is_dir():raise ValueError('Exact local Git Project root required')
        secret=secrets.token_urlsafe(32);rid='lr_'+secrets.token_hex(16)
        state.write('connection.json',{'server':args.server,'project_id':args.project,'project_root':str(source),
            'runner_id':rid,'device_secret':secret,'credential':None,'owner':args.owner})
        print(json.dumps({'runner_id':rid,'device_hash':hashlib.sha256((secret+':'+args.owner+':'+str(args.project)+':'+rid).encode()).hexdigest(),
                          'label':args.label,'owner':args.owner,'project_id':args.project}))
        return 0
    runner=Runner(state)
    if args.action=='inspect-provider':
        if not args.provider:raise ValueError('Explicit Provider required')
        from supervisor.adapters.base import prepare_customer_local
        print(json.dumps(prepare_customer_local(args.provider,binary=Path(args.binary) if args.binary else None)))
        return 0
    if args.action=='diagnose-provider':
        if not args.provider or not args.binary:raise ValueError('Explicit Provider and native executable required')
        from supervisor.adapters.base import diagnose_customer_local,provider_observation,validate_provider_observations
        lock=state.lock()
        try:
            result=diagnose_customer_local(args.provider,binary=Path(args.binary),
                expected_sha256=args.expected_sha256,consent_local_probe=args.consent_local_probe)
            if args.remember_local_status:
                rows=validate_provider_observations(state.read('provider-observations.json') or [])
                state.write('provider-observations.json',[r for r in rows if r['provider']!=args.provider]+[provider_observation(result)])
            print(json.dumps(result))
        finally:os.close(lock)
        return 0
    signal.signal(signal.SIGTERM,lambda *_:setattr(runner,'stopped',True))
    signal.signal(signal.SIGINT,lambda *_:setattr(runner,'stopped',True))
    if args.action=='pair':
        import getpass
        code=getpass.getpass('One-use pairing code: ') if sys.stdin.isatty() else sys.stdin.readline().strip()
        print(json.dumps(runner.pair(code)))
    else:print(json.dumps(runner.run(once=args.once,share_provider_status=args.share_provider_status)))
    return 0


if __name__=='__main__':
    try:raise SystemExit(main())
    except (ValueError,OSError) as exc:
        print(type(exc).__name__+': Runner blocked; inspect pairing, source and isolation settings.',file=sys.stderr)
        raise SystemExit(2)
