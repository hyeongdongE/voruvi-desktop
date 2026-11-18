# Dynamic Agent Composition implementation plan

> Execute inline with superpowers:executing-plans. Use TDD and one independent final review for concurrency/persistence/approval boundaries. No Commit/Push.

**Goal:** Connect editable, minimal Registry-backed task plans to P0 LocalRuntime and the existing conversation UI.
**Spec:** User's P1-6 instruction attachment e60c738e-ec18-43bb-93e4-78b6fa5fb1e1. Requirements are settled; implement without repeating design approval.
**Architecture:** Read existing Registry manifests and capability hints without mutating catalog/trust. A Local Trusted role composition layer distinguishes declared capabilities and native CLI availability from Governed/HMAC verification. Persist optional plan records in the existing revisioned local state, and orchestrate through LocalRuntime sessions/events only.
**Tech stack:** Existing Python backend, CommonJS/Electron and plain browser renderer; no new dependencies.

## Constraints and decisions

- Preserve dirty baseline and all user/session/Worktree data; primary source remains C:/Dev/AI-Supervisor. No WSL or canonical Harness activation. Company bootstrap is intentionally omitted because it creates canonical harness.db; harness status is read-only.
- No new Provider engine, DB, security architecture, P1-7 verification/rework loop or P2-8 memory.
- Local preview makes zero model calls. Reuse registry catalog/manifest hashes, capability HINTS and exclusion rules. Do not call Governed resolve with fabricated HMAC/runtime metadata or alter its gates.
- Small requests get one sufficient role; explicit tests/design/review add only declared required capabilities. Unknown requests ask a focused clarification rather than invent work.
- Native Provider availability/preferences are checked before approval and send; explicit Provider choices never silently fall back. Costs UNKNOWN, estimate one send per role, analysis calls 0.
- Plan edits are versioned. Approval binds the exact role scopes, providers, capabilities, dependencies and workspace descriptors. Execution bookkeeping is separate; no edit after approval, no automatic model retry or restart execution.
- Sequential dependency chains use the same explicit workspace so earlier changes are actually present. Independent parallel roots use separate managed Worktrees. Cross-workspace dependencies are rejected rather than pretending changes merged. No automatic merges/commits.
- Crash restores running plans as paused/recoverable, preserving sessions and blocking automatic continuation. User retry/resume is explicit and creates a new approved execution attempt while preserving earlier attempt IDs/results.

## Review focus

Stale/duplicate approval and concurrent sends must never create extra processes; failed storage must prevent dispatch. Stop/crash/failure must block descendants. Workspace separation must match dependency handoff. Catalog/provider changes must invalidate stale execution. P0 manual Provider flow and old JSON state must remain compatible.

## Tasks

- [x] A/B/C: Add tests in tests/test_desktop_composition.py for minimal UI/bug requests, complex capability coverage, no Provider/fixed-role mapping, unknown/missing capability and explicit unavailable preference. Add supervisor/local_composition.py using existing catalog vocabulary and read-only manifests; expose composition.preview/catalog/validate in desktop_engine/service.py. Extend optional plans JSON validation without a new table. Add backend allowlist entry and regenerate staged backend/manifest. Tests must fail before implementation.
- [x] C/E: Add desktop/local-composition.cjs and tests/local-composition.test.cjs. LocalComposition consumes LocalRuntime/store/snapshots and produces saved plans, approval-bound dispatch, dependency/result handoff, existing-session links, stop and explicit retry. Add narrowly scoped hooks in local-runtime.cjs and typed IPC actions in main.cjs/security.cjs. Exercise sequential/parallel/failure/crash/stale approval/provider mutation/storage failures with fake workers, asserting real P0 send payloads and zero model calls.
- [x] D/F: Add renderer/local-composition.js, integrate through local.js/local-view.js and existing script/style includes. Existing new-task view gets auto/manual choice, compact editable role rows and confirmation, parent task progress with session links, pending/tool approvals, explicit stop/retry. Add browser/renderer tests for editable roles/providers/scope/dependencies/workspaces, approval version, sidebar links, and unchanged manual flows.
- [x] G: Run targeted tests then full Desktop/Python boundary regressions, native source and separate NSIS installed UI/storage/Worktree flow with local test worker fixtures. Mark all fake versus real runs explicitly. No actual Codex/Claude send before fresh scoped user approval; prepare minimum actual-call scope after implementation is concrete. Independently review final diff and fix material findings. Report AC-01..16 PASS/FAIL/NOT_RUN separately for model-free, source, installed and actual Providers.

## Evidence ledger

Baseline: work/p16/source-hashes.json, preexisting.diff, data-baseline.json in the projectless task workspace. Existing HEAD/branch observed as 04a5c43031ae2b12f01b42e6a68204b60f2d014f / gui/windows-start; never assumed from history.
Ruling: pure Local Trusted role templates may use unverified Registry declarations under explicit user plan approval, with verification NOT_PROVEN retained. This does not confer Governed execution authority or claim capability certification; native P0 Provider policy remains authoritative.

Final model-free verification: Desktop 168/168 (0 skip); Python boundary 19/19; native source and separate NSIS installation PASS with 6 fake workers each, max 2 concurrent, plus installed lifecycle 2 PASS. Native tests include actual default Registry read, invalid DAG IPC rejection, edited v2, dependency handoff, independent Worktrees, failure blocking and SQLite restart restoration. Reviewer findings addressed and regressed.
Before approved run, G remained partial: actual P1 Provider calls 0; fresh scope requests Codex 3 + Claude 2, no execution before user approval. Existing primary P0 installation and user/history/Harness data preserved. Deliverables: projectless outputs/p16-completion-report.txt, p16-verification.json, p16-preservation.json, p16-provider-approval-scope.txt.

Final review follow-up: stale DRAFT reuse after HEAD/routing changes reproduced RED then fixed by previewSignature over HEAD/analysis/task definitions/gaps. Narrow independent review found no material issues; Node composition 20/20 and full Desktop 168/168 fresh PASS. Native checks also retain manual Provider selection/session creation without sends.

Approved real execution finished: Codex 3 + Claude 2 role sends, no extra UI resend/automatic retry. Installed single/sequential/parallel, exact generated files through Node+Electron+typed picker, unique dependency token, separate Worktrees, approval v2/session/run links, and durable restart all PASS. Actual worker overlap 49,992 ms. Zero-call TEST-label preflight history retained in ledger. Original primary P0 installation/user/history/Harness data preserved. P1-6 complete within approved synthetic integration scope; independent result verification remains NOT_RUN by design, P1-7/P2-8 not started.
