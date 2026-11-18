# Voruvi chat-first friendly team UX

The user's detailed A–J spec is the approved product direction. Implementation choices below are engineering/design decisions within that scope; no new product or permission model is introduced.

## Experience

- A quiet session rail, an expansive conversation, and a task-detail panel that starts closed. Narrow windows collapse the rail and show an explicitly opened detail panel as an overlay.
- The top bar shows the task, actual activity, verification label and one details toggle. Approval/errors requiring action stay visible; metadata and repeated explanations move behind disclosure.
- Existing seamless requests remain `local.workflow.start`; direct sessions keep their existing send/consent path. A compact new-request composer on the task view uses the same workflow action, never invents follow-up context or consent.
- Assigned teammates retain Ari/Lumi/Noa/Kai/Ria and exact Registry/session/run identity. Consistent small SVG robot characters identify roles without adding Agents or model calls. Activity distinguishes dispatched/response waiting from observed editing, response completion from independent verification.
- Provider groups remain separate. Session rows retain title/status/time; the second permanent task-list scroll area becomes a collapsed task-history disclosure.
- Verification, changed files, Evidence, actual included knowledge, role/handoff and usage/logs remain accessible in closed details and the existing right panel. The same run/project binding and verdicts remain intact.

## Alternatives considered

1. Hide noise through CSS alone: smallest diff, but weak keyboard behavior and information architecture. Rejected as insufficient.
2. Reuse renderer templates and existing actions with compact summaries/disclosures: chosen; preserves execution and persistence while correcting visual hierarchy.
3. Replace the app shell or add a new orchestration/chat backend: unnecessary scope and compatibility risk; rejected.

## States and acceptance

- Empty/new request: prominent message input; options default closed; first project consent still explicit and unchecked.
- Running: truthful current activity, stop available, no fabricated percent or editing claims. Extra approvals remain reachable and bound to the exact request.
- Completed/failed/stale/inconclusive: concise accurate label, actual messages and access to evidence. Unknown remains unknown.
- Details: explicit toggle, close and Escape; focus returns to opener. Hidden permission controls can be opened by the existing readiness action before focus.
- Responsive: 1440×900/1280×800/1024×768, light/dark, 100/125/150% Electron zoom. Long titles/messages/paths wrap without horizontal page overflow; composer retains usable space. OS DPI is recorded separately.
- No runtime/SQLite/schema/Provider/permission changes, no actual Provider evaluation, no main installation changes, no commit/push. Isolated synthetic app data only.

## Avatar direction

Uniform 64-unit SVG faces with rounded silhouettes, two eyes and restrained role accessories; calm teal/lavender/mint/sand/peach accents. No external fonts/images/network dependencies or animated fake activity. Names and roles remain visible; avatars are decorative and do not encode verification success.
