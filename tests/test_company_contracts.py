"""Company 상태 기계와 Artifact 계약 — 저장소 없이 순수하게 검증한다.

DB 가 필요한 것(게이트·오케스트레이터)은 `tests/test_company.py` 에 있다.
"""

from __future__ import annotations

import unittest

from company import contracts, state
from tests.company_fixtures import design_body, feature, insight_for


# ========================================================== 상태 기계

class StateMachineTest(unittest.TestCase):
    def test_every_state_has_a_transition_rule(self):
        """규칙이 없는 상태가 있으면 그 상태에서 무엇이 되는지 아무도 모른다."""
        self.assertEqual(set(state.ALLOWED), set(state.ALL))

    def test_every_target_is_a_known_state(self):
        for from_state, targets in state.ALLOWED.items():
            for to_state in targets:
                with self.subTest(transition=f"{from_state}->{to_state}"):
                    self.assertIn(to_state, state.ALL)

    def test_every_state_has_next_action_text(self):
        self.assertEqual(set(state.NEXT_ACTION), set(state.ALL))

    def test_projects_start_at_idea(self):
        self.assertEqual(state.INITIAL, state.IDEA)

    def test_killed_is_terminal(self):
        self.assertEqual(state.ALLOWED[state.KILLED], frozenset())
        self.assertIn(state.KILLED, state.TERMINAL)

    def test_the_required_happy_path_is_allowed(self):
        path = [
            state.IDEA, state.DISCOVERY, state.VALIDATION, state.PRODUCT_READY,
            state.DESIGNING, state.DESIGN_READY, state.BUILDING,
            state.BUILD_READY, state.RELEASE_READY, state.LAUNCHED,
            state.MEASURING, state.ITERATING, state.PRODUCT_READY,
        ]
        for from_state, to_state in zip(path, path[1:]):
            with self.subTest(transition=f"{from_state}->{to_state}"):
                self.assertTrue(state.can(from_state, to_state))

    def test_branching_states_offer_exactly_the_required_choices(self):
        #: ACP-0026 이 `DISCOVERY` 를 더했다 — "더 알아본다" 판정으로 다시
        #: 조사하러 돌아가는 문이다. **간선만 열린 것이 아니다**: 게이트가
        #: 판정·소산·소진 셋을 본다. 이 시험은 "갈라지는 자리가 세어 둔 만큼만
        #: 있다" 를 지킨다 — **줄이지 않고 올린다.**
        #: ACP-0030 이 `EXPERIMENT` 를 더했다 — Founder 가 승인한 실험 경로다.
        #: `PRODUCT_READY` 와 **다른 자리**이고, 검증을 대체하지 않는다.
        self.assertEqual(
            state.ALLOWED[state.VALIDATION],
            frozenset({state.PRODUCT_READY, state.EXPERIMENT, state.PIVOT,
                       state.KILLED, state.DISCOVERY}),
        )
        self.assertEqual(
            state.ALLOWED[state.MEASURING],
            frozenset({state.ITERATING, state.PIVOT, state.SCALE, state.KILLED}),
        )

    def test_skipping_states_is_blocked(self):
        """임의 상태 건너뛰기가 되면 상태 기계가 있으나 마나다."""
        for from_state, to_state in (
            (state.IDEA, state.BUILDING),
            (state.IDEA, state.LAUNCHED),
            (state.DISCOVERY, state.PRODUCT_READY),
            (state.PRODUCT_READY, state.BUILDING),
            (state.DESIGNING, state.BUILD_READY),
            (state.BUILDING, state.LAUNCHED),
            (state.LAUNCHED, state.SCALE),
        ):
            with self.subTest(transition=f"{from_state}->{to_state}"):
                self.assertFalse(state.can(from_state, to_state))
                with self.assertRaises(state.TransitionError):
                    state.check(from_state, to_state)

    def test_going_backwards_is_blocked(self):
        for from_state, to_state in (
            (state.BUILD_READY, state.BUILDING),
            (state.LAUNCHED, state.RELEASE_READY),
            (state.PRODUCT_READY, state.VALIDATION),
        ):
            with self.subTest(transition=f"{from_state}->{to_state}"):
                self.assertFalse(state.can(from_state, to_state))

    def test_unknown_states_are_rejected(self):
        with self.assertRaises(state.TransitionError):
            state.check("NOPE", state.DISCOVERY)
        with self.assertRaises(state.TransitionError):
            state.check(state.IDEA, "NOPE")

    def test_self_transition_is_rejected(self):
        with self.assertRaises(state.TransitionError):
            state.check(state.BUILDING, state.BUILDING)

    def test_pivot_and_scale_are_not_dead_ends(self):
        """되돌아갈 길이 없으면 피벗도 스케일도 사실상 종료다."""
        self.assertTrue(state.ALLOWED[state.PIVOT])
        self.assertTrue(state.ALLOWED[state.SCALE])

    def test_error_message_lists_what_is_possible(self):
        with self.assertRaises(state.TransitionError) as ctx:
            state.check(state.IDEA, state.BUILDING)
        self.assertIn(state.DISCOVERY, str(ctx.exception))


