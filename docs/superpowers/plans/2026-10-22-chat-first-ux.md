# Chat-first friendly team implementation plan

> Implement inline with superpowers:executing-plans. User requested autonomous completion; no repeated plan/design approval. No commits.

**Goal:** Make the conversation primary while preserving trustworthy execution, consent and evidence.
**Architecture:** Update existing renderer templates, CSS and local UI handlers only. Reuse current Workflow/Composition/Verification/Brain APIs; no engine or schema changes.
**Tech stack:** Electron44.8.0, plain JavaScript/HTML/CSS/SVG, Node test runner, existing Python and Playwright/native synthetic QA.
**Spec:** `docs/superpowers/specs/2026-10-22-chat-first-ux-design.md` and user's A–J request.

## Constraints and review focus

- Preserve dirty primary source, user data/config/auth/main install/website; no Provider calls, commit or push.
- Exact task/session/run binding, stale/inconclusive verification and scope violations must remain truthful and accessible.
- Closed controls must stay keyboard reachable; disclosure must not erase input or auto-create consent.
- Narrow views and zoom must preserve composer, panel close and navigation access.
- Real handoff and included-knowledge receipts only; unknown roles/providers remain explicit.
- Technical/Friendly study arms must still carry identical facts and controls.

## Task 1 — Conversation shell and disclosure

Files: renderer/local-view.js, local.js, local-product.js, brand.css; tests/chat-first-ui.test.cjs and relevant existing browser tests.
Interfaces retained: SupervisorLocalView.page/sidebar/details; local-detail-toggle, local-task-focus, sidebar-toggle; SupervisorProduct.summary.
- [x] RED: default panel absent; metadata/details closed; responsive navigation toggles and Escape/focus behavior; task grant/approval data unchanged.
- [x] Implement compact header/rail, collapsed task history, composer options and result disclosures using existing actions.
- [x] Targeted renderer/browser tests GREEN; inspect small-window composition.

## Task 2 — Friendly characters and truthful activity

Files: renderer/local-team.js, brand.css; tests/friendly-team.test.cjs and chat-first-ui.test.cjs.
Interfaces retained: identity/status/provider/included/list/sessionName. Add presentation-only avatar/activity helpers if useful.
- [x] RED: role-specific SVG characters, short descriptions, actual assigned count, truthful waiting/approval/timeout and current-run binding; rich metadata under closed details.
- [x] Implement five matching characters and concise cards without model/runtime changes.
- [x] Existing identity/study/security/escaping/receipt regressions GREEN.

## Task 3 — Seamless conversation view and request composer

Files: renderer/local-workflow.js, local-product.js, brand.css; related seamless/product/UI tests.
Interfaces retained: SupervisorWorkflow.page/wire; workflow-send/settings/options and local.workflow.start semantics.
- [x] RED: actual request/Agent responses in conversation, compact verification, deep evidence collapsed, request options closed, no hidden initial consent or fabricated completion.
- [x] Reuse the existing composer/action on task view; do not introduce new follow-up execution semantics.
- [x] Adapt synthetic UI navigation to intentionally opened options/history; run targeted tests GREEN.

## Task 4 — Package, actual UI and integration

- [x] Full Desktop tests and related Python tests; fix regressions without relaxing verdict/permission assertions.
- [x] Separate beta version/build/package using existing stage_windows/electron-builder. Never overwrite prior releases/main install.
- [x] Actual Windows Electron synthetic E2E, SQLite restart, single/multi/handoff/approval/verification/Brain/details/long-content matrix, screenshot visual review and interaction checks.
- [x] Independent read-only whole-change review, resolve material findings, then minimal hash-guarded primary integration and fresh verification/diff/preservation report.
- [x] Update roadmap and report performed/unperformed scope; new Provider calls0.
