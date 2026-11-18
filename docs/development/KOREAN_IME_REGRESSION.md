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
