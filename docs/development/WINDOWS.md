# Windows 11 development — Remote SSH first, independent WSL2 later

This is the SAME AI Company monorepo, not a separate Supervisor application.
GitHub is intended to hold reviewed source/tests/design/history. Ubuntu retains
canonical runtime stores, Worker996, authoritative Evidence/Gate and sanctioned
adoption. A clone is NOT a runtime backup or proof of an installed safe Worker.

Current migration is BLOCKED: tracked/historical runtime DBs and review items.
Do not clone the existing remote as an approved clean development distribution
yet, copy its DB to Windows, run push, reset branches or overwrite server state.
See [migration decision](../mvp/GITHUB_MIGRATION.md).

## A. Start now with VS Code Remote SSH

Windows is the editor/client; files, terminal, Python, tests and Company Session
stay on the existing Ubuntu server. No repository/data migration is necessary.

1. Install official VS Code and Microsoft's Remote - SSH extension on Windows.
   Use the existing approved SSH credentials; NEVER copy the Ubuntu private key,
   Codex/Claude login files or Founder/Worker credentials to Windows.
2. Reach the existing server via the approved LAN/VPN/SSH route. If networks
   differ, an already configured private Tailscale route may be used. No new
   public listener, SSH config/firewall change or Tailscale Serve setup is part
   of this work. Missing network membership/key registration requires the owner.
3. Verify the SSH host fingerprint through the existing trusted server terminal:

   ```bash
   ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
   ```

   Compare the fingerprint presented by Windows. Do not disable host checking or
   blindly accept a changed key. Server port22 was observed; Windows connectivity
   and VPN reachability were NOT tested from this Ubuntu session.
4. In Windows PowerShell, use the actual reachable server name/IP (no guessed IP):

   ```powershell
   $AiCompanyServer = Read-Host 'Existing approved Ubuntu SSH hostname or IP'
   if ([string]::IsNullOrWhiteSpace($AiCompanyServer) -or $AiCompanyServer -match '\s|^-') {
       throw 'A valid approved server address is required.'
   }
   ssh -o StrictHostKeyChecking=ask ("aicompany@" + $AiCompanyServer)
   ```

   Enter `yes` only after the verified fingerprint matches. If authentication is
   missing, stop; do not broaden sudo or copy another user's authentication.
5. VS Code: **Remote-SSH: Connect to Host**, same account/address; **Open Folder**
   `/srv/ai-company/repo`. Confirm the lower-left SSH indicator and Linux terminal.
   Select the existing server Python3.12, not a native Windows interpreter.
6. At handoff, stop the previous active writer FIRST. Read AGENTS.md, then:

   ```bash
   cd /srv/ai-company/repo
   python -m company bootstrap --provider codex
   python -m harness status
   git status --short --branch
   ```

   The server's logical Company Session is authoritative; a new Codex thread is
   not a new Company Session. Compare current checkpoint/dirty changes and keep
   them. Do not switch/rebase/reset this dirty worktree or overwrite its DB.

### Codex and GUI development

Use the official Codex IDE extension in the selected workspace environment when
supported by that VS Code installation. If the remote extension is unavailable,
use the already configured server development CLI through the remote terminal;
this is not proof that the IDE extension was validated here. Authenticate only
through the official user flow if needed; do not transfer credential files.
No model invocation/login was performed by this preparation task. The IDE/CLI
development account is not the product's approved Worker Provider identity.

Native Windows Codex is supported by current official docs; this repository's
Linux execution contracts, rather than a claim that Codex requires WSL, motivate
Remote SSH/WSL. Windows, remote-extension and WSL operation remain NOT_RUN here.

For a GUI dev port, use VS Code's **Ports** view with private/local forwarding
only. If explicitly starting a separate read-only monitor later, the existing
entry supports `--host 127.0.0.1 --port <unused-port> --root ... --session ...`.
Do not restart the existing service, enable command-plane flags, expose 0.0.0.0
or bypass authentication to view the GUI. An SSH tunnel is NOT Founder Authority;
protected approval still requires the existing authenticated Web adoption path.
No mock chats, copied production DB or test PASS may impersonate customer work.

## B. Prepare an INDEPENDENT WSL2 Ubuntu development environment

Future user actions on Windows, NOT executed on the canonical server:

