# Canonical Worker Bubblewrap parent fix — 2026-10-16

Start state579 / cp_3f883c2aeb194cd0bd8d615ca78f374f. This is the CURRENT
handoff; old9ea/3a5/db687 frozen commands are historical and MUST NOT be reused.
Old source/result/Evidence files remain unchanged.

## Confirmed environment observation / scope

Administrator reports Root-owned implicit /usr0700 in Bubblewrap: UID1001 gets
EACCES executing true/python, while those executables work outside. Their
minimal Root/setpriv test passed with explicit /usr0755, /lib640755 and existing
private tmp1777; UID1001 Python and private tmp write PASS / exit0. This is
USER_REPORTED MINIMAL BWRAP evidence, NOT a canonical Task/Claim/Worker996 PASS.

Directly observed new historical report: /run/ai-canonical-worker-fp4rvvy9/result.json,
Root0600/1651bytes, content unreadable by DEV1001. User reports canonical UNKNOWN.
Retain that outcome and /root/ai-canonical-worker-db687d789f11.py; no rewriting
the earlier BLOCKED, full-five PASS/one FAIL, or separate cancel-only PASS.
The previous tmp-write diagnosis remains a real separate defect, not the proven
exclusive cause of the first Root execution failure. Earlier uncertainty remains.

## Exact minimum code change

fixture_command creates these PRIVATE parents BEFORE existing readonly mounts:

```text
--perms 0755 --dir /usr
--perms 0755 --dir /lib64
...
--size 134217728 --perms 1777 --tmpfs /tmp
--ro-bind /usr/bin /usr/bin
--ro-bind /usr/lib /usr/lib
--ro-bind /lib64/ld-linux-x86-64.so.2 /lib64/ld-linux-x86-64.so.2
```

No host /usr,/lib64,/tmp chmod. No new mounts exposing host stores. Root native
setup→setpriv1001/groups cleared/caps bounded/NNP BEFORE Python is unchanged.
Worker996 remains separate; private PID/net/IPC/UTS, readonly code/source, scoped
Context, per-packet SCM_CREDENTIALS, Claim/contract/source/knowledge lease checks,
bounded error output, pidfd/PIDns and separate exact-unit cgroup proof remain.
No change to channel/profile/Harness/Authority/Gate code or to eight runtime pins
and the194-source fixture manifest. No new launcher/service/database/engine.

## Focused results

**98 PASS /52.575s / FAIL0 ERROR0**, nine modules (the previous focused95 plus
three new tests; counts not added across runs). New regressions assert exact
option ordering, both0755 parents/tmp1777, unchanged Root security flags and
no PASS without actual Worker cleanup. Actual DEV1001 process under umask0077
executes Python, creates/queries temporary SQLite, cannot write frozen source,
sees no /srv,/home,/run, cannot reach a parent-host loopback listener, has cap0
and NNP1, uses separate PID/net/IPC/UTS namespaces, then has pidfd-confirmed PIDns
init exit. This is NOT Root/setpriv or UID996 proof. No external network calls.

Existing stdout/stderr/early-exit/IPC/timeout/namespace teardown/Worker refusal
regressions passed unchanged. compileall/diff/pins PASS. Actual DEV capture:
_workspace/mvp-bwrap-parents/dev-ef40ea4de9974763acd07b4e58b98a2e/mount-contract.json.
Evidence: docs/evidence/canonical-worker-bwrap-parents-20261016-state579.json,
PARTIAL. Administrator Bash and embedded Python syntax are checked, NOT executed.

## Exact new identity

- Guardian SHA256: 2c0ee11371ecd1f08e90ce09aa6e7bd34f2ab52616cb055ab0832182dc745f5f
- NEW reserved Root target: /root/ai-canonical-worker-2c0ee11371ec.py (not created by Codex)
- Fixture manifest: aae2e1eac318099d39e8f0a7aa171555f9e2c25cc69f0cc79c59d6b43e9086f9

The command below is a new manual ONE development TEST, not production install.
It uses exact pinned stdlib Root code, read-only frozen fixture Python as1001
and actual996 transient Worker. Sensitive files remain explicit0600. A known
0022 creation mask is limited to the new guardian child (no host chmod or system
policy change); Bubblewrap's private parents still have explicit modes.

