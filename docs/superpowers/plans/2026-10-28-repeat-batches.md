# Repeat maintenance batches implementation plan

> Execute inline with superpowers:executing-plans. No commits/pushes; retain evidence outside the source tree. The user approved implementation of the preceding Plus proposal, not new project grants or live Provider use.

**Goal:** Explicitly start 2–5 saved, verified methods from distinct projects, execute sequentially through the existing Runtime, and show current verification and exceptions in a folded conversation control.

**Architecture:** A small batch coordinator wraps existing prepare/confirm/composition/start and independent verification. Optional `batches` records live in the existing optimistic-revision SQLite state. A plan links to its batch item before its first dispatch; the final dispatch boundary also checks the batch total. Recovery never replays an uncertain execution.

**Spec:** `C:/Dev/AI-Supervisor/docs/commercial/PLUS_REPEAT_OPERATIONS_PLAN_20261028.txt`.

**Constraints:** Keep all Free functions; no paid entitlement, scheduler, model router, remote writes, new Provider calls, credentials, grants, primary install or website changes. Reuse the already detached source worktree. Integrate only baseline-guarded task files. First version uses existing saved-method Agent execution; command-only zero-model preflight remains deferred until it can reuse a proven existing pathway without inventing completion evidence.

**Review focus:** duplicate start/restart during launch; direct-session and overlapping-root conflicts; stale method/changed grants while queued; total attempts including repairs and failed starts; stale or missing Evidence cannot yield green aggregate status.

## Task 1: durable coordinator and dispatch boundary
- [x] Write `desktop/tests/batch-runtime.test.cjs` using existing repeat fixtures. Observe failures for missing coordinator API.
- [x] Add `desktop/local-batches.cjs`: `prepare({items})`, `start({quoteId,maxProviderRequests,confirmed})`, `stop({batchId})`, `resume({batchId})`, `view()`, restore and final synchronous dispatch checks. Preparation is read-only and quotes expire; start is serialized and idempotent for the same quote. Require 2–5 distinct non-overlapping project roots, unchanged verified saved methods, existing grants and host commands. Preserve an exact starting fingerprint for each pending item; changed files require new preparation.
- [x] Attach `{batchId,itemId}` to plans atomically before approval/dispatch. Persist starting reservation first. Resume starts only never-started pending items after explicit user action; interrupted/ambiguous plans remain exceptions. Stop never launches the next item.
- [x] Add strict bounded optional batch record validation in `desktop_engine/service.py`; add round-trip/malformed-record tests in `tests/test_desktop_local_state.py`.
- [x] Run focused batch, repeat and execution-limit suites.

## Task 2: narrow IPC and progressive disclosure
- [x] Add failing IPC/UI tests; extend strict `security.cjs` action schemas and main handlers for prepare/start/stop/resume only.
- [x] Add `renderer/local-batches.js`, existing index/wire hooks and minimal CSS. Keep the composer primary. A folded '여러 업무 맡기기' selects saved methods; preparation displays projects, exact methods and adjustable total attempts, with a separate explicit start button. No fake permission or task-completion events.
- [x] Show live counts and actual reasons, honest synthetic labels, budget (not money), and links to existing per-plan conversation/approval/Evidence. Never display technical IDs by default.
- [x] Test keyboard/selection, unavailable grants, stale UI and duplicate start. Existing drafts remain untouched.

## Task 3: recovery and regression
- [x] Add targeted tests for duplicate start, queued-source changes, cap, cancellation, denied approval, stale results and restored pending records; no re-dispatch of uncertain executions.
- [x] Obtain independent high-risk review of persistence, dispatch and authority boundaries. Resolve important findings with regression tests.
- [x] Run Desktop full suite and related Python. Record Windows-only/Unix-only environment limitations separately; do not weaken assertions.

## Task 4: separate candidate and guarded integration
- [x] Create distinct beta.35 candidate using existing build tooling; stage changed backend into a separate engine copy. Never modify earlier packaged releases or run NSIS.
- [x] Seed only synthetic profiles through actual EngineClient/SQLite and explicit fake Workers. Verify normal execution, failure/cap and restart; screenshot actual packaged Electron at 3 sizes × 2 themes × 3 Electron zoom levels, plus keyboard/disclosure checks. Visually review original captures and contact sheets.
- [x] Compare source/package files, preserve baseline HEAD/index/all unrelated files, back up touched main files, then integrate the verified minimal changes.
- [x] Update roadmap and report implemented behavior vs NOT_RUN real value, live Provider, OS DPI, install and payment gates. Preserve the working evidence and uncommitted changes.

Completion evidence: batch-next/DESKTOP_COMPLETE.txt, PYTHON.json, PYTHON_LINUX.txt, NATIVE.json, ACCESS.json, PACKAGE_PARITY.json and guarded INTEGRATION.json. No live Provider/value/payment/installer claim. Ruling: source-only engine junction retarget was denied by automatic review; retained it and verified the explicitly staged separate package instead. Generated main backend is updated only with its own pre-integration hash guard and backup.