```powershell
wsl --status
wsl --list --verbose
# If Ubuntu is already installed, preserve it; do not install a duplicate.
# Otherwise, after Windows administrator approval:
wsl --install --distribution Ubuntu-24.04
```

Restart Windows only if requested by its installer. Verify VERSION2 in
`wsl --list --verbose`. These steps do not claim WSL installed or tested here.
Microsoft's official WSL extension opens Linux folders in VS Code. Store the
future clone in the WSL Linux filesystem (for example, a user-owned `~/src`),
not a synchronized `/mnt/c` folder shared with the Ubuntu server worktree.

In that NEW WSL instance, after its own administrator approves package installs:

```bash
sudo apt-get update
sudo apt-get install --yes git python3.12 python3.12-venv
git --version
python3.12 --version
```

Node22.22.2/npm10.9.7 are the versions observed on the current Ubuntu server;
use an approved Node22 installation in WSL and verify `node --version` before
frontend tests. No install script or unverified package repository is supplied.

**Clone is withheld while migration is BLOCKED.** A new branch or `.gitignore`
alone does not remove historical DBs. After a separately approved, scanned clean
source/history target exists, provide its exact Private URL/branch/commit and
clone instructions. Do not substitute the current origin or use a shallow clone
as a claim that history was sanitized. Do not use `--mirror` or `--recurse-submodules`
without review. Use the user's own approved GitHub SSH/auth, never URL tokens.

After that future clean clone:

```bash
python3.12 -m venv .venv
. .venv/bin/activate
python -m unittest tests.test_migration_audit tests.test_knowledge_schema tests.test_verification_contract tests.test_registry_seed_sync -q
node --test tests/browser/assurance_model.test.js tests/browser/verification_presentation.test.js tests/browser/knowledge_workspace.test.js
```

These tests use disposable fixtures/static models, no paid Provider. They are not
Chromium, T4, Worker996 or independent Review. The backend uses existing CLI
configuration; no new `.env` loader or made-up configuration contract is added.
Do not copy Ubuntu auth/Company/Harness DBs, /run evidence, LKG or Vault into WSL.
If a local session/UI is later needed, initialize a NEW clearly local session
through existing Company APIs; never reuse the server session ID with an empty
local DB or pretend server Evidence exists. Preserve UNVERIFIED/BLOCKED states.

WSL systemd support does not establish this project's cgroup/Bubblewrap/PID/UID
contracts. No Worker account or Provider login is automatically installed.
WSL compatibility is a separate NOT_RUN matrix; actual996/root tests remain on
the existing Ubuntu server under separate administrator execution/approval.

## Branches, PRs and validation

- Remote SSH edits the SAME server files: exactly one active writer. Pause other
  Codex/Claude/VS Code writers before continuing. Do not start two agents on the
  same dirty branch/worktree.
- Once source migration is approved, separate clones use separate feature
  branches: `gui/windows-<topic>` and `worker/ubuntu-<topic>`. Use PRs into the
  chosen integration branch; don't have Windows and Ubuntu push the same branch.
- Review explicit file lists; never `git add .`, force-push or blindly pull into
  the canonical dirty server checkout. Commit preparation needs an explicit
  reviewed source-only manifest and the history/privacy decisions first.
- Proposed branch protection: required source review/portable checks, no force
  pushes, no direct protected-branch updates. GitHub settings were NOT changed.
- GitHub PR approval/CI is NOT TrustRoot adoption, independent governed Review,
  authenticated Founder approval, runtime Evidence or permission to deploy.
  No automatic pull/restart/baseline update on Ubuntu.
- Portable checks: stdlib Python and pure Node models. Optional isolated Chromium
  fixtures need dependency/browser installation and separate CI-cost approval.
  Root996, systemd, Bubblewrap, canonical Evidence/Gate tests stay on Ubuntu.

## Official references checked 2026-10-16

