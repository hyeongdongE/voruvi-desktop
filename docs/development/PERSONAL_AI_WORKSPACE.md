# Voruvi product direction — Personal AI Workspace

2026-12-04. Product decision: make Voruvi useful beyond software developers without competing to replace every provider's native application. This is a development direction, not a claim that the public 0.4.1-beta.47.7 preview supports all of these capabilities.

## Product outcome

People should be able to keep the purpose of work, inputs, selected AI, output files, checks and reusable knowledge together. The agent's response is not a proof of completion. A native AI tool may improve or be replaced without invalidating the user's work record. Prefer standard file formats, existing provider capabilities and local inspection over another provider-specific client feature.

## First slice: work product checks (source implementation)

- A separate Results/Check work products entry works without a project selection or provider connection; the local engine must be ready. The native picker chooses one file explicitly; renderer input cannot specify a path.
- The read-only inspector supports TXT/MD (UTF-8), CSV/TSV (parse and column consistency), JSON (syntax), PNG (header and dimensions), PDF (header and end marker), DOCX/XLSX/PPTX (bounded ZIP and required XML parts). Limit 16 MiB per file, 1,000 Office entries, 2 MiB per checked XML part. No extraction, editing, external transfer or new AI call.
- Report only check-level results and selected-file metadata/fingerprint. Never mark a whole document, calculation, visual design or task as verified. The report refers to the selected snapshot, can be explicitly exported as JSON without file contents, and is not promoted into task Evidence or knowledge. The in-app view is transient.
- General-purpose report/data request examples use the existing consent and task paths; examples fill only an empty draft and never dispatch or grant permission.
- Existing code workflow, verification, knowledge and provider gates remain intact. Retired experiments remain retired.

## Roadmap and release gates

| Stage | Outcome | Acceptance before broadening scope |
| --- | --- | --- |
| A | Local work-product inspector + broader work entry | Unit tests, native file picker and bilingual UI, isolated installed-app acceptance with legitimate real-world sample formats |
| B | Structured work records, output references and portable reports | Explicit requirements, versioned output/criteria links, stale-state invalidation, separate machine/AI/human checks, explicit export/retention |
| C | Document/data adapters | DOCX/PDF rendering/format validation, XLSX formula and reconciliation checks, PPTX slide/overflow evidence. Check limitations and fixture coverage for each supported format |
| D | Reusable personal methods and provider-neutral knowledge | User-selected knowledge, transparent data inclusion, portable formats, fresh permissions, avoid duplicate native provider automation |
| E | Wider task/provider integration | Native supported auth, documented provider compatibility, explicit external-action approval, no credential proxy or policy shortcuts |

Initial user journeys: student assignment, office report, spreadsheet data review, job application, developer change. Validate task completion time and errors against existing tools with real participants. Do not implement every vertical or replace Office/IDEs. Do not release new capabilities until the exact package and current user-facing claims are validated.

## First-slice scope and known gaps (historical, superseded in part below)

This change does not create or edit Office files, perform a complete Office/PDF/PNG parser validation, evaluate document correctness, link file checks to task requirements, retain reports internally across restarts, add commercial billing, or add provider/mobile support. The existing Windows preview remains unchanged until an accepted new build is distributed. Existing old Python 3.10 environment incompatibilities and signing requirements remain separate work.

## Development verification — 2026-12-04

- New inspection tests (six) and native backend inventory/invalid archive tests (two): 8 passed on Python 3.10.9. The inventory now contains 57 allowed backend files, including the new inspector; no execution CLI/provider launcher was added.
- Artifact UI/IPC and existing security/retired-feature tests: 20 passed on Node 22.18.0. Changed JS entry points passed syntax checks. These are source tests, not a native Electron dialog acceptance run.
- Broader focused Python run covering existing desktop verification, composition, engine and brain plus the initial inspector tests: 104 tests, 103 passed and one platform-specific skip. The new PNG test was then verified in the focused group above.
- Existing verification-I/O regression encountered Windows sandbox EPERM when creating a symlink; the incomplete run was interrupted, not reported as passed. Offline npm install could not retrieve an uncached package. Full Electron/browser/native installation acceptance remains unrun. No Provider calls, production deployments or canonical state initialization were performed.

## Second slice — 2026-12-05 (development source)

All five agreed development areas now have a bounded local implementation. This is not a production-release claim.

