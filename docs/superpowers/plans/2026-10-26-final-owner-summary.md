# Final owner synthesis and independent verification implementation plan

Goal: the last existing teammate consolidates the full workflow result, and the application attaches only its real independent verification state. Agent history stays closed.
Architecture: optional sealed reporting metadata on NEW seamless workflows; choose an existing terminal role and seal data-only source/wait edges to all other roles before approval. No extra Agent or Provider request. A strict bounded/versioned result envelope carries user-facing summary, per-source changes and remaining limitations, never verification authority. A shared pure helper supports host instruction/schema and renderer selection. Old approved/manual plans stay unchanged and use explicit legacy fallback.
Scope: original data, permissions, Registry, Evidence, SQLite and direct sessions remain. No Provider call, commit/push, main-install or website change. Work in a copy of the current dirty beta22 source, preserving prior releases; HEAD-only worktree would omit the product's uncommitted implementation.

- [x] RED: terminal-role ordering/current allowance/sealed reporting, complete bounded handoff, strict report parsing and run binding, host Evidence freshness and PASS/FAIL/UNKNOWN, fake-Worker initial/rework/malformed flows without an extra dispatch.
- [x] Implement pure final-report helper + asset, new seamless reporting policy and formatting prompt (including existing bounded rework), renderer final answer with outcome/changes/real verification/remaining. Closed Agent history retains raw output. Do not invent missing final reports or promote Provider PASS claims.
- [x] Targeted and proportional full Desktop/Python local-state regression; real SQLite and separate Windows beta.23 closed/open size/theme/zoom, actual host command PASS and FAIL using synthetic Workers only.
- [x] Independent integrity review; baseline-guarded integration, package parity, preservation and roadmap/report.

Rulings:
- New seamless workflows only: legacy approvals/manual parallel execution cannot be reinterpreted or rescheduled. Editing an unapproved new workflow recalculates its reporting role; adding data-only source edges is visible and sealed before execution.
- Final reporter is an existing terminal role. It waits for earlier roles under the normal Verification/handoff policy; failed predecessors do not trigger an unapproved new summarizer call.
- This may serialize the final existing role, trading some parallelism for a consolidated response without another Provider request. Other independent roles can still run in parallel.
- Reporter text is an AI claim, never independent evidence. The app independently displays configured check results, source freshness and unconfigured scope limitations. No 'verified' field is accepted from the report.
- Malformed or missing envelopes use an honest incomplete-report fallback plus real host status, with raw text preserved in the closed process and no automatic model retry.
- Reports on resumed/reworked runs must match current plan/version/task/session/run; archived reports remain in history and cannot become current.
