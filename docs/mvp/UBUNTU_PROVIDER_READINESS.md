# Ubuntu Server Provider readiness — 2026-10-16

Scope: current `/srv/ai-company/repo` on Ubuntu 24.04.4 LTS x86_64, account
`aicompany` UID1001. No extra host/VM/Windows/WSL/Tailscale setup. Actual customer
LIVE readiness remains **BLOCKED**, not fixed by connecting an installed CLI.
Current test/Evidence results: [STATUS](STATUS.md). Product/cost authority:
[CUSTOMER_OWNED_PROVIDERS](CUSTOMER_OWNED_PROVIDERS.md).

## Current: OS installed, dedicated-UID Launcher execution still pending

The following older sections are historical. Current actual Worker is
aicompany-worker UID996/GID988, private group/nologin/home0700. Root Claude2.1.284
bytes and full44-file Codex0.160.1 version/layout/bytes/modes/ancestors were
revalidated against pinned staging without executing a vendor client. Do not
repeat OS installation. Administrator reported B success and C access/version
subtest success, while C OVERALL exit1 stays preserved. Harvest's 11:43:08–11:43:11
successful timer oneshot explains the identity change, not a retroactive C PASS.
Original before.json/Evidence are not modified. Source/runtime/Group metadata
is not an independent execution or credential-isolation proof.

See [WORKER_LAUNCHER_VALIDATION.md](WORKER_LAUNCHER_VALIDATION.md) for exact
observations, read-only Dispatcher cause, robust service comparison and one-time
administrator TEST command. Codex remains UID1001/CapEff0; fixed production
Launcher and Worker user bus are absent. No sudo retry, policy grant or service
activation occurs. Actual UID996 resource/timeout/cgroup descendant tests are
NOT_RUN until that administrator executes the finite existing-sandbox TEST.
Canonical Claim/Contract/Context E2E and production Launcher remain unproven;
DEV UID1001 tests do not substitute for them. SELF_INTEGRITY remains TAMPERED,
Task373 BLOCKED, Review/adoption/Provider LIVE remain blocked. No customer auth,
vendor AI invocation or API fallback is authorized by installing these files.

## OS preparation authorization / execution record — 2026-10-16

Founder explicitly authorized private Worker account/home, restricted workspace,
separate trusted native CLI installation and TEST-only boundary validation.
This is **not** permission for AI calls, auth copying/login, launcher activation,
services, protected adoption/baseline changes or Task373 unlock.
Start canonical state563/checkpoint cp_25ba90f31cf841af8108d72811ab9698.

Pre-change audit: aicompany UID/GID1001 (users/aicompany), no dedicated Worker,
root-owned `/usr/local/{bin,...}` not writable. `sudo -n -l` returned exit1:
`sudo: a password is required`. This process cannot create an OS user or install
root-owned files. Do not search credentials, use aiworker's sessions, change
sudoers or request password input. Root steps remain administrator-action blocked.

### Approved safe directory preparation (checked absent before execution)

Commands, exact targets and expected owner/mode:

```sh
mkdir --mode=0711 /srv/ai-company/worker-runs
mkdir --mode=0700 /srv/ai-company/repo/_workspace/worker-isolation
mkdir --mode=0700 /srv/ai-company/repo/_workspace/worker-isolation/workspaces /srv/ai-company/repo/_workspace/worker-isolation/launches
```

Only these new directories are created, owned by current trusted UID/GID1001.
Existing ancestor symlinks, ownership and permissions are checked first; an
unexpected existing target stops creation rather than being chmod/chowned.
Worker cannot create children in0711 trusted root or traverse0700 metadata.
No per-execution ownership transfer, DB or source modification follows.
Rollback is limited to `rmdir` of these exact new directories **only while
empty**, deepest first, after confirming no execution references. Preserve any
nonempty workspace/metadata; no recursive removal or account/home deletion.
Actual execution/validation results are recorded in STATUS and the new report.

### Root-only steps (not executable by this session)

