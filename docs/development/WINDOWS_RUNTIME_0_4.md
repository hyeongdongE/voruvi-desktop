# Windows runtime and approval contracts — 0.4.0 PARTIAL

## Existing engine and execution boundaries

Electron remains the GUI/typed IPC host. The bundled Python DesktopEngine retains
the existing local Knowledge Gateway and SQLite ledger. Registry / deterministic
Resolver / Task / Contract / Authority / Dispatcher / Evidence / Gate remain the
0.3.0 implementation. No orchestration replacement, schema migration or LIVE
Provider is introduced.

`RuntimeHost` owns one EngineClient, lifecycle STARTING/RUNNING/FAILED/STOPPED,
protocol-v1 readiness, bounded startup, explicit serialized retry, pending-RPC
failure and sanitized lifecycle diagnostics. The GUI loads during STARTING and
only exposes editing after preferences, draft, Knowledge, journal and Registry hydration. Startup generations discard older responses and errors across retry. A post-ready failure is projected through private
main/preload IPC; draft state is preserved when the user explicitly retries.
A non-running engine closes approval/import consent and drawers, invalidates prior Company context/plan, and blocks Company changes in both renderer and main. Retry preserves draft/selections/unresolved journal but requires fresh context and review.
The existing 20-second engine deadline was not increased. Diagnostic JSONL has
run ID, attempt, stage, enum failure code, PID and elapsed duration; it is not
Company Evidence and contains no raw stderr, file contents or auth values.

## Immutable mutations and recovery

Before Company mutation, exact action/Project/Task/revision/limits/request/Agent
plan and public owner IDs are saved to a fixed local operation journal. A second
mutation cannot replace an unresolved attempt. Auth/target/review binding is
checked again after journal IO and before transmission. CompanyClient snapshots
private Cookie/CSRF and guards its auth generation across health/body awaits;
late auth responses cannot restore a cleared session.

An absent response retains the original key and body. Recovery requires explicit
review under the same Principal/company/company-session. Its permission facts are
rebuilt from structural fields and the frozen Agent review subject. Server auth,
CSRF, idempotency, revision, current Registry and Authority remain mandatory. An
indeterminate/PENDING receipt holds the attempt. Definitive stale denial allows
new reads/review. Known success followed by a failed read performs GET-only
recovery. Completion cannot steal a newer navigation/selection. Task mismatch in
a successful-looking response remains outcome-unknown, never success.

`operation.load/save/clear` use a fixed filename and bounded typed shape. The
journal is not approval authority or a tamper-proof evidence store. Local
same-user/administrator tampering and path substitution races are not solved by
this file; isolation and descriptor/reparse hardening remain release conditions.

## Actual native OS experiment

`runtime.probe` takes no arguments. It launches only a fixed synthetic Worker
using the bundled, hash-manifested Python; no arbitrary executable, Agent package,
Provider command, customer file or user secret can be selected through this IPC.
Each disposable Worker has a unique AppContainer SID, zero capability token
verified by the trusted host, explicit RX input/runtime and low-integrity output
ACLs. It is created suspended with an atomic Job Object attribute, verified in that job, then resumed. The post-create/pre-assignment creator-death gap was reproduced and closed with Windows JOB_LIST. Jobs set
kill-on-close, process-count and process/job-memory ceilings and CPU time limits.
Job Objects alone are not claimed as a sandbox or credential proof.

A separate temporary peer SID tests isolation. Actual OS opens/socket attempts
are performed without a Python path-deny stub. Host controls check unchanged
canaries, the listening endpoint, process lifetimes and Windows token metadata.
The report distinguishes successful negative-access observations, failed DPAPI
credential protection, explicit deny NOT_PROVEN, and CPU quota events not
observed within the bounded interval. Synthetic output is untrusted diagnostic
TEST material, never an accepted Evidence record or Gate promotion.

The Desktop engine watches its exact parent process; parent death exits the
trusted host and closes its Worker Job handles. Durable profile names are written
before creation. Next startup removes only recorded dead-owner TEST profiles and
non-reparse trees beneath the app’s managed runtime-probes directory. Unknown
wait errors, live owners, corrupted records or cleanup failures remain BLOCKED;
records survive failed deletion. No service, firewall rule or admin account is
created. Corrupt records can require manual diagnosis; they are not blindly deleted.

## Dispatcher admission

The existing verification-profile adapter produces actual TEST Evidence/Gate
through the isolated WSL Company fixture. Windows native PoC is separate and
explicitly **NATIVE_DISPATCHER_PROFILE_NOT_PROVEN**. It cannot be submitted as
Linux profile success or automatically admitted into Dispatcher. Future native
admission must reuse Authority/Claim/Context/Artifact/Evidence validation and a
reviewed verification profile, with a real credential broker and supported
Provider entitlement. Until then all automatic Agent execution and LIVE remain
blocked. No fixed AI role list is added.

## Reproducible commands

WSL: `node --test desktop/tests/*.test.cjs`,
`.venv/bin/python -B -m unittest tests.test_windows_runtime tests.test_desktop_engine -q`.
Native Windows: stage the pinned bundle via `desktop/tools/stage_windows.py`;
copy `tests/test_windows_runtime.py` to a dedicated test directory and run it with
the bundled `python.exe -I -B -m unittest discover -s TEST_DIRECTORY -q`.
`AI_SUPERVISOR_NATIVE_PROBE_REPORT` may point to an explicit test output JSON.
The regression must report overall BLOCKED for the currently decryptable DPAPI
canary. A passing fail-closed regression is not a passing security boundary.

Installed tests use `AI_SUPERVISOR_E2E_EXE`, `AI_SUPERVISOR_E2E_WORK`, and
`PLAYWRIGHT_MODULE` with `desktop/tests/native_runtime_stability.cjs`.
`native_e2e.cjs` additionally requires the explicit local WSL repository for the
isolated Company fixture. No end-user WSL/manual Python/Node setup is required
for default native startup or the synthetic Windows probe.

Historical startup/nav and legacy approval waits, and historical intermittent
401 remain NOT_REPRODUCED. Deterministically reproduced lifecycle/auth/recovery
bugs are separate findings; later PASS is not their historical root-cause proof.
All inherited protection states remain unchanged, including full T4 NOT_RUN and
GitHub Export/Push BLOCKED. A separate engineering review is not the governed
independent Review required by Gate.

## Unresolved native storage observation

One overlapping native test run observed WinError 5 Access Denied at
`knowledge/vault.py` atomic `.index.md` replacement during synthetic bootstrap.
Five bounded isolated repetitions passed. The cause is UNCONFIRMED; no claim is
made about antivirus, concurrency or resolution. The Gateway is unchanged, and
no automatic retry, skip or security-setting change masks the observation.
