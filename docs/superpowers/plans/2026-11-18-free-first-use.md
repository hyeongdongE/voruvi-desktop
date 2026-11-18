# Free first-use and return journey

**Goal:** Make folder selection, AI connection, the first request and follow-up discoverable without expanding permissions or changing existing free capabilities.

**Scope:** Existing Electron renderer and existing action handlers only. No Provider calls, installation, profile replacement, migration, commit or push. Preserve existing dirty worktree changes. UI examples are drafts, never executions or proof of completion.

**Baseline:** HEAD 04a5c43031ae2b12f01b42e6a68204b60f2d014f; 624 existing changed/untracked paths. Company bootstrap has no active session; harness status has no goals table. Do not create or repair operational state as part of a UI task. Initial workspace/free/conversation regression: 14 PASS.

## Design and acceptance

- Empty workspace: one primary folder picker, three short steps, a clear distinction between the free app and separate AI provider costs.
- Connection: make the existing explicit provider selector visible during preparation; never choose or authenticate a provider automatically. Return to the same request from connection settings without losing text.
- First request: two optional localized examples insert drafts only. Never overwrite an existing request or send it automatically.
- Return use: a follow-up action focuses the existing conversation input; no new sidebar item, automatic send, permission grant or completion claim.
- English/Korean, narrow viewport, light/dark and keyboard focus remain usable.

## Execution

- [x] Add failing browser tests for these journeys.
- [x] Improve empty entry and provider preparation; run targeted tests.
- [x] Add connection return, safe examples and follow-up focus; run targeted tests.
- [x] Run relevant workspace, free policy, conversation, verification and language regressions.
- [x] Exercise real Electron with a separate temporary profile and forbidden Provider transport; inspect screenshots. Installation and real AI completion remain NOT_RUN.
- [x] Review changes against pre-edit copies and record results and limitations.

## Verification and review record

- Initial five new browser cases failed before implementation; short-height input/Send visibility, stale request options and status-language switching were separately reproduced before correction.
- Related Node regression: 133 PASS / 0 FAIL / 0 SKIP. Following the last status-localization correction, the overlapping UI/language/free/conversation subset was freshly run: 37 PASS / 0 FAIL / 0 SKIP. Do not add these overlapping counts.
- Python preferences/local-state regression: 15 PASS.
- Real Windows Electron source runtime: 12 English/Korean × light/dark × resolution/zoom conditions, real project-picker IPC with a synthetic native-dialog selection, existing draft preservation, follow-up focus and SQLite record restoration after restart. Actual layout images inspected, including 1024×768 at 150% zoom. The small layout keeps input and Send visible, hides only a decorative introduction and the already-selected folder row; the folder remains in the header.
- Provider discovery is synthetic and the Worker transport throws if invoked. Worker attempt counters are checked both before closing the first process and after restart, both zero. Completed conversation records are synthetic. No claim of real AI completion or user retention.
- Independent review corrected stale request-only full-access/scope options, the per-process counter check, and example status localization. The browser tests wait for attached controls across legitimate snapshot-driven rerenders; focus checks wait for the app's asynchronous click/render cycle without relaxing the required result.
- Example requests clear request-only full access and set `allowedChanges=[]` for post-run change detection. This does not create an OS read-only sandbox, replace provider permissions or alter stored project grants. Existing nonempty drafts are never replaced by an example.
- Old README fixture notes were labeled historical; current first-use/free/cost guidance was added without changing installer/runtime behavior.

Evidence: `C:/Dev/.artifacts/voruvi-free-first-use-20261118/` contains pre-edit renderer copies, focused diffs, Node/Python logs, native results and screenshots. No commit, push, installation, packaging, main-profile replacement, data migration or new paid feature.

Remaining conditions: actual installer/upgrade verification, real Provider task completion and outside-user activation/return rates remain NOT_RUN/NOT_MEASURED. Existing Company bootstrap (`no active company session`) and Harness status (`no such table: goals`) failures remain separate development-state issues; no operational database was initialized or repaired here.
