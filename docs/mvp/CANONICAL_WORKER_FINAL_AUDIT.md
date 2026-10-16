# Canonical Worker TEST — final code audit, 2026-10-16

Current administrator handoff after the measured Bubblewrap parent-permission
fix: [CANONICAL_WORKER_BWRAP_RETEST.md](CANONICAL_WORKER_BWRAP_RETEST.md).
No historical command below is the next TEST command.

**Historical, superseded command:** the administrator executed3a5eac once and
received BLOCKED at /run/ai-canonical-worker-wbtl7xh5/result.json. Do NOT rerun
the old command below or overwrite its frozen entry/result. Current diagnosis,
private-tmp permission correction and new identity are in
[CANONICAL_WORKER_IPC_DIAGNOSIS.md](CANONICAL_WORKER_IPC_DIAGNOSIS.md).
All earlier preparation/test claims below retain their original DEV-only scope.

Scope: the three requested boundaries only. No administrator command was run.
Actual UID996 canonical E2E is still NOT_RUN; code preparation is not execution.
Old frozen9b59df/fc1bd9/9ea9ea files and all prior Evidence are preserved.
**Do not use the old9ea9ea command: the source/runtime changed.**

## Findings and minimal corrections

1. **Confirmed defect:** `WorkerChannel.expected_worker` was an unreachable
   assignment after serve_once.return, not a class/instance default. connect()
   did not initialize it. DEV tests explicitly set1001 and masked an actual
   administrator-path AttributeError. It is now initialized to trusted996/988
   in WorkerChannel.__init__, not from messages/customer labels. Regressions
   exercise connect/default exchange without changing expected_worker; matching
   synthetic996 succeeds as TEST, wrong UID remains UNKNOWN. This is not an
   actual Root/UID996 attestation.

