# Approval-alert regression reconciliation — 2026-11-18

Scope: reproduce and correct the three remaining desktop approval-alert test
failures. No production renderer, approval handler, Provider runtime, permission
policy, database or user profile is changed by this fix.

## Root causes

| Failing test | Actual cause | Correction |
| --- | --- | --- |
| `refinement.test.cjs`: pending approval navigation | Expected the old sidebar `local-approval-open` action. Current rows use `local-attention-open` and bind the project, session, run and request. | Exercise the current row action with all identifiers; require rejection for foreign, stale or missing identifiers. |
| `desktop-refinement-browser.test.cjs`: attention updates outside search | Counted every button in the attention section, including the project-scope toggle; selected the first button rather than the actual approval row. | Count exactly two alert rows, separately retain the scope-toggle assertion, and open the exact pending session with the keyboard. |
| `desktop-refinement-browser.test.cjs`: many long titles | The attention section already exists when empty in a multi-project workspace. Waiting for the section did not wait for the asynchronous event/render; counting all buttons also included the scope toggle. | Wait for exactly 14 real alert rows, retain all scrolling/overflow checks, and select the exact failed session after collapsing the sidebar. |

The pending-approval browser case also waits for the exact row update after
injecting a stale run and checks that the stale approval disappears while the
unrelated error remains. No wait is replaced by a fixed sleep.

## Preserved and strengthened expectations

- Search does not hide actionable alerts; another project's private title stays
  hidden unless the user explicitly changes project scope.
- Keyboard navigation opens and focuses the correct pending approval. The actual
  approval controls retain the expected run/request identifiers.
- Alert navigation is read-only: no execution, retry, stop, configuration or
  approval operation is issued, and drafts, consent and local source state remain
  unchanged. A real second project is included in the isolation fixture.
- Foreign projects, replaced executions, replaced requests and missing binding
  fields reject without changing selection or focus.
- Long titles still fit the bounded, scrollable attention list and remain usable
  from a collapsed sidebar.

## Verification

Baseline: the two affected files reproduce **10 PASS / 3 FAIL / 0 SKIP**.
Corrected targeted run: **13 PASS / 0 FAIL / 0 SKIP**. Independent read-only review
found no actionable issue or weakened expectation; its independent unit run
passed all four cases. Browser verification used the existing bundled Playwright.

Mutation check: five temporary, in-memory variants removed project/run/request
checks, bypassed the project scope or inserted an approval call. The corrected
test rejected all five variants with assertion failures. Repository production
code was never modified by this experiment. These intentional failures are guard
effectiveness evidence, not failures of the normal product regression.

Final full desktop regression: **974 PASS / 0 FAIL / 0 SKIP**. Command:
`node --test --test-concurrency=2 desktop/tests/*.test.cjs`, with
`PLAYWRIGHT_MODULE` and `ICON_SHARP_MODULE` pointing to the existing bundled
Playwright and icon rasterizer. Exit code 0; duration 441.75 seconds. Optional
tooling does not create an avoidable skip. Overlapping targeted/full runs must
not be added together as unique cases.

The first broader rerun cleared the original three cases and reported 972 PASS /
2 FAIL / 0 SKIP. The remaining two were existing diff-selection browser tests:
opening details requests a fresh snapshot and later replaces the diff DOM. The
test selected text before that render had finished, so the old selection was
correctly rejected. Its fixture now captures the old diff node when the synthetic
freshness response resolves and waits for that exact node to be replaced before
selecting. This does not change the renderer or bypass the real click path.

The changed-diff negative case now also requires the actual stale-diff alert;
previously an early missing-selection rejection could satisfy its unchanged-draft
assertion without exercising the intended guard. All 17 cases across the three
affected files then passed in three consecutive runs. These are repeated
stability runs, not 51 distinct tests. Independent read-only review accepted the
causal wait and stronger negative assertion without a material finding.

A subsequent full run reported 973 PASS / 1 FAIL / 0 SKIP: the compact-window
first-use test sampled the input and send-button bounds in separate evaluations
before an explicit font/layout readiness barrier. Its isolated rerun and twelve
layout probes passed. The test now waits for `document.fonts.ready` and two paint
frames and samples both controls plus overflow atomically. Both controls still
must have positive height, a nonnegative top and a bottom no greater than 512px;
horizontal overflow remains forbidden. Independent review found no weakened
contract. The four affected files pass all **24** targeted cases. The final full
run passed with these frozen test sources; the prior intermittent failures are
retained in the earlier logs rather than removed from the evidence.

`git diff` confirms that the implementation delta is limited to four test files
and verification documentation. No production behavior, authority, stored data
or permissions have been changed. No real Provider calls, installation, build or
deployment was performed.

Evidence: `C:/Dev/.artifacts/voruvi-approval-alerts-20261118/` contains baseline and
targeted logs, mutation results and full desktop logs (`full-desktop-verified.log`
is the final successful run). All execution fixtures
are synthetic; no real Provider request is authorized or executed. The separate
user QA window is not used as an automated test fixture or closed by this work.