Success requires actual Root resultPASS/control_exit0, observed Fixture PIDns
init pidfd exit, Worker996/GID988 exact invocation/pidfd/cgroup verified cleanup,
canonical Task/Claim/Unit/Context/Run/Evidence refs and GateDENY. UNKNOWN or failed
inner evidence remains unchanged and is NOT success. Outer timeout always gives
UNKNOWN/exit124; hard-kill is NOT cleanup proof. Never retry the same target or
stop arbitrary units. Return complete output on failure.

AI0, Credential Isolation NOT_PROVEN, SELF_INTEGRITY TAMPERED, Task373 BLOCKED2/2,
Review/LIVE BLOCKED and T4 NOT_RUN remain. full-six NOT_REEVALUATED. No login,
Provider call, operational Launcher, restart, adoption or baseline advancement.
New Root/UID996 canonical retest NOT_RUN. GUI unchanged/Chromium NOT_RUN.

Canonical Evidence ev_e58f5851a55c476ab0435b938f4b348a / PARTIAL /
SHA256a13fc42cc797a1aec450986eb3cf8965c2d91ae08acb87231af3f8e2a54faf57.
Checkpoint cp_24883a67fbe8471da9c38f8cfd788d99 / state581.

## Complete read-only source / evidence review

This first block needs no administrator privileges and does not import repo code:

```bash
set -euo pipefail
printf '%s\n' \
 '2c0ee11371ecd1f08e90ce09aa6e7bd34f2ab52616cb055ab0832182dc745f5f  /srv/ai-company/repo/deploy/authority/validate_claim_worker.py' \
 'aae2e1eac318099d39e8f0a7aa171555f9e2c25cc69f0cc79c59d6b43e9086f9  /srv/ai-company/repo/deploy/authority/claim_fixture_sources.json' \
 'a13fc42cc797a1aec450986eb3cf8965c2d91ae08acb87231af3f8e2a54faf57  /srv/ai-company/repo/docs/evidence/canonical-worker-bwrap-parents-20261016-state579.json' \
 | /usr/bin/sha256sum --check
/usr/bin/python3.12 -I -S - <<'PY'
import ast, hashlib, json, pathlib
root=pathlib.Path('/srv/ai-company/repo')
body=(root/'deploy/authority/validate_claim_worker.py').read_bytes()
assert hashlib.sha256(body).hexdigest()=='2c0ee11371ecd1f08e90ce09aa6e7bd34f2ab52616cb055ab0832182dc745f5f'
tree=ast.parse(body)
pins=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='PINS' for t in n.targets))
for name,expected in pins.items():
    assert hashlib.sha256((root/name).read_bytes()).hexdigest()==expected,name
manifest=(root/'deploy/authority/claim_fixture_sources.json').read_bytes()
assert hashlib.sha256(manifest).hexdigest()=='aae2e1eac318099d39e8f0a7aa171555f9e2c25cc69f0cc79c59d6b43e9086f9'
files=json.loads(manifest)['files']
assert len(pins)==8 and len(files)==194
for name,expected in files.items():
    assert hashlib.sha256((root/name).read_bytes()).hexdigest()==expected,name
print('READ_ONLY_CHECK: 8 runtime / 194 fixture hashes PASS; no repository code imported')
PY
/usr/bin/sed -n '1,$p' /srv/ai-company/repo/deploy/authority/validate_claim_worker.py
/usr/bin/sed -n '1,$p' /srv/ai-company/repo/tests/test_worker_ipc_diagnostics.py
/usr/bin/sed -n '1,$p' /srv/ai-company/repo/docs/evidence/canonical-worker-bwrap-parents-20261016-state579.json
```

## Complete NEW administrator ONE-SHOT TEST (not executed by Codex)

Run only after review and successful preflight. A hash/status/account mismatch
stops execution; do not edit history to satisfy an assertion. The Frozen target
is created O_EXCL/0600 and never reused. Return full output on error; no blind retry.

