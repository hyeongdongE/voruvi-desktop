# Documentation index

Start with the [project README](../README.md) and
[desktop guide](../desktop/README.md) for the current product.

## Current desktop work

- [Personal AI Workspace direction and scope](development/PERSONAL_AI_WORKSPACE.md)

- [Voruvi development handoff and new-PC setup](development/VORUVI_HANDOFF.md)
- [Implementation walkthrough and local practice](development/VORUVI_IMPLEMENTATION_GUIDE.md)
- [Windows QA baseline, build hashes and release checks](development/PUBLIC_RELEASE_VALIDATION.md)
- [Current readiness, first-use prerequisites and remaining acceptance](development/CURRENT_READINESS.md)
- [Local official CLI workspace implementation and validation](superpowers/plans/2026-11-24-local-cli-workspace.md)
- [Unified workspace specification](superpowers/specs/2026-11-19-voruvi-unified-workspace.md)
- [Workspace implementation and verification record](superpowers/plans/2026-11-19-unified-workspace-delivery.md)
- [Simplified conversation setup](superpowers/plans/2026-11-18-conversation-setup.md)
- [Source snapshot and Git boundaries](../SNAPSHOT_NOTICE.md)

These records describe their own revisions and runs, not the acceptance status
of a later source revision, installed app, or real Provider run.

## Engineering and operational contracts

- [Codex instructions](../AGENTS.md) and [Claude Code instructions](../CLAUDE.md)
- [Provider migration operations](provider-migration/OPERATIONS.md)
- [Harness workflow](HARNESS.md) and [evidence hygiene](EVIDENCE-HYGIENE.md)
- [Canonical execution authority](CANONICAL_EXECUTION_AUTHORITY.md)
- [Knowledge operations](second-brain/OPERATIONS.md) and
  [learning/checkpoint rules](second-brain/LEARNING.md)
- [Context efficiency](context-efficiency/OPERATIONS.md)

These preserve permission, evidence, authority, and recovery semantics. Their
presence does not restore the original canonical runtime or authorize live work.

## Earlier experiments and historical records

- [Personal-software experiment](next/README.md)
- [Earlier evaluation records](evaluation/beta472/README.md)
- [Earlier beta.47.1 evaluation](evaluation/beta471/README.md)
- [Original Windows migration guide](development/CLEAN_SNAPSHOT_WINDOWS.md)
- [Historical test transcripts](evaluation/history/README.md)

Retain their dates, scope, and NOT_RUN/UNKNOWN limits. Archived test counts do not
describe the latest desktop revision.

## Where new files belong

| File type | Location |
| --- | --- |
| Product entry points and setup | Root and desktop README |
| Approved feature definitions | `superpowers/specs/` |
| Implementation plans and source-linked verification notes | `superpowers/plans/` |
| Version-specific evaluation documents | `evaluation/<version>/` |
| Historical text transcripts | `evaluation/history/` |
| Runtime state, credentials, raw captures, dependencies, packages | Outside tracked source; see `.gitignore` |

Preserve executable import paths when organizing documents. Do not delete user
data or evidence to make the tree cleaner. Git source control is not a user-data
backup.
