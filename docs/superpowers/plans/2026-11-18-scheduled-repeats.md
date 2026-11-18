# Scheduled verified repeats

**Goal:** Daily/weekly automatic repetitions of an already independently verified saved method, with explicit bounded schedule consent and existing authority intact.

**Architecture:** A small coordinator over LocalRepeat and LocalComposition, stored as an optional `schedules` list in the existing revision-CAS SQLite state. A separate scheduler queue reserves each occurrence durably before start; occurrence-plan linkage is attached inside `workflow` before the existing approval hash/persist. No second execution engine or OS scheduler.

**Settled constraints:** Free access. Preserve dirty worktree, existing sessions/data/installations and grants. No real Provider call, credentials, commit/push, cloud service or installation. Existing Company bootstrap/status errors (no active session / missing goals table) are not repaired by initializing operational databases.

## Design rulings

- Only verified saved methods with current source/project allowance and no FULL_ACCESS source qualify. Existing methods/manual repeats remain unchanged.
- User previews a host-owned quote, then explicitly agrees to automatic external AI execution. Limit to 1–30 occurrences and 30 days, with per-occurrence existing host-dispatch limits. These are not currency/token spending limits; external provider charges may apply.
- Pin the exact prepared stamp (including current files, source, grant, checks and manifests). Any change pauses the schedule; do not silently accept new inputs or permission changes. Mutable-input scheduled automation needs a future separately approved input contract.
- Daily/weekly local wall-clock time, pinned host time zone. A host zone change pauses execution. DST gap uses Date's next valid local time; repeated hour runs once. App must remain running (optional existing tray setting); no automatic background opt-in, boot registration or catch-up after sleep/offline.
- Missed/busy slots advance without dispatch. RESERVED/RUNNING on restart become ATTENTION and never automatically retry. Failed/unverified/DRAFT outcomes pause. Pause affects future occurrences; use the existing task Stop to stop a dispatched run.
- Records are bounded; stop scheduling before the existing 200-plan storage cap. Never delete history to make room.
- IPC accepts configuration/quote/current revision only; clients cannot supply permissions, stamps, grants or execution metadata.

## Tasks

- [x] RED: calendar/consent/budget/idempotency/recovery unit cases; strict persistence cases.
- [x] Implement coordinator, optional persistence validation and runtime lifecycle/approval-bound dispatch integration; verify unit and synthetic runtime cases.
- [x] Connect current saved-method UI, preview/consent, next run, pause/resume and history in English/Korean; verify no implicit dispatch/grant.
- [x] Verify actual SQLite reopening and isolated Electron UI with Provider transport forbidden; review key screens.
- [x] Run relevant regressions, independent security review, final diff and evidence record.

Independent design review identified and incorporated: uiStartId alone is not authority or deduplication; bind schedule metadata inside workflow before approval; reject FULL_ACCESS sources; separate queue; strict optional SQLite schema; uncertain recovery; bounded plan capacity.

## Implementation and verification results

Status: the bounded app-local scheduler is implemented and locally verified.
Real Provider execution and installed-package scheduling are NOT_RUN.

Implemented `desktop/local-schedules.cjs`, optional strict `schedules` state in
`desktop_engine/service.py`, runtime lifecycle and approval-bound composition
hooks, exact IPC/asset allowlists, and a bilingual saved-method scheduling panel.
No new execution engine, Provider adapter, permission grant, paid gate, dependency
or database migration was introduced. Existing records without `schedules` remain
valid. Schedule consent has its own immutable version and confirmation timestamp.

Independent review fixes: reject surviving previous processes across projects and
overlapping workspaces; require reciprocal occurrence/plan/approval/consent binding
before accepting completion; restore exactly one scheduler timer if shutdown is
cancelled because an AI process could not be stopped. Fresh independent recheck
reported no remaining material findings (14 schedule unit/integration/security
PASS and 12 persistence PASS; browser dependency unavailable to that reviewer).

