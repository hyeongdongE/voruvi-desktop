# External Runner validation — controlled TEST runbook

2026-10-16. This is an operator checklist, **not a completed two-host test**.
Implementation/evidence: [STATUS](STATUS.md). Provider/auth/cost contract:
[CUSTOMER_OWNED_PROVIDERS](CUSTOMER_OWNED_PROVIDERS.md). No new service, CI trust
root, inbound customer daemon, deployment or permission is created here.

## Verified boundary and unmet prerequisites

Existing native Python process, TLS chain/hostname verification, pairing, lease,
sandbox, journal/resubmit and Evidence tests use **one physical host** with
ephemeral loopback endpoints/disposable stores. They do not prove separate-host
connectivity, external PC, firewall/NAT, customer installation, real Provider
authentication or independent AI Review. No approved second host or access
configuration was supplied. Do not scan networks or publish the control plane.

Before a two-host run, the operator must provide:

1. Approved Linux host A (TEST control plane) and distinct Linux host B (Runner),
   private reachability/DNS and HTTPS certificate with a matching SAN. Reuse the
   existing sanctioned Web/auth/TLS serving path, not a new auth proxy. No public
   listener/firewall change is authorized by this checklist.
2. Approved current source installation, existing schema/profile activation and
   explicit Runner scope through existing adoption/Authority procedures. Do not
   unlock live TAMPERED/Task373 to run this. A separately approved disposable
   TEST deployment must be labeled TEST.
3. Authenticated TEST customer/Project, harmless committed TEST repository and
   sanctioned readable mirror on A. Contract/Commit/source fingerprint, profile
   and selected Context must match. No production Vault/customer code is used.
4. B: Python 3.12, Bubblewrap, delegated systemd cgroups and the **same profile
   definition hash**. Check existing `verification_sandbox.readiness()` locally.
   Failure means BLOCKED, never host-shell fallback. Git worktree is not isolation.
5. Explicit permission for TEST tasks, private network exercise and bounded
   infrastructure usage. No Provider usage or external Context transfer consent
   is inferred. Exchange secrets through existing private UI/native prompts only.

## Procedure on host B

Use a new private state directory; do not copy another device's credential.
Run the existing source CLI from its trusted installation:

```bash
python -m harness.customer_runner init --state <new-private-state-folder> --server <approved-private-HTTPS-origin> --owner <company>/<principal> --project <TEST-project-id> --project-root <exact-local-TEST-Git-root>
python -m harness.customer_runner pair --state <new-private-state-folder>
python -m harness.customer_runner run --state <new-private-state-folder> --once
```

Placeholders require canonical bindings; shell cwd is not authority. Paste **only
init's public JSON** into the GUI and approve that Project/device. Enter the
one-use code through `pair` stdin/prompt, not a command argument. Do not copy
private connection files, codes or tokens into Evidence. Custom private CA: use
a command-local trusted CA bundle; never disable TLS/hostname verification.
B initiates outbound HTTPS; A never calls B's private IP.

Approve exact TEST Task/criteria/Commit and select necessary Knowledge in the
existing GUI. Explicitly prepare Context, select the device and consent to the
deterministic profile. Observe start/lease/result, Claim/Unit, Run and immutable
Evidence. `UNATTESTED_CUSTOMER_RUNNER` must remain **Test INELIGIBLE / final
NOT_VERIFIED**. Device auth is not independent result validation.

## Failure matrix and evidence

| Exercise | Required observation |
|---|---|
| Wrong CA/hostname or redirect | Refused before authenticated app traffic / no redirect credential forwarding |
| Expired/reused/wrong-owner pairing; another Project | Auth rejects; no new work |
| Changed Commit/Knowledge/contract/permission | Old package/start/lease/result denied or stale; never final VERIFIED |
| Interrupt only B's approved TEST egress | Lease loss stops isolated job; ambiguous teardown stays UNKNOWN/reservation retained |
| Reconnect / restart B | Stored RESULT resubmitted only; ambiguous STARTED becomes UNKNOWN; no second execution of that Claim |
| Cancel/revoke while running | Stop/lease denied; late PASS cannot override cancellation; uncertainty is not settled as success |
| Restart A | Ephemeral transport is lost; no auto-replay. Reconcile through existing Claim recovery. Transparent restart recovery is not claimed |
| Independent CP test | New normal approved execution/Claim/Run in existing sandbox, never import device PASS |
| Missing independent Review | Existing Gate DENY even after trusted tests PASS |

Record time, distinct host TEST aliases/topology, exact source/profile/Commit and
Context hashes, sanitized connection state, Claim/Unit/Run/Evidence and Gate
reasons. Keep credentials/auth stdout out of logs. Use unique GUI artifact paths.
Report separate Linux hosts and actual external customer PC coverage separately.

## Optional native diagnostics — not LIVE enablement

First inspect an explicitly chosen original CLI without executing it:

```bash
python -m harness.customer_runner inspect-provider --state <private-state-folder> --provider claude --binary <absolute-original-CLI>
```

Only after trusting the program and explicitly permitting native status commands:

```bash
python -m harness.customer_runner diagnose-provider --state <private-state-folder> --provider claude --binary <absolute-original-CLI> --expected-sha256 <inspected-sha256> --consent-local-probe
```

`codex` selects its own commands. Diagnostic requests `--version`, then `claude
auth status` or `codex login status` only, with bounded pipes/time, empty temporary
cwd, private Runner lock and no inherited interactive stdin. These are **native
programs**, not sandboxed untrusted executables: they may read their own account/
config or contact their Provider. Hash match is not vendor signature proof;
official distribution verification remains separate. Replacement after a check
cannot be prevented by a metadata hash. Provider isolation/executable integrity
must be established before LIVE.

Only allowlisted version/method/status observations are printed. No email, token,
account/config directory or raw stdout/stderr. Unknown formats remain UNKNOWN;
known logged-out status means REAUTHENTICATION_REQUIRED. Customer logs in directly
in the original client. No login/token extraction, server upload, entitlement,
usage limit or spending ceiling is inferred. **No real client/account probe was
run in this milestone**; tests use fake CLIs.

Current deterministic Context **cannot** launch Claude/Codex. Streaming Adapter
transport is not a customer Provider profile/approval. LIVE also requires existing
Task/Context revalidation, Claim/RuntimeAssignment, official entitlement, direct
customer auth, explicit usage/data consent, Provider-compatible OS/credential
isolation and the correct cost/UNKNOWN policy.
