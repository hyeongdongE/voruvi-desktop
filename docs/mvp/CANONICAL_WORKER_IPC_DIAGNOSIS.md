# Canonical Worker IPC diagnosis — 2026-10-16

**Superseded administrator command:** db687d source was subsequently tested and
the administrator reports canonical UNKNOWN. A separate minimal test identified
implicit Root-owned /usr0700 and verified explicit private parent0755 setup.
Current source/new command: [CANONICAL_WORKER_BWRAP_RETEST.md](CANONICAL_WORKER_BWRAP_RETEST.md).
Do not reuse/overwrite old db687d/3a5e frozen files or reports. All results and
uncertainty below are retained history, not a current instruction to rerun.

Started from state577 / cp_c196d554c2a04b0c81446eef8898f9cd. Actual administrator
attempt is **BLOCKED**, not NOT_RUN and not PASS. User reports
`/run/ai-canonical-worker-wbtl7xh5/result.json`: ValueError / Worker channel
disconnected; execution lease lost, fixture main exited, diagnostics empty.
Observed directly: Root0600 /702 bytes; Root-owned frozen runtime; jobs and
fixture-results empty. Raw result and /root frozen entry are NOT readable by
DEV1001. No privilege workaround, Root execution, reinstall or service change.
Old result/frozen files and earlier Evidence are preserved.

## Causal analysis and confidence

1. **Confirmed Root-plan defect:** old fixture_command creates private /tmp
   with `--tmpfs /tmp` and no mode. Installed Bubblewrap0.9.0 implements default
   mode0755 (official source below). Root creates this mount, then setpriv drops
   to1001/caps0. The non-owner cannot write /tmp. /var/tmp and /usr/tmp are absent;
   cwd /fixture-code is read-only. tempfile cannot create the fixture's temporary
   Git/Company/Harness/auth stores. administrator_scenario exits before sending
   its first request; guardian receive sees EOF rather than the original error.
   In the prior DEV variant UID1001 owned /tmp0755, hiding this mismatch.
2. **Controlled reproduction, actual DEV, NOT Root:** frozen194-source fixture,
   CapEff0, same private mounts and actual administrator_scenario. Deny /tmp
   writes with mode0555 (DEV equivalent of Root0755/non-owner denial): original
   `FileNotFoundError: No usable temporary directory found` and IPC EOF.
   Change only private /tmp to1777: a real authenticated Task1/Claim/Context
   request arrives and validate_request accepts it. No Root response is forged;
   endpoint then closes, Worker is NOT started and fixture exits1 as expected.
   Those negative executions are diagnostic PASS, not completed Tasks.
3. **Historical confidence limit:** the old Root stderr was an anonymous file
   closed unread on exception. Its exact traceback/exit status is unavailable.
   The defect and matching EOF are deterministically established, but this is
   not a claim that a preserved Root traceback proves the exclusive cause.
   Root-only setpriv/capability/bootstrap behavior still requires the new ONE
   actual test. Other upstream startup failures are not ruled out by DEV.

