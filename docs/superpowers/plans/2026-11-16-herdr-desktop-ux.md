# Herdr-inspired desktop UX implementation plan

> Execute sequentially in the existing isolated worktree using executing-plans. No commits or push.

**Goal:** simplify Voruvi's existing conversation UI and make required user actions and actual team activity easy to find.

**Architecture:** renderer-only additions reuse local state, exact existing action handlers, and native details persistence. No storage, permission, provider or execution semantics change.

**Stack:** existing Electron, plain JavaScript/CSS, node:test, bundled Playwright.

**Spec:** docs/superpowers/specs/2026-11-16-herdr-desktop-ux.md

## Constraints and review focus

- Preserve all initial dirty files, index, main installation, user profiles and experimental routes.
- Do not equate execution completion with verification PASS or bypass approval bindings.
- Long Korean titles, narrow screens, collapsed rail, many alerts, stale approval runs and updated task states must remain usable.
- No external provider calls or real user data in fixtures.

## Tasks

- [x] Record baseline hashes and relevant browser/unit test results. Bootstrap currently fails on Windows fcntl; harness status reports WinError 2. Do not change unrelated harness code.
- [x] Slice 1: neutralize palette and quiet secondary navigation; add browser contrast/hierarchy checks, run existing layout/consent regressions, inspect before/after captures.
- [x] Slice 2: implement pure project-scoped attention projection in local-view.js; test RED/GREEN, integrate navigation-only list, verify exact approval focus and live update behavior.
- [x] Slice 3: add assigned-agent summary to the existing process disclosure; test RED/GREEN, verify collapsed activity, run binding and independent verification regressions.
- [x] Run proportional renderer regression and related Python checks; validate all 18 viewport/theme/scale combinations, then isolated Electron smoke tests.
- [x] Inspect task-only diff against saved baseline and independent review, fix findings, record results and limitations.

## Evidence ledger

Artifacts: C:/Dev/.artifacts/voruvi-herdr-ux-20261116. Tests and captures are synthetic unless explicitly marked otherwise. Real Provider E2E NOT_RUN.

- Baseline targeted Desktop: 44 PASS / 0 FAIL / 0 SKIP. Final broader related renderer/runtime regression: 201 PASS / 0 FAIL / 0 SKIP (188 existing + 13 new tests, not cumulative rerun counts). File inventory: regression-files.txt; command: node --test --test-concurrency=2 <listed files>, with bundled PLAYWRIGHT_MODULE.
- Python: python -B -m unittest tests.test_desktop_local_state tests.test_desktop_composition tests.test_desktop_verification: 48 PASS, no failure/skip. No Python source changes.
- Native: node desktop/tests/native_desktop_refinement.cjs, with PLAYWRIGHT_MODULE and HERDR_CAPTURE_DIR. Actual Electron, IPC, isolated SQLite; synthetic task records and forbidden Provider worker. All 18 actual content-size/theme/zoom cases pass; disclosure, Escape and restart restore pass; 0 worker attempts. No new packaging or NSIS installation.
- Visual QA: inspected representative full-size native captures, then contact-light.jpg/contact-dark.jpg covering all 18 captures. Explicit media queries and computed surface colors checked; native capturePage avoids Playwright capture cropping at non-unit Electron zoom. Long titles, narrow collapsed navigation and process disclosure fit without overlap or horizontal overflow.
- Fix during regression: standalone saved-request fixture lacked #app, so process-summary flex styling now also matches .local-chat-shell. Original baseline A/B passed, new failure reproduced, corrected test passed with unchanged assertions.
- Review fix: exclude archived failed attempts and earlier conversation turns from attention, while retaining current reviewer approvals and unresolved live-process warnings. Two regressions observed RED, then 15 related tests GREEN; final 201-test suite includes these cases.
- Independent re-review: no remaining findings; reviewer independently executed 19 focused tests successfully. These overlap final regression and are not added to the reported unique test count.
- Existing synthetic approval fixtures corrected to supply their actual runId, preserving all existing approval/navigation assertions.
- No dependencies, runtime, permission, storage schema or official brand assets changed. Main repository's four corresponding renderer files still byte-match pre-task snapshots; HEAD and empty index preserved. All modified product files are in the managed worktree. No Provider requests, external file upload, commit or push.
- Ruling: this deliverable covers the three authorized desktop UX slices. Background service separation, remote/mobile access and executable mods require separate implementation and verification; none is claimed complete here.
