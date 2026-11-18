# Windows Local Trusted Desktop P0

The existing Electron shell, navigation, cards, typography and private Python engine remain the application. Local Trusted execution is a separate capability from Company/Governed execution. A local response marked COMPLETED means the provider finished its turn; it does not grant Governed verification or deployment authority.

## Development and data

Use the Windows checkout for ongoing edits. Do not edit its WSL source concurrently. Run the existing Windows launcher or the checked-in `desktop` application with its audited embedded backend. Node/npm/Git and user-installed native Codex/Claude executables are required. The desktop bundle contains Python; `.venv` is for source Python tests.

Local sessions, projects, worktree intents, visible messages and approval decisions use the namespaced `local_trusted_runtime` table in the existing profile `knowledge.sqlite3`. No second session database is introduced. Writes have a revision check and an immediate SQLite transaction. Storage failure stops new work and preserves the last durable state. Canonical Company/Harness sessions and their evidence are not rewritten or silently imported. The migration-preserved Harness snapshot remains read-only and inactive.

Credentials stay in the installed CLI's existing login mechanism. The application checks login status without extracting tokens. Executable discovery uses native binaries on PATH, the user's `.local/bin`, and Codex npm vendor layouts. `CODEX_BIN` and `CLAUDE_BIN` accept native executable overrides; shell shims are not used.

## User flow

1. Open **내 작업**, add an existing project folder, and choose Codex or Claude Code.
2. For parallel changes, create an independent worktree for each session. A worktree starts at the current commit; dirty source files are not copied into it. Non-Git project folders also support sessions.
3. Create a session, enter a request, confirm the selected provider/folder transmission scope, and send it. Review any actual provider permission request before allowing or denying it.
4. Select another session while work continues. **이 세션 중단** stops only the selected run. The default concurrent limit is four; two active runs in the same directory are refused.
5. Send another request in a saved session to resume its provider conversation. Provider-side history must still exist. There is no automatic prompt replay.
6. Inspect tracked Git diff and the separate untracked-file list. Cleanup requires an explicit confirmation and refuses dirty or running worktrees. It never uses force, reset or clean, and preserves the branch.

Worktrees are managed under the existing profile's `worktrees` directory. Uncertain Git operations retain a durable intent and are reconciled on restart. Residual folders are shown for review and are never automatically deleted.

## Execution and recovery

Each run has an independent helper and run UUID. Codex uses native `app-server --stdio` JSON-RPC with thread/start or thread/resume and turn/start. Claude uses the pinned official `@anthropic-ai/claude-agent-sdk` transport with the installed native executable, existing user/project/local settings, and its permission callback. Neither transport enables an approval bypass. Reasoning/thinking deltas are not saved as conversation output.

Closing the desktop requests cancellation and waits for owned processes to exit. An unconfirmed termination retains the reservation and keeps the window available. Broken IPC still attempts termination of the owned process tree. Engine restart cannot replace an old local runtime until its termination is confirmed. Startup inspects recorded worker PIDs, expires approval requests, and marks unfinished saved sessions RECOVERABLE or INTERRUPTED; it never presents a dead process as reattached. A prior live recorded process blocks resending until its exit is confirmed.

Approvals are scoped to the session, run and request and are single use. The CLI can still refuse a request. Tool progress logs are bounded to 500 entries with an omitted-count notice; messages remain persisted separately. The state envelope is limited to 16 MiB and a single streamed response to 2 MiB. There is no archival/purge UI in this P0.

## Verification

```powershell
cd <Windows checkout>\desktop
npm test
node tests\native_local_lifecycle.cjs
# The native lifecycle test requires Playwright via PLAYWRIGHT_MODULE or local installation.
# Set SUPERVISOR_TEST_EXE to test a packaged/installed executable.
cd ..
.venv\Scripts\python.exe -B -m unittest tests.test_desktop_local_state tests.test_desktop_engine tests.test_desktop_dynamic_agents tests.test_desktop_bundle tests.test_file_diagnostics tests.test_desktop_connections tests.test_provider_connection_contracts
```

The model-free native lifecycle test injects an unconfirmed-shutdown boundary and kills only its own private Python test engine. It never starts a provider turn. Native UI/SQLite/Git fixtures and actual provider calls must be reported separately.

## Current validation limits (2026-10-18)

Actual Windows source desktop calls used the user-approved budget of Codex 3 + Claude 2. Both providers streamed real responses, returned persistent session IDs, requested real tool approval, and recalled prior conversation markers on resume. Codex and Claude ran in separate worktrees; cancelling Codex did not stop Claude. One Codex call was consumed when a rapid provider selection was dropped during an outstanding worktree lookup; per-control change guards now fix that bug. No extra calls were made.

The Codex-created synthetic file is visible by name and size but reads from the desktop user's process fail with EPERM/Access denied. Its parent has OWNER RIGHTS and Codex sandbox identities; the file DACL cannot be read by this user. This supports a filesystem ownership/ACL compatibility hypothesis, but the file owner/DACL and complete cause are not confirmed. The existing production profile also has OWNER RIGHTS inheritance. No ACL changes, sandbox bypass or new OS security architecture were introduced. Treat provider turn completion separately from a validated, readable artifact.

The user subsequently approved three more calls (Codex 1, Claude 2), for eight total. The final installed build resumed the interrupted Codex conversation and returned its original marker. Claude resumed its context and completed a read-only wait. A test harness initially killed its launch wrapper instead of the Electron main; that attempt is excluded from main-crash success. The actual main was then identified and closed. During the last planned Claude resume call, a one-shot fault killed the real main immediately after genuine streamed marker text was durably saved while the state was RUNNING. Restart restored the same conversation/ID as RECOVERABLE with expired approvals and no previous process alive. An independent process inventory confirmed known main/engine/worker PIDs, their direct children, and the test Claude resume-ID process were absent. No further model request was made after this final RECOVERABLE restoration. The installed executable also fails to read the existing Codex-created file with EPERM, so the overall result remains PARTIAL. Company/Harness Linux dependencies remain separate compatibility limitations; this P0 does not port them.