2. **Fixture trace:** administrator_scenario → LocalContextDeliveryTests.setUp →
   ManagedFixture.setup_managed → ProductWebFixture → VerificationFixture:
   TempRepo creates distinct temporary control/customer Git roots; company.db,
   harness.db and SessionStore are beneath the temporary control root.
   AuthFixture creates a separate TemporaryDirectory, synthetic registry/grants
   and operator-auth.db. Gateway managed data is in a root-derived private
   temporary customer-knowledge path. HTTP binds only loopback port0. dispatch()
   uses that explicit root and forbids _invoke_supervisor. doCleanups closes
   HTTP/thread/DBs and removes only fixture/managed directories. setUp is now
   inside try/finally; PRAGMA database_list and path checks verify these exact
   bindings. Normal fixture code does not target live DBs/tasks/services.

   However, the old child imported a mutable repository as UID1001, which owns
   live state. New code freezes a reviewed194-file Python manifest, including
   non-imported verification_test_runner.py read by profile_definition. No
   .git, DB, Vault, credentials, principal registry, env file or .pyc is copied.
   Root copies/hash-checks source before use. CP Python runs from read-only
   /fixture-code, private PID/network/tmp and /results as its only retained
   writable output. Host /srv,/home,/run and service sockets are not mounted.
   Git user/global configuration is disabled and stdin is reset to /dev/null
   after duplicating the inherited IPC descriptor. Actual DEV namespace tests
   verify read-only code, absent live paths, Context preparation, per-packet
   UID identity and complete fixture cleanup. Output is TEST data only.

   The Root variant deliberately retains the guardian's USER namespace so
   Root's SCM_CREDENTIALS UID0 stays distinguishable; overflow UID65534 is NOT
   trusted as Root. Root runs only fixed native Bubblewrap/setpriv setup, then
   setpriv drops real/effective UID/GID to1001, supplementary groups and all
   capabilities, with no-new-privileges BEFORE Python fixture code. Bootstrap
   asserts UID/GID/groups/CapEff0 and the same user namespace. Executable/parent
   ownership checks cover bwrap/setpriv/python. Root never imports fixture code.
   The installed bwrap0.9.0 official implementation confirms its automatic user
   namespace rule excludes a root caller; the bootstrap still fails closed if
   this environment differs. [Official source](https://raw.githubusercontent.com/containers/bubblewrap/v0.9.0/bubblewrap.c).
   Ordinary DEV namespace tests use an explicit test-only unprivileged setup;
   they do not claim the administrator native setup was executed.

3. **Failure/timeout:** the old outer subprocess.run timeout could SIGKILL the
   guardian without unwinding cleanup. Guardian now handles SIGTERM/SIGINT and
   a150s internal deadline by unwinding the SAME sandbox finally. serve_once
   always exports exact-unit cleanup diagnostics and attempts exact-unit abort
   if the execution loop failed before finish. Unproven teardown stays UNKNOWN;
   no result/test/review promotion. The systemd-run client kill wait is bounded.
   Fixture session/PID namespace teardown is bounded; lingering/unknown fixture
   process also forces UNKNOWN. No operational unit/name is stopped.

   The new administrator wrapper requests SIGTERM on outer180s timeout, permits
   60s for cleanup, then only if still hung hard-kills that guardian and reports
   UNKNOWN/exit124. An uncatchable SIGKILL/host loss cannot supply an exit
   witness. Worker RuntimeMax30s/KillMode control-group remains a containment
   backstop, NOT proof of cleanup. A Root-private O_EXCL active-worker-unit.json
   records the guardian PID and exact random unit BEFORE start for diagnosis;
   PREPARED is neither execution nor cleanup proof. Hard-timeout code below
   only reports that exact identity, never bulk-stops units.

The original UID996 five-case PASS and separate cancel-only PASS remain their
original scopes. They are not rerun/reclassified as one6-case PASS. Credential
Isolation NOT_PROVEN; same UID0600 readability remains unresolved. Gate DENY,
SELF_INTEGRITY TAMPERED, Task373 BLOCKED, Review/funding/adoption/LIVE blocked.
No AI/login/API/subscription use, service restart/activation, baseline change or
protected adoption. No UI changes; current Chromium/T4 NOT_RUN (prior results
retained). This audit is not an independent governed Review or deployment.

## New exact source / administrator command

Guardian SHA256 **3a5eac8c037cdc4ef45216f5585d5a45fd0257fdf5b17ea2dd0eac048e31f7a9**.
New private target **/root/ai-canonical-worker-3a5eac8c037c.py**.
Fixture manifest SHA256 **40159246a64b6ec30843b3f90cea62ab9c40e857201ca949a6d526e02133d44e**.
Root runtime pins are literal in that guardian. Never reuse the old candidate.

Read all changed execution code and the fixture manifest before administrator
execution (ordinary account, read-only):

```bash
set -euo pipefail
printf '%s\n' '3a5eac8c037cdc4ef45216f5585d5a45fd0257fdf5b17ea2dd0eac048e31f7a9  /srv/ai-company/repo/deploy/authority/validate_claim_worker.py' '40159246a64b6ec30843b3f90cea62ab9c40e857201ca949a6d526e02133d44e  /srv/ai-company/repo/deploy/authority/claim_fixture_sources.json' | /usr/bin/sha256sum --check
for source in /srv/ai-company/repo/harness/worker_channel.py /srv/ai-company/repo/harness/verification_sandbox.py /srv/ai-company/repo/deploy/authority/worker_profile.py /srv/ai-company/repo/deploy/authority/validate_claim_worker.py /srv/ai-company/repo/deploy/authority/claim_fixture_sources.json /srv/ai-company/repo/tests/test_worker_claim_context.py; do
 /usr/bin/sed -n '1,$p' "$source"
done
```

After review, one copyable command in the separate administrator terminal:

```bash
set -euo pipefail
sudo /usr/bin/python3.12 -I -S - <<'PY'
import hashlib, json, os, pathlib, platform, re, stat, subprocess
P=pathlib.Path
assert os.geteuid()==0 and platform.node()=='aiworker'
source=P('/srv/ai-company/repo/deploy/authority/validate_claim_worker.py')
expected='3a5eac8c037cdc4ef45216f5585d5a45fd0257fdf5b17ea2dd0eac048e31f7a9'
target=P('/root/ai-canonical-worker-3a5eac8c037c.py')
root=P('/root').lstat()
assert stat.S_ISDIR(root.st_mode) and root.st_uid==0 and not root.st_mode&0o022
assert not os.path.lexists(target), 'Target exists: STOP; no overwrite or blind retry'
def read(path, private=False):
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
        a=os.fstat(f.fileno())
        assert stat.S_ISREG(a.st_mode) and a.st_nlink==1 and 0<a.st_size<=131072
        if private:assert a.st_uid==0 and not a.st_mode&0o077
        body=f.read(131073);b=os.fstat(f.fileno())
    assert len(body)==a.st_size
    assert (a.st_dev,a.st_ino,a.st_size,a.st_mtime_ns,a.st_ctime_ns)==(b.st_dev,b.st_ino,b.st_size,b.st_mtime_ns,b.st_ctime_ns)
    return body
originals=[P('/run/ai-worker-validation-nkow2i91/result.json'),P('/run/ai-worker-validation-ufyjuzs_/result.json'),P('/root/ai-worker-validation-9b59df7c1d3c.py'),P('/root/ai-worker-cancel-fc1bd9c2b9d8.py')]
previous=P('/root/ai-canonical-worker-9ea9eaf63ca7.py')
if os.path.lexists(previous):originals.append(previous)
before={str(p):hashlib.sha256(read(p,True)).hexdigest() for p in originals}
old=json.loads(read(originals[0],True));cancel=json.loads(read(originals[1],True))
assert old['actual_worker_tests']=='FAIL'
assert cancel['actual_worker_tests']=='PASS' and cancel['full_six_case_verdict']=='NOT_REEVALUATED'
assert cancel['tests'][0]['execution_outcome']=='CANCELLED_VERIFIED'
assert cancel['tests'][0]['normal_task_completion'] is False
manifest=P('/srv/ai-company/repo/deploy/authority/claim_fixture_sources.json')
assert hashlib.sha256(read(manifest)).hexdigest()=='40159246a64b6ec30843b3f90cea62ab9c40e857201ca949a6d526e02133d44e'
body=read(source)
assert hashlib.sha256(body).hexdigest()==expected, 'Source changed: STOP'
with os.fdopen(os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb') as f:
    f.write(body);f.flush();os.fsync(f.fileno())
assert hashlib.sha256(read(target,True)).hexdigest()==expected
prior_dirs={str(p) for p in P('/run').glob('ai-canonical-worker-*')}
proc=subprocess.Popen(['/usr/bin/python3.12','-I','-S','-B',str(target),'--run'],cwd='/',
    env={'PATH':'/usr/bin:/bin','HOME':'/nonexistent','LANG':'C.UTF-8'},
    stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
timed_out=False;hard_killed=False
try:
    try:out,_=proc.communicate(timeout=180)
    except subprocess.TimeoutExpired:
        timed_out=True;proc.terminate()
        try:out,_=proc.communicate(timeout=60)
        except subprocess.TimeoutExpired:
            hard_killed=True;proc.kill();out,_=proc.communicate(timeout=10)
finally:
    assert all(hashlib.sha256(read(p,True)).hexdigest()==before[str(p)] for p in originals), 'Historical Evidence changed: STOP'
print('HISTORICAL EVIDENCE UNCHANGED',json.dumps(before,sort_keys=True))
print(out)
if timed_out:
    print('EXTERNAL_TIMEOUT: UNKNOWN, not PASS. hard_killed=',hard_killed)
    for folder in P('/run').glob('ai-canonical-worker-*'):
        if str(folder) in prior_dirs:continue
        receipt=folder/'active-worker-unit.json'
        if not os.path.lexists(receipt):continue
        value=json.loads(read(receipt,True))
        if value.get('guardian_pid')==proc.pid and re.fullmatch(r'ai-verification-[0-9a-f]{32}\.service',value.get('unit','')):
            print('EXACT_UNIT_FOR_DIAGNOSIS_ONLY',json.dumps(value,sort_keys=True))
raise SystemExit(124 if timed_out else proc.returncode)
PY
```

Success requires new Root result statusPASS, fixture exit0/cleaned namespace,
actual UID996 kernel lifetime/empty-cgroup proof, canonical Task/Claim/Unit/
Context/Run/Evidence references and GateDENY. No AI call or production activation.
Any hash/account/setup failure stops before execution; retain new artifacts.
Unknown cleanup/hard kill is not success. Never delete/replace frozen targets or
repeat OS installation. /run records are ephemeral across reboot. Return the
whole new output (no credentials); do not blindly retry a failed invocation.
