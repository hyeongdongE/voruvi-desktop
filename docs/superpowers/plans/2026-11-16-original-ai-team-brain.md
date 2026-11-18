# Original Voruvi reviewed knowledge implementation plan

> **For agentic workers:** Use superpowers:executing-plans in this existing isolated worktree. No implementation delegation is needed; use an independent reviewer for the knowledge trust boundary.

**Goal:** Restore the execution, independent verification and Second Brain connection without accepting model-only success.

**Architecture:** Reuse `knowledge.desktop_brain`, persisted host review calls, and `supervisor.local_verification.review/assess`. Keep SQLite schema, provider adapters, approvals and the original UI intact.

**Tech Stack:** Python stdlib, SQLite, existing Electron/Node test fixtures.

**Spec:** `docs/superpowers/specs/2026-11-16-original-ai-team-brain.md`

## Global constraints

- Preserve existing dirty files, source data, settings, installs and real-estate work.
- Real Provider calls0, no credentials, no install/commit/push.
- Review is additive to deterministic required evidence; it cannot validate itself.

## Review focus

- A copied review from another run/fingerprint/verification must be rejected.
- Self-review and wrong-provider or uncompleted review calls must be rejected.
- A PASS review must not override a real command failure or review-only contract.
- Missing/foreign/circular review citations must not become knowledge.
- Successful reviewed knowledge must deduplicate and survive SQLite restart/retrieval.

## Tasks

- [x] Add a synthetic reviewed-plan fixture and positive capture regression to `tests/test_desktop_brain.py`; observe the existing rejection.
- [x] Add failure/missing/stale/self-review/provider/citation/command-failure and review-only cases using real disposable SQLite storage.
- [x] Extend `knowledge/desktop_brain.py` minimally with existing review-schema validation plus persisted independent-call binding.
- [x] Verify capture, immutable dedup, restart and scoped retrieval; run relevant Python and Node workflow/verification/Brain suites.
- [x] Add an orchestrator regression: `desktop/tests/native_reviewed_brain.cjs` exercises the actual Electron host, completed-call persistence, SQLite capture, next-request inclusion and restart.
- [x] Independently review the trust boundary, inspect task-owned before/after diffs, and record actual outcomes and remaining external gates.

## Execution checkpoint

2026-11-16: existing detached isolated worktree retained. Initial Brain baseline: 42 PASS. Positive review capture regression reproduced NO_REUSABLE_KNOWLEDGE before fix. Current capture tests: 46 PASS before the final stale-source citation hardening; its focused regression then PASS. Existing review session fields are reviewCallId/reviewCriterionId; no new session schema. Reviewer found stale citation and missing/shared Provider identity gaps: all reproduced and corrected with tests. Full Desktop and related Python regression underway. Real Electron synthetic-worker flow in progress; initial test navigation failed on nested closed advanced settings and was corrected to open actual containing disclosures. No live model calls or primary installation/profile changes.

Ruling: user forbids commits; preserve scratch/evidence and source changes rather than skill commit/cleanup steps. Plan consumes one shared interface: persisted completed review call and current bound evidence must exist before optional Brain capture and subsequent retrieval. Reuse existing call/session fields; no migration, grant or authority changes. Evidence directory: C:/Dev/.artifacts/voruvi-core-brain-20261116.

## Final verification, 2026-11-16

Local implementation and synthetic-worker Desktop integration: PASS. Actual AI quality, customer benefit and cost saving: NOT_MEASURED. Real Provider requests: 0. No installation, build, commit or push.

