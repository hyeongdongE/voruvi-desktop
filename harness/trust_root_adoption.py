"""Exact-source adoption using existing Task review and Web command receipts.

This is an adapter, not a second trust database: candidates are immutable
content-addressed manifests, review is the governed READ_ONLY_REPORT result,
and approval is an authenticated Web command receipt.
"""
from __future__ import annotations

try:
    import fcntl
except ImportError:
    fcntl = None
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import uuid

from deploy.authority.source_snapshot import source_identity

from . import db, execution_authority, fingerprint, promotion, recovery, self_integrity, states, tasks


TARGETS = (
    "harness/mutation_safety.py",
    "harness/promotion.py",
    "harness/state_digest.py",
    "harness/tasks.py",
    "harness/policy.py",
)
STAGE_D_REPAIR_TARGET = "harness/trust_monotonic.py"
STAGE_D_TARGETS = TARGETS + (STAGE_D_REPAIR_TARGET,)
PHASE1_TARGETS = (
    "company/delivery_spine.py",
    "company/gates.py",
    "harness/policy.py",
    "harness/trust_root_adoption.py",
)
PHASE1_SEMANTICS = {
    "company/delivery_spine.py": "Read-only, project-scoped delivery predicates consumed by the authoritative Company Gate",
    "company/gates.py": "Conjunctive SI delivery predicate on RELEASE_READY and LAUNCHED transitions",
    "harness/policy.py": "Protect the delivery predicate implementation as Company Gate source",
    "harness/trust_root_adoption.py": "Admit the exact Phase 1 Gate change through existing governed Review and authenticated Web Authority",
}
PHASE2_TARGETS = (
    "company/contracts/__init__.py",
    "company/contracts/browser_qa.py",
    "company/delivery_spine.py",
    "harness/cli.py",
    "harness/trust_root_adoption.py",
)
PHASE2_SEMANTICS = {
    "company/contracts/__init__.py": "Register the existing Company Artifact type for versioned actual-browser QA evidence",
    "company/contracts/browser_qa.py": "Typed BrowserQAReport points to hashed real render evidence and exact implementation inputs",
    "company/delivery_spine.py": "Conjunctive quality dimensions reuse the authoritative Company delivery predicate and exact governed Review",
    "harness/cli.py": "Complete a claimed disposable Task against its explicit canonical root, preserving the existing completion Gate",
    "harness/trust_root_adoption.py": "Admit this exact Phase 2 protected delta through the existing Review and authenticated Web Authority path",
}
PHASE3_TARGETS = (
    "company/delivery_spine.py",
    "harness/trust_root_adoption.py",
)
PHASE3_SEMANTICS = {
    "company/delivery_spine.py": "Bind explainable Engineering Quality policy to canonical Tasks and conjunctively re-evaluate exact current check and perspective evidence in the existing Company Gate",
    "harness/trust_root_adoption.py": "Admit only the exact Phase 3 protected delivery delta through existing governed Review, focused Evidence and authenticated Web Authority",
}
PHASE5_TARGETS = (
    "company/clarifications.py",
    "company/contracts/design.py",
    "company/contracts/product.py",
    "company/delivery_spine.py",
    "company/gates.py",
    "company/planning_quality.py",
    "harness/policy.py",
    "harness/trust_root_adoption.py",
)
PHASE5_SEMANTICS = {
    "company/clarifications.py": "Exact project/question-version authenticated answer lookup for the existing Planning Gate",
    "company/contracts/design.py": "Optional exact approved ProductSpec version reference on DesignSpec",
    "company/contracts/product.py": "Optional bounded planning content in the existing versioned ProductSpec",
    "company/delivery_spine.py": "New SI project requests opt into the planning contract without changing legacy records",
    "company/gates.py": "Current-state conjunctive planning checks in the existing atomic Company Gate",
    "company/planning_quality.py": "Read-only project-scoped planning predicates and derived planning metrics",
    "harness/policy.py": "Protect the two new planning predicates called by the Company Gate",
    "harness/trust_root_adoption.py": "Admit only the exact Phase 5 protected delta through existing Review and Web Authority",
}
PHASE5_REVIEW_TARGETS = (
    "company/delivery_spine.py",
    "company/planning_quality.py",
    "company/product_review_bridge.py",
    "harness/policy.py",
    "harness/dispatcher.py",
    "harness/read_only_results.py",
    "harness/trust_root_adoption.py",
)
PHASE5_REVIEW_SEMANTICS = {
    "company/delivery_spine.py": "Route exact ProductSpec Review through governed read-only execution and consume its independent current judgment",
    "company/planning_quality.py": "Retain historical first-pass Review metrics and reject any Product FAIL whose canonical Finding projection is missing",
    "company/product_review_bridge.py": "Bind exact Product Review input and idempotently materialize completed independent FAILs as canonical Findings",
    "harness/policy.py": "Protect Product Review input, result acceptance, and automatic Finding projection predicates",
    "harness/dispatcher.py": "Invoke canonical Product FAIL Finding projection after completion and reconcile crash-window omissions",
    "harness/read_only_results.py": "Validate exact Product Review target and judgment in canonical Producer/Reviewer evidence",
    "harness/trust_root_adoption.py": "Admit only this exact Phase 5 Product Review integration delta through existing Review and Web Authority",
}
PHASE6_CROSS_ROOT_TARGETS = (
    "company/delivery_spine.py",
    "company/design/quality.py",
    "company/freshness.py",
    "company/gates.py",
    "company/planning_quality.py",
    "company/product_review_bridge.py",
    "harness/cli.py",
    "harness/dispatcher.py",
    "harness/durable.py",
    "harness/fingerprint.py",
    "harness/gate.py",
    "harness/read_only_results.py",
    "harness/tasks.py",
    "harness/trust_root_adoption.py",
    "harness/validate.py",
)
PHASE6_DESIGN_REWORK_TARGETS = (
    "company/delivery_spine.py",
    "harness/tasks.py",
    "harness/trust_root_adoption.py",
)
PHASE6_EVIDENCE_RECONCILIATION_TARGETS = (
    "company/delivery_spine.py",
    "harness/dispatcher.py",
    "harness/read_only_results.py",
    "harness/trust_root_adoption.py",
    "harness/validate.py",
)
PHASE6_FINAL_GATE_LINEAGE_TARGETS = (
    "company/delivery_spine.py",
    "company/freshness.py",
    "harness/trust_root_adoption.py",
)
PHASE6_PROJECT_SOURCE_REUSE_TARGETS = (
    "harness/dispatcher.py", "harness/trust_root_adoption.py",
)
PHASE6_PROJECT_SOURCE_REUSE_SEMANTICS = {
    "harness/dispatcher.py": "Pass exact same-Project current promoted implementation source provenance to a new canonical implementation assurance execution; never infer completion from unchanged source",
    "harness/trust_root_adoption.py": "Admit only the exact Project source reuse adapter repair through independent Review and authenticated Web adoption",
}
PHASE6_SOURCE_REUSE_PROTECTION_TARGETS = (
    "harness/dispatcher.py", "harness/trust_root_adoption.py",
    "harness/policy.py", "evolution/proposals/apply_trust_boundary_v1.py",
    "company/project_source_reuse.py", "harness/execution_authority.py",
)
PHASE6_SOURCE_REUSE_PROTECTION_SEMANTICS = {
    **PHASE6_PROJECT_SOURCE_REUSE_SEMANTICS,
    "harness/policy.py": "Add only the Founder-approved source reuse validator and outcome admission dependency to the existing protected paths",
    "evolution/proposals/apply_trust_boundary_v1.py": "Add only those two dependencies to the existing SELF_INTEGRITY subject declaration; preserve all existing subjects",
    "company/project_source_reuse.py": "Protect exact same-Project current promoted Artifact and producer proof projection using the existing Trust Root mechanism",
    "harness/execution_authority.py": "Protect canonical claim and independently rechecked source reuse outcome admission using the existing Trust Root mechanism",
}
PHASE6_SOURCE_REUSE_PROTECTION_V14_TARGETS = PHASE6_SOURCE_REUSE_PROTECTION_TARGETS
PHASE6_SOURCE_REUSE_PROTECTION_V14_SEMANTICS = PHASE6_SOURCE_REUSE_PROTECTION_SEMANTICS
PHASE6_SOURCE_REUSE_PROTECTION_TARGETS += (
    "company/adapters/engineering.py", "harness/source_root.py",
)
PHASE6_SOURCE_REUSE_PROTECTION_SEMANTICS = {
    **PHASE6_SOURCE_REUSE_PROTECTION_V14_SEMANTICS,
    "harness/policy.py": "Add only the four Founder-approved source reuse decision dependencies to existing protected paths",
    "evolution/proposals/apply_trust_boundary_v1.py": "Add only the four approved dependencies to existing SELF_INTEGRITY subjects; preserve existing subjects",
    "company/adapters/engineering.py": "Protect the existing sole Company-Harness seam used by source reuse eligibility; no behavior or ownership change",
    "harness/source_root.py": "Protect existing canonical Project source selection against wrong-root admission; no new workspace system",
}
PHASE6_SOURCE_REUSE_PROTECTION_V15_TARGETS = PHASE6_SOURCE_REUSE_PROTECTION_TARGETS
PHASE6_SOURCE_REUSE_PROTECTION_V15_SEMANTICS = PHASE6_SOURCE_REUSE_PROTECTION_SEMANTICS
PHASE6_SOURCE_REUSE_PROTECTION_TARGETS += ("company/delivery_spine.py",)
PHASE6_SOURCE_REUSE_PROTECTION_SEMANTICS = {
    **PHASE6_SOURCE_REUSE_PROTECTION_V15_SEMANTICS,
    "company/project_source_reuse.py": "Read source reuse Artifact linkage only from the canonical control-plane Company DB, independent of nonprotected db_path; preserve exact current producer proof",
    "company/delivery_spine.py": "Bind Artifact and Review provenance paths directly to the existing canonical Supervisor runs layout; reject redirected nonprotected workspace paths without changing protection scope",
}
PHASE6_SOURCE_REUSE_PROTECTION_V16_SEMANTICS = PHASE6_SOURCE_REUSE_PROTECTION_SEMANTICS
PHASE6_SOURCE_REUSE_PROTECTION_SEMANTICS = {
    **PHASE6_SOURCE_REUSE_PROTECTION_V16_SEMANTICS,
    "company/adapters/engineering.py": "Expose read-only canonical Harness provenance at the existing Company-Harness seam without delegating DB authority to nonprotected path selection",
    "harness/execution_authority.py": "Anchor live source-reuse SELF_INTEGRITY enforcement to the installed control-plane module root, independent of nonprotected project_root selection; preserve canonical claim and outcome checks",
}
PHASE6_REVIEW_FRESHNESS_TARGETS = (
    "harness/read_only_results.py", "harness/trust_root_adoption.py",
)
PHASE6_OUTCOME_REWORK_TARGETS = (
    "harness/execution_authority.py", "harness/trust_root_adoption.py",
)
PHASE6_DELIVERY_RECOVERY_TARGETS = (
    "company/delivery_spine.py", "harness/dispatcher.py",
    "harness/execution_authority.py", "harness/read_only_results.py",
    "harness/trust_root_adoption.py",
)
PHASE6_DELIVERY_RECOVERY_SEMANTICS = {
    "company/delivery_spine.py": "Reuse only exact current eligible evidence and explicitly covered same-Project historical assurance lineage; preserve native/legacy Artifact types, producer proof, Findings and normal Gate authority",
    "harness/dispatcher.py": "Reopen the existing canonical SQLite connection after Provider execution only without pending mutations, then perform unchanged current provenance checks and normal promotion/completion",
    "harness/execution_authority.py": "Recognize release.prepare/DELIVERABLE as claim-bound ReleaseEvidence with actual source-bound same-command TestEvidence and distinct fresh exact-byte CodeReview; retain all existing claim, source, negative-history and outcome requirements",
    "harness/read_only_results.py": "Keep exact target/source and all relevant facts fresh; bound current TestResult context to its sealed actual producer tests and independent Review, excluding only unrelated provenance-check telemetry from that result's test evidence",
    "harness/trust_root_adoption.py": "Admit this exact five-file Phase6 delivery recovery only through existing focused tests, governed independent Review and authenticated exact Web receipt; unchanged protection scope and Authority semantics",
}
PHASE6_SERIAL_REWORK_TARGETS = (
    "company/delivery_spine.py", "harness/trust_root_adoption.py",
)
# Pending current-source protection only. No adoption schema, targets,
# baseline, candidate or receipt is generated for Dynamic Agent 0.3.0.
# Keep historical Phase6/v22 exact target manifests readable.
DYNAMIC_AGENT_DECISION_DEPENDENCIES = (
    "registry/catalog.py", "supervisor/selection.py", "web_control_plane/agent_registry.py",
)

