# Conversation Workspace UI Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans inline, task by task. One final independent review; no per-task implementer agents.

**Goal:** Make the existing Windows desktop a conversation workspace with a 280px grouped Claude/Codex session sidebar, selected-session chat, and optional work detail panel.
**Architecture:** Reuse LocalRuntime, typed IPC, existing SQLite state and Electron shell. Separate pure local view/Markdown rendering from the existing local controller. Add only a bounded write-only clipboard route; provider transport and persisted session schema remain unchanged.
**Tech Stack:** Existing vanilla JavaScript/CSS/Electron/Python; pinned markdown-it with HTML/images disabled and validated links, no new framework.
**Spec:** User attachment a27a87fd-9718-43d1-988d-86807003e0ca/붙여넣은 텍스트.txt.

## Global constraints and settled design

- Work only in C:\Dev\AI-Supervisor; preserve current dirty bytes before editing. No WSL writes, Commit/Push or new model calls.
- User-approved direction: Claude and Codex together as separate collapsible recent-session groups; project filter/search; one selected conversation; details closed by default. Keep brand, existing font/color tokens and Company/Governed screens.
- Composer stays at bottom, Enter sends and Shift+Enter inserts newline; IME Enter never sends. Provider is immutable for an existing session. New sessions are created explicitly for a provider.
- Attachments are not offered as working: the existing local send contract is text-only. Show the current limitation, preserve existing knowledge import separately.
- Only actual runtime state/logs/Git data drive progress/result UI. Provider completion is not independent verification; no inferred test-pass or fabricated percentage.
- Sidebar view preferences may store IDs/collapse state in browser localStorage; conversation data stays in existing SQLite. Unsent drafts remain per-session in memory.
- No changes to OS permissions, the existing Codex artifact EPERM issue, credential architecture or excluded P1/P2 engines.
- Ruling: use the existing dirty Windows checkout, as explicitly requested; an isolated clean worktree would omit the user's uncommitted P0. Back up baseline files/hashes instead. Existing Linux bootstrap/canonical DB stays inactive.

## Review focus

1. A switched/background session must not steal drafts, approvals, Git data or scroll position.
2. An old approval button must never approve a new request; bind session/run/request IDs from the rendered button.
3. Markdown must not execute HTML/javascript, load remote images or expose privileged renderer APIs.
4. Streaming updates must preserve selection, scroll position, IME input and per-session send independence.
5. At Windows 1024x768 and 125/150% scale, composer/actions remain reachable without horizontal document overflow.

### Task 1 — Safe conversation rendering and grouped views

Files: new renderer/local-markdown.js and local-view.js; existing local.js, index.html, components.js, styles.css; package/lock and security asset whitelist.
- [x] Add failing tests for grouped project-scoped recent sessions, safe Markdown/code blocks and completion copy without fake test results.
- [x] Pin markdown-it; expose render(text,messageId), pure sidebar/page/shell view functions, title/progress/send-reason helpers. Default details hidden. Test scripts/assets against current CSP.
- [x] Implement compact sidebar, selected chat, honest empty/loading/error/recovery states, explicit provider creation and optional files/log/info panel using existing tokens.
- [x] Run targeted view tests, inspect rendered DOM and Markdown escaping.

### Task 2 — Session-aware interaction and existing IPC

Files: renderer/local.js, app.js, main.cjs, security.cjs; local-ui.test.cjs and new local workspace tests.
- [x] Write failing tests for delayed project/Git responses, background snapshots, per-session drafts/consent, rapid provider creation, stale approval buttons, Enter/IME and code copy.
- [x] Implement generation-safe selection/Git refresh, persisted view IDs, per-session draft/pending maps, scoped notifications and bound actions; keep Runtime authoritative.
- [x] Preserve chat scroll per session and near-bottom following; keep input focus/IME during stream updates. Add clipboard write IPC with fixed schema and no read capability.
- [x] Run focused tests including real LocalRuntime concurrency/approval regression; no provider query.

### Task 3 — Native Windows verification and review

Files: tests for Chromium local workspace and native Windows UI; documentation and user-facing report/screenshots.
- [x] Capture existing native UI before editing using a consistent copy of the synthetic profile; do not touch real user data.
- [x] Verify search/group/new-session/project/worktree/diff, selected messages, background streaming fixtures, approval/stop, restart restoration, clipboard, keyboard, resize/DPI. Label fixture data; use no model calls.
- [x] Run full Desktop regression and native lifecycle; build win-unpacked and run the same native UI against that executable. Installation overwrite is not required for this request; retain the current installed build and report the tested new packaged executable.
- [x] Obtain one focused independent review for Markdown boundary, stale approvals and session isolation; fix material findings and verify final diff/baseline/data integrity.
- [x] Deliver before/after screenshots, execution path, exact test results and remaining P0 EPERM limitation. No untested actual provider claims.


## Final evidence (2026-10-18)

- Desktop `npm test`: 145/145 pass; added fresh-profile regression after native testing found a null Git-context crash.
- Python desktop state/engine/bundle/file-diagnostics regression: 29 run, 28 pass, one POSIX-only skip.
- Source Electron and new win-unpacked executable: native workspace integration passes all six check groups; real IPC/SQLite/Git/clipboard, explicit TEST workers, zero model calls. Independent stop, stale approval, restart, and 100/125/150% zoom verified.
- Source and packaged lifecycle regressions: both close-refusal and engine-retry shutdown checks pass.
- Independent review completed; null-context finding fixed and reviewed, no remaining material P1/P2 finding.
- Baseline audit: 907 existing files, ten implementation/test/dependency files and this plan changed, 896 unchanged. Original 11 diagnostic files, actual user profile, preserved Harness and 43 engine sources match preservation evidence. No WSL access, Commit or Push.
- Before/after screenshots use the same cloned historical synthetic profile; production user data is unchanged. Current installed app/shortcuts retained; new executable is in desktop/release/win-unpacked.
- Known prior Codex generated-file EPERM remains. Provider transports remain text-only; no new live provider E2E was authorized or performed in this UI task.