No account or root-native installation is represented as completed.
`deploy/authority/prepare_worker_os.py` is a finite manual maintenance tool,
not an execution service/launcher/Authority path. Default invocation is read-only
PLAN_ONLY; --apply checks actual root before reading/installing anything. It
accepts only pinned public Claude bytes and a pinned complete native Codex
archive; no arbitrary shell/executable/target API or credential import.
Existing mismatched account/group/home/installations are refused, not repaired.
It creates the absent system account/private primary group with locked default
password/no login shell (`/usr/sbin/nologin`), no supplementary groups, home0700.
No sudoers, systemd registration, service control, login or Provider invocation.

Install roots are **versioned native layouts**, not `/usr/local/bin` wrappers:

- `/usr/local/lib/ai-supervisor/providers/claude/2.1.284/claude`
- `/usr/local/lib/ai-supervisor/providers/codex/0.160.1/` including bin/codex,
  bin/codex-code-mode-host, rg/bwrap/resource libraries, package metadata/licenses.

Directories are root:root0755; native executable members0555 and non-executable
members0444, no blanket755. Version dir stays0700 until complete. Existing
different/partial versions are not overwritten. No global PATH/symlink/npm or
operator CLI changes. Existing staged launcher/preflight/probe read the same
fixed versioned native paths; they remain **uninstalled/unactivated/unadopted**.
Updates need an independently verified new pinned version and reviewed source
path/config; a Worker cannot overwrite these files/parents or select its own PATH.
Source directory preparation/distribution verification do not satisfy actual
Worker-UID, resource/cgroup/descendant or governed execution tests.

### Public artifact verification actually performed

Private staging: `_workspace/mvp-runner-validation/os-prep-20261016-tuJwNcFj/`.
No vendor binary was executed this turn.

- Claude2.1.284: official `downloads.claude.ai` key and manifest/signature,
  fingerprint **31DDDE24DDFAB679F42D7BD2BAA929FF1A7ECACE**, GPG VALIDSIG PASS.
  Temporary GPG home only; no operator keyring change. Manifest linux-x64 SHA
  **5cd90aabd83f8a15136c35aa37bb1d92b348993573316643dc3fe4e04afbf88f**
  matches existing public native binary and separate staged0555 copy (243059896
  bytes). Only public executable bytes copied; no auth/config/home data.
- Official Codex installer URL redirects to `releases.openai.com/codex/install.sh`.
  Script was downloaded/read only, **not executed** (it can update native state,
  profiles and optionally start Codex, so blindly piping it to root is excluded).
  The first fetch without following the redirect yielded an empty file; retained
  as audit, then HTTPS-only redirect follow obtained the actual34564-byte script.
- Pinned release metadata `releases.openai.com/codex/releases/0.160.1/release.json`
  and full native musl x64 package. Archive160785122 bytes, SHA
  **340801565906a7028f6baaa9ab6853addaef221f0016a1417a7c1ffdd96c21f0**
  matches official TLS release digest/checksum list. The54-member layout has44
  regular files and no link members, and native ELF entry, helper binaries and
  resources stay together. This is not the mutable operator npm JS launcher.
  Checksum list/signature-bundle artifact digests also match release metadata.
  **Sigstore signature verification NOT_RUN**: no sigstore/cosign verifier is
  installed. TLS-origin/digest validation is not falsely labelled Sigstore proof.
  The prep tool pins these validated bytes; no claim that root ownership alone
  proves publisher authenticity or commercial/auth/usage entitlement.

### Exact administrator action (already scope-authorized; not performed)

**Current copy/paste procedure supersedes the older --probe example below:**
[WORKER_OS_ADMIN_COMMANDS.md](WORKER_OS_ADMIN_COMMANDS.md). It provides independent
A/B/C blocks, prints the entire fixed-hash source, copies both code and pinned
public inputs into a root-private snapshot before execution, records unchanged
services/operator installations, and checks actual Worker access using inline
code rather than mutable repository imports. The old example is retained only
as prior preparation history; do not execute it. No administrator command has
been run by Codex. Codex Sigstore verification remains NOT_RUN, not signature PASS.

