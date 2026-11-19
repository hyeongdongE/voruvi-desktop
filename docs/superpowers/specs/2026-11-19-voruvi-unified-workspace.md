# Voruvi unified agent workspace direction

Status: APPROVED STAGED DIRECTION. Gate A and the first read-only file-review slice are implemented; independent execution is isolated-verified with default activation blocked. This is not complete feature parity. Current commands, evidence and remaining gates are recorded in `docs/superpowers/plans/2026-11-19-unified-workspace-delivery.md`. The inventory below is the original planning baseline.

## User intent

Combine the principal working capabilities of Orca and Herdr with Voruvi's automatic agent coordination and Second Brain. Keep the existing Voruvi product, free personal features, user data and execution permissions. Starting from an AI-specific + determines that conversation's AI. Basic use must require minimal setup.

Product definition: an agent workspace where a user can request work, follow its execution, inspect an actual result, understand its checks, and reuse the useful context and working method later.

The business and performance hypothesis remains unproven: this integrated experience will reduce human intervention and repeated explanations compared with current alternatives. Agent count, stored knowledge count and internal passing tests are not evidence of customer superiority.

## Current inventory and target scope

The implementation column is based on source inspection on 2026-11-19. Tests were not rerun for this planning task; the previous desktop regression of 994 passing tests is historical engineering evidence, not a competitive benchmark.

| Capability | Existing Voruvi | Target |
| --- | --- | --- |
| AI conversations and history | Implemented; recent setup simplification is uncommitted | The selected AI, draft and conversation context stay consistent across navigation/restart; preserve existing direct and team paths |
| Agent coordination and handoffs | Implemented contracts and execution paths | Minimal sufficient roles, concise questions, bounded handoffs and one understandable result |
| Workspaces and Git review | Existing managed worktrees, local Git/diff, feedback drafts | Coherent file, editor, terminal, browser and diff tabs, with precise feedback targeting |
| Verification and repair | Existing host checks, evidence, freshness and constrained repair | Discover checks without forcing JSON entry; inspect the result and clearly state unchecked requirements |
| Shared knowledge | Existing project-scoped retrieval, source/inclusion records and graph | Select useful context without copying unrelated sensitive content; allow correction/exclusion and show what was actually supplied |
| Reuse, schedules and PR follow-up | Existing bounded implementations and recovery paths | Find and re-run a useful method easily; explain changed inputs, checks or permissions before continuing |
| Window-independent execution | Tray/background window lifetime only | Separate versioned execution process, reconnect, cancellation and safe recovery; survive UI closure/crash without duplicate dispatch |
| More agents | Structured integrations mainly Codex and Claude | Capability-based adapters; distinguish terminal-only support from structured messages, approvals and measured usage |
| Mobile and remote | Explicitly scoped local read-only projection only | Authenticated pairing and read-only status first; later exact-run-bound approvals and remote execution |
| Customization and extensions | Compact layout and supported preferences | Safe layout/panel configuration first; capability-scoped extensions with revocation and bounded resources later |
| Cross-platform delivery | Windows development and validation | Separate filesystem/process/credential/platform contracts before claiming macOS/Linux support |

## Customer-visible differentiation to develop

1. **Complete a request with fewer manual steps.** Discover the current project's available checks and suggest a suitable verification path. A simple read-only question should not require development-test configuration. Do not automatically execute discovered commands without the applicable permission. When no useful check exists, show that limitation rather than claiming completion.
2. **Connect the result to current evidence.** Show what changed, which actual checks passed, and what the user still needs to do. If the source changes, invalidate the affected check result. A valid test is evidence for its covered criterion, not proof of every requested outcome. Limit repairs to current authorized scope and stop when the approved retry/call allowance is exhausted.
3. **Continue across agents and sessions without repeating the whole explanation.** Reuse relevant project decisions, current artifacts, unresolved issues and actual checks. Bind their versions and source references. Selection/inclusion receipts establish what context was sent, not that the model understood it or that it improved quality.
4. **Turn a successful way of working into a usable repeat action.** Reuse the verified method with fresh inputs and current checks, keeping old authority separate. Deterministic work should run without a model where supported. Agent-based work may still incur calls; never advertise all reuse as AI-free.

These are an integrated product hypothesis. Orca and Herdr already implement substantial orchestration, review and reuse-related capabilities. Do not market each individual item as exclusive.

