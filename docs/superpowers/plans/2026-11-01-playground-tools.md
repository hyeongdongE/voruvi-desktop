# Playground tools Implementation Plan

> **For agentic workers:** use superpowers:executing-plans inline; independent whole-change security review at finish.

**Goal:** natural language + selected files -> deterministic local result + actual checks + explicit new-file save inside Voruvi.

**Architecture:** preserve both runtimes; reuse narrow Playground PDF/text code in fixed bounded worker; opaque native tickets and app-owned output receipts; separate local conversation metadata.

**Tech Stack:** existing Electron/CJS/UI, pinned vendored pdf-lib 1.17.1 and its notices; existing Python/Playwright verification.

**Spec:** ../specs/2026-11-01-playground-tools-design.md

## Global Constraints
- No Provider invocation, credentials, upload, project access expansion, existing data migration, primary installation, commit or push.
- PREPARATION_ONLY gate requires isolated profile + development fixture + VORUVI_PLAYGROUND_LOCAL=1. Preserve Playground source and original dependency gates.
- Max 20 files, 20 MiB each / 40 MiB batch, 200 PDF pages, PNG max 12MP, worker 256MiB heap/30s, request 2000 chars, ticket 10 min; one operation at a time.
- New bounded journal max 100 turns; do not discard old history to make room. Original paths/contents never persisted. Saved outputs exclusive creation.

## Review Focus
- Replaced/symlinked/hardlinked files and linked ancestor directories must not widen native picker authority.
- Negated/compound/unsupported natural language must not silently execute a different transformation.
- Failure, deadline and restart must never produce a fabricated PASS or repeat worker execution.
- Forged result IDs, modified output and existing destinations must be rejected without damaging originals.
- Disabled/private feature must not appear as public released capability; original project consents never reused.

## Tasks
- [x] T1 RED/GREEN: desktop/tests/playground.test.cjs; local-playground.cjs planner, tickets, bounded output/journal/worker and source-preserving reuse under desktop/playground. Source provenance with exact hashes/licenses. Security/restart tests.
- [x] T2 RED/GREEN: strict security schemas and IPC, native picker/save, gated availability. Existing renderer file-work conversation, folded receipts and natural request UI; no project/provider setup prerequisite. Targeted UI/browser tests.
- [x] T3 actual synthetic Electron E2E: pick PDFs/PNG/text, requests, output checks/save, error/cancel/disabled/restart. Verify saved bytes with independent PDF parser. Resolution/theme/zoom visual QA; no real user data.
- [x] T4 regressions, fresh independent security review, minimal fixes, separate beta package, source/ASAR parity. Hash-guarded source integration with baseline preservation and exact executed/NOT_RUN report, roadmap update.

Rulings: native worktree tool rejected the selected repository path, so linked Git worktree + byte-exact dirty-source overlay used. Unix company bootstrap fails on Windows fcntl; existing desktop-specific path and tests used, no unrelated harness changes. Baseline permission/conversation targeted suite 10/10 PASS. User's no-commit instruction overrides skill commit steps.


## Verification and rulings (2026-11-02 KST)
- Whole Desktop suite: 778 PASS / 0 FAIL / 0 SKIP with Playwright and pinned bundled sharp enabled; new browser layout regression and post-visual fixes: related40 PASS /0 FAIL /0 SKIP (overlap, not additive).
- Relevant Python suites:120 PASS,0 FAIL,0 SKIP. Staging helper3 PASS included in targeted evidence.
- Final native Windows package: actual5jobs, native picker/IPC/fixed worker/save, duplicate/malformed IDs, unsupported request, overwrite refusal, restart and disabled flag. Existing nonempty synthetic SQLite project/session exactly preserved across file work/restart.
- UI:1440x900,1280x800,1024x768 x light/dark x Electron zoom100/125/150. Native webContents.capturePage19images manually reviewed; page.screenshot/CDP crops at zoom were diagnosed and not counted as final visual proof. Small-window min-width and dark bubble contrast fixed with RED/GREEN browser regression.
- Independent output parser:pypdf6.10.0,4 saved PDFs reopen, page/order/text/image evidence. Product UI claims format/page/UTF-8 checks, never comprehensive factual/semantic correctness.
- Independent security review corrected result integrity on reopen, initialization race, durable pending records, interrupted/partial output cleanup, worker lifecycle, safe no-replace save, compound intent handling, standard staging and notice writer integration. Last targeted25 PASS + Python3 and no remaining material blocker before visual-only corrections.
- Worker is a constrained separate process under same Windows identity, not an OS sandbox. Same-user ancestor replacement attack is outside portable-JS guarantee. Hardlink-unsupported storage fails safely. User save temp may remain after hard crash; no arbitrary-folder scavenging. Records100/results128MiB stop without automatic eviction; explicit cleanup/export UX is follow-up.
- PREPARATION_ONLY, explicit evaluation profile + fixture flag + VORUVI_PLAYGROUND_LOCAL=1; no claim that environment configuration is a hostile-user security boundary. Playground original mobile/public/paid gates untouched.
- No Provider/model calls, source content upload, customer data, live charges, external release, installer execution, main-install change or commit/push. NSIS candidate built only. API/credit/server-DOCX/Second-Brain knowledge promotion not implemented here.
- Frozen candidate: release-ready/Voruvi Setup0.4.1-beta.38.exe; older internal candidate folders are superseded, not verified final builds.
