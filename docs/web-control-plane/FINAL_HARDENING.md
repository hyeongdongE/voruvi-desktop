# Web Control Plane final hardening

Phase 9 hardens the Office-first Web surface without changing Snapshot v1,
Organization v1, Office Projection v1, Company lifecycle, or Runtime Assignment.

## Security boundary

- The server binds only to loopback and validates the exact loopback `Host`.
- State-changing requests additionally require an exact same-origin `Origin`,
  the HttpOnly operator cookie, and a hash-verified in-memory CSRF token.
- One-time exchange grants and sessions expire and can be revoked by the local
  CLI. The auth database is created atomically with mode `0600` and stores only
  credential hashes.
- Command receipts are readable only by the exact operator session that issued
  them. A later session for the same HumanPrincipal cannot read them.
- CSP denies objects and base replacement and limits form submission to self.
  Permissions Policy disables camera, microphone, and geolocation.
- Static assets are a fixed local allowlist. There is no remote model URL,
  provider route, shell route, arbitrary filesystem route, or raw traceback.

## Accessibility and failure behavior

The DOM monitor remains the authoritative accessible view. Keyboard focus is
visible, state is expressed in text as well as color, status regions are live,
and reduced-motion disables nonessential motion. WebGL failure leaves the
monitor and structural Office projection usable. The renderer pauses outside
the Office view and while the document is hidden.

## Performance boundary

Three.js and visual assets remain lazy. Animation performs no network or model
call. Snapshot, Organization, and Office are fetched only after initial load or
SSE invalidation/reconnect. The renderer caps DPR and reuses the shared human,
geometry, material, and animation resources.

Real-GPU FPS and heap remain `NOT_MEASURED_USER_WAIVED_FOR_CONTINUATION` and
must not be represented as PASS. Structural browser-shaped tests and server
latency/payload measurements are supporting evidence, not a real-GPU baseline.

