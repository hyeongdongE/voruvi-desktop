# Windows conversation workspace

The existing Local Trusted desktop now opens a conversation workspace. The Company/Governed screens and protection decisions retain their existing behavior.

## Use

1. Add a project folder in the 280px sidebar. Its Claude Code and Codex sessions appear in separate collapsible groups, ordered by actual recent activity. Search filters the current project's sessions.
2. Use the plus button beside a provider to create its session. A session keeps its provider and working directory. Selecting another worktree opens the new-work screen; it never retargets an existing session.
3. Type a request, review the existing folder/request transmission consent, then send. Enter sends; Shift+Enter adds a line; IME composition Enter does not send. Active sessions expose Stop. Sending a follow-up resumes the existing provider session where supported by the adapter.
4. Session switches preserve running work and keep drafts separate in memory. Background replies and approval requests mark the corresponding sidebar session. Reopen that session to read its current messages and approval. Approvals are bound to session, run and request IDs; completed/expired requests cannot be replayed.
5. Open **작업 상세** for actual Git file status/diff, provider logs, and project/worktree information. Details are closed by default. Refresh reads current Git state; untracked files have a list entry and no invented diff. Dirty worktrees cannot be removed.

Messages remain in the existing profile's SQLite ledger. Browser localStorage holds only selection/group UI preferences. Unsent drafts and approval answer drafts are memory-only and do not survive restart. A restored session with a dead previous worker is recoverable, not falsely shown running.

Markdown uses the pinned local markdown-it asset, disables HTML and remote images, and opens validated HTTP(S) links through the OS. Code-copy exposes write-only bounded clipboard IPC. Attachments are explicitly unavailable because the existing local provider transport accepts text only. Knowledge import retains its separate existing flow.

Provider completion means response completion. The UI does not infer verification, passing tests, automated review or percentages from it. Actual provider logs remain available for inspection.

## Validate without model calls

From `desktop`, set `PLAYWRIGHT_MODULE` to the installed Playwright package if it is not on Node's module path, then run:

```powershell
npm test
node tests/native_local_workspace.cjs
node tests/native_local_lifecycle.cjs
npm run pack
$env:SUPERVISOR_TEST_EXE = (Resolve-Path 'release/win-unpacked/AI Supervisor Development.exe').Path
node tests/native_local_workspace.cjs
node tests/native_local_lifecycle.cjs
```

The workspace native test uses isolated TEST repositories/profiles and injected EventEmitter workers. Real Electron, typed IPC, SQLite, Git/worktrees, clipboard and window geometry are exercised. It never starts a provider CLI query. TEST worker messages are explicitly labelled and must not be reported as live model E2E evidence. The lifecycle test owns only its isolated backend process.

The packaged executable lives under `desktop/release/win-unpacked/`. The existing installed application and shortcuts are not updated by `npm run pack`. Do not move the executable away from its accompanying resources. The existing Codex artifact access-denied limitation remains outside this UI change.
