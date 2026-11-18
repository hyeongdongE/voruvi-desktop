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

## Rapid editing validation of the corrected version

2026-11-18, starting at `e2befa9`. No production app code changed in this pass.
The same shared exercise now runs against both a new conversation and the editor
of an existing completed conversation, in the browser and the actual Electron
app with an isolated synthetic profile. It checks these 13 checkpoints:

1. Rapid continuous Korean sentence composition.
2. Twenty consecutive composition/Backspace cycles.
3. Repeated held Backspace keydown.
4. Korean insertion in the middle of a sentence.
5. Replacing a selected Korean phrase with another phrase.
6. Forward Delete at the middle caret.
7. Backspace of a selection, preserving adjacent characters.
8. Reducing an unfinished syllable and cancelling it without losing committed text.
9. Mixed English, numbers, Korean, spaces and a Shift+Enter newline.
10. Background refresh preserving a nonterminal caret.
11. Resuming Korean composition at that retained caret.
12. Selecting and erasing the entire draft.
13. Typing `프로젝트` afresh after erasing.

Every checkpoint asserts the complete expected text, focus and expected caret.
Background snapshots are also injected while composition is active. Tests assert
the composing node stays attached and existing plan/message/project/grant data
does not change. No Send action is used during editing and no real Provider is
available to the synthetic native transport.

An initial helper measured a DOM handle acquired before an idle redraw; a later
measurement could observe an already detached old handle. This produced false
identity/focus/selection failures. Measurement now captures the actual node at
compositionstart and resolves focus/caret/selection directly in one synchronous
page evaluation. Text, position, history and dispatch assertions were retained.
This was a test observation correction, not an application behavior fix.

Fresh results:

- Browser regression: **61 PASS / 0 FAIL / 0 SKIP**.
- The two new edit scenarios repeated three times: **2/2 PASS on each run**.
  These are reruns, not six additional distinct tests.
- Actual Electron: **13/13 checkpoints in each of new and follow-up editors**,
  with complete screenshots visually checked. Existing schedule/check/restart
  regression also passes; real Provider calls **0**, page errors **0**.
- Existing installed app, running QA windows and user profiles were not touched;
  no build or installation was performed. The current correction needs no
  additional app restart for these test-only changes.

Evidence files outside tracked source:
`C:/Dev/.artifacts/voruvi-ime-editing-20261118-regression.log`,
`C:/Dev/.artifacts/voruvi-ime-editing-20261118-repeat.log`, and
`C:/Dev/.artifacts/voruvi-ime-editing-20261118/native/native-results.json`.
Native captures: `korean-editing-new.png` and `korean-editing-follow-up.png` in
that native directory. This validates Chromium IME automation and event ordering;
it does not certify every Windows physical keyboard/IME configuration.

## Actual Windows Korean IME verification

2026-11-18, product source `f3d1841`, on the current Windows PC. This run used
OS key events through Computer Use into the real Windows Korean IME. It did not
use CDP composition/insertText, synthetic CompositionEvents, clipboard paste or
DOM value assignment to produce the test text. The separate QA renderer had
read-only DOM/event observation, with real Provider workers and schedule timers
disabled and only previously generated synthetic conversation data.

The tool rejected the named Hangul key; launching TabTip was policy-blocked.
The user assisted once by selecting Korean mode in the QA editor. Subsequent
letter keys generated trusted `Process`, `compositionstart`, `compositionupdate`
and `insertCompositionText` events. Initial Latin output was not evidence that
the OS-key tool bypassed IME: after this mode switch the same key method used
the native IME correctly.

Both new conversation and follow-up editors passed:

- Continuous `프로젝트 확인 중`, including the native `플` → `프로` syllable split.
- Backspace during composition (e.g. `인` → `이` → `ㅇ` → removed) and re-entry.
- Selecting middle `확인` and composing `수정`, preserving both surrounding parts.
  The final text was `프로젝트 수정 중`, with the caret at offset 7.
- Home/Right/Delete removed only middle `로`; composing it again restored
  `프로젝트 수정 중`, with the caret at offset 2, rather than at the end.
- Whole-draft deletion and subsequent Korean re-entry; final follow-up text was
  `프로젝트`, caret 4. No Send action was invoked.

The actual trace contained 99 trusted composition updates across setup and both
contexts, with zero editor-node changes within an active composition interval.
The follow-up sample's first `프로젝트` took 1,021.1ms, measured from the native
compositionstart in the empty editor to the input event with the complete word.
This is a single observed sample, not a general typing-performance benchmark.
Ordered input values and the exact final caret offsets were rechecked directly
from saved event traces. Existing fixture history/grants remained unchanged;
Provider dispatch attempts and real Provider calls were both zero.

Result: **PASS on this Windows IME configuration; no additional app defect
reproduced, so no production code change was needed.** The temporary QA window
and observer were closed after recording; the user's original QA window/profile
was left intact. No build, installation, security-setting change or new grant.

Local evidence: `C:/Dev/.artifacts/voruvi-windows-ime-20261118/`, including
`current-status.json`, `new-completed.json`, `new-mid-replace.json`,
`follow-up-continuous.json`, `follow-up-mid-replace.json`,
`follow-up-completed.json`, `follow-up-cleared.json` and `final-events.json`.
These traces and profiles remain outside tracked source; only this summary is
committed. Earlier automated test counts are not reported as newly run here.
