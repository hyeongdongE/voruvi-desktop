# Current Voruvi readiness

Updated 2026-11-23. This document separates current product work from historical Company/Harness acceptance and earlier personal-tool experiments. Test counts belong to their named revision/run, not to every future build.

## Can a new user install and just sign in?

**Not yet.** The package includes the local Python engine, but not a provider subscription, API credits, provider CLI installation or project toolchains. The supported first-use sequence is:

1. Install the appropriate official Codex or Claude Code CLI.
2. Authenticate through its official supported flow. Browser website sign-in alone does not establish the CLI connection. Never paste a password/token into Voruvi.
3. Choose a workspace folder and confirm the initial execution scope. Existing risky-operation approvals remain in force.
4. Describe a task. Commands needed to test/build that particular project must exist; a generic AI login does not install all project dependencies.

Connections settings show applicable install/login actions, fixed login-command copying, an explicit refresh, and return to the existing draft. They do not automatically install software, authenticate an account, grant access or submit AI work.

### Provider availability is not product-distribution permission

- Codex: a real one-turn read-only subscription transport check passed on this machine. It does not prove every account/workspace is eligible, an arbitrary third-party sign-in integration is approved, or full task quality. ChatGPT-plan integration has its own client, host, account and distribution requirements. See [official plan-usage overview](https://developers.openai.com/siwc/token-sharing-open-source).
- Claude: the existing adapter uses the Agent SDK. Anthropic's [official SDK overview](https://code.claude.com/docs/en/agent-sdk/overview) states that third-party products cannot offer claude.ai login/rate limits without prior approval. Supported API/cloud authentication or specific provider approval is needed; do not promise personal-subscription-only onboarding. A technically authenticated CLI does not settle these terms.
- Unknown billing remains UNKNOWN. CLI token observations and API-equivalent estimates are not actual invoices. No additional paid/model call is authorized by signing in or opening settings.

## Current implementation and local acceptance

| Area | Current scope | Remaining boundary |
| --- | --- | --- |
| Conversations and results | Same conversation retains requests; collapsed agent work, final answers and actual check states | Full live-provider edit/check/rework/reuse acceptance has not been run with a new allowance |
| Files/check terminal | Selected changed UTF-8 files, explicit save, conflict comparison; approved deterministic checks | 1 MiB file bound, same-volume recovery requirement; no arbitrary shell/PTY |
| Execution recovery | Authenticated host, lifetime ownership, replay prevention and conservative restart | Independent host remains opt-in; active schedules defer update; record capacity may require a safe restart |
| Storage visibility | Explicit bounded recovery metadata inspection; no content reading/deletion | Automatic cleanup is intentionally absent; evidence and recovery copies must not be deleted speculatively |
| Developer protection | 19-path/38-rule additions-only patch applied under owner's subsequent all-improvements instruction | Review actual current tests; the earlier proposal-only checkpoint is historical |
| Operational diagnostics | Missing session/schema is reported as UNINITIALIZED with nonzero exit; no canonical initialization | A real authorized operational goal/session/adoption is a separate act, not a desktop bug fix |
| Knowledge | Project-scoped retrieval and evidence-linked graph | Reduction in user effort/AI cost is not established by stored knowledge alone |
| Installation | beta.47.4 actual per-user upgrade and original-profile preservation passed; installed ASAR/source and backend parity checked | That local profile had no projects/sessions; populated-profile installer upgrade, uninstall and recovery need distinct evidence |

## Acceptance still requiring evidence

1. **Live task E2E:** approved synthetic project, bounded provider/model/call allowance, edit → approved checks → failure/rework → answer → continuation → restart/reuse. Record extra calls and observed usage; do not infer billing or AI accuracy from a transport smoke test. The previous single Codex-turn allowance is exhausted.
2. **Provider diversity:** official Claude authentication/terms and any additional provider must be verified separately. Missing credentials or a support agreement must not be bypassed.
3. **Knowledge value:** compare the same representative tasks with/without selected knowledge, controlling task/limits; measure correctness and re-explanation, not only retrieval count. No productivity percentage is claimed.
4. **New-user usability:** observe actual first-time users completing setup, a task, result interpretation and a follow-up; test burden and comprehension. No external users have been recruited in this pass.
5. **Windows distribution:** signed release requires signing credentials; populated-profile upgrade/uninstall/restore needs a disposable Windows target. Check OS DPI 100/125/150 separately from Electron zoom, actual Windows IME, restricted users, drive layouts and denied permissions. Do not change the host's security policy to obtain a pass.
6. **Platform-specific tests:** Windows junction/DACL tests and POSIX symlink tests are distinct. Keep explicit platform skips; execute the unchanged POSIX case on its supported platform before claiming that acceptance.

## Separate optional development

- Mobile/remote remains a local read-only projection until an actual target/private transport is selected. No listener, pairing credential or remote execution is enabled. Device selection, expiry/revocation/reconnect and data-preview tests precede activation.
- Enterprise access control, shared organizational knowledge, central policy/audit and managed deployment need a separate architecture/acceptance slice. Existing Company control-plane code is not evidence that the desktop already offers these features.
- Public distribution, managed billing, a marketplace, unrestricted extensions and other desktop OSes are not silently activated by this hardening pass. Personal features remain free.

## Evidence location

- Hardened beta.47.3 source/regression: `C:/Dev/.artifacts/voruvi-hardening-20261123/`.
- Actual beta.47.3 provider/install/preservation/Git checks: `C:/Dev/.artifacts/voruvi-release-20261123/`.
- Current readiness improvements, focused failures/corrections, full regression and independent review: `C:/Dev/.artifacts/voruvi-readiness-20261123/`.

Current pass: Desktop full suite **1,146 PASS / 0 FAIL / 0 SKIP**. A final
one-expression compatibility mapping for official `api_key_helper` metadata was
then covered by **37 related tests PASS** and independent review; these overlapping
checks are not added to the full-suite count. The combined current Company/session/
context/protection/desktop-contract Python group is **142 PASS / 0 FAIL/ERROR/SKIP**.
WSL Desktop engine tests are separately **15 PASS / 0 SKIP**, including the original
POSIX symlink case. Actual packaged bilingual UI and native edit/check/conflict
flows passed using isolated profiles and synthetic initial workers; no new real
model call occurred. Installation/profile preservation is actual local evidence,
not a claim of populated-user upgrade coverage or public signed release.

Private backups, account state and captures remain outside Git. The implementation plan records exact completion/evidence; this current-state map does not replace deterministic verification or authority.
