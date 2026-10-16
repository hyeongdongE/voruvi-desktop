# Worker isolation / Launcher validation — 2026-10-16

## Latest: canonical integration staged, not activated

Administrator reports corrected cancel-only UID996 PASS at
/run/ai-worker-validation-ufyjuzs_/result.json. Old full-six FAIL and originals
remain unchanged; full_six_case_verdict NOT_REEVALUATED. Actual metadata observed,
raw Root600 content not readable by current UID. This does not establish a
canonical Claim/Contract/Context execution. Its new integration, DEV tests and
separate administrator command are in
[CANONICAL_WORKER_INTEGRATION.md](CANONICAL_WORKER_INTEGRATION.md). Existing old
commands below remain historical. No installation or production activation.

## Current correction: detached cancellation (do not rerun the old command)

The administrator has now run the old frozen tool: five cases PASS, detached
cancel FAIL, overall FAIL/exit1, original /run/ai-worker-validation-nkow2i91/result.json.
The old file and frozen Root script are preserved, not corrected in place.
[WORKER_CANCELLATION_VERIFICATION.md](WORKER_CANCELLATION_VERIFICATION.md) is the
current correction contract, new hash/Root target and cancel-only revalidation
command. All text/old command below is prior preparation history, NOT an
instruction to overwrite/rerun that original source/result. UID996 revalidation
of the new proof is pending. No six-case PASS is claimed.

Current scope: **PARTIAL**. Real Worker account996/group988 and Root-owned
Claude2.1.284 / Codex0.160.1 exist. The public pinned Claude bytes and all44 Codex
native files/modes/ancestors were revalidated without executing a vendor client.
No installation, login, AI usage or production route change was repeated.

## Preserve the administrator record

Administrator reports B success and C actual Worker access/version tests success.
C as a WHOLE returned exit1 on Harvest InvocationID mismatch; retain that result.
The original Root-private before.json was not readable by this Codex UID and was
not edited/copied/blessed. Original runbook Evidence and its hash remain intact.

Independently observed user-manager evidence:
Harvest Type=oneshot, TriggeredBy=ai-company-knowledge-harvest.timer,
start2026-10-16 11:43:08 KST, exit11:43:11, Result=success, ExecMainStatus0,
InvocationID5e11a0e5c5614852a746958d2518a713. Manager journal corroborates start
and successful finish. Timer remains active/waiting. Later timer cycles can
normally change that identity again. This explains that mismatch; it is NOT a
retroactive C PASS or proof of unrecorded old configuration identity.

The new read-only service_preservation.capture/compare records boot/user/time,
service/timer definitions (including link identity and byte hashes), exact
long-running identities and bounded systemd-manager journal failures.
Only the known Harvest timer's attributable, successful, finished cycle can
explain an InvocationID change. Unknown/failed/running oneshots, timer/config
changes, missing evidence and long-lived PID/InvocationID/restart changes deny.
A legacy baseline without these fields stays incomplete; never overwrite it.
A prior failed Dispatcher is labelled EXISTING_FAILURE_UNCHANGED, NOT healthy.
This is OS diagnostic evidence, not Authority, Review or a Gate.

## Dispatcher read-only finding

ai-company-dispatcher.service failed at2026-10-05 06:43:49 KST, before OS prep.
Its journal shows governor.BudgetExhausted: live_units5/4 during
ExecutionUnit materialization; run_forever records/rethrows the exception,
systemd retries4 times then start-limit failure. No security admission bypass
occurred. Current occupancy is1 (Task332 DB RUNNING, active ledger0); the old
5/4 is historical, not today's measured count. No cleanup/unblock/claim mutation
or service restart was authorized/performed. Automatic production dispatch is
not running. Disposable TEST Dispatcher invocation does not depend on restarting
that service. Production still also requires adopted source and approved policy.

## Permission boundary / next administrator TEST

Codex remains aicompany UID1001, CapEff0. The fixed production entry
/usr/local/libexec/aicompany-worker-launch is absent. Worker user bus
/run/user/996/bus is absent. No UID transition, sudo retry, PAM/login, policy
grant, account reinstall or launcher installation was attempted.

The following **one-time administrator TEST** uses the existing
harness/verification_sandbox.py worker and verification_test_runner.py under
new random transient system units with User996/Group988. It does NOT install or
activate the production Launcher and does NOT consume a canonical Task/Claim.
Existing canonical admission/Context tests remain a separate DEV scope.

Tool source: deploy/authority/validate_worker_isolation.py
SHA256: **9b59df7c1d3cd2162abd94b90d57a0abdea084ee3be9649a5a77655c19be5c07**.
Pinned reused runtime files:
- verification_sandbox.py: 3b128872eb751d53e4dd4a84132e7452ef1b4467eb44bff53554ea61e01ccad7
- verification_test_runner.py: 69870d8448e5ca71f32681b7a8d0f15c66079d733453ff67fd412bed3e5e7884

