# Dynamic Agent Registry 0.3.0 Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans; root implements, independent security review follows.

**Goal:** Connect the existing Registry and deterministic Supervisor selection to scoped Task consent, TEST Dispatcher and Desktop.
**Architecture:** Extend AgentManifest with signed runtime metadata. Reuse capability.judge, team.compose and permission.decide. Persist the immutable selection inside existing Task validation, already covered by the Contract requirements digest; revalidate at the existing require_current execution boundary.
**Tech Stack:** Python stdlib / existing SQLite Harness, scoped HTTP, Electron typed IPC and vanilla renderer.
**Spec:** User request: AI Supervisor 0.3.0 — Dynamic Agent Registry & Automatic Agent Selection.

## Global Constraints
SELF_INTEGRITY=TAMPERED; Task 373 BLOCKED; Gate DENY; Credential Isolation NOT_PROVEN; independent Review BLOCKED; T4 NOT_RUN; LIVE 0; GitHub Export/Push BLOCKED. No operational server, customer data, secret import, external agent download or protected adoption. Preserve f4ecbfe and 0.2.0 profiles. Legacy tasks retain original contracts.

## Review Focus
- Manifest metadata/pack/instructions tampering must invalidate selection before approval and dispatch.
- Expired/revoked Principal or different Project cannot reuse another plan.
- New version, replacement or permission change needs a new immutable Task/approval.
- Unsupported execution capability must stay BLOCKED even when test.run is present.
- Late preview responses cannot bind an edited draft or changed Project/session.

### Task 1: Registry metadata and deterministic selection
Files: registry/models.py, integrity.py, store.py; supervisor/capability.py, team.py, selection.py; registry/catalog.py; tests/test_dynamic_agents.py.
- [x] Write and observe failing tests for single/multi/minimum cover, gaps, platform/provider/permission/trust/cost filters, version and tamper.
- [x] Add optional runtime metadata; bind every new manifest field to local HMAC verification, explicitly distinguish local HMAC from publisher signatures.
- [x] Add deterministic minimum-agent option to existing compose; filter by explicit immutable environment then reuse judge/permission/compose. No model adapter.
- [x] Run Registry/Supervisor regressions.

### Task 2: Scoped plan, immutable Task and existing TEST execution
Files: web_control_plane/agent_registry.py, verification.py, server.py; harness/verification_contract.py; tests/test_dynamic_agents_web.py and fixture helper.
- [x] Failing real HTTP tests: scoped catalog/preview, tampered plan, duplicate draft, approved replacement, dispatch-time drift.
- [x] Server-owned per-Project local catalog; no renderer-provided environment, registry path, credentials or executable. Persist exact plan in Task validation and recompute its hash from current server state before save.
- [x] require_current revalidates selected exact manifests and eligibility. Only existing deterministic verification-profile adapter supports TEST; all other adapters/LIVE blocked.
- [x] Real existing Dispatcher yields TEST Evidence and unchanged Gate DENY; no fake agent output.

### Task 3: Native Registry and Desktop response integration
Files: desktop_engine/service.py, desktop/tools/backend-files.json, stage_windows.py; desktop/security.cjs, company-client.cjs; renderer runtime/experience/components/app and tests.
- [x] Failing backend/IPC/renderer tests, then connect catalog/plan projections and version-bound consent. Plan changes require preview again and new Task contract.
- [x] Native packaged catalog uses source manifests without verification claims; missing Provider/native isolation remains blocked. Authenticated TEST fixture is an explicitly separate path.
- [x] Basic helpers/reasons/permission/next action; details alternatives/replacement; expert exact manifest/hash/contract/result. No fixed agent cards.
- [x] Real Chromium mock tests separated from installed Electron/HTTP integration.

### Task 4: Verification and Windows artifact
- [x] Fresh proportional Python, Node, Chromium, Windows native backend and installed application checks.
- [x] Independent Reviewer, fixes and rechecks; final diff review.
- [x] Build 0.3.0 development installer, verify packaged source hashes/profile preservation. Record unrun and unsupported tests explicitly.
- [x] Read-only Export audit remains blocked until all external release inputs exist. Explicit-path local commit, no push/history rewrite.
