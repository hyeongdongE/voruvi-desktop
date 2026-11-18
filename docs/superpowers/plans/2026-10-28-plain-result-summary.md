# Plain Result Summary Implementation Plan

> Inline execution via superpowers:executing-plans. Explicit user scope and established chat-first direction settle design; no repeated design approval or commits.

**Goal:** Show changes/checks/user next steps immediately; keep original Markdown optional.
**Architecture:** Existing local-review fresh response gains non-authority display facts. SupervisorProduct renders semantic cards from those facts; original export/copy and verification/permission paths unchanged.
**Tech Stack:** Existing CommonJS/Electron, Renderer, Node tests, Python SQLite and Playwright.
**Spec:** docs/superpowers/specs/2026-10-28-plain-result-summary-design.md

## Constraints and review focus
Actual Provider0; reuse existing isolated source. Preserve open beta33, Free, saved requests/grants/SQLite/Brain, HEAD/index and unrelated dirty files. No installer/website/publication/commit/push. Return only current source-bound facts; status and counts cannot overclaim. Unknown next actions cannot become none. Team remaining work survives successful host checks. Raw original remains accessible without default exposure or hidden-field focus.

- [x] T1 RED/GREEN: local-review.test.cjs for structured PASS/FAIL/STALE/missing/remaining facts. Extend desktop/local-review.cjs using existing outcomes, final-report and conversations; no mutation, new endpoint or schema. Retain redaction and before/after async revision guard. Independent read-only review of false-PASS/none-to-do boundaries.
- [x] T2 RED/GREEN: repeat-ui.test.cjs and browser layout for three sections/default hidden raw/fallback unknown/XSS/visible focus. Modify local-product.js and brand.css minimally. Keep explicit copy and raw source with existing IDs inside a closed technical detail.
- [x] T3 Actual native source/package synthetic records: normal/repair/failed/current file stale plus valid remaining report. One-click summary, keyboard raw toggle, visible focus and restart.18 resolutions/themes/zoom conditions, real screenshots; Provider0.
- [x] T4 Full Desktop/related Python, new beta34 dir/NSIS build and source parity; guarded minimal main integration/backups, fresh targeted verification, roadmap/report and preservation audit. Real NSIS/OS DPI/user-value NOT_RUN.


Evidence: result-summary-next/checks/RELATED_FINAL.txt42 PASS; Desktop_RELEASE_FINAL.txt709 PASS/0 FAIL/0 SKIP; related Python Windows126 PASS/1 platform skip, Ubuntu127 PASS/0 SKIP. Native source and packaged5 cases each,18 layout conditions each, source/keyboard/live-stale/restart checks PASS. Original failed harness logs retained: copy-label mismatch, transient freshness and reuse of deliberately stale fixture were test setup issues; final fresh profiles separately passed. Independent read-only review found no remaining false-PASS/action-loss blockers. Final T4 integration is established only by INTEGRATION.json.
