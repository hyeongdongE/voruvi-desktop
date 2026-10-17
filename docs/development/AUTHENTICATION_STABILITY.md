# Authentication stability: observed contract and remaining limits

## Historical status
The historical unexpected rejection is NOT_REPRODUCED, not fixed or explained.
One failure was GET /api/verification/projects/{project}/knowledge/tasks/{task}/context
in LocalContextDeliveryTests.setUp, after successful exchange and source import.
The other was an internal authenticate() failure inside delivery() in the expiry
test body BEFORE its future-clock patch. It was not a recorded HTTP response.
Neither old log contains row/expiry/hash diagnostics; do not attribute these
failures to Cookie, CSRF, WSL clock or network without new evidence.

## Confirmed separate transport defect and minimum fix
A stale/missing CSRF POST correctly returned401 before consuming its JSON body.
HTTP/1.1 keep-alive then parsed the remaining body as part of the next request,
producing400 or501 instead of authenticated GET200. Real Chromium reproduced
this; a same-HTTPConnection Python regression reproduced501. A body-bearing
POST /api/auth/csrf also returned200 without consuming its body and poisoned
the next request. These are framing/recovery defects, not evidence that the
historical401 has the same cause.

MonitorHandler._send now ends POST/PUT/PATCH/DELETE responses with Connection:
close and close_connection=True, for both success and error. The next independent
request reconnects. This avoids draining potentially unbounded rejected input.
GET/SSE keep-alive behavior, response status/body, credentials, CSRF rotation,
principal, scope, project, Context, Evidence and Gate rules are unchanged.
Tradeoff: every command response requires a fresh TCP connection. There is no
automatic replay of a rejected write or execution claim.
[RFC9112 section9.3](https://www.rfc-editor.org/rfc/rfc9112.html#section-9.3)
requires consuming a request body or closing before reusing the connection.
This bounded patch is not a general HTTP parser/security completeness claim.

## Sessions, cookies and actual concurrent-client behavior
- SQLite exchange uses BEGIN IMMEDIATE and commits session/hash and one-use
  consumption before returning. Protected scopes add existing canonical
  witnesses. Ordinary development fixtures never import real mappings.
- Exchange TTL defaults300s; session TTL1800s (maximum3600s). CSRF rotation
  neither extends the session nor implements a refresh-token mechanism.
- Cookie is host-only (no Domain), Path=/api, HttpOnly, SameSite=Strict and
  Max-Age bounded by expiry. Secure is retained on configured HTTPS origins;
  existing local HTTP mode is unchanged. localhost and127.0.0.1 do not share
  browser cookies. Tests that manually send a cookie across hosts cannot prove
  browser host sharing.
- Eight concurrent authenticated reads pass. A simultaneous one-use exchange
  has exactly one200 winner and one401 denial. Committed sessions survive a
  disposable server restart. Reload and explicitly saved browser storage restore
  work in real Chromium; no claim is made about every browser profile policy.
- CSRF is ONE hash per session. A second tab readback rotates it; the first
  tab's old CSRF correctly gets401 on POST while its GET remains200. Relogin
  replaces the shared cookie but another tab retains its old in-memory CSRF,
  causing the same401. This is deterministically reproduced, distinct from the
  old GET/internal rejection. Old-token denial is an existing security contract
  and is not relaxed. Automatic cross-tab recovery is not implemented.
- Existing explicit readback synchronizes session and CSRF; a human must review
  and submit again. Pending mutations are never replayed automatically.
- No browser/server logout endpoint exists. Clearing browser cookies removes
  that client's access but does not revoke a copied token. Existing server-side
  revoke_session denies subsequent requests. In-flight command cancellation or
  an atomic revocation/admission linearization contract is NOT_PROVEN.

## GUI design contract for the next change
These are state requirements, not a claim that all are implemented today.

| State/evidence | Required UX |
|---|---|
| No usable session; GET401 | Ask to authenticate; keep unfinished input. A generic401 alone cannot prove expiry versus revocation. |
| GET200 plus current CSRF | Enable only existing granted actions and exact Project/Company bindings. Client memory is never authority. |
| POST401 but authenticated GET200 | Treat as request-security state requiring explicit synchronization; retain draft; no automatic write retry or unconditional logout. |
|403 scope/Project/boundary denial| Explain unavailable action/access; do not call it a known expired session or expose internal principal details. |
| Network failure or5xx | Mark state unknown and require confirmation before writing; keep draft; do not claim server logout. |
| Changed session or Project | Re-read authorized context; never carry old approval/revision into a new submission. |

Observed gaps: OperatorAuthClient.readback currently clears client session on
both403 and503 with the same unauthenticated label, although the server Cookie
may remain valid. Network rejection preserves its old client memory but has no
explicit unknown-state UI. Draft input survives these controlled errors and
rejected CSRF writes. Reload persistence of unfinished input is not promised.
The next GUI task should implement differentiated state/recovery feedback,
explicit resynchronization and stale-tab feedback without broad redesign.

## Reproduce safe evidence
From the WSL checkout, activate .venv and use the pinned Node/Playwright runtime:

```bash
python -B -m unittest tests.test_auth_stability tests.test_auth_diagnostics -v
python -B -m development.auth_stability --suite http
python -B -m development.auth_stability --suite runtime
node --test --test-concurrency=1 tests/browser/auth_stability.test.cjs
python -B -m development.windows_regression --profile baseline
python -B -m development.windows_regression --profile expanded
python -B -m development.windows_regression --profile boundary
```

Diagnostics run fixed disposable suites once (http8 or runtime141), never accept
production roots/credentials or infinite repeat counts. Logs under ignored
_workspace/auth-stability record request IDs, method, endpoint without query,
status, stage, fixture alias, process/thread, wall/monotonic clocks and boolean
row/hash/revocation/expiry snapshots. No raw code, Cookie, credential, CSRF,
DB row, DB path, customer content or exception detail is emitted. A read-only
precheck snapshot can race with the actual decision and changes timing; it is
not production telemetry or proof that timing failures cannot exist.
Browser artifacts explicitly distinguish real backend requests from deliberately
intercepted403/503 network UX probes. Fixture assertions are not canonical Evidence.

## Preserved boundaries
SELF_INTEGRITY=TAMPERED; Task373 BLOCKED; Gate DENY; Credential Isolation
NOT_PROVEN; real AI LIVE0; governed independent Review BLOCKED; full T4 NOT_RUN;
GitHub Export/Push BLOCKED. Pilot3 and principal-adoption8 exclusions persist.
Local source review does not authorize protected adoption or baseline updates.
