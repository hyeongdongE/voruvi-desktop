# Detached cancellation verification repair — 2026-10-16

Latest administrator-reported result: selected cancel PASS, outcome
CANCELLED_VERIFIED/normal_task_completion=false, ACKNOWLEDGED stop, four pidfd
exits and removed cgroup at /run/ai-worker-validation-ufyjuzs_/result.json.
Actual Root600/12940bytes observed; raw record not readable by Codex UID1001.
Old FAIL/frozen source retained, full-six NOT_REEVALUATED. Janitor classification
is now further tightened with explicit GC and live kernel evidence; no historical
error is rewritten. The old frozen instructions below are retained history,
not the next command. Current canonical integration and new administrator-only
TEST are [here](CANONICAL_WORKER_INTEGRATION.md).

Status: **repair/regression verified in development; UID996 revalidation pending**.
No old result, Root frozen code or prior Evidence is rewritten.

## Original failure and actual visibility

Original: /run/ai-worker-validation-nkow2i91/result.json, observed root:root0600,
7785 bytes. Current UID1001 cannot read it; the denial is recorded rather than
changing permissions or using sudo. The administrator/user reports real UID996:
pass/failure/empty/timeout/memory PASS; cancel_detached FAIL; suite FAIL/exit1.
cancel_requested=true, wait return0, unit_resultsuccess, cgroup empty/removed,
DETACHED_CHILD_READY, duration2.139s. These remain **original USER_REPORTED
observations**, not a retrospectively upgraded canonical result.

Old frozen source is /root/ai-worker-validation-9b59df7c1d3c.py,
expected SHA2569b59df7c1d3cd2162abd94b90d57a0abdea084ee3be9649a5a77655c19be5c07.
It was not accessed/written by Codex. Old public Root444 fixture still uses the
plain marker, not process identities. The old output lacks live process/pidfd/
request-before-cleanup evidence, so cannot be reclassified as verified cancel.

Root cause: test conflated wait-client nonzero status with a cancellation.
A stopped service can be considered successful by systemd; this was also
reproduced with a real **ordinary UID1001** transient unit returning0.
That does not prove old cancellation causal details that were never recorded.

## Required contract (not a new Gate)

For cancel_detached only, all of the following are required:
1. Exact newly created UUID unit is loaded/active/running, MainPID positive,
   exact ControlGroup and InvocationID. Controller is outside the unit; real
   administrator run requires observer UID0 and subject UID996.
2. Parent and setsid child emit bounded JSON identities: namespace PID/parent,
   session ID, start ticks and PID namespace inode. Parent session0 is allowed
   when its leader is outside the nested namespace; the detached child must be
   its own session leader.
3. Observer independently maps those markers to live /proc and exact cgroup
   members, recording UID, host PID/PPID/session, NSpid, namespace/start ticks.
   Every member gets a pidfd; already exited/unobservable members deny.
4. Immediately before stop, the unit invocation/MainPID/membership and live
   pidfds are revalidated. Natural completion/restart races deny, not cancel.
5. Exact systemctl stop action, UUID, invocation and monotonic request/ack times
   are recorded. Nonzero systemctl status, timeout or missing ack deny.
6. BEFORE the finally janitor, MainPID and every recorded member (including
   detached child) must have kernel pidfd exit witnesses. PID disappearance or
   PID reuse is distinguished from the original process. No signals by stdout
   PID are sent. A same PID with unchanged start ticks still running denies.
7. Recursive cgroup.events populated0 AND no direct/descendant PIDs, or an
   explicitly removed cgroup; replacement inode, unknown state or residual tasks
   deny. Unit MainPID0/inactive (or explicit GC/not-found), correct invocation
   and same boot must corroborate the stop. An unreachable manager is not GC.
8. Normal completed-test counts cannot satisfy cancel. Success is reported as
   **CANCELLED_VERIFIED / normal_task_completion=false**. It never completes a
   Task or satisfies independent Review, Gate or Agent improvement.

The wait-client code may be0 or nonzero under the SAME full contract.
cancel_requested=true, a child stdout marker or final empty cgroup alone are
insufficient. Janitor success cannot repair a failed verification request.

