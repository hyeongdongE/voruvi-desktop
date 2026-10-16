# Worker isolation foundation — deferred security hardening

Status: **DEFERRED HARDENING**. Production remains on the existing **LEGACY**
Dispatcher → Supervisor → Codex/Claude execution route. The dedicated Worker
account has not been installed, no OS permissions or service users were changed,
and no production cutover occurred. This runbook is a backlog and cutover
contract, **not** an admission check for ordinary LEGACY work. Its preflight
answers only whether Worker isolation is ready; `--require-pass` must continue
to fail for an attempted isolated cutover. Explicit `ISOLATED_WORKER` execution
must still fail closed and must never fall back to LEGACY.

The accepted current threat model is a private, founder-operated Company with
human oversight. AI work remains governed by the existing Task, claim,
ExecutionUnit, RuntimeAssignment, test, review, Evidence, fingerprint-freshness,
Company/Harness gates, and Human Authority contracts. This is useful but **not**
an OS-enforced Human/AI separation. Do not claim the Human Authority boundary
proved, or treat a Provider success message as completion evidence.

The unresolved trust-root provenance review is **PENDING_BEFORE_HARDENING_RESUME**.
The self-integrity mismatch is real and must not be rebaselined or marked PASS
merely to resume work. In particular, the existing promotion pipeline checks
self-integrity and can refuse promotion while it is unresolved. Ordinary Task
execution and promotion are distinct paths; this document does not override
either gate.

Resume isolation hardening only when the operational need justifies it (for
example unattended long-running work, untrusted external requests that can
trigger code execution, autonomous deployment/payment, multiple unsupervised
Workers, or an explicit OS-boundary requirement). Before resuming, complete
the protected-source provenance review; one bounded isolated ValidationSpec
and the eight unresolved Harness validation routes; isolated promotion E2E;
Worker account and actual cross-UID denial tests; crash/recovery and rollback
proof; and final regression. Preserve the execution-surface audit and staged
code. Do not begin Phase 2 or install/cut over the Worker as a consequence of
this deferral.

## Ownership boundary

| Principal | Owns / may write | Must not receive |
| --- | --- | --- |
| `aicompany` trusted runtime | canonical repository, `_workspace`, Authority/Gate, candidate registration and promotion, Web/Dispatcher | provider-native work in its own UID after cutover |
| `aicompany-worker` | its home, provider-only credentials, its assigned `/srv/ai-company/worker-runs/<execution-id>` only | canonical repo/DB writes, Worker-root rename/create, HumanPrincipal/operator-session secrets, `sudo`, Docker/LXD sockets, service control |
| administrator | one-time account/service setup and rollback if needed | routine AI task execution |

The existing `aiworker` account is **not** the Worker: it currently belongs to
`sudo`, `docker`, and `lxd` groups. The new account needs only its private
primary group. No membership in `aicompany`, `sudo`, `wheel`, `adm`, `docker`,
or `lxd`; no privileged socket ACLs; no passwordless root command. Its home and
runtime/cache directories are private (mode `0700`). Provider API credentials
must be provisioned independently for that account. Never copy `aicompany`'s
`.codex`, `.claude`, Web auth database, browser sessions, or Human credentials.
Outbound provider API access is expected; local Web access does not confer
Human authority. Web and Dispatcher stay trusted-side services.
Currently `codex` and `claude` resolve under `/home/aicompany/.local/bin`;
these paths cannot be the Worker dependency contract. Install reviewed
provider binaries in the Worker home or a root-owned system path and verify
both from the actual Worker UID before switching execution.

## Existing promotion, and the missing bridge

`harness.promotion.register` stores a candidate as data, binds a review task
and registration boundary, and hashes candidate files. `promote` checks
self-integrity, test weakening, human-only/trust-boundary targets, sandboxed
build/targeted/regression validation, and the existing review-evidence gate. It then
takes an LKG snapshot, applies via a journal, revalidates, and rolls back or
requests recovery. `recover_incomplete` handles interrupted applications.
This is the sanctioned promotion path; do not create a second one.

