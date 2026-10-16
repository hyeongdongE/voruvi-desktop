# Canonical Runtime Assignment

This document owns the execution-to-Agent binding used by the read-only Web
projection. It does not define Office zones, behavior, animation, or employee
presentation identity. Those remain downstream projections.

## Canonical owner and boundary

Harness `ExecutionUnit` is the canonical owner because it already owns the
explicit Task/attempt lease, process identity, heartbeat, release, and crash
reclaim contract. No assignment database, Web table, or parallel control plane
was added.

```text
Harness Task (RUNNING)
  -> Harness ExecutionUnit (task, attempt, lease, recovery)
     -> RuntimeAssignment (one actual provider invocation)
        -> AgentManifest id
        -> RuntimeInstance id
        -> optional Supervisor run id
        -> provider/role provenance
```

Supervisor opens a runtime assignment immediately before calling a concrete
provider runtime and closes it after the call returns or raises. Agent selection,
team composition, a manifest being available, historical telemetry, and tool
trace records are not assignment starts.

Task binding is explicit. `supervisor ... --task-id N` may bind only to the
already-ACTIVE Harness ExecutionUnit for Task N. With no `--task-id`, Supervisor
continues to run but creates no canonical assignment; with an invalid or
unleased task id it fails closed before the provider call. Titles, timestamps,
capabilities, provider sessions, and role strings are never task join keys.

## Identity hierarchy

- `employee_id`: stable Web presentation identity.
- `agent_manifest_id`: stable Registry definition and the only employee join key.
- `runtime_instance_id`: immutable UUID-prefixed identity for one concrete
  provider invocation.
- `assignment_id`: immutable UUID-prefixed identity for the Task/Run-to-instance
  relationship. It is deliberately distinct from the runtime instance id.
- `task_id`: explicit Harness Task id inherited from the owning ExecutionUnit.
- `attempt_number`: explicit Harness attempt number inherited from that unit.
- `run_id`: optional preallocated Supervisor run id. The completed telemetry
  record reuses it; it is not a Harness test/review run id.
- `provider`: execution provenance only. It is never employee identity.

One manifest may have multiple simultaneous runtime instances. The ledger and
Organization projection preserve every distinct assignment. V1 does not create
a second employee profile for concurrent instances; Office representation of
that case is deferred.

## Lifecycle and recovery

The assignment lifecycle has only `ACTIVE` and `ENDED`. The terminal provider
status is recorded separately so provider failure cannot change Harness Task
state. Normal return records the provider outcome status; a Python-level
interruption records `INTERRUPTED` and re-raises.

`provider_failure` is true only for runtime statuses that unambiguously mean a
provider condition (`TIMEOUT` or `USAGE_LIMIT`). Generic `FAILED`, invalid
output, and the mixed-meaning `NOT_RUN` status are not relabeled as provider
failure. None of these assignment outcomes changes Harness Task state.

Each active record carries the Supervisor process PID plus the kernel process
start identity already used by Harness recovery. Web projects an assignment as
active only when all of these are true:

1. its ExecutionUnit is `ACTIVE`;
2. its assignment lifecycle is `ACTIVE`;
3. the recorded runtime process identity is currently `ALIVE`.

`DEAD` or `UNKNOWN` process identity is never displayed as active work. A hard
kill can leave the durable record lifecycle at `ACTIVE`; the read projection
suppresses it rather than inventing a terminal event. The existing ExecutionUnit
lease/reclaim path remains responsible for task recovery. The orphan record is
retained for audit and is a known limitation: this slice does not add a daemon,
heartbeat protocol, or synthetic terminal event.

## Persistence, watermark, and Web projection

Runtime records are per-assignment sidecars inside the existing Harness
execution ledger under `_workspace/execution/runtime/`. They explicitly name
their owning ExecutionUnit, avoiding read-modify-write races with its heartbeat
and release record. There is no DB schema change or migration. Per-assignment
writes are atomic and serialized with a POSIX fail-closed lock.

Snapshot schema version 1 and Organization schema version 1 remain unchanged.
Their existing active-assignment collection is now populated with explicit
records and adds `runtime_instance_id` inside each item. Older clients ignore
that additive item field; the current client displays it. PID, process identity,
prompt, command, provider-native session id, filesystem path, and secrets are
not projected.

The Harness composite-watermark component includes a SHA-256 digest of the
execution ledger. Start and end therefore invalidate the current Snapshot and
the existing SSE/fresh-read flow converges Snapshot and Organization together.
The digest is descriptive change detection, not a global event sequence.

## Non-assignments

The following never create active work:

- a production AgentManifest or EmployeeProfile existing;
- a selected seat before its provider call;
- a RUNNING Task without an explicit runtime record;
- historical Supervisor telemetry;
- provider provenance by itself;
- `tool_trace.agent_id`;
- capability, role, title, timestamp, or task-text similarity.

Unknown manifest ids remain `unassigned_runtime`. Missing task/run joins remain
unknown. The Web surface remains GET-only and cannot start or end assignments.
