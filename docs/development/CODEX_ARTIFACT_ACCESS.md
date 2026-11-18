# Windows Codex artifact access

## Proven cause (2026-10-18)

The two historical P0 failures share one file. Host Node `fs.promises.readFile`
fails in `open` with `EPERM`, errno `-4048`; direct Windows `CreateFileW` with
`GENERIC_READ` returns error 5. The file is a normal, unencrypted 19-byte file,
not a link. Its creation path and selected session/worktree path agree. Direct
Node/Electron failures bypass renderer IPC, so this is a filesystem boundary.

`DesktopEngine.__init__` creates the private profile with `mkdir(mode=0o700)`.
The bundled Windows Python 3.13 produces a protected DACL with inheritable
OWNER RIGHTS, SYSTEM and Administrators rules. Managed worktrees live beneath
that private profile. A Codex legacy sandbox command creates files as the
already-provisioned `CodexSandboxOffline` account. OWNER RIGHTS follows that
new file's owner; it does not identify the desktop user who owns the parent.
The resulting file lacks a grant to the desktop user's concrete SID.

Model-free `initialize` + `command/exec` requests under the existing sandbox
confirmed the historical file's owner/DACL and content as its creator. The
host user cannot read the same bytes. A new synthetic worktree reproduced
the same failure from both host Node and Electron main before the fix.
No thread, turn, model query, administrator elevation or sandbox disabling
was used. Normal Codex sandbox setup refreshes are owned by the existing CLI.

## Minimal prevention

`LocalRuntime.createWorktree` prepares only its newly created, empty UUID
directory before `git worktree add`. On Windows it adds one inheritable
`Modify` rule for the current desktop process's concrete Windows user SID.
The .NET API includes `Synchronize` (`0x1301bf`). This does not grant
FullControl, change ownership, replace existing ACEs or add a broad principal.
The private profile ACL, old worktrees and old artifacts are untouched.
The fixed path comes from existing `stateDir` management; it is passed to
the fixed PowerShell command in an environment variable, not interpolated.
If directory creation or ACL preparation fails, no Git worktree is created;
the durable intent becomes `CREATE_FAILED` and uncertain files are preserved.
POSIX directory creation remains supported without invoking PowerShell.

Existing saved sessions keep their cwd. This change does not migrate or repair
their files. Use a newly created managed worktree and a new session to apply
the prevention. Ordinary project folders and externally created worktrees
retain their own Windows permissions. Historical files need a separately
scoped repair if access from the desktop account is required.

## Regression evidence

With Playwright available, run from `desktop`:

```powershell
npm test
node tests/native_artifact_access.cjs
$env:SUPERVISOR_TEST_EXE = '<newly installed executable>'
node tests/native_artifact_access.cjs
node tests/native_local_workspace.cjs
node tests/native_local_lifecycle.cjs
```

The artifact test requires an already-provisioned Codex Windows sandbox and
does not install one. It uses a fresh profile made by the actual bundled
Python and actual managed Git worktree creation. A deterministic sandbox
command creates a labelled synthetic file without a model call. Host Node,
Electron main, file-selection IPC, Git status and SHA256 are checked. The
test also enforces the exact new SID/rights/inheritance/ownership and that
the private profile's ACL and inherited rules remain unchanged. A unit test
checks that ACL failure cannot expose a READY tree or run Git add.

The historical E2E-12/E2E-16 results remain historical failures. The new
file-boundary regressions pass for source and newly installed execution;
new model-driven E2E reruns are NOT_RUN. P0 remains PARTIAL.

References: [Python os.mkdir](https://docs.python.org/3.13/library/os.html#os.mkdir),
[Windows OWNER RIGHTS SID](https://learn.microsoft.com/en-us/windows/win32/secauthz/well-known-sids),
[OpenAI Windows sandbox](https://learn.chatgpt.com/docs/windows/windows-sandbox).