The other five case verdict predicates and runtime hashes are unchanged.
--case cancel_detached selects only the new cancel revalidation. Its PASS means
selected-case diagnostic success, with full_six_case_verdict=NOT_REEVALUATED.
No old FAIL is turned into six PASS and no five successful cases are rerun.

## Files / actual development validation

- Existing deploy/authority/validate_worker_isolation.py only: revised fixture,
  bounded kernel witnesses, strict cancel-only verifier and case selection.
  Reuses existing verification_sandbox.worker/test runner and UUID unit path.
- tests/test_worker_cancellation_evidence.py: missing/wrong/raced evidence,
  failed/timed-out stop, live processes, PID reuse, contradictory observations,
  wrong controller/unit/UID/boot, GC vs unavailable, normal completion and the
  five unchanged predicates. Synthetic records are not Worker proof.
- tests/test_worker_cancel_systemd.py: real ordinary-UID transient unit,
  actual parent+setsid child, actual /proc/pidfd/cgroup/manager observations and
  stop/cleanup. Source is fixed TEST Python, no Provider/customer data.
- Final focused selection44 PASS/0.195s, including existing launch-client and
  isolated-result tests. Actual dev trace (wait_returncode0):
  _workspace/mvp-worker-cancellation/dev-e7ff9f58c07845e6b04f8d3fc3c51a8b/trace.json.
  Earlier development runs/unique traces are preserved, not counted as extra
  distinct tests. This is UID1001, NOT UID996 or independent Review.
- A final verbosity2 integration reproduction failed once (1 FAIL/8.042s):
  unittest's partial stderr progress line prefixed the parent stdout marker.
  The fixture now emits a flushed newline before each identity marker, and the
  real development test always matches the existing runner's verbosity2. Final
  focused44 PASS/0.195s and the trace above use this corrected framing. Prepared
  9e813ed6... code was superseded before final handoff; its earlier development
  Evidence is retained, not rewritten or counted as a UID996 retest.
- compileall / diff checks; administrator command syntax only. GUI unchanged:
  current-turn Chromium NOT_RUN. Full T4 NOT_RUN. No root/AI/login/restart/
  adoption/baseline/Task373 unlock executed by Codex.

## Fresh administrator review and execution

New tool SHA256: **fc1bd9c2b9d831bde81310e4c58987dfca08414caa12ac001a00a3b023782a25**.
New frozen target: **/root/ai-worker-cancel-fc1bd9c2b9d8.py**.
No old target is reused. Root copies exact reviewed bytes, never runs mutable
repository code unverified. Runtime sources remain separately hash-pinned.
Read the COMPLETE source first; these are separate independent Bash blocks.

Read-only preview (no administrator privileges needed):

```bash
set -euo pipefail
printf '%s\n' 'fc1bd9c2b9d831bde81310e4c58987dfca08414caa12ac001a00a3b023782a25  /srv/ai-company/repo/deploy/authority/validate_worker_isolation.py' | /usr/bin/sha256sum --check
/usr/bin/sed -n '1,$p' /srv/ai-company/repo/deploy/authority/validate_worker_isolation.py
```

After reviewing it, execute in the separate administrator terminal:

