# Web Human Operator Authentication

## Boundary

The Web Control Plane authenticates a stable, pre-provisioned
`HumanPrincipal`; it never treats `actor`, `decided_by`, a provider name, or a
client string as identity. Principal definitions live in the version-controlled
`web_control_plane/human_principals.json`. The CLI cannot create a principal.

Authentication state is deliberately separate from Company truth in
`_workspace/web_operator_auth.db`. It contains only credential hashes, bindings,
expiry/revocation state, and authentication/command audit receipts. It is not a
Company, Harness, Gate, Evidence, or Authority database.

## Local operator flow

Bootstrap once:

```bash
python -m web_control_plane auth --root . bootstrap
```

Issue a short-lived, one-time browser exchange for an exact principal, Company
Session, command scope, and target:

```bash
python -m web_control_plane auth --root . issue \
  --principal human_founder \
  --session cs_... \
  --scope harness.task.unblock \
  --task 173
```

For the configured Goal 35 work-intake surface, issue a Project-bound session
with the explicit create scope (the Goal itself is fixed by the running Web
service):

```bash
python -m web_control_plane auth --root . issue \
  --principal human_founder \
  --session cs_1ee926f7be5b444f88a0bc8ab9e35f35 \
  --scope harness.task.create \
  --project 9
```

The command prints the raw exchange code once. Do not redirect it into logs,
Evidence, checkpoints, URLs, or browser storage. Paste it into **System → Human
Operator Session**. The browser posts it in a JSON body over the loopback/SSH
tunnel origin, immediately clears the input, and receives an opaque HttpOnly,
`SameSite=Strict`, `/api`-scoped cookie. The CSRF token remains in JavaScript
memory only.

Revoke by the public session or exchange-grant identifier:

```bash
python -m web_control_plane auth --root . revoke --operator-session ops_...
python -m web_control_plane auth --root . revoke --exchange-grant og_...
```

The server must be started explicitly with `--enable-command-plane` to expose
allowlisted commands. Authentication alone does not enable mutation.

## Code-free TrustRoot candidate adoption

The optional `--trust-root-tailnet-login <exact-login>` setting enables only
`trust_root.adopt` without an exchange code. On candidate preview the browser
POSTs `/api/auth/tailnet-adoption`; the server requires its exact configured
HTTPS Host/Origin and the `Tailscale-User-Login` header from Tailscale Serve.
It maps that exact login to the pre-provisioned `human_founder`, creates a
30-minute **TrustRoot-only** operator session in the existing auth store, and
audits the login, session, scope, and accepted assurance tradeoff. The normal
candidate hash, independent Review, CSRF, idempotency, receipt, and separate
baseline advancement checks still apply. Other Company/Project commands keep
their exchange-code flow.

This is an explicit Founder-accepted weaker human-authentication boundary:
another local process on the Serve host can spoof the Host, Origin, and
Tailscale identity headers when calling the loopback backend directly. Do not
describe this mode as proof that a physical human approved. The service remains
loopback-only and this mode is disabled unless an exact login is configured.

## Security contract

- Exchange grants default to five minutes and browser sessions to 30 minutes;
  hard maxima are ten and 60 minutes.
- Random 256-bit-class secrets are stored only as SHA-256 hashes. Database mode
  must be `0600`.
- Exchange is single-use. Session and grant revocation are server-side.
- Host and Origin must be an exact loopback authority for the bound port.
- Every command requires the HttpOnly session cookie, an in-memory CSRF token,
  an exact command scope, Company Session binding, and exact Task/Project target
  binding.
- Every command requires a canonical expected revision and an idempotency key.
  Idempotency keys are stored only as hashes.
- A durable `PENDING` receipt is reserved before canonical mutation. A crash
  after mutation cannot be automatically replayed: the outcome is reported as
  indeterminate until an operator reads canonical truth and the receipt.
- Client payloads cannot supply `actor` or `decided_by`. Canonical actor labels
  are derived from the authenticated principal on the server.
- Errors never echo credentials, raw exceptions, paths, prompts, provider IDs,
  or commands.

## Sanctioned command adapter

Phase 7 initially allowlisted `harness.task.unblock`. Work intake additionally
allowlists `harness.task.create` and invokes the existing
`harness.tasks.create_task` plus `refresh_ready` services. Neither adapter
defines a new Task state or transition. `task start` is intentionally absent:
its official CLI
also owns crash sweep, exclusivity, attempt, budget, lease, and governor
ordering, so calling `tasks.start` alone from Web would bypass sanctioned
semantics.

The command plane never invokes a shell, provider, raw SQLite mutation, or a
browser-defined lifecycle transition. The existing SSE composite watermark
observes the resulting Harness change and converges through fresh canonical
projections.

Phase 8 adds the separately documented [authenticated Human Gate](HUMAN_GATE.md).
It records only existing `approved` or `rejected` Company decisions for a real
persisted pending Gate and never performs the lifecycle transition itself.

## Cookie transport

Loopback HTTP sessions omit `Secure` so local-only operation remains possible.
For an explicitly configured exact HTTPS trusted origin (currently the private
Tailscale Serve origin), the exchange response adds `Secure`. Both paths retain
`HttpOnly`, `SameSite=Strict`, exact Host/Origin checks, CSRF, loopback backend
binding, short expiry, and target scoping. Wildcard origins are rejected.
