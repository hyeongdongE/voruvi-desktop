# Korean composition in request editors

2026-11-18, starting from `c9d8c07`.

The primary request and follow-up editors use `data-workflow-input`. Their input
handler renders the whole page, but the application composition guard covered
only a subset of editor datasets. A native composing input therefore detached
its own editing node. Background snapshots could interrupt the same composition.
The global Ctrl+Enter/search shortcuts also lacked a general IME guard.

The existing render deferral now covers editable inputs and textareas. Composition
completion persists the final value through the same input dispatcher before
allowing rendering again. Keyboard shortcuts wait until composition is finished;
native composition key handling is not prevented. No execution permissions,
provider integration, stored data or free-feature policy changed.

Fresh evidence:

- `workflow-ime-browser.test.cjs`: both new-request and follow-up cases reproduced
  node detachment before the fix (2 FAIL), then passed with Chromium's actual
  `Input.imeSetComposition`/`Input.insertText` pipeline. Covers consecutive Korean
  syllables, background snapshots, composing Enter/Ctrl+Enter, cancellation,
  continued editing and draft preservation, without dispatching a Provider.
- Browser regression: 58 PASS / 0 FAIL / 0 SKIP across IME, legacy local chat,
  request UI, renderer forms, schedules, wiki, verification, free first-use,
  language and compact workspace suites. Later cancellation assertions were
  rerun in the same cases (3 PASS including the existing playground IME case);
  reruns are not additional distinct tests.
- `native_schedules.cjs`: actual Electron/IPC/Python/SQLite using an isolated
  profile and synthetic workers. Korean composition produces `한글` in the main
  editor without another dispatch. Existing schedule selection/consent, updated
  CSV, checks, archive/restart/restore and 12 bilingual theme/size/zoom settings
  still pass. No page errors or real Provider calls.

Evidence: `C:/Dev/.artifacts/voruvi-ime-20261118-regression.log`,
`C:/Dev/.artifacts/voruvi-ime-20261118-native.log`, and
`C:/Dev/.artifacts/voruvi-ime-20261118/native/native-results.json`.
The IME tests use Chromium composition automation; they do not claim manual
Windows keyboard-layout testing. No build, installation replacement or profile
migration was performed.

## Follow-up: continuous syllables reported by the user

The initial fix was insufficient for the user's `프로젝트` example. It protected
composition updates but still replaced the editor synchronously on
`compositionend`. Windows may deliver the final native input or begin the next
syllable in that same event batch, after this handler. The original tests
explicitly committed separate syllables and did not assert editor continuity
across the end/start boundary. Their passing result was not proof of physical
Windows keyboard behavior.

Rendering now stays deferred until the next animation frame. A new composition
cancels that pending flush and retains the existing native editor. Final input
still reaches the shared input dispatcher; the latest draft is rendered after
the batch ends. The frame is scheduled even if input processing throws, so the
interface cannot remain permanently in composition mode.

The new continuous-syllable test reproduced the synchronous replacement before
this change (1 FAIL) and passes afterward. It retains one connected editor
through `프` → `프로` → `프로젝` → `프로젝트` and final input events. The same
boundary is asserted in the actual Electron renderer. Regression: **59 PASS,
0 FAIL, 0 SKIP** in the same browser suites; actual Electron synthetic E2E PASS
with zero real Provider calls. These are automated event-order and Chromium IME
checks, not a claim that every Windows IME/physical keyboard was manually tested.

Evidence: `C:/Dev/.artifacts/voruvi-ime-boundary-20261118-regression.log` and
`C:/Dev/.artifacts/voruvi-ime-boundary-20261118/native/native-results.json`.

The user's original QA window and unsent draft were left intact. A separately
titled corrected QA window uses a profile snapshot (read-only SQLite backups,
regular files copied), stored under
`C:/Dev/.artifacts/voruvi-ime-boundary-launch-20261118/`. It does not share a
mutable database with the original process. Actual Provider workers and schedule
timers remain disabled in that QA launch. The installation is unchanged.
