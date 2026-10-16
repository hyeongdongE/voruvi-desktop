# Private Tailscale access

The production Web Control Plane remains bound only to
`127.0.0.1:8765`. Tailscale Serve provides the private HTTPS ingress:

```text
authorized tailnet device
  -> https://aiworker.tailf39937.ts.net/
  -> Tailscale Serve
  -> http://127.0.0.1:8765
  -> AI Company Web Control Plane
```

The active route is **Serve (tailnet only)**. Funnel is not configured. Do not
enable Funnel, bind the backend to `0.0.0.0`, expose port 8765 through a router
or firewall, or add a wildcard Tailscale Host/Origin.

## Runtime and persistence

The repository-owned unit template is
[`deploy/systemd/ai-company-web.service`](../../deploy/systemd/ai-company-web.service).
The installed user unit is enabled, the `aicompany` user has systemd lingering
enabled, and the service uses `Restart=on-failure` with a bounded restart rate.
This makes the backend eligible to start after boot without an interactive
login. `tailscaled` is an enabled system service, while `tailscale serve --bg`
stores the Serve route in the daemon rather than in the invoking terminal.

Operational checks:

```bash
systemctl --user status ai-company-web.service
ss -ltnp '( sport = :8765 )'
tailscale serve status
tailscale funnel status
curl https://aiworker.tailf39937.ts.net/api/health
```

The expected Serve status includes `(tailnet only)` and proxies `/` to
`http://127.0.0.1:8765`. The listener check must show only `127.0.0.1:8765`.

To remove the private ingress without changing the backend:

```bash
tailscale serve --https=443 off
```

## Authentication boundary

Serve is transport ingress, not Human Authority. Reads remain subject to the
server's exact Host allowlist. Operator exchange and commands additionally
require the exact HTTPS Origin, the existing one-time exchange, HttpOnly +
SameSite=Strict + Secure operator cookie, CSRF token, command scope, target and
Company Session binding, optimistic concurrency, idempotency, and durable audit
receipt. The external origin is exactly:

```text
https://aiworker.tailf39937.ts.net
```

No `*.ts.net` wildcard is accepted. Tailscale identity headers are not promoted
to `HumanPrincipal`; the pre-provisioned principal and operator-session system
remain authoritative for mutations.

## Device access

An authorized iPhone or laptop signs into the same tailnet and opens
`https://aiworker.tailf39937.ts.net/`. No SSH tunnel, raw IP, public port, or
runtime CDN is required. The locally visible peer inventory currently contains
only devices owned by the same Tailscale user identity. Tailnet policy remains
an external administrative control; broad ACL changes are not made from this
repository.

Actual Safari layout and touch behavior require observation on the physical
iPhone. Server-side contracts and responsive/browser-shaped tests do not
substitute for that real-device check.
