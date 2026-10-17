# Beginner-first desktop UX contract (0.2.0 development)

The user-approved beginner-first requirements refine the original Claude Design. Existing typography, indigo/gray tokens, 232/64 Sidebar, 52 TopBar and 360/480 Drawer remain the reference. This is an installed Electron application with the existing bundled engine, not a new website or backend.

## Information architecture

| Depth | User questions | Actual presentation |
|---|---|---|
| Basic (default every launch) | What can I ask? What is happening? What should I do? Where are my files? Is completion verified? | Natural-language composer, exact saved draft continuation, observed current stage, no AI invocation/assignment if absent, next action, local storage and incomplete completion |
| Details | Which materials, helper, changes, permissions and costs? | Real local references, explicit missing helper-selection contract, actual server records, storage categories, unknown fees and file-opening authority |
| Expert | Which exact version, authority and evidence? | Original Contract/Task/Claim/run references available in existing DTO, exact Commit/hash/version/source IDs, raw Evidence and Gate/protection diagnostics |

Depth is session-local presentation, never an authorization or a change to source data. Supported previous settings and diagnostic actions remain reachable in Expert. No Workspace/Project creation, manual Agent selection, Git setup or Obsidian installation is required for local draft/knowledge use.

## Current and intended first-use flow

Current local: launch -> home -> natural-language request -> optional explicit file selection/import consent -> exact saved request and criteria -> existing parser outline -> explicit AI execution unavailable notice. Decline leaves originals and request intact. Import records a local Raw copy and Candidate; it is not Context authorization, an AI output or Company Evidence.

Current disposable development Company flow: explicit development-only account exchange -> existing Project -> review request content/destination/optional parent -> create Contract -> review exact version and upper bounds -> approve range -> separately review TEST request -> existing Authority/Claim/Dispatcher -> actual Evidence -> incomplete Result with independent Review missing and Gate DENY. Each Company mutation is separately deliberate; no external Provider is called.

Intended production flow: launch -> real AI Supervisor login -> only needed approved AI connections -> natural request -> actual recommended plan and scoped permission -> execution -> actual files/results and evidence. Real login, official Provider/entitlements, native Runner isolation and verified helper selection contracts are **BLOCKED/UNSUPPORTED**, not simulated steps of this release.

## User terminology and original state

| Internal | User-facing name | Contract retained |
|---|---|---|
| Task / Run | 작업 | Exact Task/Project/run references; original canonical state |
| Agent Registry | AI 도우미 | Verified version/signature/capability and actual assignment required |
| Repository | 프로젝트 파일 | Existing source/write scope; no home-directory blanket grant |
| Knowledge / Second Brain | 내 지식 | Raw/Candidate/Canonical, version/hash/provenance, no auto promotion |
| Context Package | AI가 참고한 자료 | Existing exact scoped Context; local draft references never implicitly bind |
| Evidence | 검증 근거 | Original evidence_refs IDs/hash/status/producer; Raw receipt is separate |
| Gate | 완료 검증 | Original affirmative/negative/unknown judgment; not inferred from Test PASS |
| Approval | 사용자 확인 | Before-execution exact scope; independent of result approval |
| Artifact | 결과물 | Actual file/reference only; native opening requires a separate scoped API |

`SupervisorExperience.stateSummary` reads error, task.canonical_state, verification.execution_state/status and assurance. Error/outcome unknown and STALE/revoked/cancelled/failed/blocked have priority over old successful tests. BLOCKED retains the actual server reason. Test PASS with denied/unknown Gate or incomplete Review/Completion stays incomplete. Actual canonical COMPLETED plus current Test/Review/Completion PASS and Gate true is the only affirmative completion projection. Unknown states remain unknown and never recommend blind repeated execution. No artificial phases or percentages are produced.

## Dynamic AI helper selection

Actual existing source: capability.judge -> Store.usable/AgentManifest.is_usable -> team.compose -> permission.decide. Names and unverified catalog entries are not usable agents. The current desktop/Company Task DTO does not carry this scoped recommendation/assignment or expiry/provenance. Therefore the current helper card displays no selected AI, explains why, and disables manual selection. TEST Harness records and provider labels are not treated as AI assignments.

Required future read projection (proposal, not an implemented route): goal and server-owned Project facts -> deterministic capability plan -> verified usable manifests -> composed seats, selection/non-selection reasons, minimal allowed/withheld/human tools, source versions/signatures, Provider and entitlement availability, exact plan hash and expiry. A recommendation is explicitly not scheduled/assigned/approved. Runtime assignment requires separate Authority/Claim/liveness. A website Marketplace must use the same Registry source rather than duplicate lists. Dynamic rendering should iterate returned seat records and use a safe unknown-capability label; adding a manifest must not require hardcoded role lanes. No planner preview may call runner.run, a Provider, Registry writes or baseline tests.

