# Codex artifact EPERM investigation and stabilization

> Execute inline with superpowers:executing-plans. One independent review after evidence and any minimal fix.

**Goal:** Prove the cause of the shared E2E-12/E2E-16 Codex artifact read failure and repair only a demonstrated Supervisor defect.
**Architecture:** Keep existing Electron/IPC/LocalRuntime/Provider/SQLite/UI. Trace the OS file open independently of IPC; compare creator identity, path, Worktree and inherited security semantics. Do not introduce a new security architecture.
**Spec:** User's P0 follow-up request in this chat, 2026-10-18.

## Constraints

- No model calls, Commit/Push, WSL edits, administrator elevation, sandbox disabling, or broad permission changes.
- Original inaccessible Codex file and current user data remain untouched. Save all existing dirty source hashes first.
- Model-free local Codex sandbox command execution is diagnostic only: no thread/start, turn/start or sampling request. Use existing provisioned sandbox, never a setup/elevation command.
- If evidence remains incomplete, retain PARTIAL and record NOT_RUN for new live-provider E2E instead of inventing a fix.

## Steps

- [x] Trace prior failures, capture fresh exact read/open errors and normalized path equality in Node/source and installed runtimes.
- [x] Compare Windows metadata/security on the existing synthetic worktrees and reproduce with a new synthetic file, without editing the historical file or global ACLs.
- [x] If proven necessary, add failing regression coverage for the demonstrated creation/read boundary, implement the smallest coherent fix, and keep existing session/worktree semantics.
- [x] Run source and newly installed Windows verification with zero model calls; run complete Desktop regression and proportional data-integrity checks.
- [x] Independent review, final diff/baseline audit, six-item report with old E2E status and explicit live-provider NOT_RUN limits.

## Review focus

- Distinguish filesystem access denial from path mismatch, reparse point, IPC/schema and Electron renderer sandbox.
- Preserve original DACLs, unreadable files, session IDs/messages, dirty projects and protection decisions.
- Do not count a synthetic permission reproduction as a new live-provider success.
- Any directory choice must use existing configuration/path management and preserve old persisted worktree paths.


## Outcome and evidence

- Root cause proved on historical codex.txt: creator is CodexSandboxOffline, inherited OWNER RIGHTS follows that owner, concrete desktop SID missing. Host Node open EPERM/-4048, Win32 CreateFileW error5; creator reads exact TEST_CODEX_P0SECOND. No original content/ACL changes.
- Actual native RED before production change, actual source and side-by-side NSIS GREEN after. Only local-runtime.cjs production change: new empty managed worktree gets concrete host SID inheritable Modify (including Synchronize), preserving existing rules/owner/private profile.
- Added native_artifact_access regression plus unit fail-closed ACL-preparation test. Desktop 146/146 PASS, LocalRuntime19/19 PASS. Source and installed artifact tests plus installed workspace/lifecycle PASS.
- New test install uses separate NSIS GUID and no shortcuts. Existing installation, registration and shortcuts verified unchanged; new installed asar equals release asar.
- Independent reviewer P2 about ACL scope assertions resolved; final review has no material findings. Scope assertions enforce exact rights/principal/inheritance and old profile preservation.
- Baseline913 files: only runtime and runtime test modified;911 unchanged. Existing diagnostic11/profile/Harness/backend43 preserved. No WSL/Commit/Push/model calls.
- Ruling: do not migrate or change historical worktrees/files — preserve existing user data and immutable cwd. This means original file still denies desktop reads. Fix is prevention for new managed worktrees, not a retroactive repair.
- Model-driven E2E-12/E2E-16 reruns NOT_RUN, P0 remains PARTIAL. Minimum future model validation is one approved Codex call creating one deterministic file in a new managed worktree, reused for source/installed reads; no Claude call required.
