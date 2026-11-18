# Voruvi desktop: first use

Voruvi's personal features are free. A connected AI provider may charge separately;
installing Voruvi does not include an AI subscription or API credit.

1. Open Voruvi and choose the folder you want to work in. Only choose a folder
   you intend to make available to the connected AI.
2. Check your AI connection. The preparation checklist lets you explicitly choose
   Codex or Claude Code. If installation or login is needed, open **Settings →
   Connections** and use that provider's official instructions. Do not paste
   passwords or authentication tokens into a conversation.
3. Select **Back to your work** to return to the request you were writing.
4. Write a request, or choose **Summarize materials** / **Find improvements**.
   Examples only fill an empty draft; they do not run the AI or grant permissions.
   They clear the request's full-access option and set a no-file-change condition
   for post-run checks. This condition detects changes after execution; it does
   not prevent all writes or replace the provider's existing permissions.
5. Review the project's execution scope and how results will be checked before
   starting. Sending a request is a separate deliberate action.
6. Read the result and its actual check status. An AI response finishing is not
   proof that checks passed. Continue in the same conversation for follow-up work;
   use **New conversation** only when you want a separate conversation.

English is the default interface; Korean is available under Settings. Existing
conversations, knowledge, data export and individual safety controls remain free.

The source UI verification uses a separate test profile. It does not install or
upgrade the main application, and synthetic completed records do not demonstrate
real AI task completion.

## Historical development fixture notes

The following describes the early Company fixture and its development harness,
not the capabilities of the current local AI conversation interface.

This is one Electron shell over existing Knowledge Gateway contracts. It is a
development installer, not a proved native Company execution sandbox. Native
local drafts and selected UTF-8 Raw/Candidate references work offline. Company
HTTP writes are restricted to a marker-identified disposable development fixture.
No Provider, payment, independent Review or promotion is enabled.

## Reproducible developer build

Use a dedicated Windows build folder outside the WSL checkout. Download the
Python 3.13.16 x64 embeddable archive from the official pinned URL in
`tools/stage_windows.py`; the staging script checks its official SHA-256.
Run the script with `--repository`, `--output`, and `--python-archive` absolute
paths. Then run `npm ci --no-audit --no-fund` in the output directory. If the npm
install-script policy blocks Electron's official download, explicitly run
`node node_modules/electron/install.js` in that same build directory. Run
`npm test`, `npm run pack`, then `npm run dist`. No Administrator is required.

`tools/backend-files.json` is the exact source allowlist. Generated runtime,
dependencies, release files, local profiles, source ZIP, customer/operating DBs
and Vaults are excluded from Git. The resulting engine manifest records all
source hashes. The bundled Python ._pth excludes ambient site/PYTHONPATH.

Installed users need no Python, Node, Git, WSL, Docker or development server.
The app starts its private stdio engine and stops its own child on close.
Local state belongs to Electron userData/local-profile; partial or replaced
profiles fail closed. Windows inherited ACLs are not credential-isolation proof.
The installer is unsigned development software; clean Windows certification,
updater, membership/OAuth and native isolated execution remain blocked.

## Native developer acceptance harness

### Scheduled verified repeats

In a project with an independently verified saved method, open **Scheduled
repeats** below the request options. Select the saved method, daily/weekly time
and maximum runs; review the scope and explicitly confirm automatic AI execution.
Scheduling is free. Connected AI usage remains separate; launch counts are not
currency or internal model-call limits. Existing tool approvals still apply.

Schedules run only while Voruvi is running, checked about every 30 seconds. They
do not enable background operation, register startup tasks, or replay missed/busy
slots. The current host time zone is pinned; DST follows the host's local-clock
rules. Each schedule allows at most 30 attempts within 30 days. Pause stops future
occurrences; use the existing task Stop for an already dispatched run.

This initial safe version pins the exact prepared file/configuration fingerprint.
Changed files, grant, checks, role manifests or time zone require a new preview and
consent. It does not silently accept new monthly files or changes made by a prior
run. Full-access methods cannot be scheduled. Uncertain restart, failed checks or
stale evidence pause execution without an automatic retry. A surviving previous
AI process blocks new scheduled dispatch. History is preserved; scheduling stops
before existing task-history capacity is exhausted.

`tests/native_schedules.cjs` uses an isolated profile, actual Electron/IPC/SQLite
and Python verification, with explicitly synthetic planning and protocol-shaped
workers. Set `PLAYWRIGHT_MODULE` and `SCHEDULE_CAPTURE_DIR`. It never calls a real
Provider, installs a package or modifies the user's main installation.

`tests/native_e2e.cjs` requires PLAYWRIGHT_MODULE (installed Playwright path),
AI_SUPERVISOR_E2E_EXE (installed executable), AI_SUPERVISOR_E2E_WORK (private test
folder), AI_SUPERVISOR_WSL_REPOSITORY and optional AI_SUPERVISOR_WSL_DISTRO.
It runs real installed UI/private RPC/Knowledge and a disposable existing Company
HTTP fixture, never an operational endpoint. Output is under WORK/results.
Native OS dialog results are substituted by the test harness; processing and
server authorization are real. This developer test requires WSL; installed
local-user product features do not. Fixture exchange credentials remain private
in pipes/password inputs, and only sanitized action-stage diagnostics are logged.
