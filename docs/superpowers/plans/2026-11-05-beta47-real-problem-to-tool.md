# Voruvi beta.47 Implementation Plan

> Root executes inline with superpowers:executing-plans. Independent HIGH-risk review before integration. No commits, no extra design approvals; user spec is settled.

**Goal:** persist Provider execution/budget accounting, validate untrusted AI plans and retain independently verified CSV tool reuse.
**Architecture:** existing Python desktop engine and per-tool storage host a separate additive Provider SQLite ledger. Existing Claude proposal client reserves before dispatch and persists settlement before accepting analysis. Existing declared CSV engine/verification/approval remain authority.
**Tech Stack:** existing Python stdlib SQLite, Node CommonJS, Electron; no new dependency.
**Spec:** user CODEX MASTER PROMPT beta.47 sections0–15, 2026-11-05.

## Global constraints
- Preserve dirty-overlay source/HEAD/index, actual user data/auth/main installation/Website. Isolated worktree, no commit/push/reset/clean/stash.
- Native live grant stays zero absent explicit new call count, total/request budget and transfer approval. No CSV bytes or paths in proposal transport. Mock and live results separated.
- Conservative budget: unknown actual billing never releases a dispatched reservation. Report SDK cost as ESTIMATED, invoice UNKNOWN. No auto retry of uncertain calls.
- Only existing six CSV capability blocks. No arbitrary code, payment, public deployment or user interviews.

## Review focus
- Reserve/dispatch crash windows and cross-process concurrency never reset budget or call allowance.
- Duplicate and late settlement preserve cost but cannot apply stale proposals.
- AI cannot invent file format, identity columns or unsupported capabilities; missing facts require explicit user clarification.
- Ledger must not contain raw request text/credentials; DB schema/paths fail closed.
- Local repeated tool use never enters Provider client.

### Task1 Audit/baseline
- [x] Identify actual Desktop and preservation baseline; copy current dirty source into isolated checkout.
- [x] Fresh Desktop817/Python226 baseline, instructions/bootstrap restrictions and18feature audit.

### Task2 Persistent Provider ledger
Files: personal_tools/provider_ledger.py, tests/test_provider_ledger.py; desktop_engine/service.py, backend allowlist and bundle test.
Interface: native-only factory.provider-ledger actions reserve/dispatch/settle/recover/lookup/status. JSON metadata only, integers microUSD, atomic BEGIN IMMEDIATE, strict versioned separate DB.
- [x] RED tests for concurrency, idempotency, stale attempt, restart, no-free uncertain calls, unknown tokens/cost and immutable grants.
- [x] Implement bounded native grant/session reservation and conservative settlement; before-dispatch cancellation releases reservation, after-dispatch failure keeps full hold.
- [x] Recover only expired leases; unexpired owners are untouched and stale dispatch/application is fenced. Late usage may settle accounting but result application requires current lease.
- [x] GREEN targeted real SQLite tests.

### Task3 Existing Provider client + structured AI plans
Files: desktop/problem-provider.cjs, main.cjs, personal_tools/problem.py/problem_ai.py, renderer/local-tool-factory.js; existing/new Provider/domain/UI tests.
- [x] RED persistent dispatch/settle and failure tests before implementation.
- [x] Reserve before external work; record dispatch first; persist usage before analysis; restart cannot redispatch same request. Keep live grant zero until explicit approval.
- [x] Versioned AI problem schema and exact capability/permission checks; bounded raw data only. Keep old proposal compatibility and deterministic parser.
- [x] Minimal ambiguity input and clear local-vs-real-AI state in existing UI; no fake model state.
- [x] Real Provider E2E only with valid connection, approved transfer and explicit total/request budget; otherwise NOT_RUN/PARTIAL.

### Task4 Evaluation/review/package/integration
- [x] Freeze >=50 synthetic requests and expected outcomes before evaluation; run old grammar and Mock plan gates separately from live model quality.
- [x] Independent review, regressions, errors/restart/SQLite and native packaged E2E.
- [x] Separate beta47 package, actual Windows launch, matrix/screenshots and visual review; source/package parity.
- [x] Guarded minimal product source integration, post tests, roadmap/report/manifest/hash. Actual NSIS installation NOT_RUN unless isolated environment safely available.

## Decision log
- Existing beta46 Provider state is only in memory. A separate SQLite ledger within existing engine avoids destructive migration of factory/Brain/session databases.
- SDK-reported USD is not a supplier invoice. Every dispatched request consumes its full approved reservation; observed overrun blocks further dispatch. Unknowns are retained rather than auto-refunded.
- Actual model evaluation remains pending explicit budget answer; independent implementation continues.

- Ruling: recovery uses persisted lease fencing, not OS process-death claims. Expired unstarted reservations are safely cancelled because later dispatch CAS fails; dispatched reservations retain the full hold and late results cannot apply. Recovery does not guarantee physically stopping an already-authorized external start.

## Final acceptance scope
Checked implementation tasks refer to local engine/Mock proposal boundaries only. Actual Provider E2E and real model quality remain NOT_RUN because no new approved evaluation budget/transfer grant was provided. Whole final results and guarded source integration are recorded only by task STATUS.json/INTEGRATION.json after all gates. Local supplier billing remains UNKNOWN, no payment or installation replacement.
Final independent review corrected silent unsupported omission, scope provenance during reuse, late cost during cancellation, terminal audit-note reversal, preservation of timeout reason and explicit durable overrun freeze. Same existing disclosure mechanism fixes expanded cost history collapsing on resize; native RED→GREEN reproduced.