Review the finite preparation source and distribution evidence. Frozen source
SHA256: **b5c9f46407daf837d7c8a5c066aebae18deeecff84f714c54cd61f711d349b75**.
The following is one manual administrator operation; **do not run it from the
AI session or provide a password to the model**. Copy to a private root-owned
file, check its exact frozen hash before Python executes it, then apply only
this approved preparation. Existing different private script refuses overwrite.

```sh
sudo /bin/sh -eu -c '
if test ! -e /root/aicompany-os-prep-b5c9f46407da.py && test ! -L /root/aicompany-os-prep-b5c9f46407da.py; then
  /usr/bin/install -o root -g root -m 0700 /srv/ai-company/repo/deploy/authority/prepare_worker_os.py /root/aicompany-os-prep-b5c9f46407da.py
fi
printf "%s\n" "b5c9f46407daf837d7c8a5c066aebae18deeecff84f714c54cd61f711d349b75  /root/aicompany-os-prep-b5c9f46407da.py" | /usr/bin/sha256sum --check --status
/usr/bin/python3 -I /root/aicompany-os-prep-b5c9f46407da.py --apply --probe --bundle /srv/ai-company/repo/_workspace/mvp-runner-validation/os-prep-20261016-tuJwNcFj
'
```

Exact account creation if absent:
`/usr/sbin/useradd --system --user-group --no-create-home --home-dir /home/aicompany-worker --shell /usr/sbin/nologin aicompany-worker`.
The new home gets empty private tmp/cache/config/data directories before its
ownership is transferred; no skeleton/auth/config contents are copied. Expected
new CLI payload size is689814717 bytes plus directory metadata; staged public
archive/copy storage is separate. The tool never calls sudo/login itself.
`--probe` runs the **existing** access-only
probe as the actual new UID with empty credential environment, cwd/, temporary
canary in its private home, canonical/state/human-auth/vendor-file permission
checks. It does not execute a native Provider or project Task. Probe FAIL returns
nonzero and preserves state for diagnosis. Resource/cgroup/host-tmp/network,
service control, Task/Context lease and independent Review stay NOT_RUN/BLOCKED;
a filesystem PASS is not Launcher verification or final Gate readiness.

Rollback: no automatic deletion. Keep the new account inactive/nologin and do
not route work to it. Retain home, prepared public versions and audit until
explicit inventory/recovery. An incomplete version is inaccessible/denied for
future prep; inspect it instead of forcing overwrite. Never delete an existing
account/home, operator CLI, DB, Vault or evidence. The four empty directories
created by this session may be rmdir'd only under the earlier exact-target rule.

### Credential-UID boundary

The old staged launcher sets HOME to the Worker home. If a Provider login file
is stored there, arbitrary code under the **same UID** could read it (0700/0600
does not separate same-UID processes). Therefore **do not provision customer
auth in this preparation account/home by default**. All customer auth stays
absent. Future original Provider direct-auth process and untrusted project-tool
execution need separately enforced filesystem/process/credential visibility,
with network policy and actual adversarial tests. Tool flags, Git worktrees and
one private home are not that proof. No new account/auth platform is created to
hide this gap; actual Provider execution remains BLOCKED.
Proposed verification path, not implemented auth architecture: reuse original
customer-direct-auth native client and the existing untrusted tool Runner, but
separate their UID/filesystem/process/credential visibility for **all** customer
code, hooks and tools. Check what the official client can actually enforce;
if any code inherits the auth process's readable credential files, keep LIVE
blocked. Do not introduce token brokerage, remove original auth methods, copy
operator sessions or assume tool allowlists/worktrees solve the boundary.

## Dedicated Worker audit / bounded preparation — 2026-10-16

**PARTIAL; no OS installation, cutover or LIVE call.** Current scope is preparation
under the existing Worker foundation, not a new Worker platform. Root-owned
launcher source is staged; its existence does not establish an active route.

