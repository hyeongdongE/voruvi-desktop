# Voruvi desktop

AI conversations, task progress, file review, checks, and project knowledge in
one workspace. Personal features are free; connected AI usage may cost extra.
No provider subscription or API credit is included.

## First use

The installer alone plus browser sign-in is not sufficient. Official provider CLIs
must be installed/authenticated, a workspace selected and its scope confirmed.
Python is bundled; Git and project-specific check/build tools are separate.
Ordinary conversations host the user's unmodified installed CLI: Codex app-server
or Claude Code print/JSON, including its own supported subscription sign-in.
Voruvi never collects, copies or brokers provider credentials. AI usage stays
under the user's own provider agreement and limits. The separate experimental
SDK proposal path remains API/cloud-only, zero-grant and disabled by default.
Claude Code 2.1.207 or newer is required for the direct approval host; older
versions get an update guide before dispatch. CLI-only interaction dialogs are
not silently approved: unsupported interactive questions must use the conversation.
See [current readiness](../docs/development/CURRENT_READINESS.md).

1. Choose the project folder you intend to work in.
2. Check **Settings → Connections** for Codex or Claude Code. Install and sign in
   through the provider's official flow if needed. Never paste a password or
   authentication token into a conversation.
3. Start a conversation with the desired AI. Review the project's scope once;
   existing individual action approvals still apply.
4. Describe the task and send it. Example prompts only fill an empty draft; they
   do not execute work or grant access. Their no-file-change check is a
   post-execution condition, not a replacement for execution permissions.
5. Read the answer and actual check status. Expand **Work process** for agent
   activity. Continue here for follow-up work; **New conversation** creates a
   separate item.
6. Open the result's **Files** and **Checks** actions to inspect the work.

English is the default interface; Korean is available in Settings.

### Editing and checking

Open a supported changed text file, edit it, and explicitly save. If another
program changes it, compare **your draft** with **the current file** before
saving. You can copy your draft before reopening. Saving does not automatically
run AI or checks. A confirmed save remains confirmed if a later status refresh
fails; refreshing does not submit the save again.

Open **Git history** from Files, or open the workspace information tab, to see
up to 12 recent commits that touch the selected working folder. The view keeps
the current conversation open and does not stage, commit or push changes.

The check terminal runs the task's approved command contract, not arbitrary
commands. It distinguishes current running/stopping/failed/passed/outdated states
from historical output. A stop request is not confirmed OS process termination.

The editor supports bounded UTF-8 files and rejects unsafe paths and stale save
tickets. Private recovery copies stay outside project Git. Same-volume save
requirements and manual recovery-file retention remain current limitations.
Unicode file/profile paths, original LF/CRLF and UTF-8 BOM are preserved. Mixed
line endings or a newly pasted BOM are refused rather than silently converted.
Subdirectory projects keep file selection inside the approved project directory;
non-Git folders do not receive changed-file editor tickets.

### Scheduled repeats

Prepare a schedule from an independently verified saved method. Choose a
daily/weekly time and maximum attempts, review the scope, and explicitly confirm
automatic AI execution. Scheduling is free; connected AI usage remains separate.

Schedules are checked about every 30 seconds while the app/execution host runs.
They do not enable background operation or OS startup by themselves. Missed/busy
slots are not replayed. At most 30 attempts within 30 days are allowed. Pause
prevents future occurrences; stopping an active task is separate.

The prepared input/configuration fingerprint is pinned. Changed files, grants,
checks, role definitions, or time zone require fresh preview and consent.
Full-access methods cannot be scheduled. Uncertain restarts or failed checks pause
the schedule. New files and retries are not silently accepted.

## Source map

| Path | Responsibility |
| --- | --- |
| `main.cjs`, `preload.cjs`, `security.cjs` | Electron entry point and restricted IPC |
| `local-runtime.cjs`, `local-composition.cjs` | Sessions, tasks, orchestration, durable state |
| `local-verification*.cjs` | Approved checks and result freshness |
| `local-editor.cjs`, `local-file-review.cjs` | File review, conflict detection, explicit saves |
| `execution-*.cjs` | Opt-in independent host, local connection, guarded handover |
| `renderer/` | UI, English/Korean text, styles, brand assets |
| `tests/` | Source tests and separate native acceptance scripts |
| `tools/` | Windows staging and backend-inventory verification |

Generated `resources/`, `node_modules/`, and `release/` directories are excluded
from Git. Stage a current runtime before launching or packaging a fresh checkout.
An old generated engine does not establish that backend code is current.

## Tests

