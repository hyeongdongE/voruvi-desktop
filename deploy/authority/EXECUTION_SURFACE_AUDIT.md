# Phase 1 execution-surface audit (pre-cutover)

Status: **OPEN / cutover forbidden**. This is a code-path inventory, not a claim
that any command currently runs as `aicompany-worker`. The active Dispatcher
still calls Supervisor in the trusted `aicompany` process. `cwd` and effective
UID below describe the current route. A repository-controlled command is
untrusted even when a trusted component chose to run it.

## Static 22-site disposition (2026-09-27 code-side iteration)

`preflight.EXECUTION_SITE_POLICY` assigns every detected subprocess site one
of the requested categories.  The count is **10 LEGACY_ONLY_TO_REMOVE**
(`runner` 1, `pipeline` 2, `analyze` 2, `workspace` 3, Provider adapters 2),
**4 NOT_REACHABLE_FROM_WORKER_RESULT** (`registry.probes` 3, context broker 1),
and **8 MUST_RUN_AS_WORKER** (`harness.plane`, `mutation_safety`, `validate`,
`cli`, `isolate`, `evolve`, `tools` 2).  None of these 22 is a safe trusted
control command; safe trusted commands are the fixed canonical Git/snapshot,
metadata, and promotion bookkeeping paths listed below.  A new discovered
site is UNCLASSIFIED and blocks admission.

The first 10 remain reachable only in LEGACY; the opt-in isolated Supervisor
route uses the fixed Worker project executor, snapshot-backed analysis,
no-follow result collection, and isolated Provider adapter.  Registry's
automatic verification is refused in isolated mode when an Agent is pending;
the context broker is not called from governed Worker execution.  These are
route classifications, **not** an actual cross-UID proof.  The eight Harness
validators still execute repository-controlled code as trusted UID and remain
unresolved.  Therefore isolated promotion now fails closed with
`ISOLATED_VALIDATION_NOT_READY`; it cannot award a trusted PASS.

## Eight unresolved validation sites (current code, not proposed routing)

All eight are currently invoked by trusted `aicompany` Python.  “Worker
influence” means candidate/task bytes can affect what executes; it does not
mean the isolated OS account is installed.  The `plane.run` row includes its
reachability probe, which is a separate trusted-UID subprocess in
`assert_canonical_unreachable`; routing only the later command would be
insufficient.

| Site | Worker-influenced input / command and cwd | Current output / timeout | Promotion consumption / execution hazards |
| --- | --- | --- | --- |
| `harness/plane.py:run` | `argv_for` selects Python `compileall`, targeted unittest, discovery; `trust_monotonic` also supplies a generated Python corpus script. `bwrap` executes in a disposable replica copied from candidate/canonical. | `plane.Result` with rc/stdout/stderr; default 300s or caller timeout. Reachability probe max 60s. | `promotion.verify_tree` uses `ok` for pre/post/rollback; `trust_monotonic.judge` parses one token-bound JSON line. No shell in `run`, but Python imports candidate modules and project config. Both reachability probe and command execute as trusted UID today. |
| `harness/mutation_safety.py:run_weakened` | Trusted corpus strings sent to `/bin/bash -c` inside weakened `bwrap`; cwd is disposable replica/workspace. Candidate may influence copied policy code. | `CompletedProcess` list, each with caller timeout (default 60s); timeout raises. | Behavioral/mutation checks consume rc/output; shell is intentional corpus, but execution UID remains trusted. Corpus strings cannot become a generic Worker result command. |
| `harness/validate.py:_run` | Task-owned build/test/regression shell strings; cwd is canonical root. | Tail + rc; no timeout. | `validate.collect` records build/test/regression runs for completion gate. Project code/config and shell are task-influenced. Historical free-form strings require an explicit supported-command map or fail-closed result. |
| `harness/cli.py:cmd_test_run` | `tasks.test_command(task)` via shell in canonical root. | rc; no timeout; persists test run and VERIFYING→REVIEWING/FAILED. | Gate-valid test evidence; direct subprocess is unsafe for isolated-origin Task even if shell were removed. |
| `harness/isolate.py:run_suite` | Caller-provided shell command, once against baseline root and once against candidate worktree. | Parsed unittest counts and rc; no timeout. | `isolate.compare` decides regressions; candidate config/code executes under trusted UID. Cannot migrate arbitrary historical command by `shlex` guess. |
| `harness/evolve.py:gate_regression` | Fixed `db.DEFAULT_REGRESSION_COMMAND` shell in `root`, whose source may include proposed skill changes. | Gate bool/detail from rc; no timeout. | `evolve.experiment` uses it before skill promotion. Fixed text still loads project tests/config; this is a distinct evolution-promotion route. |
| `harness/tools.py:gate_unit` | Shell builds `python -m unittest discover -s <candidate tool dir> -t <dir> -q`; cwd root. | Gate bool/detail from rc; no timeout. | `tools.experiment` accepts the unit Gate before tool promotion. Candidate path enters shell and candidate Python executes. |
| `harness/tools.py:gate_integration` | Shell invokes candidate `tool.py --selftest` in temporary sandbox cwd. | Gate bool/detail plus filesystem hashes; 60s timeout. | `tools.experiment` accepts integration Gate before tool promotion. Candidate Python executes, and path/cwd need a Worker-owned bounded sandbox. |