Review the entire tool before running. Default invocation is PLAN_ONLY.
Root --run accepts no arbitrary path/command; only six literal TEST fixtures:
pass, intentional assertion failure, empty suite, CPU busy/timeout, memory
pressure and cancellation after a detached setsid child reports readiness.
A nonzero exit alone cannot pass the memory/timeout checks: exact systemd
oom-kill/timeout is required. All require actual UID/GID/cgroup/limits evidence
and a removed/unpopulated exact test cgroup. Same-UID0600 TEST-file readability
is measured as a credential-isolation WARNING, never customer-auth isolation.

Resource contract: MemoryMax256MiB/swap0, TasksMax16, CPUQuota50%, runtime30s,
TimeoutStop2s/KillModecontrol-group, NoNewPrivileges/PrivateNetwork/PrivateTmp,
ProtectSystemstrict/ProtectHome. A fresh Root-owned /run/ai-worker-validation-*
contains ONLY public pinned runtime/TEST fixtures and result.json0600. Retain it
for diagnosis; /run is ephemeral across reboot. No source/DB/auth mutation.
It only stops its own UUID test units, never existing services; no restart,
persistent unit, sudoers grant or broad chmod/chown. Failure means BLOCKED,
not host fallback. Expected total test wall time roughly30-45s, not AI usage.

Administrator terminal (source read/hash/copy; no credentials to Codex):

```bash
set -euo pipefail
sudo /usr/bin/python3 -I - <<'PY'
import hashlib, os, pathlib, stat, subprocess
assert os.geteuid() == 0
source = pathlib.Path("/srv/ai-company/repo/deploy/authority/validate_worker_isolation.py")
expected = "9b59df7c1d3cd2162abd94b90d57a0abdea084ee3be9649a5a77655c19be5c07"
target = pathlib.Path("/root/ai-worker-validation-9b59df7c1d3c.py")
root = pathlib.Path("/root").lstat()
assert stat.S_ISDIR(root.st_mode) and root.st_uid == 0 and not root.st_mode & 0o022
assert not os.path.lexists(target), "Previous frozen test exists; stop and inspect, no overwrite"
with os.fdopen(os.open(source,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),"rb") as f:
    info = os.fstat(f.fileno())
    assert stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= 65536
    body = f.read(65537)
assert hashlib.sha256(body).hexdigest() == expected, "Changed source: STOP"
with os.fdopen(os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),"wb") as f:
    f.write(body); f.flush(); os.fsync(f.fileno())
assert hashlib.sha256(target.read_bytes()).hexdigest() == expected
subprocess.run(["/usr/bin/python3","-I",str(target),"--run"],
               cwd="/",env={"PATH":"/usr/sbin:/usr/bin:/bin","LANG":"C.UTF-8"},
               check=True,timeout=240)
PY
```

If the exact frozen target already exists or any error occurs, preserve output
and /run result.json; do not overwrite, reinstall or rerun blindly. No automatic
deletion/account cleanup follows. An interrupted test has RuntimeMax30s and
control-group teardown; if cleanup cannot be verified, keep execution blocked
and inspect only the exact reported UUID unit. Never kill by process name.

## Coverage and remaining gaps

| Requirement | Current evidence / honest scope |
|---|---|
| Worker996/group988, Root CLI bytes/layout | Independently observed/revalidated |
| Worker DB/source/operator access and version | Administrator confirmed C subtests; not rerun by current UID |
| CPU/memory/timeout/full descendant cleanup | Administrator TEST prepared, actual UID996 NOT_RUN |
| Admission/current Claim/Contract/Commit/Knowledge | Existing negative tests rerun in UID1001 DEV; not UID996 production Launcher |
| Other customer/project/revocation/replay/stale Context | Existing scoped Context regression + DEV browser/Runner; no cutover claim |
| Harness/Test/Evidence | Actual existing DEV Task2/Claim/Unit/Run1/Evidence/Gate DENY; see new report |
| Credential isolation | NOT_PROVEN; same UID may read its0600 files. No auth provisioned |
| Production Launcher | NOT_INSTALLED_NOT_TESTED; not authorized to enable |
| Independent Review/VERIFIED/LIVE | BLOCKED, no replacement by TEST PASS |

The existing root Launcher source itself still lacks a proven current
Claim/Contract/Knowledge lease admission and cgroup/resource/cancel/crash path.
Do not execute its legacy naked setuid/exec path to obtain a misleading PASS.
This finite resource TEST validates the reused sandbox backend only; after its
real results, current canonical admission and this backend must be integrated
and tested through the SAME existing Launcher/Harness path, with protected-source
adoption where required. No new privileged execution API or parallel Gate.

## GUI / validation

Read-only server diagnostics now distinguish account/native files present,
Launcher not installed/test not run, Provider authentication not checked,
independent Review blocked. Installation metadata never asserts access proof.
Actual Chromium desktop1440x1050/mobile390x844 EN/KO, pairing/DEV execution/
scoped Context/Evidence/revoke/refreshed state passed; no overflow/scoped axe/
page errors. Screenshots are unique; source logo/deep green/ivory are retained.
Current source/provider execution is not globally VERIFIED. Full T4 NOT_RUN.