```bash
set -euo pipefail
sudo /usr/bin/python3.12 -I -S - <<'PY'
import hashlib, json, os, pathlib, platform, stat, subprocess, tempfile
P=pathlib.Path
assert os.getuid()==os.geteuid()==0 and platform.node()=='aiworker'
source=P('/srv/ai-company/repo/deploy/authority/validate_claim_worker.py')
expected='2c0ee11371ecd1f08e90ce09aa6e7bd34f2ab52616cb055ab0832182dc745f5f'
target=P('/root/ai-canonical-worker-2c0ee11371ec.py')
s=P('/root').lstat()
assert stat.S_ISDIR(s.st_mode) and s.st_uid==0 and not s.st_mode&0o022
assert not os.path.lexists(target), 'STOP: new target exists; do not overwrite or retry'
def read(p,private=False):
    with os.fdopen(os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
        a=os.fstat(f.fileno())
        assert stat.S_ISREG(a.st_mode) and a.st_nlink==1 and 0<a.st_size<=131072
        if private:assert a.st_uid==0 and not a.st_mode&0o077
        body=f.read(131073);b=os.fstat(f.fileno())
    assert len(body)==a.st_size
    assert (a.st_dev,a.st_ino,a.st_size,a.st_mtime_ns,a.st_ctime_ns)==(b.st_dev,b.st_ino,b.st_size,b.st_mtime_ns,b.st_ctime_ns)
    return body
originals=[
 P('/run/ai-canonical-worker-fp4rvvy9/result.json'),
 P('/root/ai-canonical-worker-db687d789f11.py'),
 P('/run/ai-canonical-worker-wbtl7xh5/result.json'),
 P('/root/ai-canonical-worker-3a5eac8c037c.py'),
 P('/run/ai-worker-validation-nkow2i91/result.json'),
 P('/run/ai-worker-validation-ufyjuzs_/result.json'),
 P('/root/ai-worker-validation-9b59df7c1d3c.py'),
 P('/root/ai-worker-cancel-fc1bd9c2b9d8.py')]
previous=P('/root/ai-canonical-worker-9ea9eaf63ca7.py')
if os.path.lexists(previous):originals.append(previous)
before={str(p):hashlib.sha256(read(p,True)).hexdigest() for p in originals}
assert before[str(originals[1])]=='db687d789f11bb8ad5fc4c7d99dabba1d28c203e343571061939234bf5c31d55'
assert before[str(originals[3])]=='3a5eac8c037cdc4ef45216f5585d5a45fd0257fdf5b17ea2dd0eac048e31f7a9'
assert json.loads(read(originals[0],True))['status']=='UNKNOWN'
assert json.loads(read(originals[2],True))['status']=='BLOCKED'
assert json.loads(read(originals[4],True))['actual_worker_tests']=='FAIL'
cancel=json.loads(read(originals[5],True))
assert cancel['actual_worker_tests']=='PASS'
assert cancel['full_six_case_verdict']=='NOT_REEVALUATED'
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
        env={'PATH':'/usr/bin:/bin','HOME':'/nonexistent','LANG':'C.UTF-8'},umask=0o022,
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
overflow=len(out)>1048576 or len(err)>131072
if timed_out:print('CANONICAL_RETEST=UNKNOWN; OUTER_TIMEOUT; hard_killed=',hard_killed)
if overflow:print('CANONICAL_RETEST=UNKNOWN; WRAPPER_OUTPUT_LIMIT')
if proc.returncode!=0:print('CANONICAL_RETEST=UNKNOWN; original inner failure retained; no automatic retry')
if proc.returncode==0 and not timed_out and not overflow:
    result=json.loads(out)
    assert result['status']=='PASS' and result['control_exit']==0
    assert result['fixture_cleanup']['descendants']=='VERIFIED_NAMESPACE_TERMINATED'
    assert result['fixture_cleanup']['namespace_init_pidfd_exited'] is True
    proof=result['worker']['worker_cleanup']
    assert proof['verified'] and (proof['worker_uid'],proof['worker_gid'])==(996,988)
    assert proof['processes'] and all(p['pidfd_exited'] for p in proof['processes'])
    assert proof['cgroup']['status'] in ('EMPTY','REMOVED')
    summary=json.loads(result['control_fixture_output'])
    assert summary['task_id']>0 and summary['claim_id'].startswith('ec_')
    assert summary['execution_unit_id'] and summary['context_id'] and summary['run_id']
    assert summary['evidence_events'] and summary['gate']=='DENY'
    print('ONE UID996 CANONICAL DEVELOPMENT TEST PASS; GATE DENY; NOT LIVE/REVIEW/PRODUCTION VERIFIED')
raise SystemExit(124 if timed_out else 1 if overflow else proc.returncode)
PY
```
