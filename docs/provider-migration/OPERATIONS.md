# Shared session operations

Start or recover in either provider:

```bash
python -m company session bootstrap
python -m harness status
git status --short --branch
```

Create the first logical session when none exists:

```bash
python -m company session init "<goal>" --provider codex
```

Checkpoint using the JSON shape in `docs/provider-migration/checkpoint.example.json`:

```bash
python -m company session checkpoint --session <id> --provider codex \
  --phase E --summary checkpoint.json --version <state_version>
```

The summary may carry an optional `lessons` array of explicit, evidence-referenced
reusable lessons. The Knowledge Harvest turns them into Experience candidates;
the shape and the worthiness rules are in `docs/second-brain/LEARNING.md`.

Create and accept a handoff using the machine payload shape in
`docs/provider-migration/handoff.example.json`:

```bash
python -m company session handoff-create --session <id> --checkpoint <id> \
  --from-provider codex --to-provider claude --payload handoff.json --version <n>
python -m company session handoff-accept --session <id> --handoff <id> \
  --provider claude --version <n-plus-1>
```

Use `supervisor ...` (or explicit `supervisor --provider codex ...`) for the
default live-verified Codex worker. Use `supervisor --provider claude ...` for
the preserved compatibility and rollback path. If bootstrap reports a
version or Git conflict, inspect events and repository state; never overwrite it.

When the execution belongs to a Harness Task that has already been started and
has an ACTIVE ExecutionUnit, bind it explicitly:

```bash
supervisor --task-id <task-id> "<goal>"
```

Only this explicit binding creates canonical Agent runtime assignments. A
RUNNING Task, selected manifest, provider, or recent telemetry is never used to
guess the Task/Agent join. See
`docs/web-control-plane/RUNTIME_ASSIGNMENT.md` for lifecycle and recovery rules.

## Control Codex from ChatGPT mobile

Remote Control attaches a mobile client to the native Codex app-server. It does
not replace `company_session_id` and does not make a Codex thread authoritative.
Install the managed standalone CLI once, then start the daemon on the host:

```bash
curl -fsSL https://chatgpt.com/codex/install.sh -o /tmp/codex-install.sh
CODEX_NON_INTERACTIVE=1 sh /tmp/codex-install.sh
codex remote-control start --json
codex remote-control pair --json
```

In the current Codex CLI the second command returns a short-lived
`manualPairingCode`. Open **Remote** in the current ChatGPT mobile app, use the
same ChatGPT account and workspace, and enter that code. Keep the host awake and
online. Availability may depend on workspace policy and rollout.

When mobile starts or resumes work in this repository, begin with:

```text
Work in /srv/ai-company/repo. Read AGENTS.md, then run
python -m company session bootstrap before changing anything.
Continue company session cs_1ee926f7be5b444f88a0bc8ab9e35f35.
```

The bootstrap must still verify the recorded Git HEAD, dirty tree, state version,
active task, blockers and latest checkpoint. Stop the host daemon with
`codex remote-control stop --json`; stopping it does not end the logical Company
Session. Never expose the app-server websocket directly to a public network.

### Active-writer conflict

Do not try to open the same native Codex thread from Remote while another Codex
client still owns it. The app-server rejects this with `thread-store conflict` / 
`already has an active writer`, and mobile appears connected but produces no
reply. Either close the original client before resuming that native thread, or
start a new Codex chat on the `aiworker` host and bootstrap the same logical
Company Session with the text above. The second path is preferred because the
Company Session, rather than a native transcript, is the continuity boundary.
