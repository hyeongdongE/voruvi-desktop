# Obsidian and chat commands implementation plan

Goal: replace the first-run scope button with local slash commands and present knowledge through a managed Obsidian vault.

Approved design: `/범위` opens the existing permission controls; `/지식`, `/검증`, `/설정`, `/도움말` navigate locally without sending prompts. Existing consent and Provider permissions remain authoritative. No grant is silently created. Unknown commands produce local help rather than a Provider request.

Knowledge uses the existing Gateway Markdown and SQLite as source of truth. A derived, project-specific Obsidian vault presents fixed Markdown notes, provenance and wikilinks. Only that app-managed projection is written; existing vaults and records remain untouched. The initial workspace opens native Graph View; subsequent opens preserve Obsidian's workspace. Obsidian installation/connection replaces login gating; Sync is optional. No cloud upload or authentication storage.

- [ ] Add failing tests for local commands, absent grants and preserved drafts.
- [ ] Implement commands in the existing workflow composer and remove first-run scope button.
- [ ] Add failing tests for safe managed vault export, provenance, links, stale projections and preserved workspace.
- [ ] Implement managed Obsidian bridge and validated status/open IPC.
- [ ] Simplify knowledge settings to fixed format; preserve opt-outs and exclusions in stored configuration, keep record management under details.
- [ ] Run targeted and Desktop regression, relevant Python checks, packaged Electron UI and restart checks.
- [ ] Review diff, integrate only changed files if baseline hashes match, update roadmap and report limitations.

Constraints: no Provider calls, credentials, main install, commit or push. Isolation copy at `%TEMP%/Voruvi-obsidian-20261023`. Prior dirty source is baseline. Native Obsidian integration is NOT_RUN when Obsidian is unavailable; URI dispatch alone is not proof of graph rendering.
