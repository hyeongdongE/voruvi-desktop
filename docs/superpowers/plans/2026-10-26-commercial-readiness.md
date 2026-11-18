# Commercial Readiness Implementation Plan

> Execute inline with Superpowers executing-plans. Use one independent security/data-integrity Reviewer before guest installation and integration. No commits or external operations.

**Goal:** implement the safe technical work in the approved order: Provider route clarity, installation/data preservation, Free beta study readiness, Plus evidence decisions, payment preparation.

**Architecture:** retain existing CLI adapters, permission/verification/SQLite/Brain and non-authoritative membership projection. Add allowlisted authentication metadata and content-free user-selected support export; reuse existing offline Windows Sandbox QA, study material and repeat-request prototype. Paid/partner rights, actual customer behavior and real payments remain external gates.

**Tech stack:** Electron/Node/std-lib tests, Python unittest/SQLite, existing electron-builder NSIS, Windows Sandbox CLI and existing Playwright guest tooling.

**Spec:** user “추천 순서대로 개선 진행해줘”; beta24/PreMortem-Voruvi-20261026.md; existing docs/commercial/LAUNCH_GATES.txt and MEMBERSHIP_INTEGRATION.txt.

## Constraints and rulings

- Snapshot of actual dirty product in beta25/source. HEAD-only worktree would omit essential uncommitted product code. BEFORE.json pins1072 files, HEAD/index/worktrees. Dependencies are reused via explicit junctions; do not overwrite source with HEAD.
- Real Provider allowance remains12/12. No new model invocation or customer project modification, first-grant synthesis, authentication changes, external contacts, account registration, contract, publishing or real charging.
- Earlier user approval permits real NSIS install/upgrade/uninstall only inside a disposable Windows guest. Host install/profile/auth/shortcuts/OS settings remain protected. Existing beta3→4 guest evidence is preserved; it is not a new-version PASS.
- Official Provider docs distinguish subscription login from commercial integration. UI metadata must not certify commercial eligibility or create entitlement. Unknown methods remain UNKNOWN; do not read/copy credential files.
- Free collaboration/verification/rework/Brain remain available. No speculative queue/security framework, membership server or new authentication broker. Existing experimental memory remains experimental.

## Review focus

- Authentication output containing credentials/email must yield only method enums, never raw status/identity.
- Support export is built in Main from trusted local state; no arbitrary Renderer fields, prompts, paths, IDs, logs, Brain, tokens or account data. No silent export/upload.
- Invalid signed webhook payloads must reject before state change; no paid entitlement is introduced.
- Guest installer must reject the protected host and unknown guest; bind installers, version, hash and prior receipt. No host execution even when guest tooling fails.
- Synthetic study/Worker observations and payments cannot become real customer, value or revenue results.

## Tasks

- [x] Provider route clarity. Add `desktop/local-provider-policy.cjs` pure `authentication(provider, output)` and `review(provider, method)` returning enums/public guidance only. Use it in `local-providers.cjs` discovery; display concise connection method and expandable commercial/cost guidance in `renderer/local-view.js`. Tests: known API/subscription/cloud/unknown/malformed output, credential non-leakage, no automatic auth or changed runtime permissions. Official source review recorded separately.
- [x] Private support export. Add `desktop/local-support.cjs` `report(snapshot, {version,platform,arch})` with strict content-free allowlist and bounded typed fields; wire `local.support.export` in Main/security and existing Settings. Preserve raw full-record export with its warning. RED/GREEN tests for secrets nested in arbitrary fields, errors/paths/Provider output, unknown states and Renderer payload rejection; packaged save-dialog behavior using synthetic state.
- [x] Payment input robustness. Inspect existing `commerce/membership.py` and its tests. Add meaningful malformed signed-payload/atomic-state regressions; minimally validate structure only where the existing code demonstrably fails its contract. Retain trusted customer/price binding, idempotency/order rules, separate DB and `desktopEntitlement=false`. No live keys/listener/checkout/receipt authority.
- [x] Installation safety. Build separate beta25 NSIS plus hashes. Reuse existing p475 guest tooling and input dependencies with pinned candidate and preserved baseline installer. Inspect official `wsb` CLI; create disposable offline guest with read-only inputs and one dedicated writable evidence exchange. Read-only reviewer validates boundary scripts first. Run clean install and baseline→25 upgrade with synthetic SQLite/Brain/settings/permissions; uninstall/reinstall if safe. Preserve historical proofs and label all unexecuted fields. No forced host fallback.
- [x] Study and Plus readiness. Reuse existing viewer/answer key/observation kit and repeat-request memory. Check current build/source identity; prepare no-data templates, synthetic-vs-observed distinction, first-task/repeat-use and Free-vs-Plus decision criteria. Do not build a new scheduler or declare value. Update provider/cost/support/privacy/installation handoff and launch gates based on fresh results, with actual account/contact approvals grouped for later.
- [x] Final verification. Narrow tests first, full Desktop and relevant Python once final source is stable; actual separate Windows Electron and fresh content captures. Guarded integration and source/product/package parity; SHA256, release manifest/report/roadmap. User data and dirty changes preserved; no commit/push.

## Ledger

- Initial source version beta24. Root developer bootstrap fails on pre-existing Windows `fcntl` import; `harness status` executable missing. No changes made to that unrelated developer CLI.
- Existing p475 report proves beta3→4 NSIS installation/data preservation in Windows Sandbox. Sandbox/official wsb CLI are now present; no OS feature changes needed. New build must get its own receipts and evidence.
- Provider official docs rechecked read-only; no registration/credential/model call made.

- Final candidate beta26 (beta25 intermediate preserved). Desktop613 PASS/1 SKIP at test-concurrency2; original concurrent run612 PASS/1 FAIL/1 SKIP retained; affected workspace23 PASS standalone. Python115 selected PASS. Packaged answer/process72 plus setup/settings108 plus Provider/private-support18 cases. Main dialog fixtures check cancel/new/existing file preservation.
- Fresh offline Windows11 Enterprise build26100 guests: actual beta26 clean NSIS and actual beta4->26 upgrade, synthetic project/session/grant/Brain/preferences, new synthetic task, actual uninstall and reinstall restoration all PASS. Immutable boundary/manifest/receipts and host-sealed SQLite/file comparisons under install/runs/0.4.1-beta.26. No real Provider calls; restore Worker attempts0. Only owned Sandbox UUIDs stopped; final list empty.
- Initial QA readiness0x80070520, missing NODE_PATH and undefined JSON projection failures are preserved separately. Startup retry is read-only and bounded; installers never blindly repeat. Product UX feedback bug got RED/GREEN and a separate26 build;25 evidence is not relabeled.
- Remaining gates: native taskbar/shortcut visual verification NOT_RUN (Windows desktop automation GetCursorPos access denied); OS DPI NOT_RUN (Electron zoom only); unsigned installer, dependency redistribution review PARTIAL; commercial auth eligibility/customer outcomes/Plus willingness to pay/payment-provider sandbox and actual checkout not confirmed. No host fallback or security setting change.
