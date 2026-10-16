# Canonical Employee and Department Projection

This document owns presentation roster and runtime-assignment join semantics.
Canonical business state remains defined by [READ_MODEL.md](READ_MODEL.md), the
bounded transport remains [SNAPSHOT_CONTRACT.md](SNAPSHOT_CONTRACT.md), and
reconnect behavior remains [LIVE_MONITOR.md](LIVE_MONITOR.md).

## Contract decision

Snapshot schema version 1 does not explicitly permit additive top-level fields
and defines `agents` as a minimal canonical catalog with evidence-only active
assignments. It therefore remains unchanged. Organization is a separate
read-only presentation contract:

```text
GET /api/organization (organization schema_version=1)
  departments          bounded presentation departments
  employees            bounded stable presentation profiles
  active_assignments   bounded explicit joins only
  unassigned_runtime   explicit runtime records with no profile join
  counts               roster, joined-active, unassigned-runtime
```

The response carries the canonical Snapshot watermark it observed. The browser
accepts Snapshot and Organization together only when those watermarks match.
SSE invalidation and reconnect refetch both projections; no new realtime
protocol or authority is introduced.

## Identity boundaries

An EmployeeProfile is version-controlled presentation metadata. Its stable
identity is anchored one-to-one to a production `AgentManifest.agent_id`:

```text
EmployeeProfile (name, department, job title, avatar key)
       != Runtime Assignment (task, run, state, role)
       != Provider provenance (Codex, Claude, or unknown)
```

`agent_id` is the manifest catalog and Registry lookup key. There is no rename
migration mechanism; a rename is therefore treated as a new presentation
binding that requires a reviewed config edit. Provider is prohibited from the
profile schema and cannot affect employee id, name, department, or avatar.

The production seed currently has 16 JSON manifests. The adversarial
`overreaching-reviewer` fixture is explicitly excluded, leaving 15 enabled
profiles. The registry requires exact coverage: no unknown, duplicate, missing,
fixture, or decorative employee is silently accepted.

One manifest can be selected for multiple capabilities in one team and separate
Supervisor processes have no global runtime-instance identity. Whether one
manifest may represent multiple simultaneous human-like employees is therefore
`CURRENTLY_UNRESOLVED`. V1 creates no duplicate employees. Multiple future
explicit assignments may appear under the same stable profile until canonical
instance identity exists.

## Departments

Departments are organization projection, not Office zones. Every AI-staffed
department is backed by current manifest categories or declared capabilities:

- Product & Analysis: product planning and repository analysis.
- Design: UX and UI design.
- Engineering: architecture, backend, frontend, database, and performance.
- Quality & Security: tests, adversarial testing, code review, and security.
- Operations & Documentation: release/deployment preparation and documentation.
- Human Governance: the real Human Authority/Gate boundary, always human-only
  with zero AI employees.

Capabilities are labeled as Registry-declared capabilities. They are not a
proven Company Capability Ledger.

## Runtime assignment policy

Roster membership never means active work. Unassigned profiles report the
presentation status `NO_ACTIVE_ASSIGNMENT`, not online or idle.

An assignment joins only when the canonical `agents.active_assignments`
collection contains an active record with an explicit `assignment_id` and
`agent_id` matching `EmployeeProfile.agent_manifest_id`. Task state is then read
from the canonical Harness Task with the explicit task id. Provider, role text,
timestamps, task prose, and “latest run” are never join keys.

Unknown manifest identifiers remain in `unassigned_runtime` with `UNKNOWN`
confidence and do not increase `active_assignment_count`. Historical records
without `active=true` are not current work. Provider is displayed only from the
joined assignment's provenance and never changes profile identity.

Canonical live assignments now come only from the Harness ExecutionUnit runtime
records described in [RUNTIME_ASSIGNMENT.md](RUNTIME_ASSIGNMENT.md). Production
still reports active assignments 0 when no explicit live record exists.
Completed Supervisor telemetry remains historical provenance, not activity.

## Validation, bounds, and safety

`organization_profiles.json` is deterministic, human-editable stdlib JSON and
is never written at runtime. Loading validates schema version, unique ids/names/
avatars, department references, fixture exclusion, complete production
manifest coverage, mapping rationale, and the human-only boundary. Invalid
config fails clearly; no fallback roster is generated.

Profiles carry an explicit `enabled` flag. Under the current
`require_complete_roster=true` policy every production manifest must have one
enabled profile, so disabling one without an approved roster-policy change is a
validation error rather than a silent disappearance.

The endpoint uses the existing loopback, no-store, CSP, frame-deny, nosniff,
safe-error, and mutation-405 boundary. It creates no DB, table, AgentManifest,
Task, run, event, Evidence, checkpoint, or Knowledge write. Paths and profile
config locations are not returned.
