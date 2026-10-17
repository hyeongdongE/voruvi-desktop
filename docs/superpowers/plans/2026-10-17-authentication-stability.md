# Authentication Stability Investigation Plan

> Execute inline using systematic-debugging and targeted TDD; independent security review before completion.

**Goal:** Identify the historical unexpected authentication rejection from evidence, or retain NOT_REPRODUCED without an invented fix.
**Architecture:** Existing OperatorAuthStore, HTTP boundary, immutable principal/session bindings and CSRF stay authoritative. Diagnostic events contain only allowlisted state booleans, TTL, request/fixture labels and clocks; no credential values.
**Tech Stack:** Python3.12 stdlib HTTP/SQLite, Node22, pinned Playwright1.55.
**Spec:** User Authentication401 Root Cause & Stability Milestone request; existing AGENTS.md and WSL_REGRESSION.md.

## Constraints
- Keep gui/windows-start and both existing commits; no server/OS configuration, external upload or LIVE.
- Preserve TAMPERED, Task373 BLOCKED, Gate DENY, Isolation NOT_PROVEN, governed Review BLOCKED, T4 NOT_RUN and Export/Push BLOCKED.
- Excluded Pilot/customer/principal data stays excluded. No auth bypass, cookie downgrade, expectation relaxation or automatic write retry.

## Execution
- [x] Inspect original traceback, request call chain, auth/store/HTTP/client boundaries and prior outputs.
- [x] Run bounded sanitized diagnostics over the actual runtime group and classify expected401 versus unexpected rejection.
- [x] Add separate HTTP stability cases for immediate/concurrent access, relogin, rotation, revocation, expiry, wrong scope/project/company and fixture isolation.
- [x] Preserve RED for the separately confirmed unread-body/keep-alive defect; apply the five-line close-response fix and verify GREEN.
- [x] Check real Chromium two-tab/reload/host/recovery behavior; distinguish a client UX defect from the old backend401.
- [x] Run fresh baseline/expanded/boundary, Node and Chromium regressions, independent review and final diff.
- [ ] Resolve the historical unexpected rejection and certify overall stability: NOT_REPRODUCED, intentionally still open.

## Evidence refinement
The first historical failure occurred in the expiry test BODY while preparing delivery, before the future-clock patch. It was an internal AuthenticationError, not a recorded HTTP401. The second was HTTP GET of the task Context in setUp, after login and source import. Previous reports described both too broadly as setup401; the original tracebacks take precedence.

## Verified scope and review
- Final source regressions399/712/15, Node103, Chromium+auxiliary22 and new HTTP/diagnostic10 pass without skips.
- Same-connection POST rejection401 and bodyless-success200 each reproduced a following501 before the final fix; both now allow a fresh authenticated GET200.
- Single-hash CSRF rotation/relogin across shared tabs causes expected stale-token401, while GET remains200. This is not the old failure's demonstrated cause.
- Independent security review accepts the final five-line transport change, including its command-connection cost. This is source review, not governed Review.
- Existing403/503 UI misclassification, automatic stale-tab synchronization, no logout endpoint and in-flight revocation semantics remain disclosed limitations.
- Final commit, redacted artifacts and local checkpoint are recorded in the output report; no server, OS configuration, credential migration, Push, LIVE or adoption is authorized.
