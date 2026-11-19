# AI Company / AI Supervisor — clean source snapshot

This is the SAME monorepo, not a new application or a forked execution engine.
Read the [current guide](README.md), [desktop setup](desktop/README.md), and
[documentation index](docs/README.md) first. The
[original Windows setup](docs/development/CLEAN_SNAPSHOT_WINDOWS.md) and
[migration status](docs/mvp/CLEAN_SNAPSHOT_STATUS.md) describe the earlier snapshot
stage. Agent instructions and operational authority remain intact; source and
tests continue to evolve through Git.

This repository starts a NEW source-only history. No Ubuntu operational database,
customer project, Vault, credentials, Root Evidence, installed CLI or historical
Git objects is included. Generated local tests are not delivery Evidence.

Original Task/Contract/Claim/Evidence SHA references remain historical references
to the Ubuntu repository. They have NOT been rebound to this snapshot. Git/PR/CI
does not adopt protected source or satisfy the original Gate. Ubuntu remains the
canonical runtime; its TAMPERED / Task373 BLOCKED / Review and LIVE restrictions
have not been unlocked by copying source.

Local commits are authorized for this snapshot. On 2026-11-18 the owner authorized
creation of the private desktop repository and upload of the current source:
https://github.com/hyeongdongE/voruvi-desktop . The `origin` remote now points there;
`main` contains the source baseline, with the development branch
`codex/voruvi-current-baseline-20261118` retained for subsequent changes.
This authorization does not include public deployment, account/credential
migration, operational-data upload or real Provider calls. Keep existing
permission and verification gates intact; a Git push is not release acceptance.

Do not bootstrap against `/srv/ai-company/repo` from this checkout or restore any
server DB here. A separate WSL local session, if later initialized, must use an
independent local root and must never impersonate the Ubuntu canonical session.
Python/Node/Chromium fixture tests can run without copying production data.
