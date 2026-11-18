# Desktop language implementation plan

Goal: English is the default interface; users can select Korean in Settings and keep that preference across restarts. Preserve request text, responses, knowledge, source files, evidence, permission semantics and existing installation.

Settled scope: presentation only, no Provider calls, cloud translation, authentication changes or website edits. Use a local explicit translation catalog and trusted UI template segments, never translate interpolated user data or rewrite rendered DOM text. Store only validated `en`/`ko` in renderer-local profile storage; language selection must survive a restart without modifying backend preferences or user records. Locale changes re-render without reloading or dropping an unsent draft.

- [x] Add failing default/persistence/validation/template-data-preservation tests.
- [x] Add local bilingual catalog and formatting helpers; include assets in the existing exact allowlist.
- [x] Connect Settings language selection and document language; localize the conversation, work-process, knowledge and supporting screens, preserving protocol strings and data.
- [x] Test both languages with actual browser rendering and isolated Windows Electron; confirm English default, Korean restoration, draft/data preservation and layout at representative window sizes.
- [x] Run affected regression, review task-owned before/after diffs, record coverage and limitations. No commit/push, installation replacement or real Provider.

Implementation follows existing renderer modules. All translated text originates from trusted static UI copy. Dynamic arguments retain their original bytes and escaping; no general translation of arbitrary labels, file names or model text. Existing source-level component tests without the language module retain identity fallback; full-app fixtures that intentionally verify Korean copy explicitly choose Korean.

## Implementation and preservation

`i18n.js` validates only en/ko and stores the presentation preference under `voruvi.language` in the renderer's own profile. English is the explicit default, independent of OS language. Settings re-renders in place; it does not reload or rewrite user records. The template helper builds a trusted static skeleton before interpolation, translates text plus aria/title/placeholder copy, and inserts original escaped values exactly once. Token-looking user text is not reprocessed. Static UI dictionaries resolve the current language lazily; RegExp and other non-plain values retain identity. Markdown code-control cache includes language. Original knowledge titles, user/workspace names, model responses, code, paths and evidence remain data. Only two machine-generated source-node fallback labels are localized for display.

The exact-shaped native `app.language` action accepts only `{language: 'en'|'ko'}` and returns before any backend call. It changes native presentation only: tray labels, dialog/filter titles, the retained local-development title qualifier and locale-aware new-file default. Backend preferences/schema, Provider, permissions, dispatch and cost state are unchanged. Native testing checks actual tray-menu rebuilds and unchanged stored preferences across a language change.

Two independent translation-data tasks owned separate new catalogs (852 and 459 keys); no shared production-code edits. Combined catalog: 2,112 unique source-copy keys. Security review found and fixed locale-dependent approval labels and RegExp cloning. Root also reproduced and fixed a selector remaining disabled after language change; the finalizer now re-enables it, covered by repeated same-page language changes. Independent final review has no open findings.

## Fresh verification

Evidence: `C:/Dev/.artifacts/voruvi-language-20261116`.

- Final `npm test` with existing bounded test runner: **885 PASS / 0 FAIL / 0 CANCELLED / 0 SKIP**, 379.323 seconds. Original Korean-copy browser fixtures explicitly select Korean; their assertions and deadlines were retained. Earlier failing runs are preserved, not relabeled as passes.
- Language-specific unit/browser set: **10 PASS**, including default/persistence, invalid inputs, original-value preservation, malicious/token-like values, dynamic label maps, RegExp retention, English approval affordances, repeated switching and English accessibility attributes. This overlaps the full suite and is not added to its total.
- Affected browser/security/UI groups: 54 PASS and remaining fixture group 28 PASS (overlapping coverage).
- Actual Windows Electron language E2E: English default, Korean persistence after restart, unchanged saved draft/knowledge/preferences and actual native tray localization. Both languages × 2 themes × 3 sizes (1440×900, 1280×800, 1024×768) × 3 zoom factors (100/125/150%) = **36 combinations**. No horizontal root overflow; selection controls remain available. Actual screenshots opened and visually checked.
- Actual Windows Electron work/knowledge regression: real command failure, bounded rework, completed independent review before capture, next-request knowledge inclusion, SQLite restart and no automatic redispatch. Four synthetic workers, **zero real Provider calls**; no renderer errors. Agent process remains folded and original response text is preserved.
- Model, Runtime, Local controller, final-report/Provider prompt and file-tools contract files are byte-identical to this task's before snapshots. No Python backend changes; prior Python/Company/Harness numbers are historical, not claimed as newly run here.

## Limits and handoff

This is interface localization, not automatic translation of saved content or third-party CLI/system output. No actual Provider language/quality evaluation, packaging, installer upgrade, primary-install replacement, commit, push or public deployment was performed. Initial Company bootstrap still reports no active operational session and Harness goals are absent; no canonical state was initialized to manufacture success. Existing dirty changes, data, permissions and installation remain preserved.

The final repeated-switch regression also covers the pending-action finalizer: language selection is re-enabled after the native presentation update without waiting for background status events. Legacy isolated renderer fixtures without the i18n module skip native locale sync; a deferred/caught startup sync cannot crash their UI. The final independent follow-up review accepted these changes. A normal-source preview (no synthetic Provider override) is open in a fresh separate profile with English UI and engine RUNNING. No projects or sessions were imported and no task was dispatched. Existing conversations remain in the original installation. Preview and launch metadata are in `preview-launch.json`; final log/source hashes, scope and preservation are indexed in `VALIDATION.json` in the evidence directory.