The Worker clone output → trusted candidate registration bridge is now staged in
`worker_workspace.collect/register_candidate/promote_registered`. It reads
actual Worker file bytes rather than a Worker-authored Git diff, rejects link
escapes/private/protected paths and mode surprises, checks the canonical source
fingerprint at collection and immediately before calling the **existing**
promotion executor. A source change after that last check but during promotion
still needs a proven canonical writer-serialization/CAS contract; do not mark
the source-race cutover gate PASS from these checks alone.

Today `harness.dispatcher._invoke_supervisor` calls Supervisor in-process, and
Supervisor passes `workspace.target_root` to Codex/Claude. That is the
canonical mutable repo, under the same UID as Company state. The account alone
cannot fix this. A trusted bridge must treat Worker output as untrusted data,
reject symlinks/path traversal and protected targets, verify the source SHA
has not changed, then register only changed source bytes/deletions against the
existing candidate API. Worker-run tests are useful diagnostics, not final
completion evidence; the trusted promotion verifier reruns its checks.
The existing happy-path promotion test did not complete within the bounded
preparation run: mutation-safety verification traversed the current canonical
tree (roughly 65,000 files). Promotion performance and the resulting test
errors must be resolved or measured before the cutover gate can pass.

## Exact source and clone lifecycle

1. Trusted runtime captures HEAD plus a content-and-mode manifest of Git
   tracked and non-ignored untracked files. `_workspace`, credential files,
   and Git internals are excluded. `source_snapshot.capture` checks the source
   before and after copying and rejects drift, symlinks, private-file names,
   and a mismatched copy. The current dirty tree was captured successfully in
   a temporary directory; no reset/stash/commit/clean is required.
2. Keep the manifest and snapshot in trusted storage. Before execution, verify
   its bytes and compare its SHA to the current canonical source. Do not
   launch a stale snapshot as if it were current.
3. `worker_workspace.prepare` creates a unique clone from the snapshot and a
   trusted `workspaces/<workspace-id>.json` binding Task, ExecutionUnit, Worker
   UID, canonical HEAD and source SHA. It initializes a synthetic local Git
   baseline; canonical `.git`, `_workspace`, credentials and native sessions
   are not copied. The workspace **root** remains trusted-owned and not
   Worker-writable; otherwise Worker could rename/swap execution directories.
   Before execution a root-owned fixed launcher transfers *only* that private
   prepared directory to Worker UID, using trusted group
   read access for subsequent result collection. No ownership transfer has
   yet been run on this host.
4. The staged `worker_launcher_entry.py` accepts only one opaque launch ID,
   reads a trusted-owned 0600 request, validates Task/ExecutionUnit/source
   binding and workspace location, builds fixed provider argv, drops groups,
   GID and UID, then execs Codex/Claude. It has no shell-string API or
   arbitrary cwd/executable/environment input. It must be installed as a
   root-owned copy outside this writable repository; **it is not installed**.
   Launch Codex/Claude as `aicompany-worker` with a bounded environment and
   only the Worker clone writable. Record actual RuntimeAssignment and
   provider session reference on the trusted side. Worker cannot call direct
   Company Session/DB mutation APIs; it receives projected context.
5. Collect a bounded file diff against the clone baseline. Recheck canonical
   source SHA. If stale, stop and re-plan; never overwrite concurrent work.
   Register candidate data through `harness.promotion.register` and use the
   existing review-evidence and promotion checks. Review independence
   provenance still needs the later Phase 2 hardening; do not claim it here.
6. Retain manifest, diff, tests, promotion record, and crash marker for
   recovery. `cleanup` refuses any clone lacking successful promotion and a
   retained Evidence reference; it never deletes the trusted sidecar. On
   crash, reconcile ExecutionClaim/Unit first; call existing
   `recover_incomplete` for an interrupted canonical promotion.

