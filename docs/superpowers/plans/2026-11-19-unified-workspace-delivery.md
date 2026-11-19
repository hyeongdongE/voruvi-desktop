# Unified workspace incremental delivery

> Execution: inline with Superpowers; independent review of security/lifecycle changes before activation.

**Goal:** Deliver the approved unified workspace direction in dependency order while preserving the existing product and minimal setup.
**Spec:** `docs/superpowers/specs/2026-11-19-voruvi-unified-workspace.md` (user approved sequential implementation on 2026-11-19).
**Architecture:** Extend existing renderer, LocalRuntime, engine store and exact-run approval boundaries. Do not replace user state or create competing state owners. A persistent runtime requires a separately authenticated local host owning the engine and workers, not a hidden UI window.
**Constraints:** Personal features remain free; preserve all pre-existing changes, profiles, permissions and installation. No real Provider requests, OS service installation, public listener, payment, commit or push.

## Functional gates

- [x] A. First useful result: one meaningful permission decision, optional checks without JSON in the default view, explicit acknowledgement of unchecked output, and an unchanged pending request may start immediately after the user confirms its scope. New settings, navigation or draft changes must never cause an implicit dispatch.
  - Write RED tests for startup with no configured command; candidate commands are not silently selected or executed.
  - Write RED tests for explicit confirm-and-start, double confirmation, changed draft/provider/project and setup cancellation.
  - Reuse backend grant persistence and workflow.start; do not bypass host checks or reuse an old PASS.
  - Verify browser and isolated native Electron with forbidden Provider transport; retain unverified result states.
- [ ] B. Independent execution: investigate and implement a complete local host/bridge boundary with one authoritative LocalRuntime+EngineClient, authenticated bounded local IPC, reconnect, duplicate dispatch prevention and explicit stop. Existing process recovery remains conservative. Activate only after real isolated process/Electron tests and independent review; never claim a detached-process scaffold is product integration.
- [ ] C. Work surface: extend file/diff/preview/editor/terminal capabilities incrementally after the corresponding execution and content-isolation gates pass. Reuse existing Git review and PR follow-up, preserve the ordinary conversation view.
- [ ] D. Agent/usage breadth: capability-checked existing adapters; no generic CLI advertised as structured approval/resume support. Unknown costs remain unknown.
- [ ] E. Mobile/remote: local read-only preparation first. Actual pairing or external activation requires an explicitly selected target and tested transport; no target has been supplied. Preserve the existing local projection boundary.
- [ ] F. Customization/platforms: declarative layout first; executable extensions and other OS support require separate permission/isolation and actual-platform tests.

## Evidence and rulings

- Existing linked worktree and branch confirmed; pre-existing changes preserved in `C:/Dev/.artifacts/voruvi-unified-workspace-20261119/preexisting-worktree.patch` with selected source copies. No new worktree or stash.
- Fresh A baseline: 27 PASS, 0 FAIL, 0 SKIP in beginner-consent-state, beginner-ux and seamless-renderer. Previous 994-pass suite is historical, not a fresh result here.
- Canonical bootstrap/status blocked by existing no-active-session and missing-goals-table errors. Do not initialize the operational store.
- Runtime exploration: UI hiding cannot provide process independence; workers stop on host IPC disconnect, and Python follows its parent PID. Moving the host must preserve engine ownership, worker approvals, persisted revisions and sender validation.
- Interleaved user request completed: revised Q06 Voruvi content in the named interview reply. All text outside Q06 preserved; independent backup and SHA-256 verification recorded under `C:/Dev/.artifacts/voruvi-interview-draft-20261119`. No email sent.

Record each completed gate and actual command before advancing. Uncompleted gates remain unchecked.

## 2026-11-19 continuation checkpoint

Gate A completed before this continuation. Latest first-slice evidence: 46 PASS/0 FAIL/0 SKIP (`first-slice-final.log`), actual Electron/SQLite synthetic workflow PASS (`first-native-final/results.json`), independent review no remaining actionable findings. The overlapping focused suites are not summed. No actual Provider calls.

Gate B implementation is present behind `--independent-execution`, default OFF while review/package gates run. A separate per-profile host owns LocalRuntime, its Python engine, worker IPC and local state writes. The UI retains native dialogs/clipboard/exports and unrelated engine features. UI-side local.state access is denied in this mode. No generic shell/engine RPC or remote listener was added.

