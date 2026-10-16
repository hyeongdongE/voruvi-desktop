# Migration freeze manifest

This manifest separates the provider-independent Shared Company Session migration
from the dirty worktree that predated it. It is intentionally path-explicit;
`git add .` is not part of the freeze procedure.

## Classification

### MIGRATION_RELATED

- `company/__main__.py`
- `company_session/__init__.py`
- `company_session/cli.py`
- `company_session/store.py`
- `supervisor/adapters/base.py`
- `supervisor/adapters/claude_code.py`
- `supervisor/adapters/codex.py`
- `supervisor/providers.py`
- `supervisor/cli.py`
- `tests/test_shared_session.py`
- `tests/test_provider_runtime.py`
- `AGENTS.md`
- `CLAUDE.md`
- `docs/provider-migration/`

`supervisor/cli.py`, `supervisor/adapters/base.py`, and
`supervisor/adapters/claude_code.py` existed in the pre-migration untracked
Supervisor worktree. Their migration changes were reconstructed against the
pre-migration `aisupervisor-0.1.0b1` wheel: provider selection, neutral outcome
status/native reference, Claude compatibility status, and closed environment
mapping. The files must be committed whole because Git HEAD did not contain the
pre-existing Supervisor package. This dependency is disclosed rather than
pretending the completion commit is independent of the preserved dirty baseline.

### PREEXISTING_DIRTY

- Existing `company/`, `tests/`, `supervisor/`, `registry/`, `evaluation/`,
  product, project, research, memory, beta, packaging and documentation changes
  not named above.
- The already-staged `harness/durable.py`, `harness/governor.py`, and
  `tests/test_durable.py` changes. The migration commits do not consume or alter
  those staged entries.

### HARNESS_UNRELATED

- Harness Goal #35 implementation and tests.
- Harness task #173 and all unblock/evidence work.
- Other `harness/`, `evolution/`, gate, policy, promotion and recovery changes.
- `.claude/hooks/pre_tool_use.py` and `.claude/settings.json`; their current
  diffs concern the pre-existing harness trust plane, not this migration.

### GENERATED

- `dist/`, Python bytecode and build artifacts.
- Regression logs and provider outputs under `_workspace/context/`.

### LOCAL_ONLY

- `_workspace/harness.db`, which contains canonical live state for multiple work
  axes and must not be collapsed into a migration source commit.
- Native provider session references and local Remote Control state.

### UNKNOWN

- Mixed or unrelated paths without evidence tying them to this migration,
  including `.gitignore`, packaging files and `tests/test_audit.py` changes.
  They are not staged by the migration freeze.

## Completion state

- Company Session: `cs_1ee926f7be5b444f88a0bc8ab9e35f35`
- State version: `33`
- Checkpoint: `cp_39f44ad4642e4197afc28a65ec5004df`
- Original base HEAD: `2e4c79bcac1f6a77f34389e5941f27105c1316f9`
- Migration fingerprint:
  `7c0b7559d90283bcba4b2c9c117f6896acbea0e7aed57909dbc6b99eb294b30e`
- Regression: 3514 PASS, 22 skipped; stable-v1 64 PASS; Shared Session
  boundaries 16 PASS; post-switch focused 28 PASS; live round trip PASS.
- Default provider: Codex.
- Rollback: `supervisor --provider claude ...`.

The fingerprint identifies the verified migration surface plus evidence hashes.
Because the worktree already contained 495 dirty paths before migration, it is
mapped to the freeze reference together with this manifest; it is not falsely
claimed to be the hash of a clean Git tree.
