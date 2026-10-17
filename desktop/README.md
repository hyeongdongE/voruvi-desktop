# AI Supervisor Windows development desktop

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

`tests/native_e2e.cjs` requires PLAYWRIGHT_MODULE (installed Playwright path),
AI_SUPERVISOR_E2E_EXE (installed executable), AI_SUPERVISOR_E2E_WORK (private test
folder), AI_SUPERVISOR_WSL_REPOSITORY and optional AI_SUPERVISOR_WSL_DISTRO.
It runs real installed UI/private RPC/Knowledge and a disposable existing Company
HTTP fixture, never an operational endpoint. Output is under WORK/results.
Native OS dialog results are substituted by the test harness; processing and
server authorization are real. This developer test requires WSL; installed
local-user product features do not. Fixture exchange credentials remain private
in pipes/password inputs, and only sanitized action-stage diagnostics are logged.
