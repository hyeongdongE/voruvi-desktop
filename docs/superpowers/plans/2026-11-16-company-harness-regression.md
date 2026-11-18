# Company/Harness knowledge regression repair

> Execute inline in the existing isolated worktree. Use an independent reviewer for resource lifetime, dependency and fail-closed security changes. No implementation delegation or commits.

Goal: resolve the previously measured 19 failure entries and 323 error entries without weakening verification or altering user data/permissions.

Architecture: close owned SQLite connections after their transaction context; keep Linux-only mutation/runner facilities unavailable on unsupported platforms while allowing ordinary imports and read-only CLI operations. Inject the existing deterministic Desktop validators from the Desktop boundary into optional Knowledge instead of making Knowledge depend on Supervisor. Normalize portable paths in actual rule evaluation and fixtures, never normalize evidence bytes away.

Constraints: no Provider requests, network enablement, real profiles, canonical DB changes, permission expansion, primary installation replacement, commit or push. Use disposable fixtures. Existing large dirty worktree preserved.

Review focus: committed/rolled-back transaction behavior, caller-owned connections, missing-lock fail-closed behavior, independent review evidence binding, byte-exact source restoration, no test assertion relaxation or fake PASS/skip.

- [x] Reproduce and fix Knowledge connection lifetime with commit/rollback/read-only regression tests; check session-store leaks separately.
- [x] Make unsupported POSIX dependencies import-safe and fail closed before filesystem mutation; verify Linux security behavior in WSL.
- [x] Restore optional Knowledge/Supervisor dependency isolation using existing verifier functions injected by DesktopEngine; regress reviewed capture and no-validator rejection.
- [x] Fix real Windows path evaluation plus UTF-8/byte-restoration fixture mistakes without relaxing criteria.
- [x] Run the complete knowledge suite in its supported platform allocation, related Company/Harness/SQLite/engineering tests, full Desktop and native reviewed-knowledge regression; independently review final task-owned diffs.

Initial evidence: C:/Dev/.artifacts/voruvi-core-brain-20261116/python-knowledge.txt. Current evidence and before-file snapshots: C:/Dev/.artifacts/voruvi-company-harness-20261116. 317 errors are Windows SQLite cleanup locks, four missing-module errors, two decoding errors. Initial CLI bootstrap fails importing fcntl in promotion.py. No operational session was modified.

## Implementation checkpoint

- Owned Knowledge, Company and session connection contexts commit/roll back then close; initial setup exceptions close too. Manual successful connections keep explicit ownership. Read-only engineering metrics now explicitly close both owned connections, and tests close their own raw SQLite handles. No SQL schema/policy content changed.
- Session Git state ignores only untracked exact `_workspace/harness.db-wal` and `-shm` scratch paths, not the main DB, tracked sidecars or other paths. This prevents connection lifetime from invalidating its own handoff. Actual open/closed handle state and tracked/noncanonical journal regressions passed.
- Existing verifier is injected by DesktopEngine; Knowledge has no Supervisor import. Missing adapter cannot create verified knowledge. Existing independent-review bindings and deterministic proof checks retained.
- Optional fcntl imports and unavailable recovery signals no longer crash passive imports. Unsupported promotion locking, Runner private state, browser QA, Unix transport, bound Markdown reads and managed mutation explicitly refuse before protected work. There is no unisolated or TCP fallback.
- Windows fingerprint Git comes only from the OS-reported Program Files installation, with component reparse rejection, no inherited PATH/Git config and no external hooks/fsmonitor. POSIX fixed executable/environment and fingerprint exclusion tuple retained. The judgement module closure now also protects `harness/verification_contract.py`, already imported by the DB schema; this strengthens protection.
- Real React feature fetch violations were missed on Windows because a slash predicate saw backslash paths. Normalize report/rule paths with `as_posix`. Keep real failure assertions. Test UTF-8 reads, byte-exact source restoration and session bootstrap fixtures are explicit and hermetic; no active session in the user's repository is assumed or created by the corrected fixture.

## Platform and evidence contract

The original `test_knowledge_workspace` module was hidden behind an import error. Once importable, its complete native Windows attempt showed POSIX descriptor/private-auth dependencies. Do not claim it Windows-supported or silently mark it PASS. The existing server/Runner/private-storage design is POSIX-based; no Windows ACL/handle implementation is introduced here.

- Native Windows allocation runs every `test_knowledge*.py` module except that POSIX workspace module, plus explicit no-I/O/no-mutation refusal tests. Artifact runner enumerates every module and records failures/errors/skips: `run_windows_portable_knowledge.py/.json`. Result: 440 PASS, 0 FAIL/ERROR/SKIP (`knowledge-windows-portable.txt`).
- The entire unmodified workspace behavior and all other knowledge tests execute in WSL: 455 PASS, 0 FAIL/ERROR/SKIP (`knowledge-wsl-final.txt`). This includes the portable tests; never sum 440 and 455 as distinct tests.
- Additional actual POSIX managed-storage, workspace, Runner state, promotion closure/fixed-command and recovery capability/fail-closed regressions: 79 PASS (`posix-security-final.txt`).
- Related Windows Desktop Python/engineering/fingerprint regression: 134 PASS (`desktop-python-final.txt`). Session/Company atomicity and lifetime set: 35 PASS (`transactions-final.txt`). These groups overlap other coverage and are not an aggregate total.
- Independent reviewer confirmed no remaining scoped code findings, including source Git selection, current independent-review proof, SQLite lifetime and platform refusal. Relevant narrow tests were also independently run. Follow-up metrics lifetime and judgement-closure fixes received focused regression.

## Desktop final gate

