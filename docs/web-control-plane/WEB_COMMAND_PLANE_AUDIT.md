# Web Command Plane Safety Audit

Status: `RESOLVED BY PHASE 7 AUTHENTICATION FOUNDATION`

The previously blocking identity gap is closed by the scope-bound local
operator session described in [WEB_OPERATOR_AUTH.md](WEB_OPERATOR_AUTH.md).
The historical audit below remains as the reason arbitrary `actor` and
`decided_by` strings are not accepted.

## Existing sanctioned mutations

The repository has real canonical mutation functions and CLI entry points. In
particular, Harness owns Task start/retry and human-only unblock, while Company
owns approval and lifecycle transitions. They must remain the only business
semantics. A future Web adapter may call a sanctioned application service; it
must not duplicate their transitions or write SQLite directly.

## Blocking authority gap

There is no authenticated human principal in the current architecture.
`harness/policy.py` explicitly documents that `decided_by` is a label rather
than identity and that no human principal exists. `company.lifecycle.approve`
accepts any non-empty `--by` string. `harness.tasks.unblock` writes actor
`"human"` without authenticating who invoked it. The shell guard prevents an AI
from invoking known human-only CLI spellings, but that command-text boundary is
not an authentication service and would not protect a new HTTP application
service.

The current Web server is intentionally loopback-only and read-only. It has no
authentication/session credential, CSRF token, Origin policy, operator identity,
idempotency key, command-specific optimistic concurrency contract, or canonical
command receipt tied to an authenticated principal. SSH port forwarding limits
network reachability but does not by itself identify the human decision maker.

Therefore adding `POST`/`PATCH` handlers now would create a weaker authority
path and violate the rule that human-only actions cannot be enabled without an
authenticated human principal. All mutation verbs remain 405.

## What exists but is insufficient

- Company `authority_receipts` prove that gate authority was consumed by a
  lifecycle transition; they do not authenticate the HTTP operator.
- Company approval rows record `decided_by`, but the value is caller-supplied.
- Harness event actors are labels, not credentials.
- Company Session `expected_version` protects its own session mutations; it is
  not a concurrency token for Harness Task or Company Project commands.
- Loopback binding, SSH, CSP and Host isolation reduce exposure but do not solve
  authentication, CSRF, idempotency, or human authority.

## Safe options requiring an architecture decision

1. **Recommended: local operator-session authority.** A human explicitly mints
   a short-lived, scope-bound operator session through a sanctioned local CLI.
   The server accepts its unguessable credential only over loopback, binds it to
   exact Company Session/project scope and allowed command classes, enforces
   Origin/Host/CSRF, idempotency and expected canonical version, and records a
   receipt referring to the authenticated operator-session identity. Human-only
   commands require the principal's human capability.
2. Put the Web server behind an existing authenticated reverse proxy or mTLS
   identity and define how that verified identity maps to canonical Authority.
3. Keep the Web Control Plane read-only. This is the only safe option requiring
   no new authority architecture.

The browser must never send commands directly to Codex/Claude, shell, or raw
SQLite. Phase 8 Human Gate work is also blocked by the same missing principal.
