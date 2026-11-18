# Scheduled repeats: review, reasons, bounded inputs and archive

Work date: 2026-11-18. Base: `986c660c0230c49626ae50178babbc925d7bebc2`.
Scope: the four user-approved schedule improvements. Personal features remain
free. No real Provider calls, new project allowances, installation replacement,
payment, build, deployment or user-data migration.

## User behavior

1. Any schedule setting edit clears its preview and consent immediately. A late
   preview or file-picker response cannot revive a superseded draft. The user
   reviews the latest time/count/scope before saving.
2. Paused, skipped, expired and failed-check records explain what happened and
   the next action. Unknown old error strings are preserved in storage but are
   not exposed as trusted UI guidance. Missing evidence never becomes success.
3. The optional **Select recurring CSV inputs** button uses a native picker.
   It accepts existing exact files inside a Git project, not a folder watch or
   wildcard. Only values in those selected files may change between occurrences.
4. Pause an active schedule before archiving it. Completed schedules can be
   archived directly. History and linked plans remain; restoration yields PAUSED
   or FINISHED when all attempts were used. It never resumes automatically.

## Safety and compatibility

The original default still stops when project files change. Selected CSV mode
is opt-in, maximum eight files, 2MiB each and 8MiB total. It reuses the local
Python CSV parser: encoding, ordered headers and inferred column types are pinned.
No CSV bytes go into schedule records or quote responses. Selection tokens are
host-issued, short-lived and bound to project/method; renderer-provided paths,
grants, stamps, code or execution contexts cannot be accepted as authority.

Source and files are read with bounded, link-aware checks. Selected paths cannot
be ignored, protected, writable under the approved change scope, or referenced by
the check command. Every other tracked/untracked file must match HEAD and allowed
ignored files must be absent; this prevents approving a dirty source but running
an older HEAD checkout. Non-Git selected-input scheduling is deliberately refused.
The existing non-Git/default scheduling path is preserved.

Each occurrence reserves durably before starting. The current full repeat stamp,
input hashes and complete source fingerprint are approval-bound. Current input
copies are staged into a managed worktree before scope/provenance baselines.
Before dispatch, including after the final persistence await, source fingerprints
and both original/copied bytes must match. Changed files stop the occurrence;
there is no implicit requote, retry or broader grant. Checks and actual current
evidence still decide whether a result is verified. This is application-level
validation, not a new OS sandbox or permission grant.

Archive requires terminal occurrence status, reciprocal plan binding and no live
or uncertain execution/verifier operation. Actions are revision-bound. Limits
are 20 nonarchived records and 200 records in total, enforced in host and SQLite
validation. New fields are optional for old records and closed-schema when used.
No history, source file, result file or tool is deleted to free schedule capacity.

## Verification record

Evidence directory outside the repository:
`C:/Dev/.artifacts/voruvi-schedule-improvements-20261118/`.

- `p1-red.log`: stale preview reproduced before the fix.
- `p1-green.log`: immediate invalidation and stale-response regression.
- `p3-targeted.log` / `p3-diagnostic.log`: managed-worktree projection mismatch
  detected during development; fixed by checking durable READY state as well as
  live Git ownership instead of assuming the projected worktree has a status.
- `schedules-final.log` and `head-boundary-final.log`: current data across occurrences, independent checks,
  schema/rule/path/link/scope rejection, and final-persistence mutation guard.
- `desktop-full.log`: full desktop regression; repeated runs are not added to
  distinct test counts.
- `python-final.log`: engine/storage/composition/checks/bundle regression.
- `native-visual.log` and `native-visual/native-results.json`: actual Electron,
  trusted IPC, copied Python runtime, SQLite, local checks, restart and archive
  with synthetic planning/workers. These are not real AI quality/cost tests.

Native screen matrix: English/Korean, light/dark, 1440×900 at 100%, 1024×768 at
100% and 150%. Browser regressions additionally cover 683×512. Captures are
visually inspected; page errors, overflow, untranslated schedule copy, consent,
fresh CSV copies, unchanged project grants and restart behavior are asserted.

Real Provider E2E: NOT_RUN by instruction. Installation/upgrade and packaging:
NOT_RUN; existing installation and profile are preserved. Python's existing POSIX
symlink test is platform-skipped on Windows; its result is not reported as PASS.
Company bootstrap/harness remain unavailable in this worktree (no active session
and missing goals table); no operational DB was initialized to bypass them.

## Final verification and review

- Full desktop command: `node --test --test-concurrency=2 desktop/tests/*.test.cjs`:
  **982 PASS, 0 FAIL, 0 SKIP**. After review hardening, the complete schedule subset
  was rerun: **25 PASS, 0 FAIL, 0 SKIP**, including one additional boundary case
  beyond the full-suite run. These overlapping counts must not be added.
- The final strengthened HEAD-boundary case was independently rerun: **1 PASS**;
  dirty nonselected tracked files, untracked files, allowed ignored inputs are
  refused, while a newly selected untracked CSV is copied correctly. This is a
  rerun of the same case, not an additional distinct test.
- Python engine/storage/composition/checks/connections/brain/preferences/wiki/
  dynamic-agent/bundle and CSV suite: **131 PASS, 0 FAIL, 1 platform SKIP** out of
  132. The skip is the existing POSIX symlink boundary on Windows. No assertion
  or test was removed or weakened to obtain a passing result.
- Actual Electron/IPC/Python/SQLite synthetic E2E: PASS, 12 screen configurations,
  two synthetic dispatches, zero after restart, updated CSV copied, unchanged
  original/grant, archive persisted and restored paused, zero page errors.
- Independent HIGH-risk reviewer rechecked snapshot/HEAD parity, pre-dispatch
  fingerprint binding, archive liveness/revisions/capacity, and found no remaining
  blocking or important issue. Review reruns are not included in the counts above.
  Multiple independent worktrees are seeded by the common binding path; a full
  multi-workspace synthetic E2E is additional regression coverage still desirable.
- Screenshot checks wait for actual viewport/zoom/font/layout settlement before
  measuring overflow. Electron captures follow compositor refresh so high-DPI
  zoom does not produce a misleading cropped Playwright-only image.

Git upload is limited to reviewed source/tests/documentation, to the existing
private desktop repository. Evidence/profile/database/CSV fixtures live outside
tracked source and are not uploaded. No website or other project is changed.
