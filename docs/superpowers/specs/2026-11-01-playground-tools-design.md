# Voruvi local Playground tools

Approved: connect Playground tools inside Voruvi; ordinary users select files and request processing in natural language, see actual result checks and save a new output. No Provider calls; existing grants, data, installation and source changes preserved.

Approaches: external Playground link loses conversation continuity; full repository/auth/engine merge increases risk; reuse narrow deterministic tool implementations behind a new local IPC boundary (chosen by user) preserves both products.

Scope: PDF merge, single PDF page extraction, PNG to A4 PDF, UTF-8 text cleanup. Conservative Korean/English intent matching, selected file order, unsupported/ambiguous operations fail with useful guidance. No model fallback. DOCX/server conversion, JPEG EXIF, OCR, PDF compression, HWPX, arbitrary file deletion and remote upload remain unsupported. No invented teammate activity.

Architecture: native picker issues short-lived opaque file tickets. A dedicated fixed worker reuses Playground PDF/text algorithms, receives only bytes and typed tool options, with resource/time limits. Outputs reopen and receive explicit format/page checks; independent parsers are used in tests. Native save uses exclusive creation and never overwrites. One project-independent file conversation accumulates turns in a new bounded metadata journal and private generated-output directory; no original contents, source paths or new knowledge are persisted. Existing SQLite/schema/grants remain untouched.

Gate: enabled only with --development-fixture, an explicit isolated test profile, and VORUVI_PLAYGROUND_LOCAL=1. This is PREPARATION_ONLY, not a bypass of Playground mobile/public gates. Disabled builds expose no runnable tool action. Native profile/environment is not a Provider authority. App-owned ticket/result IDs are not generic filesystem access.

UX: File work entry in existing sidebar; same conversation-centered application canvas. Request + attachments + send; output name, page count and actual checks first; technical history folded. Native save only on explicit user click. Initial file choices grant this operation's local read only, never Provider transfer or project write rights.

Completion: real synthetic files processed; native IPC/UI -> worker -> checks -> saved output; source hashes unchanged; duplicate/forged/expired/drifted inputs, unsupported intentions, timeouts, corrupt history and overwritten destinations rejected; restart history/result restoration; full Desktop and proportional Python regressions; separate Windows package and visual matrix; independent security review; no original Playground state changes, model calls, installer execution or commits.

Final implementation limits:128MiB total generated outputs and100turns; immutable metadata receipt, cache recheck plus full hash at export; same-user child process, no OS sandbox claim. Expected selected-file saving requires a filesystem supporting same-directory hardlinks. All final evidence under C:/Dev/.artifacts/voruvi-playground-20261101.
