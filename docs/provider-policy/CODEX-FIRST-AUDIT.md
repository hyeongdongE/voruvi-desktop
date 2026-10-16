# Codex-first, Claude-scarce provider policy audit

Status: verified  
Company Session: `cs_1ee926f7be5b444f88a0bc8ab9e35f35`  
Baseline: `context-efficiency/v1` at `64bdf7b405100dc23adfbfbff3ca41d504eb7c5e`

## Executive summary

Classification: **Minimal changes required**.

The Shared Company Session already owned canonical requirements, decisions,
Evidence provenance, provider runs, checkpoints, handoffs, state-version
conflicts, and provider verification. The Supervisor already owned capability
selection, attempts, artifact/review lineage, permission narrowing, deterministic
Authority, and completion. The gaps were confined to execution policy: two
internal Claude defaults remained, roles had no provider-neutral execution
profiles, and cross-provider review had no explicit scarcity gate.

The change adds that policy without replacing the existing state, pipeline,
Evidence, Authority, Context Efficiency, Registry, or Test Planner abstractions.

## Provider-independent invariant audit

| Invariant | Status | Code Evidence | Change Required |
|---|---|---|---|
| I1 Task != Provider Session | PASS | `company_session/store.py`: `company_sessions` and `company_session_providers`; `bind_provider` rejects native id equal to Company Session id | None |
| I2 Role != Provider | PASS | `supervisor/provider_policy.py`: `Role`; `role_for_capabilities`; provider resolved later in `supervisor/providers.py` | Added semantic roles and boundary mapping |
| I3 Attempt != Task | PASS | `supervisor/pipeline.py`: `PipelineResult.goal`, `StageRun.attempt`; provider-policy E2E retries within the same result | None |
| I4 Checkpoint is Company-owned | PASS | `company_checkpoints` references Company Session and captures Git state; provider is provenance only | None |
| I5 Evidence is Provider-neutral | PASS | `add_evidence` accepts either supported provider under one provenance contract | None |
| I6 Gate/Authority is Company-owned | PASS | `supervisor/authority.py`, pipeline deterministic triggers, Shared Session completion-Evidence checks | None |
| I7 Provider Failure != Task Failure | PASS | recoverable `company_provider_runs`; pipeline retry/block behavior; Claude-unavailable and Codex-session-failure E2E | Added explicit route telemetry/tests |
| I8 Review != Claude | PASS | `quality.review` remains a Company capability; Codex internal review is default | Added independent-review gate |
| I9 HIGH != Claude | PASS | `route(INTERNAL_REVIEWER, HIGH)` selects Codex deep review | Added explicit policy/test |
| I10 Codex → Claude → Codex | PASS | deterministic reject/rework E2E plus live Claude REWORK_REQUIRED → Codex Evidence B/C/D → Claude APPROVE → Codex handoff acceptance | Parser/schema findings were fixed and independently re-reviewed |

## Policy boundary

AI Company owns `Risk`, `Role`, semantic `ExecutionProfile`, independent
verification decisions, Evidence fingerprinting, duplicate-review prevention,
and outcome metadata. The Codex provider boundary alone maps profiles to model
and reasoning details. Claude owns only its native session and execution details;
it does not own review semantics or completion Authority.

## Final routing policy

| Risk/path | Company roles | Provider/profile | Review | Claude |
|---|---|---|---|---|
| LOW | ROOT or WORKER | Codex `STANDARD_IMPLEMENTATION` | final diff/Evidence gate | 0 |
| NORMAL | ROOT/WORKER; optional EXPLORER | Codex standard; Explorer cheap/read-only | targeted + impact as required | 0 by default |
| HIGH | WORKER + INTERNAL_REVIEWER | Codex standard + deep/read-only | internal findings are preserved | 0 by default |
| HIGH + independent gate | above + INDEPENDENT_REVIEWER | Claude independent/read-only after Codex internal review | blind review; both finding sets merged | 1 per Evidence package |

Explicit `--provider claude` remains a rollback/compatibility override. It is not
an automatic fallback or a Company domain invariant.

## Codex execution profiles

The Company core stores semantic profiles only. `supervisor/providers.py`
resolves them at the runtime boundary:

- ROOT / WORKER → `STANDARD_IMPLEMENTATION` → GPT-5.6 Sol, medium.
- EXPLORER → `CHEAP_EXPLORATION` → GPT-5.6 Terra, medium, read-only.
- INTERNAL_REVIEWER → `DEEP_INTERNAL_REVIEW` → GPT-5.6 Sol, high, read-only.
- PLAN → `PLAN` → GPT-5.6 Sol, high.

Generic Worker routing never uses `CHEAP_EXPLORATION`, including LOW work.

## Claude scarcity and blind review