Source: [Bubblewrap0.9.0 official implementation](https://raw.githubusercontent.com/containers/bubblewrap/v0.9.0/bubblewrap.c),
SETUP_MOUNT_TMPFS / parsing --tmpfs: default0755. Installed bwrap0.9.0 and
setpriv2.39.3 help, Root-owned binary/ancestor metadata and frozen source were
checked. No unsupported flags or sender-UID acceptance change was introduced.

## Minimal changes

- `validate_claim_worker.py`: explicit `--perms 1777` only for that NEW PRIVATE
  128MiB tmpfs; bootstrap checks mode/writeability. No host /tmp chmod, new mount
  exposure, additional capability, user namespace change or auth weakening.
- Always collect separate bounded stdout/stderr and control return code AFTER
  bounded teardown and BEFORE closing temporary files, including launch failure,
  IPC EOF, GuardianStopped and Python exception paths. Head/tail ≤128KiB per
  stream; truncation prevents success. Private paths/credential patterns redacted.
  Guardian exception is separate from original fixture traceback; Python stage
  markers and hints are diagnostic only, never authenticated approval.
- bwrap --info-fd supplies a bounded native child PID. Anchor its pidfd and verify
  direct parent, private PID namespace, NSpid1 and live identity. Teardown of only
  this newly created fixture session must independently observe namespace-init
  pidfd exit. Kernel PID1 termination removes that namespace's descendants.
  Main monitor exit alone leaves descendants UNKNOWN and disallows overall PASS.
  Missing/late/foreign witness is UNKNOWN, never signal a reported arbitrary PID.
  This is separate from existing UID996 unit InvocationID/pidfd/cgroup proof.
- `worker_channel.py`: diagnostic phase only (waiting/request validated/lease/
  execution preparing). Before Worker request is NOT_REQUESTED; prepared/started
  identity and exact cleanup are exported independently. Result-send failure
  never fabricates cleanup or completion. No protocol or Authority relaxation.
- New DEV regressions include real subprocess outputs, installed bwrap option
  rejection, imports/argument mismatch, early0 exit, IPC loss, before/after-unit
  failures, guardian deadline, output limit/redaction and actual private PID
  namespace termination. Synthetic Worker records are labelled unit-only.

`fixture_cleanup.main_exited`/legacy `fixture_process_exited` refer to Popen's
bwrap monitor; descendants are independently recorded. A killed namespace is
not successful normal Task completion. The real Worker has its separate kernel
proof in guardian_diagnostics.worker_cleanup. Missing proof stays UNKNOWN.

## New frozen identity (staged, not executed)

- Source: deploy/authority/validate_claim_worker.py
- SHA256: db687d789f11bb8ad5fc4c7d99dabba1d28c203e343571061939234bf5c31d55
- New reserved Root target: /root/ai-canonical-worker-db687d789f11.py
- Manifest SHA256: aae2e1eac318099d39e8f0a7aa171555f9e2c25cc69f0cc79c59d6b43e9086f9
- Channel SHA256: 98af0949bba1ad86de7aee1e4dc70ca40ec9034f089aef90cebd3453726d1f7f

Never overwrite/reuse /root/ai-canonical-worker-3a5eac8c037c.py or its failed
report. Copyable read-only diagnostics and fresh one-shot administrator command
are supplied with this handoff. Exact source pins and preserved historical
hashes must pass; any failure stops, retain new output, no blind retry.

## Success / failure contract

Success requires NEW result.status PASS, control_exit0, bounded original output,
observed private namespace-init exit, exact actual Worker996/GID988 with verified
InvocationID/pidfd/cgroup cleanup, canonical Task/Contract/Claim/Unit/Context/
Evidence and Gate DENY. PREPARED unit identity is not proof it executed. An IPC
error, nonzero fixture exit, missing witness, timeout, result loss or truncation
is not success. Wrapper timeout exits124 / UNKNOWN even if a late inner PASS
appears. Hard-kill cannot independently prove cleanup. Inspect only that run's
exact unit identity; do not stop other units or restart production services.

Actual Root revalidation: NOT_RUN after repair. AI0, Credential Isolation
NOT_PROVEN, Gate DENY, SELF_INTEGRITY TAMPERED, Task373 BLOCKED, Review/LIVE
BLOCKED, production Launcher NOT_INSTALLED_NOT_ENABLED. Prior five tests and
separate cancel PASS retain their original scopes/full-six NOT_REEVALUATED.
GUI unchanged/current Chromium NOT_RUN; full T4 NOT_RUN.

Final focused regression: **95 PASS, FAIL0, ERROR0 /52.305s**; compileall,
git diff --check,8 runtime/194 fixture pins and Bash/embedded-Python syntax PASS.
Canonical PARTIAL Evidence ev_6a1de0173f9f4b5183cca0cbcaf4b881, artifact
docs/evidence/canonical-worker-ipc-diagnosis-20261016-state577.json /
SHA2566002b787309000f86729529308d165010f4643181ac0a18b8ac1d804dc821bec.
Checkpoint cp_3f883c2aeb194cd0bd8d615ca78f374f / state579.

## Complete administrator commands (NOT executed by Codex)

First inspect preserved records, read-only:

```bash
set -euo pipefail
sudo /usr/bin/python3.12 -I -S - <<'PY'
import ast, hashlib, json, os, pathlib, stat, subprocess
P=pathlib.Path
assert os.getuid()==os.geteuid()==0
base=P('/run/ai-canonical-worker-wbtl7xh5')
frozen=P('/root/ai-canonical-worker-3a5eac8c037c.py')
def read(p):
    with os.fdopen(os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
        a=os.fstat(f.fileno())
        assert stat.S_ISREG(a.st_mode) and a.st_nlink==1 and 0<a.st_size<=131072
        assert a.st_uid==0 and not a.st_mode&0o022
        body=f.read(131073);b=os.fstat(f.fileno())
    assert len(body)==a.st_size
    assert (a.st_ino,a.st_size,a.st_mtime_ns,a.st_ctime_ns)==(b.st_ino,b.st_size,b.st_mtime_ns,b.st_ctime_ns)
    return body
old=read(base/'result.json');code=read(frozen)
assert hashlib.sha256(code).hexdigest()=='3a5eac8c037cdc4ef45216f5585d5a45fd0257fdf5b17ea2dd0eac048e31f7a9'
print('ORIGINAL_RESULT',old.decode())
print('ORIGINAL_SHA256',hashlib.sha256(old).hexdigest())
tree=ast.parse(code)
pins=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='PINS' for t in n.targets))
for name,expected in pins.items():
    assert hashlib.sha256(read(base/name)).hexdigest()==expected, name
print('ORIGINAL_FROZEN_RUNTIME_PINS_OK',len(pins))
for name in ('jobs','fixture-results'):
    p=base/name;s=p.lstat()
    print('DIRECTORY',name,'owner',s.st_uid,s.st_gid,'mode',oct(s.st_mode&0o7777),'entries',sorted(x.name for x in p.iterdir())[:40])
record=base/'active-worker-unit.json'
print('PREPARED_UNIT_RECORD_EXISTS',os.path.lexists(record))
if os.path.lexists(record):print('PREPARED_NOT_EXECUTION_PROOF',read(record).decode())
stamp=(base/'result.json').stat().st_mtime
try:
    r=subprocess.run(['/usr/bin/journalctl','--kernel','--no-pager','--output=short-iso','--lines=30',
        '--since=@'+str(int(stamp)-30),'--until=@'+str(int(stamp)+5),
        '--grep=comm="(bwrap|setpriv|python3.12)"'],capture_output=True,timeout=5)
    print('BOUNDED_KERNEL_DIAGNOSTIC',r.returncode,r.stdout[:65536].decode('utf-8','replace'))
except (OSError,subprocess.SubprocessError) as e:print('KERNEL_DIAGNOSTIC_UNAVAILABLE',type(e).__name__)
assert read(base/'result.json')==old and read(frozen)==code
print('ORIGINALS_UNCHANGED; NO TEST, SIGNAL, SERVICE CHANGE OR RESTART PERFORMED')
PY
```

Before the next command, review the exact source as ordinary user:

```bash
set -euo pipefail
/usr/bin/sha256sum /srv/ai-company/repo/deploy/authority/validate_claim_worker.py /srv/ai-company/repo/deploy/authority/claim_fixture_sources.json
/usr/bin/sed -n '1,$p' /srv/ai-company/repo/deploy/authority/validate_claim_worker.py
/usr/bin/sed -n '1,$p' /srv/ai-company/repo/harness/worker_channel.py
```

Then ONE new administrator TEST. Not the old3a5eac command; no overwrite:

```bash
set -euo pipefail
sudo /usr/bin/python3.12 -I -S - <<'PY'
import hashlib, json, os, pathlib, platform, stat, subprocess, tempfile
P=pathlib.Path
assert os.getuid()==os.geteuid()==0 and platform.node()=='aiworker'
source=P('/srv/ai-company/repo/deploy/authority/validate_claim_worker.py')
expected='db687d789f11bb8ad5fc4c7d99dabba1d28c203e343571061939234bf5c31d55'
target=P('/root/ai-canonical-worker-db687d789f11.py')
s=P('/root').lstat()
assert stat.S_ISDIR(s.st_mode) and s.st_uid==0 and not s.st_mode&0o022
assert not os.path.lexists(target), 'STOP: new target exists; never overwrite/retry'
def read(p,private=False):
    with os.fdopen(os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
        a=os.fstat(f.fileno())
        assert stat.S_ISREG(a.st_mode) and a.st_nlink==1 and 0<a.st_size<=131072
        if private:assert a.st_uid==0 and not a.st_mode&0o077
        body=f.read(131073);b=os.fstat(f.fileno())
    assert len(body)==a.st_size
    assert (a.st_dev,a.st_ino,a.st_size,a.st_mtime_ns,a.st_ctime_ns)==(b.st_dev,b.st_ino,b.st_size,b.st_mtime_ns,b.st_ctime_ns)
    return body
originals=[P('/run/ai-canonical-worker-wbtl7xh5/result.json'),
 P('/root/ai-canonical-worker-3a5eac8c037c.py'),
 P('/run/ai-worker-validation-nkow2i91/result.json'),
 P('/run/ai-worker-validation-ufyjuzs_/result.json'),
 P('/root/ai-worker-validation-9b59df7c1d3c.py'),
 P('/root/ai-worker-cancel-fc1bd9c2b9d8.py')]
previous=P('/root/ai-canonical-worker-9ea9eaf63ca7.py')
if os.path.lexists(previous):originals.append(previous)
before={str(p):hashlib.sha256(read(p,True)).hexdigest() for p in originals}
assert before[str(originals[1])]=='3a5eac8c037cdc4ef45216f5585d5a45fd0257fdf5b17ea2dd0eac048e31f7a9'
assert json.loads(read(originals[0],True))['status']=='BLOCKED'
assert json.loads(read(originals[2],True))['actual_worker_tests']=='FAIL'
cancel=json.loads(read(originals[3],True))
assert cancel['actual_worker_tests']=='PASS' and cancel['full_six_case_verdict']=='NOT_REEVALUATED'
assert cancel['tests'][0]['execution_outcome']=='CANCELLED_VERIFIED'
assert cancel['tests'][0]['normal_task_completion'] is False
manifest=P('/srv/ai-company/repo/deploy/authority/claim_fixture_sources.json')
assert hashlib.sha256(read(manifest)).hexdigest()=='aae2e1eac318099d39e8f0a7aa171555f9e2c25cc69f0cc79c59d6b43e9086f9'
body=read(source)
assert hashlib.sha256(body).hexdigest()==expected, 'STOP: source changed'
with os.fdopen(os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb') as f:
    f.write(body);f.flush();os.fsync(f.fileno())
assert hashlib.sha256(read(target,True)).hexdigest()==expected
timed_out=False;hard_killed=False
with tempfile.TemporaryFile() as stdout,tempfile.TemporaryFile() as stderr:
    proc=subprocess.Popen(['/usr/bin/python3.12','-I','-S','-B',str(target),'--run'],cwd='/',
        env={'PATH':'/usr/bin:/bin','HOME':'/nonexistent','LANG':'C.UTF-8'},
        stdin=subprocess.DEVNULL,stdout=stdout,stderr=stderr)
    try:
        try:proc.wait(timeout=180)
        except subprocess.TimeoutExpired:
            timed_out=True;proc.terminate()
            try:proc.wait(timeout=60)
            except subprocess.TimeoutExpired:
                hard_killed=True;proc.kill();proc.wait(timeout=10)
    finally:
        assert all(hashlib.sha256(read(p,True)).hexdigest()==before[str(p)] for p in originals), 'STOP: historical Evidence changed'
    stdout.seek(0);stderr.seek(0)
    out=stdout.read(1048577);err=stderr.read(131073)
print('HISTORICAL_EVIDENCE_UNCHANGED',json.dumps(before,sort_keys=True))
print(out[:1048576].decode('utf-8','replace'))
print('GUARDIAN_STDERR',err[:131072].decode('utf-8','replace'))
if timed_out:print('OUTER_TIMEOUT UNKNOWN; hard_killed=',hard_killed,'No automatic retry or extra unit stop')
overflow=len(out)>1048576 or len(err)>131072
if overflow:print('WRAPPER_OUTPUT_LIMIT UNKNOWN; preserve Root artifacts')
if proc.returncode==0 and not timed_out and not overflow:
    result=json.loads(out)
    assert result['status']=='PASS' and result['control_exit']==0
    assert result['fixture_cleanup']['descendants']=='VERIFIED_NAMESPACE_TERMINATED'
    proof=result['worker']['worker_cleanup']
    assert proof['verified'] and (proof['worker_uid'],proof['worker_gid'])==(996,988)
    print('ONE UID996 DEVELOPMENT TEST PASS; NOT LIVE, REVIEW, PRODUCTION OR VERIFIED')
raise SystemExit(124 if timed_out else 1 if overflow else proc.returncode)
PY
```
