# Canonical Web Read Model

Live Agent-to-Task execution binding is defined separately in
[RUNTIME_ASSIGNMENT.md](RUNTIME_ASSIGNMENT.md); it remains a Harness-owned
canonical record rather than Web state.

The Web Control Plane is a read-only projection. It is not an Authority, does
not own a task/gate/attempt lifecycle, and cannot complete or mutate Company
work. Every business state in schema version 1 comes from an existing source.

## Source adapters

| Adapter | Canonical source | Data | Watermark |
|---|---|---|---|
| `SessionSource` | `_workspace/harness.db` Shared Session tables | session, session events, Evidence refs, checkpoint, provider runs/verifications | `company_sessions.state_version` |
| `HarnessSource` | `_workspace/harness.db` Harness tables and `_workspace/execution/` ledger | active/configured Goal, Tasks, test/review runs, events, explicit live runtime assignments | native maximum transition/run/event ids plus Goal timestamp and execution-ledger digest |
| `CompanySource` | `_workspace/company.db` | projects, gate results, approval receipts, department runs | native maximum ids plus project timestamp |
| `SupervisorSource` | Supervisor run JSON directory | completed run summaries only | latest run file name/size/mtime, or `null` |
| `KnowledgeSource` | Knowledge tables in `_workspace/harness.db` | counts and small note refs only | latest persisted Knowledge revision, or `null` |
| `RegistrySource` | packaged `registry/seed/*.json` | minimal production AgentManifest catalog | SHA-256 of the read-only seed catalog |

All SQLite adapters open an existing database using `mode=ro`, enable
`PRAGMA query_only`, and install an authorizer that rejects DDL and DML. They do
not call `harness.db.connect`, `company.db.connect`, `SessionStore.connect`,
`Knowledge Ledger.connect`, or `registry.Store`; those constructors can migrate,
seed, sync, or otherwise write.

`overreaching-reviewer` is an adversarial fixture and is excluded from the
production Agent catalog. Catalog membership is not an active assignment.
Schema version 1 reports no active agents unless a future canonical source
provides a live, joinable assignment. Completed Supervisor telemetry does not.
Stable presentation profiles and departments live in the separate
[Organization contract](ORGANIZATION.md); they do not alter Snapshot v1.

## Identity, precedence, and joins

- Harness Task id and state are the implementation task truth. Shared Session
  `active_tasks` is not used as a task index.
- Company Project id and state are the product lifecycle truth.
- Shared Session id and `state_version` are continuity/provenance truth.
- Provider status is runtime provenance. It never overwrites Task state.
- Evidence joins to a Task only through persisted `task_id`.
- Session joins to Harness Goal only when persisted `session.goal_id` equals
  the selected Harness Goal id.
- Project-to-Harness and Supervisor-run-to-Task remain unjoined until an actual
  external/provenance id exists. Text, timestamps, and apparent similarity are
  not join keys.
- Harness `attempts` is exposed as `attempt_number`; no independent Attempt
  entity or table is created.

## Confidence

- `DIRECT`: a field is explicitly present in one canonical source.
- `JOINED`: records are connected by an explicit persisted identifier.
- `UNKNOWN`: no reliable identifier exists. The field stays null/empty.

There is no generic `INFERRED` state. `RUNNING` is never renamed to
`IMPLEMENTING`; schema version 1 leaves `presentation_activity` unknown.

## Failure and consistency

A source failure is returned as bounded `source_health`; paths, SQL and
tracebacks are not returned. The snapshot is `partial=true` while healthy
sources remain visible. Harness failure therefore cannot silently look like an
empty task board.

The builder reads a composite watermark before and after its source reads. Any
component change produces `consistent=false`,
`consistency_reason=source_changed_during_snapshot`, and `changed_sources`.
There is no retry loop and no distributed-transaction claim.

## Explicitly absent

The canonical path does not import or query old `ControlPlaneStore`,
`ExecutionWorker`, `company_control_*`, custom commands, or custom gates. It
creates no database/table/cache. SSE, browser binding, command endpoints,
Office behavior, and mutation UX remain outside this read model. Employee and
department presentation metadata is a separate read-only projection.