After installing the locked dependencies, run from this directory:

```powershell
npm test
```

This runs `tests/*.test.cjs` at concurrency 2. Browser cases need Playwright and
Chromium; icon reproduction needs Sharp. `PLAYWRIGHT_MODULE` is needed when
Playwright is not locally resolvable; `ICON_SHARP_MODULE` explicitly enables the
icon reproduction case even when Sharp is installed locally. For example:

```powershell
$env:PLAYWRIGHT_MODULE = 'C:/path/to/node_modules/playwright'
$env:ICON_SHARP_MODULE = 'C:/path/to/node_modules/sharp'
npm test
```

Missing dependencies can cause skips or failures; report them explicitly.
The suite has a five-minute test timeout. Python-backed fixtures share
`TEST_PYTHON`; otherwise they choose the platform's virtual environment and then
`python` (Windows) or `python3` (POSIX). The legacy `PROPOSAL_TEST_PYTHON` override
remains supported for proposal-ledger tests. Windows ownership/native-save tests
are explicitly Windows-only; this does not enable those product operations on WSL.
`native_*.cjs` acceptance scripts are separate from the default test glob and
require their documented environment and isolated profiles. For example,
`native_workspace.cjs` uses real SQLite/Git/file/check operations with synthetic
initial AI workers. This is not real-provider E2E or external-user validation.
The earlier `native_e2e.cjs` targets a disposable Company HTTP fixture and may need
WSL; ordinary local desktop use does not.

From the repository root, focused Python packaging checks are:

```powershell
python -m unittest tests.test_desktop_bundle -v
```

## Windows staging and packaging

Use a new build folder outside the checkout and installed user profile. Download
the pinned Python 3.13.16 x64 embeddable archive from the official URL in
`tools/stage_windows.py`. Its SHA-256 is verified before staging.

From the repository root:

```powershell
python desktop/tools/stage_windows.py --repository C:/path/to/repository --output C:/path/to/new-build --python-archive C:/path/to/python-3.13.16-embed-amd64.zip
Set-Location C:/path/to/new-build
npm ci --no-audit --no-fund
npm test
npm run pack
# Optional unsigned QA installer; build and verify it in isolation
npm run dist:qa
```

If local npm policy prevents Electron's install script, review that policy before
explicitly running `node node_modules/electron/install.js` in the staged folder.
Do not bypass security controls automatically.

`tools/backend-files.json` is the backend allowlist. The manifest records source
hashes; `verify-engine-bundle.cjs` rejects missing, extra, or stale backend bytes
before packaging. Do not bypass this gate by copying an old bundle.

The package embeds Python. Real local AI work also needs its supported provider
CLI/authentication and the task's project tools; Git/worktree operations need Git.
Ordinary desktop use does not require Docker, WSL, or a development HTTP server.
Build success does not demonstrate installation, upgrade safety, actual AI quality,
or signed release acceptance.

For a public Windows installer, set `VORUVI_WINDOWS_SIGNING_THUMBPRINT` to the
approved publisher certificate in the Windows certificate store. Take the
`VORUVI_QA_ASAR_SHA256` and `VORUVI_QA_ENGINE_SHA256` values from the
approved QA candidate and run `npm run dist` from a fresh staging directory.
The engine hash covers every embedded file, including Python executables and
libraries. The build compares both hashes and verifies the installer and app signatures,
publisher and timestamps before writing `release-signed-candidate`. Test that
exact installer, its installed files and its uninstaller in a separate Windows
environment before approving it for public release.
The local Claude Code and Codex integrations use installed CLIs. The experimental
Claude SDK is a development dependency and is omitted from Windows packages.

## Data and execution boundaries

Local state belongs to `userData/local-profile`. Keep test profiles separate and
preserve existing profiles rather than resetting them to repair a test. Provider
authentication, operational databases, private knowledge, and test captures are
not source files.

Default execution remains embedded; independent execution is opt-in. Updates must
respect active work, attached unsaved drafts, ownership leases, and engine identity.
This is not an unrestricted background service or general automatic updater.
Stale connection metadata is preserved in the private profile during recovery;
PID reuse is not proof that an execution host is alive. An unavailable host with
uncertain work remains blocked. The 4,096 normal write-record limit is retained
to prevent replay; reaching it does not disable authenticated stop/handover.

Personal-software/tool-factory modules remain experiments. Real Problem-to-Tool
Provider evaluation requires explicit allowance; CLI sign-in or UI consent does
not create an evaluation budget. Payments, managed credits, enterprise access
control, and public remote deployment are not enabled.
