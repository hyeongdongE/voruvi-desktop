# External review hardening implementation plan

Current-state update: the later owner-approved remaining-improvements pass applies the 38-rule protection patch and improves startup/readiness diagnostics. Earlier proposal-only and no-install/call statements below retain their historical scope. See [current readiness](../../development/CURRENT_READINESS.md) and [follow-up execution record](2026-11-23-readiness-completion.md).

> **For agentic workers:** Use superpowers:executing-plans inline. A fresh independent reviewer checks the final high-risk diff.

**Goal:** Fix the verified editor and execution-lifecycle defects from the November 23 external review without changing user data, grants, free access, or Provider allowances.

**Architecture:** Retain the existing runtime, ownership lease, authenticated IPC, editor save tickets, native ACL-preserving replacement, and verification gates. Fix their edge cases rather than introducing parallel systems.

**Tech stack:** Electron/Node, Windows PowerShell, Python unittest, existing browser fixtures.

**Spec:** Owner-approved improvement sequence in the current conversation; source review PDF is external input, not execution authority.

## Constraints and baseline

- Existing isolated worktree, branch `codex/voruvi-current-baseline-20261118`, initial HEAD `8a6ede1`; no initial dirty changes.
- No actual Provider calls, installer replacement, operating-system changes, production database restore, or automatic commit/push.
- Protected permission/authority files must follow their original governed change path. Prepare a concrete additive permission patch and validate the proposal without silently applying it.
- Missing canonical Company session / Harness goals table remains a pre-existing blocker; do not initialize or fake it.
- Test evidence and synthetic profiles: `C:/Dev/.artifacts/voruvi-hardening-20261123/`.

## Review focus

1. Unicode user/project paths and mixed original newline/BOM bytes; no silent content conversion.
2. A project below Git toplevel never broadens its grant or opens a different similarly named nested file.
3. Missing/corrupt endpoint, reused PID, unavailable host, and shutdown race never create a second writer or kill an unrelated process.
4. Request retention must not disable stop or permit an evicted mutation to execute twice.
5. Portable test selection and failure timeouts must not hide unsupported security behavior or alter frozen evaluation answers.

## Work sequence and acceptance

- [ ] **1. Protected configuration:** re-run the exact parity check, enumerate missing entries, prepare an additions-only settings patch. Proposal parity passes; live parity stays explicitly blocked until governed application.
- [x] **2. Editor safety:** RED tests for Unicode native saves, subdirectory selected paths, non-Git selected-file rejection, EOL/BOM roundtrip. Fix encoding and path contracts; retain conflict/hash/ACL/recovery guards. Focused editor/review/browser tests GREEN.
- [x] **3. Host recovery:** RED tests for missing endpoint shutdown, reused PID, partial descriptor, and busy owner. Use lifetime ownership plus authenticated endpoint, recover interrupted descriptor publication under ownership (see ruling 3), preserve unsafe profiles and live work. Connection/service/upgrade tests GREEN.
- [x] **4. Bounded request history:** RED capacity/stop/replay tests. Bound admission while preserving the lifetime no-repeat guarantee and in-flight records; maintenance and stop stay reachable without opening permission bypasses. GREEN targeted service tests.
- [x] **5. Original formatting:** preserve source newline/BOM at save boundary, reject unsupported mixed-format conversion, and verify actual browser input plus native output bytes.
- [x] **6. Test portability:** centralize test Python resolution, bound waiting for unentered transport, declare Windows-only native save/host tests without bypassing production guards. Validate resolver and existing tests.
- [x] **7. Specific inventory drift:** confirm the expanded profile has 713 unique IDs; preserve frozen manifest and byte contract through explicit checkout attributes (see ruling 2). Broader Company/Harness schema and caller declarations remain outside completed verification, listed below.
- [x] **8. Final verification:** proportional regression, independent reviewer, fixes, complete desktop source suite where supported, native synthetic Windows file path/format checks. Record actual failures/skips/NOT_RUN separately.

## Explicitly deferred policy

Active schedules continue to block idle upgrade until safe schedule handover has independent evidence. No silent pause, skipped occurrence, permission change, or automatic retry is introduced.

## Execution ledger

Implementation entries and fresh verification results will be appended below. A completed subtask does not imply real AI quality or installed upgrade acceptance.

### Implementation checkpoint

