# PR follow-up implementation plan

Goal: reduce manual discovery and handoff of new PR check failures and review change requests, without moving existing Free features behind a paywall.

Architecture: a read-only GitHub CLI adapter and a bounded coordinator over LocalComposition, current project grants, saved verified methods, existing deterministic verification, SQLite and local review drafts. No new execution engine, remote writes, account service or payment activation.

Approved scope: synthetic validation only; zero actual Provider/GitHub account calls, commits, pushes, user-project execution or host installation changes. Preserve all baseline files and use hash-guarded integration. New functionality is an experimental Plus candidate, not evidence of willingness to pay.

## Observable behavior and review focus

- Only HTTPS github.com PR URLs; fixed GET endpoints and bounded pagination. Remote text is untrusted data, never command or permission authority.
- Explicit preview and start consent bind project, existing verified method, origin, clean local HEAD, current PR SHA, command, allowed files and total AI-call ceiling. No checkout/pull or new grant.
- App-open monitoring for at most 24 hours; at most one local repair draft per monitor. Restart pauses it. Duplicate events/start and lost responses must not dispatch twice.
- CI failure uses existing approved command as a deterministic preflight. Nonreproducible CI, environment errors, head/scope/grant drift and unknown usage stop for attention, never invent success.
- Each actual Provider dispatch, including rework, counts against the monitor's bound. Completion requires current independent command and scope evidence. Local draft is distinct from GitHub CI success.

## Tasks (execute inline)

- [x] TDD read-only adapter: URL/identity, fixed GETs, pagination, review supersession, current-head binding, malformed/moving results, secret redaction.
- [x] TDD coordinator: preview/start, deterministic preflight, bounded existing Runtime dispatch, duplicate prevention, drift/stop/restart/storage failures and fresh local result.
- [x] SQLite optional state validation and strict IPC; compatible with legacy state and rollback on invalid writes.
- [x] Folded conversation-composer UI: prepare, scope/consent/limit, waiting/action-needed/local draft and stop; remote and local results clearly distinguished.
- [x] Targeted tests then full Desktop and relevant Python regression; independent high-risk review and fixes.
- [x] Separate beta.37 build, actual Electron synthetic E2E, narrow/light/dark/zoom screenshots and SQLite reopen; no NSIS install.
- [x] Final diff and hash-guarded source integration; roadmap/report with executed and NOT_RUN evidence. No paid-value claim from synthetic tests.

Official API references: cli.github.com/manual/gh_api; docs.github.com/en/rest/checks/runs; docs.github.com/en/rest/pulls/reviews; docs.github.com/en/rest/pulls/comments.

Execution note: final receipts in the artifact root establish passing counts and source integration. Actual external and paid-value validation remains NOT_RUN.