The eight are **not** one command shape: `plane` needs a Worker-accessible
replica and a root-owned start receipt; `validate`/`cli`/`isolate` hold legacy
free-form commands; `evolve`/`tools` have separate promotion entrypoints.
One trusted validation-spec/result contract can cover them, but each kind
still needs a reviewed command policy. Merely changing the static
classification or forwarding arbitrary shell text to the launcher would not
close the boundary.

The isolated Provider path now uses a root-owned, exec-confirmed start receipt
and a root-owned terminal receipt.  RuntimeAssignment is created only after
the start receipt and validates the Worker PID start key/UID/ExecutionUnit.
This is code-side protocol coverage only until the installed account and real
cross-UID E2E run.  The Provider env is constructed from a fixed allowlist;
it does not inherit trusted service variables.

The existing promotion executor now has an expected-source CAS under a
trusted advisory promotion lock immediately before LKG/apply.  A deterministic
threaded race test shows A cannot admit after a cooperating writer changes
canonical A to B.  External trusted writers that ignore this advisory lock
are not serialized; production cutover needs a single-writer/maintenance
contract and a full promotion E2E.  The CAS unit test is **not** that E2E.

| Call site / reachable route | Command source; cwd | Current UID | Worker can influence command / executable / config? | Classification and required identity |
| --- | --- | --- | --- | --- |
| `harness.dispatcher._invoke_supervisor` → `supervisor.cli.cmd_go` | In-process import and call; canonical repo | trusted | Worker cannot change canonical after isolation, but current path gives Provider canonical cwd | TRUSTED_CONTROL_COMMAND for Dispatcher/claim only; must hand off a prepared clone and fail closed |
| `supervisor.cli._ready` → `registry.verify.verify` → `registry.probes` | Agent fixtures; temporary Git repos | trusted | Provider edits fixtures; probe judges run Python/Node and up to five doc-sourced shell commands | UNTRUSTED_REPOSITORY_EXECUTION; entire probe execution and Provider must be Worker-side, or no automatic verify on governed path |
| `supervisor.analyze`, `supervisor.workspace`, `supervisor.runner._tracked_names` | `git ls-files/status/rev-parse`; target repo | trusted | Worker controls clone `.git/config`, attributes, filters, executable hooks/fsmonitor, PATH if inherited | UNTRUSTED_REPOSITORY_EXECUTION when target is Worker clone; run as Worker or replace with trusted snapshot/collector reads |
| `supervisor.runner._run_tests` | Raw Task/derived `test_command`, `shell=True`; target repo | trusted | Yes / PATH-resolved / package, Python import, Maven, Gradle configs | UNTRUSTED_REPOSITORY_EXECUTION; bounded trusted test spec, Worker UID |
| `supervisor.pipeline._check_tests`, `_run_suite` | Same raw command, `shell=True`; target repo | trusted | Yes / yes / yes | UNTRUSTED_REPOSITORY_EXECUTION; same Worker test route for baseline and repeat |
| `supervisor.adapters.codex`, `claude_code` (including `PolicyRuntime` reviewer roles) | Provider argv; target repo; inherited filtered environment | trusted | Provider executes Worker scripts and tools; repo/config influenced | UNTRUSTED_REPOSITORY_EXECUTION; fixed cross-UID launcher, Worker cwd/env, all roles |
| `supervisor.read_only_report` | Provider calls; bounded fact package | trusted | Provider command tools can execute if granted | UNTRUSTED_REPOSITORY_EXECUTION for Provider; Worker UID even when report is read-only |
| `harness.cli.cmd_test_run`, `harness.validate.collect` | Task/default build/test/regression raw strings, `shell=True`; canonical repo | trusted | Before promotion, only trusted source; after promotion, formerly Worker-produced code | UNTRUSTED_REPOSITORY_EXECUTION if validating Worker result; route through Worker before gate-valid PASS. Trusted side records Evidence only |
| `harness.promotion.judge_axes` → `trust_monotonic`/`mutation_safety.run_weakened` | Candidate/replica commands; sandbox cwd | trusted invoking `bwrap` | Candidate code/config can execute | UNTRUSTED_REPOSITORY_EXECUTION; existing mount isolation is useful but is **not** Worker-UID proof |
| `harness.promotion.verify_tree` → `harness.plane.run` (pre/post/rollback verification) | Fixed Python compileall/unittest argv; copied tree | trusted invoking `bwrap` | Candidate Python imports, test loader and copied config | UNTRUSTED_REPOSITORY_EXECUTION; fixed argv does not make imported code trusted; Worker UID required |
| `harness.promotion.register/load/review_evidence/apply_candidate/recover_incomplete` | Validated data, file copy, journal/DB reads/writes; canonical | trusted | Candidate bytes are input, but no execution intended | TRUSTED_CONTROL_COMMAND; retain trusted UID, defensive parsing, serialization/CAS at apply |
| `harness.isolate.compare/run_suite`, `harness.evolve.gate_regression`, `harness.tools.gate_unit/gate_integration` | Candidate worktree/staging tests and selftest, several `shell=True` | trusted | Yes / PATH / candidate files | UNTRUSTED_REPOSITORY_EXECUTION; manual/evolution paths need Worker route before admitted as isolation proof |
| `registry.verify.make_fixture_repo`, `harness.isolate` Git setup | Fixed Git argv in temporary or canonical repo | trusted | Config/env and repository content can influence Git behavior | TRUSTED_CONTROL_COMMAND only for immutable trusted fixtures with sanitized Git config; Worker-owned clone Git commands must be Worker-side |
| `context_efficiency.broker.ToolOutputBroker.run` | Caller-supplied argv; arbitrary repository-relative cwd | trusted if invoked by control plane | Yes when argv/cwd points to Worker source | UNTRUSTED_REPOSITORY_EXECUTION for Worker code; cannot be used as trusted test runner |
| `deploy.authority.source_snapshot/preflight` Git commands | Fixed read-only Git argv; canonical tree | trusted | Canonical is trusted-owned after cutover; dirty bytes are source data | TRUSTED_CONTROL_COMMAND with sanitized Git environment; never point at Worker `.git` |
| `deploy.authority.worker_workspace.prepare` Git init/add/commit | Fixed argv in newly copied, still trusted-owned snapshot | trusted | Snapshot bytes cannot replace `.git`; environment currently partly inherited | TRUSTED_CONTROL_COMMAND only before Worker ownership transfer; sanitize PATH/config/env completely |
| `deploy.authority.worker_workspace.collect/register_candidate` | No Worker code execution; fd-based scan/validated bytes; canonical control | trusted | Worker controls bytes and names | TRUSTED_CONTROL_COMMAND; enforce limits, no-follow, source freshness |
| `deploy.authority.worker_launcher_entry` | Fixed Provider argv from trusted 0600 spec, Worker source cwd | root then Worker (not installed) | Worker controls source, not trusted spec or binary | UNTRUSTED_REPOSITORY_EXECUTION after UID drop; must include tests/build and bounded child lifetime |
| `harness.recovery._shadow_findings` | `importlib.util.find_spec` on trusted Harness module names | trusted | Worker cannot change trusted canonical modules after isolation; dotted parent import may execute | TRUSTED_CONTROL_COMMAND only with fixed protected module names; never call on Worker modules |

