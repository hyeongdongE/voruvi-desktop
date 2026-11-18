# Friendly AI Team implementation and evidence ledger

Binding spec: user's COMPLETE PRODUCTIZATION MASTER PROMPT, 2026-10-22. User explicitly requests inline autonomous implementation without interim design approval. Superpowers owns implementation; product-design is used for the small screen contract below. No commits. Effective dirty snapshot, not HEAD-only worktree, preserves the current product.

## Design and observable completion
Presentation-only identity module `desktop/renderer/local-team.js`, loaded before workflow/composition. Registry IDs map backend→Ari (개발 AI), frontend→Lumi (화면 개발 AI), test→Noa (테스트 AI), planner→Kai (기획 AI), writer→Ria (문서 AI). Other real Registry roles retain their role with an AI label, never invent capabilities. Repeated names get deterministic task-ID ordered suffixes; persisted task IDs, not array order/provider, control suffix. No new role, selection request, or name setting storage is necessary. Custom names are optional and deferred.

Existing workflow list becomes compact team cards. Name/AI role/provider/state/scope are visible. Details contain Registry/task/session/run/capability/actual result, files, selected reason, dependencies, usage and evidence links. UI summaries are labeled as such and never styled as model speech. Host verification remains its own section, never a fictitious Noa. Approval wait and timeout use persisted runtime state/reason; unobserved model/knowledge use is UNKNOWN. Existing stable AppID/icons remain untouched.

Knowledge retrieval is not inclusion: persist an exact run/selection/candidate receipt only after existing Gateway include returns confirmed candidate IDs. Dropped oversized contexts, failed writes, preview-only or legacy records cannot become 'used'. Recheck disabled/superseded/current revision before inclusion. No data migration/new DB/authority. Existing selective topic/scope/version policy and Workflow Memory comparison remain reused; only proven gaps receive fixes.

## Tasks
- [x] T1 RED/GREEN pure identity/card/status tests (duplicates/reordering/restart/unknown/provider/XSS/host verification); integrate default workflow, advanced view and session header; no Agent selection changes.
- [x] T2 RED/GREEN Gateway and LocalBrain exact inclusion receipt tests, stale/disabled/OFF exclusions; renderer per-team knowledge details. Existing memory tests remain required.
- [x] T3 reuse actual Electron synthetic worker/SQLite harness: single/multi/handoff/approval/timeout/check/rework/knowledge/restart. New screenshots at3sizes×2themes×3Electronzoom, actual OS DPI separately recorded. Actual Provider0.
- [x] T4 fresh relevant and proportional whole Desktop/Python regression; independent read-only reviewer. Integrate only guarded minimal diff into C:/Dev/AI-Supervisor; preserve HEAD/index/status/config/Worktrees.
- [x] T5 version beta.3 official staging/dir/NSIS build, new immutable candidate/hash/manifest; actual unpacked execution/icon. NSIS install/upgrade stays DEFERRED_BY_USER NOT_RUN.
- [x] T6 prepare technical-vs-friendly comprehension study5–8participants, consent/observation/retention/Plus criteria, website handoff. Review current membership and official Provider commercial docs, no sale/service deployment. Append detailed roadmap statuses and final report.

Review focus: false attribution of independent checks, same-role collisions, stale run/session knowledge, preview-only 'used', untrusted text XSS, timeout vs stop, snapshot integration concurrency. Baseline149Gitrows/1019files. ActualProviderbudget12/12; remaining0. No NSIS execution, external contact, website writes, authentication copying or new permissions. Installation/customer/paid-value gates remain partial regardless of synthetic PASS.

Rulings: approved spec settles card/name direction; no repeated design gate. Keep all evidence/run artifacts because no commit is allowed. User-owned scopes remain unchanged. T1/T2 share only plain persisted task/knowledge data, not an execution API.

Completion: owned Windows synthetic/runtime + replay evidence generated; independent review findings stale identity/actions, draft duplicate and opt-out races fixed by reproducible tests. Installed upgrade, Provider, external customers and payment are explicitly outside executed evidence. Runtime is reused, no new Agent engine. Optional custom names deferred as allowed by spec; unknown extra Registry roles keep a truthful generic AI label. No paid efficacy claim.
