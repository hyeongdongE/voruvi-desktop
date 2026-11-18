# Agent-grouped activity disclosure implementation plan

Goal: one closed work-history line above the real final response; opening it reveals each assigned AI profile with its own run-bound activity.
Architecture: reuse Local conversations execution projection and Friendly Team identity; render persisted messages, logs, content-free tool diagnostics and attributed Q/A/handoffs without changing execution or storage.
Constraints: no real Provider calls, permission changes, data migration, commit/push or main-install replacement. Literal source text stays accessible and escaped. Tool completion never implies independent verification PASS.

- [x] RED: final response selection, parallel/failed/live fallback, per-Agent profile and strict run/project binding, old-run history, unique cooperation, multiline step expansion.
- [x] Implement renderer helpers in local-workflow.js, owner/run filters in local-team.js and minimal styles. One outer closed process disclosure contains per-Agent history and existing verification/Evidence details, followed by the primary response. A unique completed sink covering all roles can provide the final response; otherwise label the latest recorded response and do not invent a synthesis.
- [x] Targeted/browser checks, full Desktop regression, separate Windows beta.22 size/theme/zoom and keyboard/SQLite restart checks. Synthetic Workers only.
- [x] Independent attribution review, baseline-guarded minimal product integration, package parity and roadmap/report.

Review focus: equal/missing timestamps cannot invent chronology; failed/active work cannot appear verified; stale or foreign logs cannot leak into another Agent; old retry messages must remain reachable; disclosure state must survive refresh while new turns start closed.