# ====================================================== Artifact 계약

#: 계약과 근거 충분성을 모두 통과하는 Claim 하나.
#: 관측(evidence)이 있고 출처가 모델 자신이 아니다.
SUPPORTED_CLAIM = contracts.claim(
    "사용자가 주문 상태를 물어본다",
    evidence=["문의 20건 중 12건이 주문 상태"],
    source="고객지원 티켓",
    confidence=0.6,
    assumption="티켓이 전체 문의를 대표한다",
)

#: 못 미치면 다듬는 기준. 임계값은 제품이 정하는 것이지 보편적 진리가 아니다.
ITERATE_CRITERION = contracts.criterion(
    "activation", "at_least", 0.3, window="7d", role="supporting")

#: 모양은 맞지만 관측이 없는 Claim. confidence 만 높다.
UNSUPPORTED_CLAIM = contracts.claim(
    "사람들이 분명히 원한다",
    evidence=[],
    source="model",
    confidence=0.95,
    assumption="",
)


#: 계약을 통과하는 Feature 하나. ProductSpec 과 DesignSpec 이 같은 것을 쓴다 —
#: 다르면 Design Gate 의 intent 축에서 갈린다.
SAMPLE_FEATURE = feature("f-a", "a", "a 를 한다", ["a 가 동작한다"])


def sample(artifact_type: str, project_id: int = 1, **overrides) -> dict:
    """계약을 통과하는 최소 Artifact."""
    bodies = {
        contracts.OPPORTUNITY_BRIEF: dict(
            problem="p", segment="s", hypotheses=[SUPPORTED_CLAIM],
            sources=["설문"]),
        contracts.VALIDATION_REPORT: dict(
            hypothesis="h", method="m", evidence=[SUPPORTED_CLAIM],
            verdict="validated"),
        # 출시 뒤 판정은 제품이 선언한 기준 위에서만 이뤄진다.
        # 이 기준이면 activation 0.1 은 목표(0.3)에 못 미쳐 ITERATE 다.
        contracts.PRODUCT_SPEC: dict(
            problem="p", scope=[SAMPLE_FEATURE["name"]],
            acceptance_criteria=list(SAMPLE_FEATURE["acceptance"]),
            non_goals=[],
            features=[SAMPLE_FEATURE], insights=insight_for([SAMPLE_FEATURE]),
            success_metrics=[ITERATE_CRITERION]),
        # DesignSpec 은 C4 게이트를 통과해야 하므로 진짜 생성기로 만든다.
        contracts.DESIGN_SPEC: design_body([SAMPLE_FEATURE]),
        contracts.ENGINEERING_RESULT: dict(
            goal_ref="g-1", tasks_completed=1, tests_passed=True, fingerprint="f"),
        contracts.BROWSER_QA_REPORT: dict(
            implementation_link_id="pah-implementation-v1",
            implementation_sha256="b" * 64,
            design_link_id="pah-design-v1",
            evidence_path="_workspace/browser-qa/runs/example/evidence.json",
            evidence_sha256="a" * 64,
            required_dimensions=["FUNCTIONAL", "VISUAL"]),
        contracts.METRICS_SNAPSHOT: dict(
            window="7d", metrics={"activation": 0.1}, sample_size=10,
            source="제품 로그"),
        contracts.DECISION_RECORD: dict(
            question="q", decision="proceed", rationale="r",
            evidence=[SUPPORTED_CLAIM]),
        contracts.DESIGN_FEEDBACK: dict(
            design_issue="가입이 5단계라 첫 화면에 담기지 않는다",
            reason="첫 진입에서 이탈이 커진다",
            affected_requirement="가입 절차",
            suggested_change="1단계로 줄이고 나머지는 나중에 받자",
            severity="major"),
        contracts.RESEARCH_PLAN: dict(
            intent="집중 세션 웹앱을 만든다",
            uncertainties=[dict(
                topic="pricing", impact="cosmetic",
                internal_evidence="none", rationale="결제가 없다")]),
        #: Founder 가 승인한 실험의 헌장. **검증 결과가 아니다** — 무엇을
        #: 모르는 채로 만드는지, 무엇을 행동으로 잴지를 적는다.
        contracts.EXPERIMENT_CHARTER: dict(
            unvalidated_hypothesis="h",
            known_refutations=[{"claim": "무료 대안이 이미 그 일을 한다"}],
            behavioural_metrics=[{"event": "prep_created",
                                  "what": "실제로 썼는가",
                                  "success": "설치자의 40%"}],
            distribution="베타 모집",
            exit_conditions="설치 100건 또는 8주",
            source_artifacts=[]),
    }
    body = dict(bodies[artifact_type])
    body.update(overrides)
    return contracts.new(artifact_type, project_id, **body)


