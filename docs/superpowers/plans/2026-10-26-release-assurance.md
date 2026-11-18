# Remaining Commercial Release Assurance Implementation Plan

> Execute inline using Superpowers executing-plans; one independent Reviewer at final high-impact provenance/privacy review. No commits.

**Goal:** finish feasible release/compliance preparation for existing beta26 without changing its tested runtime or relabeling old evidence.
**Architecture:** read actual Windows distribution (ASAR modules, vendored assets, embedded Python, Electron/Chromium licenses); generate user-readable notices and a fail-closed artifact audit into a fresh output directory. Retain current adapters/SQLite/permissions/payment projection. Prepare factual local data/support and operational decision records.
**Tech Stack:** existing Node stdlib and build-time @electron/asar, existing Python/Node tests and Windows Sandbox/Playwright tools.
**Spec:** user '상용 출시 전 남은 작업 진행해', prior beta26 gates, docs/commercial/LAUNCH_GATES.txt.

## Constraints
- Reuse existing isolated dirty snapshot. commercial-next/BEFORE.json pins1079 effective product files/HEAD/index/worktrees. Main product/profile/auth/website/releases untouched until guarded scoped integration.
- Provider evaluation12/12 exhausted. No API evaluation, subscription/auth changes, customer contact/collection, signup/contracts, public publishing or real payments. Real isolated Windows installs remain authorized; host installs forbidden.
- No new payment/identity/Agent framework. Legal eligibility, customer value, signing certificate and external-provider sandbox cannot be manufactured by local tests.
- beta26 runtime unchanged: outputs are release tools/docs/sidecars. Existing installer hash remains the validated identity; any actual binary/code change needs a distinct candidate and matching fresh proof.

## Review Focus
- Inventory only shipped files; normalize Windows ASAR paths without dropping modules. Metadata alone is not license permission. Nonstandard/missing licenses remain review-required.
- Keep real license notices byte-identical; no empty notice or absent required Python/vendor text produces success. Reject symlink/out-of-root/malformed metadata.
- Never read credential/profile data or send dependencies/code externally; audit operates on the explicit public distribution only. New outputs cannot replace existing artifacts.
- Generated HTML/text escapes content and never injects an operational email, a merchant claim or fake owner.
- Audit technical PASS cannot imply signed, legally approved, public-ready or paid-demand-valid. Signature/OS DPI/native icons/customer/provider/payment gates remain separate.

## Tasks
- [x] Release notice/audit tool: desktop/tools/release-notices.cjs, desktop/tests/release-notices.test.cjs. RED/GREEN tiny archive fixtures: Windows/posix paths, actual packaged identities/license texts, missing notice, custom SDK license status, malformed package metadata, linked external input, output collision. Export inspect({entries,read}), collect(releaseDir), writeNew(outputDir,report); CLI explicit release/output only. Build-time asar reused, no dependency added.
- [x] Run tool against immutable beta26 and generate scoped accessible third-party notice bundle plus artifact hashes. Verify exact source bytes and report unresolved licensing separately; no universal legal approval.
- [x] Operational/privacy/provider/signing/payment readiness: official source review, public operating profile (owner/support details pending user), factual local-vs-Provider data flow, user support/recovery/incident and payment sandbox go-live steps. No actual collection or service mutation.
- [x] Native Windows remaining proof: recheck desktop accessibility; if available, use disposable offline existing QA and actual Shell/OS DPI checks, otherwise keep precise NOT_RUN reason. Do not change host OS DPI/protection/pins.
- [x] Proportional verification, independent review, minimal guarded integration, preserved1079 originals, package26 unchanged, roadmap and final evidence report. No redundant full Runtime suite when runtime bytes have not changed.

## Ledger
- Initial beta26: Desktop613PASS1SKIP, selectedPython115PASS and actual guest install4->26/removal/reinstall preserved. Previous evidence, not new tests this task.
- Repository bootstrap reattempt: existing Windows fcntl import failure; harness executable unavailable. Logs preserved under prior work folder; no unrelated workaround.
- Official OpenAI app-server auth commercial restriction confirmed. Claude legal text distinguishes unmodified user-owned binary from third-party SDK integration; billing support article alone does not settle distribution rights. No external accounts contacted.
- Asked only for materially missing public operator/support/privacy-contact identity. No answer is assumed from elapsed time.

- Implemented offline tool12 RED/GREEN tests and20 proportional regressions PASS; real14 known-component notices, all original bytes/hash matched. Ruling: scope is ASAR npm manifests/pinned Cytoscape/aggregate Electron-Chromium-Python only; full distribution license coverage and legal approval remain NOT_VERIFIED/NOT_CONFIRMED. Independent reviewer required strict input/writer digests/references/claims, junction rejection and SDK manual review; all fixed before final use.
- Windows visual access recovered after activating the target window; an initial occluded capture did not match the target and was not treated as evidence. New offline owned Sandbox8c7e4b1b-e5dd-4403-a2b4-ad4507d8335f actually installed unchanged26, verified exe hash/version/default userData, native desktop/start/window/taskbar official icons PASS with Sky screenshots. OS scale200 observed;100/125/150 NOT_RUN because this Sandbox exposes no Display page and direct display URI did not expose it. No registry/host DPI/security/clipboard change. Closed app asserts0projects/0sessions/no grants/all providers unauthenticated, real model0; only owned VM stopped, final Sandbox list empty.
- User supplied individual operation and support/privacy contact e3560@naver.com. Legal name/merchant identity not supplied; no invented values or actual publication. Data/support and Free beta use notices stay drafts; no UI bulk-delete promise.
- Read-only39 extracted PE signature records:32Valid supplier signatures,7NotSigned incl current setup/main. No certificate purchase/import/private-key use. Required post-signing own binaries/uninstaller/updater/applicable PE publisher/hash/timestamp policy remains blocked.
- Same beta26 runtime/installer is intentionally preserved; no rebuild or new model quality claim. New outputs are only local build tools/tests/docs/sidecar preparation and do not certify public or commercial launch.