The host uses a newly created private sibling service folder (existing profile permissions untouched), bounded named-pipe transport, profile/build-bound mutual authentication, request identity deduplication, no automatic mutation replay, and conservative host/engine failure recovery. Old descriptors are archived only after the owning PID is confirmed dead while the kernel launch mutex is held. A live/unreachable or live different-version host is preserved. PID reuse deliberately fails closed rather than killing any process.

Review corrections: generation-bound old socket callbacks; initial snapshot/change ordering; complete local execution source + actual backend compatibility hash; inactive client cleanup; read-only status polling; visible failed endpoint if child shutdown cannot be confirmed; unauthenticated 8 KB frame cap. Default Windows named-pipe ACL may still permit local denial of service; secret authentication and private endpoint ACL prevent control access. Wrong-owner ACL mutation was not attempted; owner checks remain fail-closed.

Fresh evidence (not a customer/AI benchmark):
- `node --test desktop/tests/execution-service.test.cjs desktop/tests/execution-process.test.cjs desktop/tests/execution-connection.test.cjs desktop/tests/execution-dispatch.test.cjs desktop/tests/execution-main-boundary.test.cjs`: 23 PASS/0 FAIL/0 SKIP in `execution-review-final.log`; later added version cases are separately 4 PASS in `execution-version-recovery.log` (overlapping, not summed).
- Actual Electron UI process kill and reconnect, same host/run, explicit quit, original-file preservation: PASS in `native-independent-final/results.json`, real Provider calls 0. Later UI assertion now explicitly selects and restores the tested conversation; rerun required before final claim.
- Actual detached host and current staged Python/SQLite: UI process loss, host crash and Python-child crash stop owned synthetic workers; restart leaves interrupted/recoverable sessions without replay (`process-engine-failure.log`).
- Isolated unpacked package generated under `C:/Dev/.artifacts/voruvi-unified-workspace-20261119/runtime-package`; packaged ASAR bootstrap/reconnect test pending. No NSIS installation, existing installation replacement, commit or push.

Ruling: execute ordinary implementation without further user confirmation; retain the explicit rollout gate until actual Windows package and independent review pass. C-F remain uncompleted and are not represented by Gate B scaffolding.

## Verified continuation outcome

- Full desktop regression: `node --test --test-concurrency=2 desktop/tests/*.test.cjs` -> **1032 PASS, 0 FAIL, 0 SKIP**, `desktop-full.log` (761106 ms). This run preceded the final focused file-review/translation refinements; those were checked separately below. Counts overlap and must not be summed.
- Following scope fix: `node --test --test-concurrency=2 desktop/tests/file-review.test.cjs desktop/tests/file-review-browser.test.cjs desktop/tests/local-runtime.test.cjs desktop/tests/local-workspace.test.cjs desktop/tests/local-workspace-browser.test.cjs desktop/tests/language.test.cjs desktop/tests/first-result-flow.test.cjs` -> **85 PASS, 0 FAIL, 0 SKIP**, `workspace-final-regression.log`.
- Final translation/copy pass: language, file-review-browser, local-workspace -> **24 PASS, 0 FAIL, 0 SKIP**, `file-language-green.log`.
- Windows native Git review: **PASS**, 8 actual Electron combinations (en/ko, light/dark, 1440x900@100%, 1024x768@125%), `native-file-review-release-candidate/results.json`. Real Git and source preservation; no Provider calls. Actual screenshots inspected: initial screenshots exposed tab overflow/overlapping conversation and mixed English/Korean labels; the final capture shows the corrections. Document and panel horizontal overflow are both asserted. This is not a full accessibility audit.
- Actual unpacked Windows ASAR host bootstrap, UI hard exit, same-host reconnect and confirmed quit: **PASS** in `packaged-execution/results.json`. That test is idle-only; it is not an installed active-worker upgrade test.
- The final candidate is `C:/Dev/.artifacts/voruvi-unified-workspace-20261119/final-workspace-package/win-unpacked/Voruvi.exe`; archive bytes for the execution boundary and file-review files were compared with current source and matched. No installer was run and no existing installation/profile was replaced.

Gate C first slice is complete: optional file review selects one changed path with Git literal pathspecs, labels new/deleted/modified files plainly, reports untracked/truncated comparison limits, and keeps raw text escaped. Selecting a file switches to focused details; summary remains one click away. Narrow screens show the detail surface instead of covering a still-active conversation. No file editor, arbitrary file reader, shell or new permission was added.

