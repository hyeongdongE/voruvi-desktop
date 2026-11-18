# Failure-only Vault file diagnostics

The historical WinError5 cause remains **NOT_PROVEN**. This observes failure;
it does not repair access, authorize execution, or generate Company Evidence.

## Placement and unchanged semantics

`initialize -> Gateway.rebuild_index -> Vault.atomic_write -> os.replace` keeps
the existing staged-file write, flush/fsync/close, one replace, existing temporary
cleanup, directory sync and return hash. Only OSError at the replace boundary
calls `knowledge.file_diagnostics.report_replace_failure`. The same exception is
re-raised. Import, collection, encoding and sink failures are best effort and
cannot mask it. Successful writes do no diagnostic collection or logging.
There is no retry, ACL/attribute change, privilege adjustment, delete-and-copy
fallback, or authorization change in production code.

## Record contract

A single `AI_SUPERVISOR_FILE_DIAGNOSTIC_V1 ` stderr line contains strict schema1:

- stage ATOMIC_REPLACE, operation REPLACE; target role WIKI_INDEX or VAULT_OTHER
- random operation_id, PID, failure-observed/collection UTC milliseconds and
  observation/collection monotonic milliseconds; the host adds its run_id and original attempt/PID
- safe exception category PermissionError/FileNotFoundError/OSError; numeric
  errno/winerror or null; no raw error message, subclass name or traceback
- source/target existence, readonly/directory/reparse attributes: bool or UNKNOWN
- process token role, integrity bucket, elevated/AppContainer bool or UNKNOWN
- process-token AccessCheck results for source DELETE, target DELETE and parent
  DELETE_CHILD: ALLOWED/DENIED/UNKNOWN, scope DACL_POST_FAILURE_ONLY
- metadata_timing POST_FAILURE, metadata_proves_failure_instant false,
  handle_occupancy UNKNOWN, writer_closed true

All file and security queries happen **after** the caught error and may race with
other actors. They do not prove failure-time state. DACL AccessCheck uses a
query/duplicate of the current process token. It does not inspect an impersonating
thread token or establish actual filesystem permission: sharing, READONLY,
mandatory integrity and filter policy can still deny the operation. No SID,
account, raw security descriptor, filename/path, environment value, file content
or credential is emitted. Security descriptors and token details remain in local
memory. Token handles close in finally. POSIX/unavailable queries use UNKNOWN.

## Desktop relay and persistence

EngineClient consumes only exact-prefix newline frames, exact fields, fixed
enums/booleans/finite bounded integers, hex operation IDs and the spawned PID.
Unknown fields, raw stderr, malformed records and oversized lines are discarded.
The line buffer is limited to 8192 characters, 16 candidate frames before parsing,
and 131072 total stderr characters inspected per engine. Malformed frames consume
the parse budget too.
RuntimeHost validates again and binds late stderr to its originating engine
attempt/PID. Records use stage filesystem.replace / code FILE_REPLACE_FAILED.
Existing main persistence serializes these into its fixed userData
`diagnostics/runtime.jsonl` and existing app.diagnostics/retry UI. It remains
LOCAL_DIAGNOSTICS_NOT_EVIDENCE with the existing 1 MiB log rollover and 64-event
memory bound. No new renderer, auth, permission, execution or Gate path is added.
Raw stderr is never forwarded. A failed/broken sink may leave no record; logging
availability is not guaranteed and never converts failure into success.

## Verification and native scope

`tests.test_file_diagnostics` has seven portable cases and two actual Windows
readonly/open-handle cases. Fault injection changes attributes only on synthetic
test files, restores them for cleanup, and never retries the failed product call.
Existing target bytes and absence of staged-file leaks are asserted.

`desktop/tests/engine-lifecycle.test.cjs` adds typed relay, malformed/privacy,
buffer/flood, monotonic chronology and old-attempt correlation cases.
`desktop/tests/native_file_diagnostics.cjs` uses explicit
AI_SUPERVISOR_DIAG_PYTHON/BACKEND/OUTPUT paths. Its test-only spawn substitution
runs a fixed synthetic bootstrap denial in the staged Windows runtime; product
code has no injection switch. Real filesystem denial and original startup failure
are retained, a typed record reaches RuntimeHost and a test JSONL sink, and a
separate normal native start succeeds without a file-failure record.

The explicit portable source allowlist has 43 files (previous 42 plus the new
helper). Staged Windows Python 3.13.16 and current JS are tested separately from
the existing installed 04a5c43 build. An existing installer does not gain this
instrumentation until separately rebuilt and installed. Do not label staged
verification as new installed-product validation.

Full T4 NOT_RUN, SELF_INTEGRITY=TAMPERED, Task 373 BLOCKED, Gate DENY, Credential
Isolation NOT_PROVEN, governed Review BLOCKED, product LIVE 0 and Export/Push
BLOCKED remain unchanged. Actual recurrence still needs failure-time actor/handle
or filter evidence; current post-failure attributes and DACL results cannot name
the cause. No automatic adoption/baseline refresh follows this diagnostic work.

UTC values are retained without clamping and may move backward after a system
clock correction. Relay chronology uses collected_monotonic_ms >= monotonic_ms;
metadata remains explicitly POST_FAILURE. This is consistent with the
[Python clock contracts](https://docs.python.org/3.13/library/time.html).
