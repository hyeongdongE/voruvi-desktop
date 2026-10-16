from __future__ import annotations

import json
import os
import re
import tempfile
import unittest

from supervisor import pipeline
from supervisor.adapters.base import Outcome
from supervisor.artifacts import (
    CODE_REVIEW, DESIGN_SPEC, IMPLEMENTATION, PRODUCT_BRIEF, TEST_EVIDENCE,
    UX_SPEC,
)
from supervisor.analyze import analyze
from supervisor.provider_policy import IndependentVerificationDecision, Risk
from supervisor.providers import PolicyRuntime
from supervisor.team import compose
from supervisor.workspace import open_workspace
from tests.test_supervisor_team import (
    BACKER, DESIGN, IMPL, PLANNER, REVIEW_BAD, REVIEW_OK, REVIEWER, TESTER,
    TESTS, UIER, UX, UXER, BRIEF, a_git_repo, an_agent,
)


class _Scenario:
    def __init__(self, repo, scripts, fail_once=None, unavailable_provider=None):
        self.repo = repo
        self.scripts = {key: list(value) for key, value in scripts.items()}
        self.fail_once = fail_once
        self.unavailable_provider = unavailable_provider
        self.calls = []

    def factory(self, selected):
        scenario = self

        class Runtime:
            def run(self, *, agent, repo, prompt, timeout):
                kind = re.search(r"\[내놓을 것: (\w+)\]", prompt).group(1)
                scenario.calls.append((selected, kind, tuple(agent.permissions)))
                if scenario.unavailable_provider == selected.provider:
                    return Outcome(ok=False, status="NOT_RUN", error="unavailable",
                                   provider_session_ref="")
                if scenario.fail_once == (selected.provider, kind):
                    scenario.fail_once = None
                    return Outcome(ok=False, status="TIMEOUT", error="session lost",
                                   provider_session_ref="dead-session")
                if kind == IMPLEMENTATION:
                    target = scenario.repo / "src" / "app.py"
                    target.write_text(target.read_text(encoding="utf-8")
                                      + "\n# provider-policy-e2e\n", encoding="utf-8")
                body = scenario.scripts[(selected.provider, kind)].pop(0)
                return Outcome(
                    ok=True, status="COMPLETED", provider_session_ref=(
                        f"{selected.provider}-{len(scenario.calls)}"),
                    text="```json\n" + json.dumps(body, ensure_ascii=False) + "\n```")

        return Runtime()


def _scripts(*, claude_reviews=None):
    scripts = {
        ("codex", PRODUCT_BRIEF): [BRIEF],
        ("codex", UX_SPEC): [UX, UX],
        ("codex", DESIGN_SPEC): [DESIGN, DESIGN],
        ("codex", IMPLEMENTATION): [IMPL, IMPL],
        ("codex", TEST_EVIDENCE): [TESTS, TESTS],
        ("codex", CODE_REVIEW): [REVIEW_OK, REVIEW_OK],
    }
    if claude_reviews is not None:
        scripts[("claude", CODE_REVIEW)] = list(claude_reviews)
    return scripts


