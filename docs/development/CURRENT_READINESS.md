# Current Voruvi readiness

Updated 2026-12-02. The Windows QA baseline is **0.4.1-beta.47.6**. The unsigned Windows preview is publicly downloadable. Publisher-signed production acceptance remains open. The [release validation record](PUBLIC_RELEASE_VALIDATION.md) identifies the exact tested installer, its build inputs, and the remaining distribution checks. Company/Harness acceptance and earlier personal-tool experiments have separate evidence. For a new checkout, see the [development handoff](VORUVI_HANDOFF.md).

## Can a new user install and just sign in?

**Not yet.** The package includes the local Python engine, but not a provider subscription, API credits, provider CLI installation or project toolchains. The supported first-use sequence is:

1. Install the appropriate official Codex or Claude Code CLI.
2. Authenticate through its official supported flow. Browser website sign-in alone does not establish the CLI connection. Never paste a password/token into Voruvi.
3. Choose a workspace folder and confirm the initial execution scope. Existing risky-operation approvals remain in force.
4. Describe a task. Commands needed to test/build that particular project must exist; a generic AI login does not install all project dependencies.

Connections settings show applicable install/login actions, fixed login-command copying, an explicit refresh, and return to the existing draft. They do not automatically install software, authenticate an account, grant access or submit AI work.

### Provider availability is not product-distribution permission

