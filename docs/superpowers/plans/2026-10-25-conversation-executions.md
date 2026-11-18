# Conversation and internal execution separation

**Goal:** One sidebar item per user conversation; follow-up requests, results and collaboration stay in that conversation, while each internal execution retains its own identities, permission and verification records.

**Architecture:** Reuse plans and sessions without destructive migration or a second transcript store. New plans carry a host-validated root/previous-plan link. Legacy plans become separate conversations and only exactly matched child sessions are projected inside their parent. Direct Provider sessions retain their existing continuation behavior. New conversation starts a blank composer; its first request persists the new sidebar entry, as in conventional chat products.

**Constraints:** No real Provider calls, commits/push, user-data migration/deletion, main-install replacement or grants. Same-title records are never guessed to be one conversation. Previous results are context data, not authorization or independent PASS. Current project allowance applies on every execution; FULL_ACCESS never carries over.

## Review focus
- Foreign/stale/forked links must not merge histories or leak project data.
- Prior results/files/context must not disappear or be falsely attributed after a follow-up, failure or restart.
- Internal task creation must not create sidebar entries; explicit new/direct chats remain separate.
- Follow-ups must not silently restart from a clean Git seed or combine independent workspaces.
- Source/task/run Evidence and current verification stay separate from conversation identity.

- [x] RED: shared read-only lineage/projection, same-title separation and legacy preservation; host continuation guards/context/current-grant/workspace; browser one row after repeated sends and new-chat behavior.
- [x] Implement bounded conversation lineage helper shared by host/renderer; add optional continuation IPC and sealed metadata, same-workspace continuation only when unambiguous. Preserve worktree checks and reject unsupported branch merging.
- [x] Implement one conversation row for each plan lineage, accumulated turn rendering and current-turn composer; retain technical task/Provider sessions in details, approval navigation and direct-session continuations.
- [x] Independent integrity review, targeted and full Desktop/related Python regression.
- [x] Separate beta.20 actual Windows/synthetic workflows and SQLite restart, size/theme/zoom visual QA; baseline-guarded product integration, roadmap and report.
