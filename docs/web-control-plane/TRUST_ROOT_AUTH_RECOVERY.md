# Existing Web adoption authentication contract

Phase6 repair: WEB_HUMAN_AUTHORITY_PROVENANCE_INTEGRITY_BUG. The failed
independent Tasks330/331 remain audit history, not superseded PASS judgments.

Code-free adoption uses the existing Tailscale Serve identity and existing
HumanPrincipal registry. Tailscale-User-Login is trusted only on a live Unix
socket whose SO_PEERCRED identifies root tailscaled. TCP loopback, Host/Origin,
network reachability, a JSON Founder string, or a caller-supplied peer dictionary
cannot authenticate an adoption. The exact configured login must also match the
existing human_founder registry entry. Only that principal's trust_root.adopt
scope is accepted. Local exchange credentials do not authorize adoption; existing
exchange-based ordinary commands and Project clarification remain supported.

The same server supports `--unix-socket PATH`. Configure the existing service's
RuntimeDirectory to create a private directory under its user runtime path, then
point the existing HTTPS443 Serve handler to `unix:PATH`. Do not reset other
Serve handlers or enable Funnel. A TCP deployment cannot use code-free adoption.
Serve rewrites the Unix backend Host to localhost; forwarded HTTPS Host is
accepted only after live kernel peer verification and against the configured
external-origin allowlist. Arbitrary caller forwarding headers remain denied.
The user service runs without PrivateTmp/PrivateUsers: PrivateTmp implicitly
uses a user namespace and remaps root Serve credentials to nobody (65534).
Never treat that overflow UID as root. NoNewPrivileges, mode-0700 runtime
directory and mode-0600 socket remain enabled. This removes temporary-directory
namespacing for this Web service only, not any accepted Worker Isolation policy.

Authentication/session provenance and exact command reservation/result are
hash-indexed as ordinary Evidence through the existing Company Session store.
Artifacts live under `_workspace/web-auth-evidence/`; no new DB is introduced.
Secrets, cookies, CSRF values and exchange credentials are never stored there.
Credential digests are commitments, not bearer credentials. Evidence verifies
identity, method, session binding, issuance/expiry, action time, idempotency and
exact result. Unsealed historical receipts remain audit records, not newly
eligible approvals. There is no retroactive authentication upgrade.

At baseline advancement the existing adopter verifies the intact receipt and
independent auth witness, exact principal/scope/Company Session, candidate ID,
manifest, full control-plane source identity, protected target hashes and exact
governed Review provenance. Current candidate/source/Review conditions and the
existing source CAS are re-evaluated. Different candidate, changed source,
changed manifest, stale/missing Review, missing/tampered/substituted evidence or
target-expanded retry denies adoption. An exact completed retry is idempotent.

Only the affected existing Web decision dependencies and adoption report
delivery are added to existing protected paths/SELF_INTEGRITY subjects. No new
Authority, SSO, auth database, gate, memory truth store, or Worker isolation is
created. Customer Project source identity is separate and is not added to
Company SELF_INTEGRITY.

Limits: the host root administrator and Tailscale daemon remain trusted.
Cross-store Evidence witnesses protect against auth-DB/file-only tampering, not
a hostile same-UID actor rewriting all canonical stores together. Production
remains LEGACY and OS-level Worker containment remains DEFERRED HARDENING.

Validation is in tests.test_web_operator_auth and tests.test_trust_root_adoption,
plus existing clarification, SELF_INTEGRITY, protected-path, source-CAS and
governed Review regression. Fixtures substitute kernel peer evidence only in
tests; final real approval must come through the actual configured Serve socket.
