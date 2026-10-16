# GitHub migration / Windows preparation — current decision record

2026-10-16, starting Company state581. **PREPARATION PARTIAL / PUSH BLOCKED**.
Same AI Company monorepo; no Supervisor split, new backend or new DB. No commit,
staging, untracking, history rewrite, remote creation/change, upload or deployment.

## Ownership and current environment

| Boundary | Intended owner | What a clone restores |
|---|---|---|
| Source, tests, reviewed design and source history | Approved Private GitHub repository | Only committed reviewed source at the selected commit |
| Main editor/client | Windows11 + VS Code; first Remote SSH | Not installed/tested by this Ubuntu session |
| Independent local Linux development | Separate WSL2 Ubuntu checkout/session | Source only, never the server's canonical DB/auth/Evidence |
| Canonical runtime | Existing Ubuntu / Company/Harness stores | NOT restored by Git clone |
| Worker996/systemd/Bubblewrap/root CLI/native isolation | Existing Ubuntu administrative environment | NOT installed by clone, PR merge or pip/npm install |
| Customer source/Knowledge, Company Vault, credentials, LKG/receipts | Existing scoped private stores / approved encrypted backup | MUST NOT be silently copied to Windows or GitHub |

The existing origin points to a GitHub repository; a read-only GitHub metadata
request confirmed **visibility=private**. No remote code was uploaded/read for
this check. Privacy is not clearance to upload runtime state. Local origin/master
also contains a cached historical DB entry; this is not a fresh remote-content
audit. No push or force update is authorized by this document.

## Latest actual Worker evidence — preserve its scope

Administrator/user reports successful canonical development TEST at
`/run/ai-canonical-worker-l83uwsm2`. Root result is0600/9278bytes, metadata observed
but raw contents not readable by DEV1001. The separately readable Fixture trace:

`/run/ai-canonical-worker-l83uwsm2/fixture-results/uid996-97227f7814c14d52ab1d01f16bf51e5a/trace.json`

SHA256 `974fca2589f1c3c795e380c725090d689be918daefebc67ce349ceff911219fb`.
It records disposable Task1/Contractv1, Claim ec_6a70add76e5a43f2b9ab726d5d6406a9,
Unit u0001-a1-6b3e7241, Run1, Context kctx_441a955cbf9c4632870223a16b92da01,
Worker996/GID988, verified cleanup, three pidfd exits, cgroup REMOVED and GateDENY.
This readable1001-owned copy is corroborating Fixture evidence, not an independent
replacement for authenticating the Root record. Earlier FAIL/UNKNOWN remain.
The success is one disposable canonical DEV TEST, not LIVE, independent Review,
trusted product delivery, production Launcher activation, full-six or T4 PASS.
full_six_case_verdict remains NOT_REEVALUATED; actual AI0.

## Audit method and limitations

`python development/migration_audit.py` is a local read-only Git inventory and
redacted heuristic preflight, NOT another product Gate or a certified secret
scanner. It reuses Knowledge schema secret patterns, adds modern key/URL checks,
scans current tracked/untracked candidates, staged blobs, ALL locally reachable
branch/tag/remote-ref history, commit and annotated-tag messages. UTF16 and ASCII
material in SQLite/binary blobs are checked. File/commit/rule/line or byte offset
are reported; matched values/source excerpts are never emitted.

Parent/leaf links and hardlinks are not followed into a Vault. Ignored caches,
auth and runtime data are inventoried by path only, not opened. Oversize files,
opaque binary metadata, compressed/encoded contents, live credential validity,
remote-only refs, LFS payloads and submodule contents are not certified. Gitleaks/
TruffleHog/detect-secrets were not installed; no external credential check ran.
Coverage gaps and candidates block clearance. An exit1 BLOCKED report is expected
and is not a failed security test. Reports are private under
`_workspace/github-migration/audit-<uuid>/audit.json`, not GitHub artifacts.

Initial inventory before ignore changes: tracked255 / untracked848 / ignored69259.
History: **32 commits,362 unique history/index blobs,8,909,517 blob bytes**.
Counts after preparation vary with new docs/cache/report files; use the latest
unique audit record in STATUS. Repeated per-commit reasons are not distinct bugs.

## Confirmed blockers and review groups

