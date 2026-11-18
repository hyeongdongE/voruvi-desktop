# Herdr adoption boundaries

## Desktop implementation

Voruvi remains the existing Electron application with its current Provider adapters, execution budgets, approvals, independent verification, Evidence and SQLite. No arbitrary mod code, new Agent framework or terminal grid was introduced.

- Attention: current project and latest conversation only; current execution/reviewer approvals are exact-run-bound. Historical failures disappear after successful continuation. Still-live older processes remain visible for cleanup.
- Execution and verification stay separate; folded process summaries preview only assigned team members.
- Background: optional tray-backed window lifetime. Default false. Closing waits for saved preference hydration; explicit reopen cancels pending close. Repeated quit/close cannot bypass asynchronous worker/engine shutdown. Failure keeps the recovery window visible. Electron main must remain running: OS shutdown, main-process failure and sleep are not uninterrupted execution. No automatic Provider redispatch on restart.
- Reuse: existing validated request/method preparation, stamps, current-project context, changed-file rejection and fresh execution scope remain authoritative. Short descriptions and explicit inspection-method choices improve discoverability; no stored permission or historical success is copied.
- Appearance: supported compact spacing only, persisted as a boolean. Font size stays unchanged. Reset affects layout only, preserving background/notification choices. Arbitrary JSON, scripts or runtime mods remain unsupported.
- App features are free; legacy membership records remain inert for compatibility. Checkout, credit promotion and development Plus activation are retired. External Provider authentication and usage costs remain separate; free app access does not grant Provider calls.

## Mobile and remote: PREPARATION_ONLY

Existing web_control_plane serves Company/Harness canonical stores with its own Human Authority, exact Host/Origin, operator session, CSRF, idempotency and durable audit. These sources and Company Session IDs are not desktop sessions. Reusing its network endpoint or credentials as desktop execution authority would be incorrect.

`desktop/companion-projection.cjs` prepares explicitly selected, bounded, read-only desktop metadata. No selection means no data. Raw prompts (including request-derived goals and titles), file paths, logs, credentials, permission details, Provider metadata and legacy membership are omitted. Items use generic non-content labels; separately scoped project names remain visible. Current task/reviewer execution bindings are checked; archived attempts do not become current work. Recorded verification is distinct from `currentVerification: NOT_CHECKED`; a remote projection cannot itself revalidate local files. There are no remote actions, listeners, pairing tokens or remote approval endpoints. The trusted desktop IPC local.companion.preview exposes only this projection for a local settings preview, using explicit project IDs. It reads LocalRuntime.view() without calling snapshot refresh or dispatch; it does not export the underlying state.

Before mobile activation: choose actual phone/remote target and supported private transport; bind an expiring read-only device scope to selected desktop projects; inspect the exact outgoing metadata; implement and verify revocation and reconnect. Existing Tailscale documentation is historical configuration evidence, not proof that its host is currently available or authorized for desktop data. Do not expose 0.0.0.0, reuse operator credentials or auto-open SSH. No real phone/remote connection has been performed.

Before any later mobile mutation: require explicit new scope, current request/run/version binding, approval expiry/replay protection, durable audit, and the same desktop permission and budget gates. Read-only device access must never authorize execution. Real phone layout, network interruption and remote permission tests remain NOT_RUN until the target and connection are available.

## Evidence

Per-slice logs and native captures: C:/Dev/.artifacts/voruvi-herdr-ux-20261116. New source-backend native tests stage allowlisted current source beside a copied pinned Python runtime in unique artifact folders, without replacing source resources, the primary installation or the user's profile. Synthetic worker/record tests are not real AI/model evaluations. See the sequential plan and final test manifests for counts; repeated runs are not cumulative test counts.