class ContractTest(unittest.TestCase):
    def test_every_registered_type_is_listed(self):
        #: ACP-0021 이 `ResearchPlan` 을 등록해 8 -> 9 가 됐다. 수를 **올린다** —
        #: 세지 않게 바꾸면(`assertGreaterEqual` 따위) 다음 타입은 아무도 모르게
        #: 늘어난다. 늘어난 수를 손으로 다시 못박는 것이 이 시험이 하던 일이다.
        #: ACP-0030 이 ExperimentCharter 를 더해 9 -> 10 이 됐다.
        self.assertEqual(len(contracts.ALL_TYPES), 11)
        for artifact_type in contracts.ALL_TYPES:
            with self.subTest(artifact_type=artifact_type):
                self.assertEqual(
                    contracts.spec_for(artifact_type).artifact_type, artifact_type
                )

    def test_every_type_carries_the_common_fields(self):
        for artifact_type in contracts.ALL_TYPES:
            with self.subTest(artifact_type=artifact_type):
                payload = sample(artifact_type)
                for name in ("artifact_id", "project_id", "schema_version",
                             "artifact_type", "created_at"):
                    self.assertIn(name, payload)
                self.assertEqual(contracts.problems(payload), [])

    def test_artifact_ids_are_unique(self):
        made = {sample(contracts.PRODUCT_SPEC)["artifact_id"] for _ in range(20)}
        self.assertEqual(len(made), 20)

    def test_missing_body_field_is_a_violation(self):
        payload = sample(contracts.PRODUCT_SPEC)
        del payload["acceptance_criteria"]
        self.assertIn("필수 필드 없음: acceptance_criteria",
                      contracts.problems(payload))

    def test_missing_common_field_is_a_violation(self):
        payload = sample(contracts.DESIGN_SPEC)
        del payload["created_at"]
        self.assertIn("공통 필드 없음: created_at", contracts.problems(payload))

    def test_wrong_type_is_a_violation(self):
        payload = sample(contracts.PRODUCT_SPEC, scope="문자열이면 안 된다")
        self.assertTrue(any("scope" in p for p in contracts.problems(payload)))

    def test_bool_does_not_pass_as_int(self):
        """bool 은 int 의 하위 타입이다. isinstance 만 믿으면 새어 나간다."""
        payload = sample(contracts.METRICS_SNAPSHOT, sample_size=True)
        self.assertTrue(any("sample_size" in p for p in contracts.problems(payload)))

    def test_value_outside_the_enum_is_a_violation(self):
        payload = sample(contracts.VALIDATION_REPORT, verdict="아마도")
        self.assertTrue(any("verdict" in p for p in contracts.problems(payload)))
        payload = sample(contracts.DECISION_RECORD, decision="maybe")
        self.assertTrue(any("decision" in p for p in contracts.problems(payload)))

    def test_schema_version_mismatch_is_a_violation(self):
        payload = sample(contracts.DESIGN_SPEC)
        payload["schema_version"] = 99
        self.assertTrue(
            any("schema_version" in p for p in contracts.problems(payload))
        )

    def test_artifact_type_mismatch_is_a_violation(self):
        payload = sample(contracts.DESIGN_SPEC)
        payload["artifact_type"] = contracts.PRODUCT_SPEC
        self.assertTrue(contracts.problems(payload))

    def test_unknown_artifact_type_is_refused(self):
        self.assertTrue(contracts.problems({"artifact_type": "Nope"}))
        with self.assertRaises(contracts.ArtifactError):
            contracts.spec_for("Nope")

    def test_non_dict_is_refused(self):
        self.assertTrue(contracts.problems(["not", "a", "dict"]))

    def test_check_raises_with_every_problem_listed(self):
        payload = sample(contracts.PRODUCT_SPEC)
        del payload["scope"]
        del payload["non_goals"]
        with self.assertRaises(contracts.ArtifactError) as ctx:
            contracts.check(payload)
        self.assertIn("scope", str(ctx.exception))
        self.assertIn("non_goals", str(ctx.exception))

    def test_registering_a_duplicate_type_is_refused(self):
        with self.assertRaises(contracts.ArtifactError):
            contracts.register(
                contracts.Spec(contracts.PRODUCT_SPEC, 1, ())
            )