- Protected settings: 19 missing paths, 38 additive Edit/Write deny rules prepared in `2026-11-23-protected-permissions.proposed.patch`. `git apply --check` passes; `.claude/settings.json` bytes unchanged. Live parity remains FAILED with 19 subtest findings, not fixed or suppressed.
- Editor: native JSON is transferred as ASCII base64 and explicitly decoded as UTF-8. Actual Unicode source/recovery paths save successfully. Source LF/CRLF and existing UTF-8 BOM are retained; mixed newlines and newly introduced BOM are refused before ticket consumption. Browser normalization alone is not a change. An actual browser regression additionally caught HTML textarea stripping a leading blank line; the renderer compensates without altering the source text.
- File boundary: Git status is constrained to the authorized cwd and root-relative entries are remapped to cwd-relative names. Selected diff and editor agree. Selected-file failures cannot fall through to a non-Git view. No grant expands to the Git toplevel.
- Recovery: authenticated endpoint connectivity and kernel lifetime ownership replace PID liveness decisions. Missing/partial/stale descriptors are archived inside the audited private directory only under free ownership. Active/uncertain work and replacement instances block dead-host detach. Known STOPPED history is allowed; unknown states fail closed.
- Capacity: retain the existing 4,096 normal mutation tombstones and 64 MiB response-byte ceiling. Only the two authenticated idempotent host-retirement actions receive bounded, coalesced control records at capacity. Ordinary mutations, changed-ID payload conflicts, maintenance separation, and replay guards remain enforced.
- Test portability: common Python resolver with platform venv selection and explicit `TEST_PYTHON`; legacy proposal override retained. Positive Windows native tests are explicitly scoped while common guard/path/schema checks remain active. Added Linux ownership fail-closed probe. Global five-minute source-test bound and a bounded, failure-aware transport-entry wait remove the missing-Python hang.
- Expanded selection actually discovers 713 unique IDs; the profile and its exact-count test now agree. Original frozen inputs and SHA-256 values are unchanged.

### Recorded rulings

1. **No direct protected-file edit.** The proposed permission change is reviewable and additions-only, but the existing governed approval path and missing canonical state are not bypassed.
2. **Preserve the frozen byte contract rather than re-freezing.** Original beta471 SHA values describe CRLF bytes. Three exact `.gitattributes` entries reproduce those bytes on LF-default checkouts. A disposable Git checkout regression verifies the original hashes, without rewriting gold, manifest, or protected scorer code. This replaces the initial plan's optional new manifest approach.
3. **Retain exclusive endpoint publication.** Keep `wx` plus sync instead of adding an overwrite-prone publication rename. Owner-gated recovery of interrupted publication fixes the permanent block while preserving no-clobber semantics. Recovery never treats an unsafe profile/link as disposable state.
4. **Keep lifetime replay protection.** No ordinary write record is evicted merely to admit more writes. At the limit, users can safely stop/restart; authenticated retirement remains reachable. No arbitrary `service.*` bypass was introduced.
5. **Do not relax active-schedule update deferral.** Schedule migration remains a separate policy/verification gate.

### Independent review and failures retained

The read-only independent reviewer found additional host-replacement and idle-state edge cases. They were fixed with changed-instance, current-build replacement, disappeared endpoint, unknown-state, queued-work, and STOPPED-history regressions. It also identified the missing BOM-absence guard; that is now explicit. Final review reported no remaining Critical/Important findings in the implemented diff, with the full Desktop run pending.

The first real-process regression failed on a stale descriptor from a different dead build; handling now authenticates the old endpoint before deciding whether to hand over or recover. The corrected actual-process group passed 17 cases. Two initial VM race-test fixtures omitted `__dirname`; those fixture errors are retained and were corrected, not counted as product reproductions. The real unknown-state RED is in `reviewer-unknown-red.log`.

An existing geometry test hit a detached DOM node during an application rerender. Its scroll and bounds measurement now occur atomically and assert both horizontal and vertical visibility, without forced clicks or removed checks. Final formatting/browser group passed 23 cases in both languages. All RED/failed attempts remain under the evidence directory.

### Still outside verified completion

- Protected deny-list application and live parity: **BLOCKED_GOVERNED_APPLICATION**.
- Full Company/Harness discovery and the external report's remaining schema/caller/promotion drifts: not claimed fixed; do not update security inventories or manufacture governed outcome IDs just to turn them green.
- Missing operational data, Bubblewrap, WSL/browser installations, production service accounts: no automatic restoration or OS changes performed.
- Actual WSL native feature acceptance, actual Provider quality, package installation/upgrade, and public release: **NOT_RUN**.
- Existing user installations, sessions, grants and databases preserved; no actual Provider/model call, commit or push in this implementation session.

### Final verified results

- Desktop `npm test`, Windows with installed Playwright/Chromium and explicit Sharp: **1,130 PASS / 0 FAIL / 0 SKIP / 0 cancelled**, 702.12 seconds. The full log includes the final stopped-plan, replacement-host, disappeared-endpoint, Unicode/BOM and actual-browser formatting regressions.
- Combined deduplicated Python desktop contracts + frozen-checkout/profile/offline-benchmark suite: **143 unique tests; 142 PASS / 0 FAIL / 0 ERROR / 1 SKIP**, 31.49 seconds. The pre-existing skip is `tests/test_desktop_engine.py`'s POSIX symlink-boundary case, explicitly unavailable on Windows. Windows junction/DACL/locked-file boundaries ran in native Node regressions instead; this is not a claim that the POSIX case ran.
- Independent reviewer: no remaining Critical/Important issues in the implemented diff. Its additional races/state-format findings are regression-covered and included in the final full run.
- Targeted/native/browser/early Python groups overlap the full/final groups and are not added into a larger headline count.
- Live protected-permission parity is deliberately **not green**: 19 missing protected paths remain until governed application. The proposed 38-rule patch passes both Edit and Write coverage checks, preserves every original deny rule and the original allow/ask lists, and passes `git apply --check` without applying it.
- Original frozen input hashes and protected settings bytes remain unchanged. Source syntax, final diff, indexed scope, and preserved-byte checks are recorded in `verification-summary.json` under the evidence directory.