Fresh test commands and results (overlapping runs are not added together):

| Check | Result | Scope |
| --- | --- | --- |
| `node --test --test-concurrency=2 desktop/tests/*.test.cjs` | 970 PASS, 3 FAIL, 1 SKIP / 974 cases | Broad desktop run; failures detailed below |
| Final targeted Node run: schedules unit/security/browser, local-runtime, security, local-permissions, permission-protocol, free-first-use-browser | 69 PASS, 0 FAIL/SKIP | Current final source |
| `node --test desktop/tests/schedules-integration.test.cjs` | 3 PASS, 0 FAIL/SKIP | Actual repeat preparation/files/independent Python checks, synthetic workers; persistence fixture plus separate real SQLite tests |
| `python -m unittest tests.test_desktop_local_state tests.test_desktop_engine tests.test_desktop_verification tests.test_desktop_preferences tests.test_desktop_composition tests.test_desktop_dynamic_agents tests.test_desktop_brain tests.test_desktop_bundle` | 119 PASS, 1 SKIP / 120 cases | Windows excludes the explicitly POSIX-only symlink case |
| Final `python -m unittest tests.test_desktop_local_state` | 12 PASS | Strict consent/schema validation, atomic rejection and actual SQLite reopen |
| Icon test rerun with bundled `ICON_SHARP_MODULE` | 1 PASS | Resolves the broad desktop run's missing optional rasterizer SKIP |
| `node desktop/tests/native_schedules.cjs` | PASS | Real Electron/IPC/SQLite/Python checks with synthetic planning and protocol-shaped workers; **not real-model validation** |

The native harness uses a private synthetic project and profile. It verifies
preview without dispatch, explicit consent, real IPC save/pause/resume, one due
occurrence despite concurrent ticks, independent check completion, unchanged
source/grant, SQLite restart and zero dispatch on restart. Matrix: English/Korean,
light/dark, 1440×900 at 100%, 1024×768 at 100% and 150% (12 combinations).
No horizontal page overflow, missing English schedule labels or default checked
consent. Visually reviewed small English/light and Korean/dark captures; replaced
the nested scheduler scroll with normal page scrolling and retained field focus.

### Existing broad-suite failures remain separate

Three pre-existing approval-attention tests fail unchanged before and after this
feature: two in `desktop-refinement-browser.test.cjs` (old item-count expectations)
and one in `refinement.test.cjs` (expects the old `local-approval-open` action;
current sidebar uses `local-attention-open`). Current rerun and a staged pre-task
renderer snapshot both yield 10 PASS / the same 3 FAIL. Tests were not deleted or
weakened, and the existing sidebar implementation was not modified. The whole
desktop suite therefore was **not all-green at that point**. The subsequent
reconciliation kept the current consolidated attention UX and approval checks,
updated the test contracts and render-readiness barriers, and verified the full
desktop suite at **974 PASS / 0 FAIL / 0 SKIP**. See
`docs/development/APPROVAL_ATTENTION_REGRESSION.md` for the final evidence.

Evidence directory: `C:/Dev/.artifacts/voruvi-schedules-20261118/`. Contains
pre-edit source copies, task-only diff, broad/targeted logs, pre-task comparison,
native-results.json, screenshots and final-evidence.json. HEAD unchanged at
`04a5c43031ae2b12f01b42e6a68204b60f2d014f`; no commit, push, installation,
packaging or real Provider call. User projects/profile/permissions and prior dirty
worktree changes are preserved. Bootstrap (`no active company session`) and
harness status (`no such table: goals`) remain pre-existing local-session issues;
no operational database was initialized to bypass them.

Next scope: reconcile the three existing attention tests against the intended
approval UX (subsequently reconciled in
`docs/development/APPROVAL_ATTENTION_REGRESSION.md`); a separate future contract is required for scheduled mutable inputs.
Do not silently relax the exact-fingerprint guard to accept changing files.
