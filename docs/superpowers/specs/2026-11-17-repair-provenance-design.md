# Criterion lineage and single use repair control

User objective: strengthen the implemented provenance verification mechanism with a demonstrable technical benefit before preparing patent filing documents. Novelty, inventive step and patentability remain unestablished.

## Current limits

The controller distinguishes the task execution from the latest recorded workspace execution, records per-attempt file snapshots and host-check changes, invalidates stale evidence, and bounds rework. The global latest-writer classification is coarse. Rework awaits context preparation after verification and therefore needs a fresh state fence immediately before dispatch. A hash or an Agent identity alone does not prove the causal author of a file.

## Approved scope and implementation choice

Keep the existing permission, source-owner, verification and budget gates. Add a conservative, descriptive criterion-level lineage assessment when an approved change-scope criterion is configured. It compares existing attempt snapshots in recorded execution order and reports the observed interval associated with failed-check inputs. Direct file checks use the exact fixed contract path; command, review, manual, Git changed-file and unspecific checks conservatively depend on the whole workspace. No model-supplied dependency override is accepted. Missing intervals, fingerprint gaps, multiple relevant owners, host-check interval changes or an unobserved owner yield a review-needed diagnostic. This diagnostic never grants or denies dispatch and is not a complete causal chain or forensic attribution.

Ruling after independent review: do not activate a new authoritative per-path repair gate using the existing start-only source log. A full monotonic workspace/host interval journal is not yet available. Keep this increment diagnostic and keep the legacy source gate authoritative. This avoids adding a new setting or silently changing existing contract semantics. Promotion requires a separately hash-bound contract version and independent review.

Add a host-only, in-memory, single-use repair permit bound to the approved plan/contract, task and execution, verification record, failure signature, snapshot fingerprint and operation epoch. Persist its descriptive receipt but never restore its authority. Recheck approval, active processes, pinned tests, current snapshot and binding after context preparation and before dispatch. A changed basis blocks dispatch; it is not silently adopted. Preserve conservative budget reservations rather than claiming a cancelled request had no external cost. Never route to a different Agent under the old approval.

All existing contracts retain the legacy source-owner rule and gain the dispatch fence. Directly verified artifacts are re-read even when excluded by Git ignore rules. Existing successful verification semantics are not relaxed. No UI redesign, new settings, extra approvals for unchanged authorized work, Provider calls, remote transmission, dependency upgrade, installation change, commit or push.

## Observable acceptance

1. A direct failure on a file changed by the current attempt produces a traceable eligible diagnostic; unrelated later intervals may be identified but do not override the legacy owner gate.
2. Mixed, unknown, incomplete and host-modified inputs produce a review-needed diagnostic; arbitrary commands remain whole-workspace checks.
3. Editing files, changing approval, changing run/epoch or mutating pinned tests during awaited preparation prevents another worker launch.
4. A permit cannot be reused or revived after restart. Failed claims do not erase the existing evidence.
5. Existing verification/rework tests and relevant Python contract/evidence tests pass.
6. A deterministic comparison reports both safety holds and eligible cases, not a fictional AI accuracy or financial saving.

## Patent evidence boundary

The candidate is a concrete combination of failed-check dependency scope, observed change intervals, separated host-check effects and a state-bound one-use repair gate. Prior-art research must also examine provenance debugging, automated repair mapping, stale approval and execution fencing. Do not describe these generic components as inventions on their own. Final filing documents follow implementation and evidence, rather than assuming the implementation establishes patentability.

## Recheck increment Actual delivery integrity

On recomparison, US20260244749A1 claims 1 and 16, WO2026150383A2 claim 1 and arXiv 2610.27480 disclose substantial overlap with state-bound approval, one-use authority and dispatch rechecking. Product strengthening must not be presented as patentability proof.

Independent code review identified an actual missing binding: after a valid repair intent, Runtime awaits persistence and then constructs the child start message from mutable session and Provider fields. Bind the prepared repair text and source-role metadata into the original verification basis; capture the concrete delivered message, resolved permission, resume target, binary, mode and new run identity into a deep-frozen envelope before persistence. Seal its hash into the same process-local permit once, recheck live state against that envelope after persistence, then consume once and send exactly that captured message. Persist only hashes and descriptive status; do not add prompt duplication, secrets, new UI settings or approvals. Existing permissions, budget, legacy owner gate and diagnostic-only lineage remain unchanged.

Acceptance: permission/resume/binary substitution, internal repair-text replacement and source-role mutation launch no additional synthetic Worker; an unchanged approved repair still runs. Missing or substituted delivery seals cannot consume a permit and cannot revive after restart. Observed snapshot gaps remain outside forensic claims. Re-run related runtime, verification, permission, approval, renderer and persistence tests on final source.
