from __future__ import annotations

import unittest
import tempfile
from pathlib import Path
from types import SimpleNamespace

from supervisor.provider_policy import (
    ExecutionProfile,
    IndependentReviewLedger,
    IndependentVerificationDecision,
    Risk,
    Role,
    classify_risk,
    explorer_roi,
    role_for_capabilities,
    route,
)
from supervisor.adapters.base import Outcome
from supervisor.providers import (PolicyRuntime, planning_runtime,
                                  provider_runtime, runtime_for_route)
from supervisor.cli import _provider_name


class ProviderIndependentInvariantTest(unittest.TestCase):
    def test_cli_internal_fallback_is_codex(self):
        self.assertEqual("codex", _provider_name(SimpleNamespace(provider=None)))

    def test_low_and_normal_are_codex_only(self):
        for risk in (Risk.LOW, Risk.NORMAL):
            selected = route(Role.WORKER, risk)
            self.assertEqual("codex", selected.provider)
            self.assertEqual(ExecutionProfile.STANDARD_IMPLEMENTATION,
                             selected.execution_profile)

    def test_high_is_not_claude(self):
        selected = route(Role.INTERNAL_REVIEWER, Risk.HIGH)
        self.assertEqual("codex", selected.provider)
        self.assertEqual(ExecutionProfile.DEEP_INTERNAL_REVIEW,
                         selected.execution_profile)
        self.assertTrue(selected.read_only)

    def test_explorer_is_read_only_cheap_exploration(self):
        selected = route(Role.EXPLORER, Risk.NORMAL)
        self.assertEqual("codex", selected.provider)
        self.assertEqual(ExecutionProfile.CHEAP_EXPLORATION,
                         selected.execution_profile)
        self.assertTrue(selected.read_only)

    def test_generic_worker_is_never_downgraded_to_exploration(self):
        for risk in Risk:
            self.assertEqual(ExecutionProfile.STANDARD_IMPLEMENTATION,
                             route(Role.WORKER, risk).execution_profile)

    def test_claude_requires_explicit_justified_gate(self):
        with self.assertRaises(ValueError):
            route(Role.INDEPENDENT_REVIEWER, Risk.HIGH)
        with self.assertRaises(ValueError):
            route(Role.INDEPENDENT_REVIEWER, Risk.HIGH,
                  IndependentVerificationDecision(required=True))
        with self.assertRaises(ValueError):
            route(Role.INDEPENDENT_REVIEWER, Risk.HIGH,
                  IndependentVerificationDecision(True, "reason"))
        selected = route(
            Role.INDEPENDENT_REVIEWER, Risk.HIGH,
            IndependentVerificationDecision(True, "security boundary changed", "e1"))
        self.assertEqual("claude", selected.provider)
        self.assertTrue(selected.read_only)

    def test_duplicate_claude_review_of_same_evidence_is_denied(self):
        ledger = IndependentReviewLedger()
        decision = IndependentVerificationDecision(True, "independent value", "same")
        self.assertTrue(ledger.reserve(decision))
        self.assertFalse(ledger.reserve(decision))
        self.assertTrue(ledger.reserve(
            IndependentVerificationDecision(True, "rework evidence", "new")))

    def test_duplicate_review_denial_survives_process_ledger_rotation(self):
        with tempfile.TemporaryDirectory() as temporary:
            decision = IndependentVerificationDecision(
                True, "independent value", "same-package")
            self.assertTrue(IndependentReviewLedger(Path(temporary)).reserve(decision))
            self.assertFalse(IndependentReviewLedger(Path(temporary)).reserve(decision))

    def test_dead_pending_review_claim_is_recoverable(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            decision = IndependentVerificationDecision(
                True, "independent value", "recoverable-package")
            self.assertTrue(IndependentReviewLedger(directory).reserve(decision))
            marker = next(directory.glob("*.reviewed"))
            marker.write_text("pending:999999999\n", encoding="utf-8")
            recovered = IndependentReviewLedger(directory)
            self.assertFalse(recovered.contains("recoverable-package"))
            self.assertTrue(recovered.reserve(decision))

    def test_role_is_derived_from_capability_not_provider(self):
        self.assertEqual(Role.EXPLORER, role_for_capabilities(["repo.analyze"]))
        self.assertEqual(Role.WORKER, role_for_capabilities(["code.modify"]))
        self.assertEqual(Role.INTERNAL_REVIEWER,
                         role_for_capabilities(["quality.review"]))

    def test_explorer_is_selective_and_uses_existing_roi_gate(self):
        self.assertFalse(explorer_roi(file_count=5000, uncertain=False).allowed)
        self.assertFalse(explorer_roi(file_count=10, uncertain=True).allowed)
        self.assertTrue(explorer_roi(file_count=5000, uncertain=True).allowed)

    def test_risk_is_company_semantic_not_provider(self):
        self.assertEqual(Risk.HIGH, classify_risk("authorization boundary", []))
        self.assertEqual(Risk.NORMAL, classify_risk("add endpoint", ["code.modify"]))
        self.assertEqual(Risk.LOW, classify_risk("오타 수정", ["code.modify"]))


class ProviderProfileBoundaryTest(unittest.TestCase):
    def test_root_planning_uses_medium_codex_profile(self):
        runtime = planning_runtime()
        self.assertEqual("gpt-6-sol", runtime.model)
        self.assertEqual("medium", runtime.reasoning)

    def test_generic_worker_is_explicit_despite_ignored_user_config(self):
        runtime = provider_runtime()
        self.assertEqual("gpt-6-sol", runtime.model)
        self.assertEqual("medium", runtime.reasoning)

    def test_company_profile_resolves_to_codex_details_only_at_boundary(self):
        runtime = runtime_for_route(route(Role.EXPLORER, Risk.NORMAL))
        self.assertEqual("codex", runtime.name)
        self.assertEqual("gpt-6-luna", runtime.model)
        self.assertEqual("medium", runtime.reasoning)

    def test_internal_reviewer_uses_deep_codex_profile(self):
        runtime = runtime_for_route(route(Role.INTERNAL_REVIEWER, Risk.HIGH))
        self.assertEqual("gpt-6-sol", runtime.model)
        self.assertEqual("medium", runtime.reasoning)

    def test_high_is_invocation_local_and_requires_reason(self):
        selected = route(Role.INTERNAL_REVIEWER, Risk.HIGH)
        with self.assertRaisesRegex(ValueError, "task-local reason"):
            runtime_for_route(selected, reasoning_override="high")
        elevated = runtime_for_route(
            selected, reasoning_override="high",
            escalation_reason="critical transaction consistency review")
        self.assertEqual("high", elevated.reasoning)
        self.assertEqual("medium", runtime_for_route(selected).reasoning)
        self.assertEqual("high", planning_runtime(
            reasoning_override="high",
            escalation_reason="cross-system architecture migration").reasoning)
        self.assertEqual("medium", planning_runtime().reasoning)

    def test_explorer_cannot_escalate_luna_to_high(self):
        with self.assertRaisesRegex(ValueError, "Sol execution profile"):
            runtime_for_route(route(Role.EXPLORER, Risk.HIGH),
                              reasoning_override="high",
                              escalation_reason="security investigation")

    def test_codex_reasoning_override_does_not_change_claude(self):
        with self.assertRaisesRegex(ValueError, "cannot apply to Claude"):
            provider_runtime("claude", reasoning_override="high",
                             escalation_reason="independent review")


class PolicyRuntimeTest(unittest.TestCase):
    def agent(self, capabilities, permissions):
        return SimpleNamespace(capabilities=capabilities, permissions=permissions,
                               human_only=[], instructions="", agent_id="a")

    def factory(self, calls):
        class Fake:
            def __init__(self, selected): self.selected = selected
            def run(self, **kwargs):
                calls.append((self.selected, tuple(kwargs["agent"].permissions)))
                text = ""
                if self.selected.role in {Role.INTERNAL_REVIEWER,
                                           Role.INDEPENDENT_REVIEWER}:
                    text = ('```json\n{"checked":["x"],"findings":[], '
                            '"requirement_coverage":{"AC-1":"ok"}}\n```')
                return Outcome(ok=True, status="COMPLETED", text=text)
        return Fake

    def test_explorer_and_internal_reviewer_permissions_are_read_only(self):
        calls = []
        runtime = PolicyRuntime(runtime_factory=self.factory(calls))
        for caps in (["repo.analyze"], ["quality.review"]):
            runtime.run(agent=self.agent(caps, ["Read", "Grep", "Bash", "Write"]),
                        repo=None, prompt="x", timeout=1)
        self.assertEqual(("Read", "Grep"), calls[0][1])
        self.assertEqual(("Read", "Grep"), calls[1][1])
        self.assertEqual("codex", calls[1][0].provider)

    def test_worker_keeps_write_and_strong_profile(self):
        calls = []
        runtime = PolicyRuntime(risk=Risk.LOW,
                                runtime_factory=self.factory(calls))
        runtime.run(agent=self.agent(["code.modify"], ["Read", "Write", "Bash"]),
                    repo=None, prompt="x", timeout=1)
        selected, permissions = calls[0]
        self.assertEqual(("Read", "Write", "Bash"), permissions)
        self.assertEqual(ExecutionProfile.STANDARD_IMPLEMENTATION,
                         selected.execution_profile)

    def test_low_and_normal_solo_are_company_root_without_child_agent(self):
        for risk in (Risk.LOW, Risk.NORMAL):
            calls = []
            runtime = PolicyRuntime(risk=risk, root_only=True,
                                    runtime_factory=self.factory(calls))
            runtime.run(agent=self.agent(["code.modify"], ["Read", "Write"]),
                        repo=None, prompt="small", timeout=1)
            self.assertEqual(Role.ROOT, calls[0][0].role)
            self.assertEqual(ExecutionProfile.STANDARD_IMPLEMENTATION,
                             calls[0][0].execution_profile)
            self.assertEqual("codex", calls[0][0].provider)

    def test_normal_selective_explorer_then_worker_is_codex_only(self):
        calls = []
        runtime = PolicyRuntime(risk=Risk.NORMAL,
                                runtime_factory=self.factory(calls))
        runtime.run(agent=self.agent(["repo.analyze"],
                                     ["Read", "Grep", "Write"]),
                    repo=None, prompt="find path", timeout=1)
        runtime.run(agent=self.agent(["code.modify"], ["Read", "Write"]),
                    repo=None, prompt="implement", timeout=1)
        self.assertEqual([Role.EXPLORER, Role.WORKER],
                         [selected.role for selected, _ in calls])
        self.assertEqual(["codex", "codex"],
                         [selected.provider for selected, _ in calls])
        self.assertEqual(("Read", "Grep"), calls[0][1])
        self.assertEqual(("Read", "Write"), calls[1][1])

    def test_explicit_quality_review_runs_internal_then_blind_claude(self):
        calls = []
        decision = IndependentVerificationDecision(
            True, "critical release", "evidence-a")
        runtime = PolicyRuntime(risk=Risk.HIGH, independent=decision,
                                runtime_factory=self.factory(calls))
        runtime.run(agent=self.agent(["security.review"], ["Read", "Write"]),
                    repo=None, prompt="security", timeout=1)
        runtime.run(agent=self.agent(["quality.review"], ["Read", "Write"]),
                    repo=None, prompt="independent", timeout=1)
        self.assertEqual(["codex", "codex", "claude"],
                         [c[0].provider for c in calls])
        self.assertEqual(Role.INTERNAL_REVIEWER, calls[1][0].role)
        self.assertEqual(Role.INDEPENDENT_REVIEWER, calls[2][0].role)
        self.assertTrue(calls[2][0].read_only)

    def test_claude_unavailable_does_not_become_task_failed(self):
        class Unavailable:
            def __init__(self, selected): self.selected = selected
            def run(self, **kwargs):
                if self.selected.provider == "codex":
                    return Outcome(
                        ok=True, status="COMPLETED",
                        text=('```json\n{"checked":["x"],"findings":[], '
                              '"requirement_coverage":{"AC-1":"ok"}}\n```'))
                return Outcome(ok=False, status="NOT_RUN", error="unavailable")
        runtime = PolicyRuntime(
            risk=Risk.HIGH,
            independent=IndependentVerificationDecision(True, "critical", "e"),
            runtime_factory=Unavailable)
        out = runtime.run(agent=self.agent(["quality.review"], ["Read"]),
                          repo=None, prompt="x", timeout=1)
        self.assertEqual("NOT_RUN", out.status)
        self.assertNotEqual("FAILED", out.status)

    def test_internal_finding_survives_independent_approval(self):
        class Reviews:
            def __init__(self, selected): self.selected = selected
            def run(self, **kwargs):
                finding = ([{"severity": "minor", "summary": "race"}]
                           if self.selected.provider == "codex" else [])
                return Outcome(
                    ok=True, status="COMPLETED",
                    text=('```json\n' + __import__("json").dumps({
                        "checked": [self.selected.provider],
                        "findings": finding,
                        "requirement_coverage": {"AC-1": "ok"},
                    }) + '\n```'))
        runtime = PolicyRuntime(
            risk=Risk.HIGH,
            independent=IndependentVerificationDecision(True, "critical", "e"),
            runtime_factory=Reviews)
        out = runtime.run(agent=self.agent(["quality.review"], ["Read", "Write"]),
                          repo=None, prompt="blind package", timeout=1)
        self.assertTrue(out.ok)
        self.assertIn("race", out.text)
        self.assertNotIn("blind package", str(runtime.records))
        self.assertEqual(["codex", "claude"],
                         [record["provider"] for record in runtime.records])

    def test_blocking_internal_finding_does_not_spend_claude(self):
        calls = []

        class Review:
            def __init__(self, selected): self.selected = selected
            def run(self, **kwargs):
                calls.append(self.selected.provider)
                return Outcome(
                    ok=True, status="COMPLETED",
                    text=('```json\n{"checked":["x"],"findings":['
                          '{"severity":"major","summary":"race"}],'
                          '"requirement_coverage":{"AC-1":"violated"}}\n```'))

        runtime = PolicyRuntime(
            risk=Risk.HIGH,
            independent=IndependentVerificationDecision(True, "critical", "e"),
            runtime_factory=Review)
        out = runtime.run(agent=self.agent(["quality.review"], ["Read"]),
                          repo=None, prompt="x", timeout=1)
        self.assertTrue(out.ok)
        self.assertEqual(["codex"], calls)
        self.assertEqual("REWORK_REQUIRED", runtime.records[0]["review_result"])

    def test_same_review_package_is_not_sent_to_claude_twice(self):
        calls = []
        runtime = PolicyRuntime(
            risk=Risk.HIGH,
            independent=IndependentVerificationDecision(True, "critical", "e"),
            runtime_factory=self.factory(calls))
        agent = self.agent(["quality.review"], ["Read"])
        first = runtime.run(agent=agent, repo=None, prompt="same", timeout=1)
        second = runtime.run(agent=agent, repo=None, prompt="same", timeout=1)
        self.assertTrue(first.ok)
        self.assertFalse(second.ok)
        self.assertEqual("NOT_RUN", second.status)
        self.assertEqual(["codex", "claude"],
                         [selected.provider for selected, _ in calls])

    def test_invalid_claude_output_does_not_consume_evidence_fingerprint(self):
        calls = []

        class SometimesInvalid:
            claude_calls = 0
            def __init__(self, selected): self.selected = selected
            def run(self, **kwargs):
                calls.append(self.selected.provider)
                if self.selected.provider == "claude":
                    SometimesInvalid.claude_calls += 1
                    if SometimesInvalid.claude_calls == 1:
                        return Outcome(ok=True, status="COMPLETED", text="not-json")
                return Outcome(
                    ok=True, status="COMPLETED",
                    text=('```json\n{"checked":["x"],"findings":[], '
                          '"requirement_coverage":{"AC-1":"ok"}}\n```'))

        runtime = PolicyRuntime(
            risk=Risk.HIGH,
            independent=IndependentVerificationDecision(True, "critical", "e"),
            runtime_factory=SometimesInvalid)
        agent = self.agent(["quality.review"], ["Read"])
        first = runtime.run(agent=agent, repo=None, prompt="same", timeout=1)
        second = runtime.run(agent=agent, repo=None, prompt="same", timeout=1)
        self.assertEqual("INVALID_OUTPUT", first.status)
        self.assertTrue(second.ok)
        self.assertEqual(["codex", "claude", "codex", "claude"], calls)

    def test_invalid_internal_review_never_calls_claude(self):
        calls = []

        class Invalid:
            def __init__(self, selected): self.selected = selected
            def run(self, **kwargs):
                calls.append(self.selected.provider)
                return Outcome(ok=True, status="COMPLETED", text="not-json")

        runtime = PolicyRuntime(
            risk=Risk.HIGH,
            independent=IndependentVerificationDecision(True, "critical", "e"),
            runtime_factory=Invalid)
        out = runtime.run(agent=self.agent(["quality.review"], ["Read"]),
                          repo=None, prompt="x", timeout=1)
        self.assertFalse(out.ok)
        self.assertEqual("INVALID_OUTPUT", out.status)
        self.assertEqual(["codex"], calls)

    def test_review_parser_prefers_real_artifact_over_trailing_example(self):
        calls = []

        class Reviews:
            def __init__(self, selected): self.selected = selected
            def run(self, **kwargs):
                calls.append(self.selected.provider)
                if self.selected.provider == "codex":
                    return Outcome(
                        ok=True, status="COMPLETED",
                        text=('```json\n{"checked":["real"],"findings":['
                              '{"severity":"major","summary":"REAL-BLOCKER"}],'
                              '"requirement_coverage":{"AC-1":"violated"}}\n```\n'
                              'example: ```json\n{"findings": []}\n```'))
                return Outcome(ok=True, status="COMPLETED", text="{}")

        runtime = PolicyRuntime(
            risk=Risk.HIGH,
            independent=IndependentVerificationDecision(True, "critical", "e"),
            runtime_factory=Reviews)
        out = runtime.run(agent=self.agent(["quality.review"], ["Read"]),
                          repo=None, prompt="x", timeout=1)
        self.assertTrue(out.ok)
        self.assertIn("REAL-BLOCKER", out.text)
        self.assertEqual(["codex"], calls)

    def test_review_parser_accepts_unfenced_json(self):
        calls = []

        class Unfenced:
            def __init__(self, selected): self.selected = selected
            def run(self, **kwargs):
                calls.append(self.selected.provider)
                return Outcome(
                    ok=True, status="COMPLETED",
                    text=('result: {"checked":["x"],"findings":[],'
                          '"requirement_coverage":{"AC-1":"ok"}}'))

        runtime = PolicyRuntime(runtime_factory=Unfenced)
        out = runtime.run(agent=self.agent(["quality.review"], ["Read"]),
                          repo=None, prompt="x", timeout=1)
        self.assertTrue(out.ok)
        self.assertEqual(["codex"], calls)

    def test_empty_or_error_json_is_not_a_review(self):
        for invalid in ("{}", '{"error":"rate limited"}'):
            calls = []

            class InvalidIndependent:
                def __init__(self, selected): self.selected = selected
                def run(self, **kwargs):
                    calls.append(self.selected.provider)
                    if self.selected.provider == "claude":
                        return Outcome(ok=True, status="COMPLETED", text=invalid)
                    return Outcome(
                        ok=True, status="COMPLETED",
                        text=('{"checked":["x"],"findings":[],'
                              '"requirement_coverage":{"AC-1":"ok"}}'))

            runtime = PolicyRuntime(
                risk=Risk.HIGH,
                independent=IndependentVerificationDecision(
                    True, "critical", "evidence"),
                runtime_factory=InvalidIndependent)
            agent = self.agent(["quality.review"], ["Read"])
            first = runtime.run(agent=agent, repo=None, prompt=invalid, timeout=1)
            second = runtime.run(agent=agent, repo=None, prompt=invalid, timeout=1)
            self.assertEqual("INVALID_OUTPUT", first.status)
            self.assertEqual("INVALID_OUTPUT", second.status)
            self.assertEqual(["codex", "claude", "codex", "claude"], calls)

    def test_invalid_checked_shape_releases_claim_without_exception(self):
        calls = []

        class InvalidShape:
            def __init__(self, selected): self.selected = selected
            def run(self, **kwargs):
                calls.append(self.selected.provider)
                checked = ([{"not": "hashable"}]
                           if self.selected.provider == "claude" else ["x"])
                return Outcome(
                    ok=True, status="COMPLETED",
                    text=__import__("json").dumps({
                        "checked": checked, "findings": [],
                        "requirement_coverage": {"AC-1": "ok"},
                    }))

        runtime = PolicyRuntime(
            risk=Risk.HIGH,
            independent=IndependentVerificationDecision(
                True, "critical", "evidence"),
            runtime_factory=InvalidShape)
        agent = self.agent(["quality.review"], ["Read"])
        first = runtime.run(agent=agent, repo=None, prompt="shape", timeout=1)
        second = runtime.run(agent=agent, repo=None, prompt="shape", timeout=1)
        self.assertEqual("INVALID_OUTPUT", first.status)
        self.assertEqual("INVALID_OUTPUT", second.status)
        self.assertEqual(["codex", "claude", "codex", "claude"], calls)

    def test_independent_review_must_cover_internal_requirements(self):
        for independent_coverage in ({}, {"AC-2": "ok"}):
            calls = []

            class MissingCoverage:
                def __init__(self, selected): self.selected = selected
                def run(self, **kwargs):
                    calls.append(self.selected.provider)
                    coverage = ({"AC-1": "ok"}
                                if self.selected.provider == "codex"
                                else independent_coverage)
                    return Outcome(
                        ok=True, status="COMPLETED",
                        text=__import__("json").dumps({
                            "checked": ["x"], "findings": [],
                            "requirement_coverage": coverage,
                        }))

            runtime = PolicyRuntime(
                risk=Risk.HIGH,
                independent=IndependentVerificationDecision(
                    True, "critical", "evidence"),
                runtime_factory=MissingCoverage)
            agent = self.agent(["quality.review"], ["Read"])
            first = runtime.run(agent=agent, repo=None, prompt="coverage", timeout=1)
            second = runtime.run(agent=agent, repo=None, prompt="coverage", timeout=1)
            self.assertEqual("INVALID_OUTPUT", first.status)
            self.assertEqual("INVALID_OUTPUT", second.status)
            self.assertEqual(["codex", "claude", "codex", "claude"], calls)


if __name__ == "__main__":
    unittest.main()
