# Canonical Read-only TaskResult v1

## Purpose

Some Company Tasks inspect canonical state and return a report without changing
the repository. They cannot truthfully satisfy the implementation completion
contract by inventing `TestEvidence`, `CodeReview`, or changed files.

This additive contract keeps one Task lifecycle and introduces only an immutable
outcome artifact. It does not create a second status machine.

## Binding

At Task creation, `validation_requirements.execution_mode` is bound to either:

- `IMPLEMENTATION` (the legacy/default behavior), or
- `READ_ONLY_REPORT` (only for an explicit no-change request).

Tasks created before schema v8 resolve to `IMPLEMENTATION`. The Web intake
classifier is deterministic and fail-conservative: a positive mutation verb
wins; ambiguous requests remain implementation Tasks.

The binding also records the exact Company Session, Goal, Project, validation
profile, and execution policy context. The Dispatcher does not reinterpret it.

## Governed flow

```
READY Task
  -> existing atomic ExecutionClaim / READY -> RUNNING
  -> existing ExecutionUnit
  -> Harness builds bounded CanonicalFactPackage
  -> Supervisor reporter Provider invocation / RuntimeAssignment
  -> Supervisor reviewer Provider invocation / RuntimeAssignment
  -> TaskResult + ResultReview handoff
  -> Harness exact-link outcome validation
  -> runs(kind=report, report_review)
  -> existing VERIFYING -> REVIEWING -> COMPLETED lifecycle
```

The Office marks an employee working only while a real RuntimeAssignment is
active. A claimed/RUNNING report Task without one does not animate work.

## Evidence checks

Promotion requires exact `task_id`, `claim_id`, `execution_unit_id`, `run_id`,
repository fingerprint, handoff hash, and at least two successful ended
RuntimeAssignments. It rejects provider failure, timeout, usage limit,
interruption, cancellation, missing artifacts, stale facts, unknown fact refs,
unsupported claims, and a non-PASS ResultReview.

The fact package is rebuilt after Provider execution. Changed canonical state
invalidates the report instead of publishing a stale summary.

## Completion gate

Implementation Tasks retain the existing test/review and
build/test/regression checks. Read-only Tasks use:

- acceptance: evidence-checked ResultReview PASS
- provenance: exact Task/claim/unit/run linkage
- freshness: current repository fingerprint
- integrity: immutable TaskResult artifact hash

No synthetic test or code-review PASS is recorded.

## Presentation and recovery

`task_results` owns no status. Task Detail projects its summary, sections,
limitations, next actions, fact references, and artifact hash. The Task remains
the sole lifecycle authority.

Before promotion, existing Dispatcher/provider failure and claim recovery rules
apply. After the durable result insert, finalization is idempotent: missing
report runs, canonical transitions, ExecutionUnit release, and claim release are
completed without creating a second result.

