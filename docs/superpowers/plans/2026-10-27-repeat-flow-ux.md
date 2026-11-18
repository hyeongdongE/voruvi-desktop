# Repeat Flow UX Implementation Plan

> Inline execution via superpowers:executing-plans. User approved autonomous improvements; no extra design approval or commits. Root implements; no new agent engine.

**Goal:** Prepare a repeat method, see/edit the effective limit and open its evidence-backed result with fewer interactions.
**Architecture:** Reuse SupervisorProduct and SupervisorWorkflow handlers/Runtime; small Renderer disclosures and state-bound actions. Native harness reuses existing explicit Worker/probe test seam in a separate synthetic profile.
**Tech Stack:** CommonJS Electron, existing Renderer, Playwright, Python SQLite and existing real host checks.
**Spec:** docs/superpowers/specs/2026-10-27-repeat-flow-ux-design.md

## Global Constraints
Actual Provider0; preserve Free, grants, data, open beta.31, HEAD/index and prior dirty files. No primary install/website/NSIS/commit/push. New candidate beta.33 only after code tests. Source baseline1106 hashes captured in repeat-ux-next/BASELINE.json.

## Review Focus
- Invalid/changed input must not display an invented applicable limit; sending remains existing backend validation.
- Async result must bind current project/plan and never copy cached success; fresh report failure clears stale actionable data.
- One-click open must survive rerenders, keyboard and repeated close/open, without exposing other turns.
- Compact layout must preserve chat/input with long saved names and150% zoom.
- Native positive execution must be physically stubbed before Send; real authentication and processes must remain unreachable.

- [x] T1 RED/GREEN: desktop/tests/repeat-ui.test.cjs and reusable-browser.test.cjs. Compact prepared method row shows current request total/repair bounds, one edit action opens/focuses the existing controls. Modify desktop/renderer/local-product.js and brand.css only as needed; preserve action IDs and text-only Free load.
- [x] T2 RED/GREEN: final answer offers direct result-summary action; move existing shared-draft disclosure outside nested check detail and auto-open/focus only after fresh bound result. Preserve folded checks/Agent processes and explicit fresh copy. Modify local-product.js/local-workflow.js. Test fast navigation, failures, keyboard and duplicate loads.
- [x] T3 Native full flow: derive owned seed/harness from repeat-next and existing tests/native_verification.cjs. Real UI prepare→edit→Send→stub execution→host scope/check/repair→summary→restart for PASS/repair/cap scenes. Require unchanged grant IDs/content, exact plan limits and bounded Worker counts, current failure summary. No production test hook.
- [x] T4 Full Desktop and related Python regression, separate beta.32 package/parity,18 native layout conditions and visual screenshot review. No false OS DPI/installer/model claims.
- [x] T5 Guarded minimal integration/backups, fresh integrated tests/diff/preservation check, roadmap and report with real-human benefit unmeasured.


## Checkpoints
- T1/T2 RED5 → GREEN10, additional actual-counter RED→GREEN11, fold-after-load RED→GREEN12. Related UI28 PASS and final focus22 PASS. Actual application disclosure persistence retains limit editor after each field change; independent reviewer initially raised and then withdrew a pure-render concern after examining app.js capture/restore and native evidence. No extra options-state was added.
- Source native UI preparation/edit/Send→actual main IPC/Runtime/Registry/EngineClient/SQLite→4 explicit fake Worker executions→real command/scope PASS/repair-PASS/cap-FAIL→one-click current summary→exact reopen passed. The first harness attempt perturbed freshness by repeatedly starting full snapshots outside Renderer; observation was corrected to read-only Runtime.view. No product freshness code changed.
- Initial full Desktop696 PASS/0 FAIL/0 SKIP, related Python Windows126 PASS/1 POSIX SKIP and Linux127 PASS/0 SKIP.
- Beta32 packaged normal/repair passed; cap scene recorded BLOCKED because verification worker exited without a result. Original OS exit cause is unknown. Separate12 command reproductions all delivered. Inspection found an independent arbitrary50ms process.exit before IPC flush completion; deterministic delayed-send/disconnect tests2 RED, minimum removal/connected callback guard GREEN. io+verification+limits72 PASS; independent actual io15 PASS. No command retry, authority widening or verdict relaxation. Beta32 retained; fixed beta33 separately built and retested.

- Final beta33: Desktop698 PASS/0 FAIL/0 SKIP; same related Python127 Linux PASS (Windows126+1 POSIX skip). Actual packaged UI3 end-to-end scenes/4 native stub Workers, real IPC/Runtime/SQLite/host checks, correctPASS/repairPASS/capFAIL, old grants/reusable records/current Evidence preserved, exact restart. Prepared and result36 layout observations over18 environments;42 screenshots and contact sheets reviewed. Source74/backend48/engine83 parity. Guarded integration, fresh main targeted tests and preservation are receipted in repeat-ux-next/INTEGRATION.json; no receipt means no integration established. No real Provider, primary install or external actions.
