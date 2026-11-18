# Managed Credits Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans inline. No commits are authorized.

**Goal:** Truthful prepaid-product preparation and durable synthetic accounting without live AI or payments.
**Architecture:** Existing Desktop membership presentation plus a separate Python SQLite test-domain ledger. No new production authority or API.
**Tech Stack:** CommonJS, existing Renderer, Python sqlite3/unittest, Electron/Playwright.
**Spec:** docs/superpowers/specs/2026-11-02-managed-credits-design.md

## Global Constraints
- Preserve Free, CLI, grants, user data, dirty files, HEAD/index, main install and existing artifacts.
- SYNTHETIC_ONLY ledger; no real money, keys, network, schema migration or Desktop DB access.
- Managed API/checkout NOT_IMPLEMENTED; price undecided; no paid-demand claims.

## Review Focus
- Conflicting event IDs across accounts must never grant duplicate credits.
- Concurrent reservations/refunds cannot overspend or refund beyond the original charge.
- Restart/late costs must not resurrect terminal work or create extra customer debits.
- New labels must not imply managed AI is usable, free API unlimited or a real balance exists.
- Existing databases and previous local development entitlements must not be migrated or deleted.

## Task 1: Membership presentation
- [ ] Add failing membership/UI assertions for prepaid preparation, undecided price, no checkout and unchanged Free/CLI.
- [ ] Update desktop/local-membership.cjs and renderer/local-product.js only; keep fixture compatibility.
- [ ] Run membership, product/UI and related browser regressions.

## Task 2: Synthetic accounting
- [ ] Add tests/test_credit_ledger.py before commerce/credit_ledger.py; observe RED.
- [ ] Implement exclusive create/open, grant_test_credits, reserve, settle, cancel, refund, record_simulated_cost, snapshot and audit using BEGIN IMMEDIATE.
- [ ] Test invalid integers/IDs, idempotency/conflicts, account isolation, caps, failed transactions, concurrent instances, terminal/restart and late costs.
- [ ] Run the existing membership Webhook regressions. Document there is no public request/auth/paid ledger integration.

## Task 3: Verify and assess
- [ ] Independent read-only review; reproduce any material defect then fix and retest.
- [ ] Full Desktop and relevant Python regression; bump separate beta candidate and inspect packaged membership at 18 size/theme/Electron-zoom conditions and real SQLite restart.
- [ ] Record current market evidence, money-worth assessment, unknown real costs/customer value and exact next gates.
- [ ] Review task diff; guarded minimal integration, all baseline hashes and HEAD/index preservation; report actual evidence.
