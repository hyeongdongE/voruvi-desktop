# Interactive Office — Work Intake and Task Detail

## Boundary

The browser submits work to the Company; it never prompts a Provider. The
implemented path is:

```
authenticated HumanPrincipal
  -> POST /api/commands/harness/goals/{goal}/work
  -> Host / Origin / CSRF / scope / project / session checks
  -> at-most-once command receipt
  -> existing harness.tasks.create_task()
  -> canonical PLANNED -> READY Task
  -> existing Snapshot / Office invalidation
```

There is no browser-to-shell, browser-to-Codex, browser-to-Claude, or Web-owned
Task table. The original request is stored verbatim in the canonical Harness
`tasks.objective` field. The separate operator-auth database stores only a
request digest and the bounded command result; it does not store the request
body or a credential.

## Intake contract

The command scope is `harness.task.create`. The server is configured to exactly
one Harness Goal and one Company Project. A session must be Company-Session
bound and project-bound; the adapter refuses a different or inactive Goal. The
client supplies only:

- an idempotency key;
- the latest Goal revision returned by the work-context endpoint;
- the original instruction (1–3000 characters).

The server derives HumanPrincipal identity from the authenticated operator
session. Client `principal_id`, `actor`, `provider`, `agent`, and lifecycle
fields are not part of the contract and cause rejection.

Repeated delivery of the same request and idempotency key returns the same
receipt and Task. Reusing the key for different request bytes is rejected. A
crash after the Task mutation but before receipt completion remains
indeterminate and is never automatically replayed.

The canonical Harness requires acceptance criteria. Intake adds only the
deterministic policy criterion that the preserved request be satisfied and
verifiable Evidence be left. It does not infer domain-specific requirements,
choose a Provider, select an employee, or start execution.

## Task Detail v1

`GET /api/tasks/{task_id}` is a scoped, bounded, read-only projection. It reads
the configured Harness Goal and Company Session and exposes:

- the full original request and canonical state;
- acceptance and validation requirements;
- canonical transitions and their timestamps;
- bounded test/review run summaries (never raw commands);
- unresolved findings and blocked reason;
- canonical Evidence references and repository-relative artifact references;
- an evidence-backed result projection.

The result summary is the latest successful Harness review summary only. If a
completed Task has no user-facing review summary, the UI says so; it does not
invent one. Task Detail does not own Task state and never exposes private chain
of thought, raw Provider prompts, tool traces, credentials, or absolute paths.

## Execution limitation

The repository has sanctioned but separate execution boundaries:

- `harness task start` creates a governed ExecutionUnit;
- Supervisor invocation creates the actual RuntimeAssignment at Provider call;
- tests, review, Gate, and Evidence decide completion.

There is currently no always-running canonical dispatcher that claims a newly
created READY Task and invokes Supervisor. The Web command plane therefore does
not auto-start work: doing so by spawning a shell or Provider from the HTTP
handler would violate the authority boundary. A submitted Task truthfully stays
READY until the existing external execution operator starts it. Designing a
durable dispatcher is a separate canonical architecture task.

## Korean and mobile UX

The primary shell, status labels, work composer, Task center, drawers, Gate,
and renderer signage are Korean-first. Canonical state codes remain visible as
secondary technical identifiers. On narrow screens the composer is an
expandable, safe-area-aware bottom control and Task detail uses the existing
scrollable bottom sheet. The Office remains usable if WebGL fails.

Available roster employees use renderer-only `SEATED_IDLE`. This is not work.
Only an explicit live RuntimeAssignment produces working behavior. All seat,
desk, posture, camera, material, and signage values remain renderer-owned.