Earlier simultaneous full runs hit browser test deadlines and an asynchronous test setup deadline. The machine reports 22 available CPUs; the default runner permitted excessive independent file processes alongside Chromium/Python work. The task-owned default runner was identified uniquely by exact command arguments and creation time and its process tree stopped; no other process/container was stopped (`interrupted-test-run.json`).

`desktop/package.json` now bounds independent test-file concurrency to 2. No test, assertion, timeout or in-test concurrency/atomicity exercise was removed or relaxed. First formerly timing-out batch UI case then passed in 2.66 seconds. Final bare `npm test`: 875 PASS, 0 FAIL/CANCELLED/SKIP, 814.129 seconds (`desktop-final.txt`). Independent reviewer found no remaining scoped code findings, including the scheduling and final metrics/closure fixes.

Native Windows Electron regression also PASS (`native-final.txt`, `native-reviewed-brain.json`). Real IPC, SQLite and command execution exercised command failure, bounded rework, completed independent review before capture, inclusion in the next normal workflow, restart restoration and no automatic dispatch on restart. Four synthetic worker runs, zero real Provider calls, zero renderer errors. The native test now waits for the knowledge catalog and nonempty graph canvas before capture; the loading placeholder is not accepted as graph evidence. Conversation, expanded agent process and loaded knowledge graph screenshots were opened and visually inspected. This is an isolated actual-Electron run, not an installer/upgrade test or a new build. Build and installation are NOT_RUN.

Reproduction and final results are indexed in `C:/Dev/.artifacts/voruvi-company-harness-20261116/VALIDATION.json`. Historical red/interrupted/platform-incompatible attempts are retained and are not relabeled as passes. Coverage groups overlap and are not summed. Final task-owned diff is relative to before-file snapshots, preserving preexisting changes; new regression fixtures are included in that scoped diff.

Operational caveat: the current canonical working-session DB lacks Harness goals. No goal/session/schema initialization or authority adoption is performed to fabricate an operational state. Tests use disposable databases; source changes are not a claim that a Company goal or actual Provider run exists. HEAD/index and existing dirty changes remain preserved; no commit, push, primary install replacement or Provider call.

## Follow-up: supported-platform discovery

Goal: ordinary unittest discovery must include this module without unsupported-platform errors. Keep every original POSIX assertion and execute it in WSL. Native unsupported facilities get explicit unittest skip reasons, not fabricated PASS; companion denial tests still run on Windows. No runtime permission, authentication or file-isolation policy changes.

Fresh module reproduction: 15 tests, 3 failures and 10 errors. The earlier 1/13 report predates explicit bound-reader refusal: two successful-read assertions now correctly receive no content. Four auth issuance errors and the unauthenticated HTTP 500 are private POSIX-mode incompatibilities; five additional errors are a raw SQLite handle leaked by `auth_witness_fixture`. The remaining four historical errors were unavailable descriptor flags in three Gateway cases and one direct reader. Historical traceback inspection confirms these were not ledger setup locks.

- [x] Pin the fixture-owned SQLite leak with a failing close/commit regression; close the fixture connection after its transaction.
- [x] Mark nine POSIX-dependent workspace methods as POSIX-only: one descriptor reader, three bound-read/freshness cases and five authenticated HTTP cases. Preserve their bodies. Add denial coverage for unavailable bound reads and broad auth permissions. Independent review caught that the edit/deletion case could otherwise falsely pass because all reads are refused on Windows; it must execute in WSL too.
- [x] Run ordinary Windows Knowledge discovery, complete WSL Knowledge discovery and affected auth/web fixture regressions. Record explicit skips separately; no module exclusions/custom green runner. Review the scoped diff independently.
- [x] Document exact platform commands, root-cause inventory, evidence and preservation. No live session initialization, Provider, build, installation or remote access.

Final follow-up evidence (`C:/Dev/.artifacts/voruvi-platform-tests-20261116`):

- Standard Windows full discovery: 458 collected, **449 PASS / 9 explicit SKIP / 0 FAIL / 0 ERROR**, 226.305 seconds (`knowledge-windows-final.txt`). All modules discovered, no ad-hoc exclusion runner.
- The same full discovery in WSL Ubuntu-24.04: **458 PASS / 0 SKIP / 0 FAIL / 0 ERROR**, 211.078 seconds (`knowledge-wsl-final.txt`). All nine Windows-selected-out cases have explicit `ok` entries here, including the unchanged source freshness case.
- Affected real loopback HTTP/auth/verification fixtures in WSL: **96 PASS / 0 SKIP / 0 FAIL / 0 ERROR**, 147.320 seconds (`auth-web-wsl-final.txt`). These overlap coverage; no additive total.
- Narrow Windows workspace/platform group: 30 collected, **21 PASS / 9 SKIP / 0 FAIL / 0 ERROR**. The fixture close assertion was observed failing before its fix and passing after. Broad-mode auth refusal and unavailable-reader no-content/no-I/O checks execute on both OSes.
- Independent read-only review found and resolved one false freshness PASS, then signed off with no remaining scoped findings. All 15 original workspace test bodies are AST-identical (`original-test-body-preservation.json`). No production source or security policy changed; the task owns three test files and two documentation files.
- `VALIDATION.json` records exact skipped IDs/reasons, matching WSL execution, counts, log/source hashes and Git checks. Prior 8-skip run is retained as `knowledge-windows-before-review.txt`, not substituted for the final run.
- Existing data, permission policy, primary installation and dirty changes preserved; HEAD and index unchanged. Zero real Provider calls. No build/install, public network exposure, goal/session creation, commit or push. Startup still reports no active operational Company session / no Harness goals table; no canonical state was initialized to manufacture success.
