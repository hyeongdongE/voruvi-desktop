# Read-only Office Projection — schema version 1

`GET /api/office` is a pure presentation projection over matching Snapshot v1
and Organization v1 observations. It owns no Task, assignment, Gate, employee,
or Company state and performs no writes. Snapshot v1 and Organization v1 remain
unchanged.

```text
Harness Task + live RuntimeAssignment
          + Employee/Department presentation registry
          + persisted approval/attention records
                           ↓
                 Office Projection v1
             ┌─────────────┴─────────────┐
       Task marker                 Active employee marker
```

A Task marker does not imply an employee. An employee marker requires an
explicit, liveness-backed active RuntimeAssignment already joined by
Organization v1. Historical telemetry, provider identity, catalog membership,
capability similarity, Task text, and timestamps never create activity.

## Zones and precedence

| Zone | Meaning |
|---|---|
| `WORK_QUEUE` | PLANNED/READY Tasks, or RUNNING Tasks with no assignment |
| `PRODUCT_ANALYSIS` | RUNNING assignment in Product & Analysis |
| `DESIGN_STUDIO` | RUNNING assignment in Design |
| `ENGINEERING_FLOOR` | RUNNING assignment in Engineering |
| `QUALITY_SECURITY` | RUNNING assignment in Quality & Security |
| `OPERATIONS_DOCUMENTATION` | RUNNING assignment in Operations & Documentation |
| `TEST_LAB` | canonical VERIFYING |
| `REVIEW_ROOM` | canonical REVIEWING |
| `HUMAN_APPROVAL` | latest persisted rejected approval requiring human attention |
| `BLOCKED_RECOVERY` | canonical BLOCKED/FAILED or source-backed attention |

COMPLETED Tasks are omitted from the active floor. Workflow states take
precedence over department zones: human approval attention, blocked/failure,
review, verification, RUNNING department work, then queue. Human Approval is a
human-only marker zone and always has zero AI employees. The current canonical
model does not expose a structured pending-approval-to-Task join; the projection
therefore does not parse reason strings or invent one.

## Behavior contract

Behaviors are coarse visual intent, not business truth or animation:

- `NONE`: no active assignment; roster-only employees do not appear on the floor.
- `GENERIC_WORK`: active assignment plus canonical RUNNING.
- `VERIFY`: active assignment plus VERIFYING.
- `REVIEW`: active assignment plus REVIEWING.
- `WAIT_BLOCKED`: an actually live assignment remains bound to BLOCKED.
- `ATTENTION`: a contradictory, failed, or unresolved projection needs inspection.

No `CODING`, `THINKING`, `DEBUGGING`, reading, conversation, motion, coordinate,
or animation state is inferred. A provider is provenance only and cannot affect
employee identity or behavior.

## Concurrency and anomalies

One EmployeeProfile can retain multiple assignment/runtime-instance records.
The contract does not clone the employee. If concurrent assignments disagree on
zone or behavior, the aggregate employee intent is `ATTENTION` with no aggregate
zone, while the individual assignments remain visible.

Contradictions are reported in the bounded `anomalies` collection, including
watermark mismatch, COMPLETED plus active assignment, assignment without Task,
unknown EmployeeProfile, invalid department, unknown Task state, and unassigned
runtime. Projection never repairs canonical state. Missing joins remain unknown.

## Source, confidence, consistency, and bounds

Task state retains its canonical source/confidence. An employee zone is `JOINED`
only from a valid Task, live assignment, EmployeeProfile, and Department mapping.
Profile data remains marked `presentation_registry`; it is not canonical
execution truth.

Office v1 carries the observed Snapshot and Organization watermarks. A mismatch
returns `consistent=false`, no canonical watermark, and an anomaly. The browser
applies Snapshot, Organization, and Office together only when all three
watermarks match; otherwise it becomes STALE and converges through the existing
SSE invalidation plus fresh GETs. There is no global transaction or cursor.

Default bounds are 50 Tasks, 50 active employees, 50 attention items, and 50
anomalies. All collections expose the common `total`, `returned`, and
`truncated` metadata. Office v1 contains only identifiers and small projection
metadata; it does not duplicate Snapshot events, Evidence, logs, diffs, prompts,
paths, provider sessions, PIDs, or commands.

## Security and future renderer boundary

The endpoint inherits the loopback-only GET surface, safe errors, CSP,
no-store, nosniff, frame denial, and no-referrer headers. Mutation verbs remain
405. The Browser view is structural text for contract verification only. A
future renderer may map zones and behaviors to coordinates and animation, but
those visuals must never write back or manufacture activity.
