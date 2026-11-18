# P1-7 Local Trusted verification and bounded rework

> Execute inline with superpowers:executing-plans and TDD; one independent HIGH-risk final review. No Commit/Push. User's attached P1-7 specification is the approved product description; no redundant design approval.

**Goal:** Verify actual P1-6 work against immutable conditions, preserve fresh evidence, and repair only a failed task within explicit additional-call approval.
**Architecture:** Extend optional records inside existing plan JSON/local state. A Node LocalVerification controller uses existing LocalRuntime sessions, Git/workspace helpers and Provider approval paths. A pure backend validation/assessment module reuses supervisor.artifacts.Finding; Governed Harness execution and Gate are untouched. Tests/builds are explicit argv commands approved with the contract; a bounded IPC child runs commands, with no Provider implementation.
**Stack:** Existing Electron/CommonJS/browser JS, native bundled Python and SQLite. No new dependency or database.

## Settled decisions

- Work in C:/Dev/AI-Supervisor in place: P0/P1-6 are dirty and a clean HEAD worktree would omit them. Snapshot all existing source hashes/diff and user/history/Harness data first. Do not bootstrap Company (canonical DB mutation); record read-only harness status only.
- Additional Provider budget defaults to Codex0/Claude0; optional review never runs without budget. Auto rework defaults enabled/max1 per task, user cap2. Cost UNKNOWN; no invented monetary guarantee. Persist reservations before send; never refund uncertain starts or repeat automatically after restart.
- New plans carry explicit unconfigured/manual criteria until user supplies executable checks. No invented test commands or passing criteria. Old plans and manual P0 sessions retain NOT_RUN behavior.
- Conditions: file existence/content/JSON, actual changes, approved test/build/regression argv, explicit manual requirement, optional independent review. Required conditions must all be current PASS; optional failures remain visible. Unknown/missing/environment failures cannot become PASS.
- Contract version links plan version and exact approved condition/budget hash. Edits only while draft; execution/rework/reviewer cannot modify criteria. Pin user-selected regression/test files before execution, and reject changed pinned checks rather than hiding a failure.
- Fingerprint: HEAD plus actual tracked/deleted and non-ignored untracked file bytes, with bounded reads and no symlink/junction traversal. Unreadable/unsupported inputs block. Test mutation of source yields STALE; file artifact hashes also checked on refresh. No old PASS reused after source edits.
- Evidence references exact plan/task/session/run/attempt/verification/worktree/source IDs. Retain all attempts and findings. Same-workspace checks wait for writers; independent groups can verify separately. Repair marks descendant evidence STALE and rechecks conditions, without silently merging or rerunning unrelated Agents.
- Rework only for concrete required FAIL + findings, recoverable original session, approved matching Provider budget, no same-error repeat, no scope/test mutation/environment uncertainty. Manual stop/crash blocks continuation; explicit user resume required. Old run IDs and verification epochs cannot overwrite newer evidence.
- AI review is a separate P0 session with a bounded immutable contract/evidence/diff context. Structured result must cite current evidence; reviewer writes/invalid output/unsupported claims are inconclusive/stale. Positive review never overrides deterministic FAIL.

## Review focus

1. Forged/stale evidence or omitted mandatory conditions never pass; source changes and protected-test edits invalidate results.
2. Duplicate clicks, late events, write failure, restart or budget exhaustion never cause extra model sends.
3. A command timeout/stop/crash cleans up only its own process tree and leaves UI usable.
4. Sequential repairs invalidate dependent evidence; parallel unaffected Worktrees and user sessions remain unchanged.
5. Reviewer evidence/cost/independence is explicit and cannot override actual failing tests or Governed protections.

## Tasks / RED -> GREEN

- [x] B/D: `tests/test_desktop_verification.py` before `supervisor/local_verification.py`; validate versioned conditions/budgets, explicit commands, required/optional status aggregation, missing/stale evidence and Finding schema. Wire typed backend actions, allowlist and native copies. Targeted Python tests first.
- [x] C: `desktop/tests/local-verification-io.test.cjs` before `local-verification-io.cjs` / `local-verification-worker.cjs`; real Git tracked/untracked byte fingerprints, symlink denial, command exit/timeout/output bounds/abort and pinned tests. No model calls.
- [x] E/F: `desktop/tests/local-verification.test.cjs` before `local-verification.cjs`; attach/configure/seal/check/refresh/stop/resume using P1-6 and P0. Simulated workers prove FAIL->feedback->one repair->fresh PASS, repeats/caps/budget/review denial, stale descendants, parallel isolation, restart and late events. Add narrow hooks in composition/runtime/main/security; run old composition regressions.
- [x] G: `desktop/tests/verification-browser.test.cjs` before `renderer/local-verification.js`; existing plan configuration, separate execution/verification summary, actual counts/findings, details tab, extra-call consent/caps/stop/reverify. Keep existing manual UI and integrate resource allowlist.
- [x] H: source Electron and separately installed NSIS synthetic flow with explicit fake Provider worker + real failing/passing command, fresh hashes and SQLite restart; full Desktop + Python boundary regressions. Reviewer and final diff/preservation audit. Actual Provider calls remain NOT_RUN until a new concrete minimum approval scope is accepted; P1-7 remains PARTIAL until required real verification.

## Evidence ledger

Baseline: projectless work/p17/source-hashes.json, preexisting.diff and data-baseline.json. Actual branch/head checked at start. Original P0 and P1-6 test installations, all historical call ledgers and WSL source are preserved.

Final model-free evidence: Desktop209/Python31 PASS; Windows source and separate NSIS installed FAIL->repair->PASS, restoration and STALE PASS; P16 installed six fake-worker regression and P0 installed lifecycle PASS. Exact source/ASAR/backend hashes and preservation audit PASS. Independent review has no remaining material findings, including the linked manual-session consent guard. Actual P17 Provider calls 0; Phase H real-provider follow-up remains pending fresh Codex max2 approval. Overall PARTIAL.

Approved actual follow-up: user authorized Codex max2. Initial1 sent, then WAITING_APPROVAL before answer file; runner stopped per scope. Final INTERRUPTED/PAUSED, rework0/retry0. Actual deterministic/rework E2E NOT_RUN, overall PARTIAL. Prepare fresh separate max2 scope before any retry; do not reuse remaining repair allowance as initial retry. Original evidence preserved in p17-real-*.

Final approved actual installed validation PASS: separate follow-up Codex2 (initial1 + exact original-session repair1), real fixed tests exit1->0 and fresh fingerprints, protected files intact; actual profile reopened with exact plan/history and zero model-send attempts. Prior interrupted1 retained; cumulative P17 Codex3/Claude0, retries0. Scoped tool approvals stayed one-command and existing Provider policy unchanged. Required P1-7 scope COMPLETED; optional actual Reviewer/Claude NOT_RUN, legacy full Python suite not claimed PASS.
