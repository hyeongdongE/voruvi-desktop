# WSL regression reference and scope

This is the same source-only monorepo on gui/windows-start. Root commit
30b916b67bcd98b2a0af13b9e902e52b32a3d05d is preserved. Local changes do not adopt
protected source, replace Ubuntu Evidence or update a Trust baseline.

## Reproduce selected Python profiles

From the WSL checkout root with .venv active:

```bash
python -m development.windows_regression --profile baseline --list
python -m development.windows_regression --profile baseline
python -m development.windows_regression --profile expanded
python -m development.windows_regression --profile boundary
```

Logs go under private, ignored _workspace/windows-regression. Each group runs in
a fresh Python process. Child exit, test count and skipped tests are checked;
missing output or an unexpected count cannot become PASS. --list prints exact
collected test IDs without executing test methods.

| Profile | Selection | Reference |
|---|---|---|
| baseline core | migration_audit, knowledge_schema, verification_contract, registry_seed_sync, managed_knowledge, customer_task_context |96|
| baseline gate | gate, redact, guard |162|
| baseline user-runtime | verification_execution, verification_execution_web, local_context_delivery, web_read_model, web_operator_auth |141|
| expanded | Explicit28 modules from the first Windows expansion |712|
| boundary | Import isolation, fail-closed projection, private Runner state, synthetic critic, result reporting, existing import-frontier check |14|
| runtime-boundary | Existing Context evidence rejected on bridge failure |1|

The original server runner and private inventory confirm399 distinct baseline
IDs:96+162+141 in THREE separate processes. Its extra portable API104 recheck
was a subset. The Windows712 selection shares only165 IDs:234 baseline-only and
547 expanded-only. The original three Knowledge failures are in expanded, not
the399 reference. Counts alone do not establish regression equivalence.

The server wrapper used a private Bubblewrap namespace, hidden production stores
and operator homes, and an existing UID1001 user bus for runtime cases. WSL uses
ordinary UID1000 and its existing user bus. Selection/process boundaries are
reproduced; outer OS isolation equivalence, Root996 and full T4 are not claimed.
Runtime groups fail if required sandbox/cgroup support is missing; there is no
weaker fallback. No OS configuration, persistent service or Provider setup is
changed by this runner. Never run it as root or supply production credentials.

## Node and Chromium reference

```bash
node --test tests/browser/*.test.js
node --test --test-concurrency=1 tests/browser/supervisor_intake.test.cjs tests/browser/knowledge_workspace.test.cjs tests/browser/managed_knowledge.test.cjs tests/browser/customer_task_context.test.cjs tests/browser/local_context_delivery.test.cjs
```

These are the original103 pure Node cases and5 Chromium workflows. Adding
verification_product.test.cjs and assurance_workspace.test.cjs gives21 cases:
20 browser scenarios plus1 auxiliary USD calculation. Use the unchanged browser
lockfile and Playwright1.55. Fixture screenshots are not real customer work.

## Excluded Pilot and authentication data

projects/focus-pilot/g0-designspec.json, g0-productspec.json and inputs.json
exist on the original server. Its exclusion manifest classifies all three
CUSTOMER_OR_OPERATIONAL_SCOPE_NOT_INCLUDED. They are historical store payloads
and project inputs, not source accidentally lost during extraction. References
are repository-relative, not hard-coded Ubuntu absolute paths.

Historical tests explicitly require real artifact IDs and warn against lookalike
fixtures. Keep their assertions unchanged and BLOCKED without approved historical
data. Do not invent records at those paths or transfer production payloads.
tests/fixtures/pilot_structural_synthetic.json and test_pilot_synthetic.py are
separately labelled structural examples with synthetic IDs. They test the critic
predicates and a good-design control, not historical F-07 or its provenance.

The broader adoption suite also requires excluded
web_control_plane/human_principals.json. Do not reconstruct a Founder mapping or
skip tests to claim green full discovery. Record excluded-input cases as BLOCKED.

## Dependency and integrity boundary

Knowledge freshness glue lives in the existing context_efficiency.execution
bridge. Harness imports it lazily. Ordinary context-presence checks read only the
canonical reuse ledger without importing Knowledge. All manifest, reference,
receipt, contract/project, configuration, active scope, raw/canonical and revision
checks are preserved.

TaskContexts.deliveries receives a per-call currentness predicate from the Web
composition layer. Missing callback, exception or any result other than True
yields STALE. This projection callback is not execution authority. Harness
evidence admission still rejects currentness failure.

Runner state retains the complete component-wise O_NOFOLLOW/private ownership/
mode walk and regular/single-link checks independently of optional Knowledge.
Its digest uses the existing identical verification-contract algorithm.

The import-frontier test explicitly discloses deploy.authority.preflight as the
Founder-only public_provider_readiness display projection. This changes no
protected inventory, baseline, approval or admission rule. Future unclassified
imports still fail the exact frontier check.

## Export and GUI limitations

The migration auditor remains conservative. Original private metadata records24
TEST findings,2 expression false positives and12 reviewed UI assets. Reconcile
exact bytes or unchanged match material in a reviewed diff; never add a broad
allowlist or silence new findings. A heuristic is not a certified secret scan.
Audit/Push remain BLOCKED until current scoped review and explicit approval of
a new Private target/ref/commit. Old contaminated Git history is never merged.

The GUI remains a read-only PARTIAL preview with an explicitly local session.
Development CLI login, untrusted Runner reports, fixture PASS, historical Ubuntu
Evidence and actual Provider execution remain distinct. No UID996 activity,
LIVE call, independent governed Review or full-T4 success is implied.

## Reconciliation verification and unresolved instability

On 2026-10-17 KST the unchanged three failing assertions passed after the
boundary repair. Selected expanded712, baseline399 (96/162/141 separate
processes), boundary15, Node103 and Chromium/auxiliary21 passed without skips.
This is selected source-distribution regression, not full Python discovery or T4.

Two earlier baseline attempts exposed intermittent authentication rejection in
LocalContextDeliveryTests setup (one before the expiry test body, one before the
no-consent test body). These failures are preserved, not silently discarded.
A targeted expiry case,60 disposable setup/delivery iterations and a diagnostic
141-case runtime group passed. The final uninstrumented399 profile also passed.
Root cause remains UNCONFIRMED; authentication implementation and expectations
were not weakened. Diagnose this instability before calling the development
baseline fully stable. Adoption cases requiring excluded principals and historical
Pilot provenance remain BLOCKED rather than skipped or replaced with fake data.

All prescribed canonical protections remain unchanged: SELF_INTEGRITY=TAMPERED,
Task373 BLOCKED, Gate DENY, Credential Isolation NOT_PROVEN, LIVE calls0,
independent governed Review BLOCKED and full T4 NOT_RUN. Independent source-code
review of this patch does not fulfill governed Review or authorize adoption.
