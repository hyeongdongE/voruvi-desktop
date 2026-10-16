# Provider-independent AI Company runtime

```text
Founder
  -> AI Company runtime
  -> logical Company Session (company_session_id)
  -> Codex or Claude native session reference
  -> harness.db canonical state
  -> deterministic Evidence / Gate / Authority / Trust
  -> repository
```

The migration extends the existing `_workspace/harness.db`; it does not introduce
a second canonical database. Existing goals, tasks, runs, findings and transitions
remain authoritative. Additive tables hold provider bindings, requirements,
decisions, artifact/evidence provenance, provider runs, checkpoints, handoffs and
boundary verification.

Every session mutation starts `BEGIN IMMEDIATE`, compares the caller's
`expected_version`, updates exactly one version, and appends exactly one event in
the same transaction. A stale writer receives `STALE_STATE`. Events are an audit
history of facts and summarized rationale, never private chain-of-thought.

`ProviderRuntime` is the common execution contract. `CodexAdapter` and
`ClaudeCodeAdapter` own CLI arguments, sandbox mapping, environment filtering,
structured output, native references, timeout and interruption classification.
The Supervisor accepts both runtimes through `--provider`. Codex is the default
after the full migration regression gate passed on 2026-09-18; Claude remains an
independent compatibility and rollback runtime. Provider sandbox is only one input; existing Company permission,
write scope and authority checks still decide whether work may pass.

Context is projected in tiers. Bootstrap returns HOT state: goal, current tasks,
blockers, next actions, latest checkpoint, latest handoff and current Git state.
Requirements and recent decisions are WARM. Append-only events and older records
are COLD and queried only for audit or reconstruction.

Rollback is code-level and schema-safe: select `--provider claude` or use the
unchanged Claude adapter and hooks. Additive SQLite tables may remain unread by
old code. No destructive DB migration or legacy entrypoint removal is required.

Codex Remote Control is an optional native-session transport. A mobile ChatGPT
client may steer the Codex app-server running on the repository host, while the
logical session, evidence, authority and checkpoints remain in AI Company's
canonical store. Pairing identity and a Codex thread id are provider references;
neither may be used as `company_session_id`.