```bash
set -euo pipefail
sudo /usr/bin/python3 -I - <<'PY'
import hashlib, json, os, pathlib, platform, stat, subprocess
P = pathlib.Path
assert os.geteuid() == 0 and platform.node() == "aiworker"
expected = "fc1bd9c2b9d831bde81310e4c58987dfca08414caa12ac001a00a3b023782a25"
source = P("/srv/ai-company/repo/deploy/authority/validate_worker_isolation.py")
target = P("/root/ai-worker-cancel-fc1bd9c2b9d8.py")
original = P("/run/ai-worker-validation-nkow2i91/result.json")
old_frozen = P("/root/ai-worker-validation-9b59df7c1d3c.py")
old_expected = "9b59df7c1d3cd2162abd94b90d57a0abdea084ee3be9649a5a77655c19be5c07"
root = P("/root").lstat()
assert stat.S_ISDIR(root.st_mode) and root.st_uid == 0 and not root.st_mode & 0o022
assert not os.path.lexists(target), "New frozen target exists: STOP; no overwrite or blind retry"
def read_regular(path, root_private=False):
    with os.fdopen(os.open(path, os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK),"rb") as f:
        before = os.fstat(f.fileno())
        assert stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and 0 < before.st_size <= 65536
        if root_private:
            assert before.st_uid == 0 and not before.st_mode & 0o077
        body = f.read(65537)
        after = os.fstat(f.fileno())
    assert len(body) == before.st_size
    assert (before.st_ino,before.st_size,before.st_mtime_ns,before.st_ctime_ns) == (after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns)
    return body
old_bytes = read_regular(original, True)
old_sha = hashlib.sha256(old_bytes).hexdigest()
assert hashlib.sha256(read_regular(old_frozen, True)).hexdigest() == old_expected
old = json.loads(old_bytes)
cases = {entry["case"]:entry for entry in old["tests"]}
assert old["actual_worker_tests"] == "FAIL" and cases["cancel_detached"]["pass"] is False
assert all(cases[name]["pass"] is True for name in ("pass","failure","empty","timeout","memory"))
body = read_regular(source)
assert hashlib.sha256(body).hexdigest() == expected, "Source changed: STOP"
with os.fdopen(os.open(target,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),"wb") as f:
    f.write(body)
    f.flush()
    os.fsync(f.fileno())
assert hashlib.sha256(read_regular(target, True)).hexdigest() == expected
try:
    done = subprocess.run(
        ["/usr/bin/python3","-I",str(target),"--run","--case","cancel_detached"],
        cwd="/",env={"PATH":"/usr/sbin:/usr/bin:/bin","LANG":"C.UTF-8"},
        capture_output=True,text=True,check=False,timeout=90)
finally:
    assert hashlib.sha256(read_regular(original, True)).hexdigest() == old_sha, "Original Evidence changed: STOP"
    assert hashlib.sha256(read_regular(old_frozen, True)).hexdigest() == old_expected, "Original frozen code changed: STOP"
print("ORIGINAL FAIL PRESERVED · SHA256",old_sha)
print("ORIGINAL FROZEN CODE PRESERVED · SHA256",old_expected)
print("NEW FROZEN CODE · SHA256",expected)
print(done.stdout)
if done.stderr:
    print(done.stderr)
raise SystemExit(done.returncode)
PY
```

Expected new result: cases=["cancel_detached"], selected actual_worker_testsPASS,
tests[0].pass=true, execution_outcomeCANCELLED_VERIFIED,
normal_task_completion=false, complete cancellation_evidence before/request/
revalidation/after records. Wait returncode0 is allowed ONLY with full proof.
full_six_case_verdict stays NOT_REEVALUATED; statusPARTIAL and GateNOT_EVALUATED.
Original hashes are printed and checked unchanged even if the new run fails.
New Root600 result.json is in a NEW /run/ai-worker-validation-* directory.
No original directory/file/account/install/service is overwritten or restarted.

Any missing record, live process, wrong identity, control failure or unexpected
error remains FAIL. Preserve new output/Root result path; do not re-run old/new
frozen commands blindly, force chmod, kill by PID/name or rewrite a result.
No sudoers or persistent Launcher is installed. The current account cannot
run this administrator step; Codex waits for real output.

## Next: same existing canonical execution path

After real cancel revalidation, reconcile original five PASS + new exact cancel
proof as separate evidence versions, without changing old FAIL. Then bind the
same existing Launcher/backend to:
authenticated customer/Project -> exact approved Task/Contract/Commit ->
canonical Claim/Unit lease -> exact Knowledge ID/version/hash/consent and Context
-> execution -> result identity -> Evidence. Revalidate before start and result;
test revoke/expiry/duplicate/restart/stale/other Project and empty-result denial.
A finite resource/cancel TEST is not that canonical E2E or a new execution engine.

Credential Isolation stays NOT_PROVEN (same UID can read0600 files). No Provider
authentication or usage. SELF_INTEGRITY TAMPERED, Task373 BLOCKED2/2, protected
adoption, maintenance independent Review and LIVE blockers all remain.