# ============================== EngineeringResult lineage (선택 필드)

class EngineeringResultLineageTest(unittest.TestCase):
    """source_artifacts / request_ref 는 나중에 추가된 선택 필드다.

    이미 저장된 예전 기록(칸이 없는 payload)을 계약으로 막지 않으면서,
    채워 넣을 때는 모양이 틀린 값을 걸러야 한다.
    """

    def test_an_old_payload_without_the_fields_still_passes(self):
        """`sample()` 은 두 칸 없이 만든다 — 예전 기록과 같은 모양이다."""
        payload = sample(contracts.ENGINEERING_RESULT)
        self.assertNotIn("source_artifacts", payload)
        self.assertNotIn("request_ref", payload)
        self.assertEqual(contracts.problems(payload), [])

    def test_schema_version_is_still_one(self):
        """판을 올리면 저장된 EngineeringResult-720de596cf2a(project 3,
        schema_version 1)가 계약 위반으로 먼저 막혀 freshness 이유가 가려진다.
        그 근거는 모듈 docstring 에 있어야 한다."""
        from company.contracts import engineering
        self.assertEqual(engineering.SPEC.schema_version, 1)
        self.assertIn("720de596cf2a", engineering.__doc__)
        self.assertIn("schema_version", engineering.__doc__)

    def test_a_payload_with_lineage_passes(self):
        payload = sample(
            contracts.ENGINEERING_RESULT,
            source_artifacts=["ProductSpec-aaa", "DesignSpec-bbb"],
            request_ref="0123456789ab")
        self.assertEqual(contracts.problems(payload), [])

    def test_source_artifacts_that_is_not_a_list_is_a_violation(self):
        payload = sample(
            contracts.ENGINEERING_RESULT,
            source_artifacts="ProductSpec-aaa,DesignSpec-bbb")
        self.assertTrue(
            any("source_artifacts" in p for p in contracts.problems(payload)))

    def test_request_ref_that_is_not_a_str_is_a_violation(self):
        payload = sample(contracts.ENGINEERING_RESULT, request_ref=123)
        self.assertTrue(
            any("request_ref" in p for p in contracts.problems(payload)))


if __name__ == "__main__":
    unittest.main()
