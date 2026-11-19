# Windows11 development from Clean Snapshot A

> Historical migration-stage guide. For current desktop tests and packaging,
> start with [desktop/README.md](../../desktop/README.md). Remote availability in
> this record reflects its original date; the [snapshot notice](../../SNAPSHOT_NOTICE.md)
> records subsequent Git authorization.

Same monorepo, new source-only Git history. No production store or credential is
included. This setup is documented, NOT executed on Windows/WSL in this session.
Use the exact tar SHA256 and root commit in the final private migration report.
The tar is a source distribution, NOT the encrypted operational backup.

## Start safely with Remote SSH

Use the existing approved SSH/VPN route and verify the SSH host fingerprint in
the trusted Ubuntu terminal. No SSH/firewall/Tailscale/service changes are needed
or authorized. VS Code Remote-SSH opens the **new snapshot path** from the report,
not the original dirty `/srv/ai-company/repo`. One active writer per worktree.
This preserves Linux execution while Windows acts as the editor. Do not run
operational bootstrap or enable providers merely to preview the GUI.

## Independent WSL2 source checkout

In Windows PowerShell:

```powershell
wsl --status
wsl --list --verbose
```

Preserve an existing Ubuntu distribution. If none exists, install Ubuntu24.04
only after Windows administrator approval, then follow its reboot/user setup:

```powershell
wsl --install --distribution Ubuntu-24.04
```

Verify VERSION2. Put the checkout in the WSL Linux filesystem, not a shared
Windows-synchronized folder. In that Ubuntu terminal, after its package approval:

```bash
sudo apt-get update
sudo apt-get install --yes git python3.12 python3.12-venv
git --version
python3.12 --version
```

Use an approved Node22 installation (`node --version`). Browser dependency
installation downloads packages/browser binaries and is a SEPARATE local setup
action, not something this server migration has executed on Windows.

Transfer the reviewed source tar only after any publication/copy blockers are
resolved and the destination is approved. Use the supplied `WINDOWS_TRANSFER.ps1`
from the private migration package: it asks for the real approved SSH hostname,
uses the authenticated aicompany account and checks the exact tar SHA. Never use
an unverified host key or put a token into a Git URL. The original contaminated
GitHub repository is NOT a substitute source for this step.

In WSL, receive the archive under a private user-owned directory, verify its SHA
against the trusted report, and extract only into a NEW empty checkout path.
Use the full WSL commands in the final report. The tar contains its independent
`.git`, initial commit and deny-push hook; it does not contain shared objects,
alternates, production state, node_modules or test output. No `git init` or clone
from the old repository is needed after extraction.

## Local portable checks (no AI invocation)

```bash
python3.12 -m venv .venv
. .venv/bin/activate
python -B -m unittest tests.test_migration_audit tests.test_knowledge_schema tests.test_verification_contract tests.test_registry_seed_sync -q
node --test tests/browser/assurance_model.test.js tests/browser/verification_presentation.test.js tests/browser/knowledge_workspace.test.js
```

Chromium tests need the exact `tests/browser/package-lock.json` dependencies and
compatible Playwright browser. They use disposable TEST sessions, not a customer
account or the Ubuntu Company DB. The source package has no Python external
runtime dependencies; do not claim `pip install -e .` installs every monorepo
module (the existing packaging manifest intentionally packages only a subset).
Run tests and development from the checkout root.

After approved setup, `code .` opens WSL files using Microsoft's WSL extension.
GUI work must keep TEST/UNKNOWN/STALE/Review-blocked states truthful. A local
preview/server may bind loopback only; do not activate a production Launcher.

## Branch / PR / canonical runtime

The supplied checkout starts on main. Create `gui/windows-<topic>` for Windows
work and separate `worker/ubuntu-<topic>` branches for independent Ubuntu clones.
Never share one dirty worktree between two writers. Do not pull into the original
canonical dirty checkout automatically. Selective reviewed file lists only;
no `git add .`, force push, DB copy or hidden auto-deployment.

No GitHub remote is configured. The exact new Private destination, ref, commit
and removal of the temporary deny-push guard require explicit upload approval.
Old remote access/history remediation is a separate owner action. CI is not
enabled and may not receive Root privileges, credentials, production DBs, Vaults
or raw Evidence. PR review/CI cannot approve TrustRoot adoption or Gate VERIFIED.

Root-owned CLIs, UID996/GID988, systemd/Bubblewrap/cgroup policy, authentication,
canonical stores, external Vaults and Root Evidence are NOT restored by source
copy or Git clone. WSL compatibility is NOT proof of the Ubuntu Worker contract.

Official setup references checked2026-10-17:

- https://learn.microsoft.com/en-us/windows/wsl/install
- https://code.visualstudio.com/docs/remote/wsl
- https://code.visualstudio.com/docs/remote/ssh