| File/group | Exact evidence | Risk / action |
|---|---|---|
| `_workspace/harness.db` | Currently tracked+indexed; eight historical SQLite blobs, first change1eb6107f62245c29ef4b366f18617302751e62a8; present at HEADff3dd596b5b8f2d1996a906965ea02c2642c2a5c | CONFIRMED runtime data, not source. Preserve on Ubuntu; separately approve consistent private backup and sanitized migration history |
| Same DB in cached origin/master | local tree entry d5058d5f21c5e542eb7bd40352f37ef0f426d441 | Existing remote privacy alone does not solve historical data exposure; inspect access/retention before remediation |
| `company/snapshot.json`, `memory/`, operational evolution records | Current index/history retain operational snapshots and knowledge refs | Scope/content review; don't invent a fresh local runtime by cloning old state |
| `projects/`, `products/` | Project config and customer/sample applications mixed in monorepo | Establish ownership and permitted source subset; do not delete, move or blindly upload customer source |
| Secret-pattern candidates in tests and code | Redacted report includes paths, Git blob IDs, commits and lines | Candidate != verified active credential. Inspect locally; synthetic redaction/guard fixtures must remain. Never exclude all tests or delete tests to clear a scanner |
| `.mcp.json`, machine-specific settings/paths | Shared source/config or operational path references | Review environment assumptions/PII; no protected MCP/auth configuration was rewritten |
| Images/fonts/vendor assets | Opaque binary review markers | Preserve brand/licensing; inspect metadata/ownership. A marker is not proof of a secret |
| Oversize current tracked DB | Content read bound exceeded | NOT fully secret-scanned; already blocked/excluded as runtime. No fake clean result |

If a real credential is confirmed, stop upload and revoke/rotate it through its
owner; deletion/ignore alone is insufficient. Do not print it or validate it by
making unauthorized API calls. Remediation must retain a local audit mapping.

## Upload candidate scope — not a blanket authorization

Candidate first-party modules include company/,harness/,supervisor/,registry/,
knowledge/ SOURCE CODE,context_efficiency/,company_session/,web_control_plane/,
engineering_quality/,evaluation/, tests and deployment SOURCE/instructions.
Reviewed brand assets, manifests, package locks, AGENTS and architecture/API/
design docs can accompany them. License notices must remain. The audit's candidate
list is NOT an approved export manifest and does not clear content findings.

Exclude canonical DB/WAL/SHM/journals, `_workspace`, Vault/Raw Knowledge, memory,
customer/operational data, operator/Provider credentials, `.env`, SSH private keys,
cert/key material, raw screenshots/logs/Evidence, LKG/approval receipts, Root
bundles, caches,node_modules,compiled packages and build outputs. A curated
sanitized synthetic fixture may be reviewed separately; do not upload real
Evidence merely because its file extension is JSON or Markdown.

`.gitignore` now removes the old DB exception and covers these local categories;
`.gitattributes` keeps source LF and binary assets binary. No renormalize occurred.
**Already tracked files and historical blobs remain tracked/present.** No `git rm
--cached`, unstaging, commit or history rewrite was performed. Existing dirty and
staged implementation changes remain intact. Source/bootstrap ownership is not
changed by an ignore rule: canonical DB truth remains the existing Ubuntu stores.

The backend uses existing CLI arguments/settings; no `.env` loader is implemented
or required by this prep. Do not add a misleading environment template with
unimplemented variables. Local credential config is excluded; Source examples
still require content scanning, never actual secrets.

## Backup / recovery plan — NOT executed

Before separately approved migration/remediation, the operator must choose an
encrypted backup destination/key custody/retention and test restore in an
independent non-production environment. Do not put the decryption key beside
the archive or in Git. An encrypted archive is still not suitable source content.

1. Preserve original `.git`, working tree AND staged/untracked changes privately.
   A Git bundle alone misses uncommitted files, runtime and external stores.
2. Capture Company/Harness/auth/Knowledge Ledger SQLite with the supported SQLite
   backup mechanism under a consistent application checkpoint/write policy. Do
   not copy only a live `.db` while ignoring its WAL. Do not stop services here.
3. Inventory the Gateway-managed Company Vault (`/srv/ai-company/brain/wiki`
   directory exists; no Vault notes were read directly), separately scoped
   customer Managed Knowledge and source workspaces; preserve permissions and
   version/provenance. Back up via existing authorized boundaries, not a new engine.
