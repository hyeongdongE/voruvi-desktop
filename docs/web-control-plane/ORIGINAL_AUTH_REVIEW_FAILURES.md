# Original governed authentication Review failures

These are immutable real execution references, not replacement Review evidence.
Preserve FAIL. Read the original ResultReview bodies and verify the handoff hashes;
this index and the audit summary are not substitutes for inspecting the originals.

The existing Supervisor run directory is
`/home/aicompany/.supervisor/projects/repo-cbf59c6f11e1/runs`.

## Task 330

- Run: `6f74543ed23e`
- File: `20261011T073128+0000-6f74543ed23e-handoff.json`
- File SHA-256: `99a001f5629765f75432ff183e7d6915f36f6ac359d1717a456c1c5d14736dbb`
- ResultReview: `c4dd1878d7`, verdict FAIL
- Independent Reviewer RuntimeAssignment: `ra_fec39855e97a4075937a226bdb964e07`

The blocking reason was that admission-time infrastructure hashes did not provide
continuous protection for `supervisor/read_only_report.py` and Web
`operator_auth.py`, `sanctioned_commands.py`, `server.py`. Producer trace delivery,
Review inputs and authenticated adoption decisions remained outside SELF_INTEGRITY.
The current repair must show actual post-adoption protection, not merely hash matching.

## Task 331

- Run: `78c3cf79d132`
- File: `20261011T075835+0000-78c3cf79d132-handoff.json`
- File SHA-256: `0ac42735b4aa70a2e1b8a8ba7591a80a5ee719bbd1948cf1b2367bae6fbda4ee`
- ResultReview: `99a3ebd71f`, verdict FAIL
- Independent Reviewer RuntimeAssignment: `ra_6cafebfa0b8641ac92af6b71f0b93dfd`

The blocking reasons concerned approval relying on unprotected Web execution and
mutable auth DB receipt/session fields, without independently verifying the initial
authentication action. The Reviewer explicitly distinguished this pre-existing
approval-path defect from the outcome-rework delta and deferred same-UID containment.
The current repair must demonstrate real transport/principal authentication,
canonical witness integrity, exact receipt binding and result-time revalidation.

## Task 332: context failure, not approval

Run `28a42f62072a`, ResultReview `6656a8e442`, Reviewer
`ra_bf61b0e4b2d04eaab429cfd870c0204e`, verdict FAIL. The Producer admitted it had
not inspected the original 330/331 Review bodies and deferred that required work
to the Reviewer. The Reviewer rejected the resulting safety conclusion. Supply
this explicit index to both stages; do not lower criteria or turn this FAIL into PASS.

For each original blocking reason, the new Producer must identify the current code
boundary, exact registered adversarial test/log, and any residual limitation.
Missing original evidence must remain an explicit failure, not inferred approval.