The clone/bridge and fixed launcher **source** have focused same-UID tests,
but there is no real Worker UID, installed launcher, provider/auth runtime,
Supervisor/Dispatcher route, promotion E2E, crash rehearsal, or rollback
rehearsal. A key integration hazard is explicit: Supervisor currently executes
test commands with `shell=True` from its own UID. Running trusted Supervisor
against a Worker-writable clone without redirecting those commands under the
Worker UID would execute untrusted source as `aicompany`; that is **not** an
acceptable partial cutover. RuntimeAssignment must remain a trusted-side
record at the actual provider invocation boundary. The operational path stays
legacy until both constraints are implemented and proven.

## Execution-boundary audit update (Phase 1 continued)

`EXECUTION_SURFACE_AUDIT.md` records the reachable subprocess, Git/import,
Provider, Registry, promotion and recovery paths. This audit found more than
the two Supervisor `shell=True` sites: Git against a Worker-writable `.git`,
Registry capability probes, and promotion's fixed Python verification commands
also execute Worker-controlled input from the trusted host UID. The latter's
`bwrap` mount boundary is valuable but is not an actual Worker-UID execution
proof under this Phase 1 acceptance contract. No production route has changed.

The staged launcher now accepts only two additional fixed project-command
presets: the current canonical Python unittest-discovery command and the
current Harness compileall command. The trusted request writer rejects all
other historical free-form commands, including shell operators; the root
launcher revalidates the preset ID and uses argv, not a shell. That is a
minimal migration *component*. Supervisor's solo/team test calls now have an
opt-in `ISOLATED_WORKER` executor route; it refuses a missing executor instead
of falling back to trusted `subprocess.run`. The active Dispatcher still opens
`LEGACY` workspaces. The opt-in isolated route now uses snapshot-backed
analysis, no-follow Worker reads and a Provider launcher adapter; pending
Registry verification is refused. Promotion validators remain trusted-UID
and isolated promotion is refused. Therefore this route is **not** a complete
isolated governed flow or cutover approval.
`launch_client.run()` accepts only an opaque launch ID, uses a fixed sudoers
entrypoint, and bounds wall time and output. It has not been run cross-UID.
Its process-group cleanup does not prove containment of a malicious child
that calls `setsid`; a real Worker cgroup/scope test is still required.

`preflight` now reports `trusted_code_execution_boundary=FAIL` for known
trusted subprocess sites and explicitly leaves Provider/test/promotion UID,
trusted-import and privilege-inversion probes as `NOT_RUN`. The absence of a
static pattern can never turn those fields into PASS. Do not install the
account or launcher on the strength of this source-only preparation.

The opt-in isolated Provider adapter now waits for the fixed launcher's
root-owned, exec-confirmed start receipt before `ObservedRuntime` creates a
RuntimeAssignment. It binds the actual PID/start key, Worker UID, workspace,
ExecutionUnit and source fingerprint; a launch without a receipt creates no
ACTIVE assignment. Legacy production still uses the prior Supervisor-PID
semantics. This is protocol/unit proof, not an installed-Worker UID proof.

The isolated promotion bridge is currently **fail-closed**: historical
candidate validators in Harness still execute repository-controlled code at
trusted UID. The source-CAS helper and cooperative race unit test do not turn
that path into a safe end-to-end promotion. Preflight reports these Harness
sites as unresolved; do not request account installation until they have a
Worker-UID validation route and an actual promotion E2E can be scheduled.

## Administrator stage (prepared, **do not execute yet**)

Only after the trusted launcher/bridge and Supervisor/test execution route are
implemented and proven in an isolated fixture, and the maintenance
window begins, an administrator should verify the account is absent, then run
the following minimal account/workspace creation as root:

```sh
getent passwd aicompany-worker
# Continue only if the account is absent and the source/workspace plan is signed off.
useradd --system --user-group --create-home --home-dir /var/lib/aicompany-worker --shell /bin/bash aicompany-worker
passwd -l aicompany-worker
install -d -o aicompany -g aicompany -m 0711 /srv/ai-company/worker-runs
```

