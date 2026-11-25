# Local CLI workspace implementation plan

**Goal / accepted spec:** Voruvi manages the user's installed, unmodified Claude Code and Codex, their own official login, project sessions, approvals and verified results. It does not collect credentials, resell inference, or require a separate API key for ordinary local CLI work.

**Architecture:** Keep Codex app-server. Run ordinary Claude conversations directly through documented CLI print/JSON output, explicit per-run permissions and exact session resume. Bridge approvals and existing scoped team coordination through an ephemeral authenticated loopback MCP server using the existing MCP dependency. Keep the experimental SDK proposal-only path API/cloud-only and disabled by its existing zero-call grant. No hidden control-protocol reimplementation, new framework or credential proxy.

**Constraints:** Preserve existing user data, grants, independent verification and free features. No model calls, login, credential reads, installation replacement or remote publication in this slice. Native metadata/help probes only. Existing historical test results are not fresh evidence.

**Review focus:** unauthenticated/cross-origin MCP calls; late/duplicate approvals and MCP calls; process or parent loss; permission/session mismatches before result acceptance; packaging of existing MCP imports and UI copy in both languages.

- [x] Task 1 — RED tests for direct unmodified CLI hosting, own subscription, resume, exact permissions, cancellation, malformed output, approval denial, team scope, metadata/redaction and loopback authentication. Retain SDK rejection tests on the separate proposal entry point.
- [x] Task 2 — Implement bounded per-run MCP bridge and CLI adapter, reuse existing usage/diagnostic/approval mappings, stop owned processes and dispose bridge. Wire normal `startClaude` to host and retain SDK only for `proposalOnly`.
- [x] Task 3 — Update connection guidance and fixed login-copy command to official `claude auth login`; remove ordinary-workspace API-only restriction. Test dispatch without changing credentials, permissions or existing sessions.
- [x] Task 4 — Targeted regression, independent security review, full desktop regression and candidate packaging/native isolated-profile checks as feasible. Record actual versus synthetic and NOT_RUN live model status. Review final diff.

## Evidence and decisions

- Baseline: clean worktree at `20263fe`; current session bootstrap and Harness status are genuinely UNINITIALIZED, not repaired by fabricating canonical state.
- Previous full baseline: Desktop 1,146 PASS, not rerun for this plan yet.
- Installed Claude Code help/version 2.1.302 inspected without a prompt/login. Public `--permission-prompt-tool`, stream JSON, `--resume`, permission mode and MCP HTTP contracts are used; undocumented SDK control frames are deliberately excluded.
- Official sources: https://code.claude.com/docs/en/cli-reference ; https://code.claude.com/docs/en/errors#permission-prompt-tool-returned-an-invalid-result ; https://code.claude.com/docs/en/legal-and-compliance . CLI installation/authentication stays owned by the user/provider. Technical integration is not a legal opinion or vendor approval.
- CLI permission tools cannot approve tools marked as requiring user interaction. Such requests must be denied safely and answered in the normal conversation, not represented as completed interactive dialogs.
- Review fixes: random per-run server names avoid namespace confusion with project/user MCP configuration; unchanged permission answers omit large echoed inputs. Direct host now requires CLI >=2.1.207 before launch, preserving the modern permission contract. Startup is bounded to60s; valid success/error results get bounded5s native cleanup, while protocol failures/user cancellation stay immediate. Each issue was reproduced with a failing targeted fixture before correction.
- Native metadata caveat: `claude --mcp-config extra.json -- mcp get NAME` did not see a unique dynamic name, so this subcommand cannot establish print-mode merge precedence. The metadata experiment is INCONCLUSIVE, not proof of a runtime collision or its live fix. The random namespace defense is tested through real synthetic subprocess arguments and the authenticated MCP bridge.
- Verification scope ruling: the first full regression began before review fixes and is historical/overlapping evidence. Final acceptance relies on a frozen-source focused regression of all affected adapters/runtime/permissions/UI/usage/team paths, packaged-source parity and fresh native candidate checks. Do not call the earlier run a full current-source acceptance, or add overlapping test counts together.

## Final local evidence

Evidence directory: `C:/Dev/.artifacts/voruvi-cli-workspace-20261124/` (outside Git).

| Check | Actual outcome / boundary |
| --- | --- |
| First full desktop regression | 1,169 PASS, 0 FAIL/SKIP/cancelled, 967.689s; started before final review changes, so this is pre-review regression evidence |
| Frozen-source affected-path regression | **79 PASS, 0 FAIL/SKIP/cancelled**, 25.169s; `final-current-source.log`; no source changes afterward |
| Independent read-only review | No remaining source-level blocker; reviewer reran26 host/MCP cases (overlapping the79, not additional unique tests) |
| Candidate build | `npm run pack -- --config.directories.output=release-final-verified`, exit0; separate Windows directory candidate, no NSIS install/upgrade |
| Packaged code parity | All95 desktop JS/CJS files match frozen tested source and ASAR; `final-source-parity.json`; bundled backend56 files match current source |
| Packaged adapter | Actual candidate executable/ASAR with synthetic CLI and approval only: new/resumed runs PASS, two denials, no unauthorized file write; `packaged-adapter.json` |
| Actual Electron UI | Isolated profile; English/Korean,1440×900/light/100%,1024×768/dark/125% Electron zoom; no overflow/renderer errors; eight captures, English small/Korean large visually inspected; `native-readiness.json` |
| Real provider task | **NOT_RUN**, zero new model calls; official metadata/help probes are not AI task E2E |
| Preservation | No existing installation/profile replacement, credential extraction, saved provider setting edits, permission migration, payment, commit or push in this slice |

Use only the candidate under `staged-app/release-final-verified/win-unpacked/`.
Earlier build folders in the evidence directory predate review fixes and are
retained for traceability, not current acceptance. Actual Claude permission-tool
compatibility, live task correctness and session-resume quality still require a
new explicitly authorized model-call evaluation; synthetic wiring is not that
evidence. Actual OS DPI/Windows IME and installer upgrade are not tested here.