Claude is selected only when an `IndependentVerificationDecision` has both a
non-empty reason and an Evidence fingerprint. The CLI forces a team review path
and refuses the gate if no verified quality reviewer is available. The same
Company-owned review package is sent separately to Codex and Claude; Claude does
not receive Codex's conclusion. Findings and requirement judgments from both
reviews are merged conservatively. An effective fingerprint combines the
declared Evidence package with its current review package. Hash-only claim
markers persist in Supervisor-owned local state, so an unchanged package cannot
be reviewed twice across CLI rotation while changed rework Evidence can be
reviewed again. Invalid/provider-failed claims are released and dead pending
owners are recoverable.

Claude authentication, timeout, or availability failure remains `NOT_RUN` and
blocks required verification without changing Task identity to FAILED.

## Existing policy reused

- Capability-driven team composition and narrowest-agent selection.
- Provider-independent Artifact/Handoff versions and `stands_on` lineage.
- Deterministic Evidence, Authority, permission, write-scope, and completion
  controls.
- Context Planner, HOT/WARM/COLD projection, progressive expansion, read cache,
  Tool Output Broker, Test Planner, and Subagent/MCP ROI gates.
- Provider-neutral Shared Session checkpoints, state conflicts, and handoffs.

No new orchestration framework, database migration, Registry role taxonomy, or
Context Efficiency implementation was introduced.

## Telemetry

Per execution, `PolicyRuntime.records` stores metadata only: provider, role,
risk, semantic execution profile, read-only status, independent-verification
request/reason, Evidence fingerprint, provider status/session reference, review
type/result, provider-failure flag, context bytes, and tool-output bytes. It does
not persist source, diff, prompt, credentials, or raw private tool payloads.

## Verification status

- Targeted provider policy/runtime/E2E: 47 PASS.
- Focused Supervisor + Shared Session + Context Efficiency impact: 216 PASS.
- Deterministic Codex → Claude reject → Codex rework: PASS.
- Claude unavailable: PASS as NOT_RUN/blocked, not Task failure.
- Codex session failure: PASS with same Task and incremented attempt.
- Live Claude independent review: PASS after two real REWORK_REQUIRED rounds and
  Evidence-preserving Codex rework; final Evidence
  `ev_c37c4519d7fc4c3882c3163b022ce2f9`; its malformed Git payload was rejected
  and the corrected handoff was accepted before the N4 follow-up.
- Focused N4 re-review: PASS, Evidence
  `ev_f3647e7679e84306850e4dce60213094`, accepted final handoff
  `ho_9d604f24960644f0926b876c473a70ad`.
- Final post-rework stable-v1: 64 PASS in 2700.395s.
- Final post-rework full unittest discovery: 3592 PASS, 22 skipped in
  12933.399s. The prior baseline was 3557 PASS / 22 skipped; the increase is
  new coverage and no skip was added.

### Adversarial A1-A16 mapping

| Scenario | Verification |
|---|---|
| A1 LOW no Claude | `test_low_and_normal_are_codex_only` |
| A2 NORMAL no Claude | `test_low_and_normal_are_codex_only` |
| A3 HIGH without independent gate | `test_high_internal_review_only_completes_without_claude` |
| A4 required independent gate calls Claude | `test_explicit_quality_review_runs_internal_then_blind_claude` |
| A5 Claude reject then Codex rework | `test_claude_reject_then_codex_rework_preserves_lineage` |
| A6 Claude unavailable | `test_claude_unavailable_blocks_verification_not_company_task_identity` |
| A7 Codex session failure | `test_codex_session_failure_retries_same_task_and_keeps_prior_evidence` |
| A8 Authority after handoff | `test_handoff_cannot_delete_canonical_blocker` |
| A9 old Evidence not overwritten | implementation/review artifact versions `[1, 2]` in provider-policy E2E |
| A10 Evidence lineage | non-empty `stands_on` for both review versions |
| A11 Context Efficiency across handoff | Shared Session + Context Runtime/Planner focused suite |
| A12 Role not fixed to provider | `test_role_is_derived_from_capability_not_provider` |
| A13 Explorer mutation denied | `test_explorer_and_internal_reviewer_permissions_are_read_only` |
| A14 reviewer mutation denied | same test plus existing Registry separation tests |
| A15 Worker not cheap-downgraded | `test_generic_worker_is_never_downgraded_to_exploration` |
| A16 duplicate exploration dispatch | existing `test_one_agent_does_not_get_two_seats_for_the_same_artifact` and ROI duplicate-scope test |

## Known limitation

The current Supervisor pipeline has one Company `quality.review` artifact slot.
`PolicyRuntime` executes internal and independent reviewers separately and
conservatively combines their structured artifacts into that slot while retaining
per-provider execution records. A future need for independently queryable review
objects across many reviewer types may justify a canonical review table, but this
task did not add a database migration without demonstrated need.

The duplicate-review key still combines a caller-supplied Evidence fingerprint
with the materialized Company review package rather than resolving canonical
Evidence digests itself. Stale marker recovery is local-host/PID based and is
not a distributed lock. These do not weaken Company Evidence/Gate/Authority and
remain follow-up candidates if Supervisor execution becomes multi-host.
