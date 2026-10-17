# Dynamic Agent Registry 0.3.0

This is a local development implementation, not Marketplace publication or LIVE enablement.

## Reuse and identity

`registry.models.AgentManifest` remains the source of truth. Optional `runtime` contains provider requirements, platforms, availability, execution modes, adapter identifier, input/output JSON schemas, transfer declaration, integer USD micros bound and provenance. `agent_id` and exact `version` identify an Agent; Provider identifiers are separate and many Agents may require `TEST` or the same future Provider. No executable, module path or command from a Manifest is dynamically imported or run.

`runtime` enabled manifests bind their complete definition and verification (including packs, prompts, schemas, risk, cost and transfer) to the existing LOCAL HMAC. This prevents ordinary file edits from retaining verification. This is not a publisher signature, remote attestation or protection against an OS owner. Publisher signature remains NOT_IMPLEMENTED. Legacy manifests without runtime keep their existing verification semantics, but cannot pass Desktop execution admission.

## Deterministic selection

`supervisor.capability.judge(request_domain="desktop")` reuses existing repository rules and distinguishes known market-research/presentation requests. The vocabulary adds `research.market` and `presentation.create`; no Agent for either is fabricated. Existing trusted manifests lacking those capabilities yield explicit gaps. The rule parser is bounded keyword interpretation, not general natural-language intelligence. It does not make LIVE calls.

`supervisor.selection.resolve` filters actual manifests by local version-bound trust, platform, Provider availability, execution mode, availability, permission ceiling, required capability tools, risk, external transfer and known cost. Existing `supervisor.team.compose(minimize_agents=True)` computes minimum Agent cover, then narrows permissions/cost/identity deterministically. Existing `permission.decide` computes proposed execution tools. Missing input artifact contracts are gaps. A replacement constrains candidates; it cannot bypass admission.

Catalog size is at most 20, manifests at most 64 KiB, metadata at most 32 KiB; exact minimum cover caches trust/coverage and searches integer masks. These limits are development limits, not commercial scaling claims.

## Scope, persistence and consent

Server-owned Project catalog: `_workspace/agent-registry/<project_id>/*.json`, with a distinct local verification key. When absent, the read-only shipped seed is projected without verification claims. Existing Registry Store/CLI can register local manifests; registration clears verification. The Desktop exposes no arbitrary registry path, executable, Provider setup, registration or download API.

Authenticated scoped HTTP:

| HTTP | Desktop IPC | Purpose |
| --- | --- | --- |
| GET /api/verification/projects/{pid}/agents | company.agents | actual scoped catalog |
| POST /api/verification/projects/{pid}/agent-plan | company.plan | CSRF protected, no writes or claim |
| POST /api/verification/projects/{pid}/drafts | company.draft | existing idempotent command, optional exact agent_plan_hash + agent_replacements pair |
| GET /api/verification/projects/{pid}/tasks/{tid} | company.task | existing Task/verification/Evidence plus frozen agent_plan |
| existing approve/request/cancel routes | existing actions | unchanged exact Contract, Principal, budget and Authority boundaries |
| private stdio agents.list / plan.preview | same IPC | packaged native read-only seed / blocked local preview |

Plan hash includes request, required capabilities, exact selected IDs/versions/manifest hashes, reasons, schemas, steps/dependencies, permissions, cost/transfer, gaps, replacements, environment, whole catalog revision, Project, logical Company session, Principal and public operator session ID. Never a cookie/token. Save recomputes under the current authenticated session. A preview cannot cross reauthentication or Workspace scope.

Frozen plan is stored in existing SQLite Task validation JSON, already included by verification_contract.requirements_digest. Existing immutable Contract version/hash is the approved plan version. Company approval proof and budget consent bind that exact Contract. Agent/permission/version changes require a new Task revision and approval; no in-place update endpoint exists. `require_current` revalidates frozen selection before consent, request, atomic claim and Evidence admission. Existing receipts prevent duplicate Task/commands; no automatic mutation retry.

## Execution and UX truth

Default native Windows has no verified Provider/runner/isolation. It reads the 16 shipped real manifests, explains missing conditions and stays BLOCKED/PARTIAL. Local Registry and selection do not grant Company authority. No production verification or key is imported.

The disposable integration fixture deploys existing repo-analyst/test-engineer definitions under explicit `-test.1` versions. Local HMAC verification covers TEST metadata/profile binding only, not LLM competence or Agent execution. Multiple planned Agents can share `TEST`. The existing fixed verification-profile adapter executes committed source tests via the original Dispatcher, Authority, Claim, Unit and sandbox. It does NOT invoke the planned Agents. Plans with gaps, absent test.run, mixed unsupported capabilities or other adapters cannot use that TEST path. TEST Evidence and actual Gate DENY appear in Desktop. No RuntimeAssignment or fake AI artifact is created.

Basic view shows actual selected helpers/reasons/permissions and required actions; details shows alternatives/replacement, Provider/transfer/cost; expert shows exact plan/manifest projection and existing Contract/Evidence/Gate. Selection/consent is invalidated by edits, session and Project changes. Async plan results are discarded when their draft/session binding changed. Decline/Escape never sends a mutation. Existing drafts/Raw/Candidate separation and 0.2.0 profile schema are preserved.

## Marketplace sharing boundary

`registry.catalog.public_manifest` is a common versioned metadata projection for future website and Desktop identity/capability matching. It excludes instructions, selftest, verification signatures/evidence, local registry path/key, customer request, sources/Context and Task IDs. Non-built-in provenance paths are not published. All current projections are LOCAL_ONLY_UNREVIEWED and marketplace_publishable=false. Names/descriptions/IDs can themselves be customer confidential; publication requires a separate reviewed public catalog. No website, upload or external developer enrollment is implemented.

## Protection

Three new decision modules are declared protected in current policy, SELF_INTEGRITY subjects and Edit/Write denies. Historical v22 targets remain frozen; pending dependencies do not create a v23 adoption schema, candidate, receipt or baseline hash. SELF_INTEGRITY=TAMPERED, Task373 BLOCKED, Gate DENY, isolation NOT_PROVEN, governed independent Review BLOCKED, LIVE0, T4 NOT_RUN, Export/Push BLOCKED remain.

Next LIVE work requires independently reviewed/adopted exact protected source, real Windows isolation and credential isolation evidence, approved Provider entitlement/connection and bounded cost, supported Agent adapter and real RuntimeAssignment binding to selected seat/version/permissions, exact input/output enforcement, authenticated Context grants, independent Review and unchanged Gate. Merely verifying a Manifest or passing TEST is insufficient.