Independent review found a pre-existing lexical Git cwd check insufficient against a stable junction replacement. RED reproduction succeeded; the root is now canonicalized before any Git/worktree listing, then the selected cwd is authorized and canonicalized before status/diff. The new Windows junction test asserts zero Git calls. Final independent review: 5 PASS, no remaining blocker in this bounded slice. Same-user directory replacement during process launch remains a path-based process limitation; no stronger isolation is claimed.

Independent execution remains **IMPLEMENTED / ISOLATED_VERIFIED / DEFAULT_OFF**. Source process tests cover synthetic completion, UI loss, host crash and Python-child failure; real AI quality is NOT_RUN. Default activation is blocked on packaged active-worker and idle/active upgrade preservation. An installer or upgrade test must not touch the existing installation; no isolated Windows installation target was supplied. Pipe-DACL inspection and privileged wrong-owner reassignment tests remain NOT_RUN. Existing Windows permission lists were not rewritten.

Ruling: the bounded read-only Git surface can be delivered through the existing embedded runtime independently of the new host rollout. The C editor/terminal/browser extensions, D provider breadth, E remote activation, and F platform/extension rollout remain incomplete. Do not represent this checkpoint as the entire roadmap being complete. No Provider/model request, payment, commit, push, public deployment or OS service installation occurred.

## Lifetime ownership final review

A final competing-writer race was reproduced and corrected: an explicit UI could spawn a host, crash before endpoint publication, and a normal relaunch could otherwise choose embedded mode. Both the embedded UI and detached host now acquire the same kernel-owned **lifetime ownership lease before constructing any LocalRuntime/engine owner**. The host acquires the lease itself, so losing the spawning UI cannot bypass it. The launcher-only mutex remains separate. Embedded mode retains its lease through confirmed runtime and UI-engine shutdown; detached mode retains it through worker/engine shutdown and endpoint close. A busy lease without a descriptor waits then fails closed.

Normal relaunches attach-only to an existing live host; they never silently create a second writer. Absence/confirmed death permits embedded mode only with the lifetime lease held. Incompatible live hosts remain refused. An unused/unconnected UI never launches a host to shut it down. Retry of an uncertain stop reconnects the same instance only.

Constructor/listen cleanup failures were reproduced RED and fixed. Operations after acquiring the lease are inside cleanup guards; partial owned endpoints are removed. An unconfirmed startup stop retains an authenticated FAILED_NEEDS_ATTENTION endpoint and ownership until an explicit retry confirms termination. Concurrent close is single-flight (actual Windows unlink-race RED -> GREEN). Snapshot ownership metadata is diagnostic only and is never stored as execution authority.

Latest current execution suite: **31 PASS / 0 FAIL / 0 SKIP**, `execution-lifetime-final.log`, covering service, connection, host startup failure, real detached process/engine crashes, dispatch allowlist and UI store boundary. Independent final bounded review reran 27 overlapping cases and found no remaining source-level ownership/cleanup blocker. Real delayed-child-spawn race leaves the new profile empty when the embedded owner wins (`lease-spawn-race.log`).

Latest native source execution: **PASS**, `native-lifetime-final/results.json`; a synthetic running task survives UI hard exit and a **normal relaunch without the independent flag** reattaches to the same host. Actual snapshot owner mode/PID are asserted, so an empty embedded view cannot masquerade as reconnection. Latest normal embedded UI: **PASS**, `native-embedded-final/results.json`, including the 8 language/theme/viewport combinations and file selection. Source default still does not create an independent host.

The final Windows candidate was rebuilt after these corrections. Packaged idle bootstrap/normal reattach/confirmed stop is checked separately; installed active-worker upgrade, pipe security descriptor inspection and privileged wrong-owner reassignment remain NOT_RUN. This is a verified incremental checkpoint, not completion of the C-F product roadmap.

Final candidate confirmation: `packaged-lifetime-final/results.json` PASS asserts INDEPENDENT mode + same PID after normal relaunch without the feature flag, then confirmed shutdown. Source/archive byte equality rechecked after final rebuild. `first-lifetime-final/results.json` PASS revalidates actual Electron/SQLite one-consent/one-Send workflow through the normal embedded lifetime lease, synthetic worker only. Existing input bytes are preserved and unchecked results remain INCONCLUSIVE. All native tests used disposable profiles, not the user's installation or live data. `verification-summary.json` consolidates current evidence without summing overlapping suites.

