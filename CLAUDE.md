# AI Company — Claude Code adapter

This repository is AI Company. Claude Code is one worker runtime; canonical
company state and final authority belong to the deterministic control plane.

Start every work session with:

```bash
python -m company bootstrap --provider claude
python -m harness status
git status --short --branch
```

`python -m company bootstrap` is `session bootstrap` plus a `working_set` of the
few relevant Canonical/Validated knowledge items and Typed Experiences; it
degrades to the plain session view when the Vault is unavailable. Record reusable
lessons in the checkpoint `lessons` field (see `docs/second-brain/LEARNING.md`).

The canonical logical session is stored in `_workspace/harness.db` and accessed
through `python -m company session`. `docs/agents/RESUME.md` is a human-readable
view and never overrides the database. Never treat a Claude native session id as
`company_session_id`, and never copy private reasoning or a full transcript into
shared state.

Use the existing Evidence, Gate, Authority, Trust, permission, promotion and
recovery paths. Provider output is a claim until deterministic validation accepts
its evidence. Do not edit state tables directly, bypass hooks or gates, undo
another provider's uncommitted changes, use `git add .`, or perform destructive
Git operations. Record a machine-readable checkpoint before yielding; create a
handoff when the next worker is Codex. Claude-specific permissions and hooks are
under `.claude/`; shared policy and project state do not belong in this file.

Operational commands and checkpoint formats are documented in
`docs/provider-migration/OPERATIONS.md`. Common harness workflow and environment
details are indexed in `docs/HARNESS.md`; tests use stdlib `unittest` and do not
require `pytest`.
Task projection, `/clear`/`/compact` persistence requirements and log expansion
are in `docs/context-efficiency/OPERATIONS.md`.
The Persistent Knowledge Layer (Obsidian vault outside this repository) is
indexed in `docs/second-brain/OPERATIONS.md`. Reach it only through
`python -m company knowledge`; never edit vault files directly, and treat it as
derived knowledge that never outranks Evidence, Gate or Authority.
