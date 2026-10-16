# AI Company — Codex adapter

This repository is AI Company. Codex is a first-class development runtime; it is
not the source of truth or final authority. It becomes the default only after the
migration regression gate passes.

Start every work session with:

```bash
python -m company bootstrap --provider codex
python -m harness status
git status --short --branch
```

`python -m company bootstrap` is `session bootstrap` plus a `working_set` of the
few relevant Canonical/Validated knowledge items and Typed Experiences; it
degrades to the plain session view when the Vault is unavailable. Record reusable
lessons in the checkpoint `lessons` field (see `docs/second-brain/LEARNING.md`).

The canonical logical session is `_workspace/harness.db`, accessed through
`python -m company session`. `docs/agents/RESUME.md` is a human-readable view and
must not outrank machine state. A Codex thread id is only a provider reference,
never a `company_session_id`. Store facts, decisions, evidence and summarized
rationale; do not store hidden reasoning or full chat transcripts.

Keep the deterministic Evidence, Gate, Authority, Trust, permission, promotion
and recovery semantics intact. A provider's success message cannot complete a
task without current evidence and the existing gate. Respect repository write
scope and sandbox approval together. Never overwrite stale state, undo another
provider's uncommitted work, use `git add .`, or perform destructive Git actions.
Checkpoint before interruption and create a handoff before switching to Claude.

See `docs/provider-migration/OPERATIONS.md` for the short operator workflow.
Use `docs/context-efficiency/OPERATIONS.md` to project task context; expansion
must remain available and assurance controls are never subject to a context budget.
The Persistent Knowledge Layer (Obsidian vault outside this repository) is
indexed in `docs/second-brain/OPERATIONS.md`. Reach it only through
`python -m company knowledge`; never edit vault files directly, and treat it as
derived knowledge that never outranks Evidence, Gate or Authority.