- Codex: a real one-turn read-only subscription transport check passed on this machine. It does not prove every account/workspace is eligible, an arbitrary third-party sign-in integration is approved, or full task quality. ChatGPT-plan integration has its own client, host, account and distribution requirements. See [official plan-usage overview](https://developers.openai.com/siwc/token-sharing-open-source).
- Claude: ordinary workspaces now host the user's unmodified installed `claude` directly, using its own official login, print/JSON output and exact session resume. The official [CLI hosting conditions](https://code.claude.com/docs/en/legal-and-compliance) distinguish this from collecting/proxying subscription credentials. No authentication method is removed or converted to API billing. A separate experimental SDK proposal path remains API/cloud-only and grant-disabled; it is not used for ordinary conversation. Technical tests do not constitute vendor/legal approval.
- Unknown billing remains UNKNOWN. CLI token observations and API-equivalent estimates are not actual invoices. No additional paid/model call is authorized by signing in or opening settings.

### Local CLI workspace update (2026-11-24)

Normal Claude conversations now use `claude-cli-host.cjs`, not the Agent SDK
query path. The installed official binary owns authentication; Voruvi passes the
request on stdin, explicitly reapplies the selected per-run permissions and
resumes only the saved session. CLI version 2.1.207 or newer is checked again
before launch. Existing user/project configuration is not rewritten.

An authenticated, bounded, per-run loopback MCP endpoint relays approvals and
existing assigned-team messages. It has an unpredictable server name, rejects
cross-origin/unauthenticated/replayed calls, cannot execute files or commands,
and closes with its run. This is not mobile/remote access. Startup is bounded to
60 seconds. Valid provider results, including error results, receive up to five
seconds for native session cleanup before a forced stop is considered. Protocol
failures and user interruptions stop promptly. Interaction-required CLI tools
cannot be silently approved through this bridge; ordinary conversational questions
remain available.

The new path is covered by synthetic native subprocess/MCP tests and a live
Claude subscription acceptance test on candidate beta.47.5. A scope-checked
one-file edit, independent local verification and a same-session follow-up after
app restart passed in two authorized app turns. See [public release validation](PUBLIC_RELEASE_VALIDATION.md)
for the Codex result and remaining release conditions. The installed application
was preserved.

## Current implementation and local acceptance

| Area | Current scope | Remaining boundary |
| --- | --- | --- |
| Conversations and results | Follow-up requests and collapsed agent work stay in one conversation. Link completion criteria to approved checks and see passed, failed, or unchecked results with evidence. Failed checks open their recorded output and can prepare a repair draft | Live Claude and Codex results cover the previously authorized one-file edit/check/resume. Live automatic rework and broader workloads remain unverified |
| Files/check terminal | Selected changed UTF-8 files, explicit save, conflict comparison, approved deterministic checks, local Git history, base-bound diff feedback | 1 MiB editor bound and same-volume recovery; Git comparisons refuse binary, lossy or oversized content for feedback. Staging, committing and interactive shell remain pending |
| Execution recovery | Authenticated host, lifetime ownership and replay prevention. Actual Windows window close/reopen, UI process crash, host termination and explicit restart, and protected package handover tested | Independent host remains opt-in. Sleep and full Windows reboot still require an isolated acceptance run |
| Storage visibility | Explicit bounded recovery metadata inspection; no content reading/deletion | Automatic cleanup is intentionally absent; evidence and recovery copies must not be deleted speculatively |
| Developer protection | 19-path/38-rule additions-only patch applied under owner's subsequent all-improvements instruction | Review actual current tests; the earlier proposal-only checkpoint is historical |
| Operational diagnostics | Missing session/schema is reported as UNINITIALIZED with nonzero exit; no canonical initialization | A real authorized operational goal/session/adoption is a separate act, not a desktop bug fix |
| Knowledge | Project-scoped retrieval and evidence-linked graph | Reduction in user effort/AI cost is not established by stored knowledge alone |
| Installation | QA candidate beta.47.6 passed interactive fresh installation, upgrade from beta.47.5, and uninstall/reinstall in Windows Sandbox. The synthetic project files, session and exact manual grant survived. The public unsigned asset matches the QA installer digest | The internet-marked download's interactive installation timed out in the recorded Sandbox attempts. Publisher signing, acceptance of the signed installer, and broader Windows coverage remain pending |

## Acceptance still requiring evidence

1. **Live task E2E:** Claude and the new Codex run passed the approved edit/check/restart/continue sequence. The first Codex run remains recorded as a declined add-format change. Live automatic rework and broader workloads still need separate evidence.
2. **Provider diversity:** the direct Claude CLI host has synthetic process/MCP coverage and live coverage for one narrow workflow on Claude Code 2.1.302. Additional CLI versions and provider configurations need separate acceptance.
3. **Knowledge value:** compare the same representative tasks with/without selected knowledge, controlling task/limits; measure correctness and re-explanation, not only retrieval count. No productivity percentage is claimed.
4. **New-user usability:** observe actual first-time users completing setup, a task, result interpretation and a follow-up; test burden and comprehension. No external users have been recruited in this pass.
5. **Windows distribution:** repeat installation, upgrade and removal on the exact signed candidate. Broader Windows coverage still needs its own evidence. See [public release validation](PUBLIC_RELEASE_VALIDATION.md).
6. **Platform-specific tests:** Windows junction/DACL tests and POSIX symlink tests are distinct. Keep explicit platform skips; execute the unchanged POSIX case on its supported platform before claiming that acceptance.

## Separate optional development

- The desktop no longer exposes CSV My Tools or GitHub PR follow-up. Existing tool definitions, CSV results, and PR records remain in local storage. Previously active PR watches are paused on startup, and legacy PR plans cannot start another review, retry, or check through the retired feature. Saved ordinary requests, schedules, and batch runs remain available.
- If an older independent host prevents handover because it still owns a PR watch, the app asks the user to check any running work and quit the previous version, with a Windows restart as a fallback if that version cannot be opened. The update client leaves the old host and its records intact.
- Mobile/remote remains a local read-only projection until an actual target/private transport is selected. No listener, pairing credential or remote execution is enabled. Device selection, expiry/revocation/reconnect and data-preview tests precede activation.
- Enterprise access control, shared organizational knowledge, central policy/audit and managed deployment need a separate architecture/acceptance slice. Existing Company control-plane code is not evidence that the desktop already offers these features.
- Public distribution is currently an unsigned Windows preview. Managed billing, a marketplace, unrestricted extensions and other desktop OSes remain outside the current product scope. Personal features remain free.

## Evidence location

- Hardened beta.47.3 source/regression: `C:/Dev/.artifacts/voruvi-hardening-20261123/`.
- Actual beta.47.3 provider/install/preservation/Git checks: `C:/Dev/.artifacts/voruvi-release-20261123/`.
- Current readiness improvements, focused failures/corrections, full regression and independent review: `C:/Dev/.artifacts/voruvi-readiness-20261123/`.

2026-11-23 baseline, before the local CLI workspace change: Desktop full suite **1,146 PASS / 0 FAIL / 0 SKIP**. A final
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