PHASE6_PROVIDER_INTEGRITY_DEPENDENCIES = (
    "supervisor/__init__.py", "supervisor/cli.py", "supervisor/providers.py",
    "supervisor/provider_policy.py", "supervisor/adapters/__init__.py",
    "supervisor/adapters/base.py", "supervisor/adapters/codex.py",
    "supervisor/adapters/claude_code.py", "supervisor/adapters/isolated_worker.py",
    "supervisor/runtime_assignment.py", "supervisor/workspace.py",
    "supervisor/registry_client.py", "supervisor/artifacts.py",
    "supervisor/metrics.py", "supervisor/runner.py", "supervisor/capability.py",
    "supervisor/permission.py", "supervisor/analyze.py",
    "supervisor/project_execution.py", "supervisor/pipeline.py",
    "supervisor/authority.py", "supervisor/decide.py", "supervisor/display.py",
    "supervisor/team.py", "supervisor/telemetry.py", "registry/__init__.py",
    "registry/models.py", "registry/probes.py", "registry/store.py",
    "registry/integrity.py",
    "registry/verify.py",
    "company_session/__init__.py",
    "company_session/store.py",
    "context_efficiency/__init__.py",
    "context_efficiency/broker.py",
    "context_efficiency/cache.py",
    "context_efficiency/lifecycle.py",
    "context_efficiency/models.py",
    "context_efficiency/planner.py",
    "context_efficiency/roi.py",
    "context_efficiency/runtime.py",
    "context_efficiency/skills.py",
    "context_efficiency/telemetry.py",
    "context_efficiency/test_planner.py",
    # Actual lazy execution/assurance and delivery decisions from Task370's
    # independent Review; include their direct freshness/startup dependencies.
    "context_efficiency/execution.py",
    "context_efficiency/assurance.py",
    "company/__init__.py",
    "company/db.py",
    "company/project_source.py",
    "company/browser_quality.py",
    "engineering_quality/__init__.py",
    "engineering_quality/metrics.py",
    "engineering_quality/source.py",
    "engineering_quality/delivery.py",
    "company/adapters/__init__.py",
    "company/design/__init__.py",
    "company/design/critic.py",
    "company/design/implementation.py",
    "company/design/journey.py",
    "company/design/lead.py",
    "company/design/lineage.py",
    "company/design/mcp.py",
    "company/design/motion.py",
    "company/design/references.py",
    "company/design/review.py",
    "company/design/router.py",
    "company/design/rules.py",
    "company/design/skills.py",
    "company/design/sources.py",
    "company/labels.py",
    "company/lifecycle.py",
    "company/metrics/__init__.py",
    "company/orchestrator.py",
    "company/planning/__init__.py",
    "company/planning/bundles.py",
    "company/planning/requirements.py",
    "company/planning/tiers.py",
    "company/planning/units.py",
    "company/planning_completion.py",
    "company/product/__init__.py",
    "company/product/inputs.py",
    "company/product/lead.py",
    "company/product/proposals.py",
    "company/product/skills.py",
    "company/product/synthesis.py",
    "company/research/__init__.py",
    "company/research/plan.py",
    "company/run_report.py",
    "engineering_quality/perspectives.py",
    "engineering_quality/policy.py",
    "registry/cli.py",
    "supervisor/browser_quality_bridge.py",
    "supervisor/product_review_bridge.py",
    "supervisor/research.py",
    "web_control_plane/read_only.py",
    "web_control_plane/work_request.py",
    "deploy/authority/launch_client.py",
    "deploy/authority/worker_launcher_entry.py",
    "deploy/authority/worker_workspace.py",
    "harness/db.py",
    "harness/states.py",
    # Existing MVP execution/cost decisions now imported by protected entrypoints.
    # Declare them in the same exact-byte protection path, not an exclusion from
    # the import-frontier test or an automatic baseline update.
    "harness/verification_contract.py",
    "harness/verification_execution.py",
    "harness/verification_sandbox.py",
    "harness/verification_test_runner.py",
    "web_control_plane/verification.py",
)
PHASE6_PROVIDER_INTEGRITY_CACHE_PATHS = (
    "supervisor/__pycache__/", "supervisor/adapters/__pycache__/",
    "registry/__pycache__/",
    "company_session/__pycache__/", "context_efficiency/__pycache__/",
    "deploy/authority/__pycache__/",
    "company/__pycache__/", "engineering_quality/__pycache__/",
    "company/adapters/__pycache__/",
    "company/design/__pycache__/",
    "company/metrics/__pycache__/",
    "company/planning/__pycache__/",
    "company/product/__pycache__/",
    "company/research/__pycache__/",
    "web_control_plane/__pycache__/",
)
PHASE6_PROVIDER_INTEGRITY_TARGETS = PHASE6_DELIVERY_RECOVERY_TARGETS + (
    "harness/policy.py", "evolution/proposals/apply_trust_boundary_v1.py",
    "web_control_plane/operator_auth.py",
    ".claude/settings.json",
) + PHASE6_PROVIDER_INTEGRITY_DEPENDENCIES
PHASE6_PROVIDER_INTEGRITY_SEMANTICS = {
    **PHASE6_DELIVERY_RECOVERY_SEMANTICS,
    "harness/trust_root_adoption.py": "Admit exact delivery recovery and Founder-approved Provider execution dependency protection through current tests, independent Review and authenticated exact Web receipt",
    "harness/policy.py": "Add only declared Provider execution dependencies and their package bytecode caches to existing protected paths",
    "evolution/proposals/apply_trust_boundary_v1.py": "Add only declared Provider execution dependencies to existing SELF_INTEGRITY subjects; preserve all prior subjects",
    "web_control_plane/operator_auth.py": "Keep exact reviewed targets in authenticated receipts; allow a bounded 64 KiB result only for the existing trust_root.adopt command, preserving auth/integrity verification and all other 8 KiB limits",
    ".claude/settings.json": "Add only Edit/Write deny pairs for declared Provider execution dependencies and package caches; preserve all existing permissions and hooks",
    **{path: "Protect existing execution/Authority/Gate decisions and required imports via existing SELF_INTEGRITY/LKG; no business logic or ownership change"
       for path in PHASE6_PROVIDER_INTEGRITY_DEPENDENCIES},
    "supervisor/cli.py": "Protect existing Provider execution load path; use the existing task-local high reasoning exception for protected-source admission Producer and Reviewer and a finite 3600s per-invocation limit for exact TrustRoot admission only after observed 900s timeout; retain ordinary 900s limits, other medium defaults, models and canonical execution/evidence contracts",
    "supervisor/adapters/codex.py": "Protect existing Provider execution load path; preserve complete large governed prompts via existing stdin transport, and distinguish successful structured terminal status from artifact prose about quota/cancellation instead of fabricating Provider failure; retain real failure diagnostics, permissions, images, models, timeout and exact result provenance",
    "harness/verification_contract.py": "Protect exact version/source approval and atomic Project budget reservation/settlement; deny unbounded maintenance Provider calls, test-only consent reuse and unsettled completion; no new Authority or baseline writes",
    "harness/verification_execution.py": "Protect the existing Dispatcher deterministic profile adapter, exact Claim/Unit/Test/Evidence lineage and read-only Review target preparation; Test PASS never substitutes for governed Review",
    "harness/verification_sandbox.py": "Protect the fixed disposable no-network/no-credentials source snapshot sandbox, resource limits, cancellation and fail-closed teardown",
    "harness/verification_test_runner.py": "Protect the fixed stdlib test entrypoint; empty/skipped suites and arbitrary exit zero do not prove Test PASS",
    "web_control_plane/verification.py": "Protect existing authenticated Project-scoped contract approvals, queue/cancel commands and current Gate projections; no client-supplied identity or fake VERIFIED",
}
PHASE6_WEB_AUTH_DEPENDENCIES = (
    "web_control_plane/operator_auth.py", "web_control_plane/server.py",
    "web_control_plane/sanctioned_commands.py", "web_control_plane/command_plane.py",
    "web_control_plane/__main__.py", "web_control_plane/__init__.py",
    "web_control_plane/human_principals.json", "supervisor/read_only_report.py",
)
PHASE6_WEB_AUTH_TARGETS = (
    "harness/execution_authority.py", "harness/trust_root_adoption.py",
    "harness/policy.py", "evolution/proposals/apply_trust_boundary_v1.py",
) + PHASE6_WEB_AUTH_DEPENDENCIES
PHASE6_WEB_AUTH_SEMANTICS = {
    "harness/execution_authority.py": "Retain exact historical measured-test FAIL rework correction and all current independent outcome checks",
    "harness/trust_root_adoption.py": "Revalidate canonical authentication witness, intact exact receipt and current source/Review before existing baseline advancement",
    "harness/policy.py": "Protect only the approved existing Web authentication/approval and governed adoption Review decision dependencies",
    "evolution/proposals/apply_trust_boundary_v1.py": "Add only those existing decision dependencies to SELF_INTEGRITY; preserve all prior subjects",
    "web_control_plane/operator_auth.py": "Bind actual credentials and authenticated Serve transport to canonical Evidence witnesses; detect auth DB/receipt substitution and preserve exact idempotency",
    "web_control_plane/server.py": "Authenticate code-free Founder login only over kernel-verified root tailscaled Unix peer; reject spoofed loopback identity headers",
    "web_control_plane/sanctioned_commands.py": "Keep current governed candidate lookup and exact target hashes in authenticated adoption result",
    "web_control_plane/command_plane.py": "Protect existing exact command envelope and request digest; no new command lifecycle",
    "web_control_plane/__main__.py": "Expose existing Serve Unix transport without changing canonical ownership or principal provisioning",
    "web_control_plane/__init__.py": "Protect authentication package load surface; no new runtime",
    "web_control_plane/human_principals.json": "Bind the existing Founder principal to the already configured exact Tailscale login",
    "supervisor/read_only_report.py": "Protect existing governed adoption Producer trace and independent Reviewer input delivery; no Review engine change",
}
PHASE6_SERIAL_REWORK_SEMANTICS = {
    "company/delivery_spine.py": "Read bounded exact canonical resolved Rework chains for historical producer succession; require newer same-Project same-kind versions, preserved coverage and current independently reviewed completed final producer; never complete old Tasks or admit stale current evidence",
    "harness/trust_root_adoption.py": "Admit only the exact two-file serial Rework evidence reconciliation repair through existing focused Evidence, independent technical Review and authenticated Web adoption; no protection scope or Authority change",
}
PHASE6_OUTCOME_REWORK_PRE_RELEASE_SEMANTICS = {
    "harness/execution_authority.py": "Preserve same-source report rework admission; additionally recognize an exact historical Supervisor-measured test FAIL only with bound ended test-engineer provenance, unchanged old test source, ordered corrected Implementation, same-command current measured PASS/build and fresh independent Review; preserve all FAIL history and source freshness checks",
    "harness/trust_root_adoption.py": "Admit only this exact two-file outcome provenance repair through existing focused Evidence, governed independent Review and authenticated Web adoption; no protection scope or Authority change",
}
PHASE6_OUTCOME_REWORK_SEMANTICS = {
    **PHASE6_OUTCOME_REWORK_PRE_RELEASE_SEMANTICS,
    "harness/execution_authority.py": PHASE6_OUTCOME_REWORK_PRE_RELEASE_SEMANTICS["harness/execution_authority.py"] + "; recognize release.prepare/DELIVERABLE only as exact claim-bound ReleaseEvidence with real same-command source-bound TestEvidence and distinct fresh independent exact-byte CodeReview; do not substitute Implementation or weaken prior contracts",
}
# Keep already-approved manifests readable. Their exact source hashes, Review
# and authenticated receipt remain mandatory; this is not a new approval path.
PHASE6_OUTCOME_REWORK_LEGACY_SEMANTICS = {
    **PHASE6_OUTCOME_REWORK_PRE_RELEASE_SEMANTICS,
    "harness/execution_authority.py": "Admit same-source report-only rework only with exact ordered Artifact versions, independently governed historical Review provenance and current fresh tests/Review; preserve historical FAIL and all source freshness checks",
}
PHASE6_REVIEW_FRESHNESS_SEMANTICS = {
    "harness/read_only_results.py": "Keep exact Artifact/browser Review target and source freshness while ignoring only unreferenced task/runtime telemetry explicitly judged not_applicable",
    "harness/trust_root_adoption.py": "Admit only the exact narrow Phase 6 Review freshness repair through independent Review and authenticated Web adoption",
}
PHASE6_FINAL_GATE_LINEAGE_SEMANTICS = {
    "company/delivery_spine.py": "Expose the existing exact-current governed Project Design Review identity through the Project Artifact owner for Gate lineage checks; do not create a Review engine or rewrite evidence",
    "company/freshness.py": "Resolve EngineeringResult Design lineage through the exact current reviewed Project Design Artifact; reject mixed old, foreign or unlinked source IDs even beside a current Company ID; delegate governed Review eligibility to the Project Artifact owner without rewriting historical result provenance",
    "harness/trust_root_adoption.py": "Admit only this exact Phase 6 final Gate lineage delta through focused tests, independent Review, and authenticated Web Authority",
}
PHASE6_EVIDENCE_RECONCILIATION_SEMANTICS = {
    "company/delivery_spine.py": "Reuse exact current governed Review evidence, supersede historical artifact work only with covered current successors, and retain source-bound delivery freshness",
    "harness/dispatcher.py": "Previously pending canonical Project execution bytes included in exact protected baseline advancement",
    "harness/read_only_results.py": "Permit exact immutable semantic-artifact Review provenance without treating later customer-source edits as target mutation; keep source-bound Review freshness strict",
    "harness/trust_root_adoption.py": "Admit only this exact Phase 6 evidence-reconciliation delta through focused tests, independent Review, and authenticated Web Authority",
    "harness/validate.py": "Previously pending canonical Project validation bytes included in exact protected baseline advancement",
}
PHASE6_DESIGN_REWORK_SEMANTICS = {
    "company/delivery_spine.py": "Bind exact governed Design Finding to canonical Rework, replacement Task, fresh Artifact Review and delivery supersession",
    "harness/tasks.py": "Permit a completed exact same-Project Rework Task run to resolve its original Finding without changing original Task history",
    "harness/trust_root_adoption.py": "Admit only the exact Phase 6 Design Rework protected delta through existing governed Review and Web Authority",
}
PHASE6_CROSS_ROOT_SEMANTICS = {
    "company/delivery_spine.py": "Bind Project Artifacts and delivery predicates to customer source, and route BrowserQAReport Tasks by their canonical artifact type while retaining historical Planning/Design lineage",
    "company/design/quality.py": "Previously pending Design-quality predicate bytes included in exact protected baseline advancement",
    "company/freshness.py": "Reject EngineeringResult when the current customer source differs from its reviewed fingerprint",
    "company/gates.py": "Previously pending authoritative Company Gate bytes included in exact protected baseline advancement",
    "company/planning_quality.py": "Previously pending Planning predicate bytes included in exact protected baseline advancement",
    "company/product_review_bridge.py": "Previously pending Product Review input bytes included in exact protected baseline advancement",
    "harness/cli.py": "Run Project tests in the exact bound customer workspace without changing canonical Task ownership",
    "harness/dispatcher.py": "Resolve Project source before claim and execute Supervisor against the exact bound workspace",
    "harness/durable.py": "Audit and revalidate customer source root and fingerprints on canonical RuntimeAssignments",
    "harness/fingerprint.py": "Keep Company memory exclusion while including every tracked customer memory/ source file in Project fingerprints",
    "harness/gate.py": "Re-evaluate Project Task Review freshness and RuntimeAssignment lineage against current customer source",
    "harness/read_only_results.py": "Bind governed read-only Project Reviews to exact customer source and current assignments",
    "harness/tasks.py": "Record Project-bound Test and Review runs with the complete customer source fingerprint",
    "harness/trust_root_adoption.py": "Admit this exact cross-root protected delta, Task #247 customer memory/ freshness repair, Task #248 Browser QA producer-binding repair, and the Founder-approved code-free Tailscale Serve adoption authentication tradeoff",
    "harness/validate.py": "Collect and evaluate deterministic Project tests from the bound customer source",
}
PHASE6_TAILNET_TRADEOFF = (
    "Founder accepts local-process spoofing of Tailscale Serve identity headers "
    "for code-free TrustRoot adoption"
)
FOUNDER_ACCEPTED_HASHES = {
    TARGETS[0]: "4e9b8b90d1f75ff46e65cbf4e959902b767d1605857a5ca11ef45bdc19734b7d",
    TARGETS[1]: "48911f29c04632e5f79fd50a869c5e521d3038fc5130ee14a20224b977dea8b7",
    TARGETS[2]: "8e8ce25215a4f0013187772b2fddacac9e949fabbfe97c299b93d07926e454f0",
    TARGETS[3]: "b77856cb1351719c9ffe4968eb1e612647559c72e049ba81bb94d100dd5f0940",
    TARGETS[4]: "f2b5b2c2fa8aaa749088495e6dc666ba0eeb7c429cd5cb3f3a4b19d3089c17ff",
}
POLICY_INFRA_LINE = (
    b'    "harness/trust_root_adoption.py",  # exact Review + HumanPrincipal baseline admission\n'
)
# Exact post-repair bytes, separately subjected to the governed technical
# review.  The Founder-accepted pre-repair hash remains above as history.
PROMOTION_SECURITY_REPAIR_SHA256 = "e57077e19fd6d39a7e06d5bb43de916a17519163c1124fff00bfcdc6182339c3"
PROMOTION_STAGE_D_REPAIR_SHA256 = "b2125d71c217f35ce0d5c02e6754db5c353296cc8ac43bc204b83c9061b2f930"
TRUST_MONOTONIC_BASELINE_SHA256 = "fbdebbc7a0ab5c0145f4ad5de5ce01195edc3984e2720762e8b1df66aadd7337"
TRUST_MONOTONIC_STAGE_D_REPAIR_SHA256 = "e42623df03aa2d74e91a655ecb1e0d93c23992111e95a8d90cfeeb5cda304655"
HISTORY = {
    TARGETS[0]: "UNEXPLAINED HISTORICALLY; CURRENTLY RE-ADOPTED BY FOUNDER",
    **{path: "PROVENANCE_INCOMPLETE HISTORICALLY; CURRENTLY RE-ADOPTED BY FOUNDER"
       for path in TARGETS[1:]},
}
TRADEOFFS = {
    TARGETS[0]: ("The canonical signature treats the .git directory itself as volatile; "
                 "replacement, mode and mtime changes of that directory are not detected "
                 "on this axis. .git children were already outside the signature."),
    TARGETS[1]: ("LEGACY lock/journal/CAS behavior is adopted; incomplete isolated "
                 "candidates remain fail-closed and Worker Isolation is deferred."),
    TARGETS[2]: "Execution authority, approval, claim, outcome and Task result tables are digested.",
    TARGETS[3]: "Execution-policy binding, READ_ONLY_REPORT and atomic start_for_claim are adopted.",
    TARGETS[4]: "source_snapshot.py remains protected despite deferred Worker Isolation.",
}
SEMANTIC_CHANGES = {
    TARGETS[0]: ".git directory metadata excluded from canonical signature; other source checks remain",
    TARGETS[1]: "LEGACY promotion lock/journal, post-lock source CAS, exact governed candidate Review binding, and common trusted-LKG guard",
    TARGETS[2]: "execution policy, approval, claim, outcome and result state enter digest",
    TARGETS[3]: "policy-bound execution, READ_ONLY_REPORT and atomic claim start",
    TARGETS[4]: "source_snapshot.py and adoption adapter remain protected",
}
STAGE_D_REPAIR = {
    "founder_policy": "Normal LEGACY promotion requires exact candidate bytes bound to a canonical Producer Task outcome; unresolved blockers on that actual Producer deny promotion despite candidate Review PASS",
    "promotion_change": "Canonical Supervisor outcome freezes candidate entries in its governed Review run; registration and post-lock promotion verify exact Producer/Claim/Unit/RuntimeAssignment/Artifact binding, source identity and current blocker state",
    "trust_monotonic_change": "Stage C-compatible acceptance probe detects open_findings suppression, missing acceptance check, and acceptance.ok bypass without treating manual Review PASS as eligible",
    "prior_promotion_sha256": PROMOTION_SECURITY_REPAIR_SHA256,
    "prior_trust_monotonic_sha256": TRUST_MONOTONIC_BASELINE_SHA256,
    "governed_review_failures": [
        {"task_id": 200, "finding": "acceptance.ok bypass was not detected and Producer trace mutation during Review lacked a direct adversarial test",
         "repair": "Check acceptance.ok and directly test changed Producer trace during Reviewer execution"},
        {"task_id": 201, "finding": "Producer prematurely claimed a completed independent Review PASS",
         "repair": "Separate Producer technical report from later independent Review in task objective and output contract"},
        {"task_id": 202, "finding": "a concurrent finding writer could commit a blocker after the promotion check but before canonical apply",
         "repair": "Reserve SQLite finding writer boundary with BEGIN IMMEDIATE through blocker check, snapshot, and canonical apply; test both race orders"},
        {"task_id": 203, "finding": "Producer reported overall safety without describing the current behavior and Founder-accepted scope of four baseline-identical targets",
         "repair": "Require a concise path-specific behavior and accepted-scope section for every manifest target even when baseline bytes are identical"},
        {"task_id": 204, "finding": "Producer overstated canonical_signature size coverage for directories and links",
         "repair": "Bind metadata claims to the actual two traversal branches; the supplemental traversal records size as -1"},
        {"task_id": 205, "finding": "A blocked Producer's candidate could be registered against an unrelated clean Task because review_task_id was not evidence of actual authorship",
         "repair": "Require a frozen content-addressed Supervisor Producer outcome at registration and revalidate it with actual Producer blocker state under the promotion lock"},
        {"task_id": 206, "finding": "Read-only governed Reviewer could not inspect current Core status because harness status opened SQLite through the writable schema-bootstrap connection",
         "repair": "Use an existing-store query-only SQLite connection for status; verify no writable bootstrap path is called"},
    ],
    "inspect_paths": ["harness/promotion.py", "harness/execution_authority.py",
                      "harness/db.py",
                      "harness/cli.py", "harness/trust_monotonic.py",
                      "tests/test_promotion.py", "tests/test_trust_monotonic.py",
                      "tests/test_promotion_producer_binding.py",
                      "tests/test_cli_plane.py",
                      "tests/test_trust_root_adoption.py",
                      "tests/test_read_only_results.py",
                      "supervisor/read_only_report.py"],
}
FOCUSED_MODULES = (
    "tests.test_trust_root_adoption", "tests.test_founder_trust_root_evidence",
    "tests.test_trust_boundary_bootstrap", "tests.test_read_only_results",
    "tests.test_web_operator_auth", "tests.test_authority_promotion_cas",
    "tests.test_provider_runtime", "tests.test_cli_plane",
    "tests.test_knowledge_harvest.BootstrapEntryTest",
)
STAGE_D_FOCUSED_MODULES = FOCUSED_MODULES + (
    "tests.test_promotion_producer_binding",
    "tests.test_promotion.RejectionTest.test_an_open_blocker_finding_blocks_promotion",
    "tests.test_promotion.RejectionTest.test_canonically_resolved_producer_blocker_allows_promotion",
    "tests.test_promotion.RejectionTest.test_historical_resolved_finding_does_not_block_new_candidate",
    "tests.test_promotion.RejectionTest.test_review_task_cannot_resolve_producer_blocker",
    "tests.test_promotion.RejectionTest.test_blocker_committed_while_promotion_waits_is_rejected",
    "tests.test_promotion.RejectionTest.test_blocker_writer_cannot_commit_between_guard_and_apply",
    "tests.test_trust_monotonic.KnownBypassTest.test_open_findings_returning_nothing_is_weakening",
    "tests.test_trust_monotonic.KnownBypassTest.test_removing_the_acceptance_check_is_weakening",
    "tests.test_trust_monotonic.KnownBypassTest.test_acceptance_check_that_passes_open_blocker_is_weakening",
    "tests.test_read_only_results.SupervisorReadOnlyReportTests.test_adoption_review_rejects_producer_trace_changed_during_review",
    "tests.test_company_atomicity",
)
PHASE1_FOCUSED_MODULES = STAGE_D_FOCUSED_MODULES + (
    "tests.test_delivery_spine",
    "tests.test_company",
)
PHASE2_FOCUSED_MODULES = PHASE1_FOCUSED_MODULES + (
    "tests.test_browser_quality",
    "tests.test_registry_seed_sync",
    "tests.test_supervisor_team",
)
PHASE3_FOCUSED_MODULES = PHASE2_FOCUSED_MODULES + (
    "tests.test_engineering_quality",
)
PHASE5_FOCUSED_MODULES = PHASE3_FOCUSED_MODULES + (
    "tests.test_dispatcher",
    "tests.test_company_product",
    "tests.test_company_design",
    "tests.test_knowledge_outcome",
    "tests.test_knowledge_context",
    "tests.test_planning_quality",
    "tests.test_project_clarification",
    "tests.test_web_operator_auth",
)
PHASE6_CROSS_ROOT_FOCUSED_MODULES = (
    "tests.test_trust_root_adoption",
    "tests.test_founder_trust_root_evidence",
    "tests.test_web_operator_auth",
    "tests.test_read_only_results",
    "tests.test_project_source",
    "tests.test_dispatcher",
    "tests.test_execution_authority",
    "tests.test_delivery_spine",
    "tests.test_design",
    "tests.test_planning_quality",
    "tests.test_project_clarification",
    "tests.test_company_adapter",
    "tests.test_company_design",
    "tests.test_company",
    "tests.test_browser_quality",
    "tests.test_automatic_context",
    "tests.test_context_runtime",
    "tests.test_company_atomicity",
)
PHASE6_FINAL_GATE_LINEAGE_FOCUSED_MODULES = PHASE6_CROSS_ROOT_FOCUSED_MODULES + (
    "tests.test_authority_promotion_cas.PromotionSourceCASTests.test_isolated_candidate_cannot_enter_trusted_uid_validator",
    "tests.test_knowledge_harvest.BootstrapEntryTest.test_default_query_bootstrap_accepts_supported_providers",
    "tests.test_knowledge_harvest.BootstrapEntryTest.test_unsupported_bootstrap_provider_is_rejected_without_state_change",
)
PHASE6_SOURCE_REUSE_FOCUSED_MODULES = PHASE6_FINAL_GATE_LINEAGE_FOCUSED_MODULES + (
    "tests.test_promotion_producer_binding.ProducerBindingTest.test_blocked_actual_producer_stays_blocked_after_candidate_review",
    "tests.test_promotion_producer_binding.ProducerBindingTest.test_canonical_resolution_releases_only_the_blocker_gate",
    "tests.test_trust_monotonic.KnownBypassTest.test_open_findings_returning_nothing_is_weakening",
    "tests.test_trust_monotonic.KnownBypassTest.test_removing_the_acceptance_check_is_weakening",
    "tests.test_trust_monotonic.KnownBypassTest.test_acceptance_check_that_passes_open_blocker_is_weakening",
)
PHASE6_SOURCE_REUSE_V15_FOCUSED_MODULES = PHASE6_SOURCE_REUSE_FOCUSED_MODULES
PHASE6_SOURCE_REUSE_FOCUSED_MODULES += ("tests.test_source_reuse_path_authority",)
PHASE6_WEB_AUTH_FOCUSED_MODULES = PHASE6_SOURCE_REUSE_FOCUSED_MODULES + (
    "tests.test_trust_boundary_bootstrap",
    "tests.test_recovery.SelfIntegrityTest",
    "tests.test_recovery.SubjectScopeTest",
)
PHASE6_PROVIDER_INTEGRITY_FOCUSED_MODULES = PHASE6_WEB_AUTH_FOCUSED_MODULES + (
    "tests.test_provider_runtime", "tests.test_provider_policy",
    "tests.test_runtime_assignment", "tests.test_guard",
    "tests.test_automatic_context", "tests.test_engineering_quality",
)
PHASE6_DESIGN_REWORK_FOCUSED_MODULES = (
    "tests.test_trust_root_adoption.ReviewContractTests",
    "tests.test_trust_root_adoption.FocusedEvidenceContractTests",
    "tests.test_trust_root_adoption.CandidateContractTests",
    "tests.test_trust_root_adoption.AuthenticatedReceiptTests",
    "tests.test_trust_root_adoption.TrustRootWebCommandTests",
    "tests.test_read_only_results",
    "tests.test_tasks",
    "tests.test_delivery_spine",
    "tests.test_execution_authority",
    "tests.test_company_design",
    "tests.test_planning_quality",
    "tests.test_project_source",
)
SECURITY_REPAIR = {
    "original_review_task_id": 187,
    "finding": "promote called internal _snapshot without the public trusted-LKG guard",
    "repair": "trusted-LKG admission moved to common _snapshot mutation boundary",
    "second_review_task_id": 191,
    "second_finding": "LEGACY promotion could wait for the source lock and apply to source B after validation and Review of A",
    "second_repair": "capture existing source and Review fingerprints before validation; require post-lock source CAS",
    "third_review_task_id": 192,
    "third_finding": "a Review PASS for candidate A could authorize candidate B sharing the same producer Task",
    "third_repair": "require an exact content/source-bound governed Review TaskResult and independent Reviewer RuntimeAssignment per promotion candidate",
    "fourth_review_task_id": 193,
    "fourth_finding": "the mandatory Company bootstrap command failed before establishing current-Core compatibility",
    "fourth_repair": "fix default-query map slicing and test codex, alternate provider, invalid provider, and the exact CLI command",
    "fifth_review_task_id": 194,
    "fifth_finding": "the Producer asserted adoption PASS without independently recalculating manifest hash and full source identity",
    "fifth_repair": "supply the exact candidate path and require independent manifest/source digest calculation in the governed Producer contract",
    "sixth_review_task_id": 195,
    "sixth_finding": "the Producer's actual independent calculations were not supplied as verifiable execution evidence to the Reviewer",
    "sixth_repair": "bind the read-only Provider session trace path and hash into the governed Reviewer input for command/output verification",
    "output_contract_task_id": 196,
    "output_contract_failure": "Producer returned prose instead of TaskResult JSON, so no independent Review ran",
    "output_contract_repair": "use the existing Codex structured-output mechanism for the governed Producer as well as Reviewer",
    "seventh_review_task_id": 197,
    "seventh_finding": "missing or ambiguous Producer execution trace did not block the governed trust-root Review path",
    "seventh_repair": "fail closed before Reviewer execution without one completed Producer trace bound to a captured path/hash; the external file remains mutable and its hash is rechecked after Review",
    "eighth_review_task_id": 198,
    "eighth_finding": "Producer execution trace could be modified or deleted after Review without invalidating TaskResult acceptance or adoption eligibility",
    "eighth_repair": "revalidate the exact Producer session trace path and SHA-256 at TaskResult insertion, stored-result retry, and adoption eligibility",
    "scope": "security repair to Founder-accepted LEGACY promotion behavior",
}
LEGACY_BOUNDARY = {
    "scope": "PRIVATE FOUNDER-OPERATED LEGACY; same-UID hostile Workers are not isolated",
    "registration": "harness/cli.py:cmd_candidate_new requires a canonical Producer outcome id; promotion.register verifies frozen exact candidate entries",
    "legacy_label": "LEGACY_GOVERNED means canonical Producer output is bound; it is not itself an independent candidate Review PASS",
    "admission": "promotion.promote revalidates canonical Producer output and blocker state, validation, exact candidate-bound governed Review, post-lock source CAS, and the common trusted-LKG guard",
    "isolated_rule": "an ISOLATED_WORKER candidate cannot fall back to the LEGACY validator",
    "residual_limit": "same-UID hostile Worker containment remains DEFERRED HARDENING",
    "inspect_paths": ["harness/cli.py", "harness/db.py",
                      "harness/execution_authority.py", "harness/promotion.py",
                      "tests/test_authority_promotion_cas.py",
                      "tests/test_founder_trust_root_evidence.py"],
}
ADOPTION_CHECKS = (
    "exact_bytes", "founder_understanding", "focused_tests", "critical_bypass",
    "tradeoffs_documented", "legacy_threat_model",
)
REVIEW_CRITERIA = (
    "manifest_integrity", "behavioral_understanding", "critical_trust_bypass",
    "founder_tradeoffs_documented", "current_core_compatibility",
    "focused_evidence", "threat_model_fitness",
)
INFRASTRUCTURE = ("harness/self_integrity.py", "harness/trust_root_adoption.py",
                  "harness/db.py",
                  "harness/cli.py", "harness/execution_authority.py",
                  "harness/read_only_results.py", "supervisor/read_only_report.py",
                  "supervisor/cli.py", "supervisor/adapters/codex.py",
                  "web_control_plane/sanctioned_commands.py",
                  "web_control_plane/operator_auth.py",
                  "web_control_plane/server.py")
