# Engineering Quality Kit v1

This package derives policy and evidence for existing Company Projects and Harness Tasks. It does not own Task state, Review verdicts, Findings, Evidence, or the Company delivery decision.

## Quality policy

`decide_quality` returns LITE, STANDARD, or STRICT with matched rules and required checks/perspectives. High-impact paths or auth/payment/migration/security work is STRICT; documentation-only work is LITE; other work is STANDARD. A Project minimum may raise, never lower, the level. New Project-bound frontend/backend/architecture work automatically receives an AUTO decision through `request_work` and the PM `plan_project` path; frontend/backend default to the two supported profiles unless an explicit supported profile is supplied. Non-engineering Phase 1 roles retain their existing artifact/Review contracts, and historical Tasks without this field remain legacy/unset. The decision is stored in the existing Task validation contract, which the Context Planner already treats as mandatory context.

Each required engineering check becomes an ordinary Harness `test` run, with exact Artifact hash and checked project-tree hash in its summary. The project-tree hash excludes only generated/volatile directories such as `.git`, `node_modules`, `build` and `_workspace`; source changes invalidate the check at the delivery boundary. FAIL creates an ordinary Finding via `record_check`; NOT_AVAILABLE/ERROR cannot become PASS. Each required perspective must be a separate exact-Artifact governed Review Task using `review_perspective=...`. The existing Company delivery predicate re-reads current records at transition time and returns missing/failed reasons. A replacement Artifact must inherit at least the old requirements. Review PASS does not close Findings or override another failed check.

The check target must equal the exact Project Artifact's declared `entrypoint`; merely scanning any directory in the repository is not sufficient. The check profile must equal the canonical Producer Task's stack profile. The Gate re-resolves the Artifact and compares its entrypoint, source hash, and profile with the latest Test on every transition. It also separately requires a current PASS for the Task's exact `test_command`: an engineering check PASS cannot hide a failed unit test. A missing/ambiguous entrypoint fails closed. React convention accessibility checks cover image `alt`, explicit input labels, and semantic click targets only; their PASS is not a full accessibility audit. Phase 2's rendered-browser accessibility QA remains separate and authoritative when required by the Project contract.

## Metric definitions

`project_metrics(root, project_id)` is read-only. Project lead time is intake `created_at` to the first `RELEASE_READY` transition. Rework counts `project_rework` rows, not infrastructure retries. First-pass governed Review uses the earliest governed Review run per Project Task, but the rate is unavailable until all review Tasks have recorded outcomes. First-pass Test uses the earliest canonical Test run per Task; it is **not** automatically Functional QA. A missing denominator is `null`, never 0%. Visual/UX/Functional first-pass rates and escaped defects remain `null` where current provenance cannot establish them. RuntimeAssignment count is not equated with actual Provider calls. Token/cost and historical pre-EQK baseline remain unavailable without actual records. No metric controls a Gate.

## Security pack

`python -m engineering_quality security --root PROJECT --stack react-ts --tool npm-audit --required` runs a bounded, count-only adapter. The stack catalogue also includes Gitleaks, Semgrep and (when a container image exists) Trivy. Spring Java uses a Gradle `dependencyCheckAnalyze` entrypoint when that plugin/wrapper is present. Tool discovery is explicit. Install/configure binaries through the target host's normal package policy; this kit does not auto-install tools, disable Chromium/tool sandboxes, or download unpinned CI scripts. Missing optional tools are `NOT_AVAILABLE`; missing required tools are `FAIL`. Scanner stdout/stderr is never recorded as Evidence because it may contain secrets.

## Profiles, conventions, projections

`spring-java` and `react-ts` are the only v1 scaffolds. Preview before `--apply`; any existing file conflict aborts. The scaffold records profile version, Project, Task, paths and content hash and has `qa_status=NOT_RUN`. Convention checks are small, deterministic architecture/accessibility rules, not replacements for unit tests or browser QA. A failed check can be recorded as a canonical Test/Finding by the existing Harness adapter.

Projection previews `AGENTS.md`, CI workflow and `.ai-company/quality-profile.json` against the expected policy. Drift is reported by hash; `--apply` creates missing files only and refuses to overwrite human edits. Project-local files are projections, never the Company policy source. Hooks are optional convenience, not a security boundary.

Phase 2's actual screenshot Review remains governed; its VISUAL/UX/RESPONSIVE/ACCESSIBILITY criteria now come from the same static perspective catalogue. This does not add a second Review engine.
