# Beginner-first desktop UX Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Make the installed desktop usable through plain task, data, permission and recovery language while preserving every existing backend/trust contract.
**Architecture:** One presentation projection in renderer/experience.js; reuse model/runtime/typed IPC and all Company/Gateway contracts. Three presentation levels are session-local. Explicit exact-subject review gates existing approve/request actions without widening backend privileges.
**Tech Stack:** Existing Electron44/vanilla JS/Node tests/Playwright/Python engine; no new dependencies.
**Spec:** docs/superpowers/specs/2026-10-17-beginner-desktop-ux-design.md

## Global Constraints

Keep existing Claude tokens/232/64 sidebar/52 topbar/360/480 drawer. Default Basic. No fake metrics, selection, prices, artifacts, completion or progress. Preserve ID/version/hash/provenance/Context and authority/CSRF/idempotency. No new auth/provider endpoints. All existing protection states remain unchanged. Keep gui/windows-start and initial snapshot/history; no Push.

## Review Focus

1. PASS test plus DENY/unknown Gate must stay incomplete (projection test).
2. Review of one Task/Contract must never approve another after refresh, logout or changed budget (runtime tests).
3. Unknown/cancelled/revoked/stale state must never suggest blind execution retry (state tests).
4. Malicious names/labels must remain escaped at every depth and consent must remain explicit (component and real browser tests).
5. Collapsed technical details must remain reachable with keyboard and retain original IDs/evidence without hiding refusal (Chromium and installed EXE).

## Task 1: Presentation contract and state tests

Files: create desktop/renderer/experience.js and desktop/tests/beginner-experience.test.cjs; modify model.js/index.html/security.cjs for module loading only.
Interfaces: SupervisorExperience.stateSummary(state), stage(state), helperSummary(state), permissionReview(state,kind,budgets), storageSummary(state), terminology; pure bounded projections. Initial state viewLevel=basic.
- [x] Write failing tests: PASS+DENY incomplete; unknown/cancel/revoke/stale distinct; local draft/outline never AI run; no assignment invented; unknown authority/expiry explicit; canonical identity raw unchanged.
- [x] Run new node test; observe missing feature failure; implement projection; run targeted test.

## Task 2: Progressive screens and deliberate permission confirmation

Files: components.js/app.js/runtime.js/styles.css, renderer test files.
Interfaces: runtime.reviewOperation(action,budgets), confirmOperation(), dismissReview(); view-level action accepts basic/details/expert only. Pending review exact project/task/contract/target/session binding; cancel clears it. Existing companyMutation remains original gated IPC boundary.
- [x] Write failing runtime tests: opening/declining no write; changed subject/session/hash rejected; one confirm at most one write, preserves exact budget; failed mutation never replayed.
- [x] Write component tests: concise Basic, actual storage/draft continuation, full eight-question import/operation consent, expert raw evidence/Contract available; no synthetic agent.
- [x] Observe RED; implement; targeted node suites then actual Chromium. Update prior harness to deliberately enter expert depth before old raw hash assertions, and explicitly confirm new permission reviews; retain assertions.

## Task 3: Installed proof, documentation, review and finish

Files: desktop/tests/native_e2e.cjs, docs/development/DESKTOP.md, output-only UX spec/state mapping/action-contract/test-scenario/report and screenshot deliverables.
- [x] Fresh Desktop Node, focused Python, original Node/browser suites and baseline/expanded/boundary profiles proportional to unchanged engine/Company contracts.
- [x] Stage exact current source in existing Windows build cache; build development NSIS, install per-user, run actual EXE flow/basic-details-expert/restart/permission approval/401+403 and source/hash/ASAR checks.
- [x] Independent Reviewer checks requirements, exact-subject confirmation, trust/state disclosure and regression gaps; fix material issues with targeted RED/GREEN evidence.
- [x] Verify final diff, explicit tracked-file commit, keep initial ancestry/current branch; record local checkpoint, installer SHA, design comparisons and exact counts. Original 401 remains NOT_REPRODUCED; full T4 and real beginner study remain NOT_RUN.

Execution note: user approved settled requirements; no new product choice required. Existing development branch retained. Native Runner, real account/Provider/Marketplace selection/Billing, clean Windows and user study remain explicitly unavailable/NOT_RUN rather than completion claims. Added a minimal existing Web pairing render/recovery fix after deterministic real-browser RED, preserving all previous assertions and server authority. Full T4 remains NOT_RUN.