## Permission and file/data behavior

Every import and Company draft/approve/request/cancel review answers eight questions: requester, materials, action, modifications/deletion, transfer destination, costs, scope/expiry, decline outcome. Import targets only exact chosen bytes with the existing ten-minute ticket, no source changes/deletion, no external transfer and no paid AI use.

Company explicitly transfers actual content/criteria or task/version/limit fields by HTTP to the isolated local WSL Fixture. It separately states that no real Provider/AI service receives content. Review shows human project/task/public account, any parent linkage and expandable exact IDs/Contract revision/Commit/auth generation. A new draft has no new Contract version yet; its parent version is not mislabeled as the new version. Upper limits remain integer micros with currency/observed charges unknown; no fake money conversion.

Review snapshots bind action, Project, Task, parent through current detail, Contract/revision/Commit, draft body, exact budgets, public session, local auth-generation and project-sequence. Confirm consumes the review before awaiting. Authentication changes, errors, Task/Project selection/refresh or changed content invalidate it. Close/Escape performs no mutation, focuses the initiating control and preserves the draft. Keyboard focus starts on decline and remains inside the dialog. A successful scope approval does not start execution or approve results. Unknown execution never auto-replays.

Project data categories: project files (no native directory authority yet), local chosen reference copies, my knowledge candidates/adopted notes, generated work results (absent unless actually returned), task history/changes (server records). Source content opens through existing knowledge.read. Raw receipt export uses an OS save dialog. Actual result-file opening and before/after diffs remain unavailable because the current DTO/broker does not grant those paths; no generic shell/path opener was added.

## Error and refresh behavior

401 login needed; 403 permission missing; 503 server unavailable; network/outcome unknown first reads current state; STALE source/version changed; unreviewed/denied completion remains unfinished. Exact drafts survive these states and restart. The original historical intermittent 401 remains NOT_REPRODUCED.

A fresh real-browser regression exposed a separate old GUI race: both Runner read completion and Task Context rendering could replace a focused pairing form. renderRunners now preserves the active pairing form only with the identical Project/revision/pairing availability and !busy. A changed subject resets consent. Failed reads preserve the public request and last valid data, withdraw consent, disable commands and mark unknown; checkbox changes and direct runnerCommand cannot bypass unknown. Fresh successful read forces renewed review. Existing server session/CSRF/user/revision validation is unchanged.

## Automated acceptance versus usability research

| Beginner task | Automated check | Remaining product/research gap |
|---|---|---|
| First request | Plain composer, actual save/parser, exact restart restoration | Actual AI execution unavailable |
| Understand AI work | Observed stage, absent helper explained, TEST not LIVE | User comprehension not measured |
| See selected helper and why | Empty/unavailable state without invented identity | Scoped Registry/assignment projection missing |
| Permit or decline files | Eight facts, explicit selection/consent, decline zero ingest, byte-change denial | Real participant comprehension not measured |
| Find modified files | Original unchanged explained; actual server records only | Native write/diff authority missing |
| Open generated result | Real result/Evidence display, disabled missing file-opening contract | Native artifact path/open API missing |
| Understand blocked completion | Plain reason, Test/Review/Gate separation, all depths | Real participant comprehension not measured |
| Resume safely | Draft restoration, 401/403/network no replay, exact-subject invalidation | Historical intermittent 401 unreproduced |

Recruit actual AI/development beginners for moderated tasks; ask them to explain data location, transfer recipient, next action and completion state before proceeding. Record completion, assistance, errors and consent understanding without inventing results. **Participant count 0; usability study NOT_RUN.** Chromium/installed automation is engineering verification only. Clean-new-Windows and additional OS DPI NOT_RUN. Full T4 NOT_RUN.

## Trust and release boundary

SELF_INTEGRITY=TAMPERED; Task373 BLOCKED; Gate DENY; CredentialIsolation NOT_PROVEN; governed independent Review BLOCKED; product Provider LIVE0; fullT4 NOT_RUN; GitHub Export/Push BLOCKED. Engineering review is separate from governed Review. Original Pilot3/Principal Adoption8 excluded operational fixtures stay BLOCKED. No operating server/OS service/protected-source/baseline changes. Development installer remains unsigned; existing 0.1.0 artifact is retained separately.
