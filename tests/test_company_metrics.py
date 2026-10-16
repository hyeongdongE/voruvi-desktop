"""Stage C6 — Metrics + Decision Loop.

    LAUNCHED -> MEASURING -> MetricsSnapshot -> Decision Gate
             -> ITERATE / PIVOT / SCALE / KILL

## 여기서 거듭 확인하는 것

**임계값은 제품이 정한다.** 같은 숫자라도 어떤 기준을 선언했느냐에 따라
판정이 달라진다는 것을 확인한다 (`test_the_same_numbers_decide_differently`).
판정 코드에 상수가 있으면 그 상수가 모든 제품에 적용되는 진리가 되어 버린다.

**되돌리기 어려운 것은 승인 없이 넘어가지 않는다.** SCALE / PIVOT / KILL 은
사람이 `approvals` 에 남겨야 열린다. ITERATE 는 그렇지 않다.
"""

from __future__ import annotations

import unittest

from company import contracts, db, gates, metrics, state
from company.orchestrator import Orchestrator
from company.product import LeadError, ProductGTMLead, proposals, skills
from tests.company_fixtures import engineering_lineage
from tests.support import TempRepo
from tests.test_company_contracts import sample

LOGS = "제품 로그"

#: 이 제품이 스스로 정한 기준. 다른 제품은 다른 숫자를 쓴다.
#: activation 이 가설을 지탱하고(core), retention 은 다듬을 여지를 보고
#: (supporting), 유료 사용자가 0 이면 접기로 미리 정해 뒀다(stop).
CRITERIA = [
    contracts.criterion("activation", "at_least", 0.30, "7d", "core"),
    contracts.criterion("retention", "at_least", 0.40, "7d", "supporting"),
    contracts.criterion("paid_users", "at_most", 0, "7d", "stop"),
]

#: 전부 충족 - 키울 만하다.
STRONG = {"visitors": 5000, "signup": 900, "activation": 0.42,
          "retention": 0.55, "paid_users": 120, "revenue": 360000}

#: 가설은 서 있지만 재방문이 약하다 - 다듬는다.
WEAK_RETENTION = dict(STRONG, retention=0.21)

#: 가설이 무너졌다 - 방향을 다시 본다.
COLLAPSED = dict(STRONG, activation=0.06)

#: 미리 정해 둔 중단 조건에 걸렸다.
STOPPED = dict(STRONG, paid_users=0)


