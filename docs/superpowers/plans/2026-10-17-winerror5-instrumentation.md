# WinError5 failure diagnostics implementation plan

> Root uses superpowers:executing-plans and test-driven-development; independent HIGH-risk Reviewer at the end. No commit before user report.

Goal: observe failed Vault.atomic_write replacement without altering success, retry, permissions, exception or authority contracts.
Architecture: one stdlib-only knowledge diagnostic helper; failure-only Vault hook; bounded typed stderr relay into existing EngineClient/RuntimeHost diagnostics. Existing main persists these through its fixed diagnostic log, not Evidence.

Constraints: base04a5c43, current gui/windows-start; root cause NOT_PROVEN; no retry, ACL/attribute bypass, elevation, LIVE, source adoption, Gate/T4/Export promotion, or commit. Metadata is POST_FAILURE and handle occupancy UNKNOWN. No paths/user/SID/env/content/raw exception strings.

1. [x] RED portable failure/identity/privacy/partial-collection and native readonly/open-handle tests; write hook/helper; GREEN. Normal success has no diagnostic work. Token and DACL queries are optional, bounded best effort, post-failure only.
2. [x] RED strict stderr framing/field/type/privacy and runtime-correlation tests; bounded collector/whitelist; existing durable diagnostics path. Keep raw stderr discarded; reject unexpected keys/values.
3. [x] Include helper in explicit native bundle allowlist; run targeted/native and actual staged-engine relay. Fresh Python712/Node103/Desktop101 baseline plus new tests; independently review whole diff and fix verified findings. No new installer claim without a build.
4. [x] Verify no retries/permission changes; export complete working-tree Diff, report original cause NOT_PROVEN and protection states; local session checkpoint without commit.

Review focus: original exception identity; diagnostic collector/sink failure; frame truncation/flood; permission query versus actual filesystem decision; failure-after metadata race; no sensitive field or stderr forwarding.

Verified: expanded Python 712 PASS; focused WSL 38 PASS/8 platform skips; native Windows 34 PASS/2 POSIX skips (includes diagnostics9 PASS); Node103 PASS; Desktop107 PASS (101 pure + 6 actual Chromium MOCK IPC); Windows pure101 PASS. Actual staged native failure relay and separate normal startup PASS. Existing installer unchanged. Historical cause NOT_PROVEN; all product security blockers retained. No commit. Complete Diff and report in outputs/winerror5-instrumentation outside repository.
