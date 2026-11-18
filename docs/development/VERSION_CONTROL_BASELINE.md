# Voruvi source baseline — 2026-11-18

This checkpoint captures the current desktop source and its supporting local
backend, tests, assets and development documentation. It is a development
baseline, not a claim that the product is ready for release or all tests pass.

Branch: `codex/voruvi-current-baseline-20261118`.

## Current product

- Free personal app features, English by default with Korean selection.
- Existing Codex/Claude integration, conversations, agent collaboration,
  independent checks and bounded rework, local knowledge and saved methods.
- App-local daily/weekly scheduling of verified saved methods, explicit consent,
  limited attempts, duplicate prevention and cautious restart recovery.
- Earlier personal-tool experiments are preserved as current source. Their
  presence does not imply new Provider, payment or marketplace verification.

Existing data, user profiles, provider authentication, permission settings,
operational stores, generated dependencies, installation packages and test
artifacts remain outside this source checkpoint. No installed app is replaced.
The existing history is retained without reset, rewrite or force update.

## Verification recorded at the checkpoint

Fresh checkpoint checks: schedule unit/integration/security/browser tests
**16 PASS, 0 FAIL/SKIP**; Python local-state tests **12 PASS**. No real Provider
call or external customer-data transfer was performed.

The preceding broad desktop run recorded **970 PASS, 3 FAIL, 1 SKIP** across 974
cases. The three approval-attention test failures reproduce with the pre-schedule
renderer snapshot; they were unresolved at that baseline. The icon-generation SKIP passed in a
separate run after supplying the existing bundled rasterizer. A Python regression
run recorded **119 PASS / 1 intentional POSIX-only SKIP** on Windows. These runs
overlap and must not be added together as distinct test cases.

The later approval-alert test reconciliation, including the current verification
result, is recorded in [APPROVAL_ATTENTION_REGRESSION.md](APPROVAL_ATTENTION_REGRESSION.md).
Its final full desktop run on 2026-11-18 passed **974 tests, 0 FAIL, 0 SKIP**;
the earlier baseline figures above remain historical results.

Isolated native Electron/IPC/SQLite verification completed schedule preview,
consent, pause/resume, due execution, independent checks and restart across 12
language/theme/window/zoom combinations, using synthetic planning and workers.
It does not demonstrate real AI quality, cloud billing or installed-upgrade
success. See the scheduled-repeat plan for the detailed evidence and limits.

The Company bootstrap and harness status commands currently report no active
Company session / missing local goals schema. They were not repaired by creating
an operational session or copying another environment's database.

## Repository handling

The checkpoint begins from detached source HEAD
`04a5c43031ae2b12f01b42e6a68204b60f2d014f`. All current source additions and
meaningful changes are included with explicit path staging; line-ending-only
stat changes are not treated as new features. Ignored runtime data stays ignored.
The default Git text line ending is explicitly LF, retaining the existing binary
rules and per-language policy. This avoids Windows-native Markdown line-ending
ambiguity. Working files are not rewritten during staging; normalization is
checked against the staged text blobs, and binary bytes remain unchanged.

At checkpoint creation no remote destination was configured. The connected
website repository is a different project and must not be used for this desktop
source. Remote upload requires the intended desktop repository URL; local commit
and bundle availability do not imply that a remote backup exists.

Update: the owner subsequently authorized repository creation. On 2026-11-18 the
private destination `https://github.com/hyeongdongE/voruvi-desktop` was created and
the baseline commit `875d4c9ba9dfe5cc8a4080b0a732daf132f5923a` was uploaded to
`main` and `codex/voruvi-current-baseline-20261118`. The latter is the current local
branch and tracks its matching `origin` branch; `main` is the GitHub default.
No public release or deployment was performed.

For future changes, keep one feature or coherent fix per commit, retain test
results and known failures, and avoid staging databases, authentication files,
user documents, generated packages or unrelated project directories.
