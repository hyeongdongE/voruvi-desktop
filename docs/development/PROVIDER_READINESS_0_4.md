# Provider readiness for Windows Desktop 0.4.0

Reviewed 2026-10-17 from official documentation; research only. No Provider login,
credential import, paid request, or LIVE execution was performed. Public Agent
capabilities and Provider entitlement remain separate contracts.

| Area | Codex | Claude |
|---|---|---|
| Windows execution | Official native Windows support; our bundled build includes no Codex binary | Official native Windows support; our bundle includes no Claude binary |
| Integration interface | App-server JSON-RPC supports account, approvals and streamed events | Agent SDK / unmodified Claude Code have distinct integration conditions |
| Commercial closed-source product | Existing app-server authentication is expressly not permitted for commercial/hosted services; new Sign in with ChatGPT eligibility/client registration requires separate confirmation | Third-party Agent SDK apps cannot offer claude.ai subscription login without prior approval; API/cloud authentication is the documented path |
| Redistribution | Exact target binary LICENSE/NOTICE, dependencies, update/integrity and service terms NOT_VERIFIED; no blanket redistribution approval | Published unmodified Code embedding has conditions; SDK commercial terms apply. Exact distribution and dependencies require review before bundling |
| Subscription versus API | ChatGPT plan authorization is distinct from API-key billing; the open-source plan-usage flow does not establish this private commercial app’s entitlement | Claude subscription use in Anthropic’s own/unmodified product does not authorize offering subscription login in our SDK app; API/cloud costs require separate consent |
| No end-user CLI setup | Native packaging is technically possible; shipping/provider registration and rights remain BLOCKED | An approved bundle/SDK might remove manual setup; no supported integrated login is implemented here |
| Credentials | No existing user auth directory is imported; official-provider-managed auth or separately approved broker storage must be selected | Never collect claude.ai session credentials. SDK proxy credential injection is a documented pattern to investigate |
| Broker isolation | NOT_IMPLEMENTED / NOT_PROVEN | NOT_IMPLEMENTED / NOT_PROVEN |
| Product availability | BLOCKED | BLOCKED |

The app does not choose an API-key-only default UX. Provider connection must
explain account ownership, exact data destinations, requested file scopes,
entitlement, billing identity, cost ceiling, cancellation, and evidence limits
before a user authorizes any external request. This research does not grant
rights or establish an executed integration.

OpenAI Docs: [app-server authentication](https://learn.chatgpt.com/docs/app-server#auth-endpoints)
explicitly separates its old authentication from commercial integrations.
[Sign in with ChatGPT](https://developers.openai.com/siwc) and
[open-source plan usage](https://developers.openai.com/siwc/token-sharing-open-source)
require an eligibility review for this product. [Native Windows](https://learn.chatgpt.com/docs/windows/windows-sandbox)
describes Codex’s sandbox; it is not evidence for AI Supervisor’s different PoC.

Anthropic: [Agent SDK overview](https://code.claude.com/docs/en/agent-sdk/overview),
[legal/authentication and embedding conditions](https://code.claude.com/docs/en/legal-and-compliance),
[native setup](https://code.claude.com/docs/en/setup), and
[hosting/credential proxy](https://code.claude.com/docs/en/agent-sdk/hosting).
Provider documentation is time-sensitive; repeat the exact-version review before release.

The current broker boundary is a fail-closed admission DTO, not an implemented
credential broker: `live_allowed=false`, `dispatcher_admitted=false`,
`credential_isolation=NOT_PROVEN`, `gate=DENY`. The actual OS experiment found
that a synthetic DPAPI blob supplied to an AppContainer Worker could be decrypted.
DPAPI encryption alone therefore does not establish protection from this tested
same-user Worker. No real credential or Credential Manager entry was accessed.
Internet egress and a complete hostile-Worker credential-store assessment remain
NOT_RUN; loopback connection timeout is not reported as an explicit OS deny.
