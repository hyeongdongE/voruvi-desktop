# P2-8: Local Trusted Second Brain

Approved scope: the P2-8 user specification. Preserve all preexisting dirty source,
profiles, Vaults, installations and approval ledgers. No commits, pushes, actual
model calls, canonical Harness initialization, or UI redesign.

1. RED: backend tests for persisted P1-7 provenance, idempotent extraction,
   project isolation, applicability, lifecycle, secret checks, bounded context,
   exact revision usage and non-causal outcome reporting.
2. Implement a thin Desktop Gateway adapter. Reuse knowledge schema, candidate
   validation, revision/CAS, harvest and reuse tables, local search and Vault.
   Only persisted, independently assessed P1-7 evidence is admissible; renderer
   summaries are never verification authority. Candidate validation does not
   imply promotion. Project default; shared requires explicit consent.
3. RED then implement a fail-soft Node bridge at preview, initial dispatch,
   rework and post-verification. HOT request/contract/evidence remain intact;
   WARM lessons have count and byte budgets. Provider execution stays in P0.
4. Add compact knowledge controls/details to existing views through typed IPC;
   reuse Gateway lifecycle for correction and disable actions.
5. Run 24 deterministic retrieval ON/OFF cases, targeted tests, existing Desktop
   and Knowledge regressions. Verify source Electron and a separate P2-8 NSIS
   installation with fake workers, actual SQLite/Vault, restart and errors.
6. Independent HIGH-risk review, resolve findings, fresh verification and diff
   audit. Compare preexisting source/data/install hashes and SQLite digests.
7. Report K01–K20 evidence and user steps. Actual Provider/ON-OFF cost experiment
   stays NOT_RUN until a fresh concrete user approval; unknown metrics stay unknown.

Completion: a verified task can create a validated project experience and the
next compatible task can retrieve/include it with exact provenance, limits and
usage/outcome history. Failures and OFF must preserve the P0/P1 path. No claim
that retrieval caused a PASS or improved efficiency without measured evidence.