4. `/run` is volatile: administrator archives original FAIL/UNKNOWN/PASS and
   Frozen-source hashes privately before reboot. No raw Root result was copied
   into Git or made world-readable by this work.
5. Capture service/timer definitions, UID/GID/account/permission inventories,
   native CLI version/hash manifests and restore instructions separately. User
   and Root credentials are not automatically transferable or cloned.
6. A restore must NOT overwrite live DBs, replay approvals, adopt changed source,
   set SELF_INTEGRITY OK or bypass Gate. Review/auth/source freshness must be
   re-established normally; old Evidence remains historical, not manufactured.

No backup, DB migration/restore, OS install, service change or credential transfer
was executed. Tool choice, external storage/fees and any downtime need approval.

## Branch/PR/CI and Windows

[Windows guide](../development/WINDOWS.md): A Remote SSH can start with the
existing environment now; B WSL setup is documented but a clean clone remains
BLOCKED. Never share the canonical DB or reuse its session ID in WSL. Separate
clones use separate branches, one writer per worktree, reviewed PRs and no forced
updates/automatic server pull. No branch protection settings were changed.

[Portable CI proposal](../development/portable-ci.yml.example) is intentionally
NOT in `.github/workflows` and NOT active. It needs clean history, Actions billing
approval and reviewed immutable action SHAs (official tag lookup unavailable;
no SHA was fabricated). Python/Node commands are run locally; Chromium, Windows,
WSL, external CI, Root996 rerun and T4 are NOT_RUN in this migration task. No
Root/DB/Vault/Provider secrets or raw evidence may be sent to a CI runner.
PR approval/CI cannot authorize TrustRoot adoption or grant Gate VERIFIED.

## Required single migration decision before upload

Current constraints prohibit history rewriting AND uploading runtime history;
therefore no safe push command exists yet. `.gitignore`, removing a HEAD file,
new branch names or Private visibility do NOT remove ancestral DB blobs.

Approve a remediation method and destination explicitly:

- Preserve the original Ubuntu repository/runtime/evidence unchanged; sanitize
  history ONLY in a separate migration copy, retain old→new commit mapping and
  a private original backup; OR explicitly authorize a source-only new-history
  snapshot of the SAME monorepo (not a new application).
- Either choice changes published history identity and needs an approved target
  Private repository/ref and source manifest. Existing source/provenance refs
  must not be rewritten in canonical DBs to pretend old and new commits match.
  Do not force-push the current origin or create a new remote without approval.
- Resolve secret candidates/content ownership/gaps, rerun a maintained scanner
  and manual review against the EXACT final index/commit/history, verify Private
  visibility, and then obtain approval for the exact upload. Only then prepare
  complete upload commands. No executable push command is supplied while BLOCKED.

This work did NOT stage/commit/untrack/rewrite/create/push or change runtime
authority. SELF_INTEGRITY TAMPERED, Task373 BLOCKED, Credential Isolation
NOT_PROVEN, independent Review/LIVE blocked and full-six NOT_REEVALUATED remain.

## Canonical preparation record

Preparation Evidence `ev_6a73e84b70cb4c1faab10a14094ad25b` is PARTIAL, not
upload authorization. Its artifact is
`docs/evidence/github-migration-preparation-20261016-state581.json`, SHA-256
`0505f771c9fd60d06235d9d167d8e756881cedf77526bb57328a5c5a4a14cc4a`.
Checkpoint `cp_f0b672c8b0834cefb5174f727297a92b` records completion of safe
preparation at state583. Subsequent documentation/session records are not a
new frozen publication snapshot; final export must be rescanned independently.

## Primary documentation consulted

- [GitHub: removing sensitive data](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository)
- [GitHub: Actions secure use](https://docs.github.com/en/actions/reference/security/secure-use)
- [VS Code Remote SSH](https://code.visualstudio.com/docs/remote/ssh)
- [VS Code WSL](https://code.visualstudio.com/docs/remote/wsl)
- [Microsoft WSL install](https://learn.microsoft.com/en-us/windows/wsl/install)
- [OpenAI Docs: Codex IDE](https://learn.chatgpt.com/docs/codex/ide)