- `python -m unittest tests.test_desktop_brain`: baseline 42 PASS; final 46 PASS, including four new regression methods and their adversarial subcases. Original command-only coverage retained. Positive capture failed before implementation with NO_REUSABLE_KNOWLEDGE, then passed after correction.
- Related final Python command: `python -m unittest tests.test_desktop_brain tests.test_brain_budget tests.test_desktop_wiki tests.test_desktop_verification tests.test_desktop_composition tests.test_desktop_local_state tests.test_desktop_preferences`: 112 PASS, 0 FAIL/ERROR/SKIP. Includes the 46 Brain tests; do not sum them twice. Log: `python-related-final.txt`.
- Desktop `npm test`, bundled Playwright and Sharp available: final 875 PASS, 0 FAIL/CANCELLED/SKIP (`desktop-final.txt`). Initial simultaneous run had 874 PASS and one 15-second browser timeout/cancellation; full repeat passed without changing its timeout or assertion (`desktop-full.txt`).
- `node desktop/tests/native_reviewed_brain.cjs` with PLAYWRIGHT_MODULE and BRAIN_CAPTURE_DIR: PASS (`native-final.txt`, `native-reviewed-brain.json`). Real Electron, IPC, Python backend, SQLite and command execution; four synthetic worker runs, no real models. Actual failed output triggers one rework, then completed independent review precedes valid knowledge capture. The next normal conversation request selects that knowledge and includes it in its synthetic worker input; INCLUDED and OUTCOME_VERIFIED recorded, APPLIED not claimed. Final answer parsed into the existing result UI, current host-check PASS displayed, Agent process disclosure toggled, graph opened, isolated restart retains valid knowledge and dispatches no workers.
- Native fixture uses seeded registry, isolated profile/workspaces, synthetic Git HEAD metadata and actual temporary Git enumeration/file hashes. Initial fixture failures were nested hidden advanced controls, default user registry without the required role, missing fixture Git initialization, overly strict automatic permission unsupported by the synthetic provider, and outdated UI selectors. Fixed fixture setup/navigation, used supported MANUAL permission; no production permission checks or tests weakened.
- Visually inspected final `conversation.png`, `agent-process.png` and knowledge view. Existing final-response and disclosure UI reused; no frontend production changes required for this slice.
- Independent review found stale citation and reviewer identity gaps. Added failing regressions for stale command/source citations, missing/shared identity, missing/conflicting completed-call identity; then restricted citations to exact recomputed current evidence and required nonempty matching result/call/session identity distinct from implementers. Final independent review: no remaining scoped findings; reviewer independently ran all 46 Brain tests successfully.
- Separate unmodified source preview staged with latest allowlisted backend: `Open Voruvi Preview.cmd`. `PREVIEW_SMOKE.json`: actual app startup, settings, tray hide/reopen, free policy and restart PASS; no requests/sessions created. `PREVIEW_BRAIN_PARITY.json`: latest Brain source matches candidate. Workspace Electron/dependencies required; this is not a standalone installer.

## Broader legacy regression remains outside local completion

`python -m unittest discover -s tests -p 'test_knowledge*.py'` was additionally executed: 418 tests, 19 failure entries and 323 error entries. Do not describe the whole repository as green.

- Error categories: 317 Windows temporary SQLite cleanup locks (WinError 32), four missing-module errors involving the POSIX Harness boundary, two subprocess text decoding errors. Test failures also include prior architectural policy assertions incompatible with existing Desktop imports and legacy outcome/workflow expectations.
- `compare_existing_failures.py` runs the pre-task Brain source in memory without replacing any worktree source. Every failing method is reproduced there (including provider-specific subtests); representatives of all three error categories were also reproduced: 21 cases, 19 failure entries, 12 error entries (`legacy-baseline-final.txt`, `legacy-baseline-comparison.json`). This is method/category-level comparison, not a second independent execution of all 323 error entries. Task-owned production import roots are unchanged (`supervisor` was already imported before this fix).
- Those Company/Harness and legacy fixture failures remain unresolved; changing their architecture, weakening assertions or changing OS settings would exceed this local Desktop fix. Existing Windows bootstrap limitations (`fcntl`, unavailable Harness command) remain documented in the spec. No canonical operational DB was changed.

Existing dirty files, index and detached HEAD preserved. Production modification for this slice: only `knowledge/desktop_brain.py`; tests: additions to `tests/test_desktop_brain.py` and new native regression. Evidence and preview live outside the repository under the dedicated artifact directory.