## Proposed default experience

- Left: projects and conversations, with existing Claude Code/Codex + entry points; add host grouping only when another host is configured.
- Center: conversation and actual result. Open file, preview, diff or browser tabs only when useful to the current task.
- Optional details: progress, actual checks, referenced knowledge and usage; keep technical activity folded by default.
- Terminal: available on demand, without making it necessary for the ordinary request/result path.
- Mobile: prioritize work needing the user's attention and the latest result, rather than recreating every desktop control.

Retain one combined scope/transmission consent at the relevant boundary. Reuse valid project grants, but do not transfer authority between providers/projects or silently enable full access. Full access remains explicit and request-bound. Provider usage is separate from the free Voruvi application.

## Delivery sequence and acceptance gates

1. **First useful result.** Finish the direct/team conversation journey: consistent selected AI, minimal permission flow, appropriate checks and concise result. Measure steps and time from folder selection to the first usable result; preserve existing data and approval behavior. Establish the same journey in the reference products before claiming superiority.
2. **Independent execution service.** Extract a minimal runtime interface from the current lifecycle. Prove UI disconnect/reconnect, duplicate-message handling, stale response rejection, cancellation, persisted execution and old-version incompatibility using isolated fixtures. UI failure is distinct from computer sleep/reboot or execution-service failure. Do not install an OS service as an incidental step.
3. **Unified work surface.** Add file/editor/terminal/browser/diff incrementally, verifying each. Keep external/agent-produced content isolated from privileged Electron IPC. Preserve the simpler default conversation view. Build on the existing Git and PR follow-up paths rather than adding another authority system.
4. **Agent and usage breadth.** Expand the existing adapter boundary using advertised and tested capabilities. Unsupported approvals, resume or cost reporting must remain explicitly unavailable. Never infer API rights from a user's subscription login.
5. **Mobile and remote.** Implement scoped pairing, authentication, expiry/revocation and read-only status on an explicitly chosen target. Proceed to mutation only after current-run approval/replay/race tests pass. No external listener, credential reuse or public exposure is authorized by this product direction alone.
6. **Customization and wider platforms.** Start with declarative layouts and supported panels. Design extension privileges and isolation before third-party executable mods. Validate platform-specific process, path, security and installation behavior independently.

Develop differentiation items 2–4 alongside these slices, rather than waiting until every competing feature has been reproduced. Existing schedules, knowledge and handoffs need improvement and integration, not duplicate implementations.

## Comparative acceptance experiment

Freeze tasks, input copies, expected outputs and allowed permissions before evaluation. Compare Voruvi, Orca and Herdr on a basic project question, a scoped bug fix with tests, a continuation requiring prior context, a failed check followed by correction, and a saved repeat task with changed inputs.

Record: correct final artifact, false completion claims, unexpected file changes, observed human intervention count/time, repeated explanations, recovery after UI interruption, observed model requests and reported/unknown costs. Measure the user's work by observation rather than inferring it from events. Proposed adoption gate: reduce observed manual intervention without lowering correctness or increasing unauthorized changes; a numeric threshold and approved model-call budget must be fixed before the actual evaluation. No real users, Provider calls, billing or competitive performance measurements have occurred in this planning task.

## Reference products

Official sources reviewed 2026-11-19:

- [Orca features](https://orca.dev/) — chat/terminal, worktrees, integrated tools, remote/mobile and extensions.
- [Orca orchestration](https://orca.dev/docs/cli/orchestration) — tasks, dispatches, helpers, messages and decision gates; some orchestration UI is currently documented as experimental/unavailable.
- [Orca scheduled automations](https://orca.dev/docs/cli/automations) — recurring work, target hosts, prechecks and session reuse.
- [Herdr core](https://herdr.dev/core/) — terminals independent of the UI, helper agents and SSH machines.
- [Herdr guide](https://herdr.dev/guide/) — agent-driven layout/settings changes and helper review workflows.

Relevant Voruvi boundaries: `desktop/local-runtime.cjs`, `desktop/local-composition.cjs`, `desktop/local-verification.cjs`, `desktop/local-brain.cjs`, `desktop/local-repeat.cjs`, `desktop/local-schedules.cjs`, `desktop/local-pr-followups.cjs`, `desktop/companion-projection.cjs` and `docs/development/HERDR_ADOPTION.md`.
