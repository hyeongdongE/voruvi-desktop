# WSL Regression Reconciliation Implementation Plan

> Execution: native inline under Superpowers executing-plans; one independent security review.

**Goal:** Reproduce the exact source-distribution regression baseline and repair the confirmed Knowledge dependency boundary defects.
**Architecture:** Preserve Harness admission checks and use the existing context_efficiency.execution composition bridge. Knowledge projections receive a per-call currentness predicate; absent or failed validation is STALE.
**Tech Stack:** Existing stdlib Python3.12, Node22 and pinned Playwright1.55.
**Spec:** User's Windows WSL Regression Reconciliation request, 2026-10-17 KST; SNAPSHOT_NOTICE.md; second-brain architecture and failure-mode contracts.

## Global Constraints
- Preserve initial commit30b916b67bcd98b2a0af13b9e902e52b32a3d05d; work only on gui/windows-start.
- No server writes, credentials/production payload transfer, upload, LIVE invocation, protected adoption or baseline update.
- Preserve exact IDs/version/hash/source/promotion/raw-canonical separation, Context and Gate checks.
- Runtime tests use disposable fixtures and ordinary UID1000; they cannot prove Root/UID996 or full T4.

## Review Focus
- Optional Knowledge failure must not prevent importing/using ordinary Harness functions.
- Context-bound evidence must still reject stale, revoked, tampered or unavailable inputs.
- Missing/failed projection callback must never manufacture CURRENT.
- Runner directory walks must retain no-follow, ownership, mode and link checks.
- Synthetic Pilot examples must never impersonate the excluded historical project payload.

### Task1: Dependency boundary repair
- [x] RED: preserve/reproduce the original three failing tests; add runtime import isolation, fail-closed projection and Runner path regressions.
- [x] Move Knowledge glue to existing context_efficiency/execution.py with lazy composition; keep admission logic unchanged.
- [x] Invert TaskContexts projection dependency through an explicit per-call callback; default STALE.
- [x] Remove Runner's Knowledge package dependency without weakening file security.
- [x] GREEN: run new tests, unchanged nonregression tests, exact original399 and expanded712.

### Task2: Pilot and regression profiles
- [x] Record metadata proving three Pilot files existed and were excluded as customer/operational scope.
- [x] Keep historical real-artifact assertions BLOCKED; add separately labelled synthetic critic behavior coverage.
- [x] Record exact original399 IDs (96core/162gate/141integration), overlap165 with expanded712, Node103 and Chromium5 commands.
- [x] Add repeatable local regression profile runner and manifest; do not equate a selected profile with full T4.

### Task3: Export reconciliation and final verification
- [x] Compare current heuristic findings against hash-bound original26 dispositions and12 reviewed asset hashes; retain audit/Push BLOCKED.
- [x] Run Node and Chromium regressions, preserve GUI read-only PARTIAL state, inspect final diff and request independent review.
- [x] Save redacted results and local Git commit; no remote or history rewrite.

## Progress / rulings
- Investigation complete: three reproduced failures are contract/implementation coupling, not WSL differences.
- Original399 manifest recovered from private migration runner; previous712 is a different set (165overlap).
- Historical Pilot tests require real payload; substituting synthetic payload at those paths would violate their explicit provenance assertions.

- Final selected regressions: baseline399, expanded712, boundary15, Node103,
  Chromium/auxiliary21 PASS. Historical adoption8 errors remain excluded-input
  BLOCKED. Full discovery/T4 were not run.
- Earlier intermittent401 failures remain UNCONFIRMED despite60 setup/delivery
  iterations, diagnostic141 and final399 passing. No auth policy/expectation fix
  is justified without root-cause evidence; full stability remains PARTIAL.
- Independent code review found no blocking defect; its reporting/collection test
  coverage suggestions were applied. This does not discharge governed Review.
