# Provider-independent Context Efficiency Layer

The Shared Company Session remains canonical. This layer creates a disposable,
task-specific `ContextPackage` for a provider; it never deletes canonical Goal,
Requirement, Decision, Evidence, Finding, Checkpoint, Git or Handoff records.

```text
Shared Company Session
  -> SharedSessionSource (read-only)
  -> ContextPlanner
     -> HOT required state
     -> selected WARM state
     -> explicit CONTEXT_EXPAND
  -> SkillRouter / ContextReadCache / ToolOutputBroker
  -> SessionLifecycle / TestPlanner / ROI controls
  -> Codex or Claude provider context
  -> deterministic Evidence / Gate / Authority
```

## Assurance boundary

`ContextAssuranceGate` fails closed for required-file omissions, raw tool
failures, timeouts and conflicts with canonical decisions. Critical context
(active requirements, authority, evidence requirements, contracts, blockers,
security findings, permissions and architecture decisions) cannot be COLD or be
removed by compaction. Optimization never changes Evidence, Gate, Authority,
HUMAN_REQUIRED, write scope, reviewer separation, stale evidence detection,
state versioning, registry verification or Shared Session conflict detection.

## Components

- `ContextPlanner`: task-aware HOT/WARM projection and stale-safe progressive
  expansion for file, symbol, module, dependency, history, logs, evidence and
  decisions.
- `ContextReadCache`: task/provider/scope keyed reuse with content hash plus Git,
  branch, requirement, task scope, contract and dependency invalidation.
- `ToolOutputBroker`: executes commands unchanged, preserves hashed raw logs and
  projects exit code, duration, counts and all critical failure lines. `LOG_EXPAND`
  retrieves a pattern or line range.
- `SkillRouter`: loads only matching core skill metadata while keeping references
  lazy; missing required coverage fails closed.
- `SessionLifecycle`: neutral `SESSION_ROTATE`, `CONTEXT_COMPACT` and
  `CONTEXT_EXPAND`. Claude maps rotate/compact to `/clear` and `/compact`; Codex
  maps them to a new native session and package rebuild.
- `TestPlanner`: targeted → integration → impact → required regression, with
  isolated failure diagnosis before the final full rerun.
- `SubagentROIGate` and `MCPROIPolicy`: reject duplicate/low-value use while
  allowing independent work and genuinely remote systems.
- `ContextTelemetry`: metadata-only counters with explicit MEASURED, ESTIMATED or
  NOT_EXPOSED labels.

The default composition root is `ContextEfficiencyLayer`. Operators can inspect
a projection with `python -m context_efficiency plan` without starting a native
provider session.