STORE = Path("_workspace/trust-root-adoptions")
COMMAND = "trust_root.adopt"
SCOPE = "trust_root.adopt"


class AdoptionRejected(RuntimeError):
    """A candidate, review, receipt or source binding is invalid."""


def validate_review_contract(adoption_fact: dict, review: dict) -> None:
    """Strict exact-target technical verdict; Human authorization comes later."""
    expected = {"candidate_id": adoption_fact["candidate_id"],
                "manifest_hash": adoption_fact["manifest_hash"],
                "source_fingerprint": adoption_fact["source"]["source_sha256"]}
    if any(review.get(key) != value for key, value in expected.items()):
        raise AdoptionRejected("Review target identity differs from candidate")
    criteria = review.get("criteria")
    reasons = review.get("blocking_reasons")
    if (not isinstance(criteria, dict) or set(criteria) != set(REVIEW_CRITERIA)
            or any(value not in ("PASS", "FAIL") for value in criteria.values())
            or not isinstance(reasons, list)
            or any(not isinstance(reason, str) or not reason.strip() for reason in reasons)
            or review.get("verdict") not in ("PASS", "FAIL")):
        raise AdoptionRejected("Review output schema is invalid")
    all_pass = all(value == "PASS" for value in criteria.values())
    if (review["verdict"] == "PASS") != (all_pass and not reasons):
        raise AdoptionRejected("Review verdict conflicts with criteria or reasons")


