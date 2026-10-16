# Migration result

The provider-independent Shared Company Session migration passed its final gate
on 2026-09-18 at baseline HEAD
`2e4c79bcac1f6a77f34389e5941f27105c1316f9`, branch
`migration/shared-company-session`. Codex is now the default Supervisor runtime;
Claude Code remains a supported independent runtime and rollback path.

The canonical state remains `_workspace/harness.db`. Provider-native session IDs
are references only. Deterministic Evidence, Gate, Authority, Trust, permission,
promotion and recovery semantics remain final; neither provider may complete a
task from its own success claim.

## Final gate evidence

- Affected regression: 725 PASS, artifact
  `_workspace/context/migration-affected-suites-unsandboxed-2026-09-17-attempt2.log`,
  evidence `ev_b5bba930a9bb486b8a6346c714d05635`.
- stable-v1 E2E: 64 PASS, artifact
  `_workspace/context/migration-stable-v1-e2e-unsandboxed-2026-09-18-attempt2.log`,
  evidence `ev_9bf1ba94946f40178f9c7cc96ba965cf`.
- Full discovery: 3514 PASS, 22 skipped, artifact
  `_workspace/context/migration-full-unittest-unsandboxed-2026-09-18.log`,
  evidence `ev_749c27a14d3b4aa48c192fb369e304ff`.
- Shared Session conflicts and authority boundaries: 16 PASS, artifact
  `_workspace/context/migration-shared-session-boundaries-2026-09-18.log`,
  evidence `ev_7e1eeb49480b438797b81e431b3235e6`.
- Actual Codex → Claude → Codex handoff: PASS, summarized without native
  transcripts in `_workspace/context/migration-live-roundtrip-summary-2026-09-18.json`,
  evidence `ev_74ccb48a48614f338b4ab89bffb744f1`.

The round trip proved distinct native and Company Session identities, shared
Goal/Decision/Evidence state, dirty-tree preservation, provider continuity and
resume without native transcripts. Actual stale handoff and stale state writes
were rejected. The boundary suite additionally proves Git HEAD mismatch
detection, evidence-less completion rejection and provider Authority isolation.

## Known limitations and preserved history

- Command network remains disabled for Codex; `WebFetch` has no safe mapping and
  fails closed. Web search is separately granted by canonical permission.
- The repository retains a large pre-existing dirty tree. Migration work never
  reset, staged or overwrote it.
- Earlier 25-minute checks remain `INTERRUPTED`, not FAIL or NEVER. A nested
  sandbox run's NETLINK_ROUTE failures are retained as environment failures;
  identical outer-environment tests passed.
- One stable-v1 setup failure and one file-mode test error were classified
  FLAKY only after isolated, related and final regression reruns passed.

## Rollback

Run `supervisor --provider claude ...`. The Claude adapter, hooks and
instructions were not removed. The Shared Company Session schema is additive and
remains canonical under either provider. A code rollback can restore the default
argument to Claude without downgrading or rewriting session state.

Harness task #173 remains BLOCKED and Goal #35 remains unfinished. Neither was
unblocked or advanced during this migration.
