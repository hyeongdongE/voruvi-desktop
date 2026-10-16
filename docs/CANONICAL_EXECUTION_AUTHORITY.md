# Canonical Execution Authority Contracts

This document defines the additive authority boundary that must be proven
before an always-on READY Task dispatcher may exist. The dispatcher is not part
of this contract milestone.

## Authority map

```text
Harness Task (READY)
        |
        | BEGIN IMMEDIATE + policy decision + READY -> RUNNING
        v
Harness ExecutionClaim
        |
        | exact claim_id linkage
        v
Existing ExecutionUnit / lease
        |
        v
Supervisor runtime
        |
        | immediately before each real provider invocation
        v
RuntimeAssignment
        |
        v
Supervisor telemetry + handoff
        |
        | exact, fresh, evidence-checked promotion
        v
Existing Harness test/review runs and completion gate
```

Harness owns Task lifecycle, ExecutionClaim, and execution-policy evaluation.
The existing durable subsystem owns ExecutionUnit leases and recovery. The
Supervisor owns provider invocation. RuntimeAssignment remains the only proof
that an AgentManifest is actually executing through a provider. Company Human
Authority owns approvals. The outcome adapter can register compatible evidence
but cannot complete a Task. The Web owns none of these decisions.

## ExecutionClaim

`execution_claims` is a short-lived reservation, not a state machine. An active
claim is a row whose `released_at` is null. A partial unique SQLite index
enforces at most one active claim per Task.

`claim_task()` executes one `BEGIN IMMEDIATE` transaction which:

1. verifies the Task is `READY`, its Goal is active, and dependencies are done;
2. evaluates the immutable Task policy and exact approval proof;
3. applies the existing READY -> RUNNING and attempt semantics without an
   intermediate commit;
4. inserts the ExecutionClaim; and
5. commits both facts together.

The owner PID and kernel process-start identity must identify the current
governed worker. Python locks and PID liveness are not the single-writer law;
SQLite is. Process-level race tests prove one winner and one transition.

ExecutionUnit materialization is separately reserved by a database nonce. The
created unit carries the exact `claim_id`, and the claim stores its exact unit
ID. A crash between file creation and linkage is recoverable by the embedded
claim ID; linkage is never reconstructed from timestamps or paths.

## Execution policy

Every Task has one immutable `(policy_ref, policy_version)` binding. Policy is
eligibility metadata and never Task state. It can constrain automated execution
to an explicit Project and require one canonical Company approval subject.

Existing Tasks receive `legacy-manual-v1`. This is an explicit compatibility
policy and is fail-closed for automated dispatch. New authenticated Web work
intake binds the immutable `web-project-<id>-automated-v1` policy at Task
creation. A later policy change requires a new version and an explicit future
amendment contract; the current binding cannot silently change.

Approval remains a Company Human Authority decision. The existing sole
Company/Harness adapter validates the Company row and passes only its exact
immutable `approval:<row-id>` proof to Harness. Harness never imports or reads
Company. Claiming cannot proceed before that proof exists, and Harness does not
fabricate or independently decide approval.

## Recovery and ownership

Claim expiry alone never permits reclaim. The lease must be expired and the
recorded process-start identity must prove the owner is dead.

- Before any RuntimeAssignment exists, recovery uses the existing canonical
  FAILED -> READY recovery path and refunds the reserved attempt as that path
  already specifies.
- Once a RuntimeAssignment exists, generic pre-invocation reclaim is forbidden.
  A surviving or unknown provider child prevents recovery. When all active
  assignments are provably dead, recovery terminates them as `INTERRUPTED`,
  releases the ExecutionUnit, and transitions RUNNING -> BLOCKED. It never
  returns the Task to READY, because external provider effects may have occurred.
- Terminal executions are not automatically reclaimed or rerun.

The intended dispatcher execution worker must own the claim, ExecutionUnit,
and in-process Supervisor invocation for the same governed process lifetime.
If that cannot be preserved, a separate explicit ownership-handoff contract is
required; dispatcher-parent PID inference is forbidden.

## Supervisor outcome adapter

The adapter has no exit-code-only path. Promotion requires exact equality of:

- Task, claim, ExecutionUnit, and Supervisor run IDs;
- current repository/workspace fingerprint;
- persisted telemetry and the SHA-256 of its exact handoff;
- an ended RuntimeAssignment for the exact Task/unit/run; and
- semantically compatible `TestEvidence` and `CodeReview` artifacts.

The test command must equal the Task's canonical command. Review coverage must
be non-empty and satisfied, and blocking findings reject promotion. Human-needed,
timeout, usage-limit, interrupted, cancelled, not-run, provider-failure,
missing, stale, ambiguous, or mismatched outcomes fail closed.

Valid promotion idempotently creates the existing Harness test and review runs,
then leaves the Task in `REVIEWING`. The existing Harness gate and completion
command remain solely responsible for `COMPLETED`.

## Schema migration

Harness schema v7 adds policy, approval-proof, claim, and outcome-promotion
tables and indexes without rewriting Task history. `CREATE IF NOT EXISTS`,
deterministic legacy-policy insertion, and `INSERT OR IGNORE` binding make
repeated startup convergent. The database file must be backed up by the existing
operational backup process before a binary rollback: older code ignores the
additive tables, but rollback does not erase them or reinterpret their history.
No production database is edited manually.

## Dispatcher gate

Those prerequisite concurrency, policy, outcome, ownership, recovery,
Evidence, checkpoint, and frozen-tree full-regression gates passed on
2026-09-25. The intentionally thin dispatcher built on these contracts is
documented in `docs/CANONICAL_READY_DISPATCHER.md`.