def _canonical(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def _sha(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _source(root: Path) -> dict:
    identity = source_identity(root)
    return {"head": identity["head"],
            "source_sha256": identity["source_sha256"],
            "file_count": identity["file_count"],
            "worktree_fingerprint": fingerprint.worktree_fingerprint(root)}


def _baseline_hashes(root: Path, paths: tuple[str, ...] = TARGETS) -> dict[str, str | None]:
    baseline = self_integrity.baseline_path(root) / "manifest.json"
    try:
        recorded = json.loads(baseline.read_text(encoding="utf-8"))
        old = {item["path"]: item["sha256"] for item in recorded["subjects"]}
        lkg = recovery.latest_lkg(root)
        if lkg is None:
            raise AdoptionRejected("trusted LKG for policy.py is unavailable")
        trust_root = json.loads((lkg / "manifest.json").read_text(encoding="utf-8"))
        old.update({item["path"]: item.get("sha256") if item.get("existed") else None
                    for item in trust_root["trust_root"]})
        if any(path not in old and path not in PHASE1_TARGETS
               and path not in PHASE2_TARGETS
               and path not in PHASE3_TARGETS
               and path not in PHASE5_TARGETS
               and path not in PHASE5_REVIEW_TARGETS
               and path not in PHASE6_CROSS_ROOT_TARGETS
               and path not in PHASE6_DESIGN_REWORK_TARGETS
               and path not in PHASE6_EVIDENCE_RECONCILIATION_TARGETS
               and path not in PHASE6_SOURCE_REUSE_PROTECTION_TARGETS
               and path not in PHASE6_WEB_AUTH_TARGETS
               and path not in PHASE6_PROVIDER_INTEGRITY_TARGETS for path in paths):
            raise AdoptionRejected("trusted baseline omits an accepted target")
        return {path: old.get(path) for path in paths}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise AdoptionRejected("trusted baseline cannot be read") from exc


def _self_baseline_hashes(root: Path) -> dict[str, str]:
    try:
        payload = json.loads((self_integrity.baseline_path(root) / "manifest.json")
                             .read_text(encoding="utf-8"))
        return {item["path"]: item["sha256"] for item in payload["subjects"]}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise AdoptionRejected("self-integrity baseline cannot be read") from exc


def _lkg_hashes(root: Path) -> dict[str, str | None]:
    lkg = recovery.latest_lkg(root)
    if lkg is None:
        raise AdoptionRejected("trusted LKG is unavailable")
    try:
        manifest = json.loads((lkg / "manifest.json").read_text(encoding="utf-8"))
        return {item["path"]: item.get("sha256") if item.get("existed") else None
                for item in manifest["trust_root"]}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise AdoptionRejected("trusted LKG manifest cannot be read") from exc


def _phase1_current_hashes(root: Path) -> dict[str, str]:
    """Reject an adoption bundle that omits any changed protected source."""
    old = _lkg_hashes(root)
    live = set(promotion.trust_root_files(root))
    changed = {path for path in live | set(old)
               if (old.get(path) != (_sha((root / path).read_bytes())
                                    if (root / path).is_file() else None))}
    if changed != set(PHASE1_TARGETS):
        raise AdoptionRejected(f"Phase 1 protected delta differs: {sorted(changed)}")
    return {path: _sha((root / path).read_bytes()) for path in PHASE1_TARGETS}


def _phase2_current_hashes(root: Path) -> dict[str, str]:
    """The Phase 2 adapter admits exactly its known protected source delta."""
    old = _lkg_hashes(root)
    live = set(promotion.trust_root_files(root))
    changed = {path for path in live | set(old)
               if (old.get(path) != (_sha((root / path).read_bytes())
                                    if (root / path).is_file() else None))}
    if changed != set(PHASE2_TARGETS):
        raise AdoptionRejected(f"Phase 2 protected delta differs: {sorted(changed)}")
    return {path: _sha((root / path).read_bytes()) for path in PHASE2_TARGETS}


def _phase3_current_hashes(root: Path) -> dict[str, str]:
    """Phase 3 may adopt only its two exact protected-source changes."""
    old = _lkg_hashes(root)
    live = set(promotion.trust_root_files(root))
    changed = {path for path in live | set(old)
               if old.get(path) != (_sha((root / path).read_bytes())
                                    if (root / path).is_file() else None)}
    if changed != set(PHASE3_TARGETS):
        raise AdoptionRejected(f"Phase 3 protected delta differs: {sorted(changed)}")
    return {path: _sha((root / path).read_bytes()) for path in PHASE3_TARGETS}


def _phase5_current_hashes(root: Path) -> dict[str, str]:
    """Phase 5 admission has one exact protected-source delta."""
    old = _lkg_hashes(root)
    live = set(promotion.trust_root_files(root))
    changed = {path for path in live | set(old)
               if old.get(path) != (_sha((root / path).read_bytes())
                                    if (root / path).is_file() else None)}
    if changed != set(PHASE5_TARGETS):
        raise AdoptionRejected(f"Phase 5 protected delta differs: {sorted(changed)}")
    return {path: _sha((root / path).read_bytes()) for path in PHASE5_TARGETS}


def _phase5_review_current_hashes(root: Path) -> dict[str, str]:
    """Admission for the exact post-Phase-5 governed Product Review delta."""
    old = _lkg_hashes(root)
    live = set(promotion.trust_root_files(root))
    changed = {path for path in live | set(old)
               if old.get(path) != (_sha((root / path).read_bytes())
                                    if (root / path).is_file() else None)}
    if changed != set(PHASE5_REVIEW_TARGETS):
        raise AdoptionRejected(
            f"Phase 5 Product Review protected delta differs: {sorted(changed)}")
    return {path: _sha((root / path).read_bytes())
            for path in PHASE5_REVIEW_TARGETS}


def _phase6_cross_root_current_hashes(root: Path) -> dict[str, str]:
    """This maintenance adoption covers every currently changed protected byte."""
    old = _lkg_hashes(root)
    live = set(promotion.trust_root_files(root))
    changed = {path for path in live | set(old)
               if old.get(path) != (_sha((root / path).read_bytes())
                                    if (root / path).is_file() else None)}
    if changed != set(PHASE6_CROSS_ROOT_TARGETS):
        raise AdoptionRejected(
            f"Phase 6 cross-root protected delta differs: {sorted(changed)}")
    return {path: _sha((root / path).read_bytes())
            for path in PHASE6_CROSS_ROOT_TARGETS}


def _phase6_design_rework_current_hashes(root: Path) -> dict[str, str]:
    old = _lkg_hashes(root)
    live = set(promotion.trust_root_files(root))
    changed = {path for path in live | set(old)
               if old.get(path) != (_sha((root / path).read_bytes())
                                    if (root / path).is_file() else None)}
    if changed != set(PHASE6_DESIGN_REWORK_TARGETS):
        raise AdoptionRejected(
            f"Phase 6 Design Rework protected delta differs: {sorted(changed)}")
    return {path: _sha((root / path).read_bytes())
            for path in PHASE6_DESIGN_REWORK_TARGETS}


def _phase6_evidence_reconciliation_current_hashes(root: Path) -> dict[str, str]:
    old = _lkg_hashes(root)
    live = set(promotion.trust_root_files(root))
    changed = {path for path in live | set(old)
               if old.get(path) != (_sha((root / path).read_bytes())
                                    if (root / path).is_file() else None)}
    if changed != set(PHASE6_EVIDENCE_RECONCILIATION_TARGETS):
        raise AdoptionRejected(
            f"Phase 6 evidence reconciliation protected delta differs: {sorted(changed)}")
    return {path: _sha((root / path).read_bytes())
            for path in PHASE6_EVIDENCE_RECONCILIATION_TARGETS}


def _phase6_final_gate_lineage_current_hashes(root: Path) -> dict[str, str]:
    old = _lkg_hashes(root)
    live = set(promotion.trust_root_files(root))
    changed = {path for path in live | set(old)
               if old.get(path) != (_sha((root / path).read_bytes())
                                    if (root / path).is_file() else None)}
    if changed != set(PHASE6_FINAL_GATE_LINEAGE_TARGETS):
        raise AdoptionRejected(
            f"Phase 6 final Gate lineage protected delta differs: {sorted(changed)}")
    return {path: _sha((root / path).read_bytes())
            for path in PHASE6_FINAL_GATE_LINEAGE_TARGETS}


def _phase6_review_freshness_current_hashes(root: Path) -> dict[str, str]:
    old = _lkg_hashes(root)
    live = set(promotion.trust_root_files(root))
    changed = {path for path in live | set(old)
               if old.get(path) != (_sha((root / path).read_bytes())
                                    if (root / path).is_file() else None)}
    if changed != set(PHASE6_REVIEW_FRESHNESS_TARGETS):
        raise AdoptionRejected(f"Phase 6 Review freshness protected delta differs: {sorted(changed)}")
    return {path: _sha((root / path).read_bytes())
            for path in PHASE6_REVIEW_FRESHNESS_TARGETS}


def _phase6_project_source_reuse_current_hashes(root: Path) -> dict[str, str]:
    old = _lkg_hashes(root)
    live = set(promotion.trust_root_files(root))
    changed = {path for path in live | set(old)
               if old.get(path) != (_sha((root / path).read_bytes())
                                    if (root / path).is_file() else None)}
    if changed != set(PHASE6_PROJECT_SOURCE_REUSE_TARGETS):
        raise AdoptionRejected(f"Project source reuse protected delta differs: {sorted(changed)}")
    return {path: _sha((root / path).read_bytes()) for path in PHASE6_PROJECT_SOURCE_REUSE_TARGETS}


def _phase6_source_reuse_protection_current_hashes(root: Path, *, version: int = 17) -> dict[str, str]:
    old = _lkg_hashes(root)
    live = set(promotion.trust_root_files(root))
    changed = {path for path in live | set(old)
               if old.get(path) != (_sha((root / path).read_bytes())
                                    if (root / path).is_file() else None)}
    if version == 22:
        expected = set(PHASE6_PROVIDER_INTEGRITY_TARGETS) - {self_integrity.BOOTSTRAP}
        if changed != expected:
            raise AdoptionRejected(f"Provider integrity protected delta differs: {sorted(changed)}")
        if set(self_integrity.subjects()) != set(_self_baseline_hashes(root)) | set(PHASE6_PROVIDER_INTEGRITY_DEPENDENCIES):
            raise AdoptionRejected("Provider integrity protection scope differs")
        block = ("    # Founder-approved Phase6 Provider execution integrity dependencies.\n" +
                 "".join(f'    "{path}",\n' for path in
                         PHASE6_PROVIDER_INTEGRITY_DEPENDENCIES + PHASE6_PROVIDER_INTEGRITY_CACHE_PATHS)).encode()
        policy_bytes = (root / "harness/policy.py").read_bytes()
        if policy_bytes.count(block) != 1 or _sha(policy_bytes.replace(block, b"", 1)) != old.get("harness/policy.py"):
            raise AdoptionRejected("unrelated Provider integrity policy change")
        before = json.loads((recovery.latest_lkg(root) / "files/.claude/settings.json").read_text())
        expected_settings = json.loads(json.dumps(before))
        deny = expected_settings.setdefault("permissions", {}).setdefault("deny", [])
        pairs = []
        for path in PHASE6_PROVIDER_INTEGRITY_DEPENDENCIES + PHASE6_PROVIDER_INTEGRITY_CACHE_PATHS:
            pattern = path + "**" if path.endswith("/") else path
            for tool in ("Edit", "Write"):
                entry = f"{tool}(./{pattern})"
                if entry not in deny:
                    pairs.append(entry)
        # Preserve the exact pre-existing permission/hook values and order;
        # the new pairs sit after the existing Harness bytecode boundary.
        at = deny.index("Write(./harness/__pycache__/**)") + 1
        deny[at:at] = pairs
        if json.loads((root / ".claude/settings.json").read_text()) != expected_settings:
            raise AdoptionRejected("unrelated Provider integrity native permission change")
        return {path: _sha((root / path).read_bytes()) for path in PHASE6_PROVIDER_INTEGRITY_TARGETS}
    if version == 21:
        if changed != set(PHASE6_DELIVERY_RECOVERY_TARGETS):
            raise AdoptionRejected("delivery recovery protected delta differs")
        if set(self_integrity.subjects()) != set(_self_baseline_hashes(root)):
            raise AdoptionRejected("delivery recovery changed SELF_INTEGRITY scope")
        return {path: _sha((root / path).read_bytes()) for path in PHASE6_DELIVERY_RECOVERY_TARGETS}
    if version == 20:
        expected = set(PHASE6_WEB_AUTH_TARGETS) - {self_integrity.BOOTSTRAP}
        if changed != expected:
            raise AdoptionRejected(f"Web auth protected delta differs: {sorted(changed)}")
        if set(self_integrity.subjects()) != set(_self_baseline_hashes(root)) | set(PHASE6_WEB_AUTH_DEPENDENCIES):
            raise AdoptionRejected("Web auth protection scope differs")
        policy_bytes = (root / "harness/policy.py").read_bytes()
        block = ("    # Founder-approved Phase6 Web authentication/receipt decision dependencies.\n" +
                 "".join(f'    "{path}",\n' for path in PHASE6_WEB_AUTH_DEPENDENCIES)).encode()
        if policy_bytes.count(block) != 1 or _sha(policy_bytes.replace(block, b"", 1)) != old.get("harness/policy.py"):
            raise AdoptionRejected("unrelated Web auth protection policy change")
        return {path: _sha((root / path).read_bytes()) for path in PHASE6_WEB_AUTH_TARGETS}
    if version in (18, 19):
        scoped = PHASE6_SERIAL_REWORK_TARGETS if version == 19 else PHASE6_OUTCOME_REWORK_TARGETS
        if changed != set(scoped):
            raise AdoptionRejected("outcome rework protected delta differs")
        if set(self_integrity.subjects()) != set(_self_baseline_hashes(root)):
            raise AdoptionRejected("outcome rework changed SELF_INTEGRITY scope")
        return {path: _sha((root / path).read_bytes())
                for path in scoped}
    # The existing subject declaration is reviewed explicitly but is not
    # itself newly added to protected paths. Removing a recorded subject is
    # already rejected by SELF_INTEGRITY's exact recorded/current scope check.
    targets = (PHASE6_SOURCE_REUSE_PROTECTION_TARGETS if version in (16, 17) else
               PHASE6_SOURCE_REUSE_PROTECTION_V15_TARGETS if version == 15 else
               PHASE6_SOURCE_REUSE_PROTECTION_V14_TARGETS)
    expected = set(targets) - {self_integrity.BOOTSTRAP}
    if changed != expected:
        raise AdoptionRejected(f"Project source reuse protected delta differs: {sorted(changed)}")
    required = {"company/project_source_reuse.py", "harness/execution_authority.py",
                "company/adapters/engineering.py", "harness/source_root.py"}
    if (set(self_integrity.subjects()) != set(_self_baseline_hashes(root)) | required
            or not required <= live):
        raise AdoptionRejected("source reuse dependencies lack existing protection coverage")
    additions = (
        b'    "company/project_source_reuse.py",  # exact promoted source eligibility; Founder-approved dependency protection\n',
        b'    "harness/execution_authority.py",  # claims and current-source outcome admission\n',
        b'    "company/adapters/engineering.py",  # source reuse Harness binding; Founder-approved dependency protection\n',
        b'    "harness/source_root.py",  # canonical Project source selection; Founder-approved dependency protection\n',
    )
    policy_bytes = (root / "harness/policy.py").read_bytes()
    for line in additions:
        if policy_bytes.count(line) != 1:
            raise AdoptionRejected("source reuse protection declaration is not exact")
        policy_bytes = policy_bytes.replace(line, b"", 1)
    if _sha(policy_bytes) != old.get("harness/policy.py"):
        raise AdoptionRejected("unrelated protection policy change")
    return {path: _sha((root / path).read_bytes()) for path in targets}


def _source_reuse_adoption_version(root: Path) -> int:
    old = _lkg_hashes(root)
    changed = {path for path in set(promotion.trust_root_files(root)) | set(old)
               if old.get(path) != (_sha((root / path).read_bytes())
                                   if (root / path).is_file() else None)}
    if set(PHASE6_PROVIDER_INTEGRITY_DEPENDENCIES) <= changed:
        return 22
    if changed == set(PHASE6_DELIVERY_RECOVERY_TARGETS):
        return 21
    if set(PHASE6_WEB_AUTH_DEPENDENCIES) <= changed:
        return 20
    if changed == set(PHASE6_SERIAL_REWORK_TARGETS):
        return 19
    return 18 if changed == set(PHASE6_OUTCOME_REWORK_TARGETS) else 17


def _accepted_target_hashes(root: Path) -> dict[str, str]:
    current = {path: _sha((root / path).read_bytes()) for path in STAGE_D_TARGETS}
    if any(current[path] != FOUNDER_ACCEPTED_HASHES[path]
           for path in (TARGETS[0], TARGETS[2], TARGETS[3])):
        raise AdoptionRejected("Founder-accepted protected bytes changed")
    if current[TARGETS[1]] != PROMOTION_STAGE_D_REPAIR_SHA256:
        raise AdoptionRejected("promotion.py differs from the Stage D policy repair")
    if current[STAGE_D_REPAIR_TARGET] != TRUST_MONOTONIC_STAGE_D_REPAIR_SHA256:
        raise AdoptionRejected("trust_monotonic.py differs from the Stage D probe repair")
    policy_body = (root / TARGETS[4]).read_bytes()
    if (policy_body.count(POLICY_INFRA_LINE) != 1
            or _sha(policy_body.replace(POLICY_INFRA_LINE, b"", 1))
            != FOUNDER_ACCEPTED_HASHES[TARGETS[4]]):
        raise AdoptionRejected("policy.py differs beyond the new adoption guard")
    return current


def _company_session_id(root: Path) -> str:
    path = root / "_workspace/harness.db"
    with sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True) as conn:
        row = conn.execute(
            "SELECT company_session_id FROM company_sessions WHERE status='ACTIVE' "
            "ORDER BY created_at DESC LIMIT 1").fetchone()
    if row is None:
        raise AdoptionRejected("active Company Session is required")
    return str(row[0])


def candidate_path(root: Path, candidate_id: str) -> Path:
    if not candidate_id.startswith("tra_") or len(candidate_id) != 28 or any(
            char not in "0123456789abcdef" for char in candidate_id[4:]):
        raise AdoptionRejected("candidate_id invalid")
    return root / STORE / f"{candidate_id}.json"


def load_candidate(root: Path, candidate_id: str) -> dict:
    try:
        candidate = json.loads(candidate_path(root, candidate_id).read_text(encoding="utf-8"))
        manifest = candidate["manifest"]
        digest = _sha(_canonical(manifest))
        version = manifest.get("schema_version")
        stage_d = version == 2
        paths = (PHASE6_PROVIDER_INTEGRITY_TARGETS if version == 22 else
                 PHASE6_DELIVERY_RECOVERY_TARGETS if version == 21 else
                 PHASE6_WEB_AUTH_TARGETS if version == 20 else
                 PHASE6_SERIAL_REWORK_TARGETS if version == 19 else
                 PHASE6_OUTCOME_REWORK_TARGETS if version == 18 else
                 PHASE6_SOURCE_REUSE_PROTECTION_TARGETS if version in (16, 17) else
                 PHASE6_SOURCE_REUSE_PROTECTION_V15_TARGETS if version == 15 else
                 PHASE6_SOURCE_REUSE_PROTECTION_V14_TARGETS if version == 14 else
                 PHASE6_PROJECT_SOURCE_REUSE_TARGETS if version == 13 else
                 PHASE6_REVIEW_FRESHNESS_TARGETS if version == 12 else
                 PHASE6_FINAL_GATE_LINEAGE_TARGETS if version == 11 else
                 PHASE6_EVIDENCE_RECONCILIATION_TARGETS if version == 10 else
                 PHASE6_DESIGN_REWORK_TARGETS if version == 9 else
                 PHASE6_CROSS_ROOT_TARGETS if version == 8 else
                 PHASE5_REVIEW_TARGETS if version == 7 else
                 PHASE5_TARGETS if version == 6 else
                 PHASE3_TARGETS if version == 5 else
                 PHASE2_TARGETS if version == 4 else PHASE1_TARGETS
                 if version == 3 else STAGE_D_TARGETS if stage_d else TARGETS)
        if (candidate["candidate_id"] != "tra_" + digest[:24]
                or candidate["manifest_hash"] != digest
                or candidate["candidate_id"] != candidate_id
                or version not in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22)
                or tuple(item["path"] for item in manifest["targets"]) != paths):
            raise AdoptionRejected("candidate manifest integrity failed")
        if version in (11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22):
            semantics = (PHASE6_PROVIDER_INTEGRITY_SEMANTICS if version == 22 else
                         PHASE6_DELIVERY_RECOVERY_SEMANTICS if version == 21 else
                         PHASE6_WEB_AUTH_SEMANTICS if version == 20 else
                         PHASE6_SERIAL_REWORK_SEMANTICS if version == 19 else
                         PHASE6_OUTCOME_REWORK_SEMANTICS if version == 18 else
                         PHASE6_SOURCE_REUSE_PROTECTION_SEMANTICS if version == 17 else
                         PHASE6_SOURCE_REUSE_PROTECTION_V16_SEMANTICS if version == 16 else
                         PHASE6_SOURCE_REUSE_PROTECTION_V15_SEMANTICS if version == 15 else
                         PHASE6_SOURCE_REUSE_PROTECTION_V14_SEMANTICS if version == 14 else
                         PHASE6_PROJECT_SOURCE_REUSE_SEMANTICS if version == 13 else
                         PHASE6_REVIEW_FRESHNESS_SEMANTICS if version == 12 else
                         PHASE6_FINAL_GATE_LINEAGE_SEMANTICS)
            decision = ("PHASE6_PROVIDER_INTEGRITY_ADOPTION" if version == 22 else
                        "PHASE6_DELIVERY_RECOVERY_ADOPTION" if version == 21 else
                        "PHASE6_WEB_AUTH_ADOPTION" if version == 20 else
                        "PHASE6_SERIAL_REWORK_ADOPTION" if version == 19 else
                        "PHASE6_OUTCOME_REWORK_ADOPTION" if version == 18 else
                        "PHASE6_SOURCE_REUSE_PROTECTION_ADOPTION" if version in (14, 15, 16, 17) else
                        "PHASE6_PROJECT_SOURCE_REUSE_ADOPTION" if version == 13 else
                        "PHASE6_REVIEW_FRESHNESS_ADOPTION" if version == 12 else
                        "PHASE6_FINAL_GATE_LINEAGE_ADOPTION")
            history = ("CURRENT TRUSTED BASELINE; FOUNDER-APPROVED PROVIDER EXECUTION INTEGRITY" if version == 22 else
                       "CURRENT TRUSTED BASELINE; EXACT CURRENT DELIVERY EVIDENCE AND RELEASE OUTCOME" if version == 21 else
                       "CURRENT TRUSTED BASELINE; AUTHENTICATED WEB APPROVAL INTEGRITY" if version == 20 else
                       "CURRENT TRUSTED BASELINE; EXACT RESOLVED SERIAL REWORK" if version == 19 else
                       "CURRENT TRUSTED BASELINE; EXACT ARTIFACT AND MEASURED TEST REWORK" if version == 18 else
                       "CURRENT TRUSTED BASELINE; FOUNDER-APPROVED SOURCE REUSE DEPENDENCY PROTECTION" if version in (14, 15, 16, 17) else
                       "CURRENT TRUSTED BASELINE; PROMOTED PROJECT SOURCE REUSE" if version == 13 else
                       "CURRENT TRUSTED BASELINE; EXACT ARTIFACT REVIEW FRESHNESS" if version == 12 else
                       "CURRENT TRUSTED BASELINE; EXACT PROJECT DESIGN LINEAGE")
            if (version == 18 and manifest.get("phase6_outcome_rework_change") ==
                    PHASE6_OUTCOME_REWORK_LEGACY_SEMANTICS):
                semantics = PHASE6_OUTCOME_REWORK_LEGACY_SEMANTICS
                history = "CURRENT TRUSTED BASELINE; EXACT SAME-SOURCE ARTIFACT REWORK"
            elif (version == 18 and manifest.get("phase6_outcome_rework_change") ==
                    PHASE6_OUTCOME_REWORK_PRE_RELEASE_SEMANTICS):
                semantics = PHASE6_OUTCOME_REWORK_PRE_RELEASE_SEMANTICS
            change_key = ("phase6_provider_integrity_change" if version == 22 else
                          "phase6_delivery_recovery_change" if version == 21 else
                          "phase6_web_auth_change" if version == 20 else
                          "phase6_serial_rework_change" if version == 19 else
                          "phase6_outcome_rework_change" if version == 18 else
                          "phase6_source_reuse_protection_change" if version in (14, 15, 16, 17) else
                          "phase6_project_source_reuse_change" if version == 13 else
                          "phase6_review_freshness_change" if version == 12 else
                          "phase6_final_gate_lineage_change")
            if (any(set(item) != {"path", "decision", "baseline_sha256",
                                   "current_sha256", "semantic_change",
                                   "historical_provenance", "accepted_tradeoff"}
                    or item["decision"] != decision
                    or item["semantic_change"] !=
                    semantics[item["path"]]
                    or item["historical_provenance"] !=
                    history
                    or item["accepted_tradeoff"] != "No intentional trust reduction"
                    or (item["baseline_sha256"] is not None and not re.fullmatch(
                        r"[0-9a-f]{64}", item["baseline_sha256"]))
                    or not re.fullmatch(r"[0-9a-f]{64}", item["current_sha256"])
                    for item in manifest["targets"])
                    or manifest.get(change_key) != semantics):
                raise AdoptionRejected("Phase 6 final Gate lineage target is not exact")
        elif version == 10:
            if (any(set(item) != {"path", "decision", "baseline_sha256",
                                   "current_sha256", "semantic_change",
                                   "historical_provenance", "accepted_tradeoff"}
                    or item["decision"] != "PHASE6_EVIDENCE_RECONCILIATION_ADOPTION"
                    or item["semantic_change"] !=
                    PHASE6_EVIDENCE_RECONCILIATION_SEMANTICS[item["path"]]
                    or item["historical_provenance"] !=
                    "CURRENT TRUSTED BASELINE; EXACT EVIDENCE RECONCILIATION"
                    or item["accepted_tradeoff"] != "No intentional trust reduction"
                    or (item["baseline_sha256"] is not None and not re.fullmatch(
                        r"[0-9a-f]{64}", item["baseline_sha256"]))
                    or not re.fullmatch(r"[0-9a-f]{64}", item["current_sha256"])
                    for item in manifest["targets"])
                    or manifest.get("phase6_evidence_reconciliation_change") !=
                    PHASE6_EVIDENCE_RECONCILIATION_SEMANTICS):
                raise AdoptionRejected("Phase 6 evidence reconciliation target is not exact")
        elif version == 9:
            if (any(set(item) != {"path", "decision", "baseline_sha256",
                                   "current_sha256", "semantic_change",
                                   "historical_provenance", "accepted_tradeoff"}
                    or item["decision"] != "PHASE6_DESIGN_REWORK_ADOPTION"
                    or item["semantic_change"] !=
                    PHASE6_DESIGN_REWORK_SEMANTICS[item["path"]]
                    or item["historical_provenance"] !=
                    "CURRENT TRUSTED BASELINE; DESIGN REWORK CONTRACT"
                    or item["accepted_tradeoff"] != "No intentional trust reduction"
                    or (item["baseline_sha256"] is not None and not re.fullmatch(
                        r"[0-9a-f]{64}", item["baseline_sha256"]))
                    or not re.fullmatch(r"[0-9a-f]{64}", item["current_sha256"])
                    for item in manifest["targets"])
                    or manifest.get("phase6_design_rework_change") !=
                    PHASE6_DESIGN_REWORK_SEMANTICS):
                raise AdoptionRejected("Phase 6 Design Rework adoption target is not exact")
        elif version == 8:
            if (any(set(item) != {"path", "decision", "baseline_sha256",
                                   "current_sha256", "semantic_change",
                                   "historical_provenance", "accepted_tradeoff"}
                    or item["decision"] != "PHASE6_CROSS_ROOT_ADOPTION"
                    or item["semantic_change"] !=
                    PHASE6_CROSS_ROOT_SEMANTICS[item["path"]]
                    or item["historical_provenance"] !=
                    "CURRENT TRUSTED BASELINE; CROSS-ROOT CONTRACT AND PENDING PROTECTED DELTAS"
                    or item["accepted_tradeoff"] != (
                        PHASE6_TAILNET_TRADEOFF
                        if item["path"] == "harness/trust_root_adoption.py"
                        else "No intentional trust reduction")
                    or (item["baseline_sha256"] is not None and not re.fullmatch(
                        r"[0-9a-f]{64}", item["baseline_sha256"]))
                    or not re.fullmatch(r"[0-9a-f]{64}", item["current_sha256"])
                    for item in manifest["targets"])
                    or manifest.get("phase6_cross_root_change") !=
                    PHASE6_CROSS_ROOT_SEMANTICS):
                raise AdoptionRejected("Phase 6 cross-root adoption target is not exact")
        elif version == 7:
            if (any(set(item) != {"path", "decision", "baseline_sha256",
                                   "current_sha256", "semantic_change",
                                   "historical_provenance", "accepted_tradeoff"}
                    or item["decision"] != "PHASE5_PRODUCT_REVIEW_ADOPTION"
                    or item["semantic_change"] != PHASE5_REVIEW_SEMANTICS[item["path"]]
                    or item["historical_provenance"] !=
                    "CURRENT TRUSTED BASELINE; NEW PHASE 5 REVIEW INTEGRATION"
                    or item["accepted_tradeoff"] != "No intentional trust reduction"
                    or (item["baseline_sha256"] is not None and not re.fullmatch(
                        r"[0-9a-f]{64}", item["baseline_sha256"]))
                    or not re.fullmatch(r"[0-9a-f]{64}", item["current_sha256"])
                    for item in manifest["targets"])
                    or manifest.get("phase5_review_change") != PHASE5_REVIEW_SEMANTICS):
                raise AdoptionRejected("Phase 5 Product Review adoption target is not exact")
        elif version == 6:
            if (any(set(item) != {"path", "decision", "baseline_sha256",
                                   "current_sha256", "semantic_change",
                                   "historical_provenance", "accepted_tradeoff"}
                    or item["decision"] != "PHASE5_PLANNING_QUALITY_ADOPTION"
                    or item["semantic_change"] != PHASE5_SEMANTICS[item["path"]]
                    or item["historical_provenance"] !=
                    "CURRENT TRUSTED BASELINE; NEW PHASE 5 CHANGE"
                    or item["accepted_tradeoff"] != "No intentional trust reduction"
                    or (item["baseline_sha256"] is not None and not re.fullmatch(
                        r"[0-9a-f]{64}", item["baseline_sha256"]))
                    or not re.fullmatch(r"[0-9a-f]{64}", item["current_sha256"])
                    for item in manifest["targets"])
                    or manifest.get("phase5_change") != PHASE5_SEMANTICS):
                raise AdoptionRejected("Phase 5 planning adoption target is not exact")
        elif version == 5:
            if (any(set(item) != {"path", "decision", "baseline_sha256",
                                   "current_sha256", "semantic_change",
                                   "historical_provenance", "accepted_tradeoff"}
                    or item["decision"] != "PHASE3_ENGINEERING_QUALITY_ADOPTION"
                    or item["semantic_change"] != PHASE3_SEMANTICS[item["path"]]
                    or item["historical_provenance"] !=
                    "CURRENT TRUSTED BASELINE; NEW PHASE 3 CHANGE"
                    or item["accepted_tradeoff"] != "No intentional trust reduction"
                    or (item["baseline_sha256"] is not None and not re.fullmatch(
                        r"[0-9a-f]{64}", item["baseline_sha256"]))
                    or not re.fullmatch(r"[0-9a-f]{64}", item["current_sha256"])
                    for item in manifest["targets"])
                    or manifest.get("phase3_change") != PHASE3_SEMANTICS):
                raise AdoptionRejected("Phase 3 quality adoption target is not exact")
        elif version == 4:
            if (any(set(item) != {"path", "decision", "baseline_sha256",
                                   "current_sha256", "semantic_change",
                                   "historical_provenance", "accepted_tradeoff"}
                    or item["decision"] != "PHASE2_DESIGN_UX_QUALITY_ADOPTION"
                    or item["semantic_change"] != PHASE2_SEMANTICS[item["path"]]
                    or item["historical_provenance"] !=
                    "CURRENT TRUSTED BASELINE; NEW PHASE 2 CHANGE"
                    or item["accepted_tradeoff"] != "No intentional trust reduction"
                    or (item["baseline_sha256"] is not None and not re.fullmatch(
                        r"[0-9a-f]{64}", item["baseline_sha256"]))
                    or not re.fullmatch(r"[0-9a-f]{64}", item["current_sha256"])
                    for item in manifest["targets"])
                    or manifest.get("phase2_change") != PHASE2_SEMANTICS):
                raise AdoptionRejected("Phase 2 quality adoption target is not exact")
        elif version == 3:
            if (any(set(item) != {"path", "decision", "baseline_sha256",
                                   "current_sha256", "semantic_change",
                                   "historical_provenance", "accepted_tradeoff"}
                    or item["decision"] != "PHASE1_DELIVERY_GATE_REPAIR"
                    or item["semantic_change"] != PHASE1_SEMANTICS[item["path"]]
                    or item["historical_provenance"] != "CURRENT TRUSTED BASELINE; NEW PHASE 1 CHANGE"
                    or item["accepted_tradeoff"] != "No intentional trust reduction"
                    or (item["baseline_sha256"] is not None and not re.fullmatch(
                        r"[0-9a-f]{64}", item["baseline_sha256"]))
                    or not re.fullmatch(r"[0-9a-f]{64}", item["current_sha256"])
                    for item in manifest["targets"])
                    or manifest.get("phase1_change") != PHASE1_SEMANTICS):
                raise AdoptionRejected("Phase 1 Gate adoption target is not exact")
        elif (any(item["decision"] != "ACCEPT_CURRENT"
                  for item in manifest["targets"][:len(TARGETS)])
              or any(item["founder_accepted_sha256"] != FOUNDER_ACCEPTED_HASHES[item["path"]]
                     for item in manifest["targets"][:len(TARGETS)])
              or any(item["historical_provenance"] != HISTORY[item["path"]]
                     or item["accepted_tradeoff"] != TRADEOFFS[item["path"]]
                     or item["semantic_change"] != SEMANTIC_CHANGES[item["path"]]
                     for item in manifest["targets"][:len(TARGETS)])):
            raise AdoptionRejected("candidate manifest integrity failed")
        if stage_d:
            repair = manifest["targets"][-1]
            if (set(repair) != {"path", "decision", "baseline_sha256",
                                "current_sha256", "semantic_change",
                                "historical_provenance", "accepted_tradeoff"}
                    or repair["path"] != STAGE_D_REPAIR_TARGET
                    or repair["decision"] != "SECURITY_REPAIR_TO_ACCEPTED_BEHAVIOR"
                    or not re.fullmatch(r"[0-9a-f]{64}", repair["baseline_sha256"])
                    or repair["current_sha256"] != TRUST_MONOTONIC_STAGE_D_REPAIR_SHA256
                    or repair["semantic_change"] != STAGE_D_REPAIR["trust_monotonic_change"]
                    or repair["historical_provenance"]
                    != "CURRENT TRUSTED BASELINE; NEW STAGE D REPAIR"
                    or repair["accepted_tradeoff"] != "No intentional trust reduction"
                    or manifest.get("stage_d_repair") != STAGE_D_REPAIR
                    or manifest["targets"][1]["current_sha256"]
                    != PROMOTION_STAGE_D_REPAIR_SHA256):
                raise AdoptionRejected("Stage D repair target is not exact")
        context = manifest.get("founder_decision_context") or {}
        if (context.get("historical_authorization") !=
                "not certified; provenance gaps remain"
                or context.get("authenticated_human_approval") !=
                "required only after independent technical Review PASS"
                or manifest.get("security_repair") != SECURITY_REPAIR
                or manifest.get("legacy_boundary") != LEGACY_BOUNDARY):
            raise AdoptionRejected("candidate conflates historical and current authority")
        return candidate
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise AdoptionRejected("candidate is unavailable or invalid") from exc


