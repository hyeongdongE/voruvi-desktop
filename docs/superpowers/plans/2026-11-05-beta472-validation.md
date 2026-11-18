# beta.47.2 Real AI Validation Preparation Plan

> **For agentic workers:** Use superpowers:executing-plans inline. The user specification is settled; no new product feature or paid call is authorized.

**Goal:** Revalidate existing CSV tool flow and tighten model-bound evaluation authorization without inventing real AI measurements.

**Architecture:** Reuse the existing proposal client, Claude SDK adapter, persistent JSON grant in SQLite, deterministic plan validation and ToolFactory. Add model/scope binding to new evaluation grants, forward the model to the existing SDK and retain cost evidence when a response model differs. Preserve legacy databases read-only-compatible without approving their old grants for new dispatch.

**Tech Stack:** Existing Python/SQLite/unittest, Node test runner, Electron and electron-builder; no dependency or schema/table migration.

**Spec:** Task REQUEST.txt (user beta.47.2 prompt), 2026-11-05.

## Constraints and completion evidence

- Real call budget0; no model request, new credential, payment, new Capability, main installation or user profile change.
- Managed isolated worktree; preserve primary HEAD/Index/1219 source files and unrelated edits.
- Preserve existing50 requests and gold hashes. Additional coverage annotations are separate and frozen before evaluation.
- Real AI/Hybrid accuracy and economics remain NOT_MEASURED/UNKNOWN; local tests do not promote them.
- SDK budget may overshoot; no absolute supplier billing cap is claimed. Real activation stays blocked.
- No commit/push/reset/clean/stash. Test-only synthetic grants do not authorize real transport.

## Review focus

- Old unscoped/model-less grants cannot become new approvals after restart.
- An unexpected or unknown model cannot apply a proposal; incurred cost stays recorded.
- Later usage cannot erase a known model mismatch or reopen that evaluation allowance.
- Request cancellation and durable native grant revocation are distinct; dispatched holds stay reserved and late results remain fenced.
- Gold labels and hypothetical costs never appear as real model measurements.

### Task 1 — Current audit and baseline

- [x] Read instructions/spec; compare current22 prior-owned source hashes; preserve snapshot.
- [x] Locate CLI and inspect only public authentication method/status; do not store raw auth output.
- [x] Complete new Desktop829/Python268 baseline and record bootstrap/harness platform failures.
- [x] Audit frozen50 corpus coverage; freeze supplementary annotations without editing gold.

### Task 2 — Model-bound allowance and response checks

Files: `personal_tools/provider_ledger.py`, `desktop/problem-provider.cjs`, `desktop/local-providers.cjs`; existing ledger/client/native fixtures.

- [x] Add RED tests for missing model/scope, changed approval model, legacy grant dispatch, observed-model mismatch/unknown, late mismatch and response/model forwarding.
- [x] Extend existing grant JSON contract without changing SQLite schema. Native zero-call grant remains unchanged.
- [x] Pass the native approved model through existing proposal-only SDK options; require matching observed model before applying a response.
- [x] Freeze new requests under an observed model-mismatched grant, preserving estimated cost and prior timeout reason.
- [x] Update only synthetic fixture declarations to explicitly bind their test model/scope; do not relax existing assertions.
- [x] Run targeted tests and independent security/data-integrity review. Implement and verify native-only durable revocation, including unused grants and pending success notes; keep the unverified supplier hard cap as an explicit blocker.

### Task 3 — Benchmark and regression

- [x] Run the same scorer against unchanged50 requests; record actual Rule-only numbers, never invent Real AI/Hybrid results.
- [x] Re-run12 bad proposals and actual factory failure/approval/data-preservation checks.
- [x] Run final Desktop/Python suites once after reviewed code is stable; do not sum reruns.

### Task 4 — Package and evidence

- [x] Stage own56-module backend, build separate beta.47.2 dir/NSIS candidate, verify source/runtime parity and SHA.
- [x] Execute actual package with isolated synthetic profiles: CSV E2E/restart/reuse, old-profile restoration, zero-call gate, model-policy ledger and visible disabled/Mock states.
- [x] Review actual UI captures; distinguish Electron zoom from OS DPI and unpacked execution from NSIS installation.
- [x] Guarded minimal source integration and post-integration targeted tests; preserve unrelated source/Index and installation.
- [x] Write the requested11-part report and independent verdicts; overall PARTIAL while live budget is zero.

Rulings: baseline Desktop had one load-timeout (828PASS/1FAIL), unchanged isolated test then passed. Preserve this evidence and keep all timeouts/assertions unchanged; final full suite uses process concurrency2 to bound browser load. Independent review reproduced model-freeze dispatch/note races, conflicting SDK init/result identity, unused-grant revocation and pending-note revocation races; add failing regressions before each fix. Durable revoke is authorized by P6 and implemented inside the existing JSON-policy ledger without DDL changes. Actual SDK/model calls remain0 and hard supplier billing cap is not claimed.

Final integration fixture ruling: ID-only concurrent revoke now explicitly seeds an existing grant before the race and asserts a nonempty request set. First failure is retained in POST-INTEGRATION-PYTHON-FIXTURE-FAIL.txt; no product code changed. Fresh post-integration61 and full287 Python tests pass. Independent reviewer repeated the amended test20 times and found no new issue.