## User-approved next continuation: update safety, editor, terminal

Order: update protection first; only verified boundaries feed the editor/terminal. Preserve all pre-existing dirty changes, installation/profile/permissions and free use. No actual Provider requests, payments, commits or pushes. Evidence for this continuation is under `C:/Dev/.artifacts/voruvi-update-workspace-20261119`.

1. **U1 restricted update handover:** existing authenticated per-profile transport gains a purpose-restricted maintenance connection; only inspect and stop-if-idle. Version-incompatible normal control stays refused. Host quiescence rejects running/recoverable/approval work, active verifier/composition/controllers, scheduled/watch work or in-flight mutation; no new mutation may enter after the idle decision. Stop needs exact instance and current revision. Unsupported older hosts fail closed, never killed. Write RED safety/race tests before code; maintain old user permissions/data and unknown-outcome no replay.
2. **U2 actual packaged update proof:** disposable side-by-side old/new Windows packages, genuine ASAR host/engine, synthetic worker only. Inspect/attempt new version during running task -> deferred, same old host/task/bytes; synthetic completion -> restricted idle handover -> new host restores same records/grants with no replay. Separately load the actual ASAR provider worker without starting a Provider. No NSIS install or user installation replacement. Gate outcomes distinguish portable update protection from installed upgrade testing.
3. **W1 editor:** extend current scoped file review. Plain UTF-8 editing, bounded size, no executable HTML, no auto-save or automatic AI transmission. Explicit save, original-content hash/identity and scope check, refuse conflicts/active AI mutation/symlink/hardlink, preserve ACL and a recovery copy. Never silently overwrite newer source or silently discard an unsaved buffer. Reuse existing project/worktree and freshness boundaries.
4. **W2 task terminal:** first integrate the already-authorized project check commands and actual output/stop/status. Reuse verifier/command permission contracts and budget-free deterministic checks. This is a bounded project-check terminal; a full unrestricted OS shell/PTY is not implied by the current project grant and is not silently enabled. Actual stdout/exit/timeout/cancel are required; no static log masquerading as an interactive terminal.
5. **Gate/regression/review:** each slice RED->GREEN plus relevant regression; real Electron English/Korean and small/large layouts; independent security/data-integrity review before activating new behavior. Build separate candidate, preserve installation. Record every NOT_RUN/limitation and do not add overlapping test counts.

Pre-flight: U1 extends the existing host/transport, not a second authority system. W1 file writes must invalidate existing check freshness. W2 uses the same existing verification run, not a second command executor. Installed NSIS upgrade remains a separate unverified surface; portable protection alone must not be reported as an installation test.


## 2026-11-19 update protection and work-surface checkpoint

Implementation is an incremental verified slice, not completion of the C–F roadmap. Existing desktop installation, user projects/profiles, saved grants, free policy and all pre-existing Git changes remain in place. No commit/push, installation, cloud resource, payment, or actual model request was performed.

| Slice | Current evidence and scope |
| --- | --- |
| U1 maintenance handover | Authenticated purpose-bound maintenance admits only inspect/stop-if-idle; cannot execute work or read private snapshots. Both authenticated old UI clients and all admitted requests defer handover. Runtime work/approval/verifier/schedule/followup/batch/preparation/editor activity also defers. Exact instance/revision, synchronous admission barrier, drain/recheck, owner lease and outcome-unknown no replay remain enforced. |
| U2 portable Windows update | `native-packaged-final/results.json` PASS: actual separate old/new ASAR bundles, actual pinned Python/SQLite, production ASAR provider worker and synthetic stdio subprocess. RUNNING/WAITING_APPROVAL remain intact. Each synthetic background state asserts its own maintenance reason. Old CONTROL protects drafts. One deliberately lost stop response converges by observation; stop delivered once, old owner exits, new host restores grant/messages without replay. New genuine packaged editor IPC also saves with private recovery and refuses an unauthorized check plan. |
| W1 bounded editor | Only a current changed file in the selected approved project/managed workspace, valid plain UTF-8 <=1 MiB. Hash/stat-bound expiring one-save tickets, binary/link/hardlink/escape/alias rejection, no auto-save or model transfer. Active work/checks are excluded by a shared workspace lock. Save blocks shutdown/update until the native child has actually exited. A kill request is not treated as confirmed exit. Saved bytes, BOM, protected/inherited Windows DACL, locked-file refusal, backup, stale-ticket and external-write conflicts are checked. |
| W2 check terminal | Runs the existing approved verifier contract only for completed tasks with exactly zero Codex/Claude additional budgets and no review criterion. Existing current approval, pinned checks, execution/stop worker and evidence stay authoritative. Actual command exit/output/timeout/cancel are shown; stale evidence is labelled. This is not an arbitrary shell or PTY. |
| UX | Actual Electron `native-workspace-final/results.json` PASS: edit/save/explicit comparison after conflict/discard confirmation, actual local command FAIL/PASS/stop with zero new synthetic AI dispatches, English/Korean, light/dark editor, 1440x900 at 100% and 1024x768 at 125%. Screenshots were inspected. A one-workspace conversation now reviews the actual assigned task folder, not a different project root. |