No production ownership/permission change is in this stage. The trusted
launcher needs a narrowly scoped, root-owned cross-UID execution entry point;
its exact sudoers/systemd rule must be reviewed with the completed launcher.
Do not grant the Worker sudo or add it to the `aicompany` group. Do not deploy
an incomplete rule merely to make a provider command run.

Before the service cutover: checkpoint every live Codex/Claude session, drain
Dispatcher, stop Web/Dispatcher briefly, freeze and verify the exact source
snapshot, install the reviewed cross-UID launcher, and run the Worker probe
as the Worker. Existing provider processes are not to be killed by a generic
process-name command. Re-enable services only after the entire gate passes.

## Cutover gate (all required)

- [ ] Dedicated Worker UID exists; no forbidden groups, sockets, or sudo.
- [ ] Worker cannot control trusted Web/Dispatcher/system services; verify with
      a harmless maintenance fixture, never by stopping a production unit.
- [ ] Cross-UID probe denies canonical source/state writes and Human secrets.
- [ ] Worker can write only its designated execution clone/runtime area.
- [ ] Both provider binaries and provider-only credentials work under Worker.
- [ ] Exact HEAD + dirty-source SHA and snapshot verification are retained.
- [ ] Isolated clone execution creates a real RuntimeAssignment.
- [ ] Worker output reaches the existing candidate registration path only as
      validated data; no direct canonical artifact write is possible.
- [ ] Trusted tests, current review-evidence gate, Evidence, and promotion
      succeed; stronger reviewer-independence proof remains Phase 2.
- [ ] Stale base, crash/recovery, and rollback have been exercised.
- [ ] Current production work and Company state remain intact.
- [ ] `preflight --require-pass` succeeds and the integration gate passes.

An account existing, static promotion API presence, or a snapshot hash alone
does not pass this gate.

## Crash and recovery matrix — design, not exercised evidence

| Point | Canonical state | Workspace / trusted record | Required recovery |
| --- | --- | --- | --- |
| Before workspace creation | unchanged | none | release/retry existing claim/ExecutionUnit |
| After workspace creation | unchanged | `PREPARED` clone retained | recover claim, then reuse exact snapshot or preserve and create new ID |
| After Worker launch | unchanged | single-use launch claim, clone retained | detect Worker process identity; never relaunch same request blindly |
| During Provider invocation | unchanged | `RUNNING` clone retained | terminate/reconcile exact Worker process, retain partial output |
| After Provider result, before collection | unchanged | clone retained | collect actual bytes from recorded workspace; no Worker-authored diff trust |
| After candidate registration | unchanged | candidate ID in trusted sidecar | load existing candidate; do not register duplicate under a guessed new ID |
| During promotion | journal may be incomplete | clone retained | existing `promotion.recover_incomplete`; no parallel promotion |
| After promotion, before cleanup | promoted or rolled back per journal | clone retained | verify decision/Evidence, then `SUCCESS_CLEANABLE` or preserve |

Only same-UID fixture tests for preparation, collection, stale rejection and
safe cleanup exist. Process-crash, cross-UID and promotion-journal cases are
`NOT_RUN`; this table is **not** recovery proof.
The current preflight intentionally reports promotion end-to-end as unproven;
the bridge must supply a verifiable promotion/recovery receipt before that
condition can turn true. A bare `--passed` switch would not be evidence.

## Rollback before a failed cutover

Preserve DBs and canonical source unchanged. Stop only the newly introduced
isolated launcher; reconcile any live Worker execution and retain its clone
and Evidence. If a candidate application was interrupted, use the existing
promotion journal and `recover_incomplete` before returning to any dispatcher.
Restore the prior Web/Dispatcher service definitions and the original
same-UID Provider adapter configuration from the reviewed pre-cutover copy;
restart the old services only after confirming no Worker or candidate process
is applying changes. Do **not** revert Company DBs or delete current work to
roll back an execution-topology change. Re-run a read-only health/source check
and a bounded task before resuming automatic dispatch.

The rollback is a plan, **not proven** until a maintenance rehearsal restores
the old path with state and Evidence intact. No cutover is safe before that.
