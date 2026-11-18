# Schedule usability and bounded changing inputs

**Goal:** Correct stale preview, explain schedule outcomes, support explicitly
selected changing CSV inputs, and archive completed schedules without losing data.

**Architecture:** Extend the existing scheduler, repeat preparation and strict
optional SQLite record fields. Keep per-run full source stamps, current project
grants, independent verification, occurrence reservation and approval binding.
Reuse the existing Python CSV parser through a bounded internal inspection call.
No new Provider/runtime/framework, new access grant, payment, deployment or build.

User authorized implementing recommendations 1–4 and Git upload after verification.
Default strict-file schedules remain unchanged. Only exact selected CSV data may
vary: no new path, missing file, header change, script/config/role/check/grant
change, ignored file or path/link escape is implicitly accepted. Mutable inputs
cannot be writable under the saved change scope. Sources and histories persist.
Input-enabled schedules require a Git project root: nonselected tracked and
untracked files must match HEAD, and allowed ignored files must be absent. Each
occurrence binds current CSV hashes and the complete source fingerprint into the
existing approval. Exact input copies are staged into a fresh managed worktree
before verification baselines. Both source and copy are checked before dispatch,
including after the final state write. Non-Git/default strict schedules retain
their existing behavior; arbitrary changing data formats are not enabled.

## Sequential implementation and acceptance

- [x] 1. Reproduce stale time/count preview and stale asynchronous response; reset
  preview/consent immediately, retain draft/focus, require fresh review. Browser
  regression in English/Korean; no AI or permission call.
- [x] 2. Persist bounded reason codes and show the reason and next action for
  paused, missed, expired, changed-input and failed-check outcomes. Preserve old
  records and unknown reasons; never invent a successful run. Test each reason.
- [x] 3. Native selection of existing CSV paths, local parser schema inspection,
  stable configuration stamp and per-run fresh full stamp. Existing saved method,
  allowance, roles, protected checks and allowed writes remain pinned. Test new
  row values across runs, changed headers/code/grants, mutation during preview,
  link/path/ignored/writable inputs, restart, output checks and zero real calls.
- [x] 4. Archive stopped/completed records with their original evidence; do not
  archive any executing/uncertain plan. Restore paused, count only nonarchived
  records toward 20, keep a bounded 200-record store. Test CAS/replay/concurrency,
  actual SQLite reopen, and browser archive/restore with history retained.
- [x] Final: independent security/data review, appropriate full regression,
  isolated native Electron synthetic E2E, final diff, docs/evidence, explicit-path
  commit and fast-forward private Git upload. No main installation/user profile
  replacement. Source bootstrap remains unavailable (no Company session/goals
  schema); do not initialize operational state to bypass that existing condition.

Evidence directory: `C:/Dev/.artifacts/voruvi-schedule-improvements-20261118/`.
