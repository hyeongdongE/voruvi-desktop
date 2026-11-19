# Conversation setup simplification

**Goal:** Keep the AI selected by the conversation entry point and combine execution and transmission consent into one explicit control.

**Design:** Retain the existing direct-session and workflow execution paths. The sidebar AI `+` remains the source of a direct session's Provider. Workflow conversations derive their Provider from their saved conversation; a new generic conversation keeps the last selected AI. Show that AI as text rather than asking again. Do not change persisted grants or backend permission enforcement.

For direct sessions, one checkbox covers the visible selected execution permission and transmission to the named AI. Non-manual permission confirmation and transmission consent must both be derived from that action. Changing the execution permission invalidates the consent; cancellation and each new request retain the existing reset behavior. FULL_ACCESS remains request-only and its warning stays visible. Workflow setup likewise uses one checkbox with both effects described, and keeps its existing check-selection requirement.

**Constraints:** Existing profiles, sessions, grants, permission levels, approvals and free access remain intact. No real Provider test calls. Do not reload the user's active window or lose its draft. No installation replacement.

## Steps

- [x] Add failing browser tests for sidebar-selected AI, one consent, permission-change invalidation and request-only FULL_ACCESS.
- [x] Add failing workflow tests for fixed conversation AI and combined setup consent, including rejected stale/partial consent.
- [x] Implement the smallest renderer changes in local-workflow.js, local-composition.js, local.js, local-view.js and local-task.js; add English copy.
- [x] Adapt existing tests that explicitly described the superseded two-checkbox UI; retain their safety and data-preservation assertions.
- [x] Run targeted tests, proportional desktop regression and isolated real Electron checks with synthetic inputs and blocked Provider transport.
- [x] Request independent security review of consent/provider binding, resolve findings, inspect final diff and record evidence.

## Review focus

- Switching sessions or projects must not transfer consent to another scope.
- An existing workflow must use its own Provider even when the project's current grant belongs to another AI; it must require the correct new grant.
- Changing permission after checking consent must block Send until a fresh explicit confirmation.
- FULL_ACCESS must not persist into subsequent requests or become the project default.
- Historical consentSend/consentChange flags alone must not authorize the unified UI.

## Verification

Completed on 2026-11-18. Evidence directory: `C:/Dev/.artifacts/voruvi-conversation-setup-20261118/`.

- Baseline before implementation: 27/27 in beginner-consent-state, beginner-ux, seamless-renderer.
- New browser regression initially failed 0/5 as expected; then passed 5/5. Covers both sidebar AI choices, unified consent, permission escalation invalidation, FULL_ACCESS text edits/post-send reset, persisted blank-conversation AI, and workflow conversation/grant mismatch.
- Final targeted regression: 113 PASS, 0 FAIL, 0 SKIP (`targeted-final.log`).
- Desktop regression: 994 PASS, 0 FAIL, 0 SKIP (`desktop-full.log`). Command: `node --test --test-concurrency=2 desktop/tests/*.test.cjs`, with the existing bundled PLAYWRIGHT_MODULE and ICON_SHARP_MODULE configured. The final copy-only adjustment was also checked with 15 PASS, 0 FAIL, 0 SKIP in conversation-setup-browser, language and language-browser (`copy-final.log`). Repeated tests are not added to the 994 count.
- Native command: `node desktop/tests/native_free_first_use.cjs`, with FIRST_USE_CAPTURE_DIR set to `native-final`. Real Electron, IPC, Python backend and SQLite; synthetic Provider status/records, native folder dialog result substitution. PASS for 12 language/theme/size/zoom entry cases, bilingual combined consent and compact layouts, real synthetic-project grant save, reload/restart and record preservation. Provider attempts and calls: 0. Screenshots inspected, including the compact English view.
- `git diff --check` and syntax checks for changed renderer scripts: PASS.

Independent review found and resolved: direct FULL_ACCESS confirmation surviving draft changes; blank-conversation Provider not surviving reload; MANUAL label overstating approval frequency. Re-review found no remaining scope/Provider enforcement defects and one stale recovery label, subsequently fixed with a RED-to-GREEN unit test.

Test-harness corrections: the workspace browser fixture now preserves local UI storage on reload rather than resetting it, so Provider persistence is actually exercised. The IME test captures editor identity on compositionstart rather than before the native event (which could race a valid idle redraw); all active-composition identity and text assertions remain. The native grant test waits for actual save completion before inspecting SQLite-backed state.

No backend permission or grant format changed. Existing profiles, installation and scheduled operations were not modified by tests. The user window was read-only inspected with an empty draft and no running task; attempted native refresh was blocked by Windows cursor-access denial, so live-window application is NOT_APPLIED and requires user refresh/relaunch. No real Provider evaluation, build, packaging, install, commit or push was performed. Bootstrap/status remain unavailable because the existing operational workspace has no active Company session and no goals table; no operational state was initialized or repaired.