class ProviderPolicyVerticalSliceTest(unittest.TestCase):
    def setUp(self):
        prior_home = os.environ.get("SUPERVISOR_HOME")
        os.environ["SUPERVISOR_HOME"] = tempfile.mkdtemp(
            prefix="provider-policy-home-")
        def restore_home():
            if prior_home is None:
                os.environ.pop("SUPERVISOR_HOME", None)
            else:
                os.environ["SUPERVISOR_HOME"] = prior_home
        self.addCleanup(restore_home)
        self.repo = a_git_repo({
            "src/app.py": "def f():\n    return 1\n",
            "tests/test_app.py": ("import unittest\n\nclass T(unittest.TestCase):\n"
                                  "    def test_ok(self): pass\n"),
        })
        self.workspace = open_workspace(self.repo)
        self.facts = analyze(self.repo)
        self.facts.test_command = "python -m unittest discover -s tests -q"
        self.team = compose(
            ["product.plan", "ux.design", "ui.design", "backend.implement",
             "test.run", "quality.review"],
            [an_agent(*item) for item in
             (PLANNER, UXER, UIER, BACKER, TESTER, REVIEWER)])

    def _run(self, runtime):
        return pipeline.run(
            self.workspace, "provider-independent change", facts=self.facts,
            team=self.team, adapter=runtime, echo=lambda *args: None,
            max_rework=2)

    def test_high_internal_review_only_completes_without_claude(self):
        scenario = _Scenario(self.repo, _scripts())
        result = self._run(PolicyRuntime(
            risk=Risk.HIGH, runtime_factory=scenario.factory))
        self.assertEqual("complete", result.verdict, result.rework_log)
        self.assertNotIn("claude", [route.provider for route, _, _ in scenario.calls])
        review = [route for route, kind, _ in scenario.calls
                  if kind == CODE_REVIEW]
        self.assertEqual("DEEP_INTERNAL_REVIEW", review[0].execution_profile.value)

    def test_claude_reject_then_codex_rework_preserves_lineage(self):
        scenario = _Scenario(
            self.repo, _scripts(claude_reviews=[REVIEW_BAD, REVIEW_OK]))
        runtime = PolicyRuntime(
            risk=Risk.HIGH,
            independent=IndependentVerificationDecision(
                True, "critical release acceptance", "evidence-package"),
            runtime_factory=scenario.factory)
        goal = "same-company-task"
        result = pipeline.run(
            self.workspace, goal, facts=self.facts, team=self.team,
            adapter=runtime, echo=lambda *args: None, max_rework=2)

        self.assertEqual(goal, result.goal)
        self.assertEqual("complete", result.verdict, result.rework_log)
        self.assertEqual(1, result.rework)
        implementations = [a for a in result.handoff.all()
                           if a.kind == IMPLEMENTATION]
        reviews = [a for a in result.handoff.all() if a.kind == CODE_REVIEW]
        self.assertEqual([1, 2], [a.version for a in implementations])
        self.assertEqual([1, 2], [a.version for a in reviews])
        self.assertTrue(all(a.stands_on for a in reviews))
        self.assertEqual(2, sum(1 for route, kind, _ in scenario.calls
                                if route.provider == "claude"
                                and kind == CODE_REVIEW))
        self.assertEqual(2, len({record["evidence_fingerprint"]
                                for record in runtime.records
                                if record["provider"] == "claude"}))
        self.assertEqual(
            ["REWORK_REQUIRED", "APPROVE"],
            [record["review_result"] for record in runtime.records
             if record["provider"] == "claude"])
        self.assertNotIn(goal, str(runtime.records))

    def test_codex_session_failure_retries_same_task_and_keeps_prior_evidence(self):
        scenario = _Scenario(
            self.repo, _scripts(), fail_once=("codex", IMPLEMENTATION))
        result = self._run(PolicyRuntime(
            risk=Risk.NORMAL, runtime_factory=scenario.factory))
        self.assertEqual("complete", result.verdict, result.rework_log)
        implementation_runs = [stage for stage in result.stages
                               if stage.kind == IMPLEMENTATION]
        self.assertEqual([1, 2], [stage.attempt for stage in implementation_runs])
        self.assertFalse(implementation_runs[0].ok)
        self.assertTrue(implementation_runs[1].ok)
        self.assertEqual(1, result.handoff.latest(PRODUCT_BRIEF).version)

    def test_claude_unavailable_blocks_verification_not_company_task_identity(self):
        scenario = _Scenario(
            self.repo, _scripts(), unavailable_provider="claude")
        runtime = PolicyRuntime(
            risk=Risk.HIGH,
            independent=IndependentVerificationDecision(
                True, "critical release acceptance", "evidence-package"),
            runtime_factory=scenario.factory)
        goal = "task-survives-provider-unavailability"
        result = pipeline.run(
            self.workspace, goal, facts=self.facts, team=self.team,
            adapter=runtime, echo=lambda *args: None, max_rework=1)
        self.assertEqual(goal, result.goal)
        self.assertEqual("blocked", result.verdict)
        self.assertIsNotNone(result.handoff.latest(IMPLEMENTATION))
        claude = [record for record in runtime.records
                  if record["provider"] == "claude"]
        self.assertTrue(claude)
        self.assertEqual({"NOT_RUN"}, {record["status"] for record in claude})
        self.assertTrue(all(record["provider_failure"] for record in claude))


if __name__ == "__main__":
    unittest.main()
