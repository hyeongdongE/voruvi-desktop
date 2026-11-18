# Inline team questions and handoffs

Approved behavior: Show observed team questions, replies and handoffs inside the existing conversation. Names, direction and a short literal excerpt stay visible; full text, provenance and runtime IDs stay folded. No new Provider calls, authority changes or storage migrations.

Normal-risk presentation change. Implement in the isolated source snapshot, test inline projection and callers, then integrate only baseline-matched files. Preserve existing plan screens as advanced navigation.

- [x] Add failing renderer tests for session and workflow chat, one copy per record, reply/context distinction, exact run/project/plan binding, and handoff snapshots.
- [x] Reuse presentation identity and existing records; add compact collaboration entries in both chat paths, hide technical metadata in native details, keep disclosures stable across updates.
- [x] Targeted tests and Desktop regression, separate beta.18 package, actual Windows Electron screenshots for questions/handoffs in light/dark, small and enlarged views, restart restoration.
- [x] Review final diff, integrate only unchanged-baseline files, verify parity/preservation and record results.

Completion: ordinary session and workflow conversations show the same actual cooperation facts without requiring plan navigation; no fabricated answer/transfer/verification. Provider evaluation remains NOT_RUN.
