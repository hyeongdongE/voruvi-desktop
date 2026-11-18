# Beginner Reliability and Usability Implementation Plan

> Execute inline with Superpowers executing-plans; independently review the complete change before integration.

**Goal:** fix all confirmed beta.23 audit defects and implement its approved beginner UX recommendations without changing execution authority or stored results.

**Architecture:** reuse LocalRuntime snapshots/recovery, existing verification freshness checks, current renderer actions and disclosure patterns. One debounced read-only refresh path on focus/visibility/conversation selection; no retries or verification execution from passive refresh. Existing workflow scope dialog becomes a concise project setup with advanced optional fields. No new engine, schema or Provider call.

**Spec:** C:/Dev/Voruvi-chat-ux/20261023-layout/beta23/audit-20261026/FINAL_AUDIT_REPORT.txt (F01–F04, U01–U06), approved by user “전체 개선 진행해줘”.

**Constraints:** preserve dirty product state, data, grants, Registry, Evidence, direct sessions, SQLite, main installation and prior releases. Work in beta24/source, a snapshot of the actual dirty product (HEAD worktree would omit existing implementation). No commit/push, credential handling, real Provider, external deployment or NSIS install. First scope consent remains manual; slash commands remain available. New UI must not overpromise project read isolation or a monetary spending cap.

**Review focus:** live/dead restored PID and errors; overlapping focus/visibility/selection reads and stale responses; passive refresh never executes model/checks/rework; permission dialogs cannot auto-consent; factual check counts and knowledge adoption.

- [x] Recovery RED/GREEN: flagged restored sessions recheck child PID on init/snapshot and before retry; no error rewriting or permission renewal; recoverable labels and refresh action match actual state.
- [x] Freshness RED/GREEN: coalesced read-only foreground/selection refresh, expose checking/failure/last-observed state, retain drafts/focus/disclosures, invalidate external edits, no dispatch. Test queued event ordering and active sessions.
- [x] Resume RED/GREEN: stopped verification CTA opens/focuses existing consent rather than executing consent=false; backend unchanged and no automatic resume.
- [x] Beginner setup: direct next-action buttons before sending, explicit first consent, essential settings first, public test candidates select normally; advanced request bounds/JSON/protected paths remain available; avoid nested options scrolling. Preserve existing grants and drafts.
- [x] Connection/settings: show current Provider-specific installation/login help in the connection screen, reusable official links, no automatic login; fold internal protection vocabulary; retain Claude/Codex session groups and direct entry.
- [x] Final answer/knowledge: compact actual check-condition counts and scope, expandable Evidence; distinguish checks from test cases. Clear empty knowledge adoption/source flow and reachable supported action, light/dark readable tokens; no fake nodes or promotion.
- [x] Targeted regressions, whole Desktop and related Python; package beta.24; synthetic Runtime rework/approval coverage, real Windows first run, connection/setup, PASS/FAIL/restore, matrix sizes/themes/zoom and real SQLite with fake Workers only. Independent review and fix pass.
- [x] Baseline-guarded integration, exact package parity, data/Git preservation, updated roadmap and release/report with remaining live-user/model limitations.

Rulings: this is the already-approved audit implementation, not renewed discovery. Defaults stay unchanged behind clearer labels/disclosure; unsupported UI actions are never invented. Passive freshness may conservatively hide current-looking PASS while checking or after read failure; it cannot regenerate reports or consume call budgets.


Implementation ledger (pre-final validation):
- Root-cause REDs reproduced F01/F02/F03/F04; first recovery fix now preserves recorded errors and changes only liveness metadata. Explicit retry still requires original consent.
- Read-only local.snapshot freshnessOnly boolean is schema-checked, skips Provider discovery, and normal snapshot discovery is coalesced. No Provider/model dispatch from passive checks.
- Backend source observations are a deduplicated Promise with exact per-task CHECKING/ERROR uncertainty; EACCES retains stored Evidence/status but blocks dependent handoff. Actual source changes persist STALE. Successful explicit verification clears uncertainty. No passive wake.
- Ruling: process-local observations use epoch UUID plus monotonic revision. Renderer rejects stale/retired-runtime data and metadata, preserves live messages, and updates assurance even when a SELECT is focused. This avoids false PASS/false UNAVAILABLE across concurrent reads or engine replacement.
- Current-looking result surfaces (main answer, overview, verification, outcome, role/team labels) use the same view-only overlay. Raw historical Evidence remains readable.
- Stopped verification gets an explicit resume confirmation; per-stop epochs and reopening reset checkbox consent. It is never inherited from the original plan's checked box.
- Setup preserves existing defaults/authority, presents public test choices and explicit consent first, keeps raw JSON/bounds in advanced disclosure, uses one page scroll, closes after save/new without losing draft.
- Connection help reuses existing official links/commands; internal protection text is folded. Empty graph distinguishes candidate/source from verified knowledge and links only to the existing new-work action.
- Independent review running; final packaged/whole-suite results, integration and preservation remain pending below until actual checks complete.

Final verification: Desktop604 PASS /1 SKIP; Python132 PASS /1 SKIP. Final packaged180 observations, real focus/owned-child recovery, EACCES without Evidence mutation, external-edit STALE, explicit consent resume and SQLite restart. Independent review clean. Actual Provider evaluations0. Integration is guarded by all1069 baseline product hashes and unchanged HEAD/index/worktree checks; source/product/package parity is recorded separately. No NSIS, real-user study, OS DPI or paid-value claim.
