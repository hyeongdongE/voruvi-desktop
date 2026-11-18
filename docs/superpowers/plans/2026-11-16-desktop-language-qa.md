# Bilingual desktop journey QA

Goal: verify English and Korean across conversation, folded/expanded work process, My knowledge including details, and Settings. Fix only demonstrated translation/copy/layout defects. Preserve stored text, user profiles, permission/approval semantics and installation; zero real Provider calls, no build/install.

Architecture: keep the existing trusted-copy catalogs and declaration-based renderer. Use synthetic assembled-renderer fixtures for branch coverage and isolated Electron/SQLite for the actual workflow, language switching and restart. No translation of arbitrary DOM/user values or backend errors.

- [x] Inspect live states in both languages, record missing/awkward static copy and layout issues with long mixed-language content.
- [x] Reproduce each defect in a targeted regression, make minimal copy/style fixes, check data and permission state preservation.
- [x] Verify all four areas in isolated Windows Electron across both languages, themes, 1440x900/1280x800/1024x768 and 100/125/150% zoom; inspect screenshots and interaction/focus.
- [x] Run relevant regressions and proportional full Desktop checks, review task-owned diff and retain commands/results/limits.

Baseline: prior language task reported 885 Desktop tests and 36 Settings layout combinations; these are historical until rerun. Startup bootstrap still reports no active company session and Harness goals table is absent. Do not initialize or rewrite canonical session state to bypass these unrelated conditions. This worktree already contains extensive unrelated edits; snapshot task-owned files before editing and leave all other changes intact.

## Reproduced defects and minimal fixes

- Long knowledge titles squeezed the English Close button into several lines. Keep the heading flexible and the Close action unshrunk.
- The collapsed sidebar clipped My knowledge, including manual collapse at wide window sizes. Allow the footer label to use two lines in every collapsed state.
- Knowledge input labels shared lines with their controls. Stack field labels and inputs while retaining checkbox layout and unchanged unchecked consent.
- Exact machine-generated source fallback titles were localized on nodes but remained Korean in connection lists/details. Use the same display-only title helper throughout, retaining arbitrary user titles verbatim.
- Same-view locale changes could retain old canvas source/relation labels because the graph presentation signature omitted locale. Include locale; real Cytoscape regression checks the original graph JSON, title, zoom and pan remain unchanged.
- Wiki controls remained disabled after an asynchronous selection/refresh completed because the shared guarded-action finalizer omitted `wiki-`. Add only that prefix to the existing final render policy. Regression checks consecutive item openings and refresh in both languages, without an unrelated navigation to unlock them.
- Clarified `UI AI` to `UI development AI`, counter spacing, and the mixed-language field label `출처 Mode` to the existing localized `작업 종류`. No enum, schema or processing behavior changes.

## Verification record

Evidence directory: `C:/Dev/.artifacts/voruvi-language-qa-20261116`.

New regression failures are retained in `red.txt`, `sidebar-red.txt`, `wiki-controls-red.txt`, and `canvas-red.txt`; they failed on the demonstrated original defects. Final language/Wiki group: **25 PASS / 0 FAIL / 0 SKIP**, including six new journey cases; this overlaps the full Desktop suite and is not added to its count. An intermediate full Desktop run passed 889 cases before the final two regressions and fixes; the authoritative final full-suite result is recorded after completion.

Actual Windows Electron uses fresh isolated profiles, real IPC/SQLite, synthetic worker proposals and real deterministic command checks. Five presentations (conversation, expanded process, knowledge graph, knowledge detail, Settings) × two languages × two themes × three resolutions × three zoom levels = **180 checks**. Notes, projects, sessions, plans, stored preferences, execution grants and unsent request text are compared across language changes. Restart confirms exact stored knowledge equality, retained locale and zero redispatch. Screenshots are captured with native `webContents.capturePage()` because the automation screenshot viewport crops Electron content at non-default zoom; screenshots were opened and visually inspected.

During native test development, assumptions about async completion, hidden sidebar items, already-pending selections, and Markdown metadata were corrected in the test harness. Original failed logs remain available. Stored content includes its existing metadata wrapper, so restart compares the entire before/after knowledge collection as well as checking original body content; it does not discard the metadata to make the assertion pass.

Independent scoped review accepted the final changes with no open findings. Backend files, capability/permission contracts, native bridge, authentication, Provider adapters and installed app are unchanged. No real Provider request, build, installer, commit, push, deployment or original-profile import was performed. This verifies interface behavior using synthetic task responses; it does not claim real AI language quality or a packaged installer upgrade.

## Final verified result

Final `npm test` after all production fixes and all six new regressions: **891 PASS / 0 FAIL / 0 CANCELLED / 0 SKIP**, 448.920 seconds (`desktop-verified.txt`). The 25-case language/Wiki group is included in these 891 cases; counts are not summed. Final `native_reviewed_brain.cjs` with `BRAIN_CAPTURE_DIR` and `LANGUAGE_JOURNEY_CAPTURE_DIR` passed on the final source (`native-final-verified.txt`): all 180 conditions, real command failure/rework/review, retained original knowledge after SQLite restart, Korean choice retained, no restart dispatch, no renderer errors, four synthetic worker executions and zero real Provider calls. No additional worker ran while changing languages.

The full suite uses its existing concurrency of two and the bundled Playwright/Sharp modules via `PLAYWRIGHT_MODULE` and `ICON_SHARP_MODULE`. No test or safety assertion was deleted or relaxed. The metadata-wrapper restart assertion was strengthened to compare the complete knowledge collection before/after restart. Final task-owned before/after diff, file hashes, matrix and log index are `SCOPED_DIFF.patch`, `SCOPED_FILES.json` and `VALIDATION.json` in the evidence directory. HEAD and Git index are unchanged. All renderer files outside the five scoped UI files are byte-identical to this task's starting snapshots.
