# Provider usage connection

Scope: preserve current dirty Windows source, profiles and installations. No models, commits, pushes, UI changes or Knowledge Lifecycle changes.

1. Snapshot current source/Git and consistent user SQLite backup (done in task work/p28-usage).
2. RED synthetic contract and Runtime tests for cumulative snapshots, cache semantics, missing values, exact run/session/task attribution and resume/restart.
3. Add a small normalization/reduction helper to existing adapters and Runtime. Reuse generic worker IPC and nested session JSON persistence. UNKNOWN is explicit; never infer zero from missing data. Store configured model separately from actual reported model. Claude CLI version gates session-vs-query accumulation. Cost is SDK API-equivalent estimate only, never subscription billing.
4. Targeted tests, full Desktop regressions, existing Python boundary suite and native Electron/SQLite synthetic restart proof. Keep prior installed binaries unchanged.
5. Independent data-integrity review, final diff/preservation audit and concise evidence report. Actual Provider E2E remains NOT_RUN.

Completion: only allowlisted scalar telemetry persists, cumulative repeats do not add, late owned-run usage cannot alter terminal status, missing telemetry leaves execution working, no unrelated source changes or original-data changes.