| Area | Implemented behavior |
| --- | --- |
| Work and requirements | Local SQLite work records, explicit goal, versioned numeric/required-literal/human criteria, work status chosen by the user, native-selected file snapshots, SHA-256, earlier versions, per-artifact results, separate manually imported AI opinions, JSON export. Re-selecting changed file invalidates human review; new literal criteria require a fresh scan. |
| Document/data adapters | DOCX main-body paragraphs, tables, words, exact phrase, section page dimensions (rounded mm); XLSX declared worksheet count, row and data element counts, formula/error/cache counts, capped simple SUM reconciliation of cached numeric values; PPTX slide count, paragraphs, dimensions and limited unrotated/ungrouped object bounds. CSV/TSV/JSON/TXT/MD/PNG/PDF initial checks preserved. |
| Personal knowledge | Explicit notes and user-recorded lessons linked to work/version. Generate a provider-neutral request draft using only selected notes, copy after review. No automatic AI send or evidence promotion. |
| Reusable work | Save goal and criteria as named workflow, repeat creates a fresh OPEN work with new requirement IDs, without old artifacts, reviews, opinions or provider permissions. Existing provider scheduling remains independent; personal workflow repeats are user-triggered. |
| General-user UI | Dedicated bilingual personal workspace, simplified navigation, starter drafts for report/data/presentation, work list, artifact and review history, user close/reopen, knowledge and workflow controls. Existing developer conversations remain available. Native file and export dialogs retain user control. |

### Limits and release acceptance

- Reported results apply to selected file snapshots, not an unobserved current file. Earlier snapshots and requirements are retained; no overall verified-completion claim is made. Files are read-only and full contents/paths are not stored in the personal records. Work, notes and explicitly imported opinions are user-authored local data.
- Literal search is exact, case-sensitive, in UTF-8 text or supported Word body/PowerPoint slide paragraphs (not PDF, XLSX, images, headers or speaker notes). Content accuracy and source validity are not inferred.
- XLSX only compares up to 100 candidate formulas per workbook and at most 10,000 cells in a supported single-range SUM; no formula engine or general recalculation. Counts for checked SUM and mismatches distinguish covered from unverified. PPTX geometry is not rendered text overflow detection. PDF page rendering and pixel/layout checks remain unimplemented. Full Office/A4 rendered acceptance requires a separate supported rendering dependency and real-document fixtures.
- No automatic provider account connection, AI opinion generation, sending, remote sync, or scheduled personal execution is added. The original release remains unchanged.

### Verification

- Focused engine/verification/composition/brain/bundle run: 111 tests, 110 passed and 1 platform skip. Later changes to format metrics and experience/status were verified by the latest 10 personal/artifact tests, all passed. Node UI/IPC/security/retired-feature group: 22 passed. Counts overlap; do not add them as unique coverage.
- Real OpenPyXL-generated spreadsheet checked locally: formula without cached result correctly surfaced as missing cache; no fabricated recalculation. Synthetic DOCX/PPTX and spreadsheet fixtures exercise supported fields and deliberate mismatches.
- Changed JavaScript syntax and Git whitespace checks passed. Native Electron/browser acceptance remains unrun: Electron and Playwright not installed; npm install failed (npm exit handler error in the restricted environment). Company bootstrap still fails due existing Python 3.10 syntax incompatibility; Harness is uninitialized. No canonical state initialized, no provider calls or production deployment.

## Installed Windows acceptance

The isolated Windows QA runner is `desktop/tools/windows-install-qa.ps1`.
It needs Python >=3.12 for staging, the pinned official Python 3.13.16
embeddable ZIP, Node/npm with registry access and a clean Windows runner.
It creates a fresh out-of-checkout build, installs the resulting unsigned
NSIS package, compares the installed EXE, ASAR and complete engine inventory
with the staged release, exercises the installed Electron renderer and IPC
using synthetic data, verifies persistence across restart and uninstalls.
Only file picker and save-dialog selections are substituted in the UI test.

The runner writes `evidence/install-receipt.json` and UI results/screenshots
when reached. A syntax check or a source test is not an installed-app PASS.
Run this on a disposable Windows runner, never over an existing user install.

Status (2026-12-05): native acceptance NOT RUN. Local npm and Python upstream
download hostnames could not resolve; the required dependencies and archive
were not available. No installer was produced or installed. The focused
Python (10) and Node (6) source tests passed; the QA scripts parsed successfully.
