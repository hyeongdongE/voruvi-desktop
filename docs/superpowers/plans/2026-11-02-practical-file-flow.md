# Practical File Flow Implementation Plan

> Execute inline with superpowers:executing-plans; TDD then one independent whole-change review. No commits or deletion of prior artifacts.

**Goal:** discover supported tasks, see a truthful plan before sending, and repeat requests on freshly selected files.
**Architecture:** share existing deterministic planner between browser/native host; unchanged run/save security and SQLite; small additions to existing file page.
**Tech Stack:** Electron/CJS, current CSS tokens and tests.
**Spec:** ../specs/2026-11-02-practical-file-flow-design.md

## Global Constraints
- No model/provider/network processing, billing, new grants, default-on gate, user data migration, installation or website changes.
- Keep all four operations, journal schema, native opaque tickets and independent result checks unchanged.
- Preserve source HEAD/index/dirty files; integrate only hash-guarded tested changes. Package separately as beta.39.

## Review Focus
- Client preview must not imply actual checks passed; native run remains authority.
- Reuse must clear previous tickets and never dispatch execution.
- Mixed input and unsupported/compound text remain correctable without losing the draft.
- All displayed untrusted strings escaped; no stale/replaced request dispatched after busy/restart.
- At 1024x768/150% controls and conversation remain accessible.

## Tasks
- [x] T1 RED/GREEN shared pure planner/catalog, exact legacy semantics, valid editable starters and compatibility messages. Files: renderer/file-tools-contract.js, local-playground.cjs, renderer/index.html; tests/playground-contract.test.cjs and existing planner tests.
- [x] T2 RED/GREEN request starters, immediate plan summary, safe text-only reuse and responsive/folded UI. Files: renderer/local-playground.js, renderer/styles.css; playground-ui/browser and new practical-flow tests. No new IPC.
- [x] T3 packaged synthetic repeat/save/restart and 18 size/theme/zoom cases; source hashes, SQLite baseline, no Provider dispatch. Full Desktop and relevant Python. Independent reviewer, minimal fixes and exact parity integration.
- [x] T4 roadmap/practicality audit, evidence report, isolated launcher; no new customer or payment proof claims.

## Rulings / ledger
- Native create_worktree rejects this selected nested repository because chat root is C:/Dev, matching the prior known host constraint. Dedicated detached Git worktree + byte-exact dirty-source overlay used; 1140 source hashes and index captured.
- Company bootstrap fails on Windows fcntl and harness status cannot start its dependency. Do not alter canonical harness or session data to fix an unrelated portability problem. Desktop-specific path is the current working implementation.
- Baseline targeted file/tool tests:12 PASS,0 FAIL,0 SKIP.
- T1->T2: public contract is plan(text,files), tasks immutable descriptors; UI only drafts. T2->T3: selectors use real UI handlers; runtime guard and old schema unchanged.
- Final evidence:Desktop794 PASS/0 FAIL/0 SKIP;Python111 PASS/0 FAIL/0 SKIP;related28 overlap. Native final6jobs,36UI cases plus ready/details, real SQLite restart and independent PDF readback.38final captures reviewed. Initial source startup lacked staged engine link; exact native allowlist then caught missing new script (RED/GREEN); test picker wait corrected to await native result rather than click completion.
- Independent review's stale status and IME findings reproduced (3 RED failures), fixed and re-reviewed. Light-theme helper contrast failure reproduced then corrected; final fixed-source full suite and package regenerated. Reuse never executes or grants access.
- Finishing uses user's prior authorization for minimal source integration; no menu offering forbidden commit/push or install replacement. Detached worktree and evidence retained; no merge, cleanup or data deletion.
