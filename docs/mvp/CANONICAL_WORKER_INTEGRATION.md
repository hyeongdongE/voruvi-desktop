# Canonical Task → dedicated Worker integration

**Superseded administrator command:** final requested code audit found the
missing expected_worker default and strengthened frozen Fixture/failure paths.
Do NOT use the9ea9ea command below. Its source/results remain history. Use the
new reviewed hash/Root target and complete command in
[CANONICAL_WORKER_FINAL_AUDIT.md](CANONICAL_WORKER_FINAL_AUDIT.md).

2026-10-16. Status: **PARTIAL / development transport implemented; actual UID996
canonical end-to-end execution NOT_RUN pending separate administrator TEST**.
Production Launcher is NOT installed/enabled. No AI, login, adoption or restart.

## Current evidence, without rewriting history

Administrator reports `/run/ai-worker-validation-ufyjuzs_/result.json`: selected
cancel_detached PASS, CANCELLED_VERIFIED, normal_task_completion=false, exact
stop ACKNOWLEDGED, four pidfd exit witnesses, cgroup REMOVED/no residual PIDs.
Its actual metadata is Root:Root0600/12940 bytes. Current UID1001 cannot read
the raw record; these details are **USER_REPORTED**, not an invented local run.
The old `/run/ai-worker-validation-nkow2i91/result.json` full-suite FAIL,
Root frozen9b59df…/fc1bd9… and earlier Evidence are untouched. The five earlier
PASS and this separate cancel PASS are NOT one six-case PASS:
`full_six_case_verdict=NOT_REEVALUATED`.

`validate_worker_isolation.janitor_cleanup` now records fresh exact-unit state,
cgroup and pidfd observations after its own stop. CalledProcessError is only
explained as ALREADY_REMOVED_AFTER_VERIFIED_CANCELLATION when explicit unit
not-found, no members, all anchored pidfds exited AND the earlier independent
cancel proof verifies. Stop timeout, manager unavailable, missing witnesses,
loaded-unit failure and residual processes remain unsuccessful. No historical
janitor error is silently erased. Current source changed; old frozen commands
are historical, not an instruction to rerun them with new runtime bytes.

## Actual implementation audit

| Boundary | Existing implementation / connection |
|---|---|
| GUI/Work Request | Existing verification workspace and authenticated Web adapters, Project/task scopes, command receipt, Origin/CSRF/idempotency; GUI never invokes a CLI directly |
| Approved criteria/source | `harness.verification_contract`: canonical `verification_contracts` task_id PK, series_task_id/version/criteria hash, exact approved Commit/fingerprint and Company approval proof; this is the existing MVP contract equivalent, not a second Living Outcome Contract store |
| Admission/claim/budget | `ReadyTaskDispatcher.dispatch_once` → `execution_authority.claim_task` / materialize unit / existing atomic budget reservation → existing verification branch |
| Knowledge | `KnowledgeWorkspace.local_context_delivery` → Gateway/task_contexts/Context Compiler, owner+Project scope, Raw consent, exact ID/version/hash, active session and current store revision |
| Execution | `verification_execution.execute` → committed-only snapshot → authenticated delivery; Task/approval/profile/Claim/Unit/source and knowledge leases now revalidated throughout, also for runs without private knowledge |
| Privilege boundary | NEW small adapter `dedicated_worker_delivery` → `worker_channel` → EXISTING `verification_sandbox.run` with internal fixed `worker_profile` service-manager port. No new task queue/DB/state machine/Gate |
| Result | Existing verification result artifact → SessionStore.register_evidence → event/run → existing Gate. DEVELOPMENT transport is deliberately UNATTESTED_CUSTOMER_RUNNER, never trusted Test or Review |

Previously `canonical_launcher=NOT_INSTALLED_NOT_TESTED` because the fixed
production executable is absent and the old staged root entry lacks current
Contract/Knowledge leases and cgroup containment. Worker996 has no user manager
bus either. The finite administrator resource test has no canonical Claim.
The existing canonical tests use caller UID1001's user manager. Therefore
combining their labels would falsely claim UID996 canonical execution.

The new development adapter bridges that specific gap without installing the
legacy sudo launcher. **No broad sudoers exception, setuid executable, Docker
socket, system service control grant, network listener or privileged generic
shell/argv/path API is added.** A manually started frozen guardian gets exactly
one inherited Unix SOCK_SEQPACKET channel. Per-packet Linux SCM_CREDENTIALS
checks sender UID1001/Root0 after setuid; socket-creation SO_PEERCRED alone would
be wrong. Production cannot discover/start this guardian automatically.

