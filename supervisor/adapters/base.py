"""Adapter — Supervisor 가 Agent 를 실제로 돌리는 자리.

Supervisor 는 어떤 AI 도구를 쓰는지 알 필요가 없다. 필요한 것은 넷이다 —
**돌릴 수 있는가 / 무엇을 했는가 / 권한을 넘었는가 / 얼마나 걸렸는가.**
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Protocol
import hashlib
import json
import os
import stat
import math
import selectors
import signal
import subprocess
import time
import re
import tempfile
from datetime import datetime, timezone, timedelta


def validate_provider_observations(values):
    """Display-only, bounded device assertions; never auth/launch evidence."""
    if not isinstance(values,list) or len(values)>2:raise ValueError('Bounded Provider observations required')
    result=[];seen=set()
    fields={'provider','version','binary_sha256','authentication','auth_method','observed_at','test_only'}
    for value in values:
        if not isinstance(value,dict) or set(value)!=fields:raise ValueError('Exact non-secret Provider status required')
        provider=value['provider'];version=value['version'];hashed=value['binary_sha256']
        if not isinstance(provider,str) or provider not in {'claude','codex'} or provider in seen:raise ValueError('Wrong or duplicate Provider')
        if (version is not None and (not isinstance(version,str) or not re.fullmatch(r'\d+\.\d+\.\d+(?:-[A-Za-z0-9.]+)?',version) or len(version)>40)
                or hashed is not None and (not isinstance(hashed,str) or not re.fullmatch(r'[a-f0-9]{64}',hashed))):
            raise ValueError('Invalid Provider identity observation')
        if (not isinstance(value['authentication'],str) or value['authentication'] not in {'AUTHENTICATED_REPORTED','REAUTHENTICATION_REQUIRED','UNKNOWN','NOT_PROBED'}
                or not isinstance(value['auth_method'],str) or value['auth_method'] not in {'UNKNOWN','none','claude.ai','oauth_token','api_key','api_key_helper','third_party','chatgpt'}
                or type(value['test_only']) is not bool or not isinstance(value['observed_at'],str) or len(value['observed_at'])>40):
            raise ValueError('Non-secret allowlisted status required')
        stamp=datetime.fromisoformat(value['observed_at'])
        if stamp.tzinfo is None or stamp>datetime.now(timezone.utc)+timedelta(seconds=30):raise ValueError('Invalid observation time')
        seen.add(provider);result.append(dict(value))
    return result


def provider_observation(result, *, test_only=False):
    """Strip local paths and diagnostics before EXPLICIT optional sharing."""
    diagnostic=result.get('diagnostic',{});binary=result['binary']
    value={'provider':result['provider'],'version':None if binary['version'] in {'NOT_RUN','UNKNOWN'} else binary['version'],
        'binary_sha256':binary.get('sha256'),'authentication':diagnostic.get('authentication','NOT_PROBED'),
        'auth_method':diagnostic.get('auth_method','UNKNOWN'),'observed_at':datetime.now(timezone.utc).isoformat(),
        'test_only':test_only}
    return validate_provider_observations([value])[0]


def bounded_native_process(argv, *, cwd, env, input_bytes=b'', timeout=10,
                           cancelled=None, validate=None, on_line=None,
                           output_limit=1048576):
    """Bounded Linux CLI I/O, NOT a sandbox, permission or billing grant.

    Callers retain existing Harness authorization/isolation/cost checks. A
    process group cannot prove teardown of descendants which change sessions.
    No output is printed, and no shell or interactive stdin is inherited.
    """
    if (os.name!='posix' or not math.isfinite(timeout) or not 0<timeout<=86400
            or not isinstance(input_bytes,bytes) or len(input_bytes)>1048576
            or not 1<=output_limit<=1048576):
        raise ValueError('Invalid bounded native process settings')
    def check():
        if cancelled and cancelled():return 'CANCELLED'
        if validate:validate()
        return None
    try:status=check()
    except Exception:status='BLOCKED'
    if status:return subprocess.CompletedProcess(argv,130 if status=='CANCELLED' else 1,'',''),status
    process=subprocess.Popen(argv,cwd=cwd,env=env,stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
    buffers={'stdout':bytearray(),'stderr':bytearray()};pending=bytearray()
    sent=0;status='COMPLETED';started=time.monotonic()
    try:
        with selectors.DefaultSelector() as poll:
            for name,stream in (('stdout',process.stdout),('stderr',process.stderr)):
                os.set_blocking(stream.fileno(),False);poll.register(stream,selectors.EVENT_READ,name)
            if input_bytes:
                os.set_blocking(process.stdin.fileno(),False)
                poll.register(process.stdin,selectors.EVENT_WRITE,'stdin')
            else:process.stdin.close()
            while poll.get_map():
                if time.monotonic()-started>=timeout:status='TIMEOUT';break
                try:status=check() or 'COMPLETED'
                except Exception:status='BLOCKED'
                if status!='COMPLETED':break
                for key,_ in poll.select(.05):
                    if key.data=='stdin':
                        try:sent+=os.write(key.fd,input_bytes[sent:sent+16384])
                        except BrokenPipeError:status='BLOCKED';break
                        if sent==len(input_bytes):poll.unregister(key.fileobj);key.fileobj.close()
                        continue
                    chunk=os.read(key.fd,16384)
                    if not chunk:poll.unregister(key.fileobj);continue
                    remaining=output_limit-sum(len(x) for x in buffers.values())
                    buffers[key.data].extend(chunk[:remaining])
                    if len(chunk)>remaining:status='OUTPUT_LIMIT';break
                    if key.data=='stdout' and on_line:
                        pending.extend(chunk)
                        while b'\n' in pending:
                            line,_,rest=pending.partition(b'\n');pending=bytearray(rest)
                            on_line(line.decode('utf-8',errors='replace'))
                if status!='COMPLETED':break
            if status=='COMPLETED':
                # A child may close its pipes without exiting. Still enforce
                # cancellation, authorization and the deadline until exit.
                while process.poll() is None:
                    if time.monotonic()-started>=timeout:status='TIMEOUT';break
                    try:status=check() or 'COMPLETED'
                    except Exception:status='BLOCKED'
                    if status!='COMPLETED':break
                    time.sleep(.02)
                if pending and on_line and status=='COMPLETED':on_line(pending.decode('utf-8',errors='replace'))
            if status=='COMPLETED':
                try:status=check() or 'COMPLETED'
                except Exception:status='BLOCKED'
    except Exception:
        # Callback/decoder failure must never leave the native process running.
        status='BLOCKED'
    finally:
        # Clean the group even when the parent exits before descendants.
        try:os.killpg(process.pid,signal.SIGTERM)
        except ProcessLookupError:pass
        try:process.wait(timeout=.25)
        except subprocess.TimeoutExpired:pass
        try:os.killpg(process.pid,signal.SIGKILL)
        except ProcessLookupError:pass
        process.wait(timeout=2)
        for stream in (process.stdin,process.stdout,process.stderr):
            if not stream.closed:stream.close()
    code={'TIMEOUT':124,'CANCELLED':130}.get(status,process.returncode)
    done=subprocess.CompletedProcess(argv,code,
        buffers['stdout'].decode('utf-8',errors='replace'),
        buffers['stderr'].decode('utf-8',errors='replace'))
    done.native_input_bytes_written=sent
    return done,status


def native_execution_contract(provider: str) -> dict:
    """Preparation metadata only: never an entitlement or launch grant."""
    if provider not in {'claude','codex'}:raise ValueError('unsupported customer provider')
    claude=provider=='claude'
    return {'version':1,'status':'BLOCKED','launch_allowed':False,'provider':provider,
        'interface':'ORIGINAL_CLAUDE_CODE_CLI' if claude else 'CODEX_CLI_DIRECT_VS_REGISTERED_APP_AUTH',
        'input_transport':'STDIN_NOT_COMMAND_ARGUMENTS','output_format':'stream-json' if claude else 'JSONL',
        'reference_command':'claude -p --output-format stream-json --verbose' if claude else 'codex exec --json -',
        'authentication':'CUSTOMER_DIRECT_NATIVE_FLOW_ONLY','credentials_to_server':False,
        'automatic_api_fallback':False,'binary_hash_is_vendor_proof':False,
        'authentication_status':'NOT_PROBED','usage_source':'PROVIDER_ACCOUNT_NOT_ESTIMATED_USD',
        'vendor_verification':'PINNED_GPG_RELEASE_MANIFEST_AND_BINARY_CHECKSUM_REQUIRED' if claude else 'OFFICIAL_DISTRIBUTION_PROVENANCE_REQUIRED',
        'cancellation':'INTERRUPT_AND_CONFIRMED_PROCESS_TREE_TEARDOWN; UNKNOWN_IF_UNPROVEN',
        'required_before_live':['ADOPTED_CONTROL_PLANE_AND_APPROVED_PROVIDER_PROFILE',
            'OFFICIAL_PRODUCT_TERMS_AND_ENTITLEMENT','CUSTOMER_DIRECT_AUTH_AND_USAGE_CONSENT',
            'EXACT_TASK_COMMIT_KNOWLEDGE_AND_CONNECTION_REVALIDATION',
            'PROVIDER_COMPATIBLE_OS_ISOLATION_AND_CREDENTIAL_BOUNDARY',
            'EXISTING_COST_TYPE_RESERVATION_AND_UNKNOWN_POLICY'],
        'specific_blocker':'CUSTOMER_NATIVE_RUNTIME_AND_TERMS_NOT_VERIFIED' if claude else 'COMMERCIAL_CLIENT_APPROVAL_NOT_VERIFIED',
        'configuration_warning':'Subscription --bare is not supported; ordinary -p loads local hooks/config.' if claude else
            'A user CLI login is not a commercial app-server or Sign in with ChatGPT client grant.'}


def prepare_customer_local(provider: str, *, binary: Path | None = None, package: dict | None = None) -> dict:
    """Inspect an explicitly selected executable, without running it or auth.

    No vendor signature is inferred from a local hash. No prompt/credential is
    returned. Canonical authorization/currentness remains the Runner/CP's job.
    """
    result=native_execution_contract(provider)
    result['binary']={'status':'NOT_SELECTED','vendor_origin':'NOT_VERIFIED','version':'NOT_RUN'}
    if binary is not None:
        path=Path(binary)
        if not path.is_absolute():raise ValueError('Explicit absolute executable path required')
        path=path.resolve(strict=True)
        fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,'rb') as stream:
            before=os.fstat(stream.fileno())
            if (not stat.S_ISREG(before.st_mode) or not before.st_mode&0o111
                    or before.st_mode&0o022 or before.st_size>536870912):
                raise ValueError('Unsafe or oversized executable')
            hashed=hashlib.sha256()
            for chunk in iter(lambda:stream.read(65536),b''):hashed.update(chunk)
            after=os.fstat(stream.fileno())
            if (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns,before.st_ctime_ns)!=(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns):
                raise ValueError('Executable changed during inspection')
        result['binary']={'status':'PRESENT_UNVERIFIED','resolved_path':str(path),
            'sha256':hashed.hexdigest(),'bytes':before.st_size,'vendor_origin':'NOT_VERIFIED','version':'NOT_RUN'}
    result['task_input']={'status':'NOT_SELECTED','agent_delivery':'NOT_RUN','improvement':'NOT_MEASURED'}
    if package is not None:
        unsigned=dict(package);claimed=unsigned.pop('package_sha256',None)
        encoded=json.dumps(unsigned,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()
        if (len(encoded)>131072 or hashlib.sha256(encoded).hexdigest()!=claimed
                or not isinstance(package.get('context'),str)
                or len(package['context'].encode())>80000
                or hashlib.sha256(package['context'].encode()).hexdigest()!=package.get('context_sha256')):
            raise ValueError('Invalid bounded Context input')
        result['task_input']={'status':'HASH_CHECKED_NOT_AUTHORIZED','agent_delivery':'NOT_RUN',
            'improvement':'NOT_MEASURED','context_sha256':package['context_sha256'],
            **{k:package[k] for k in ('task_id','project_id','contract_version','contract_hash','target_commit',
                'project_source_fingerprint','context_id','context_manifest_hash','execution_id','package_sha256')},
            'knowledge':[{'id':r['id'],'version':r['version'],'content_hash':r['content_hash']} for r in package['references']]}
        # The current deterministic profile expressly forbids Provider calls.
        # A matching hash is never permission to reinterpret that profile.
        result['specific_blocker']='CURRENT_CONTEXT_PROFILE_DOES_NOT_AUTHORIZE_PROVIDER_EXECUTION'
    return result


def diagnose_customer_local(provider: str, *, binary: Path, expected_sha256: str,
                            consent_local_probe: bool = False) -> dict:
    """Explicit LOCAL native status commands, never login, exec or model calls.

    The customer selects/trusts the native program; a matching hash does not
    authenticate its vendor. Status is a device observation, not Authority or
    commercial entitlement. Never return raw stdout/stderr, identity or tokens.
    Native commands may access the customer's own auth/config/network. Nothing
    is sent to the control plane and no credential is opened by this adapter.
    """
    if consent_local_probe is not True:raise ValueError('Explicit local native probe consent required')
    result=prepare_customer_local(provider,binary=binary)
    observed=result['binary']
    if not re.fullmatch(r'[a-f0-9]{64}',expected_sha256 or '') or observed['sha256']!=expected_sha256:
        raise ValueError('Selected executable hash differs from explicit local consent')
    from .claude_code import child_env
    env,_=child_env(needed_prefix=('CLAUDE_','ANTHROPIC_') if provider=='claude' else ('CODEX_','OPENAI_'))
    executable=observed['resolved_path']
    def unchanged():
        now=prepare_customer_local(provider,binary=Path(executable))['binary']
        if now['sha256']!=expected_sha256:raise ValueError('Native executable changed; discard diagnostics')
    def probe(arguments):
        unchanged()
        with tempfile.TemporaryDirectory(prefix='ai-native-status-') as folder:
            try:
                done,status=bounded_native_process([executable,*arguments],cwd=folder,env=env,
                    timeout=5,output_limit=16384)
            except OSError:return None,'NOT_RUN'
        unchanged()
        return done,status
    version,status=probe(['--version'])
    observed['version']='UNKNOWN'
    if version and status=='COMPLETED' and version.returncode==0:
        pattern=(r'(\d+\.\d+\.\d+(?:-[\w.]+)?)(?: \(Claude Code\))?' if provider=='claude'
                 else r'codex-cli (\d+\.\d+\.\d+(?:-[\w.]+)?)')
        match=re.fullmatch(pattern,version.stdout.strip())
        if match:observed['version']=match[1]
    result['diagnostic']={'source':'LOCAL_NATIVE_CLI_OBSERVATION_UNVERIFIED',
        'version_probe':status,'authentication':'UNKNOWN','auth_method':'UNKNOWN',
        'usage':'NOT_MEASURED','billing':'UNKNOWN','credentials_uploaded':False,
        'model_invocations_requested':0,'commercial_entitlement':'NOT_VERIFIED'}
    # Unsupported/failed version output is not permission to try auth or login.
    if observed['version']=='UNKNOWN':return result
    auth,status=probe(['auth','status'] if provider=='claude' else ['login','status'])
    diagnostic=result['diagnostic'];diagnostic['auth_probe']=status
    if auth is None or status!='COMPLETED':return result
    if provider=='claude':
        try:data=json.loads(auth.stdout)
        except (ValueError,TypeError):data={}
        methods={'none','claude.ai','oauth_token','api_key','api_key_helper','third_party'}
        if isinstance(data,dict) and isinstance(data.get('authMethod'),str) and data['authMethod'] in methods:
            if auth.returncode==0 and data.get('loggedIn') is True and data['authMethod']!='none':
                diagnostic.update(authentication='AUTHENTICATED_REPORTED',auth_method=data['authMethod'])
            elif auth.returncode==1 and data.get('loggedIn') is False and data['authMethod']=='none':
                diagnostic.update(authentication='REAUTHENTICATION_REQUIRED',auth_method='none')
    else:
        # Official status text is not a structured credential contract. Match
        # only the known ChatGPT status, never publish API-key-bearing output.
        message=(auth.stdout+'\n'+auth.stderr).strip()
        if auth.returncode==0 and message=='Logged in using ChatGPT':
            diagnostic.update(authentication='AUTHENTICATED_REPORTED',auth_method='chatgpt')
        elif auth.returncode==1 and message=='Not logged in':
            diagnostic.update(authentication='REAUTHENTICATION_REQUIRED',auth_method='none')
    return result


class ExecutionCostType(str, Enum):
    """Funding/metering semantics, not an execution or approval state."""

    CUSTOMER_SUBSCRIPTION = "CUSTOMER_SUBSCRIPTION"
    CUSTOMER_API = "CUSTOMER_API"
    DETERMINISTIC = "DETERMINISTIC"


def customer_connection_options(provider: str) -> list[dict]:
    """Read-only adapter declarations for the private commercial product.

    No credentials, CLI probes, network calls, entitlement assertions, cost
    quotes or execution permissions are obtained here. Official support and
    this installation's connection readiness are deliberately separate.
    Existing Authority/Gate/cost guards still decide every actual invocation.
    """
    if provider not in {"codex", "claude"}:
        raise ValueError("unsupported customer provider")
    codex = provider == "codex"
    subscription = {
        "id": provider + "-subscription", "provider": provider,
        "execution_cost_type": ExecutionCostType.CUSTOMER_SUBSCRIPTION.value,
        "funding_scope": "CUSTOMER_PROJECT", "credential_owner": "CUSTOMER",
        "payer": "CUSTOMER", "meter": "PROVIDER_PLAN_ALLOWANCE",
        "incremental_usd_max_micros": None,
        "automatic_api_fallback": False, "connection_status": "BLOCKED",
        "connected": False, "connect_available": False,
        "official_support": "COMMERCIAL_PARTNER_APPROVAL_REQUIRED" if codex else "CONDITIONAL_NATIVE_CLIENT_HOSTING",
        "auth_method": "REGISTERED_SIGN_IN_WITH_CHATGPT" if codex else "UNMODIFIED_NATIVE_CLAUDE_CODE",
        "blocker": "COMMERCIAL_CLIENT_APPROVAL_NOT_VERIFIED" if codex else "CUSTOMER_NATIVE_RUNTIME_AND_TERMS_NOT_VERIFIED",
        "documentation_url": "https://developers.openai.com/siwc/request-client-id" if codex else "https://code.claude.com/docs/en/legal-and-compliance",
        "native_execution_contract": native_execution_contract(provider),
    }
    api = {
        "id": provider + "-customer-api", "provider": provider,
        "execution_cost_type": ExecutionCostType.CUSTOMER_API.value,
        "funding_scope": "CUSTOMER_PROJECT", "credential_owner": "CUSTOMER",
        "payer": "CUSTOMER", "meter": "USD_USAGE",
        "incremental_usd_max_micros": None,
        "automatic_api_fallback": False, "connection_status": "BLOCKED",
        "connected": False, "connect_available": False,
        "official_support": "CUSTOMER_API_CREDENTIALS",
        "auth_method": "CUSTOMER_OWNED_API_CREDENTIAL",
        "blocker": "CUSTOMER_CREDENTIAL_BINDING_AND_BOUNDED_COST_CONTRACT_REQUIRED",
        "documentation_url": "https://learn.chatgpt.com/docs/auth" if codex else "https://code.claude.com/docs/en/authentication",
    }
    # New dictionaries per read: callers cannot mutate shared connection truth.
    # Subscription comes first; API funding is never selected as a fallback.
    return [subscription, api]


@dataclass
class Outcome:
    """한 번의 Agent 실행 결과. **주장이 아니라 관측이다.**"""

    ok: bool
    text: str = ""
    exit_code: int = 0
    turns: int = 0
    duration_ms: int = 0
    cost_usd: float = 0.0
    #: 선언하지 않은 권한을 요구한 기록. 비어 있지 않으면 manifest 가 거짓이다.
    permission_denials: list[str] = field(default_factory=list)
    error: str = ""
    raw: dict = field(default_factory=dict)
    #: Provider-native reference is useful for resume, but never identifies the
    #: logical company session.
    provider_session_ref: str = ""
    #: Provider interruption classification.  Capability and usage failures
    #: must not be collapsed into one boolean.
    status: str = "COMPLETED"


class ProviderRuntime(Protocol):
    name: str

    def available(self) -> bool:
        """지금 이 기계에서 Agent 를 돌릴 수 있는가."""

    def unavailable_reason(self) -> str:
        """돌릴 수 없다면 왜인지. 조용히 실패하지 않는다."""

    def run(self, *, agent, repo: Path, prompt: str, timeout: int) -> Outcome:
        """Agent 를 그 저장소에서 돌린다. **manifest 의 권한만 준다.**"""


# Compatibility name for existing callers.
Adapter = ProviderRuntime