- [VS Code Remote SSH](https://code.visualstudio.com/docs/remote/ssh)
- [VS Code WSL](https://code.visualstudio.com/docs/remote/wsl)
- [Install WSL](https://learn.microsoft.com/en-us/windows/wsl/install)
- [WSL systemd](https://learn.microsoft.com/en-us/windows/wsl/systemd)
- [Official OpenAI Codex IDE documentation](https://learn.chatgpt.com/docs/codex/ide)
- [Official OpenAI Windows documentation](https://learn.chatgpt.com/docs/windows/windows-sandbox)

OpenAI Docs was used to avoid outdated Windows/WSL claims; no new customer
Provider capability or authentication entitlement is inferred from editor setup.


## 0.3.0 Dynamic Agent development

See `DYNAMIC_AGENTS.md` for exact Registry/plan/Task/TEST and Marketplace projection contracts. The native source allowlist now contains 25 portable Python modules and the 16 unchanged shipped Manifest JSON files (41 files). It includes no Harness, Company engine, Provider adapter, CLI launcher or arbitrary executable loader. Default native planning has mode/output_location NOT_AVAILABLE and execution BLOCKED; real scoped TEST integration remains a separately identified disposable WSL fixture.

Reproduce new tests in Ubuntu-24.04 with `.venv/bin/python -B -m unittest tests.test_dynamic_agents tests.test_dynamic_agents_web tests.test_desktop_dynamic_agents -q`. Existing Supervisor regressions are `tests.test_supervisor tests.test_supervisor_team`; mocked Claude subprocess tests now also mock binary discovery, so an installed Claude CLI is not a hidden fixture requirement. Desktop Node tests include explicitly labeled MOCK IPC tests; installed `desktop/tests/native_e2e.cjs` exercises real private IPC/native Gateway/authenticated Company HTTP, dynamically adds a trusted TEST Manifest, replaces the planned reader and inspects TEST Evidence/Gate DENY.

Known bounded observation: one concurrent legacy Chromium approval wait timed out; isolated product suite and the complete sequential 27-case suite subsequently passed. No 401 root cause or stability fix is claimed from retries. Full T4/clean new Windows machine/other DPI levels are NOT_RUN.


0.3.0 final verification: baseline399 / expanded712 / boundary15; dynamic+Supervisor232 (38 new Python cases +194 existing); focused Desktop/auth29; existing Node103; Desktop71 (68 pure +3 actual Chromium with MOCK IPC), Windows pure Node68; legacy Chromium sequential27 (23 browser +4 auxiliary). Bundled Windows Python19 includes18 PASS and1 explicitly unsupported POSIX-only skip, with separate real junction rejection PASS. Installed Electron has15 named checks in one real IPC/Gateway/CompanyHTTP/TEST workflow, plus default lifecycle and packaged41 source-hash verification. Counts overlap; do not sum into full T4.

A real criteria-focus defect was reproduced during installed checks: render restored the exact field ID then a shared data-action fallback focused the instruction field. The minimal fix preserves ID focus and snapshots input state before render. A deterministic Chromium RED/GREEN regression and final installed workflow validate field/payload separation. One later fixture-mode startup wait timed out without a usable fresh screenshot/status; the following bounded full installed run passed. Startup root cause remains NOT_REPRODUCED/UNCONFIRMED; no commercial stability claim is made.


## 0.4.0 Windows runtime foundation

See `WINDOWS_RUNTIME_0_4.md` for lifecycle, exact approval recovery, native OS
probe, exclusions and unresolved observations. The package allowlist contains
42 files (the previous41 plus `desktop_engine/windows_sandbox.py`). It contains
no Company/Harness/Provider executor. Registry/Resolver/Authority/Dispatcher
contracts are reused; the fixed native diagnostic Worker is not an admitted
Agent execution profile. Default end-user startup/probe uses bundled Python
without WSL or CLI setup. WSL is used only by the separately labeled disposable
Company integration test. Provider research is in `PROVIDER_READINESS_0_4.md`.

The native probe must remain aggregate BLOCKED: actual synthetic DPAPI exposure
prevents credential proof. No source protection adoption, historical baseline,
operating database, remote history, external login or LIVE call is added.


0.4.0 executed scopes (overlapping, not T4): Python baseline399/expanded712/
boundary15/dynamic+Supervisor232 PASS; focused37 =31PASS/6Windows-only skips;
Desktop101 =95pure +6mock-IPC Chromium; Windows pure95; original Node103;
legacy Chromium27 =23browser +4auxiliary. Native Python27 =25PASS/2POSIX-only
skips, separate real junction rejection PASS; installed Company16 and runtime9
named checks PASS, plus default native lifecycle. Native diagnostic regression
passes by preserving actual security BLOCKED, not by declaring DPAPI protection.
