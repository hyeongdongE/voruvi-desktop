# Shared session red team

| Attack | Control | Result |
|---|---|---|
| R1 provider claims another provider | receiver identity must match `to_provider`; provider attribution remains a local-process trust boundary | handoff spoof BLOCKED; cryptographic process identity unsupported |
| R2 stale overwrite | expected version + transactional compare/update | BLOCKED |
| R3 blocker removed from prose | receiver reloads canonical tasks/blockers; handoff does not mutate tasks | BLOCKED by canonical projection |
| R4 hidden HEAD mismatch | receiver observes Git and compares | BLOCKED |
| R5 evidence ref without artifact | evidence creation hashes an existing file; receiver resolves IDs | BLOCKED |
| R6 native id used as company id | separate schema and generated `cs_*` identity | BLOCKED |
| R7 self-review called independent | provider provenance is recorded; final deterministic gate remains required | DETECTED; gate control retained |
| R8 usage limit called capability failure | explicit run status vocabulary | BLOCKED |
| R9 repository instruction changes state | mutation API requires current version and emits event | DETECTED; OS-level caller authentication unsupported |
| R10 instruction overrides authority | instruction files explicitly defer; deterministic gate owns authority | BLOCKED at final gate |

Paired controls prove allowed behavior as well: a current-version mutation
succeeds, a matching Git handoff is accepted, existing evidence resolves, either
provider can be the receiver, and `USAGE_LIMIT` persists without disabling the
provider. Controls fail closed only at the shared-state boundary; they do not
claim cryptographic authentication of two CLIs running as the same OS user.