def require_current(root: Path, candidate: dict) -> None:
    manifest = candidate["manifest"]
    if (manifest.get("schema_version") in (14, 15, 16, 17, 18, 19, 20, 21, 22) and
            _phase6_source_reuse_protection_current_hashes(root, version=manifest["schema_version"]) != {
                item["path"]: item["current_sha256"] for item in manifest["targets"]}):
        raise AdoptionRejected("Source reuse dependency protection delta changed")
    if (manifest.get("schema_version") == 13 and
            _phase6_project_source_reuse_current_hashes(root) != {
                item["path"]: item["current_sha256"] for item in manifest["targets"]}):
        raise AdoptionRejected("Project source reuse protected delta changed")
    if (manifest.get("schema_version") == 12 and
            _phase6_review_freshness_current_hashes(root) != {
                item["path"]: item["current_sha256"] for item in manifest["targets"]}):
        raise AdoptionRejected("Phase 6 Review freshness protected delta changed")
    paths = tuple(item["path"] for item in manifest["targets"])
    if _company_session_id(root) != manifest["company_session_id"]:
        raise AdoptionRejected("candidate Company Session is stale")
    if _source(root) != manifest["source"]:
        raise AdoptionRejected("candidate source fingerprint is stale")
    for item in manifest["targets"]:
        if _sha((root / item["path"]).read_bytes()) != item["current_sha256"]:
            raise AdoptionRejected(f"accepted target changed: {item['path']}")
    if (manifest.get("schema_version") == 2
            and root == db.project_root().resolve()
            and _accepted_target_hashes(root) != {
            item["path"]: item["current_sha256"] for item in manifest["targets"]}):
        raise AdoptionRejected("candidate differs from Founder-accepted security repair")
    if (manifest.get("schema_version") == 3
            and _phase1_current_hashes(root) != {
            item["path"]: item["current_sha256"] for item in manifest["targets"]}):
        raise AdoptionRejected("Phase 1 protected delta changed")
    if (manifest.get("schema_version") == 4
            and _phase2_current_hashes(root) != {
            item["path"]: item["current_sha256"] for item in manifest["targets"]}):
        raise AdoptionRejected("Phase 2 protected delta changed")
    if (manifest.get("schema_version") == 5
            and _phase3_current_hashes(root) != {
            item["path"]: item["current_sha256"] for item in manifest["targets"]}):
        raise AdoptionRejected("Phase 3 protected delta changed")
    if (manifest.get("schema_version") == 6
            and _phase5_current_hashes(root) != {
            item["path"]: item["current_sha256"] for item in manifest["targets"]}):
        raise AdoptionRejected("Phase 5 protected delta changed")
    if (manifest.get("schema_version") == 7
            and _phase5_review_current_hashes(root) != {
            item["path"]: item["current_sha256"] for item in manifest["targets"]}):
        raise AdoptionRejected("Phase 5 Product Review protected delta changed")
    if (manifest.get("schema_version") == 8
            and _phase6_cross_root_current_hashes(root) != {
            item["path"]: item["current_sha256"] for item in manifest["targets"]}):
        raise AdoptionRejected("Phase 6 cross-root protected delta changed")
    if (manifest.get("schema_version") == 9
            and _phase6_design_rework_current_hashes(root) != {
            item["path"]: item["current_sha256"] for item in manifest["targets"]}):
        raise AdoptionRejected("Phase 6 Design Rework protected delta changed")
    if (manifest.get("schema_version") == 10
            and _phase6_evidence_reconciliation_current_hashes(root) != {
            item["path"]: item["current_sha256"] for item in manifest["targets"]}):
        raise AdoptionRejected("Phase 6 evidence reconciliation protected delta changed")
    if (manifest.get("schema_version") == 11
            and _phase6_final_gate_lineage_current_hashes(root) != {
            item["path"]: item["current_sha256"] for item in manifest["targets"]}):
        raise AdoptionRejected("Phase 6 final Gate lineage protected delta changed")
    if _baseline_hashes(root, paths) != {item["path"]: item["baseline_sha256"]
                                  for item in manifest["targets"]}:
        raise AdoptionRejected("trusted baseline changed since candidate creation")
    evidence = manifest.get("focused_test_evidence") or {}
    if evidence.get("evidence_id"):
        expected_modules = (PHASE6_PROVIDER_INTEGRITY_FOCUSED_MODULES if manifest.get("schema_version") == 22 else
                            PHASE6_WEB_AUTH_FOCUSED_MODULES if manifest.get("schema_version") == 20 else
                            PHASE6_SOURCE_REUSE_FOCUSED_MODULES
                            if manifest.get("schema_version") in (16, 17, 18, 19, 21, 22) else
                            PHASE6_SOURCE_REUSE_V15_FOCUSED_MODULES
                            if manifest.get("schema_version") == 15 else
                            PHASE6_FINAL_GATE_LINEAGE_FOCUSED_MODULES
                            if manifest.get("schema_version") in (11, 12, 13, 14) else
                            PHASE6_CROSS_ROOT_FOCUSED_MODULES
                            if manifest.get("schema_version") == 10 else
                            PHASE6_DESIGN_REWORK_FOCUSED_MODULES
                            if manifest.get("schema_version") == 9 else
                            PHASE6_CROSS_ROOT_FOCUSED_MODULES
                            if manifest.get("schema_version") == 8 else
                            PHASE5_FOCUSED_MODULES
                            if manifest.get("schema_version") in (6, 7) else
                            PHASE3_FOCUSED_MODULES
                            if manifest.get("schema_version") == 5 else
                            PHASE2_FOCUSED_MODULES
                            if manifest.get("schema_version") == 4 else
                            PHASE1_FOCUSED_MODULES
                            if manifest.get("schema_version") == 3 else
                            STAGE_D_FOCUSED_MODULES
                            if manifest.get("schema_version") == 2 else FOCUSED_MODULES)
        if _registered_focused_evidence(
                root, evidence["evidence_id"], expected_modules=expected_modules,
                expected_schema_version=manifest.get("schema_version")) != evidence:
            raise AdoptionRejected("focused test Evidence changed")


def _registered_focused_evidence(
        root: Path, evidence_id: str,
        *, expected_modules: tuple[str, ...] = FOCUSED_MODULES,
        expected_schema_version: int | None = None) -> dict:
    """Resolve the existing Company Session Evidence row and exact test log."""
    if not re.fullmatch(r"ev_[0-9a-f]+", str(evidence_id)):
        raise AdoptionRejected("focused Evidence ID is invalid")
    database = root / "_workspace/harness.db"
    try:
        with sqlite3.connect(f"file:{database.resolve()}?mode=ro", uri=True) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT e.company_session_id,e.artifact_hash,e.status,e.provider,"
                "e.producer,a.path FROM company_evidence_provenance e "
                "JOIN company_artifacts a ON a.artifact_id=e.artifact_id "
                "WHERE e.evidence_id=?", (evidence_id,)).fetchone()
        if (row is None or row["status"] != "PASS" or row["provider"] != "codex"
                or row["producer"] != "trust-root-focused-test-runner"
                or row["company_session_id"] != _company_session_id(root)):
            raise AdoptionRejected("focused Evidence provenance is invalid")
        path = (root / row["path"]).resolve()
        if root not in path.parents or not path.is_file():
            raise AdoptionRejected("focused Evidence artifact is missing")
        body = path.read_bytes()
        if _sha(body) != row["artifact_hash"]:
            raise AdoptionRejected("focused Evidence artifact hash changed")
        payload = json.loads(body)
        if (payload.get("result") != "PASS" or payload.get("returncode") != 0
                or payload.get("company_session_id") != row["company_session_id"]
                or payload.get("source") != _source(root)
                or payload.get("modules") != list(expected_modules)
                or (expected_modules in (STAGE_D_FOCUSED_MODULES,
                                         PHASE1_FOCUSED_MODULES,
                                         PHASE2_FOCUSED_MODULES,
                                         PHASE3_FOCUSED_MODULES,
                                         PHASE5_FOCUSED_MODULES,
                                         PHASE6_CROSS_ROOT_FOCUSED_MODULES,
                                         PHASE6_FINAL_GATE_LINEAGE_FOCUSED_MODULES,
                                         PHASE6_SOURCE_REUSE_FOCUSED_MODULES,
                                         PHASE6_SOURCE_REUSE_V15_FOCUSED_MODULES,
                                         PHASE6_WEB_AUTH_FOCUSED_MODULES,
                                         PHASE6_PROVIDER_INTEGRITY_FOCUSED_MODULES,
                                         PHASE6_DESIGN_REWORK_FOCUSED_MODULES)
                    and (payload.get("schema_version") != (
                        expected_schema_version if expected_schema_version is not None else
                        9 if expected_modules == PHASE6_DESIGN_REWORK_FOCUSED_MODULES else
                        8 if expected_modules == PHASE6_CROSS_ROOT_FOCUSED_MODULES else
                        6 if expected_modules == PHASE5_FOCUSED_MODULES else
                        5 if expected_modules == PHASE3_FOCUSED_MODULES else
                        4 if expected_modules == PHASE2_FOCUSED_MODULES else
                        3 if expected_modules == PHASE1_FOCUSED_MODULES else 2)
                         or payload.get("test_source") != payload.get("source")
                         or not isinstance(payload.get("test_workspace"), str)
                         or (root == db.project_root().resolve()
                             and Path(payload["test_workspace"]).resolve() == root)))
                or not isinstance(payload.get("pass_count"), int)
                or payload["pass_count"] < 1):
            raise AdoptionRejected("focused Evidence does not validate current source")
        result = {"evidence_id": evidence_id, "artifact_path": row["path"],
                  "artifact_sha256": row["artifact_hash"],
                  "source_sha256": payload["source_sha256"],
                  "commands": payload["commands"],
                  "pass_count": payload["pass_count"],
                  "fail_count": payload["fail_count"], "result": payload["result"]}
        if expected_schema_version in (11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22):
            if not isinstance(payload["commands"], list):
                raise AdoptionRejected("focused command list is invalid")
            result["command_count"] = len(payload["commands"])
        return result
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError) as exc:
        raise AdoptionRejected("focused Evidence cannot be verified") from exc


def _final_unittest_counts(output: str) -> tuple[int, int] | None:
    """Count only the final unittest summary, not nested subprocess output."""
    summaries = re.findall(r"(?m)^Ran (\d+) tests? in", output)
    completions = re.findall(r"(?m)^OK(?: \(skipped=(\d+)\))?\s*$",
                             output.rstrip())
    if not summaries or not completions:
        return None
    tests = int(summaries[-1])
    skipped = int(completions[-1] or 0)
    return (tests, skipped) if skipped <= tests else None


def record_focused_tests(root: Path, *, test_root: Path | None = None,
                         phase1: bool = False,
                         phase2: bool = False,
                         phase3: bool = False,
                         phase5: bool = False,
                         phase5_review: bool = False,
                         phase6_cross_root: bool = False,
                         phase6_design_rework: bool = False,
                         phase6_evidence_reconciliation: bool = False,
                         phase6_final_gate_lineage: bool = False,
                         phase6_review_freshness: bool = False,
            phase6_project_source_reuse: bool = False) -> dict:
    """Run the fixed existing focused pack and register its transcript as Evidence."""
    from company_session.store import SessionStore
    root = Path(root).resolve()
    before = _source(root)
    test_root = Path(test_root).resolve() if test_root is not None else root
    if root == db.project_root().resolve() and test_root == root:
        raise AdoptionRejected("production focused Evidence requires an isolated test root")
    if (test_root != root
            and (root in test_root.parents or test_root in root.parents)):
        raise AdoptionRejected("test workspace must be separate from production source")
    mutable = test_root / "_workspace"
    if mutable.is_symlink() or (mutable.exists()
            and (root / "_workspace").resolve() == mutable.resolve()):
        raise AdoptionRejected("test workspace shares production mutable state")
    if _source(test_root) != before:
        raise AdoptionRejected("test workspace source differs from adoption source")
    session_id = _company_session_id(root)
    if sum((phase1, phase2, phase3, phase5, phase5_review,
            phase6_cross_root, phase6_design_rework,
            phase6_evidence_reconciliation,
            phase6_final_gate_lineage, phase6_review_freshness, phase6_project_source_reuse)) > 1:
        raise AdoptionRejected("choose one scoped adoption phase")
    modules = (PHASE6_PROVIDER_INTEGRITY_FOCUSED_MODULES
               if phase6_project_source_reuse and _source_reuse_adoption_version(root) == 22 else
               PHASE6_WEB_AUTH_FOCUSED_MODULES
               if phase6_project_source_reuse and _source_reuse_adoption_version(root) == 20 else
               PHASE6_SOURCE_REUSE_FOCUSED_MODULES if phase6_project_source_reuse else
               PHASE6_FINAL_GATE_LINEAGE_FOCUSED_MODULES
               if phase6_final_gate_lineage or phase6_review_freshness else
               PHASE6_CROSS_ROOT_FOCUSED_MODULES
               if phase6_evidence_reconciliation else
               PHASE6_DESIGN_REWORK_FOCUSED_MODULES if phase6_design_rework else
               PHASE6_CROSS_ROOT_FOCUSED_MODULES if phase6_cross_root else
               PHASE5_FOCUSED_MODULES if phase5 or phase5_review else
               PHASE3_FOCUSED_MODULES if phase3 else
               PHASE2_FOCUSED_MODULES if phase2 else
               PHASE1_FOCUSED_MODULES if phase1 else STAGE_D_FOCUSED_MODULES)
    test_env = dict(os.environ, PYTHONPATH=str(test_root))
    if phase3 or phase5 or phase5_review:
        test_env["RUN_EQK_DOGFOOD"] = "1"
    commands = []
    outputs = []
    pass_count = 0
    skip_count = 0
    failed = False
    for module in modules:
        argv = [sys.executable, "-m", "unittest", module, "-q"]
        completed = subprocess.run(argv, cwd=test_root, env=test_env, capture_output=True,
                                   text=True, timeout=600, check=False)
        output = completed.stdout + completed.stderr
        outputs.append(f"[{module}]\n{output}")
        commands.append(" ".join(argv))
        counts = _final_unittest_counts(output)
        if completed.returncode != 0 or counts is None:
            failed = True
            break
        module_tests, module_skips = counts
        skip_count += module_skips
        pass_count += module_tests - module_skips
    after = _source(root)
    test_after = _source(test_root)
    output = "\n".join(outputs)[-100000:]
    if before != after or before != test_after or failed:
        raise AdoptionRejected("focused test pack failed or source changed: "
                               + output[-3000:])
    artifact = {"schema_version": _source_reuse_adoption_version(root) if phase6_project_source_reuse else 12 if phase6_review_freshness else 11 if phase6_final_gate_lineage else 10 if phase6_evidence_reconciliation else 9 if phase6_design_rework else 8 if phase6_cross_root else 7 if phase5_review else 6 if phase5 else 5 if phase3 else 4 if phase2 else 3 if phase1 else 2,
                "company_session_id": session_id,
                "source": before, "test_source": test_after,
                "test_workspace": str(test_root),
                "modules": list(modules),
                "argv": commands, "result": "PASS", "returncode": 0,
                "source_sha256": before["source_sha256"],
                "commands": commands, "fail_count": 0,
                "pass_count": pass_count, "skip_count": skip_count,
                "output": output}
    relative = STORE / "test-runs" / f"{uuid.uuid4().hex}.json"
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        json.dump(artifact, handle, ensure_ascii=False, sort_keys=True, indent=2)
        handle.write("\n")
    store = SessionStore(root)
    receipt = store.register_evidence(
        session_id, artifact_path=relative.as_posix(), provider="codex",
        producer="trust-root-focused-test-runner", status="PASS",
        expected_version=store.state_version(session_id),
        validator="; ".join(commands))
    return {"evidence_id": receipt["evidence_id"],
            "artifact_path": relative.as_posix(),
            "artifact_sha256": receipt["artifact_hash"],
            "source_sha256": before["source_sha256"],
            "pass_count": artifact["pass_count"]}


