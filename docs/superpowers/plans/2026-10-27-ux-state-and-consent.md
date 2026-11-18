# Beginner UX consent and check-state fixes

> Execution: Superpowers executing-plans, root implementation with one independent final review. No commits or pushes.

**Goal:** Preserve the approved beginner UX while making consent state, check choices and completion wording truthful and reducing the check card's default density.

**Architecture:** Keep the existing Renderer, Runtime grants, verification facts, Evidence, SQLite and Provider boundaries. Normalize only Renderer command choices and saved-grant readiness; do not create a new authority format or execution path.

**Tech Stack:** Existing Electron, plain Renderer JavaScript, Node test runner, packaged Windows synthetic harness.

**Spec:** C:/Dev/.artifacts/voruvi-ux-eval-20261027/assessment.json and user's approval to fix and integrate.

## Global constraints

- Preserve existing dirty files, HEAD/index, profiles, credentials, grants, evidence and main installation.
- Actual Provider budget remains 12/12; new actual calls must remain 0.
- Work on an exact dirty-source snapshot in this detached worktree, integrate only guarded reviewed changes.
- No automatic grant creation, FULL_ACCESS, external deployment, signing/merchant operations, Commit or Push.
- Existing valid saved grants stay compatible; no new consent persistence schema.
- Build a separate versioned Windows package and use only synthetic isolated profiles.

## Review focus

- Project/session round trips clear all ephemeral consent flags together, preserving drafts and saved grants.
- Whitespace-empty, malformed, non-array and non-string command inputs never imply an explicit no-check choice.
- Missing consent, changed root or unsupported Provider must not be shown as a ready saved grant.
- NOT_RUN never says a check ran; command PASS alone never appears as full file-scope completion.
- Closed check details retain exact evidence, run binding and actions; narrow/light/dark/zoom remain usable.

## Tasks

- [x] Add failing behavior regressions for consent round trips, parsed command choices, saved-grant readiness and qualified check cards. Run RED before production edits.
- [x] Apply minimal Renderer fixes, keep raw facts and approval boundaries unchanged, run targeted GREEN and impacted Renderer regression.
- [x] Independent review of final permission/state changes; address consequential findings with regression evidence.
- [x] Run final Desktop suite and relevant Python suite once; build separate beta.27 candidate from tested source and existing matching engine.
- [x] Run actual packaged Windows synthetic scenes, resolution/theme/zoom checks and SQLite restart preservation; visually inspect screenshots.
- [x] Guard integration by original hashes; update roadmap and evidence, verify package/source parity and original HEAD/index/unrelated files.

## Rulings and evidence

- Native worktree tool is unavailable for this thread's C:/Dev root. Used git worktree in the explicitly named product repository, then overlaid tracked/untracked dirty source without resets or commits. BASELINE.json records 1089 source hashes and original HEAD/index/status.
- Standard bootstrap still fails on Windows fcntl; harness status reports missing command. This pre-existing limitation is recorded without changing unrelated code. Existing 5 beginner UX tests pass in the isolated snapshot.

- Review findings addressed with separate RED/GREEN: distinguish scope INCONCLUSIVE, qualify expanded headers, and use sealed facts for folded process status. Fresh focused 21 tests passed; independent final review reports no remaining blockers. One in-progress broad run was stopped before the final review fix and retained as DESKTOP_REVIEW_INTERRUPTED.txt.
