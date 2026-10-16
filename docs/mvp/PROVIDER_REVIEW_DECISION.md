# Provider / maintenance Review decision

> Superseded for customer product direction: the latest Founder decision makes
> customer-owned subscriptions first-class and metered API optional. This earlier
> API-first request is not an onboarding requirement. Use
> [CUSTOMER_OWNED_PROVIDERS.md](CUSTOMER_OWNED_PROVIDERS.md). Company maintenance
> Review still needs its own sanctioned execution/funding contract; this note
> cannot authorize borrowing customer usage or bypassing adoption.

2026-10-15. Status: **EXTERNAL_DEPENDENCY_BLOCKED**. This is a decision brief,
not a cost authorization, Review result, candidate or baseline approval.

## What the official interfaces can actually enforce

| Boundary | Official control | What is not established by that control |
|---|---|---|
| OpenAI output | Responses `max_output_tokens` caps generated visible and reasoning tokens | Not a cap on input, tool fees, separate requests or dollars |
| OpenAI input | Count input tokens before a request; use an immutable complete payload and the model context limit as a conservative resource envelope | Token counting is not a billing authorization or an atomic count-and-generate transaction; no caller-set per-request USD cap was established |
| Tools | A candidate Review transport can supply no tools and `tool_choice=none`; `max_tool_calls` bounds built-in calls only | A CLI run may still make multiple model requests; custom application loops must also be disabled |
| SDK retries | Official OpenAI and Anthropic Python SDKs default to two retries; `max_retries=0` disables them | Outer application/worker retries, HTTP proxy retries and lost-response ambiguity must be handled separately |
| Timeout / cancel | SDK deadlines bound local waiting; Responses cancellation is documented for background responses | A timeout, closed stream or cancelled response is not proof of zero charge; retain UNKNOWN until actual usage is reconciled |
| Claude output / input | Messages `max_tokens` is enforced; count_tokens is documented as an estimate | Advisory `task_budget` and estimated input count cannot alone establish total charge |
| Monthly controls | OpenAI hard spend limits and Claude organization/workspace spend caps | OpenAI documents enforcement delay. Neither establishes exact per-Task current in-flight allocation for this installation |

