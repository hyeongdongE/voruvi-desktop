# Shared Company Session

`company_session_id` identifies work across provider-native sessions. Provider
references are replaceable metadata. Losing a Codex thread or Claude session does
not end the Company Session.

The schema covers Session, Requirements, Decisions, Artifacts, Evidence,
Checkpoints, Handoffs, Provider Runs and per-provider verification. Goal, Tasks,
Findings and deterministic Runs reuse existing harness tables when `goal_id` is
linked. Important mutations emit events such as `SESSION_CREATED`,
`PROVIDER_CHANGED`, `REQUIREMENT_ADDED`, `DECISION_RECORDED`, `EVIDENCE_ADDED`,
`CHECKPOINT_CREATED`, `HANDOFF_CREATED` and `HANDOFF_ACCEPTED`.

Bootstrap verifies the repository and returns current Git HEAD, branch, dirty
state and changed files alongside HOT/WARM state. Checkpoints require the common
phase fields and capture Git state from the repository rather than trusting a
provider claim. `USAGE_LIMIT`, `TIMEOUT`, `CANCELLED` and `INTERRUPTED` are
recoverable run states and never mean that a capability is permanently absent.

Concurrent writers must supply the version they read. The store never performs a
last-write-wins overwrite. SQLite serializes the check/update/event transaction,
so two providers racing from version N produce one N+1 mutation and one
`STALE_STATE` response.
