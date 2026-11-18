# Internal Agent Questions and Handoffs

Goal: Enable bounded, useful coordination inside the existing approved plan without external Reason, additional Provider turns, permission changes or knowledge promotion.
Approved scope: user's 2026-10-25 instruction and preceding internal-collaboration recommendation. Reuse existing isolation and execute inline with Superpowers/TDD; independent integrity review before integration. No commit/push.

Design decisions (implementation choices):
- One host-owned team tool with context/ask/inbox/reply operations, available only to currently running composed assignments. No renderer endpoint, shell execution, remote connection, session spawning or wake-up.
- context provides current plan participants and bound dependency results. A question to a completed dependency returns HOST_RECORDED_RESULT, explicitly distinct from a new AI answer. A question to another active assignment queues; that assignment reads/replies via the same tool in its existing turn. No hidden real-time delivery promise or forced model polling.
- Host derives all identity from current Worker/run/approved plan. Strict project, plan version/hash, task/session/run, active status and grant checks on every operation; peer data never authorizes actions or changes verification. Reject self/foreign/unstarted targets. Match reply to exact question and recipient run. Retain canceled/stale history without re-delivering after retry/restart.
- Bound question 2,000 chars, answer 4,000; at most 12 questions per plan, 2 outstanding per sender, 5-minute TTL. Semantic duplicate asks and exact duplicate answers are idempotent. Cyclic outstanding waits rejected. No busy waiting or task-graph changes.
- Structured handoff receipts bind source task/session/run/result hash to receiving run after successful dispatch. Existing source/result content stays intact. No hidden acceptance/check command exposure. Knowledge remains behind existing Gateway; team messages aren't automatically promoted.
- Codex: official experimental dynamic tool on new composed threads; restored definitions on resumed new-version threads. Claude: existing SDK in-process MCP tool, narrowly allowed coordination tool only; ordinary tool approvals unchanged. Existing/direct sessions remain usable, collaboration calls without current host scope fail closed. No global configuration writes or dependencies installed.
- UI: concise observed question/answer/context/handoff counts on relevant team cards, folded history with clear source/state. Do not render model-generated approval or successful verification as host authority.

Tasks and verification:
- [x] 1. RED broker tests: live Q/A, completed recorded context, no additional dispatch, foreign identity/run/grant, duplicate/cyclic/bounded/expired messages, retry/restart, stale results and safe handoffs. Implement local-team-coordination.cjs and integrate existing Composition/Runtime.
- [x] 2. RED transport tests: real local fake Codex process dynamic tools, Worker IPC lifecycle and Claude SDK MCP in-memory call (no model). Implement shared tool definition/bridge and existing Provider adapters.
- [x] 3. RED UI/SQLite tests: truthful, escaped, folded, run-bound cooperation records and optional state reopen. Implement current Friendly Team UI only.
- [x] 4. Targeted tests, independent security/data-integrity review, fix findings, full Desktop and related Python regression.
- [x] 5. Separate beta.17 Windows package; synthetic workflow Q/A and handoff, 18 size/theme/Electron zoom cases, visual screenshots, SQLite restart, source/vault preservation. No real Provider invocation.
- [x] 6. Baseline-guard minimal integration, package/source parity, roadmap and report, existing HEAD/index/worktrees/dirty changes preserved.

Review focus: persisted dynamic tools after a direct resume; pending tool calls during stop/storage failure; late or duplicate replies; source result changed by rework; same-project other-plan leakage; verification/PASS metadata not accepted from peers; no new model wake/usage budget path.
