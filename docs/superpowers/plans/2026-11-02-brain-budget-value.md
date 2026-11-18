# Budget-aware Second Brain Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans inline. No commit/push.

**Goal:** Fix a reproducible knowledge omission and report a fair before/after measurement.
**Architecture:** Existing DesktopBrain retrieval and LocalBrain context/inclusion receipts. No new runtime, API, payment, schema or scope.
**Tech Stack:** Python unittest/SQLite; existing CommonJS/Electron tests and packager.
**Spec:** docs/superpowers/specs/2026-11-02-brain-budget-value.md

## Constraints and review focus
- Selected knowledge must retain project/task/version/provenance gates, original content and current 6000-byte/3-item defaults.
- Oversized candidates must not occupy selected-item slots; fill from later eligible ranked entries.
- Full selected blocks only; no cut-off instructions, promotion or silent expansion.
- Diagnostics must partition exclusions without double-counting; current ordering stays unchanged for all-fit cases.
- Evidence of context inclusion is not evidence of model quality or customer payment.

## Tasks
1. Add focused failing budget retrieval regressions; run RED. Modify knowledge/desktop_brain.py minimally; GREEN existing Brain and Wiki tests.
2. Run before/after on identical fresh disposable profiles with actual ranking/SQLite, same request and limits; include negative and ordinary controls. Report per-case bytes, source IDs, payload digest and observable selection outcomes. No runtime timing claims from different builds/processes.
3. Exercise existing LocalBrain prepare/inclusion and actual staged Electron backend on synthetic records. Review knowledge selection integrity independently.
4. Run proportional regression, produce separate versioned Windows candidate, verify source/engine parity and restart; guarded minimal product integration and preservation receipt.
5. Record bounded proof and remaining live/customer gates. Prepare concrete small Provider evaluation scope without executing it or inventing grants/budget.