### Packaging defect found and corrected

The original `desktop/resources/engine/backend` copy is stale and does not accept schedule records. It was not overwritten. Initial real-package attempts correctly exposed a storage failure; those attempts are FAIL evidence, not PASS. Both verified portable candidates use a separate fresh copy of the 56 allowlisted current backend files. `tools/verify-engine-bundle.cjs` and the package `beforePack` hook now reject stale source bytes or unexpected inventories. Staged builds require allowlist == manifest paths == actual inventory, no duplicates/links/hardlinks, and matching hashes. The staging script copies the hook and allowlist. Host compatibility identity includes actual Python runtime bytes and the engine manifest, not just app/backend source. Final packaging used the actual electron-builder hook context (`packager.info.appDir`), not a test-only context shape.

Final separate candidate: `C:/Dev/.artifacts/voruvi-update-workspace-20261119/new-final-package/win-unpacked/Voruvi.exe`. Never install or overwrite a running/user installation from this checkpoint.

### Recovery and native save contract

Recovery files live in the app profile's audited private `editor-recovery` directory, outside every project/managed worktree. They do not pollute Git changes or weaken `change_scope` checks. Temp content is not written until the new private destination is audited. Windows `File.Replace(..., false)` supplies the replacement/backup operation. Actual cross-directory Windows tests showed inherited source ACEs can be replaced by the recovery parent's inherited ACEs; the helper therefore restores the captured source access descriptor and verifies exact post-save equality. Metadata errors are never ignored or converted to success.

A pre-replace failure names the actual retained `.tmp`; a post-replace conflict names the actual overwritten-version `.bak`; an uncertain result names both possible paths. No automatic replay or rollback occurs. The UI retains the draft and offers explicit comparison with the current file before another save. If stopping the helper is unconfirmed, work/checks/update/quit stay blocked until its actual close event, with a visible stop-confirmation state.

Known restrictions: safe saving currently requires source and recovery on the same volume. Cross-volume refusal is a synthetic fault test, not an actual second-drive success claim. Recovery copies currently have no automatic retention/deletion UI and remain until explicitly removed by the owner; no old recovery data was deleted. This lifecycle follow-up is MEDIUM and the editor lifecycle is not represented as complete. Backups may contain sensitive source history. General shell/PTY, arbitrary file creation, richer code-editor services, actual installed NSIS upgrade, privileged wrong-owner reassignment and low-level pipe-DACL inspection remain outside this verified slice. Independent-host creation remains opt-in for rollout; normal relaunch still attaches to an existing owner. A portable handover test does not certify an installed upgrade.

### Fresh verification and evidence

Evidence root: `C:/Dev/.artifacts/voruvi-update-workspace-20261119`.

- `regression-final.log`: 279 PASS / 0 FAIL / 0 SKIP, affected runtime/orchestration/verifier/approval/schedule/batch/followup/security/first-result/language/IME regressions.
- `focused-final.log`: earlier grouped 66 PASS / 0 FAIL / 0 SKIP. The reviewer-observed isolated process-test flake did not recur in this group. Its invokes now attach action/host context to any future failure.
- `editor-final-safety.log`: 15 PASS / 0 FAIL / 0 SKIP at that checkpoint, including actual Windows protected ACL/locked file, injected pre-/post-replace failure and native-close timeout boundaries. Subsequent added scope tests are included in the final verification group below.
- `python-bundle.log`: 3 PASS, existing stage/bundle tests.
- `native-workspace-final/results.json`: actual Electron/SQLite/Git and real deterministic commands, synthetic planner/initial worker only, model calls 0.
- `native-packaged-final/results.json`: genuine ASAR/production worker/engine, synthetic stdio only, model calls 0, installed upgrade NOT_RUN. Source was preserved until the explicitly requested synthetic editor save; that save and recovery were then independently asserted.
- Independent read-only review: 63 PASS / 0 FAIL / 0 SKIP, no remaining HIGH blocker. MEDIUM recovery retention and same-volume limitation explicitly retained.

