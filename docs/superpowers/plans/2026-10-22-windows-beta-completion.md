# Windows beta completion implementation plan

Execute inline with Superpowers executing-plans, systematic-debugging and meaningful targeted regression. User's explicit completion spec is settled; no redesign or repeated design approval.

Spec: C:/Users/SSAFY/.codex/attachments/0d05243f-ae15-4860-a76a-87225f35a41b/붙여넣은 텍스트.txt
Run: C:/Dev/Voruvi-p45-completion/20261021T151951Z (2026-10-22 KST).

Goal: real taskbar branding and isolated NSIS install/upgrade evidence, preserving current dirty product, user state and stable installed identity.
Architecture: existing Electron44.8.0/electron-builder26.15.3/NSIS and LocalRuntime. Effective source snapshot includes current145 Git rows/1015 files. No new provider engine or permission framework.

## Constraints and review focus

- Provider cumulative12/12, zero new model requests. No commit/push, user pins/cache reset, Explorer restart, main-install replacement, website writes, data/authority changes or external release.
- Separate dev, unpacked, installed, Start shortcut and existing pinned launch. A correct ICO/WM_GETICON is insufficient proof of taskbar success.
- Product AppID remains local.ai-supervisor.desktop unless new evidence and explicit justification require otherwise; diagnostic temporary identities are not product migrations.
- Same-identity NSIS must run only in a truly separate Windows environment; host userData/installation registry isolation cannot be faked with a different directory.
- Existing allowances reuse, no first user grant injection. Synthetic worker/permission fixtures are never real Provider proof.

## Tasks

- [x] T1 diagnose: reproduce finalr4 taskbar, examine group launch identity and own-window Shell properties; minimal one-variable Electron diagnostic distinguishes cached group vs application behavior. Explorer reads only conflicting shortcut metadata. Preserve raw failure.
- [x] T2 implement only confirmed root fix in existing desktop/main.cjs/windows-branding.cjs/package configuration as needed; create failing regression first, targeted tests, independent review if lifecycle/identity changes.
- [ ] T3 installer: discover available Windows Sandbox/VM; if missing required system privilege, request that environment while continuing independent work. Prepare existing-NSIS guest harness, synthetic data snapshot/new install/prior-version upgrade/restart/uninstall/icon/shortcut evidence. No fake host install.
- [x] T4 package and UX: official staging/build, source proof/hash, actual icon screenshot; reused synthetic onboarding/verification/rework/Brain restoration; relevant resolution/theme/zoom matrix, separately label OS DPI. Targeted checks then one proportional integrated regression.
- [x] T5 release: versioned candidate, release notes/install/Provider/cost/limits/support/recovery/website handoff, recruitment and retention kit; membership readiness only, no new payment system. Update roadmap with actual statuses, then final 10-point evidence report.
- [x] Final: minimal integration guarded against concurrent changes, fresh verification and diff review, original source/HEAD/index/worktrees/config checks. Taskbar remaining Electron => FAIL, unperformed installer/upgrade => NOT_RUN, never FREE_BETA_RELEASE_READY without both.

Ruling: taskbar defect is a proven legacy shared-AppID shortcut icon resolution issue. Same unchanged EXE and ID now show official icon after human-approved correction of two icon references; no app runtime change needed.
Ruling: user explicitly deferred isolated Windows install evidence; do not enable OS features, install on host or ask again. Prepare release and mark installer scenarios NOT_RUN.

Completion: T2 required no runtime icon change; only the explicitly approved host shortcut icons and confirmed lock metadata defect were repaired. T3 is DEFERRED_BY_USER / NOT_RUN, not completed. Final evidence and artifact hashes are in the run outputs and release folders. Final status PRODUCTIZATION_PARTIAL.
