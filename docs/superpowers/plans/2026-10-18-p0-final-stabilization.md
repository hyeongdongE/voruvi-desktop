# P0 final stabilization and approval preparation

> Execute inline with superpowers:executing-plans; independent review for any ACL recovery tooling.

**Goal:** Preserve the proven diagnosis, safely prepare a single-file recovery, and establish fresh model-free regression evidence before requesting explicit approvals.
**Spec:** User's AI Supervisor P0 final stabilization request in this chat.

## Constraints

- No original file/ACL changes or model calls before the respective explicit user approvals.
- Inventory only registered historical worktrees. Never scan or chmod the whole Windows user folder; skip links/reparse points.
- No UI redesign, new Provider engine/security architecture, Commit/Push, WSL modifications or canonical Harness activation.
- Reuse proven root-cause evidence. New worktree prevention remains scoped to new empty directories.
- Keep historical E2E14 PASS/2 FAIL. Mark model reruns and Claude post-crash continuation NOT_RUN until actually performed.

## Work

- [x] Save current dirty-source/data baselines; inventory registered worktrees and exact denied files without changing them.
- [x] Prepare bound recovery manifest and read-only preflight/ACL+metadata backup. Any apply must target one verified file handle, reject reparse/hardlinks/path or identity drift, grant concrete host SID Read only, preserve owner/other ACEs; approval required before actual apply.
- [x] Exercise recovery safeguards on disposable synthetic fixtures only. Verify new-worktree scope, neighboring normal-file ACLs, real native UI file-read error behavior and session/data preservation.
- [x] Run full Desktop regression; make a minimal localized fix only if a concrete usability regression is demonstrated.
- [x] Independently review recovery scope/safety, finalize six-item report and separate precise ACL/model approval requests.

Evidence: projectless task outputs/p0-final-stabilization-report.txt and outputs/p0-final-stabilization-verification.json. Desktop 146/146 PASS; source, isolated NSIS test install and primary installed app permission/scope regressions PASS. Historical E2E stays 14 PASS / 2 FAIL.

Approved continuation: user approved the exact single-file read repair and Codex1/Claude1. Pinned host-guard apply ran once; old file content/identity/old ACEs and 5 healthy files preserved. Actual Codex new-worktree artifact read and Claude post-crash conversation continuation PASS; cumulative UI/runtime sends 10, no extra request/retry. Previously approved same-path/current-user 0.4.0 install replacement applied after a consistent profile/program backup; primary installed bits and native checks match the model-tested package. Independent final review found no remaining runtime/preservation/ACL blocker. Its documentation finding is resolved by outputs/p0-e2e-remediation-addendum.json, preserving historical results and limiting PASS to the failed boundaries. Windows Local Trusted P0 COMPLETED in that stated scope; no claim of a fresh whole-16 run or Windows support for excluded POSIX Company/Harness. No Commit/Push.