These suites overlap and are not summed into a unique-test total. The final verification log, package/source manifest and metadata are consolidated in `verification-summary.json`.

Checkpoint: required Company bootstrap and Harness status were attempted at session start and still fail with `KeyError: no active company session` and `sqlite3.OperationalError: no such table: goals`. No canonical database was initialized, reset or rewritten to hide that operational-state issue. This human-readable checkpoint does not override machine state or current evidence.

Reusable lessons: validate the packaged engine against current allowlisted bytes; protect old attached UI drafts as well as active workers; a native kill request does not release a file-write lock; Windows inherited ACLs must be measured in the actual cross-directory replacement layout; recovery files must not expand a task's Git/change-scope footprint.

Final verification confirmation: `final-verification.log` **96 PASS / 0 FAIL / 0 SKIP**; this overlaps the 279-test affected-regression group and is not added to it. The final candidate root CJS + renderer text/vector asset bytes match source (`package-source-check.json`), and its 56 backend files match the current allowlist/source. The actual final package handover + editor IPC and the final native work-surface runs both PASS. `git diff --check` passed; HEAD remains `94c8394`, no index/staging/commit/push change.


## User-approved beginner usability verification (2026-11-19)

Scope: audit and improve existing file editing/conflict/check-terminal flows, not new authority or execution types. Use separate synthetic profiles and preserve the currently open manual QA app and its data. No Provider/model calls, no existing installation replacement, no permission changes or paid feature gate.

1. Reproduce unclear UI states with focused tests: saved-but-refresh-failed, own draft vs disk content, running/stopped check vs previous output, disabled run affordance.
2. Add direct shortcuts from task summary; after save, open checks without running them. Clearly label the kept draft and current disk file, support explicit copying, retain conflict/version guards. Show save success separately from refresh failure.
3. Show current check state prominently; fold technical command details and explicitly label older output during running/stopped/stale states. Explain unavailable actions without changing their backend gates.
4. Targeted RED/GREEN tests, proportional renderer/backend regression, actual Electron with real SQLite/Git/native saves/commands and synthetic AI only, en/ko/light/dark/small viewports. Distinguish an expert heuristic/automated walkthrough from actual beginner-user research.

Acceptance: no model calls or automatic checks on navigation; no stale success presented as current; save success survives refresh errors; conflict preserves both displayed values and requires explicit save; file edits/access/grants/free status retained. Existing backend authority, recovery and budget policies are not changed.


### Beginner usability implementation and native walkthrough

The existing renderer now provides direct Files/Checks shortcuts from the task summary. An explicit tab request opens the requested record even if its disclosure was previously collapsed. Ordinary rerenders still preserve the user's disclosure choice. The editor modal keeps background controls inert, names the user's draft and the current disk snapshot separately, offers explicit draft copying before reopening, and preserves discard confirmation and all backend save tickets. A confirmed native save remains confirmed when a later view refresh fails; refresh is retryable without resubmitting the save. Opening checks after saving only navigates, and is bound to the originating project/plan.

The check terminal separates current state from previous output. Command details and historic output are folded. Disabled actions explain the relevant existing gate. Cached PASS results are withheld while current file freshness is checking/unavailable. An observed nonzero command result remains visible during freshness checking, matching the existing final-report policy; STALE results remain stale. Running and stop-request labels cannot inherit an old exit-zero result. A stop request is not described as confirmed OS termination.

Reproductions: `usability-red.log`, `freshness-red.log`, and `observed-failure-red.log` under `C:/Dev/.artifacts/voruvi-workspace-usability-20261119`. The last failure was also observed in the real native flow: a failed command was obscured by a file-freshness loading label. The corrected focused group is `observed-failure-green.log` (13 PASS / 0 FAIL / 0 SKIP, overlapping the regression group).

Actual source Electron walkthrough: `native-complete/results.json` PASS, with real staged current Python/SQLite/Git, native Windows save/private recovery and real local command FAIL/PASS/stop. Initial planner/worker only are synthetic; Provider/model calls 0, additional synthetic dispatches 0. Saved-file navigation does not execute checks. External editing retains both draft and actual disk content until an explicit save. English/Korean, light/dark editor, 1440x900 at 100% and 1024x768 at 125% were exercised. Browser conflict geometry additionally covers 683x512 CSS pixels, both languages, with reachable Close/Save controls and no horizontal modal overflow.