| Boundary | Observed now | Consequence |
|---|---|---|
| Trusted operator | aicompany UID/GID1001, groups aicompany/users | Owns canonical source/state. Its prior Claude login is not a Worker/customer grant |
| Dedicated Worker | aicompany-worker absent | Actual UID/GID/groups/cross-UID access and execution NOT_RUN; do not fabricate a Worker identity |
| Existing aiworker | UID/GID1000; adm, sudo, docker, lxd plus ordinary groups | Rejected as a substitute; no group changes performed |
| Canonical paths | repo775; _workspace700; company.db644; harness.db664; web_operator_auth.db600; owner/group1001 | Metadata only, no credential contents. Parent traversal matters; ACL/socket/capability and actual Worker access proof still required |
| Runtime | /srv/ai-company/worker-runs and private worker-isolation metadata absent; /usr/local/libexec/aicompany-worker-launch absent | No approved dedicated runtime/launcher installed; no service/sudoers change |
| Fixed client paths | /usr/local/bin/claude and /usr/local/bin/codex absent | No trusted Worker CLI installation/authentication |

### Exact Codex rejection, not a blanket chmod fix

Operator entry `/home/aicompany/.local/bin/codex` is a symlink; its final target
is `.../.local/lib/node_modules/@openai/codex/bin/codex.js`, owner/group1001,
**775**. `prepare_customer_local` rejects the resolved executable's `mode & 022`.
The symlink's own777 is not the cause. Package metadata reports **0.160.1**;
this turn did not execute the rejected CLI or probe its auth. The inspected JS
launcher resolves the optional `@openai/codex-linux-x64` distribution (fallback
vendor directory); its installed native `vendor/x86_64-unknown-linux-musl/bin/codex`
is also owner/group1001, **775**. Hashing/chmodding only the JS is insufficient.
Its installation parents are owner/group1001 mode775 and operator home is750.
The JS relies on Node and further executable bytes; it is not the fixed native
binary expected by the staged root launcher. Official npm update/install and
the [official CLI installation](https://learn.chatgpt.com/docs/cli/reference)
do not prove this mutable tree is safe for a separate Worker.

Claude's versioned2.1.284 native leaf is755 but its installation parents are also
operator-owned775/home750. No chmod/reinstall/delete/update, operator auth copy,
vendor signature claim or Worker-auth claim occurred. Current new diagnosis is
**metadata only / AUTH NOT_PROBED**; previous operator version/help/status evidence
is retained as historical observations, not new Worker evidence.

### Existing launcher gaps and targeted fixes

Read actual `worker_launcher_entry`, `launch_client`, `worker_workspace`,
`IsolatedWorkerAdapter`, Dispatcher and Workspace code. The fixed launcher
validates trusted Task/Unit/source/workspace and immutable fixed executable,
drops groups/GID/UID and issues root-owned one-use start/terminal receipts.
However, current launch request does **not** prove an active canonical
ExecutionClaim lease plus approved customer Contract/Context/Knowledge currentness.
The request timeout field is not resource enforcement by the root launcher.
The trusted launch client has output/wall-time/process-group bounds, **not**
proven cross-UID teardown of escaped/setsid descendants, resource containment,
revocation or crash recovery. Default Dispatcher/production remains LEGACY.
Do not install this staged launcher as if these gaps were solved.

Safe source fixes this turn reuse existing components:

- Isolated Adapter checks start receipt launch/workspace/Task/Unit/source/provider/
  Worker UID/PID/start key before the assignment callback, and exact terminal
  launch/returncode afterwards. Client root-ownership checks remain required.
  Receipt identity is **not** retroactive Claim/Context authorization.
- Claude reuses its existing terminal parser, rejects malformed/empty/error
  output; Codex needs current structured message/thread/completion without
  failure, missing/reordered/contradictory terminal or malformed output.
  Exit0 or arbitrary prose cannot become successful execution. Rejected raw
  Provider output is not copied into error logs. Success still is not Review/Gate.
- An affected existing test exposed trusted Git fingerprinting of the Worker
  clone. Isolated freshness now reuses the existing bounded no-follow scanner,
  hashes actual bytes/modes and labels its distinct identity type. Missing
  isolated binding fails, not fallback. LEGACY fingerprints remain unchanged.
- Existing execution inventory follows Codex `_run_once` and shared bounded
  native subprocess. **23 sites, 9 unresolved** (the original8 Harness routes
  plus1 shared transport requiring caller isolation). Nothing certified PASS.
- Existing preflight `--provider-readiness` observes fixed identities/path
  metadata only. No processes/auth/inference/credential reads, account changes,
  full binary hashing or launch grants. Operator-only existing Runner GUI/API
  gets allowlisted states, no server paths/UID/groups; other customers get no
  server diagnosis. Customer device observations remain separate/untrusted.

### Explicit administrator approval request (not yet executed)

Request **staged OS preparation only**, not activation or subscription use:

1. Create the absent `aicompany-worker` account with its own private primary
   group/home `/home/aicompany-worker`0700, no sudo/adm/docker/lxd/aicompany groups,
   privileged sockets or human credentials. Record actual assigned UID/GID;
   don't reuse aiworker or copy `.claude`/`.codex`/operator sessions.
2. Create `/srv/ai-company/worker-runs` as trusted-owned0711 and private trusted
   `_workspace/worker-isolation/{workspaces,launches}`0700. Only a prepared
   per-execution workspace can later be transferred to Worker. Existing repo,
   DB and user home permissions are not broadened.
3. Install separately version-pinned **unmodified official native** CLI bytes
   into root-owned, non-Worker-writable `/usr/local/bin/{claude,codex}` with
   root-owned immutable parents; verify distribution evidence first. Do not
   replace/delete the operator installation. Claude offers
   [signed manifests for Linux](https://code.claude.com/docs/en/setup);
   that verification was **not performed** here. No vendor authenticity assumed.

Impact: new unprivileged account/private directories/fixed CLI installations;
administrator privilege and release download required. No AI request, paid
usage, credentials transfer, service restart or protected baseline change.
**Do not install sudoers/root launcher or switch production in this preparation
step.** Those wait for current Claim/Context admission, enforced OS limits and
child containment/recovery, actual cross-UID tests and existing adoption checks.
No administrator action was requested through an automated approval tool.
Rollback preparation must not remove retained source/workspace/metadata,
credential homes or audit history. No source reset or operator installation
replacement is part of the proposal; disable future launch admission first,
then inventory and separately authorize any later removal. Nothing was deleted.

### First LIVE trial proposal — blocked prerequisites, not executable approval

Proposed first tool is original **Claude Code**, because Codex commercial client
eligibility remains unverified. Exact model/native version, new TEST Task and
approved Contract/Commit must be selected and frozen after Worker preparation;
**not selected/approved now**, and blocked Task373 is not the trial Task.
Intended scope: one read-only task on a disposable TEST snapshot, selected
Knowledge IDs/versions/hashes with Raw consent and no whole Vault/company DB/
personal credentials. One native invocation, no automatic retry/API fallback,
bounded stdin/output, proposed wall limit30s and one turn. Limits do not guarantee
a subscription/token/dollar ceiling or instantaneous cancel. Actual enforceable
OS and provider permissions, model and additional-credit settings must be
verified before proposing consent. Source/data leaving this server and possible
end-user subscription usage/extra charges require separate explicit consent.

After direct customer login **in the Worker environment**, record current auth
method/expiry without collecting tokens. Abort on changed Contract/Commit/
Knowledge/permissions, timeout, revoke, malformed output or missing provenance;
if teardown cannot be established leave UNKNOWN and do not replay/settle as free.
Success needs canonical Claim/Unit/RuntimeAssignment, actual context delivery,
bounded structured result and exact immutable Evidence; trusted Test/independent
Review/Gate remain separate. Improvement remains NOT_MEASURED.

Official terms checked again: original Claude hosting is conditional on
[commercial terms, unmodified binary and direct end-user authentication/billing](https://code.claude.com/docs/en/legal-and-compliance).
[App-server auth is not for commercial/hosted products](https://learn.chatgpt.com/docs/app-server);
[commercial SIWC plan use requires eligibility](https://developers.openai.com/siwc/quickstart).
Neither installed personal CLI nor this draft grants eligibility or spend.
Internal maintenance Review funding/protected adoption are independent blockers.

Current test counts/failures, fresh TAMPERED/Task373 state and immutable PARTIAL
report/checkpoint are in STATUS. Dedicated-UID E2E, original Provider LIVE,
customer auth, final VERIFIED and full T4 are **NOT_RUN/BLOCKED**.

## Installed clients and permitted observations

| Client | Actual observation | Readiness limit |
|---|---|---|
| Claude Code | `/home/aicompany/.local/bin/claude` → `/home/aicompany/.local/share/claude/versions/2.1.284`; `--version`: 2.1.284; mode755 | Native executable hash observed, vendor signed manifest NOT_VERIFIED |
| Codex | `/home/aicompany/.local/bin/codex` → `/home/aicompany/.local/lib/node_modules/@openai/codex/bin/codex.js`; `--version`: codex-cli 0.160.1; launcher mode775 | Existing preparation guard **denies group-writable executable**. JS launcher hash is not native distribution proof. No chmod/reinstall performed |

Existing bounded I/O ran `--version`/`--help`, Claude `auth --help`/`auth status
--help`, Codex `exec --help`/`login --help`/`app-server --help` from temporary cwd.
No prompt, inference, login/logout, account switch, app-server listener or update.
Claude native status command returned only allowlisted observation
`AUTHENTICATED_REPORTED / claude.ai` for **this operator account**, not a customer
or Worker grant. Raw native auth output, email/config/account identity and tokens
were not printed/stored. No credential files were opened by our code. Codex's
safe diagnostic refused mode775, so native account status is **NOT_PROBED**;
no fallback around the guard. No user credentials were copied to any Worker.

Local help confirms Claude stdin print/stream-json/verbose/tool restrictions and
JSON auth-status; Codex exec stdin/JSONL/output schema, ignore-user-config,
sandbox and app-server stdio options. Do not run print/exec merely to test a flag.
The official CLI auth/installation and commercial product eligibility differ.

Official current references: [Claude CLI](https://code.claude.com/docs/en/cli-reference),
[headless/stdin/streaming](https://code.claude.com/docs/en/headless),
[native hosting and direct user auth conditions](https://code.claude.com/docs/en/legal-and-compliance),
[Codex CLI](https://learn.chatgpt.com/docs/cli/reference),
[App Server/auth scope](https://learn.chatgpt.com/docs/app-server),
[commercial SIWC eligibility](https://developers.openai.com/siwc/quickstart).
Claude original hosting is conditional on terms, unmodified native client and
end-user direct auth/billing; no own Claude.ai login/token brokerage is allowed.
Codex personal CLI auth is not a commercial app-server grant; this product's
commercial client eligibility remains NOT_VERIFIED/BLOCKED. No OAuth/client or
unapproved API fallback was implemented.

## Actual execution boundary and missing link

Existing GUI/authenticated request → exact Task/approved Contract → Dispatcher/
Claim/Unit → Gateway/Context → registered Runner → **deterministic profile** →
Test/Evidence/Gate is real. Profile allows Provider=None, network=false and only
the approved immutable TEST source. It does not currently launch customer AI.
The Agent Provider route has existing Adapter/RuntimeAssignment/Review handling,
but it is **not** an approved customer Provider profile for the native Runner.

- `harness.verification_sandbox`: actual readiness PASS for Linux namespaces and
  delegated systemd cgroup. Source/Context read-only, no Company DB/home/Vault,
  no network/provider credentials/vendor CLI mounts; 30s/256MiB/16pids/CPU50%/
  bounded output. This safe Python profile cannot log in to/invoke real AI.
- Existing `IsolatedWorkerAdapter` and fixed launcher/workspace boundary were
  inspected. `/usr/local/libexec/aicompany-worker-launch` and dedicated
  `aicompany-worker` are **absent**. Production stays LEGACY, Worker Isolation
  DEFERRED. `aiworker` is not the dedicated Worker per the existing foundation.
  No account/launcher/ACL/service was created or changed. No root Provider run.
- Current ordinary account has canonical repository/store access. Its native
  login cannot be used to satisfy a customer execution boundary. Process group
  control and CLI tool flags are not cross-UID/OS isolation or billing ceilings.

## Implemented safe missing units

Existing Codex Adapter now offers the same **opt-in** bounded streaming
transport as Claude: stdin even for short contexts, metadata-only events,
currentness/cancel callbacks, timeout/output cap/process-group cleanup, bounded
non-symlink regular final result, strict terminal-file/event requirements.
Legacy defaults are preserved. Streaming callbacks cannot enable report retries.
No customer launch profile/permissions/Authority or global model was changed.

Optional status sharing reuses existing private Runner State + authenticated
outbound poll + existing scoped GUI. First run the existing explicit diagnostic
with `--remember-local-status`; then explicitly start Runner with
`--share-provider-status`. Without these flags, diagnostic remains local and no
status is sent. Only provider/version/binary hash/auth method-state/time/TEST
marker is accepted; no paths, accounts, credentials or raw outputs. Observations
are **RUNNER_REPORTED_UNVERIFIED**, not authenticated account/entitlement proof.
Server cache is bounded/ephemeral; timestamp older than5minutes or disconnected
device is STALE. No-share poll, disconnect/revoke removes display; another
customer/Project/session cannot see it. It never unlocks Provider/Gate/budget.
Do not use this cache for execution authorization. Recheck actual inputs and
connection separately at every future approved launch.

TEST end-to-end copies exact Adapter source bytes into a disposable committed
project, prepares real approved Knowledge/Context and uses the actual native
Runner/systemd/Bubblewrap to run fake CLI processes from `/tmp`. Both Adapters
receive/parse the selected Context; original binaries, credential home and CP
source are absent. Test assertions check no network/Provider permission. Existing
immutable Test/Evidence captures the run, duplicate result is idempotent and
remote PASS remains ineligible for trusted Test/independent Review/final Gate.
This is **TEST plumbing**, not an Agent RuntimeAssignment, actual inference,
Provider receipt/Knowledge utilization or performance improvement.

## Before requesting a LIVE call approval

Currently **not ready to request an executable LIVE approval**. Approval alone
cannot bypass these prerequisites or retroactively adopt source:

1. Existing protected-source exact-delta/governed maintenance Review/funding and
   authenticated adoption. Current TAMPERED/Task373 BLOCKED unchanged; no fresh
   approvable candidate exists. Do not reapprove an old candidate or unlock retry.
2. Approved safe customer execution account/workspace/launcher and Provider OS/
   network/credential profile on this Ubuntu server. Reuse existing boundary;
   never expose canonical DB/repo or copy the operator's `.claude`/`.codex`.
   Any administrative/policy action must be separately authorized.
3. Original trusted CLI distribution and safe file permissions. Codex mode775
   must be addressed by an authorized owner/admin action, not by weakening guard.
   Customer authenticates directly in the actual execution environment.
4. Product-specific official eligibility/terms and customer identity/usage
   contract; subscription/API/deterministic/Company maintenance funding remain
   separate. API needs its existing enforceable upper-bound/UNKNOWN guard.

After prerequisites, prepare **one exact proposed invocation** using existing
Task/Contract and connection revision: Provider/native command, explicit allowed
model (not selected in this audit), native auth method/cost type, safe account/
profile, exact TEST Commit, selected Knowledge IDs/versions/hashes/raw consent,
bounded data leaving the server, usage/extra-credit possibility, stop/timeout/
revocation behavior and success criteria. Obtain explicit user usage/data consent
before print/exec. Installation/auth status does not authorize subscription
consumption. Missing actual usage remains UNKNOWN, never a $0 guarantee.
Final completion still needs trusted Test, real independent Review and Gate.