## Bound inputs / execution policy

- Existing Task/contract task ID, series/version/hash, session and customer
  scope/Project, Claim/Unit, exact Commit and source fingerprint, Context ID,
  manifest/config/text/package hashes and Knowledge references remain bound.
- Only committed regular source files (existing 1000-file/16MiB ceiling) and
  the bounded selected Context cross IPC. No host source pathname, shell, env,
  Provider, UID, executable or resource override is accepted from the message.
- Root independently validates byte hashes, profile/limits, expiry ≤120sec and
  snapshot fingerprint, freezes copies in its new /run directory, and executes
  only administrator-hash-pinned runtime files. No full Vault or canonical DB
  is mounted. Context/Worker output is never interpreted as Authority.
- Root uses systemd User996/Group988, no supplementary privilege, memory256MiB,
  swap0, tasks16, CPU50%, runtime30sec, stop2sec, KillMode=control-group,
  NoNewPrivileges, PrivateNetwork/PrivateTmp, ProtectSystem/Home, then the
  existing Bubblewrap worker/read-only source/profile (not an AI sandbox).
- The SAME Harness loop polls a live canonical lease; disconnection/expiry/
  revocation fails closed. Each channel handles one Claim only, no reconnect
  replay. Root watches exact InvocationID, kernel UID/start ticks/pidfds and
  recursive cgroup membership; finish requires all witnessed processes exited,
  no members and exact manager exit/GC. Unknown cleanup or lost guardian keeps
  Harness reservation UNKNOWN, even though model-call cost is deterministically0.
- Cancellation is CANCELLED/non-PASS, never normal completion. Existing rigorous
  detached-child validator remains a separate diagnostic; ordinary development
  execution or a cleanup receipt alone is NOT the old cancellation proof.
- The internal `_service` and `_test_runner` seams are not Web request fields.
  DEV tests override peer/UID only explicitly inside tests and label traces
  ACTUAL_DEV_UID_NOT_996. Actual Worker/production trust cannot be inferred.

## Credentials / operating services

Credential Isolation remains **NOT_PROVEN**: identical Worker UID can read its
0600 files. No account auth is provisioned. This no-network deterministic
profile exposes no home or credential mounts, but is NOT an approved Claude/
Codex profile. Provider auth and untrusted tool execution need separately
authorized process/filesystem boundaries; never copy operator sessions or put
customer auth in this shared Worker home. No customer login/AI/subscription/API
use occurred. Existing adapters, independent Review and financial policies stay.

Dispatcher remains failed, Result exit-code/NRestarts4, since2026-10-05.
Existing journal traces BudgetExhausted live_units5/4 during unit materialization.
This is historical, not today's measured occupancy. No restart/config change.
Disposable `dispatch_once` in tests does not need the production service.
SELF_INTEGRITY TAMPERED / Task373 BLOCKED2/2 / maintenance Review funding and
protected adoption blocked / full T4 NOT_RUN remain unchanged.

## One-time administrator canonical TEST (NOT production activation)

Why administrator: UID1001 cannot create a system transient unit as UID996;
there is no installed privileged bridge. This command creates no account, CLI
installation, persistent unit, sudoers entry or background listener. It freezes
new code and runs one disposable approved Task/Claim/Context through the actual
same transport and existing Harness. It does NOT consume actual Project10 or
Task373, does not enable production, and still requires Gate DENY.

First inspect the complete source and pinned runtime files (ordinary account):

```bash
set -euo pipefail
printf '%s\n' '9ea9eaf63ca73eb1da48e271861fb1768b66378fc8aafc499e9db1dc6de1e957  /srv/ai-company/repo/deploy/authority/validate_claim_worker.py' | /usr/bin/sha256sum --check
for source in \
 /srv/ai-company/repo/deploy/authority/validate_claim_worker.py \
 /srv/ai-company/repo/harness/worker_channel.py \
 /srv/ai-company/repo/harness/dedicated_worker_delivery.py \
 /srv/ai-company/repo/deploy/authority/worker_profile.py \
 /srv/ai-company/repo/harness/verification_execution.py \
 /srv/ai-company/repo/harness/verification_sandbox.py; do
 /usr/bin/sed -n '1,$p' "$source"
done
```

Only after review, separate administrator terminal (full command, not executed
by Codex; no password/credential should be sent back):

