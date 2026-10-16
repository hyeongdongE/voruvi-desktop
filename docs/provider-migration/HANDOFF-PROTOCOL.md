# Handoff protocol

A handoff references a real checkpoint and contains structured goal, completed,
current, next, changed files, Git state, task groups, decisions, findings,
evidence, tests, background processes, unresolved questions and required
authority. The checkpoint carries the human-readable phase summary.

The receiver verifies the exact target provider, current state version, HEAD,
dirty flag, changed-file set, referenced files and evidence records. It rejects
provider impersonation, reuse of an accepted handoff, stale versions, missing
artifacts and Git drift as `INVALID_HANDOFF`, `STALE_HANDOFF`,
`MISSING_EVIDENCE`, `STATE_CONFLICT` or `GIT_STATE_CONFLICT`.

A provider may not place completed tasks in a handoff without evidence refs.
Those refs still do not complete harness tasks: the existing deterministic gate
must validate the evidence. Background processes are descriptive and must include
enough identity and output information for the receiver to avoid duplicate work.

The protocol works in both directions and after native-session loss because
acceptance depends on Company Session state and repository observations, not a
chat transcript.