class MetricsTestBase(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        self.conn = db.connect(self.repo.root)
        self.addCleanup(self.conn.close)
        self.company = Orchestrator(self.conn)
        self.project_id = self.company.create_project("링크 저장")
        self.lead = ProductGTMLead(
            self.company, skills.FixtureSourceProvider({}))

    def save(self, artifact_type: str, **overrides) -> dict:
        if artifact_type == contracts.ENGINEERING_RESULT:
            # freshness 게이트가 출처를 본다. 명시 override 가 이긴다.
            overrides = {**engineering_lineage(self.company, self.project_id),
                         **overrides}
        payload = sample(artifact_type, self.project_id, **overrides)
        body = {k: v for k, v in payload.items()
                if k not in ("artifact_id", "project_id", "schema_version",
                             "artifact_type", "created_at")}
        return self.company.save_artifact(self.project_id, artifact_type, **body)

    def at_measuring(self, criteria: list[dict] = None) -> None:
        """게이트를 정직하게 통과해 MEASURING 까지 간다."""
        path = [state.DISCOVERY, state.VALIDATION, state.PRODUCT_READY,
                state.DESIGNING, state.DESIGN_READY, state.BUILDING,
                state.BUILD_READY, state.RELEASE_READY, state.LAUNCHED,
                state.MEASURING]
        for to_state in path:
            from_state = self.company.state_of(self.project_id)
            for artifact_type in self.company.required_for(to_state):
                if self.company.artifact(self.project_id, artifact_type) is None:
                    if artifact_type == contracts.PRODUCT_SPEC:
                        self.save(artifact_type, success_metrics=list(
                            CRITERIA if criteria is None else criteria))
                    else:
                        self.save(artifact_type)
            self.approve_if_needed(from_state, to_state)
            self.company.transition(self.project_id, to_state)

    def approve_if_needed(self, from_state: str, to_state: str) -> None:
        """사람이 승인한 상황을 흉내 낸다."""
        subject = gates.APPROVAL_REQUIRED.get((from_state, to_state))
        if subject is not None:
            db.record_approval(
                self.conn, self.project_id, subject, "사람", gates.APPROVED)

    def measure(self, values: dict, sample_size: int = 900) -> dict:
        return self.lead.measure(
            self.project_id, values, window="7d",
            sample_size=sample_size, source=LOGS)


# ================================================ 기준은 제품이 정한다

class CriteriaTest(unittest.TestCase):
    def test_the_decision_module_holds_no_thresholds(self):
        """판정 코드에 숫자가 있으면 그것이 모든 제품의 진리가 된다."""
        import ast
        import pathlib

        source = pathlib.Path("company/metrics/decision.py").read_text(
            encoding="utf-8")
        numbers = [
            node.value for node in ast.walk(ast.parse(source))
            if isinstance(node, ast.Constant)
            and isinstance(node.value, (int, float))
            and not isinstance(node.value, bool)
        ]
        self.assertEqual(numbers, [], f"임계값이 박혀 있다: {numbers}")

    def test_a_criterion_reads_in_both_directions(self):
        at_least = contracts.criterion("activation", "at_least", 0.3)
        self.assertTrue(contracts.criterion  # 계약 함수가 존재한다
                        and metrics.criteria_of({"success_metrics": [at_least]}))
        from company.contracts.criterion import holds
        self.assertTrue(holds(at_least, 0.3))
        self.assertFalse(holds(at_least, 0.29))

        at_most = contracts.criterion("paid_users", "at_most", 0)
        self.assertTrue(holds(at_most, 0))
        self.assertFalse(holds(at_most, 1))

    def test_criteria_must_keep_the_contract(self):
        broken = dict(contracts.criterion("activation", "at_least", 0.3))
        broken["direction"] = "대충"
        payload = contracts.new(
            contracts.PRODUCT_SPEC, 1, problem="p", scope=[],
            acceptance_criteria=["a"], non_goals=[], success_metrics=[broken])
        self.assertTrue(
            any("direction" in p for p in contracts.problems(payload)))


class AssessmentTest(unittest.TestCase):
    def assess(self, values: dict, criteria: list[dict] = None):
        return metrics.assess(
            {"success_metrics": list(CRITERIA if criteria is None else criteria)},
            {"metrics": dict(values)},
        )

    def test_strong_numbers_point_at_scale(self):
        self.assertEqual(self.assess(STRONG).outcome, metrics.SCALE)

    def test_weak_supporting_metric_points_at_iterate(self):
        assessment = self.assess(WEAK_RETENTION)
        self.assertEqual(assessment.outcome, metrics.ITERATE)
        self.assertEqual(
            [c.criterion["metric"] for c in assessment.concerns()], ["retention"])

    def test_a_collapsed_core_metric_points_at_pivot(self):
        assessment = self.assess(COLLAPSED)
        self.assertEqual(assessment.outcome, metrics.PIVOT)
        self.assertTrue(any("activation" in reason
                            for reason in assessment.reasons))

    def test_the_declared_stop_condition_points_at_kill(self):
        self.assertEqual(self.assess(STOPPED).outcome, metrics.KILL)

    def test_the_stop_condition_outranks_everything_else(self):
        """접기로 미리 정해 둔 선이 가장 먼저다."""
        both = dict(COLLAPSED, paid_users=0)
        self.assertEqual(self.assess(both).outcome, metrics.KILL)

    def test_a_broken_core_outranks_a_weak_supporting(self):
        both = dict(COLLAPSED, retention=0.1)
        self.assertEqual(self.assess(both).outcome, metrics.PIVOT)

    def test_the_same_numbers_decide_differently_per_project(self):
        """임계값이 제품의 것이라는 말은 이런 뜻이다."""
        lenient = [contracts.criterion("activation", "at_least", 0.05, "7d", "core")]
        strict = [contracts.criterion("activation", "at_least", 0.90, "7d", "core")]
        self.assertEqual(self.assess(COLLAPSED, lenient).outcome, metrics.SCALE)
        self.assertEqual(self.assess(COLLAPSED, strict).outcome, metrics.PIVOT)

    def test_custom_metrics_work_the_same_way(self):
        """제품마다 중요한 지표가 다르다. 핵심 6개에 갇히지 않는다."""
        criteria = [contracts.criterion("saved_links", "at_least", 5, "7d", "core")]
        self.assertEqual(
            self.assess({"saved_links": 9}, criteria).outcome, metrics.SCALE)
        self.assertEqual(
            self.assess({"saved_links": 2}, criteria).outcome, metrics.PIVOT)

    def test_assessment_is_deterministic(self):
        first = self.assess(WEAK_RETENTION)
        second = self.assess(WEAK_RETENTION)
        self.assertEqual(first.outcome, second.outcome)
        self.assertEqual(first.reasons, second.reasons)

    def test_no_criteria_means_no_judgement(self):
        with self.assertRaises(metrics.UndecidableError) as ctx:
            self.assess(STRONG, [])
        self.assertIn("success_metrics", str(ctx.exception))

    def test_a_missing_metric_means_no_judgement(self):
        """없는 것을 그럴듯하게 채우면 그때부터 숫자는 장식이다."""
        with self.assertRaises(metrics.UndecidableError) as ctx:
            self.assess({"visitors": 10})
        self.assertIn("activation", str(ctx.exception))

    def test_the_assessment_shows_its_work(self):
        text = self.assess(WEAK_RETENTION).report()
        self.assertIn("retention", text)
        self.assertIn(metrics.ITERATE, text)


# ==================================================== 측정 기록

class MeasureTest(MetricsTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.at_measuring()

    def test_numbers_are_stored_as_an_artifact(self):
        snapshot = self.measure(STRONG)
        self.assertEqual(snapshot["artifact_type"], contracts.METRICS_SNAPSHOT)
        self.assertEqual(contracts.problems(snapshot), [])
        self.assertEqual(
            snapshot, self.company.artifact(
                self.project_id, contracts.METRICS_SNAPSHOT))

    def test_the_core_six_and_custom_metrics_both_fit(self):
        snapshot = self.measure(dict(STRONG, saved_links=12))
        for name in contracts.metrics.CORE_METRICS:
            with self.subTest(metric=name):
                self.assertIn(name, snapshot["metrics"])
        self.assertEqual(snapshot["metrics"]["saved_links"], 12)

    def test_a_snapshot_without_a_source_is_refused(self):
        """어디서 나온 숫자인지 없으면 측정이 아니라 짐작이다."""
        with self.assertRaises(contracts.ArtifactError):
            self.company.save_artifact(
                self.project_id, contracts.METRICS_SNAPSHOT,
                window="7d", metrics={"activation": 0.4}, sample_size=10)

    def test_non_numeric_values_are_refused(self):
        with self.assertRaises(contracts.ArtifactError) as ctx:
            self.company.save_artifact(
                self.project_id, contracts.METRICS_SNAPSHOT,
                window="7d", metrics={"activation": "좋음"},
                sample_size=10, source=LOGS)
        self.assertIn("activation", str(ctx.exception))

    def test_measuring_only_happens_in_measuring(self):
        other = self.company.create_project("아직 안 나온 제품")
        with self.assertRaises(LeadError):
            self.lead.measure(other, STRONG, "7d", 10, LOGS)

    def test_the_run_is_recorded(self):
        self.measure(STRONG)
        notes = [row["note"] for row in self.lead.runs(self.project_id)]
        self.assertTrue(any("측정" in note for note in notes))


# ============================================== 판정 -> DecisionRecord

class DecisionRecordTest(MetricsTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.at_measuring()

    def decide(self, values: dict, hypothesis: str = "다음 구간에 다시 본다") -> dict:
        self.measure(values)
        return self.lead.record_metric_decision(self.project_id, hypothesis)

    def test_the_decision_follows_the_numbers(self):
        for values, outcome in ((STRONG, "scale"), (WEAK_RETENTION, "iterate"),
                                (COLLAPSED, "pivot"), (STOPPED, "kill")):
            with self.subTest(outcome=outcome):
                project = self.project_id
                self.project_id = self.company.create_project(f"제품-{outcome}")
                self.at_measuring()
                record = self.decide(values)
                self.assertEqual(record["decision"], outcome)
                self.project_id = project

    def test_the_record_links_the_snapshot_and_the_next_step(self):
        snapshot = self.measure(WEAK_RETENTION)
        record = self.lead.record_metric_decision(
            self.project_id, "온보딩 한 단계를 줄이고 재방문을 다시 본다")
        self.assertEqual(record["metrics_ref"], snapshot["artifact_id"])
        self.assertIn("온보딩", record["next_hypothesis"])
        self.assertTrue(record["rationale"])
        self.assertEqual(contracts.problems(record), [])

    def test_a_decision_without_a_next_step_is_refused(self):
        self.measure(WEAK_RETENTION)
        with self.assertRaises(LeadError):
            self.lead.record_metric_decision(self.project_id, "   ")

    def test_deciding_without_a_measurement_is_refused(self):
        with self.assertRaises(LeadError):
            self.lead.record_metric_decision(self.project_id, "다음")

    def test_deciding_without_criteria_is_refused(self):
        """기준이 사라지면 판정도 사라진다.

        C6.5 부터 기준 없이는 출시 자체가 막히므로, 여기서는 출시한 뒤에
        기준이 빠진 명세가 들어온 상황을 만든다.
        """
        self.company.save_artifact(
            self.project_id, contracts.PRODUCT_SPEC,
            problem="p", scope=[], acceptance_criteria=["a"], non_goals=[])
        self.measure(STRONG)
        with self.assertRaises(metrics.UndecidableError):
            self.lead.record_metric_decision(self.project_id, "다음")


# ==================================================== Decision Gate

class DecisionGateTest(MetricsTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.at_measuring()

    def prepare(self, values: dict) -> dict:
        self.measure(values)
        return self.lead.record_metric_decision(
            self.project_id, "다음 구간에 같은 지표를 다시 본다")

    def approve(self, to_state: str) -> None:
        self.approve_if_needed(state.MEASURING, to_state)

    def test_iterate_needs_no_human_approval(self):
        self.prepare(WEAK_RETENTION)
        self.company.transition(self.project_id, state.ITERATING)
        self.assertEqual(
            self.company.state_of(self.project_id), state.ITERATING)

    def test_scale_is_blocked_until_a_human_approves(self):
        self.prepare(STRONG)
        with self.assertRaises(gates.GateError) as ctx:
            self.company.transition(self.project_id, state.SCALE)
        self.assertIn("scale investment", str(ctx.exception))
        self.assertEqual(self.company.state_of(self.project_id), state.MEASURING)

        self.approve(state.SCALE)
        self.company.transition(self.project_id, state.SCALE)
        self.assertEqual(self.company.state_of(self.project_id), state.SCALE)

    def test_pivot_is_blocked_until_a_human_approves(self):
        self.prepare(COLLAPSED)
        with self.assertRaises(gates.GateError):
            self.company.transition(self.project_id, state.PIVOT)
        self.approve(state.PIVOT)
        self.company.transition(self.project_id, state.PIVOT)
        self.assertEqual(self.company.state_of(self.project_id), state.PIVOT)

    def test_shutting_down_is_blocked_until_a_human_approves(self):
        self.prepare(STOPPED)
        with self.assertRaises(gates.GateError):
            self.company.transition(self.project_id, state.KILLED)
        self.approve(state.KILLED)
        self.company.transition(self.project_id, state.KILLED)
        self.assertEqual(self.company.state_of(self.project_id), state.KILLED)

    def test_a_decision_that_contradicts_the_numbers_is_blocked(self):
        """숫자를 옆에 두고 다른 결론을 적을 수 있으면 숫자는 장식이다."""
        snapshot = self.measure(COLLAPSED)   # 기준대로면 pivot
        self.company.save_artifact(
            self.project_id, contracts.DECISION_RECORD,
            question="q", decision="scale", rationale="느낌이 좋다",
            evidence=[contracts.claim("좋다", ["관측"], LOGS, 0.5)],
            metrics_ref=snapshot["artifact_id"],
            next_hypothesis="계속 키운다")
        self.approve(state.SCALE)

        with self.assertRaises(gates.GateError) as ctx:
            self.company.transition(self.project_id, state.SCALE)
        self.assertIn("측정과 다르다", str(ctx.exception))
        self.assertEqual(self.company.state_of(self.project_id), state.MEASURING)

    def test_a_decision_not_linked_to_the_measurement_is_blocked(self):
        self.measure(WEAK_RETENTION)
        self.company.save_artifact(
            self.project_id, contracts.DECISION_RECORD,
            question="q", decision="iterate", rationale="r",
            evidence=[contracts.claim("좋다", ["관측"], LOGS, 0.5)],
            next_hypothesis="다음")
        with self.assertRaises(gates.GateError) as ctx:
            self.company.transition(self.project_id, state.ITERATING)
        self.assertIn("metrics_ref", str(ctx.exception))

    def test_a_decision_without_a_next_hypothesis_is_blocked(self):
        snapshot = self.measure(WEAK_RETENTION)
        self.company.save_artifact(
            self.project_id, contracts.DECISION_RECORD,
            question="q", decision="iterate", rationale="r",
            evidence=[contracts.claim("좋다", ["관측"], LOGS, 0.5)],
            metrics_ref=snapshot["artifact_id"])
        with self.assertRaises(gates.GateError) as ctx:
            self.company.transition(self.project_id, state.ITERATING)
        self.assertIn("next_hypothesis", str(ctx.exception))

    def test_numbers_the_model_made_up_are_blocked(self):
        """측정의 출처가 모델 자신이면 그것은 측정이 아니다."""
        snapshot = self.company.save_artifact(
            self.project_id, contracts.METRICS_SNAPSHOT,
            window="7d", metrics=dict(WEAK_RETENTION), sample_size=100,
            source="model")
        self.company.save_artifact(
            self.project_id, contracts.DECISION_RECORD,
            question="q", decision="iterate", rationale="r",
            evidence=[contracts.claim("좋다", ["관측"], LOGS, 0.5)],
            metrics_ref=snapshot["artifact_id"], next_hypothesis="다음")
        with self.assertRaises(gates.GateError) as ctx:
            self.company.transition(self.project_id, state.ITERATING)
        self.assertIn("짐작", str(ctx.exception))

    def test_iterating_returns_to_the_product_cycle(self):
        self.prepare(WEAK_RETENTION)
        self.company.transition(self.project_id, state.ITERATING)
        self.company.transition(self.project_id, state.PRODUCT_READY)
        self.assertEqual(
            self.company.state_of(self.project_id), state.PRODUCT_READY)


# ==================================================== 사람 승인

class HumanApprovalTest(MetricsTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.at_measuring()

    def test_release_needs_approval_too(self):
        """출시는 밖에 영향을 남긴다. 자동으로 넘어가지 않는다."""
        self.assertIn(
            (state.RELEASE_READY, state.LAUNCHED), gates.APPROVAL_REQUIRED)

    def test_a_turning_point_is_proposed_not_executed(self):
        self.measure(STRONG)
        self.lead.record_metric_decision(self.project_id, "다음")
        kinds = {p["kind"] for p in self.lead.proposals(self.project_id)}
        self.assertIn(proposals.SCALE, kinds)

    def test_the_proposal_names_the_subject_the_gate_asks_for(self):
        """제안과 승인이 다른 이름을 쓰면 이어지지 않는다."""
        self.measure(STOPPED)
        self.lead.record_metric_decision(self.project_id, "다음")
        subjects = {p["detail"]["subject"]
                    for p in self.lead.proposals(self.project_id)
                    if p["kind"] == proposals.KILL}
        self.assertEqual(
            subjects, {gates.APPROVAL_REQUIRED[(state.MEASURING, state.KILLED)]})

    def test_iterate_raises_no_proposal(self):
        self.measure(WEAK_RETENTION)
        self.lead.record_metric_decision(self.project_id, "다음")
        kinds = {p["kind"] for p in self.lead.proposals(self.project_id)}
        self.assertFalse(
            kinds & {proposals.SCALE, proposals.PIVOT, proposals.KILL})

    def test_recording_a_decision_approves_nothing(self):
        """제안은 승인이 아니다. approvals 는 사람이 채운다.

        (출시 승인은 여기 오기 전에 사람이 남긴 것이므로 그 수는 그대로다.)
        """
        before = len(db.rows(self.conn, "approvals", self.project_id))
        self.measure(STRONG)
        self.lead.record_metric_decision(self.project_id, "다음")
        self.assertEqual(
            len(db.rows(self.conn, "approvals", self.project_id)), before)

    def test_an_approval_for_another_subject_does_not_open_the_gate(self):
        self.measure(STRONG)
        self.lead.record_metric_decision(self.project_id, "다음")
        db.record_approval(
            self.conn, self.project_id, "major pivot", "사람", gates.APPROVED)
        with self.assertRaises(gates.GateError):
            self.company.transition(self.project_id, state.SCALE)

    def test_a_rejected_approval_does_not_open_the_gate(self):
        self.measure(STRONG)
        self.lead.record_metric_decision(self.project_id, "다음")
        db.record_approval(
            self.conn, self.project_id, "scale investment", "사람", "rejected")
        with self.assertRaises(gates.GateError):
            self.company.transition(self.project_id, state.SCALE)

    def test_another_projects_approval_does_not_carry_over(self):
        other = self.company.create_project("다른 제품")
        db.record_approval(
            self.conn, other, "scale investment", "사람", gates.APPROVED)
        self.measure(STRONG)
        self.lead.record_metric_decision(self.project_id, "다음")
        with self.assertRaises(gates.GateError):
            self.company.transition(self.project_id, state.SCALE)


# ============================================ 측정 전 판정은 그대로

class EarlierDecisionsUnaffectedTest(MetricsTestBase):
    """검증 단계(C3)의 PIVOT / KILL 은 측정을 요구하지 않는다."""

    def test_pivot_from_validation_still_works_without_metrics(self):
        self.company.transition(self.project_id, state.DISCOVERY)
        self.save(contracts.OPPORTUNITY_BRIEF)
        self.company.transition(self.project_id, state.VALIDATION)
        self.save(contracts.DECISION_RECORD, decision="pivot")
        self.company.transition(self.project_id, state.PIVOT)
        self.assertEqual(self.company.state_of(self.project_id), state.PIVOT)

    def test_kill_from_validation_needs_no_approval(self):
        self.company.transition(self.project_id, state.DISCOVERY)
        self.save(contracts.OPPORTUNITY_BRIEF)
        self.company.transition(self.project_id, state.VALIDATION)
        self.save(contracts.DECISION_RECORD, decision="kill")
        self.company.transition(self.project_id, state.KILLED)
        self.assertEqual(self.company.state_of(self.project_id), state.KILLED)


if __name__ == "__main__":
    unittest.main()
