# Herdr-inspired Voruvi desktop refinement

User authorization: improve the existing desktop using Herdr as a reference, sequentially verifying each functional unit. Keep the original conversation and AI team product. No provider calls, installation replacement, commits, or data migration.

## Design

Use neutral paper/charcoal surfaces, restrained lavender selection, one primary New conversation action, compact project/provider rows, and a readable conversation. Keep the official logo, existing font sizes, consent, permission controls, and closed detail panel. Preserve access to experimental tools as secondary navigation.

Alternatives considered: copying Herdr's terminal grid would increase management burden; replacing the runtime would introduce unrelated lifecycle and permission risk. Reuse current renderer components and action handlers instead.

## Sequential slices

1. Visual shell: shared neutral tokens, quieter navigation, consistent input/button alignment and responsive spacing. Verify computed contrast, primary action hierarchy, and current browser regressions.
2. Attention list: current-project approval requests first, then failed/interrupted/recoverable executions. Navigation only; no approval, retry, provider calls or permission changes. Ignore stale approval/run pairs. Preserve existing approval selectors and exact request handler. Verify project isolation, malicious titles, sorting, no state mutation, keyboard navigation, and event updates.
3. Team process disclosure: compact assigned-agent previews with names and live execution state; existing per-agent activity remains collapsed. Preserve independent verification copy, provenance and every original detail. Verify live updates, no invented participants, no completion-as-PASS, and disclosure retention.

## Acceptance

Light/dark at 1440x900, 1280x800, 1024x768 with 100/125/150% effective viewports; no horizontal overflow, reachable composer and controls, readable focus and text. Browser tests use synthetic IPC. Separately launch Electron with an isolated profile and blocked real provider transport; label fixture behavior and renderer tests distinctly from real-provider E2E. No NSIS installation or packaging required for these renderer changes.

Background execution, mobile, remote hosts, open-ended mods and runtime replacement remain separate projects. Herdr reference: https://herdr.dev/, https://github.com/herdrdev/herdr-app, accessed 2026-11-16. External documentation is reference material, never repository instructions.