Visual inspection covered saved editor, bilingual small conflict comparison, running checks and bilingual stopped terminal. Apparent clipping in Playwright screenshots at Windows device scale plus Electron zoom was a capture issue: native DOM bounds were within 820 CSS pixels, while Playwright cropped the zoomed bitmap. Using the foreground Electron webContents capture produced the complete 2050-pixel bitmap and confirmed that both Close and Save fit. No production CSS workaround was introduced for that capture artifact. All final screenshots use that native capture.

This is an expert heuristic/automated beginner-flow walkthrough, not observed external novice-user research. No actual Windows IME journey was performed in this turn; existing IME browser regression is synthetic. No new package or installer was built or installed for this renderer-only slice. The earlier manually opened packaged QA app remains running unchanged (UI PID 42144, host PID 49120 at final inspection); its old renderer is not claimed to contain these new edits.

Existing backend authority, free policy, permissions and user/installation data are preserved. HEAD remains 94c8394; no staging, commit or push. Existing same-volume editor limitation and recovery-copy retention follow-up remain as documented above. Required Company/Harness commands still fail on pre-existing missing active-session/goals state; no canonical database repair/reset was performed.

Lessons: distinguish committed file writes from subsequent UI refresh failures; explicit navigation must outrank remembered collapsed disclosure state; freshness checks must suppress unconfirmed success without hiding observed command failure; Windows zoomed screenshot geometry must be checked against native view bounds.

Final scoped regression: `regression-final.log` **83 PASS / 0 FAIL / 0 SKIP**, 101.36 seconds, covering 7 new behavior tests, 3 new browser UX tests, and 73 existing file-review/workspace/approval/language/IME/editor/Windows-DACL/terminal tests. The focused 13-test group overlaps and is not added. Exact source hashes, native result, limitations and reviewed screenshots are consolidated in `verification-summary.json`. Final diff review found no backend-authority change in this UX slice; `git diff --check` passed.

## User-approved full file/check flow follow-up (2026-11-19)

Preserve the running manual QA app, its profile and all prior changes. No Provider calls, permissions/free-policy changes, installation replacement or Git commit/push. Reuse existing file tickets, comparison, save and approved command paths. Audit current success/error/keyboard flows first, reproduce failures with tests, make scoped renderer fixes, then verify actual Windows Electron save/conflict/check/stop/results using separate synthetic data. Inspect English/Korean small layouts. Full beginner-user research and actual Provider quality remain outside this walkthrough.

Candidate acceptance checks: displayed disk comparison must never claim a pre-save snapshot is current after a successful write; comparison failures must be visible without losing the draft; save from the keyboard must obey the same disabled/conflict/saving guards as the button; navigation and passive result refresh must not execute checks or models. Confirm current behavior before implementation and keep failed and successful evidence separate.


### Full-flow follow-up verified checkpoint

Evidence: `C:\Dev\.artifacts\voruvi-workspace-flow-20261119-165708`. Renderer-only production edits: `local-workspace.js`, `app.js`, `i18n-en-workspace.js`. No backend, permission, approval-contract, free-policy, freshness ordering or storage-schema change. `local.js` and `styles.css` remain byte-equal to this turn's before snapshot. All previous dirty changes remain in place.

Reproduced and corrected: an obsolete disk comparison remained labelled current after a confirmed save; a failed comparison read surfaced behind the modal; unchanged save handler calls bypassed the disabled-button affordance. Explicit scoped Ctrl+S now uses the same save guard/ticket path and never sends an AI request or starts checks. Failed comparisons retain draft/ticket, remain blocked until a successful re-read, and display an inline escaped error. A late comparison cannot revive a discarded editor. Successful save removes obsolete comparison text. Check start/stop errors are shown beside the controls, scoped to the exact plan/version; unknown current file status offers the existing passive refresh without running checks.

Native testing found a further actual defect: after a save had committed but its refresh was still pending, Edit again appeared enabled while its handler refused the action, so a fast click did nothing. The failed native attempt is retained in `native-final.log`; `followup-red.log` captures the focused reproduction. Post-save follow-ups are now disabled until that refresh settles, with separate File saved / Refreshing file status copy. This does not change when a native file write is considered committed.

