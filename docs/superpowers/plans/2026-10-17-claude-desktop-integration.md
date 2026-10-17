# Claude Desktop Integration Implementation Plan
> Execute using subagent-driven-development: UI task scoped to renderer; root implements engine/IPC/packaging; independent security review.

**Goal:** Faithful Claude Design desktop with real existing contracts and native installer, not a mock website.
**Architecture:** One Electron shell, existing Knowledge backend via private Python RPC, existing Company API only in scoped development fixture transport. Linux authority is never replaced.
**Tech Stack:** Existing vanilla frontend, stdlib Python, pinned Electron, packaged OFL fonts.
**Spec:** ../specs/2026-10-17-claude-desktop-integration.md

## Constraints/review focus
Preserve all user protection states; original commits, excluded data, no uploads/LIVE/purchases/adoption. Review IPC sender/schema/path boundaries, file hash/identity, secret handling, offline engine lifecycle, truthful state/fixture labels, idempotent writes/draft recovery and design/action coverage. Existing feature branch is isolated and clean at fb0f4ec; no main/master changes or duplicated shell.

### Task1: M0 audit and contracts
- [x] Hash/validate/extract private design; read handoff; locate backend/shell and native portability.
- [ ] Extract all18 board actions/tokens/hierarchy; record screen→actual API/IPC/DTO/auth/state/error/test map.

### Task2: Native backend and transport (root)
- [ ] RED: native Gateway ingest/hash/promotion/secret/scope, RPC schema/privacy, pure WorkRequest import.
- [ ] Minimal lazy package exports if needed; desktop_engine composes existing Gateway/parser, no authority rewrite.
- [ ] Electron main/preload typed IPC, native dialogs/draft persistence/lifecycle; authenticated Company client with exact allowlist and Fixture-only writes.
- [ ] GREEN: native and WSL unit/integration/privacy/security cases.

### Task3: Claude UI integration (renderer worker)
- [ ] Read original dc.html structures/styles and images, then TDD reusable state/model helpers.
- [ ] Implement shell/shared states and all product screens against specified invoke API; unsupported controls disabled+reason. No fake domain data or DC runtime.
- [ ] Test component/actions/auth errors/draft preservation; original-vs-real screenshots at1440 and responsive/DPI checks.

### Task4: Native packaging and real flow (root)
- [ ] Pin dependencies/fonts and bundle Python/backend; build per-user Windows installer without requiring end-user tooling.
- [ ] Real native Electron/Gateway provenance flow, restart/persistence, file selection/export, shutdown under restricted PATH.
- [ ] Real existing Company isolated Fixture flow to Task Evidence and GUI Gate DENY; distinguish mock UI tests.

### Task5: Final verification and review
- [ ] Independent security/spec review and fix confirmed defects.
- [ ] Fresh selected Python/Node/Chromium and native installer tests; visual/action coverage and honest blockers.
- [ ] Inspect diff, preserve root history, local commits, redacted output report/checkpoint. Keep fullT4/Export/Push and canonical guarantees unchanged.
