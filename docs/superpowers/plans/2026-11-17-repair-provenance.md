# Criterion lineage and repair control implementation plan

> Execute inline using superpowers:executing-plans. No commits or pushes are authorized.

**Goal:** Add conservative, inspectable failed-check lineage and close awaited rework-dispatch state gaps without enlarging authority.

**Architecture:** Extend the current LocalVerification controller. A small pure module evaluates existing scopeAttempts and creates/checks host-only permit bindings. Current contracts, runtime workers, evidence, budget reservations and execution leases remain authoritative.

**Tech Stack:** Existing Node CommonJS and Python deterministic verification; no new dependency.

**Spec:** docs/superpowers/specs/2026-11-17-repair-provenance-design.md

## Global constraints

- Work in the existing linked isolated worktree; preserve preexisting changes with task-local baseline copies.
- No real Provider calls, permissions expansion, user-data migration, install/build, commit or push.
- No fabricated causal authorship, patentability or performance claims.
- Record scope audit and permit receipt as descriptive evidence only. Restart never revives a permit.

## Review focus

- Snapshot gaps and a command's hidden dependencies must hold repair.
- Test/approval/run changes while awaiting context must block dispatch.
- Invalid or truncated records must never become eligible through defaults.
- A stale or consumed permit must never authorize another send.
- Additional safety holds must remain distinguishable from successful task completion.

## Task 1 Implement criterion lineage assessment

Files: create desktop/local-repair-provenance.cjs and desktop/tests/local-repair-provenance.test.cjs.

- [x] Write failing tests for own interval, mixed owners, missing interval, hash gap, host change, direct-file versus whole-workspace dependency, stale contract and malformed snapshot.
- [x] Run red tests, then implement `assessRepairLineage(input)` returning version, status, reason, dependencies and relevant observed owners.
- [x] Verify no logic grants execution permission or claims causal authorship. Run focused tests.

## Task 2 Integrate state-bound single-use repair dispatch

Files: modify desktop/local-verification.cjs; extend desktop/tests/local-verification.test.cjs.

- [x] Test prepare-time file edits, epoch/run changes, pin-map changes, attempt/reservation changes, one-use and restart rejection before implementation.
- [x] Store descriptive lineage on current verification and retain the existing owner gate. Ruling: no authoritative lineage gate until a complete monotonic interval journal exists.
- [x] Issue host-only repair permit after existing eligible-failure gates; validate after provider discovery and after awaited persistence at the runtime worker-launch boundary; consume once. Persist descriptive receipt and blocked reason.
- [x] Run targeted tests, then the full verification file and relevant Python suites. Fix errors without weakening assertions.

## Task 3 Review, compare and record

Files: create docs/development/REPAIR_PROVENANCE_CONTROL.md and task-local deterministic benchmark evidence.

- [x] Compare legacy decision and new gate on predetermined cases. Report eligible diagnostics, actual safety holds and unknowns separately.
- [x] Obtain independent high-risk review, address important findings, and rerun affected tests.
- [x] Check final diff against baseline; record actual evidence, known race/observation limits, prior-art overlap and next patent-draft requirements.

Final evidence: `C:\Dev\.artifacts\voruvi-repair-provenance-20261117\final-evidence.json`. Related broad run 262 PASS / 1 English-copy FAIL; corrected affected suites 17 PASS and browser 2 PASS. Latest 263 distinct related cases have no unresolved failure; counts do not add duplicate reruns. New cases 30, Python 61 PASS, Renderer capture conditions 4. No real Provider calls, install or build. Source authority remains the legacy gate; experimental lineage is diagnostic only.

## Task 4 Prior art recheck and sealed actual delivery

**Spec:** Recheck increment in the linked design. **Files:** extend desktop/local-repair-provenance.cjs, desktop/local-verification.cjs, desktop/local-runtime.cjs and their existing tests. Update docs/development/REPAIR_PROVENANCE_CONTROL.md with source-specific comparison and new evidence. Evidence is separate at `C:\Dev\.artifacts\voruvi-patent-recheck-20261117`.

- [x] Compare actual independent claims and current publications; distinguish general overlap from a possible narrow combination. Do not promise registration.
- [x] Reproduce missing actual-envelope/source binding with failing unit and Runtime tests using synthetic Workers only.
- [x] Bind prepared request text and source-role metadata to the original basis; seal one deep-frozen envelope after discovery/run reservation, validate mutable session/Provider state, consume only against that envelope and send that exact captured message.
- [x] Run focused red-to-green tests, proportional regression and independent review. Preserve all previous tests and authority gates.
- [x] Record real local effect, UX unchanged, Provider calls 0, source hashes, residual patent and observation limitations.

Increment result: broad related regression 272 PASS / 0 FAIL / 0 SKIP in one run; Python61PASS; final Renderer conditions4PASS. New unit3 and Runtime6 failures were reproduced before repair. No unresolved important independent review finding. Broad patentability remains unestablished; the specific combination merits only further bounded review. No Provider calls, build/install, commit or push.