Overall: **IMPLEMENTED_SCOPE_VERIFIED / PROTECTED_SETTINGS_APPLICATION_PENDING**. This is not full Company/Harness acceptance, release approval, a Provider-quality result, or installation/upgrade validation.

### Authorized installation and single Provider smoke checkpoint

The owner subsequently authorized actual Provider validation, installed-app replacement, commit and push. They specifically approved **one Codex default-model turn using only synthetic input, no file modifications and no additional paid API**. This supersedes the earlier no-call/no-install/no-commit constraints only for the actions below; protected source governance and all existing data/permission boundaries remain intact.

- Release version: **0.4.1-beta.47.3**. Package and lockfile root versions agree; dependencies are unchanged. The version increment identifies the hardened bytes separately from the existing beta.47.2 build.
- Actual Codex transport: **PASS**, one submitted turn, model `gpt-6.2-sol`, existing ChatGPT-subscription authentication, read-only execution, approval policy `never`, zero tool events and zero file modifications. Input tokens: 17,918; output tokens: 70. Additional paid API keys were excluded. Actual billing, internal model-request count and internal HTTP retry count are **UNKNOWN**. The one-turn allowance is consumed; no additional request is authorized. This proves the existing Codex adapter's request/response path, **not** full multi-agent or natural-language Problem-to-Tool E2E or AI quality.
- Build: pinned official Python 3.13.16 archive hash verified; 56 backend files staged through the existing allowlist. `npm ci --no-audit --no-fund` and `npm run dist -- --config.nsis.runAfterFinish=false` succeeded. The NSIS candidate is unsigned; no OS security setting was changed.
- Package runtime: the actual packaged ASAR passed detached-host bootstrap, UI-crash reconnect to the same host, and explicit-quit checks with a synthetic profile and zero Provider requests.
- Installation: the original beta.5 install and user-data directories were copied to a private backup and all 158 installed files / 88 user files hash-verified before replacement; no reparse points were skipped. The actual per-user NSIS replacement exited 0 and registry version is beta.47.3. Installed EXE, ASAR and engine-manifest hashes match the candidate. This is an actual upgrade check on this local profile, not a general installer compatibility claim.
- Actual installed-app launch: **PASS** with `isPackaged=true`, beta.47.3 and the original user-data directory. The current AI-workspace sidebar was awaited before screenshot review. The local embedded engine and free-access state were ready. This profile contains no projects, sessions or queued automatic runs; no task was started and no Provider turn was sent by installed-app QA.
- Preservation after launch: all 13 original non-database local-profile files are byte-identical, including identity, preferences and vault/repository files. All original 12 SQLite tables and three rows retain their data. Runtime initialization only added an empty `plans` list and advanced its revision; all original runtime fields/values are equal. SQLite quick check passes. Browser caches may change normally. No restoration/reset was used to obtain this result.
- Installed/source parity: 122 desktop/runtime/renderer/Playground files match current source bytes; package dependencies match. All 56 installed backend modules match the current allowlist and source SHA-256 values.
- Fresh package-focused checks: four Node bundle/identity/boundary cases and three Python bundle cases passed. These overlap earlier coverage and are reported separately rather than added to the 1,130/142 headline counts. Production logic was unchanged after the full regression; only package-version metadata and this checkpoint were added.
- QA corrections: the first installed-smoke harness attempted to read an unsuccessful response envelope, and an early screenshot preceded renderer hydration. The external QA harness now validates the envelope and waits for the current sidebar. Both checks then passed; **no production startup code was modified**. Initial postlaunch byte-only database comparison rejected the expected runtime revision/default initialization; the corrected semantic comparison proves exact preservation of original fields and permits only that observed empty-list addition. The ASAR audit uses native archive path separators on Windows. Failed attempts remain available as evidence, not counted as product failures or extra passing tests.
- Remaining blockers are unchanged: live protected-path parity still has **19 findings**; the 38-rule additive patch remains proposal-only. Missing Company/Harness canonical state and unverified broader schema/caller/promotion issues are not declared resolved. No protected configuration, permissions, payment or public deployment was changed.

Reproduction evidence: `C:/Dev/.artifacts/voruvi-release-20261123/` contains `real-provider-result.json`, `provider-allowance.json`, `build.log`, `packaged-qa/results.json`, `installed-smoke.json`, `installed-current-ui.log`, `installed-app.png`, `postlaunch-preservation.json` and `installed-asar-source.json`. Original install/profile backups and private manifests stay outside Git under its `private-backup/` directory. Source regression evidence remains in the earlier hardening folder. Commit/push completion must be established from the resulting Git and remote SHA; it is not implied by this pre-commit checkpoint.
