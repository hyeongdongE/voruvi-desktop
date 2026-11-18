# Token Diagnostics Implementation Plan

> Execute inline with Superpowers executing-plans and TDD. No commit/push steps: user forbids them. Current dirty Windows checkout contains the implementation; do not reset or substitute a HEAD-only checkout.

**Goal:** Record bounded, content-free query/context diagnostics in existing session/Attempt persistence without changing prompts, cache, model, composition, verification, or Knowledge lifecycle.

**Architecture:** One allowlisting/hash helper used by existing adapters and Context Builder; per-run diagnostic metadata lives in usageRuns, preview metadata in plans. Existing worker IPC, ownership checks, CAS JSON/SQLite, and snapshot transport remain the execution path. No new engine or model-facing text.

**Spec:** User's 2026-10-19 Token Optimization Phase 2 request and outputs/TOKEN_OPTIMIZATION_AUDIT.md in the task workspace.

## Constraints / observable acceptance

- No real Provider execution, installs, user profile mutations, original prompt/file-content duplication into diagnostics, model/cache/role/verification policy change, commit, or push.
- Normalized hashed targets/query/result, caller, purpose/phase, local time, byte counts, run/task/session/provider linkage. Missing upstream counters/results remain UNKNOWN. Byte counts are not billed tokens.
- Duplicate event replay must not add records; same query with different item IDs is an occurrence, not an event duplicate. Equal output does not prove waste.
- Bounded retention with explicit truncation; diagnostic failures must not change Provider inputs or terminal state. Legacy records remain readable.

## Review focus

Raw command/query/credential/stdio leakage; foreign/late execution attribution; repeated START/COMPLETE versus repeated query; unknown/failed/truncated result semantics; persisted bound/restart behavior.

## Tasks

- [x] Write failing diagnostic reducer/adapter/runtime/context tests. Verify RED from missing behavior, not syntax.
- [x] Add desktop/local-diagnostics.cjs for hashing, normalization, strict allowlisting, bounded deduplication, and conservative repeat classification. No token/cost calculations.
- [x] Connect existing Codex/Claude observable tool lifecycle events and exact Runtime-owned usageRuns. Capture existing CLI version metadata without new probes. Preserve existing usage reducer math.
- [x] Connect LocalBrain retrieval/Context Builder created-to-sent envelopes through initial/rework/reviewer sends; keep all prompt bytes and Gateway requests unchanged.
- [x] GREEN targeted tests; isolated Electron/SQLite restart with synthetic workers; Desktop full regression and affected Python boundary tests. No native CLI or main installation launch.
- [x] Diagnose old identical read requests from retained evidence plus model-free Windows shell/cwd probes only. UNKNOWN where completed output was not retained; no speculative permission/path fix.
- [x] Independent privacy/data-integrity review, final diff and preservation verification. Report measured diagnostic capability versus unproven token savings.

## Execution ledger

- Baseline: HEAD04a5c43, gui/windows-start, 78 dirty entries, 951 source files hashed. Profile logical digests/install hashes/approval ledgers captured under task work/token-instrumentation. Company bootstrap skipped because it creates/modifies the preserved Harness DB; native Desktop path only.
- Ruling: settled user implementation scope replaces brainstorming/approval loops; no optimization design or new worktree from stale HEAD. Root implements; one independent final reviewer.

- Final verification: Desktop249 PASS/0 FAIL/0 SKIP with existing Playwright runtime; Python boundary55 PASS. Isolated Electron/Gateway/SQLite restart PASS with four synthetic workers and zero model execution requests. Original332065 cumulative counters replay unchanged. Reviewer Claude replay finding fixed RED-to-GREEN; final review has no open material findings. No integration, install, commit, or push.
