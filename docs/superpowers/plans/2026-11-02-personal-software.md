# Personal Software MVP Implementation Plan

> Execution: superpowers:executing-plans, inline root worker. User explicitly authorized autonomous execution. No commits.

**Goal:** One reusable local structured tool with import, use, safe changes and restore.
**Architecture:** Separate preview entry, private bounded Python stdio/SQLite backend and generic DOM renderer. Existing default app untouched.
**Tech Stack:** Electron, existing EngineClient, Python sqlite3/csv/openpyxl, HTML/CSS/JS.
**Spec:** ../specs/2026-11-02-personal-software-design.md

## Global Constraints
Explicit experiment state only; no Provider/network/credit charge, no legacy database, no arbitrary generated code, no install/push/deploy. 2MiB input/16MiB XLSX expansion/5000 rows/40 imported and64 total fields. Complete original source bytes retained. Existing default entry remains exact.

## Review Focus
Preserve blank/mixed/leading-zero/date values; reject active document payloads; cross-tool/stale/idempotence races; rollback after new data; failclosed IPC/path/DB checks.

### Task1 Research and baseline
- [x] Snapshot HEAD/index/all existing source hashes, isolated dirty overlay, read architecture.
- [x] Six official competitors, current pricing/limits, falsifiable hypothesis and stop criteria; mark unknowns.

### Task2 Import and persistence
Files: personal_tools/importing.py, model.py, store.py, tests/test_personal_tools.py.
- [x] RED: import same three data types, full source/values, duplicate source, malformed headers/rows/dates/formula/zip limits, restart.
- [x] Implement preview bytes -> token; create(token, overrides, op_id) -> tool; SQLite transactions and exact provenance.
- [x] GREEN targeted tests.

### Task3 Runtime and revisions
- [x] RED: CRUD/search/sort/filter; delete/restore; preview/apply additive changes; expected epoch/revision, exact repeated operation, conflicting body; restore retaining later data; transaction crash.
- [x] Implement generic validated definitions, values, immutable revisions, operations. No arbitrary expression.
- [x] GREEN targeted tests.

### Task4 Preview UI and native boundary
Files: desktop/personal-main.cjs, personal-preload.cjs, renderer/personal/*; EngineClient allowlisted optional module.
- [x] RED JS IPC/source restrictions and real browser UI flows.
- [x] Implement native pick/export, bounded actions, generic views/CRUD/import/edit/change/history and local errors. AI label truthful, panel closed.
- [x] GREEN tests and native Electron flow.

### Task5 Review/release/evidence
- [x] Independent reviewer; repair material findings with RED/GREEN.
- [x] Full Desktop/related Python; build separate0.5.0-next.5 preview, stage source parity, 18 package UI conditions/screens and restart.
- [x] Exact preservation hashes; report every user requirement, gaps and market decision. Integrate only new experiment module and minimum tested shared changes, legacy entry/policy preserved. No main installation replacement.

## Execution outcome
All authorized local tasks completed. Exact counts and bounded visual scope: docs/next/VALIDATION_RESULTS.md and task REPORT.txt. Real natural-language model generation, customer value, payments, installation and OS-DPI remain NOT_RUN. All boxes above refer to implementation/local validation, not these external gates.
