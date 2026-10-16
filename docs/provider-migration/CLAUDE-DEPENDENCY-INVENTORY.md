# Claude dependency inventory

Baseline: branch `master`, HEAD `2e4c79bcac1f6a77f34389e5941f27105c1316f9`.
The migration branch was created with the pre-existing dirty tree intact.

## A. Provider-neutral core

The deterministic core already lives mostly outside Claude: `_workspace/harness.db`
stores goals, tasks, runs, findings and transitions; `harness/gate.py`,
`validate.py`, `policy.py`, `guard.py`, `promotion.py`, `recovery.py` and the
Company contracts enforce evidence, authority, state transitions and recovery.
These semantics are retained. `supervisor/adapters/base.py` already supplied the
beginning of a runtime boundary.

## B. Claude adapter

`supervisor/adapters/claude_code.py` invokes `claude -p`, maps manifest permissions
to allowed/disallowed tools, removes unrelated credentials, closes stdin, parses
JSON and classifies termination. `.claude/settings.json` and `.claude/hooks/*`
adapt the neutral guard and trace paths to Claude tool events. `.claude/agents/*`
and `.claude/skills/*` are Claude prompt surfaces. These remain available for
rollback and compatibility.

## C. Project instruction

The former `CLAUDE.md` mixed repository facts, development workflow and Claude
runtime details. Shared invariants now live in the deterministic modules and
provider migration docs. Both root instruction files are thin bootstrap adapters.

## D. Claude-only behavior

Claude hook payload schemas, `${CLAUDE_PROJECT_DIR}`, Stop hook behavior,
`--allowedTools`/`--disallowedTools`, Claude session references, skill discovery,
and Claude-specific MCP setup remain adapter concerns. Recovery and integrity
tests still inspect these files because they are part of the legacy trust plane.

## E. Obsolete or duplicate

Treating `.claude` as repository identity, calling `ClaudeCodeAdapter` directly
from orchestration, and saying Claude's native session is durable company state
are obsolete. They are replaced by Git-root discovery, provider selection, and a
logical `company_session_id`. Legacy entrypoints are retained until Claude
compatibility is measured on the founder's account.

## Call path and impact map

`supervisor CLI -> provider_runtime -> CodexAdapter|ClaudeCodeAdapter -> Provider
CLI` is the execution path. `company session -> SessionStore -> harness.db` is the
continuity path. Existing gates still consume harness task/run evidence; provider
provenance supplements it and does not grant PASS. The remaining direct Claude
references in recovery and tests protect or verify the legacy adapter rather than
drive the shared runtime.