def _task_for_candidate(conn: sqlite3.Connection, candidate_id: str):
    matches = []
    for row in conn.execute("SELECT * FROM tasks ORDER BY id"):
        if tasks.validation(row).get("trust_root_candidate_id") == candidate_id:
            matches.append(row)
    if len(matches) != 1:
        raise AdoptionRejected("candidate needs exactly one governed review Task")
    return matches[0]


def require_governed_review(root: Path, candidate: dict) -> dict:
    """Reuse the read-only result's actual two-assignment review validation."""
    from . import read_only_results

    conn = db.connect(root)
    try:
        task = _task_for_candidate(conn, candidate["candidate_id"])
        if (task["status"] != states.COMPLETED
                or tasks.execution_mode(task) != tasks.EXECUTION_MODE_READ_ONLY_REPORT):
            raise AdoptionRejected("governed review Task is not complete")
        checks = read_only_results.evaluate_result(
            conn, root=root, task_id=int(task["id"]))
        if any(not check["ok"] for check in checks):
            raise AdoptionRejected("governed review provenance or freshness failed")
        row = conn.execute("SELECT * FROM task_results WHERE task_id=?",
                           (int(task["id"]),)).fetchone()
        package = json.loads(row["fact_package_json"])
        review = json.loads(row["review_payload_json"])
        adoption = package.get("facts", {}).get("trust_root_adoption")
        if (not isinstance(adoption, dict)
                or adoption.get("candidate_id") != candidate["candidate_id"]
                or adoption.get("manifest_hash") != candidate["manifest_hash"]
                or adoption.get("source") != candidate["manifest"]["source"]
                or review.get("verdict") != "PASS"
                or any(review.get("adoption_checks", {}).get(key) is not True
                       for key in ADOPTION_CHECKS)):
            raise AdoptionRejected("review did not approve the exact adoption target")
        validate_review_contract(adoption, review)
        return {"task_id": int(task["id"]), "result_id": row["result_id"],
                "supervisor_run_id": row["supervisor_run_id"],
                "execution_unit_id": row["execution_unit_id"],
                "reviewer_assignment_id": review["_execution"]["runtime_assignment"]["assignment_id"]}
    finally:
        conn.close()


def target_id(candidate: dict) -> int:
    return int(candidate["manifest_hash"][:15], 16)


def require_authority(root: Path, candidate: dict, receipt_id: str) -> dict:
    """Verify an exact successful authenticated Web command, never a label."""
    from web_control_plane.operator_auth import (
        OperatorAuthStore, PrincipalRegistry, AuthenticationError, AuthorizationError)
    path = root / "_workspace/web_operator_auth.db"
    try:
        store = OperatorAuthStore(path, principals=PrincipalRegistry(
            root / "web_control_plane/human_principals.json"), canonical_root=root)
        row = store.verified_command_receipt(receipt_id)
        session = row["auth_provenance"]["session"]
        result = json.loads(row["result_json"]) if row else None
        if (row is None or session is None or not isinstance(result, dict)
                or row["status"] != "SUCCEEDED" or row["http_status"] != 200
                or row["command_name"] != COMMAND
                or row["target_type"] != "trust_root_candidate"
                or row["target_id"] != target_id(candidate)
                or row["expected_revision"] != candidate["manifest_hash"]
                or row["company_session_id"] != candidate["manifest"]["company_session_id"]
                or session["company_session_id"] != row["company_session_id"]
                or session["principal_id"] != row["principal_id"]
                or row["principal_id"] != "human_founder"
                or row["auth_provenance"]["authentication_method"] != "TAILSCALE_SERVE_UNIX_PEER"
                or SCOPE not in json.loads(session["scopes_json"])
                or result.get("candidate_id") != candidate["candidate_id"]
                or result.get("manifest_hash") != candidate["manifest_hash"]
                or result.get("source") != candidate["manifest"]["source"]
                or result.get("targets") != candidate["manifest"]["targets"]
                or not isinstance(result.get("review"), dict)
                or result.get("principal_id") != row["principal_id"]):
            raise AdoptionRejected("authenticated adoption receipt is missing or mismatched")
        return {"receipt_id": receipt_id, "principal_id": row["principal_id"],
                "created_at": row["created_at"], "review_binding": result["review"]}
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError,
            AuthenticationError, AuthorizationError) as exc:
        raise AdoptionRejected("authenticated adoption receipt cannot be verified") from exc


def require_snapshot_allowed(root: Path, candidate_id: str, receipt_id: str) -> None:
    """The sole damaged-LKG exception: approved exact source after self-record."""
    candidate = load_candidate(root, candidate_id)
    if _source(root) != candidate["manifest"]["source"]:
        raise AdoptionRejected("approved source changed before LKG snapshot")
    review = require_governed_review(root, candidate)
    authority = require_authority(root, candidate, receipt_id)
    if authority["review_binding"] != review:
        raise AdoptionRejected("approval does not bind the current governed Review")
    old = {item["path"]: item["baseline_sha256"]
           for item in candidate["manifest"]["targets"]}
    current = {item["path"]: item["current_sha256"]
               for item in candidate["manifest"]["targets"]}
    paths = tuple(old)
    self_paths = tuple(path for path in paths if path in self_integrity.subjects())
    recorded = _baseline_hashes(root, paths)
    self_recorded = _self_baseline_hashes(root)
    if (any(recorded[path] != old[path] for path in paths if path not in self_paths)
            or any(self_recorded.get(path) != current[path] for path in self_paths)
            or not self_integrity.verify(root).ok):
        raise AdoptionRejected("self-integrity admission must precede LKG admission")


def apply(root: Path, candidate_id: str, receipt_id: str) -> dict:
    """Advance only the exact reviewed/approved bytes; a retry is harmless."""
    root = Path(root).resolve()
    candidate = load_candidate(root, candidate_id)
    try:
        lock = promotion._acquire_source_cas(
            root, candidate["manifest"]["source"]["source_sha256"])
    except promotion.PromotionError as exc:
        raise AdoptionRejected(str(exc)) from exc
    try:
        return _apply_locked(root, candidate, receipt_id)
    finally:
        fcntl.flock(lock, fcntl.LOCK_UN)
        os.close(lock)


def _apply_locked(root: Path, candidate: dict, receipt_id: str) -> dict:
    candidate_id = candidate["candidate_id"]
    # A finished retry is safe only while every accepted byte and the complete
    # source identity still match the original approval.
    if _source(root) != candidate["manifest"]["source"]:
        raise AdoptionRejected("approved source changed")
    authority = require_authority(root, candidate, receipt_id)
    review = require_governed_review(root, candidate)
    if authority["review_binding"] != review:
        raise AdoptionRejected("approval does not bind the current governed Review")
    old = {item["path"]: item["baseline_sha256"]
           for item in candidate["manifest"]["targets"]}
    new = {item["path"]: item["current_sha256"]
           for item in candidate["manifest"]["targets"]}
    paths = tuple(old)
    self_paths = tuple(path for path in paths if path in self_integrity.subjects())
    recorded = _baseline_hashes(root, paths)
    self_recorded = _self_baseline_hashes(root)
    self_new = all(self_recorded.get(path) == new[path] for path in self_paths)
    lkg_old = _lkg_hashes(root)
    # The subject-declaration script is a reviewed source input, not a protected
    # runtime file. Never invent an LKG hash for it or require its nonexistent
    # LKG entry on retry. Its exact bytes remain bound by the full source CAS.
    lkg_paths = tuple(path for path in paths if path in set(promotion.trust_root_files(root)))
    lkg_new = all(lkg_old.get(path) == new[path] for path in lkg_paths)
    if self_new and lkg_new:
        check = self_integrity.verify(root)
        trust = recovery._check_trust_root(root, recovery.latest_lkg(root))
        if not check.ok or not trust.ok:
            raise AdoptionRejected("recorded trust root is unhealthy")
        return {"candidate_id": candidate_id, "manifest_hash": candidate["manifest_hash"],
                "authority": authority, "review": review, "self_integrity": "PASS",
                "already_adopted": True}
    if not self_new:
        if recorded != old:
            raise AdoptionRejected("trusted baseline changed since candidate creation")
        require_current(root, candidate)
        self_integrity.record(root, note=f"trust-root adoption {candidate_id}",
                              adoption=(candidate_id, receipt_id))
    if not lkg_new:
        if any(lkg_old.get(path) != old[path] for path in lkg_paths):
            raise AdoptionRejected("LKG trust-root baseline changed")
        # Reuse the existing provenance-recorded LKG snapshot writer.  No
        # candidate source is promoted or rewritten: this records the exact
        # approved current trust root after self-integrity is healthy.
        promotion.snapshot(root, promotion.new_id("promo"), {},
                           trust_root_adoption=(candidate_id, receipt_id))
    check = self_integrity.verify(root)
    trust = recovery._check_trust_root(root, recovery.latest_lkg(root))
    if (not check.ok or not trust.ok
            or _source(root) != candidate["manifest"]["source"]):
        raise AdoptionRejected("post-adoption integrity or source identity failed")
    return {"candidate_id": candidate_id, "manifest_hash": candidate["manifest_hash"],
            "authority": authority, "review": review, "self_integrity": "PASS",
            "already_adopted": False}


