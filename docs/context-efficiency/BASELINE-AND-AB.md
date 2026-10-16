# Baseline and paired A/B

The reproducible baseline is the migration bootstrap and live Codex → Claude →
Codex handoff. Raw measurements are in
`_workspace/context/context-efficiency-baseline-2026-09-18.json`; the paired
result is `_workspace/context/context-efficiency-ab-2026-09-18.json`.

| Metric | Before | After | Reduction |
|---|---:|---:|---:|
| Provider bootstrap/projection bytes | 86,917 | 4,861 | 82,056 (94.41%) |
| Duplicate provider file-content bytes | 7,727 | 0 | 7,727 (100%) |
| Successful tool output entering context | 2,654 | 664 | 1,990 (74.98%) |

The final projection includes both active Founder-authority requirements, their
authority records, current Evidence provenance and the Codex permission boundary.
The raw tool log remains 2,654 bytes with its SHA-256; only provider context is
reduced. Cache validation still hashes the local 7,727-byte file, so this is not
misreported as reduced filesystem I/O. The paired workload retained Goal and
Evidence requirements, stale-state detection and failure visibility, and its 42
focused tests passed. Provider token savings are not inferred from byte counts.

The pre-optimization live Claude run provides measured token/cost data, but the
post-optimization Claude measurement remains
`CLAUDE_CONTEXT_EFFICIENCY_VALIDATION_PENDING` until the final account-backed
validation. Subagent and MCP calls were both zero during implementation; the ROI
controls are tested, but no invented reduction percentage is reported.
