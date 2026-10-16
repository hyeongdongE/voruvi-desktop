# AI Company / AI Supervisor — clean source snapshot

This is the SAME monorepo, not a new application or a forked execution engine.
Read [Windows development setup](docs/development/CLEAN_SNAPSHOT_WINDOWS.md) and
[migration status](docs/mvp/CLEAN_SNAPSHOT_STATUS.md) before the older operational
handoffs. Original AGENTS.md, source and tests remain unchanged.

This repository starts a NEW source-only history. No Ubuntu operational database,
customer project, Vault, credentials, Root Evidence, installed CLI or historical
Git objects is included. Generated local tests are not delivery Evidence.

Original Task/Contract/Claim/Evidence SHA references remain historical references
to the Ubuntu repository. They have NOT been rebound to this snapshot. Git/PR/CI
does not adopt protected source or satisfy the original Gate. Ubuntu remains the
canonical runtime; its TAMPERED / Task373 BLOCKED / Review and LIVE restrictions
have not been unlocked by copying source.

Local commits are authorized for this snapshot. Remote creation, push, public
deployment, account/credential migration and Provider calls are NOT authorized.
No remote is configured; local push guards reject upload. Keep those guards until
the exact new Private destination/ref/commit and security review are approved.

Do not bootstrap against `/srv/ai-company/repo` from this checkout or restore any
server DB here. A separate WSL local session, if later initialized, must use an
independent local root and must never impersonate the Ubuntu canonical session.
Python/Node/Chromium fixture tests can run without copying production data.
