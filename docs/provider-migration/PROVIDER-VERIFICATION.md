# Provider boundary verification

| Boundary | Codex | Claude Code |
|---|---|---|
| CLI availability | VERIFIED locally | AVAILABLE locally |
| repository binding | VERIFIED by adapter tests | Existing regression coverage |
| structured output parser | VERIFIED by read-only live run | Existing parser tests |
| timeout classification | VERIFIED by unit tests | VERIFIED by unit tests |
| usage-limit classification | VERIFIED by unit tests | VERIFIED by unit tests |
| native session reference | VERIFIED by live thread reference | VERIFIED by account-backed live run |
| permission mapping | VERIFIED for the supported mapping below; unsupported WebFetch fails closed | allowed + denied tool mapping regression-covered |
| logical resume/handoff | VERIFIED without native transcript | VERIFIED by live Codex → Claude → Codex round trip |
| full repository regression | VERIFIED: 3514 tests PASS, 22 skipped | Same provider-independent canonical suite and live compatibility handoff verified |

The Codex live probe on 2026-09-16 initially exposed two adapter defects: the
installed CLI rejects `--sandbox` with `--approve-for-me`, and its strict output
schema requires every property to be listed in `required`. Both were corrected;
the repeated read-only probe returned `COMPLETED`, a native thread reference and
schema-valid structured output without repository changes.

## Codex permission mapping

Provider permissions are containment inputs, never canonical authority.  The
Supervisor still computes the task grant, blocks `human_only`, checks
`write_scope`/`write_deny`, validates evidence, and leaves completion to the
deterministic gate.

| Canonical semantic | Codex enforcement | Verification |
|---|---|---|
| filesystem read / Glob / Grep | `read-only` or `workspace-write` sandbox; Codex may implement reads through shell commands | unit + live read-only adapter probe |
| filesystem write / Edit / Write | `workspace-write`; no additional writable roots | unit + local sandbox write probe |
| shell / command execution | remains inside the selected filesystem sandbox; `Bash` never widens filesystem or network | unit mapping test |
| Git read | allowed inside either sandbox | policy test |
| Git write | denied: `.git` and resolved gitdir remain protected read-only | local sandbox `.git` write probe |
| command network | forced off | local sandbox curl/DNS denial probe |
| WebSearch | Codex live search only when canonical `WebSearch` is granted; command network stays off | unit mapping test |
| WebFetch | no safe equivalent mapping; returns `UNSUPPORTED` | fail-closed unit test |
| working directory | both `-C` and child `cwd` bind to the repository | argv unit test |
| approval | `approval_policy="never"`; provider auto-review is not used | argv unit + live adapter probe |
| destructive operation | `repo.destructive` remains `HUMAN_REQUIRED`; direct adapter invocation also refuses it | unit test |
| secrets in shell environment | Codex default secret-name exclusions explicitly enabled; parent filtering still records withheld names | argv unit test |

The adapter also disables login shells and user config for the non-interactive
worker.  Codex's protected paths, network defaults, and non-interactive approval
semantics follow the official [Agent approvals & security](https://learn.chatgpt.com/docs/agent-approvals-security)
and [configuration reference](https://learn.chatgpt.com/docs/config-file/config-reference).

Observed permission evidence (2026-09-16): focused provider tests `12 PASS`;
read-only temporary-file write denied; workspace file write allowed; `.git`
write denied; command-network curl failed at DNS; hardened read-only live adapter
run returned schema-valid `COMPLETED` with a provider-native thread reference.

Provider verification never grants a task PASS. An implementation provider cannot
label its own review independent; independence must name a different provider/run
and still supply gate evidence.

Account-backed Claude validation completed on 2026-09-18. Claude accepted Codex
handoff `ho_9caa9d0108514acdad4b3cb2afffe55f`, independently checked the current
HEAD, dirty set, state version and regression evidence, created checkpoint
`cp_c5798d4cd60045faafddfff4a6dcbb58`, and returned handoff
`ho_055874effd794ff4a32a3302eb65f0db`. Codex accepted it at state version 24.
The native Claude session reference remained distinct from the Company Session,
and neither receiver required the other provider's transcript.

Final regression evidence: affected suites 725 PASS; stable-v1 64 PASS; full
discovery 3514 PASS with 22 skips; Shared Session boundary suite 16 PASS. The
earlier 25-minute runs remain recorded as `INTERRUPTED`, and the nested bwrap
NETLINK_ROUTE failures remain classified as environment failures rather than
being rewritten as product failures.
