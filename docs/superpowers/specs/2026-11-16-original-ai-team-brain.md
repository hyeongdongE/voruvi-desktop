# Original Voruvi execution and reusable knowledge

User direction: pause real-estate work, preserve its files and resume the original
Voruvi desktop: request, automatic team composition, execution, independent
verification, rework and optional project-scoped Second Brain reuse. Personal
tool experiments remain preserved; they do not define this development slice.

Confirmed defect: `knowledge.desktop_brain.verified` rejects every required
`review` criterion even after the existing host verification layer has persisted
PASS deterministic evidence and a completed independent review. The normal
`LocalVerification.publish -> LocalBrain.completed -> brain.capture` path therefore
cannot retain these successful runs as reusable knowledge.

Change only that connection. A review is an additional requirement, never a
replacement for deterministic checks. Require a supported deterministic required
criterion, recompute its current evidence, and validate the review opinion using
the existing review schema. The review must cite current deterministic evidence,
match the current task/fingerprint/verification, and have a distinct reviewer
session/run bound to one completed review call for the configured provider.
Missing, failed, stale, self-reviewed, uncited or unbound reviews remain excluded.
Unknown criterion kinds and review-only plans remain excluded. Existing command-
only captures, optional knowledge, scoped retrieval and immutable dedup/restart
semantics stay unchanged. No schema, authority, permission or approval changes.

Acceptance: actual local SQLite capture and restart/retrieval work for a synthetic
command plus independently reviewed PASS. Negative proof mutations cannot enter
reusable knowledge. Product orchestrator tests verify that the final capture sees
the completed review record. Synthetic responses are not real Provider quality
evidence. No Provider calls, installation replacement, commit or push.

Environment: current managed linked worktree already isolates code. Main desktop
source hashes matched at inspection. Windows Company bootstrap fails on `fcntl`;
WSL bootstrap has no active Company session and Linux Git cannot directly read the
Windows-form worktree pointer. Record these rather than editing operational DBs
or changing unrelated harness/OS settings for this desktop-only fix.
