# Voruvi beta.46 Problem-to-Tool Implementation Plan

> Execution: superpowers:executing-plans, root implements inline. Independent Reviewer for the security/data-integrity boundary. User explicitly approved autonomous implementation; no commits or extra design approvals.

**Goal:** Natural-language CSV requirements become a validated, approved reusable tool inside existing Voruvi.
**Architecture:** Extend the existing ToolFactory and same desktop_engine/main/Renderer. A bounded problem contract and capability catalog produce the existing declared CSV recipe. Optional Provider proposals cannot execute actions or bypass deterministic validation.
**Tech Stack:** Existing Electron44.8.0, Node CommonJS, DOM Renderer, Python stdlib/SQLite/CSV. No new dependency/framework.
**Spec:** User's CODEX MASTER PROMPT — Voruvi beta.46, sections0–15, 2026-11-04.

## Global Constraints
- Preserve HEAD/index, all existing dirty changes, user data/auth, installation and Website. Isolated dirty-overlay worktree; no commit/push/reset/stash/checkout.
- Real evaluation allowance remains12/12 used,0remaining. Actual Provider E2E is NOT_RUN unless a new valid grant is discovered; do not infer permission from authentication.
- No arbitrary code/commands, external file transfer, real payment or user research. CSV only, same original preservation and explicit registration approval.
- Existing tools and approved outputs stay available. Receipt cleanup never deletes tools, runs, output files or evidence.

## Review Focus
- Expired/evicted request replay cannot repeat a state change; old receipt formats remain readable during retention.
- Missing or conflicting requested identity keys must not silently drop rows.
- Provider suggestions are untrusted: no unsupported capability/order, widened permission or implicit external data access.
- Plan/file/clarification changes invalidate previews; registration always binds current inputs and version.
- Metrics distinguish deterministic fixtures, mocked Provider proposals and real model observations.

### Task1 Audit and baseline
- [x] Read applicable instructions and current code; record Windows fcntl/WinError2 harness restrictions without bypass.
- [x] Preserve1194 source hashes/HEAD/index and create isolated source. Python baseline198PASS.
- [x] Finish fresh whole Desktop baseline and record actual counts.
- [x] Update existing docs/next/AX_TOOL_FACTORY.md with 17 audited features and beta.46 gaps.

### Task2 P0 receipt retention
Files: personal_tools/factory.py; tests/test_problem_tools.py; existing compatibility tests only when the stricter epoch input contract requires explicit fields.
Interface: status.retention exposes90-day/2000-receipt/8MiB policy and actual current usage. Version3 adds receipt_clock alongside unchanged tools/runs/versions.
- [x] RED: repeated delete/recover stays bounded without losing results; expiry/restart; stale replay; active preview and existing evidence survive; exact v2 migration/rollback.
- [x] Implement transactional cleanup of committed receipts only, oldest-first by age/count/bytes; no automatic deletion of substantive results. Receipt lookup precedes cleanup. New visibility operations require epoch; existing committed legacy receipts can still replay.
- [x] GREEN narrow P0 and existing32factory tests before new feature work.

### Task3 Problem understanding and composition
Files: personal_tools/problem.py; factory.py; factory_verify.py; desktop_engine/service.py; backend allowlist/tests.
Interface: understand(request, context=None, proposal=None) returns all requested problem fields plus backward compatible UI contract. Catalog describes the six existing ordered capabilities; compose validates exact supported order/version/parameters/permissions.
- [x] RED: clear/ambiguous/compound/unsupported/malicious/incomplete/context cases, Korean named keys, unknown keys, blank keys, unchanged existing recipe reuse.
- [x] Implement bounded natural-language request analysis with evidence-based key extraction and explicit unresolved questions. Do not silently accept aggregation/XLSX/remote operations.
- [x] Bind new recipe planning provenance and requested key rules; re-run independent CSV verification; preserve format1 historical definitions.
- [x] GREEN domain tests and three realistic synthetic request datasets; metrics report denominators and origin.

### Task4 Provider proposal boundary
Files: existing desktop/local-providers.cjs where safe; desktop/problem-provider.cjs; tests/problem-provider.test.cjs; native main/policy wiring only for supported safe actions.
Interface: proposal client accepts request+capability metadata, explicit transfer consent, native bounded grant and budget, returns untrusted JSON plus usage. No CSV bytes/paths/cwd/project context from Renderer. Real grant is0 in this release.
- [x] RED: fake transport success/failure/timeout/cancel/bad schema/denial/budget/forbidden transfer. Verify no transport call before all gates.
- [x] Reuse existing provider permission/error/cancellation/usage primitives where compatible; never use normal project execution as proposal-only. Unsupported provider modes fail closed.
- [x] Record real CLI/API end-to-end NOT_RUN and money UNKNOWN; mocked responses never count as actual model accuracy.

### Task5 UI integration
Files: existing renderer/local-tool-factory.js, tool-factory.css, local-tool-factory.cjs, tool-factory-policy.cjs, main.cjs.
- [x] RED native/browser: named key selected from request without manual checkboxes, only unresolved conditions prompt, clear blocked/ready states, actual contract preview, existing tools unchanged.
- [x] Reuse existing UI, show problem→method→input→verified preview→approval→tool. Technical details collapsed; truthful AI/transmission/cost status.
- [x] Old analysis/Provider proposal/changed selection cannot apply to a new request; keyboard/long text/small-window checks.

### Task6 Review, regression, package and integration
- [x] Independent HIGH-risk review, fix findings with regression evidence.
- [x] Whole Desktop and related Python fresh final counts, new tests separated; no deleted/relaxed checks.
- [x] Version beta.46, existing main/AppID/brand, fresh staged backend and isolated Windows package/NSIS candidate; no installation replacement.
- [x] Actual native file/SQLite/restart/reuse/restore/receipt cleanup E2E, eighteen display conditions and visual inspection.
- [x] Metrics with fixture denominators, real Provider NOT_RUN, actual billing UNKNOWN; final code/hash parity and guarded minimal source integration.
- [x] Update roadmap, audit, report, hashes, manifest and next gates. Whole product readiness is not inferred from local fixture success.

## Final evidence and limitations
All checked tasks refer to the bounded local CSV path and explicit Mock Provider boundary, not live AI completion. Desktop817/817, related Python226/226; native packaged414captures, synthetic beta45 DB migration and old outputs preserved. Evidence: C:/Dev/.artifacts/voruvi-beta46-20261104/REPORT.txt, VISUAL_QA.json, AX_METRICS.json and INTEGRATION.json. Live Provider/SDK behavior, real billing, OS DPI, installer execution and user research remain NOT_RUN. Actual primary integration is recorded only after guarded copy and post-integration tests.