Fresh final results: `regression-confirmed.log` **113 PASS / 0 FAIL / 0 SKIP** (85.65 seconds). `flow-final-verified.log` has 19 overlapping focused cases and is not added to the total. Initial `flow-red.log`, `terminal-red.log`, `followup-red.log` retain genuine pre-fix failures. The first new passive-refresh browser fixture accidentally dropped the existing assessment shape, then let setup's automatic freshness read clear the injected error; its failures are retained. It was corrected to preserve actual record fields and inject ERROR after initial READY, then assert passive refresh reaches PASS with zero check/Provider dispatches. No production gate or expectation was weakened for those fixture fixes.

`native-delivery/results.json` PASS: actual Windows Electron, staged current Python/SQLite/Git, native UTF-8 save and private recovery, actual external-edit conflict, explicit keyboard resolution with external bytes independently found in a recovery backup, cancelled discard, fresh source STALE, actual deterministic command FAIL then PASS, command stop and zero additional AI dispatches. Initial planner/worker only are synthetic. Screens were visually inspected for English/Korean, light/dark editor, 1440x900/100% and 1024x768/125%; browser comparisons also cover 683x512 CSS pixels. Final hashes and limitations are in `verification-summary.json`.

This is automated/expert walkthrough evidence, not external beginner research or actual Provider-quality validation. Actual Windows IME was not exercised this turn. Existing same-volume save requirement and recovery-retention limitation remain unchanged. No installer/package rebuild or installation replacement. Existing manual QA PID 16872 remained running unchanged at inspection; that copied renderer does not receive these source edits automatically. No commits or pushes.

Session bootstrap/status still fail on the pre-existing missing active Company session / Harness goals table. No canonical database was initialized or repaired. Lessons: post-save affordances must follow the same busy state as handlers; remove obsolete comparison snapshots after commit; render recovery errors inside the surface where the user requested recovery; preserve actual record shape in UI fixtures and separate setup-triggered freshness from injected-error recovery.

## Owner-authorized source checkpoint and documentation cleanup (2026-11-19)

The owner requested committing/pushing the latest source and then updating the
README and organizing files. This authorizes the Git checkpoint, not installation,
public deployment, operational-data upload, or real Provider evaluation. The
previous sections' no-commit statements describe those earlier implementation
sessions, not this new authorization.

Fresh checks against source based on `94c8394` plus the reviewed working changes:

- Desktop `npm test`, Playwright/Chromium and explicit Sharp module available:
  **1,107 PASS / 0 FAIL / 0 SKIP / 0 cancelled**, 704.03 seconds.
- Repository root `python -m unittest tests.test_desktop_bundle -v`:
  **3 PASS / 0 FAIL / 0 SKIP**. This is the focused packaging-contract suite,
  not a fresh run of every Python test in the repository.
- Changed JavaScript syntax checks and `git diff --check`: PASS.
- Six updated/index documents: UTF-8 readable, 32 local links resolve. Historical
  transcript content matches Git with declared LF normalization; the actual move
  preserved its working-file SHA-256 exactly.

The root README now describes the current free AI workspace instead of the old
project placeholder. The desktop guide explains current setup, file/conflict/check
flows, opt-in independent execution, runtime staging, provider requirements, and
limits. `docs/README.md` indexes current work separately from experiments and
operational contracts. The old `desktop/integrated-tests.txt` transcript moved to
`docs/evaluation/history/desktop-integrated-tests-legacy.txt`; its missing original
date/command/revision is explicitly documented. No executable/import path moved.
Future copies of that generated desktop transcript are ignored. The snapshot
notice and historical migration guide now point to the current desktop setup.

Evidence: `C:/Dev/.artifacts/voruvi-git-checkpoint-20261119/` contains full test logs,
source/index audits, documentation checks, and final Git verification. Source
secrets/path audit found no runtime/credential files in the proposed commit. Its
one literal-secret candidate is a synthetic maintenance-isolation test payload,
not authentication material. Line-ending normalization is index-only under the
existing `.gitattributes`; working source bytes are preserved.

No new Provider calls, installation changes, user-profile/database modifications,
or gate/permission changes. The earlier missing canonical Company session/Harness
table remains an operational-state limitation; this source checkpoint does not
repair or approve it. Existing separate native-package evidence is not counted as
a fresh package, installation, Windows IME, or real-provider test in this session.