```bash
set -euo pipefail
sudo /usr/bin/python3.12 -I -S - <<'PY'
import hashlib, json, os, pathlib, platform, stat, subprocess
P=pathlib.Path
assert os.geteuid()==0 and platform.node()=='aiworker'
source=P('/srv/ai-company/repo/deploy/authority/validate_claim_worker.py')
expected='9ea9eaf63ca73eb1da48e271861fb1768b66378fc8aafc499e9db1dc6de1e957'
target=P('/root/ai-canonical-worker-9ea9eaf63ca7.py')
root=P('/root').lstat()
assert stat.S_ISDIR(root.st_mode) and root.st_uid==0 and not root.st_mode&0o022
assert not os.path.lexists(target), 'Frozen target exists: STOP, no overwrite/retry'
def read(path, private=False):
    with os.fdopen(os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),'rb') as f:
        a=os.fstat(f.fileno())
        assert stat.S_ISREG(a.st_mode) and a.st_nlink==1 and 0<a.st_size<=131072
        if private: assert a.st_uid==0 and not a.st_mode&0o077
        body=f.read(131073); b=os.fstat(f.fileno())
    assert len(body)==a.st_size
    assert (a.st_dev,a.st_ino,a.st_size,a.st_mtime_ns,a.st_ctime_ns)==(b.st_dev,b.st_ino,b.st_size,b.st_mtime_ns,b.st_ctime_ns)
    return body
originals=[P('/run/ai-worker-validation-nkow2i91/result.json'),P('/run/ai-worker-validation-ufyjuzs_/result.json'),P('/root/ai-worker-validation-9b59df7c1d3c.py'),P('/root/ai-worker-cancel-fc1bd9c2b9d8.py')]
before={str(p):hashlib.sha256(read(p,True)).hexdigest() for p in originals}
old=json.loads(read(originals[0],True));new=json.loads(read(originals[1],True))
assert old['actual_worker_tests']=='FAIL'
assert new['actual_worker_tests']=='PASS' and new['full_six_case_verdict']=='NOT_REEVALUATED'
assert new['tests'][0]['case']=='cancel_detached' and new['tests'][0]['normal_task_completion'] is False
assert new['tests'][0]['execution_outcome']=='CANCELLED_VERIFIED'
body=read(source)
assert hashlib.sha256(body).hexdigest()==expected, 'Source changed: STOP'
with os.fdopen(os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb') as f:
    f.write(body);f.flush();os.fsync(f.fileno())
assert hashlib.sha256(read(target,True)).hexdigest()==expected
try:
    done=subprocess.run(['/usr/bin/python3.12','-I','-S',str(target),'--run'],cwd='/',
        env={'PATH':'/usr/bin:/bin','HOME':'/nonexistent','LANG':'C.UTF-8'},
        text=True,capture_output=True,check=False,timeout=180)
finally:
    assert all(hashlib.sha256(read(p,True)).hexdigest()==before[str(p)] for p in originals), 'Historical Evidence changed: STOP'
print('HISTORICAL EVIDENCE UNCHANGED',json.dumps(before,sort_keys=True))
print(done.stdout)
if done.stderr:print(done.stderr)
raise SystemExit(done.returncode)
PY
```

Expected **only if actually successful**: new `/run/ai-canonical-worker-*` result
statusPASS, Worker statusPASS with UID996 kernel witnesses/empty cgroup, control
fixture exit0 and actual Task/Claim/Unit/Context/Run/Evidence IDs, GateDENY,
Provider calls0, production_launcher NOT_INSTALLED_NOT_ENABLED. Full six-case
verdict stays NOT_REEVALUATED. Originals' before/after hashes stay unchanged.

If any hash/account/permission/path/witness/timeout check fails, stop and retain
the new Root result, stdout and exact UUID unit. Do not chmod originals or retry
old targets. /run evidence is ephemeral across reboot; provide an authorized
export before reboot if long-term retention is needed. No automatic deletion or
rollback of accounts/CLI is needed: this creates only new TEST artifacts and
random bounded transient units. Unknown teardown is not PASS; inspect only the
reported UUID. Production installation/activation needs a separate decision and
the existing exact-source Review/adoption process; this command is not it.

After administrator output, reconcile the new Root proof with the disposable
canonical trace and Evidence. Then test the remaining negative scenarios through
the dedicated UID boundary, not merely the default UID1001 sandbox. Do not claim
actual UID996 Contract/Context E2E before that first run succeeds. See STATUS for
executed regressions/screenshots and preserved intermediate failures.