## Boundary conclusions

1. Replacing `shell=True` alone is insufficient. The executable identity must
   change for every row classified UNTRUSTED_REPOSITORY_EXECUTION.
2. The current raw `test_command` in Harness Task validation is not a bounded
   execution spec. Historical values must not be silently reinterpreted as
   a shell-free argv. A versioned adapter/allowlist or explicit migration is
   required before isolated test results become gate-valid.
3. The trusted control process must never set `PYTHONPATH` to a Worker clone,
   import its modules, or execute Git against Worker-writable `.git` metadata.
4. Promotion's `bwrap` protects canonical path reachability, but executes
   candidate code from the trusted host UID. Under this Phase 1 contract it
   does **not** discharge the Worker-identity obligation.
5. This table covers the governed Dispatcher/Supervisor path and the reachable
   validation, promotion, recovery and CLI alternatives discovered by the
   subprocess/import search. New execution sites must be classified before
   an isolated route can be admitted by preflight.

## Promotion critical section and RuntimeAssignment

`worker_workspace.promote_registered()` compares snapshot HEAD/source SHA before
calling `harness.promotion.promote()`. The latter now has an advisory
serialization lock and rechecks the expected source fingerprint immediately
before LKG/apply. A focused cooperative-writer race test passes. This does
**not** prove isolated promotion E2E: the eight validators above are not
routed, so the isolated candidate is rejected before any promotion. The lock
only serializes sanctioned writers that honor it; arbitrary trusted/manual
file edits remain an operator trust assumption. The existing journal still
owns partial-application recovery.

`supervisor.runtime_assignment.ObservedRuntime.run()` currently records an
assignment immediately before calling `runtime.run()`, with the trusted
Supervisor PID by default. The actual Codex/Claude subprocess is started
inside the adapter later. This is an invocation intent/provenance marker,
not yet an OS proof of the isolated Provider PID. Cross-UID integration needs
a launcher-origin handshake and process identity binding. Test/build children
must not create RuntimeAssignments.
