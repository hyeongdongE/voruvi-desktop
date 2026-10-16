# Canonical READY Task Dispatcher

## Boundary

The dispatcher is a thin bridge, not a new authority:

```text
READY Task
  -> Harness ExecutionClaim (atomic policy/approval check and READY->RUNNING)
  -> governed ExecutionUnit
  -> existing Supervisor entry point
  -> RuntimeAssignment at each actual provider invocation
  -> evidence-checked outcome adapter
  -> existing Harness completion gate
```

The Web Control Plane only creates authenticated, explicitly policy-bound
Tasks and observes projections. It does not wake or invoke providers. Closing
Safari, disconnecting Tailscale, or stopping the Web process does not stop the
dispatcher.

## Selection and concurrency

Candidate selection is advisory and deterministic: canonical Task priority
(smaller first), then Task id. Only READY Tasks under active Goals with an
explicit automated policy enter the candidate list. The ExecutionClaim
transaction rechecks Task state, Goal state, dependencies, project binding,
policy version, and approval proof under `BEGIN IMMEDIATE`.

Any number of dispatcher processes may scan. The partial unique index on
unreleased claims makes exactly one process the execution owner. A process-
level race test proves one Task produces one claim, one ExecutionUnit, and one
Supervisor invocation.

## Ownership

The claim owner process materializes the ExecutionUnit and calls Supervisor in
the same lifetime. There is no dispatcher-to-worker PID handoff. Supervisor's
provider wrappers remain the only RuntimeAssignment creation boundary.

The systemd service uses the default control-group process ownership so a
service failure/restart does not intentionally leave provider children outside
the governed service lifetime. Recovery still fails closed: after any provider
invocation, an interrupted execution is blocked and never automatically made
READY based only on a dead parent PID.

## Outcomes

- `complete`: exact telemetry, handoff hash, RuntimeAssignment, Task, claim,
  ExecutionUnit, run, and fingerprints are validated; compatible test/review
  evidence is promoted; the existing Harness `complete` command evaluates the
  normal completion gate.
- `TIMEOUT` / `USAGE_LIMIT`: only exact ended RuntimeAssignment structured
  statuses enter the existing provider retry budget and deterministic backoff.
- `needs_human`: the Task becomes BLOCKED; no approval is fabricated.
- other incomplete Supervisor result: existing FAILED-to-retry semantics and
  the existing Task attempt budget apply.
- ambiguous/missing identity or an ACTIVE RuntimeAssignment after Supervisor
  returns: fail closed and exit the dispatcher process. The service restarts,
  and canonical expiry/liveness recovery owns the next decision.

Validation command timeouts are ordinary failed validation outcomes.  Both
solo and team Supervisor paths convert `subprocess.TimeoutExpired` into bounded
failure detail; the exception must not escape and kill the claim-owning
dispatcher.  Provider timeout semantics remain separate and continue to use
RuntimeAssignment terminal status.

Authenticated Web-created work binds `ai-company-web-work-v1`.  Its
`test_command` is the focused Web intake / ExecutionClaim / Dispatcher /
Supervisor boundary suite so the pre-execution smoke fits within Supervisor's
900-second command limit.  Its `regression_command` remains the repository-wide
suite evaluated by the existing completion gate.  The focused command is not a
replacement for milestone T4 and does not weaken completion evidence.

Read-only user reports are still a separate unresolved contract: the current
implementation-oriented Supervisor cannot treat “no repository change” as a
successful implementation, and no provider prose is promoted as Task Result
Evidence.  A future report/result contract must be explicit and evidence-
checked before such requests can complete automatically.

Provider failure is not automatically Task failure. RuntimeAssignment and Task
remain separate contracts.

## Recovery

Startup inspects unreleased claims. It acts only when the claim is expired and
the recorded process identity is provably dead.

- No provider provenance: use the existing pre-invocation recovery path,
  restoring READY without consuming the implementation attempt.
- Any provider provenance: use interrupted-execution recovery. Active
  assignments must be provably dead; the Task becomes BLOCKED and cannot be
  automatically re-executed.
- Live or unjudgeable owners are never reclaimed.
- Released/terminal claims are never reconsidered.

## Wakeup and shutdown

The service uses bounded five-second polling of canonical Harness state. It
introduces no broker and does not busy-loop. SIGTERM/SIGINT set a stop flag;
the current governed Supervisor call is not abandoned mid-command. The newest
canonical state always wins at the next scan.

## Observability

Local read-only status:

```bash
python -m harness.dispatcher --root /srv/ai-company/repo status
```

The atomic JSON status contains process state, last scan, eligible count,
active claim linkage, last outcome, and bounded error text. It contains no
prompts, provider credentials, secrets, private reasoning, or raw provider
output. Canonical claim history remains in Harness persistence; the status
file is only operational observation.

## Service

Repository unit: `deploy/systemd/ai-company-dispatcher.service`.

It is a user service with bounded restart (`Restart=on-failure`, 10 seconds),
no network endpoint, no browser dependency, and no second process manager.

## Security and non-goals

The dispatcher exposes no HTTP endpoint and does not import the Web Control
Plane. It does not read browser credentials, bypass Company Authority, parse
free-form output as provider failure, select a provider from user input, or
create a second Task/retry/recovery ledger. Office behavior continues to be
derived only from Office Projection and live RuntimeAssignment truth.

An explicitly bound `READ_ONLY_REPORT` Task follows the separate
evidence-checked contract in `docs/CANONICAL_READ_ONLY_TASK_RESULT.md`. The
Dispatcher selects that canonical contract but never infers it from an Office
label and never manufactures implementation TestEvidence for a no-change task.
