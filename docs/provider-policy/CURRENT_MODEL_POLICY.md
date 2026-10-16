# Current Codex model policy

The active AI Company mapping is `supervisor/providers.py::CODEX_PROFILES`.
Global Codex defaults and custom agent profiles are configured in the active
`CODEX_HOME`; the older `CODEX-FIRST-AUDIT.md` records its historical policy.

| Role | Default model | Reasoning | Permission |
| --- | --- | --- | --- |
| Root and generic/implementation Worker | `gpt-6-sol` | medium | Task-scoped |
| Explorer | `gpt-6-luna` | medium | Read-only |
| Internal Reviewer | `gpt-6-sol` | medium | Read-only |
| Plan/Architecture | `gpt-6-sol` | medium | Task-scoped |

Medium is the default, including HIGH-risk tasks. A justified high-risk
invocation may use `reasoning_override="high"` with a non-empty
`escalation_reason`; this does not change the next invocation's default.
Use xhigh/max only for exceptional, explicitly justified cases. Risk alone
does not invoke Claude. Claude remains scarce for independent verification
under the existing Provider Policy.

Historical GPT-5.6 records and audit text remain readable and unchanged.
Unsupported GPT-6 execution must report model unavailability; it must not
silently fall back to GPT-5.6.