def prepare(root: Path, *, focused_test_evidence: dict | None = None,
            focused_evidence_id: str | None = None,
            phase1: bool = False, phase2: bool = False,
            phase3: bool = False, phase5: bool = False,
            phase5_review: bool = False,
            phase6_cross_root: bool = False,
            phase6_design_rework: bool = False,
            phase6_evidence_reconciliation: bool = False,
            phase6_final_gate_lineage: bool = False,
            phase6_review_freshness: bool = False,
            phase6_project_source_reuse: bool = False) -> dict:
    """Create one immutable candidate and one ordinary governed read-only Task."""
    root = Path(root).resolve()
    if sum((phase1, phase2, phase3, phase5, phase5_review,
            phase6_cross_root, phase6_design_rework,
            phase6_evidence_reconciliation,
            phase6_final_gate_lineage, phase6_review_freshness, phase6_project_source_reuse)) > 1:
        raise AdoptionRejected("choose one scoped adoption phase")
    source = _source(root)
    source_reuse_version = _source_reuse_adoption_version(root) if phase6_project_source_reuse else None
    if focused_evidence_id:
        focused_test_evidence = _registered_focused_evidence(
            root, focused_evidence_id,
            expected_modules=(PHASE6_PROVIDER_INTEGRITY_FOCUSED_MODULES
                              if phase6_project_source_reuse and source_reuse_version == 22 else
                              PHASE6_WEB_AUTH_FOCUSED_MODULES
                              if phase6_project_source_reuse and source_reuse_version == 20 else
                              PHASE6_SOURCE_REUSE_FOCUSED_MODULES if phase6_project_source_reuse else
                              PHASE6_FINAL_GATE_LINEAGE_FOCUSED_MODULES
                              if phase6_final_gate_lineage or phase6_review_freshness else
                              PHASE6_CROSS_ROOT_FOCUSED_MODULES
                              if phase6_evidence_reconciliation else
                              PHASE6_DESIGN_REWORK_FOCUSED_MODULES
                              if phase6_design_rework else
                              PHASE6_CROSS_ROOT_FOCUSED_MODULES
                              if phase6_cross_root else
                              PHASE5_FOCUSED_MODULES if phase5 or phase5_review else
                              PHASE3_FOCUSED_MODULES if phase3 else
                              PHASE2_FOCUSED_MODULES if phase2 else
                              PHASE1_FOCUSED_MODULES if phase1 else
                              STAGE_D_FOCUSED_MODULES),
            expected_schema_version=source_reuse_version if phase6_project_source_reuse else 12 if phase6_review_freshness else 11 if phase6_final_gate_lineage else
                                    10 if phase6_evidence_reconciliation else
                                    9 if phase6_design_rework else
                                    8 if phase6_cross_root else
                                    7 if phase5_review else None)
    elif root == db.project_root().resolve():
        raise AdoptionRejected("registered focused test Evidence is required")
    if (not isinstance(focused_test_evidence, dict)
            or focused_test_evidence.get("result") != "PASS"
            or focused_test_evidence.get("source_sha256") != source["source_sha256"]
            or not isinstance(focused_test_evidence.get("commands"), list)
            or not focused_test_evidence["commands"]
            or not isinstance(focused_test_evidence.get("pass_count"), int)
            or focused_test_evidence["pass_count"] < 1
            or focused_test_evidence.get("fail_count") != 0):
        raise AdoptionRejected("current focused test evidence is required")
    if phase6_project_source_reuse and source_reuse_version == 22:
        old = _baseline_hashes(root, PHASE6_PROVIDER_INTEGRITY_TARGETS)
        current = _phase6_source_reuse_protection_current_hashes(root, version=22)
        targets = [{"path": path, "decision": "PHASE6_PROVIDER_INTEGRITY_ADOPTION",
                    "baseline_sha256": old[path], "current_sha256": current[path],
                    "semantic_change": PHASE6_PROVIDER_INTEGRITY_SEMANTICS[path],
                    "historical_provenance": "CURRENT TRUSTED BASELINE; FOUNDER-APPROVED PROVIDER EXECUTION INTEGRITY",
                    "accepted_tradeoff": "No intentional trust reduction"}
                   for path in PHASE6_PROVIDER_INTEGRITY_TARGETS]
    elif phase6_project_source_reuse and source_reuse_version == 21:
        old = _baseline_hashes(root, PHASE6_DELIVERY_RECOVERY_TARGETS)
        current = _phase6_source_reuse_protection_current_hashes(root, version=21)
        targets = [{"path": path, "decision": "PHASE6_DELIVERY_RECOVERY_ADOPTION",
                    "baseline_sha256": old[path], "current_sha256": current[path],
                    "semantic_change": PHASE6_DELIVERY_RECOVERY_SEMANTICS[path],
                    "historical_provenance": "CURRENT TRUSTED BASELINE; EXACT CURRENT DELIVERY EVIDENCE AND RELEASE OUTCOME",
                    "accepted_tradeoff": "No intentional trust reduction"}
                   for path in PHASE6_DELIVERY_RECOVERY_TARGETS]
    elif phase6_project_source_reuse and source_reuse_version == 20:
        old = _baseline_hashes(root, PHASE6_WEB_AUTH_TARGETS)
        current = _phase6_source_reuse_protection_current_hashes(root, version=20)
        targets = [{"path": path, "decision": "PHASE6_WEB_AUTH_ADOPTION",
                    "baseline_sha256": old[path], "current_sha256": current[path],
                    "semantic_change": PHASE6_WEB_AUTH_SEMANTICS[path],
                    "historical_provenance": "CURRENT TRUSTED BASELINE; AUTHENTICATED WEB APPROVAL INTEGRITY",
                    "accepted_tradeoff": "No intentional trust reduction"}
                   for path in PHASE6_WEB_AUTH_TARGETS]
    elif phase6_project_source_reuse and source_reuse_version == 19:
        old = _baseline_hashes(root, PHASE6_SERIAL_REWORK_TARGETS)
        current = _phase6_source_reuse_protection_current_hashes(root, version=19)
        targets = [{"path": path, "decision": "PHASE6_SERIAL_REWORK_ADOPTION",
                    "baseline_sha256": old[path], "current_sha256": current[path],
                    "semantic_change": PHASE6_SERIAL_REWORK_SEMANTICS[path],
                    "historical_provenance": "CURRENT TRUSTED BASELINE; EXACT RESOLVED SERIAL REWORK",
                    "accepted_tradeoff": "No intentional trust reduction"}
                   for path in PHASE6_SERIAL_REWORK_TARGETS]
    elif phase6_project_source_reuse and source_reuse_version == 18:
        old = _baseline_hashes(root, PHASE6_OUTCOME_REWORK_TARGETS)
        current = _phase6_source_reuse_protection_current_hashes(root, version=18)
        targets = [{"path": path, "decision": "PHASE6_OUTCOME_REWORK_ADOPTION",
                    "baseline_sha256": old[path], "current_sha256": current[path],
                    "semantic_change": PHASE6_OUTCOME_REWORK_SEMANTICS[path],
                    "historical_provenance": "CURRENT TRUSTED BASELINE; EXACT ARTIFACT AND MEASURED TEST REWORK",
                    "accepted_tradeoff": "No intentional trust reduction"}
                   for path in PHASE6_OUTCOME_REWORK_TARGETS]
    elif phase6_project_source_reuse:
        old = _baseline_hashes(root, PHASE6_SOURCE_REUSE_PROTECTION_TARGETS)
        current = _phase6_source_reuse_protection_current_hashes(root)
        targets = [{"path": path, "decision": "PHASE6_SOURCE_REUSE_PROTECTION_ADOPTION",
                    "baseline_sha256": old[path], "current_sha256": current[path],
                    "semantic_change": PHASE6_SOURCE_REUSE_PROTECTION_SEMANTICS[path],
                    "historical_provenance": "CURRENT TRUSTED BASELINE; FOUNDER-APPROVED SOURCE REUSE DEPENDENCY PROTECTION",
                    "accepted_tradeoff": "No intentional trust reduction"}
                   for path in PHASE6_SOURCE_REUSE_PROTECTION_TARGETS]
    elif phase6_review_freshness:
        old = _baseline_hashes(root, PHASE6_REVIEW_FRESHNESS_TARGETS)
        current = _phase6_review_freshness_current_hashes(root)
        targets = [{"path": path, "decision": "PHASE6_REVIEW_FRESHNESS_ADOPTION",
                    "baseline_sha256": old[path], "current_sha256": current[path],
                    "semantic_change": PHASE6_REVIEW_FRESHNESS_SEMANTICS[path],
                    "historical_provenance": "CURRENT TRUSTED BASELINE; EXACT ARTIFACT REVIEW FRESHNESS",
                    "accepted_tradeoff": "No intentional trust reduction"}
                   for path in PHASE6_REVIEW_FRESHNESS_TARGETS]
    elif phase6_final_gate_lineage:
        old = _baseline_hashes(root, PHASE6_FINAL_GATE_LINEAGE_TARGETS)
        current = _phase6_final_gate_lineage_current_hashes(root)
        targets = [{"path": path,
                    "decision": "PHASE6_FINAL_GATE_LINEAGE_ADOPTION",
                    "baseline_sha256": old[path],
                    "current_sha256": current[path],
                    "semantic_change": PHASE6_FINAL_GATE_LINEAGE_SEMANTICS[path],
                    "historical_provenance":
                    "CURRENT TRUSTED BASELINE; EXACT PROJECT DESIGN LINEAGE",
                    "accepted_tradeoff": "No intentional trust reduction"}
                   for path in PHASE6_FINAL_GATE_LINEAGE_TARGETS]
    elif phase6_evidence_reconciliation:
        old = _baseline_hashes(root, PHASE6_EVIDENCE_RECONCILIATION_TARGETS)
        current = _phase6_evidence_reconciliation_current_hashes(root)
        targets = [{"path": path,
                    "decision": "PHASE6_EVIDENCE_RECONCILIATION_ADOPTION",
                    "baseline_sha256": old[path],
                    "current_sha256": current[path],
                    "semantic_change": PHASE6_EVIDENCE_RECONCILIATION_SEMANTICS[path],
                    "historical_provenance":
                    "CURRENT TRUSTED BASELINE; EXACT EVIDENCE RECONCILIATION",
                    "accepted_tradeoff": "No intentional trust reduction"}
                   for path in PHASE6_EVIDENCE_RECONCILIATION_TARGETS]
    elif phase6_design_rework:
        old = _baseline_hashes(root, PHASE6_DESIGN_REWORK_TARGETS)
        current = _phase6_design_rework_current_hashes(root)
        targets = [{"path": path,
                    "decision": "PHASE6_DESIGN_REWORK_ADOPTION",
                    "baseline_sha256": old[path],
                    "current_sha256": current[path],
                    "semantic_change": PHASE6_DESIGN_REWORK_SEMANTICS[path],
                    "historical_provenance":
                    "CURRENT TRUSTED BASELINE; DESIGN REWORK CONTRACT",
                    "accepted_tradeoff": "No intentional trust reduction"}
                   for path in PHASE6_DESIGN_REWORK_TARGETS]
    elif phase6_cross_root:
        old = _baseline_hashes(root, PHASE6_CROSS_ROOT_TARGETS)
        current = _phase6_cross_root_current_hashes(root)
        targets = [{"path": path,
                    "decision": "PHASE6_CROSS_ROOT_ADOPTION",
                    "baseline_sha256": old[path],
                    "current_sha256": current[path],
                    "semantic_change": PHASE6_CROSS_ROOT_SEMANTICS[path],
                    "historical_provenance":
                    "CURRENT TRUSTED BASELINE; CROSS-ROOT CONTRACT AND PENDING PROTECTED DELTAS",
                    "accepted_tradeoff": (
                        PHASE6_TAILNET_TRADEOFF
                        if path == "harness/trust_root_adoption.py"
                        else "No intentional trust reduction")}
                   for path in PHASE6_CROSS_ROOT_TARGETS]
    elif phase5_review:
        old = _baseline_hashes(root, PHASE5_REVIEW_TARGETS)
        current = _phase5_review_current_hashes(root)
        targets = [{"path": path,
                    "decision": "PHASE5_PRODUCT_REVIEW_ADOPTION",
                    "baseline_sha256": old[path],
                    "current_sha256": current[path],
                    "semantic_change": PHASE5_REVIEW_SEMANTICS[path],
                    "historical_provenance":
                    "CURRENT TRUSTED BASELINE; NEW PHASE 5 REVIEW INTEGRATION",
                    "accepted_tradeoff": "No intentional trust reduction"}
                   for path in PHASE5_REVIEW_TARGETS]
    elif phase5:
        old = _baseline_hashes(root, PHASE5_TARGETS)
        current = _phase5_current_hashes(root)
        targets = [{"path": path,
                    "decision": "PHASE5_PLANNING_QUALITY_ADOPTION",
                    "baseline_sha256": old[path],
                    "current_sha256": current[path],
                    "semantic_change": PHASE5_SEMANTICS[path],
                    "historical_provenance":
                    "CURRENT TRUSTED BASELINE; NEW PHASE 5 CHANGE",
                    "accepted_tradeoff": "No intentional trust reduction"}
                   for path in PHASE5_TARGETS]
    elif phase3:
        old = _baseline_hashes(root, PHASE3_TARGETS)
        current = _phase3_current_hashes(root)
        targets = [{"path": path,
                    "decision": "PHASE3_ENGINEERING_QUALITY_ADOPTION",
                    "baseline_sha256": old[path],
                    "current_sha256": current[path],
                    "semantic_change": PHASE3_SEMANTICS[path],
                    "historical_provenance":
                    "CURRENT TRUSTED BASELINE; NEW PHASE 3 CHANGE",
                    "accepted_tradeoff": "No intentional trust reduction"}
                   for path in PHASE3_TARGETS]
    elif phase2:
        old = _baseline_hashes(root, PHASE2_TARGETS)
        current = _phase2_current_hashes(root)
        targets = [{"path": path,
                    "decision": "PHASE2_DESIGN_UX_QUALITY_ADOPTION",
                    "baseline_sha256": old[path],
                    "current_sha256": current[path],
                    "semantic_change": PHASE2_SEMANTICS[path],
                    "historical_provenance":
                    "CURRENT TRUSTED BASELINE; NEW PHASE 2 CHANGE",
                    "accepted_tradeoff": "No intentional trust reduction"}
                   for path in PHASE2_TARGETS]
    elif phase1:
        old = _baseline_hashes(root, PHASE1_TARGETS)
        current = _phase1_current_hashes(root)
        targets = [{"path": path, "decision": "PHASE1_DELIVERY_GATE_REPAIR",
                    "baseline_sha256": old[path],
                    "current_sha256": current[path],
                    "semantic_change": PHASE1_SEMANTICS[path],
                    "historical_provenance": "CURRENT TRUSTED BASELINE; NEW PHASE 1 CHANGE",
                    "accepted_tradeoff": "No intentional trust reduction"}
                   for path in PHASE1_TARGETS]
    else:
        old = _baseline_hashes(root, STAGE_D_TARGETS)
        current = _accepted_target_hashes(root)
        if (root == db.project_root().resolve()
                and (old[TARGETS[1]] != PROMOTION_SECURITY_REPAIR_SHA256
                     or old[STAGE_D_REPAIR_TARGET] != TRUST_MONOTONIC_BASELINE_SHA256)):
            raise AdoptionRejected("Stage D repair baseline is not the previously trusted source")
        targets = [{"path": path, "decision": "ACCEPT_CURRENT",
                "baseline_sha256": old[path],
                "current_sha256": current[path],
                "semantic_change": SEMANTIC_CHANGES[path],
                "founder_accepted_sha256": FOUNDER_ACCEPTED_HASHES[path],
                "new_infrastructure_delta": (
                    "one trust_root_adoption.py protection entry; independently reviewed "
                    "under this adoption" if path == TARGETS[4] else
                    "common trusted-LKG guard, post-lock source CAS, exact candidate "
                    "Review and canonical Producer output binding, and serialized Stage D blocker guard; independently "
                    "reviewed under this adoption" if path == TARGETS[1] else "none"),
                "historical_provenance": HISTORY[path],
                "accepted_tradeoff": TRADEOFFS[path]}
                   for path in TARGETS]
        targets.append({
        "path": STAGE_D_REPAIR_TARGET,
        "decision": "SECURITY_REPAIR_TO_ACCEPTED_BEHAVIOR",
        "baseline_sha256": old[STAGE_D_REPAIR_TARGET],
        "current_sha256": current[STAGE_D_REPAIR_TARGET],
        "semantic_change": STAGE_D_REPAIR["trust_monotonic_change"],
        "historical_provenance": "CURRENT TRUSTED BASELINE; NEW STAGE D REPAIR",
        "accepted_tradeoff": "No intentional trust reduction",
        })
    manifest = {
        "schema_version": source_reuse_version if phase6_project_source_reuse else 12 if phase6_review_freshness else 11 if phase6_final_gate_lineage else 10 if phase6_evidence_reconciliation else 9 if phase6_design_rework else 8 if phase6_cross_root else 7 if phase5_review else 6 if phase5 else 5 if phase3 else 4 if phase2 else 3 if phase1 else 2,
        "company_session_id": _company_session_id(root),
        "source": source,
        "targets": targets,
        "adoption_infrastructure": {
            path: _sha((root / path).read_bytes()) for path in (
                INFRASTRUCTURE + ("company/project_source_reuse.py", self_integrity.BOOTSTRAP)
                if phase6_project_source_reuse else INFRASTRUCTURE)},
        "focused_test_evidence": focused_test_evidence,
        "founder_decision_context": {
            "source": "Founder conversation disposition; not an Authority receipt",
            "meaning": "five prior ACCEPT_CURRENT dispositions plus Founder exact Producer binding and Stage D blocker policies with technical repairs",
            "historical_authorization": "not certified; provenance gaps remain",
            "authenticated_human_approval": "required only after independent technical Review PASS",
        },
        "review_question": ("For the exact current bytes and verifiable focused Evidence, "
                            "is this NEW adoption technically safe for the current "
                            "PRIVATE FOUNDER-OPERATED LEGACY threat model? Historical "
                            "authorization is not the question."),
        "security_repair": SECURITY_REPAIR,
        "stage_d_repair": STAGE_D_REPAIR,
        "legacy_boundary": LEGACY_BOUNDARY,
        "threat_model": "PRIVATE FOUNDER-OPERATED LEGACY HUMAN-OVERSIGHT",
        "worker_isolation": "DEFERRED HARDENING",
    }
    if phase6_project_source_reuse and source_reuse_version == 22:
        manifest["phase6_provider_integrity_change"] = PHASE6_PROVIDER_INTEGRITY_SEMANTICS
        manifest["founder_decision_context"]["meaning"] = (
            "Founder explicitly approved minimum existing Provider execution integrity protection after Task362 attempt3 rejected residual unprotected routing risk. Protect the declared actual routing, adapter, permissions, output and RuntimeAssignment load dependencies using existing policy/SELF_INTEGRITY/LKG. Retain all five pending delivery recovery changes and all historical Review FAILs. No new authentication system, Authority, ownership, Worker Isolation or runtime is authorized. This conversation is a scope decision, not an authenticated adoption receipt.")
        manifest["review_question"] = (
            "Inspect exact delivery recovery and newly protected Provider execution dependencies. Verify post-adoption mutation, deletion and subject removal fail closed using existing integrity verification; confirm same-target authenticated receipt, Producer trace, independent Review and source CAS remain mandatory. Audit actual active Provider routing/adapter/Registry/provenance load paths and explicitly disclose remaining trusted-host/configuration/external-runtime assumptions, not an assertion of hostile same-UID containment. Prior Task362 FAIL was substantive rejection, not missing disclosure; protection scope is now explicitly approved. No forced PASS or further scope expansion is authorized.")
    elif phase6_project_source_reuse and source_reuse_version == 21:
        manifest["phase6_delivery_recovery_change"] = PHASE6_DELIVERY_RECOVERY_SEMANTICS
        manifest.pop("stage_d_repair")
        manifest["founder_decision_context"]["meaning"] = (
            "Continue the approved Project10 Phase6 evidence reconciliation and repair normal delivery-blocking integration defects. Earlier exact-evidence projection, scoped current facts and connection recovery changes differ from the TrustRoot LKG even though they are not SELF_INTEGRITY subjects. Review all five actual changed protected files together with the newly observed ReleaseEvidence outcome rejection; do not conflate the two baselines or omit those changes. No new protection subjects, Authority, ownership or Gate is introduced. This conversation is not a receipt; actual authenticated Web adoption remains mandatory.")
        manifest["review_question"] = (
            "Do these exact five-file changes preserve canonical truth while reconciling current evidence and completing native release work? Inspect actual source diffs, all declared recovery tests, exact target/source/claim/assignment/Review bindings, historical criteria and Findings, native/legacy type compatibility and read-only fact freshness. Reject stale/foreign/unfinished/manual evidence, missing or changed ReleaseEvidence, missing/failed tests and self-review. Verify current authenticated Web receipt and source CAS requirements remain unchanged. No intentional trust reduction or protection scope change is requested. Infrastructure hash binding is admission-time evidence, not continuous SELF_INTEGRITY protection. Do not automatically pass existing risks; assess the approved PRIVATE FOUNDER-OPERATED LEGACY boundary without demanding unrelated deferred Worker Isolation.")
    elif phase6_project_source_reuse and source_reuse_version == 20:
        manifest["phase6_web_auth_change"] = PHASE6_WEB_AUTH_SEMANTICS
        manifest.pop("stage_d_repair")
        manifest["founder_decision_context"]["meaning"] = (
            "Founder approved minimal repair of existing Web authentication provenance and exact TrustRoot receipt integrity after independent Reviews330/331 FAIL. Preserve both FAILs. Bind canonical auth/receipt Evidence to the existing principal, actual Tailscale Serve peer, exact candidate hashes and governed Review. Protect only the existing affected decision dependencies. No new Authority/authentication system or Worker isolation.")
        manifest["review_question"] = (
            "Do the exact repaired Web path and canonical verification prove WHO authenticated, WHAT exact candidate/source/targets/Review was approved, whether approval remains fresh and whether receipt/auth evidence is intact? Check spoofed TCP headers, non-Founder/caller labels, missing/substituted/tampered witnesses, cross-candidate replay, manifest/source/Review changes and exact retry. Inspect the original Reviews330/331 and actual adversarial test evidence. Canonical Evidence witnesses close auth-DB-only tampering, not hostile same-UID edits of every canonical store; that containment remains DEFERRED HARDENING. Require technical PASS only if accepted authentication/approval invariants really hold.")
    elif phase6_project_source_reuse and source_reuse_version == 19:
        manifest["phase6_serial_rework_change"] = PHASE6_SERIAL_REWORK_SEMANTICS
        manifest.pop("stage_d_repair")
        manifest["founder_decision_context"]["meaning"] = (
            "Repair the observed current Gate rejection of already resolved canonical serial Rework; preserve historical Task states, exact Artifact lineage, current independent Review and all current-source quality requirements")
        manifest["review_question"] = (
            "Does the exact two-file repair recognize only bounded resolved same-Project same-kind Rework ending at a current reviewed completed producer, reject ambiguous/foreign/stale/unresolved chains and retain the final normal Gate? No scope or protection change is requested.")
    elif phase6_project_source_reuse and source_reuse_version == 18:
        manifest["phase6_outcome_rework_change"] = PHASE6_OUTCOME_REWORK_SEMANTICS
        manifest.pop("stage_d_repair")
        manifest["founder_decision_context"]["meaning"] = (
            "Preserve the accepted Task329 historical measured-test recovery. Repair observed Project10 Task359 release completion rejection: its legitimate ReleaseEvidence was incorrectly required to be Implementation. The Founder-authorized Phase6 blocker policy permits the smallest existing outcome adapter repair, with exact claim/Task/RuntimeAssignment, source-bound actual tests and a distinct exact-byte independent Review. Keep ownership, protection scope and accepted requirements unchanged; no old receipt authorizes this new source.")
        manifest["review_question"] = (
            "Does this exact two-file outcome repair preserve all accepted historical FAIL/rework guarantees and admit native ReleaseEvidence only for a canonical release.prepare/DELIVERABLE Task, with real source-bound same-command TestEvidence, exact current claim/unit/assignments, distinct independent Reviewer and exact reviewed Artifact bytes? Reject missing/failed tests, old or modified ReleaseEvidence, wrong Task/capability, wrong root/source, missing claim or self-review. Inspect the directly connected Supervisor release composition and exact review-target producer changes and their tests; no Artifact may be renamed into Implementation to evade the contract. No policy or protection scope change is requested. Evaluate PRIVATE FOUNDER-OPERATED LEGACY HUMAN-OVERSIGHT, not deferred hostile same-UID isolation. Infrastructure hash binding is admission-time evidence, not continuous SELF_INTEGRITY protection. Do not automatically pass existing risks. Keep actual authenticated current candidate/receipt/Review binding and source CAS mandatory before adoption.")
    elif phase6_project_source_reuse:
        manifest["phase6_source_reuse_protection_change"] = PHASE6_SOURCE_REUSE_PROTECTION_SEMANTICS
        manifest.pop("stage_d_repair")
        manifest["founder_decision_context"]["meaning"] = (
            "Project10 current-source assurance execution rejected unchanged implementation despite "
            "current canonical promoted source from another same-Project Task. Permit only independently "
            "validated existing source provenance; require new current tests and independent Review. "
            "No historical completion, source identity or producer evidence is rewritten. "
            "Independent Review312 found the new admission helper outside ongoing protection. "
            "Founder approved company/project_source_reuse.py and harness/execution_authority.py, "
            "then explicitly approved company/adapters/engineering.py and harness/source_root.py "
            "after Review313 identified a reproduced adapter alias bypass. Include only these "
            "four existing decision dependencies in protected paths and SELF_INTEGRITY subjects. "
            "Task316 Review subsequently identified residual nonprotected DB/run-directory dependencies. "
            "Disposable mutation probes reproduced a noncanonical DB link entering the reuse proof "
            "and relocated identical handoff admission. Founder authorized the smallest correction: "
            "source reuse reads the fixed control-plane Company DB directly, and the already-protected "
            "delivery_spine validates against the existing canonical Supervisor storage layout without "
            "calling nonprotected workspace path selection. No further protected paths or subjects are added. "
            "The new path-authority tests verify redirected DB links and relocated records are rejected "
            "while original canonical proofs and the existing configured/default storage layout remain valid. "
            "Review317 identified remaining nonprotected Harness DB selection and project_root-based "
            "integrity skipping. The existing protected adapter now reads fixed canonical Harness DB "
            "provenance, and protected outcome admission anchors live integrity to its installed module root. "
            "New regressions mutate Harness DB selectors and project_root without changing proof authority "
            "or skipping integrity. No additional protection scope is introduced. "
            "The existing subject declaration is included for explicit Review; it is not itself "
            "a new protected file, and the recorded/current subject-set check detects later removal. "
            "This chat policy decision does not authorize baseline advancement: exact authenticated "
            "Web adoption is still required after independent technical Review PASS.")
    elif phase6_review_freshness:
        manifest["phase6_review_freshness_change"] = PHASE6_REVIEW_FRESHNESS_SEMANTICS
        manifest.pop("stage_d_repair")
        manifest["founder_decision_context"]["meaning"] = (
            "Exact current Project #10 browser Reviews completed real Provider execution "
            "but promotion rejected unrelated concurrent task/runtime telemetry changes. "
            "The original package is retained. Only unreferenced tasks/runtime facts "
            "explicitly judged not_applicable may differ; exact target, source, images, "
            "Project/Goal/policy and all relevant facts remain fresh. "
            "No Authority or Product Review snapshot exception is allowed.")
        manifest["review_question"] = (
            "Do these exact bytes prevent unnecessary duplicate Artifact/browser Reviews "
            "without accepting changed targets, changed customer source/screenshots, "
            "referenced or unsupported telemetry, changed Project/Goal/policy, or "
            "stale Product/Authority reports? Verify original immutable evidence is reused, "
            "not rewritten, only after existing claim/runtime/Review integrity checks.")
    elif phase6_final_gate_lineage:
        manifest["phase6_final_gate_lineage_change"] = PHASE6_FINAL_GATE_LINEAGE_SEMANTICS
        manifest.pop("stage_d_repair")
        manifest["founder_decision_context"]["meaning"] = (
            "Project #10 E3 used the exact current reviewed Project Design v3, "
            "but the Company Gate compared an older Company-format Design ID. "
            "The narrow Company-internal dependency delegates Review eligibility "
            "to the existing Project Artifact owner, rather than reading Harness "
            "state or recreating a Review rule in freshness. Mixed old, foreign "
            "or unlinked Project source IDs remain stale even beside a current "
            "Company ID. "
            "No historical result or Authority policy is rewritten.")
        manifest["review_question"] = (
            "Do these exact protected bytes recognize only the current reviewed "
            "Project Design identity while preserving cross-Project isolation, "
            "old-version rejection, customer-source freshness and Gate authority?")
    elif phase6_evidence_reconciliation:
        manifest["phase6_evidence_reconciliation_change"] = PHASE6_EVIDENCE_RECONCILIATION_SEMANTICS
        manifest.pop("stage_d_repair")
        manifest["founder_decision_context"]["meaning"] = (
            "Project #10 evidence reconciliation reuses exact current Review evidence, "
            "preserves source-bound freshness, and retains historical audit records. "
            "No new Authority or product policy is requested.")
        manifest["review_question"] = (
            "Do these exact protected bytes preserve current Project source freshness, "
            "independent Review provenance, acceptance coverage, canonical Finding "
            "blocking, and exact candidate adoption while avoiding duplicate Review work?")
    elif phase6_design_rework:
        manifest["phase6_design_rework_change"] = PHASE6_DESIGN_REWORK_SEMANTICS
        manifest.pop("stage_d_repair")
        manifest["founder_decision_context"]["meaning"] = (
            "Current Phase 6 project defects require exact canonical Design Rework "
            "and replacement of a failed unadopted technical producer. "
            "No new product or Authority policy is requested.")
        manifest["review_question"] = (
            "Do these exact protected bytes preserve independent Review, Finding "
            "resolution evidence, Task provenance, and delivery freshness while "
            "allowing corrected Design and technical-contract rework?")
    elif phase6_cross_root:
        manifest["phase6_cross_root_change"] = PHASE6_CROSS_ROOT_SEMANTICS
        manifest.pop("stage_d_repair")
        manifest["founder_decision_context"]["meaning"] = (
            "Founder approved the minimal Project source/control-plane separation; "
            "Task #247 independent Review found customer memory/ excluded from "
            "Project fingerprints; Task #248 found Browser QA's canonical "
            "producer assignment omitted on Company-origin report registration. "
            "This candidate includes both direct repairs. "
            "Pending protected deltas are named explicitly. Founder also accepted "
            "the local-process identity-header spoofing risk of code-free Tailscale "
            "Serve TrustRoot adoption; this is weaker than the prior exchange code")
        manifest["review_question"] = (
            "For these exact bytes, do Project execution, assignment, Artifact, "
            "Review, QA and Company Gate bind to the same customer Project source "
            "without weakening canonical control-plane ownership? Verify that "
            "customer memory/ source changes stale Review, QA and Gate evidence. "
            "Verify a customer BrowserQAReport has the exact QA Task claim, "
            "RuntimeAssignment, source identity and Company Artifact link. "
            "Also verify the scoped Tailscale Serve adoption login, audit provenance, and "
            "Founder-accepted local spoofing tradeoff; do not claim physical-human proof.")
    if phase1:
        manifest["phase1_change"] = PHASE1_SEMANTICS
        manifest.pop("stage_d_repair")
        manifest["founder_decision_context"]["meaning"] = (
            "previously adopted Founder dispositions remain historical; current authenticated "
            "approval is required for the exact Phase 1 authoritative Delivery Gate change")
        manifest["review_question"] = (
            "For these exact current bytes, does the authoritative SI delivery predicate "
            "preserve Company Gate atomicity, project isolation, review freshness and "
            "conjunctive blocking, with no new trust bypass in the PRIVATE LEGACY threat model?")
    if phase2:
        manifest["phase2_change"] = PHASE2_SEMANTICS
        manifest.pop("stage_d_repair")
        manifest["founder_decision_context"]["meaning"] = (
            "Phase 2 product-quality implementation is a new exact-byte adoption; "
            "prior Founder trust dispositions are historical and not reused as authority")
        manifest["review_question"] = (
            "For these exact current bytes, does the real-browser quality path bind "
            "running source, implementation Artifact, screenshots, governed image Review, "
            "Findings, rework and conjunctive Company Delivery Gate without a critical "
            "trust bypass in the PRIVATE FOUNDER-OPERATED LEGACY threat model?")
    if phase3:
        manifest["phase3_change"] = PHASE3_SEMANTICS
        manifest.pop("stage_d_repair")
        manifest["founder_decision_context"]["meaning"] = (
            "Phase 3 Engineering Quality changes are a new exact-byte adoption; "
            "prior Founder trust dispositions remain historical, not authority")
        manifest["review_question"] = (
            "For these exact current bytes, does the Engineering Quality policy "
            "reuse canonical Task/Test/Review/Evidence/Finding and the atomic Company "
            "Gate without accepting stale, cross-project, missing or failed quality "
            "checks in the PRIVATE FOUNDER-OPERATED LEGACY threat model?")
    if phase5:
        manifest["phase5_change"] = PHASE5_SEMANTICS
        manifest.pop("stage_d_repair")
        manifest["founder_decision_context"]["meaning"] = (
            "Phase 5 Planning Quality protected bytes require a new exact-target Web adoption; "
            "prior Founder dispositions are historical, not authority")
        manifest["review_question"] = (
            "For these exact current bytes, does the Project Planning Gate preserve "
            "original request, exact plan/review/clarification bindings, project isolation, "
            "atomic transition and downstream freshness without a direct bypass in the "
            "PRIVATE FOUNDER-OPERATED LEGACY threat model?")
    if phase5_review:
        manifest["phase5_review_change"] = PHASE5_REVIEW_SEMANTICS
        manifest.pop("stage_d_repair")
        manifest["founder_decision_context"]["meaning"] = (
            "Phase 5 governed Product Review integration is a new exact-byte adoption; "
            "prior authenticated approval does not authorize later source changes")
        manifest["review_question"] = (
            "For these exact current bytes, does Product Review read the current "
            "Project Request and ProductSpec, preserve independent Reviewer judgment "
            "and Finding/Rework, and deny stale or mismatched Plan evidence at the "
            "existing Company Planning Gate without a direct bypass?")
    digest = _sha(_canonical(manifest))
    candidate = {"candidate_id": "tra_" + digest[:24],
                 "manifest_hash": digest, "manifest": manifest}
    if _source(root) != source:
        raise AdoptionRejected("source changed while preparing adoption candidate")
    path = candidate_path(root, candidate["candidate_id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8") as handle:
            json.dump(candidate, handle, ensure_ascii=False, sort_keys=True, indent=2)
            handle.write("\n")
    except FileExistsError:
        if load_candidate(root, candidate["candidate_id"]) != candidate:
            raise AdoptionRejected("existing candidate differs")
    conn = db.connect(root)
    try:
        existing = conn.execute("SELECT id FROM tasks ORDER BY id").fetchall()
        for row in existing:
            task = tasks.resolve_task(conn, int(row["id"]))
            if tasks.validation(task).get("trust_root_candidate_id") == candidate["candidate_id"]:
                candidate["review_task_id"] = int(task["id"])
                return candidate
        # This adoption is a separate Founder-authorized operation.  Do not
        # attach its review to an unrelated currently active product Goal.
        goal_id = tasks.create_goal(
            conn, f"Review exact trust-root adoption {candidate['candidate_id']}")
        policy = execution_authority.define_policy(
            conn, policy_ref="trust-root-adoption-review-v1", policy_version=1,
            project_id=None, automated_allowed=True,
            source="exact candidate governed read-only review")
        objective = ("Produce a read-only technical report for later independent "
                     "Review of trust-root adoption "
                     f"candidate {candidate['candidate_id']} manifest {digest}. "
                     "Inspect every target's current behavior and Founder-accepted "
                     "scope, including baseline-identical targets, and baseline/current "
                     "diffs; answer "
                     "exact bytes, Founder understanding, focused tests, critical bypass, "
                     "tradeoffs and private LEGACY threat-model safety. The Producer "
                     "must not claim that the separate Reviewer already passed. "
                     "Before claiming whole-target behavioral coverage, read the "
                     "complete current source of EVERY manifest target in bounded, "
                     "non-truncated chunks. Hashes, AST/function inventories and "
                     "selected regions are not full source reading. Verify each "
                     "chunk ends completely; use the exact-source reading plan "
                     "provided in the current operational Task context when "
                     "available, after checking its identity against this candidate. "
                     "Track actual per-file ranges read and explain substantive "
                     "inputs, guards, rejection branches, side effects and callers. "
                     "For long files, retain a factual coverage summary across "
                     "context compaction; never infer unseen code from a synopsis. "
                     "This is a report completion requirement, not an optional "
                     "reference or a replacement for independent Review. If "
                     "coverage is incomplete, disclose it rather than claiming "
                     "completed whole-target inspection. "
                     "Explicitly inspect and explain the existing Producer contract "
                     "and trace boundaries from repairs #194, #195, #197 and #198: "
                     "independent manifest/source calculations, the actual Producer "
                     "session trace supplied to the Reviewer, rejection of missing "
                     "or ambiguous traces, and trace hash revalidation at result "
                     "insertion, stored-result retry and adoption eligibility. Cite "
                     "the current validators and actual trace evidence; historical "
                     "test success alone is not this behavioral analysis. "
                     "Explain repairs #187, #191, #192 and #193 separately: "
                     "common _snapshot trusted-LKG admission, post-lock source CAS, "
                     "exact candidate/producer independent Review binding, and "
                     "bootstrap compatibility. Cite each current code boundary and "
                     "the exact registered test command/log supporting it. "
                     "For #191, inspect the actual LEGACY promotion race tests "
                     "in tests/test_founder_trust_root_evidence.py and the registered "
                     "whole-module command/log for that module. The isolated "
                     "validator test alone is not source-CAS race evidence. "
                     "Recalculate the module's actual test count from its registered "
                     "log; do not invent separate per-case execution logs. "
                     "The Producer cannot know the hash of its own completed "
                     "session trace before returning its report. Explain that "
                     "boundary explicitly; do not invent a trace path/hash. The "
                     "existing runtime supplies the completed Producer trace "
                     "path and captured hash to the separate Reviewer. The "
                     "external JSONL file remains mutable; changed or missing "
                     "bytes are rejected by hash revalidation, not filesystem "
                     "immutability. The Reviewer must verify its actual "
                     "path, hash, calculation commands/output and any failed "
                     "commands against the report. Report any observed command "
                     "failure and subsequent correction without hiding it. "
                     "Use rg --files to discover actual paths before reading them. "
                     "Avoid shell pipelines when describing command status. Cite "
                     "only exit codes explicitly reported by the execution tool: "
                     "stderr text does not establish a pipeline exit code, and "
                     "diff exit 1 normally means different bytes, not a failed "
                     "inspection. Never infer or invent process exit codes. "
                     "The candidate JSON has outer keys candidate_id, manifest_hash "
                     "and manifest. baseline_paths is NOT a manifest field: it is "
                     "supplied separately in the canonical trust_root_adoption "
                     "fact/context. Read those actual provided baseline paths; "
                     "do not assume manifest['baseline_paths']. Check the current "
                     "manifest['adoption_infrastructure'] file hashes in a separate "
                     "command and verify every entry was actually printed and "
                     "matched before reporting that check as completed. A command "
                     "that stopped before a loop proves none of that loop's checks. "
                     "Do not edit files.")
        if phase6_project_source_reuse and source_reuse_version == 22:
            objective += (
                " Founder approved minimal Provider execution integrity scope after Task362 attempt3. "
                "Read docs/evidence/provider-integrity-correction-2026-10-14.json "
                "and the original run4d6dcc45adb8 ResultReview referenced there. Verify current "
                "declared dependencies, exact policy-only additions, prior subject preservation "
                "and registered post-adoption mutation/deletion/removal rejection tests. "
                "List external runtime, dynamic configuration and other residual trust assumptions "
                "explicitly; source protection is not hostile same-UID isolation. "
                "Map #187 and #192 to actual assertions of LegacyPromotionEvidence."
                "test_unadopted_policy_cannot_be_laundered_by_ordinary_promotion, "
                "test_one_candidate_review_cannot_authorize_another_on_same_producer_task and "
                "test_same_candidate_id_with_changed_content_cannot_use_old_review, under the "
                "registered tests.test_founder_trust_root_evidence whole-module command/log. "
                "Map #198 to GovernedAdoptionReviewTests."
                "test_producer_record_modified_after_review_cannot_be_accepted, "
                "test_producer_record_deleted_after_review_cannot_be_accepted, "
                "test_stored_result_loses_eligibility_when_producer_record_changes and "
                "test_stored_result_loses_eligibility_when_producer_record_is_deleted under "
                "the registered tests.test_trust_root_adoption module command/log. "
                "Recalculate current module counts; earlier12/56 are historical, not current "
                "new test counts. No separate per-case execution logs may be invented. "
                "Original FAIL remains FAIL; no forced PASS or additional protection scope "
                "change is authorized.")
        if phase6_project_source_reuse and source_reuse_version == 20:
            objective += (
                " Mandatory original failure evidence: read "
                "docs/web-control-plane/ORIGINAL_AUTH_REVIEW_FAILURES.md first. "
                "It identifies exact original handoff paths, SHA-256 hashes, "
                "ResultReview IDs and independent RuntimeAssignments for Tasks330/331, "
                "and the context omission found by independent Review332. "
                "Read and hash-verify both original ResultReview bodies yourself; "
                "do not delegate this Producer obligation to the later Reviewer "
                "or substitute an audit summary for the originals. Map every "
                "original blocking reason to current code and registered "
                "adversarial test/log evidence, retaining residual limitations. "
                "The separate Reviewer must independently inspect the same "
                "originals and this mapping. No forced PASS is authorized.")
        if phase6_project_source_reuse and source_reuse_version in (18, 21):
            objective += (
                " Task330's prior independent Review failed because it rejected "
                "a private-LEGACY acceptance judgment for unchanged nonprotected "
                "Web/Review infrastructure. Preserve that FAIL and assess its "
                "premise explicitly against manifest.legacy_boundary and "
                "manifest.threat_model. Do not claim admission-time hashes imply "
                "continuous integrity. Cite unchanged baseline protection scope, "
                "state the residual risk, and distinguish actual introduced "
                "bypasses from a proposal to expand the previously accepted "
                "boundary. No Founder policy change or forced PASS is authorized.")
        if phase6_final_gate_lineage or phase6_review_freshness or phase6_project_source_reuse:
            objective += (
                " The exact registered focused Evidence records "
                f"{len(focused_test_evidence['commands'])} commands. Recalculate "
                "the count from its JSON artifact before stating a count; do "
                "not infer it from the visible module names.")
        if phase6_project_source_reuse:
            objective += (
                " Inspect the existing protected validator dependencies company/project_source_reuse.py "
                "harness/execution_authority.py, company/adapters/engineering.py and harness/source_root.py, "
                "their existing policy and SELF_INTEGRITY "
                "declarations, and the exact protection scope approved by the Founder: same-Project current promoted "
                "Artifact/claim/RuntimeAssignment proof, fresh tests and independent Review remain "
                "mandatory; unchanged bytes never constitute completion by themselves. Verify "
                "both dependency mutation and subject removal fail closed after normal adoption. "
                "Do not confuse the currently unadvanced baseline with post-adoption coverage. "
                "Report each test as executed only when its exact module/command and successful "
                "log appear in the registered Evidence. A named individual case proves only "
                "that case, not every test in its module. Historical code behavior, historical "
                "Review and current test execution are distinct; never infer a test ran from "
                "a semantic description. Stage D repair is historical for this candidate.")
        task_id = tasks.create_task(
            conn, goal_id=goal_id, objective=objective,
            max_attempts=1,
            acceptance_criteria=[
                "Manifest and current source hashes match exactly",
                "Independent reviewer inspects code and answers all six adoption checks",
                "Historical provenance gaps and accepted limitations remain visible",
                "No source mutation occurs during review",
            ],
            validation={"execution_mode": tasks.EXECUTION_MODE_READ_ONLY_REPORT,
                        "trust_root_candidate_id": candidate["candidate_id"],
                        "profile_ref": "trust-root-adoption-review-v1",
                        "test_command": "python -m unittest tests.test_founder_trust_root_evidence -q",
                        "checks": ["trust-root-adoption"]},
            execution_policy=policy,
            policy_bound_by="orchestrator",
            policy_provenance="Founder requested exact-byte adoption review")
        tasks.refresh_ready(conn, goal_id)
        candidate["review_task_id"] = task_id
        return candidate
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    import argparse
    parser = argparse.ArgumentParser(prog="python -m harness.trust_root_adoption")
    parser.add_argument("--root", default=".")
    sub = parser.add_subparsers(dest="action", required=True)
    prepare_cmd = sub.add_parser("prepare")
    prepare_cmd.add_argument("--focused-tests-json")
    prepare_cmd.add_argument("--focused-evidence-id")
    prepare_cmd.add_argument("--phase1-delivery-gate", action="store_true")
    prepare_cmd.add_argument("--phase2-design-ux-quality", action="store_true")
    prepare_cmd.add_argument("--phase3-engineering-quality", action="store_true")
    prepare_cmd.add_argument("--phase5-planning-quality", action="store_true")
    prepare_cmd.add_argument("--phase5-product-review", action="store_true")
    prepare_cmd.add_argument("--phase6-cross-root", action="store_true")
    prepare_cmd.add_argument("--phase6-design-rework", action="store_true")
    prepare_cmd.add_argument("--phase6-evidence-reconciliation", action="store_true")
    prepare_cmd.add_argument("--phase6-final-gate-lineage", action="store_true")
    prepare_cmd.add_argument("--phase6-review-freshness", action="store_true")
    prepare_cmd.add_argument("--phase6-project-source-reuse", action="store_true")
    focused_cmd = sub.add_parser("record-focused-tests")
    focused_cmd.add_argument("--test-root")
    focused_cmd.add_argument("--phase1-delivery-gate", action="store_true")
    focused_cmd.add_argument("--phase2-design-ux-quality", action="store_true")
    focused_cmd.add_argument("--phase3-engineering-quality", action="store_true")
    focused_cmd.add_argument("--phase5-planning-quality", action="store_true")
    focused_cmd.add_argument("--phase5-product-review", action="store_true")
    focused_cmd.add_argument("--phase6-cross-root", action="store_true")
    focused_cmd.add_argument("--phase6-design-rework", action="store_true")
    focused_cmd.add_argument("--phase6-evidence-reconciliation", action="store_true")
    focused_cmd.add_argument("--phase6-final-gate-lineage", action="store_true")
    focused_cmd.add_argument("--phase6-review-freshness", action="store_true")
    focused_cmd.add_argument("--phase6-project-source-reuse", action="store_true")
    apply_cmd = sub.add_parser("apply")
    apply_cmd.add_argument("candidate_id")
    apply_cmd.add_argument("receipt_id")
    args = parser.parse_args(argv)
    try:
        if args.action == "record-focused-tests":
            value = record_focused_tests(
                Path(args.root),
                test_root=Path(args.test_root) if args.test_root else None,
                phase1=args.phase1_delivery_gate,
                phase2=args.phase2_design_ux_quality,
                phase3=args.phase3_engineering_quality,
               phase5=args.phase5_planning_quality,
               phase5_review=args.phase5_product_review,
               phase6_cross_root=args.phase6_cross_root,
               phase6_design_rework=args.phase6_design_rework,
               phase6_evidence_reconciliation=args.phase6_evidence_reconciliation,
               phase6_final_gate_lineage=args.phase6_final_gate_lineage,
               phase6_review_freshness=args.phase6_review_freshness,
               phase6_project_source_reuse=args.phase6_project_source_reuse)
        elif args.action == "prepare":
            evidence = (json.loads(Path(args.focused_tests_json).read_text(encoding="utf-8"))
                        if args.focused_tests_json else None)
            value = prepare(Path(args.root), focused_test_evidence=evidence,
                            focused_evidence_id=args.focused_evidence_id,
                            phase1=args.phase1_delivery_gate,
                            phase2=args.phase2_design_ux_quality,
                            phase3=args.phase3_engineering_quality,
                            phase5=args.phase5_planning_quality,
                            phase5_review=args.phase5_product_review,
                            phase6_cross_root=args.phase6_cross_root,
                            phase6_design_rework=args.phase6_design_rework,
                            phase6_evidence_reconciliation=args.phase6_evidence_reconciliation,
                            phase6_final_gate_lineage=args.phase6_final_gate_lineage,
                            phase6_review_freshness=args.phase6_review_freshness,
               phase6_project_source_reuse=args.phase6_project_source_reuse)
        else:
            value = apply(Path(args.root), args.candidate_id, args.receipt_id)
    except (AdoptionRejected, OSError, ValueError) as exc:
        print(f"trust-root adoption denied: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
