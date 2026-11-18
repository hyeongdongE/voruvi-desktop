# Membership Value Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans inline.

**Goal:** Make repeat-work convenience usable in Free and clarify the unproven Plus value without widening authority.
**Architecture:** Reuse membership policy, reusable request Runtime methods, Workflow Memory and product Renderer. No new engine, database, queue, commerce service or account.
**Tech Stack:** existing CommonJS/Electron/Python SQLite.
**Spec:** docs/superpowers/specs/2026-10-27-membership-value-design.md

## Global Constraints
No real Provider, payment, outreach, deployment, website edits, commit/push or main-install/profile replacement. Preserve prior dirty source/data/grants. Separate beta.29 candidate, unsigned; installation NOT_RUN.

## Review Focus
Untrusted paid-looking state stays Free; saved request never becomes authority. Corrupt/legacy references remain readable but never executable. Cross-project reuse rejected and draft not silently overwritten. Historical metrics exclude synthetic observations and retain UNKNOWN. Worktree changes merge only against baseline hashes.

## Tasks
- [x] T1 RED/GREEN: Free policy and Runtime reuse after expiry; conservative malformed-reference comparison; no auto execution/current evidence claims. Files local-membership.cjs, local-runtime.cjs, local-workflow-memory.cjs + existing product/memory tests.
- [x] T2 RED/GREEN: current-project saved requests in closed composer disclosure; reference compatibility wording; verified-result save; honest Free/Plus candidate page and derived historical work record. Files renderer/local-product.js, local-workflow.js, related product UI/browser tests.
- [x] T3 Update commercial/value/website handoff and study decision gates; no real integration activation. Independent Reviewer for permission/data preservation; address concrete findings with RED/GREEN.
- [x] T4 Full Desktop, related Python, separate beta.29 package, native reuse/SQLite/restart and resolution/theme/zoom review. No live Provider.
- [x] T5 Guarded integration, roadmap/report, source-ASAR parity and HEAD/index/unrelated-file preservation.

## Rulings
- User approval covers the preceding recommendation; no repeated design approval. No unapproved commercial route chosen. Existing Windows fcntl/missing harness command failure recorded and not repaired outside scope. Existing worktree/dependencies reused; no new Dev top-level folders.

- Found cross-boundary defect: Runtime's pre-existing optional historical reference was rejected by SQLite. Added a bounded optional metadata validator (no schema/table migration) and real SQLite reopen/atomic-rejection tests. Independent review found loaded corrupt metadata could block Runtime init; actual EngineClient/SQLite RED→GREEN now drops only invalid optional reference metadata, preserving saved request text/identity and all other records. New malformed writes still rejected.
- Compact browser RED→GREEN: opened long request lists could move input below viewport. One capped secondary disclosure region now preserves chat/composer space.

- Final independent review: no blockers; fresh Node17/Python9 and real SQLite→EngineClient→Runtime→draft regression passed. New paid activation/Provider paths unchanged. Proceed to final full suite and packaging.

- Full Desktop run:647 PASS /3 FAIL /1 SKIP. Identical3 failures reproduced on unchanged primary; timing helper stopped at12s while t2 was VERIFYING and a redundant selected-row browser click detached during render. Original results preserved. Synchronization correction crosses scheduled wake/tick/operation/publication until the same explicit predicates, bounded45s/60s; final3/3 passed and independent review confirms all exact acceptance/scope assertions retained. No single clean full-suite result claimed.
- Fresh related Python106 PASS. Packaged beta.28 new-member UI54 observations and exact SQLite restart passed, but visual review found new-dialog reference badge could remain stale. Added navigation RED/GREEN, final related53 PASS and independent23 PASS; only transient UI fields reset. Beta.29 rebuild preserves beta.28 artifact/evidence separately.

- Final native beta.29:54 new-feature +108 result/process +108 first-run/membership/knowledge observations; exact SQLite restart and source/package parity passed. Representative screenshots and18-condition saved-request contact sheet inspected. Guarded integration evidence and explicit commercial limits are in membership-next/REPORT.txt and INTEGRATION.json.