Primary sources: [Responses parameters](https://developers.openai.com/api/reference/python/resources/responses/methods/create), [OpenAI token counting](https://developers.openai.com/api/docs/guides/token-counting), [OpenAI SDK retries/timeouts](https://developers.openai.com/api/reference/python), [background cancellation](https://developers.openai.com/api/docs/guides/background), [OpenAI spend limits](https://developers.openai.com/api/docs/guides/spend-limits), [Anthropic SDK](https://platform.claude.com/docs/en/cli-sdks-libraries/sdks/python), [Claude token counting](https://platform.claude.com/docs/en/build-with-claude/token-counting), [task budgets](https://platform.claude.com/docs/en/build-with-claude/task-budgets), [Claude spend caps](https://platform.claude.com/docs/en/api/rate-limits).

## Why the current adapters are blocked

`supervisor/providers.py` selects only Codex CLI, Claude Code CLI or the existing
isolated CLI wrapper. `max_cost=25.0`, subprocess deadlines and up to five report
continuations are not Provider-enforced billing bounds. Claude Code explicitly
documents that `--max-budget-usd` uses an estimate and can overshoot; resuming a
conversation does not count prior restored spend toward that cap. Adding this
flag would not solve the approved guarantee. [CLI reference](https://code.claude.com/docs/en/cli-reference).

`ObservedRuntime` asks the existing cost contract before recording a new runtime
assignment or invoking the Provider. The official CLI adapters have neither a
trustworthy guaranteed quote nor normalized settlement proof. Test-only consent
does not authorize Review. Company maintenance Task 373 has no customer budget
contract; the existing no-unbudgeted-maintenance guard intentionally denies it.

Neither `openai` nor `anthropic` Python SDK is installed in this interpreter.
No SDK installation, credential lookup/login or live Provider request was made.
Account access and secret readiness are **UNVERIFIED**, not assumed missing or
ready. Codex subscription access must not be treated as an API billing grant.
[Codex pricing](https://developers.openai.com/codex/pricing).

## Supported choices and compliance

| Candidate | Meets current guarantee now? | Required setup / decision | Cost and authorization boundary | If not selected |
|---|---|---|---|---|
| Existing Codex / Claude Code CLI | **NO** | No documented flag combination establishes the missing total bound | Do not call or retry maintenance Review using an estimate | Paid Review remains BLOCKED |
| Official OpenAI Responses SDK, one sealed text-only request per producer/reviewer, no tools | **CONDITIONAL, not implemented or authorized** | Select API account/Project and existing policy model; prove finite input/output and full price envelope; explicit maintenance budget/usage consent and existing runtime provenance integration | API usage may be billed separately from a subscription. No paid call before bound proof and normal approval | Keep CLI/cost/adoption blocked; deterministic work remains available in TEST |
| Official Anthropic Messages SDK, single text-only request, no tools | **CONDITIONAL, not implemented or authorized** | Same envelope/consent requirements; conservative actual input ceiling instead of estimated token count; explicit model/provider choice | Actual token charges; do not silently change current model routing | Blocked |
| Claude Enterprise included-usage-only member setting | **NOT_PROVEN for this installation** | Eligible Enterprise organization, enabled usage credits, member effective-limit proof and exact runtime identity/no API fallback; scoped admin read access only if separately authorized | Official effective amount `0` means included usage only, not free total service. Do not purchase a plan, change limits or assume a consumer plan qualifies | Blocked; not a reason to set runtime quote to zero |
| Accept estimated cap / tolerate overruns | **NO under current policy** | Would require a separate policy change, which is not recommended or implemented here | Changes the guarantee; not an implementation fix | Existing guarantee and block remain |

The Enterprise alternative is specifically scoped in the [Spend Limits API](https://platform.claude.com/docs/en/manage-claude/spend-limits-api): Enterprise plan and usage credits are prerequisites; a member's effective row is authoritative, not a configured row's null amount. No account eligibility was checked.

## Conditional single-request envelope, not an issued guarantee

For the API alternative, the finite resource calculation would be:

`B = N × (I_max × R_input_max + O_max × R_output_max + bounded_other_fees)`

This is a proof obligation, **not an estimate saved as guaranteed cost**. Inputs
must include the complete immutable source/requirements/review target, no hidden
conversation, remote file, auto-compaction or continuation. Model context limit
is a conservative ceiling, not permission to truncate required review inputs.
`O_max` includes reasoning and non-visible generated tokens. No tools, images,
hosted containers or automatic agent loop are permitted in the proposed first
transport. `N` covers producer and reviewer plus explicitly reserved new attempts;
SDK retries are zero, and a missing response never triggers blind re-execution.
Existing atomic Project reservations must also cover concurrent Tasks and keep
UNKNOWN exposure reserved. An exact usage/request identity is needed to settle.

The current policy model `gpt-6-sol` and medium default need not be replaced.
Its [official model page](https://developers.openai.com/api/docs/models/gpt-6-sol)
documents a 1,050,000 context window, 128,000 maximum output, cache-write rates,
long-context increases, Fast-mode multiplier and regional premium. Therefore
ordinary uncached input price is not automatically the worst-case input rate.
Every applicable billing category/tier/region and price validity must be fixed or
conservatively bounded for the chosen account. A mutable default service tier or
an unverified price snapshot cannot establish a currency guarantee. This
installation has **not** issued `guaranteed_max_cost_micros` for this alternative.

## Adoption is a second, independent prerequisite

Existing governed read-only reporter + independent reviewer is the sanctioned
maintenance path. It may inspect unadopted source, but cannot bypass its own cost
guard. An API transport is not yet wired into that path or Registry/runtime proof.
No fake producer/Review may be attached to deterministic test output.

The current protected delta also exceeds schema-22 admission scope by exactly:

- `harness/cli.py`: disallow customer verification on the host-shell path.
- `harness/fingerprint.py`: exact customer source identity and sanitized Git.
- `harness/gate.py`: eligible evidence and current cost settlement.
- `harness/tasks.py`: approved versioned verification requires canonical claim.
- `harness/validate.py`: full completion checks and fail-closed unknown target.
- `web_control_plane/__main__.py`: explicit customer workspace mode.
- `web_control_plane/server.py`: authenticated scoped API and mutation routing.

These are requested MVP changes, but existing adoption code admits only the exact
previously specified scope. A scoped amendment proposal is needed; do not widen
the predicate automatically. New MVP decision dependencies are already declared
but unadopted. Old candidate `tra_842b6cef45eab44d574653d8` still has intact stored
manifest hash and 110 targets; the current inventory has changed. The existing
`load_candidate` reports `candidate manifest integrity failed` on that mismatch.
This is **admission ineligibility**, not evidence that its stored bytes were
modified. Preserve it as history; no reapproval, unlock or fresh candidate now.

## One decision request

Recommended next route: **prepare the official OpenAI single-request Review
transport and an MVP-limited adoption-scope proposal, with no paid execution**.
To choose it, specify the API Project/account to use and a proposed total USD
maintenance Review budget covering producer, reviewer and explicitly allowed
attempts. Configure credentials only through existing server secret mechanisms,
never paste keys into chat. Permission to prepare the seven-file scope proposal
is not permission to adopt it.

This decision does not authorize actual API usage, accept an estimated bound,
change global model policy, approve a candidate or advance a baseline. Bound and
usage proof, canonical maintenance funding/consent, current scoped candidate,
actual governed Review PASS and authenticated exact Web adoption remain required.
If the route is not chosen or these conditions cannot be proven, paid Review,
adoption, live customer execution and final VERIFIED remain BLOCKED. Do not ask
for repeated approval of Task 373 or the historical candidate.
