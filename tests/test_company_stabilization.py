"""Run A 감사 이후의 안정화 — 고친 것이 실제로 막는지 본다.

G1 감사에서 실측된 결함만 다룬다. 그래프도, 게이트 배선도 바꾸지 않았다.

    1. 관측 문장이 MVP scope 로 그대로 복사된다            -> synthesis 가 막는다
    2. Product Gate 의 내용 검사가 생산자의 전제와 같다     -> 사람 입력이 갈라 놓는다
    3. 의미 없는 ProductSpec 이 Design Gate 를 통과한다     -> intent 축이 막는다
    4. DesignFeedback 에 받는 쪽이 없다                    -> revise() 가 받는다
    5. CONTINUE 판정이 트레이스에 남지 않는다              -> specify 가 남긴다
    6. 실행 입력이 git 에 남지 않는다                      -> projects/ 로 옮겼다
    7. 승인·교정을 남길 운영 경로가 없다                    -> lifecycle 이 남긴다

## 통과만 시키는 테스트를 쓰지 않는다

각 항목마다 **막혀야 하는 입력**을 함께 넣는다. 정상 입력만 넣은 테스트는
구현이 틀려도 통과한다. Run A 의 실제 산출물 모양(관측 문장 scope)을 그대로
넣어 보는 것이 이 파일의 핵심이다.
"""

from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path

from company import approvals, cli, contracts, db, gates, lifecycle, state
from company.adapters import engineering as adapter
from company.design import DesignError, DesignLead, quality
from company.orchestrator import GateError, Orchestrator
from company.product import LeadError, ProductGTMLead, inputs, synthesis
from company.product import skills as product_skills
from tests.company_fixtures import design_body, feature, insight_for
from tests.support import TempRepo

ROOT = Path(__file__).resolve().parents[1]
PROJECT_DIR = ROOT / "projects" / "project1"
SOURCES = PROJECT_DIR / "sources.json"
INPUTS = PROJECT_DIR / "inputs.json"

#: Run A 에서 실제로 scope 에 들어갔던 모양. 관측 문장 그 자체다.
RUN_A_OBSERVATION = (
    "지인 추천만큼 온라인 리뷰를 신뢰한다는 응답이 5년 만에 79%에서 42%로 떨어졌다"
)

OBSERVED = {
    "problem": [product_skills.SourceRecord("BrightLocal 2025", RUN_A_OBSERVATION)],
    "target_user": [product_skills.SourceRecord("TODAY.com", "35세 미만이 대부분이다")],
    "customer": [
        product_skills.SourceRecord("BrightLocal 2025", RUN_A_OBSERVATION),
        product_skills.SourceRecord("SevenRooms/YouGov", "절반 이상이 지인에게 묻는다"),
    ],
    "pricing": [product_skills.SourceRecord("Mapstr 공식", "유료 티어가 있다")],
    "distribution": [product_skills.SourceRecord("TODAY.com", "대부분 초대로 들어온다")],
}

#: 12자 미만(정규화 기준)인 짧은 관측. 임계값 아래라 부분 겹침 검사에서는
#: 비교되지 않는다 - 그대로 복사하는 것은 그래도 막혀야 한다.
SHORT_OBSERVATION = "재방문율이 낮다"

SHORT_EVIDENCE = dict(
    OBSERVED,
    distribution=[product_skills.SourceRecord("제품 로그", SHORT_OBSERVATION)],
)

#: 반박 관측이 뒷받침보다 많은 경우. verdict=invalidated -> decide()=PIVOT.
REFUTED = {
    "problem": [product_skills.SourceRecord("BrightLocal 2025", RUN_A_OBSERVATION)],
    "target_user": [product_skills.SourceRecord("TODAY.com", "35세 미만이 대부분이다")],
    "customer": [
        product_skills.SourceRecord("인터뷰", "쓰지 않겠다고 했다",
                                    product_skills.REFUTES),
        product_skills.SourceRecord("설문", "지금 방식이 더 낫다고 했다",
                                    product_skills.REFUTES),
    ],
    "pricing": [product_skills.SourceRecord("인터뷰", "돈을 낼 생각이 없다고 했다",
                                            product_skills.REFUTES)],
    "distribution": [product_skills.SourceRecord("TODAY.com", "대부분 초대로 들어온다")],
}

#: 관측이 얇아 판정이 서지 않는 경우. verdict=inconclusive -> decide()=MORE_RESEARCH.
THIN = {
    "problem": [product_skills.SourceRecord("BrightLocal 2025", RUN_A_OBSERVATION)],
    "target_user": [product_skills.SourceRecord("TODAY.com", "35세 미만이 대부분이다")],
    "customer": [product_skills.SourceRecord("인터뷰", "한 명이 필요하다고 했다")],
    "pricing": [],
    "distribution": [],
}


class _NullRunner:
    """Engineering Adapter 가 요구하는 최소 대역. 실행하지 않는다."""

    def submit(self, request):
        raise AssertionError("이 테스트는 엔지니어링을 실행하지 않는다")

    def collect(self, run_id):
        raise AssertionError("이 테스트는 엔지니어링을 실행하지 않는다")


GOOD_FEATURES = [
    feature("f-log", "개인 맛집 기록", "다녀온 식당을 내 지도에 남긴다",
            ["친구가 없어도 저장하고 다시 찾을 수 있다"]),
    feature("f-invite", "1:1 초대", "아는 사람 한 명을 초대해 연결한다",
            ["수락 전에는 어떤 추천도 흐르지 않는다"]),
]


class CompanyCase(unittest.TestCase):
    """Product 가 VALIDATION 까지 와 있는 프로젝트 하나."""

    #: 하위 클래스가 갈아 끼운다. 기본은 검증을 통과하는 관측이다.
    OBSERVATIONS = OBSERVED

    def setUp(self) -> None:
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        self.conn = db.connect(self.repo.root)
        self.addCleanup(self.conn.close)
        self.company = Orchestrator(self.conn)
        self.project_id = self.company.create_project("신뢰 기반 맛집 지도")
        self.lead = ProductGTMLead(
            self.company,
            product_skills.FixtureSourceProvider(self.OBSERVATIONS))

        self.company.transition(self.project_id, state.DISCOVERY)
        self.lead.discover(self.project_id, "아는 사람이 추천한 식당만 쌓이는 지도")
        self.company.transition(self.project_id, state.VALIDATION)
        self.report = self.lead.validate(self.project_id)

    def insight_ids(self) -> list[str]:
        return [
            entry["insight_id"]
            for entry in synthesis.insights_from(self.report)
        ]

    def features(self, **overrides) -> list[dict]:
        first = dict(GOOD_FEATURES[0])
        first["insight_ref"] = self.insight_ids()[0]
        first.update(overrides)
        return [first]


# =============================== 1. 관측이 기능으로 복사되지 않는다


class SynthesisBoundaryTest(CompanyCase):
    """Evidence -> Insight -> Decision -> Feature. 누가 어느 칸을 채우는가."""

    def test_specify_without_features_is_refused(self):
        with self.assertRaises(LeadError) as ctx:
            self.lead.specify(self.project_id)
        self.assertIn("features", str(ctx.exception))

    def test_refusal_leaves_an_information_request(self):
        """사람에게 무엇이 필요한지 남기지 않고 멈추면 아무도 모른다."""
        with self.assertRaises(LeadError):
            self.lead.specify(self.project_id)
        kinds = {p["kind"] for p in self.lead.proposals(self.project_id)}
        self.assertIn("information", kinds)

    def test_a_feature_copied_from_an_observation_is_refused(self):
        """Run A 의 결함 그 자체. 같은 입력이 이제 막혀야 한다."""
        copied = self.features(name=RUN_A_OBSERVATION)
        with self.assertRaises(LeadError) as ctx:
            self.lead.specify(self.project_id, features=copied)
        self.assertIn("관측", str(ctx.exception))

    def test_a_user_task_copied_from_an_observation_is_refused(self):
        copied = self.features(user_task=RUN_A_OBSERVATION)
        with self.assertRaises(LeadError) as ctx:
            self.lead.specify(self.project_id, features=copied)
        self.assertIn("관측", str(ctx.exception))

    def test_a_feature_without_acceptance_is_refused(self):
        with self.assertRaises(LeadError) as ctx:
            self.lead.specify(self.project_id, features=self.features(acceptance=[]))
        self.assertIn("acceptance", str(ctx.exception))

    def test_a_feature_pointing_at_an_unknown_insight_is_refused(self):
        with self.assertRaises(LeadError) as ctx:
            self.lead.specify(
                self.project_id, features=self.features(insight_ref="없는-해석"))
        self.assertIn("insight_ref", str(ctx.exception))

    def test_duplicate_feature_ids_are_refused(self):
        first = self.features()[0]
        with self.assertRaises(LeadError) as ctx:
            self.lead.specify(self.project_id, features=[first, dict(first)])
        self.assertIn("중복", str(ctx.exception))

    def test_scope_comes_from_the_human_decision(self):
        spec = self.lead.specify(self.project_id, features=self.features())
        self.assertEqual(spec["scope"], ["개인 맛집 기록"])
        self.assertEqual(
            spec["acceptance_criteria"], ["친구가 없어도 저장하고 다시 찾을 수 있다"])
        for line in spec["scope"] + spec["acceptance_criteria"]:
            self.assertNotIn(RUN_A_OBSERVATION, line)

    def test_insights_keep_the_evidence_they_stand_on(self):
        spec = self.lead.specify(self.project_id, features=self.features())
        self.assertTrue(spec["insights"])
        for entry in spec["insights"]:
            self.assertTrue(entry["evidence_refs"])

    def test_insights_do_not_invent_interpretation(self):
        """부서는 묶고 셀 뿐이다. 해석은 사람 몫이다."""
        derived = synthesis.insights_from(self.report)
        for entry in derived:
            self.assertIn("관측", entry["statement"])

    def test_authored_insight_wins_over_the_derived_one(self):
        authored = [contracts.insight("i1", "사람이 적은 해석", ["관측"])]
        merged = synthesis.merge_insights(
            synthesis.insights_from(self.report), authored)
        statements = {e["insight_id"]: e["statement"] for e in merged}
        self.assertEqual(statements["i1"], "사람이 적은 해석")


# =============================== 2. CONTINUE 판정이 트레이스에 남는다


class DecisionTraceTest(CompanyCase):
    def test_specify_records_the_decision_it_continued_on(self):
        self.assertIsNone(
            self.company.artifact(self.project_id, contracts.DECISION_RECORD))
        self.lead.specify(self.project_id, features=self.features())
        record = self.company.artifact(self.project_id, contracts.DECISION_RECORD)
        self.assertIsNotNone(record)
        rows = list(self.conn.execute(
            "SELECT * FROM decisions WHERE project_id = ?", (self.project_id,)))
        self.assertEqual(len(rows), 1)

    def test_an_existing_decision_is_not_duplicated(self):
        self.lead.record_decision(self.project_id, self.lead.decide(self.project_id))
        self.lead.specify(self.project_id, features=self.features())
        rows = list(self.conn.execute(
            "SELECT * FROM decisions WHERE project_id = ?", (self.project_id,)))
        self.assertEqual(len(rows), 1)


# =============================== 3. Design 이 의도를 확인한다


class DesignIntentGateTest(CompanyCase):
    """Run A 에서 Design 은 관측 문장으로 화면을 그리고도 통과했다."""

    def setUp(self) -> None:
        super().setUp()
        self.lead.specify(self.project_id, features=self.features())
        self.company.transition(self.project_id, state.PRODUCT_READY)
        self.company.transition(self.project_id, state.DESIGNING)
        self.design = DesignLead(self.company)

    def product_spec(self) -> dict:
        return self.company.artifact(self.project_id, contracts.PRODUCT_SPEC)

    def test_a_design_from_declared_features_passes(self):
        body = self.design.draft(self.project_id)
        self.assertEqual(quality.problems(body, self.product_spec()), [])

    def test_a_product_spec_without_features_is_blocked(self):
        """Run A 모양: 문자열 scope 만 있는 명세."""
        legacy = dict(self.product_spec())
        legacy.pop("features", None)
        body = self.design.draft(self.project_id)
        found = quality.problems(body, legacy)
        self.assertTrue(any("Feature 선언이 없다" in reason for reason in found))

    def test_a_flow_that_drifts_from_the_user_task_is_blocked(self):
        body = self.design.draft(self.project_id)
        body["user_flows"][0]["user_task"] = "다른 것을 한다"
        found = quality.problems(body, self.product_spec())
        self.assertTrue(any("다른 과업" in reason for reason in found))

    def test_an_unverified_acceptance_criterion_is_blocked(self):
        body = self.design.draft(self.project_id)
        for screen in body["screen_specs"]:
            screen["verifies"] = []
        found = quality.problems(body, self.product_spec())
        self.assertTrue(any("확인하지 않는 완료 조건" in reason for reason in found))

    def test_a_feature_without_a_flow_is_blocked(self):
        body = self.design.draft(self.project_id)
        body["user_flows"] = []
        found = quality.problems(body, self.product_spec())
        self.assertTrue(any("흐름이 없다" in reason for reason in found))

    def test_the_gate_blocks_design_ready_for_a_legacy_spec(self):
        """게이트 배선은 그대로다 - 판정자만 강해졌다."""
        self.design.design(self.project_id)
        legacy = dict(self.product_spec())
        legacy.pop("features")
        legacy.pop("insights", None)
        self.company.save_artifact(
            self.project_id, contracts.PRODUCT_SPEC,
            **{k: v for k, v in legacy.items()
               if k not in ("artifact_id", "artifact_type", "schema_version",
                            "project_id", "created_at")})
        result = gates.evaluate(self.conn, self.project_id, state.DESIGN_READY)
        self.assertFalse(result.ok)
        self.assertTrue(any("Feature 선언" in reason for reason in result.reasons))


# =============================== 4. DesignFeedback 이 개정으로 이어진다


class FeedbackLoopTest(CompanyCase):
    def setUp(self) -> None:
        super().setUp()
        self.lead.specify(self.project_id, features=self.features())
        self.company.transition(self.project_id, state.PRODUCT_READY)
        self.company.transition(self.project_id, state.DESIGNING)
        self.design = DesignLead(self.company)
        self.design.design(self.project_id)
        self.feedback = self.design.feedback(
            self.project_id,
            design_issue="초대가 5단계라 첫 화면에 담기지 않는다",
            reason="첫 진입에서 이탈이 커진다",
            affected_requirement="1:1 초대",
            suggested_change="1단계로 줄이자",
        )

    def test_open_feedback_is_visible(self):
        open_items = self.design.open_feedback(self.project_id)
        self.assertEqual(
            [item["artifact_id"] for item in open_items],
            [self.feedback["artifact_id"]])

    def test_design_refuses_while_feedback_is_open(self):
        with self.assertRaises(DesignError) as ctx:
            self.design.design(self.project_id)
        self.assertIn(self.feedback["artifact_id"], str(ctx.exception))

    def test_a_revision_closes_the_feedback(self):
        self.lead.revise(
            self.project_id,
            features=self.features(name="1:1 초대 (1단계)"),
            resolves_feedback=[self.feedback["artifact_id"]],
        )
        self.assertEqual(self.design.open_feedback(self.project_id), [])
        self.assertIsNotNone(self.design.design(self.project_id))

    def test_a_revision_must_say_what_it_answers(self):
        with self.assertRaises(LeadError) as ctx:
            self.lead.revise(
                self.project_id, features=self.features(), resolves_feedback=[])
        self.assertIn("개정", str(ctx.exception))

    def test_a_revision_cannot_claim_an_unknown_feedback(self):
        with self.assertRaises(LeadError) as ctx:
            self.lead.revise(
                self.project_id, features=self.features(),
                resolves_feedback=["DesignFeedback-없음"])
        self.assertIn("없는 DesignFeedback", str(ctx.exception))

    def test_a_later_spec_reopens_unanswered_feedback(self):
        """새 판이 답을 들고 있지 않으면 아직 받은 것이 아니다."""
        self.lead.revise(
            self.project_id, features=self.features(),
            resolves_feedback=[self.feedback["artifact_id"]])
        self.lead.specify(self.project_id, features=self.features())
        self.assertEqual(len(self.design.open_feedback(self.project_id)), 1)


# =============================== 5. 사람 승인 / 교정 운영 경로


class HumanPathTest(CompanyCase):
    def test_an_approval_is_recorded_with_who_decided_it(self):
        lifecycle.approve(self.conn, self.project_id,
                          approvals.PRODUCTION_RELEASE, "사람A", note="확인함")
        self.assertTrue(approvals.is_approved(
            self.conn, self.project_id, approvals.PRODUCTION_RELEASE))

    def test_a_rejection_does_not_open_the_door(self):
        lifecycle.approve(self.conn, self.project_id,
                          approvals.PRODUCTION_RELEASE, "사람A",
                          decision=approvals.REJECTED)
        self.assertFalse(approvals.is_approved(
            self.conn, self.project_id, approvals.PRODUCTION_RELEASE))

    def test_an_unknown_subject_is_refused(self):
        with self.assertRaises(lifecycle.LifecycleError) as ctx:
            lifecycle.approve(self.conn, self.project_id, "아무거나", "사람A")
        self.assertIn("승인 사안", str(ctx.exception))

    def test_an_approval_without_a_person_is_refused(self):
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.approve(self.conn, self.project_id,
                              approvals.PRODUCTION_RELEASE, "  ")

    def test_a_correction_is_recorded_in_the_timeline(self):
        lifecycle.correct(self.conn, self.project_id, "사람A",
                          "ProductSpec 의 초대 흐름을 직접 고쳤다")
        rows = [
            row for row in db.rows(self.conn, "department_runs", self.project_id)
            if row["department"] == lifecycle.HUMAN
        ]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], lifecycle.CORRECTION)
        self.assertIn("사람A", rows[0]["note"])

    def test_a_correction_without_a_reason_is_refused(self):
        with self.assertRaises(lifecycle.LifecycleError):
            lifecycle.correct(self.conn, self.project_id, "사람A", "   ")


# =============================== 6. 실행 입력이 저장소에 남는다


class ReproducibilityTest(unittest.TestCase):
    """Run A 의 입력은 `_workspace/` 안에 있어서 git 이 무시했다."""

    def test_the_project_inputs_are_tracked_by_git(self):
        tracked = subprocess.run(
            ["git", "ls-files", "projects/project1"],
            cwd=str(ROOT), capture_output=True, text=True, check=True,
        ).stdout.split()
        self.assertIn("projects/project1/sources.json", tracked)
        self.assertIn("projects/project1/inputs.json", tracked)

    def test_the_sources_file_carries_where_each_observation_came_from(self):
        provider = product_skills.FileSourceProvider(SOURCES)
        self.assertTrue(provider.topics())
        for topic in provider.topics():
            for record in provider.lookup(topic):
                self.assertTrue(record.origin.strip(), topic)
                self.assertTrue(record.observation.strip(), topic)

    def test_the_inputs_file_declares_features_a_human_chose(self):
        given = inputs.load(INPUTS)
        self.assertTrue(given.features)
        for item in given.features:
            self.assertTrue(item["user_task"].strip())
            self.assertTrue(item["acceptance"])
        refs = {entry["insight_id"] for entry in given.insights}
        for item in given.features:
            self.assertIn(item["insight_ref"], refs)

    def test_a_missing_file_says_which_file(self):
        with self.assertRaises(inputs.InputError) as ctx:
            inputs.load(ROOT / "projects" / "없는프로젝트" / "inputs.json")
        self.assertIn("없는프로젝트", str(ctx.exception))

    def test_inputs_without_the_four_founder_fields_are_refused(self):
        """**계약이 바뀌었다** — features 는 더 이상 Founder 의 몫이 아니다.

        앞선 판은 `features` 가 없으면 거부되는 것을 못박았다. 지금 Founder
        에게 요구하는 것은 WHAT/WHY 넷뿐이고 features 는 조사·기획이 정한다
        (goal #35). 그래서 이 시험은 **약해진 것이 아니라 대상이 바뀌었다** —
        무엇을 거부하는지가 옮겨갔을 뿐 거부 자체는 그대로 잰다.
        """
        with TempFile({"project": "p", "founder_goal": "g"}) as path:
            with self.assertRaises(inputs.InputError) as ctx:
                inputs.load(path)
            for key in ("target_user", "problem"):
                self.assertIn(key, str(ctx.exception))

    def test_inputs_without_features_are_accepted(self):
        """features 가 없어도 읽힌다 — 없다고 지어내지도 않는다."""
        body = {"project": "p", "founder_goal": "g",
                "target_user": "누군가", "problem": "무엇이 불편하다"}
        with TempFile(body) as path:
            self.assertEqual(inputs.load(path).features, [])

    def test_a_feature_without_acceptance_is_refused(self):
        body = {
            "project": "p", "founder_goal": "g",
            "target_user": "누군가", "problem": "무엇이 불편하다",
            "features": [{"feature_id": "f1", "name": "n", "user_task": "t",
                          "insight_ref": "i1", "acceptance": []}],
        }
        with TempFile(body) as path:
            with self.assertRaises(inputs.InputError) as ctx:
                inputs.load(path)
            self.assertIn("acceptance", str(ctx.exception))

    def test_a_malformed_success_criterion_is_refused(self):
        body = {
            "project": "p", "founder_goal": "g",
            "target_user": "누군가", "problem": "무엇이 불편하다",
            "features": [{"feature_id": "f1", "name": "n", "user_task": "t",
                          "insight_ref": "i1", "acceptance": ["a"]}],
            "success_criteria": [{"metric": "activation"}],
        }
        with TempFile(body) as path:
            with self.assertRaises(inputs.InputError) as ctx:
                inputs.load(path)
            self.assertIn("success_criteria[0]", str(ctx.exception))

    def test_an_unknown_stance_is_refused(self):
        body = {"records": {"problem": [
            {"origin": "o", "observation": "b", "stance": "maybe"}]}}
        with TempFile(body) as path:
            with self.assertRaises(product_skills.SourceFileError) as ctx:
                product_skills.FileSourceProvider(path)
            self.assertIn("stance", str(ctx.exception))

    def test_an_observation_without_a_source_is_refused(self):
        body = {"records": {"problem": [{"origin": "  ", "observation": "b"}]}}
        with TempFile(body) as path:
            with self.assertRaises(product_skills.SourceFileError) as ctx:
                product_skills.FileSourceProvider(path)
            self.assertIn("origin", str(ctx.exception))


class TempFile:
    """JSON 한 건을 임시 파일로."""

    def __init__(self, body: dict) -> None:
        self.body = body
        self.repo = TempRepo()

    def __enter__(self) -> Path:
        path = self.repo.root / "input.json"
        path.write_text(json.dumps(self.body, ensure_ascii=False), encoding="utf-8")
        return path

    def __exit__(self, *exc) -> None:
        self.repo.cleanup()


# =============================== 7. CLI 로 실제 실행이 된다


class LifecycleCliTest(unittest.TestCase):
    """Run A 는 gitignore 된 드라이버로 돌았다. 이제 CLI 가 있다."""

    def setUp(self) -> None:
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        self.root = str(self.repo.root)

    def run_cli(self, *argv: str) -> int:
        return cli.main(["--root", self.root, *argv])

    def test_a_project_runs_from_the_tracked_files(self):
        self.assertEqual(self.run_cli("project", "new", "맛집 지도"), 0)
        for argv in (
            ("advance", "--project", "1", "--to", state.DISCOVERY),
            ("discover", "--project", "1", "--sources", str(SOURCES),
             "--inputs", str(INPUTS)),
            ("advance", "--project", "1", "--to", state.VALIDATION),
            ("validate", "--project", "1", "--sources", str(SOURCES)),
            ("decide", "--project", "1", "--sources", str(SOURCES)),
            ("specify", "--project", "1", "--sources", str(SOURCES),
             "--inputs", str(INPUTS)),
            ("advance", "--project", "1", "--to", state.PRODUCT_READY),
            ("advance", "--project", "1", "--to", state.DESIGNING),
            ("design", "--project", "1"),
            ("advance", "--project", "1", "--to", state.DESIGN_READY),
        ):
            with self.subTest(argv=argv):
                self.assertEqual(self.run_cli(*argv), 0)

        conn = db.connect(self.repo.root)
        self.addCleanup(conn.close)
        self.assertEqual(Orchestrator(conn).state_of(1), state.DESIGN_READY)
        # 계속 가기로 한 결정이 남아 있다.
        self.assertEqual(
            len(list(conn.execute("SELECT * FROM decisions WHERE project_id = 1"))), 1)

    def test_an_unknown_state_is_refused(self):
        self.run_cli("project", "new", "맛집 지도")
        self.assertEqual(
            self.run_cli("advance", "--project", "1", "--to", "SHIPPED"), 2)

    def test_a_blocked_gate_is_reported_not_hidden(self):
        self.run_cli("project", "new", "맛집 지도")
        # OpportunityBrief 없이 VALIDATION 으로 갈 수 없다.
        self.assertEqual(
            self.run_cli("advance", "--project", "1", "--to", state.VALIDATION), 2)

    def test_approval_and_correction_are_recorded_through_the_cli(self):
        self.run_cli("project", "new", "맛집 지도")
        self.assertEqual(self.run_cli(
            "approve", "--project", "1", "--subject", approvals.PRODUCTION_RELEASE,
            "--by", "사람A"), 0)
        self.assertEqual(self.run_cli(
            "correct", "--project", "1", "--by", "사람A", "--note", "범위를 줄였다"), 0)

        conn = db.connect(self.repo.root)
        self.addCleanup(conn.close)
        self.assertTrue(approvals.is_approved(
            conn, 1, approvals.PRODUCTION_RELEASE))
        self.assertEqual(len([
            row for row in db.rows(conn, "department_runs", 1)
            if row["department"] == lifecycle.HUMAN
        ]), 1)

    def test_nothing_is_approved_without_a_person(self):
        self.run_cli("project", "new", "맛집 지도")
        self.assertEqual(self.run_cli(
            "approve", "--project", "1", "--subject",
            approvals.PRODUCTION_RELEASE, "--by", " "), 2)


# ========== 9. MAJOR-1 — 관측이 완료 조건으로 새지 않는다


class AcceptanceCopyTest(CompanyCase):
    """이름만 막고 완료 조건을 놓치면, 막으려던 것이 옆문으로 들어온다."""

    def test_an_observation_pasted_into_acceptance_is_refused(self):
        polluted = self.features(acceptance=[RUN_A_OBSERVATION])
        with self.assertRaises(LeadError) as ctx:
            self.lead.specify(self.project_id, features=polluted)
        message = str(ctx.exception)
        self.assertIn("acceptance[0]", message)
        self.assertIn("관측", message)

    def test_the_refusal_names_every_polluted_slot(self):
        polluted = self.features(
            acceptance=["친구가 없어도 저장할 수 있다", RUN_A_OBSERVATION])
        with self.assertRaises(LeadError) as ctx:
            self.lead.specify(self.project_id, features=polluted)
        self.assertIn("acceptance[1]", str(ctx.exception))
        self.assertNotIn("acceptance[0]", str(ctx.exception))

    def test_a_truncated_observation_is_also_refused(self):
        """앞부분만 잘라 넣어도 관측은 관측이다."""
        polluted = self.features(acceptance=[RUN_A_OBSERVATION[:30]])
        with self.assertRaises(LeadError):
            self.lead.specify(self.project_id, features=polluted)

    def test_nothing_is_stored_when_acceptance_is_polluted(self):
        with self.assertRaises(LeadError):
            self.lead.specify(
                self.project_id, features=self.features(
                    acceptance=[RUN_A_OBSERVATION]))
        self.assertIsNone(
            self.company.artifact(self.project_id, contracts.PRODUCT_SPEC))

    def test_a_real_acceptance_criterion_still_passes(self):
        spec = self.lead.specify(self.project_id, features=self.features())
        self.assertEqual(
            spec["acceptance_criteria"], ["친구가 없어도 저장하고 다시 찾을 수 있다"])

    def test_engineering_never_receives_an_observation_as_a_criterion(self):
        """ProductSpec.acceptance_criteria 는 Engineering task 의 완료 조건이 된다."""
        self.lead.specify(self.project_id, features=self.features())
        self.company.transition(self.project_id, state.PRODUCT_READY)
        self.company.transition(self.project_id, state.DESIGNING)
        DesignLead(self.company).design(self.project_id)
        self.company.transition(self.project_id, state.DESIGN_READY)

        request = adapter.EngineeringAdapter(
            self.company, _NullRunner()).build_request(self.project_id)
        criteria = [
            line
            for task in request.tasks
            for line in task["acceptance_criteria"]
        ]
        self.assertTrue(criteria)
        haystack = synthesis.normalize(" ".join(criteria))
        for text in synthesis.evidence_texts(
                self.company.artifact(self.project_id,
                                      contracts.VALIDATION_REPORT)):
            observed = synthesis.normalize(text)
            if len(observed) < synthesis.MIN_OVERLAP:
                continue
            self.assertNotIn(observed, haystack)


# ========== 9-b. 짧은 관측도 그대로 옮기면 관측이다


class ShortEvidenceCopyTest(CompanyCase):
    """`MIN_OVERLAP` 은 부분 겹침을 판단할 때 쓴다. 완전히 같은 문장에는 쓰지 않는다.

    Run A 이후 남아 있던 우회로다: 정규화 길이가 임계값 미만인 관측은 비교
    자체를 건너뛰었기 때문에, 짧은 관측 문장은 어느 칸에든 그대로 들어갈 수
    있었다.
    """

    OBSERVATIONS = SHORT_EVIDENCE

    def test_the_observation_is_below_the_partial_match_threshold(self):
        """전제 확인 — 이 관측이 임계값 아래라야 이 테스트가 의미를 가진다."""
        self.assertLess(
            len(synthesis.normalize(SHORT_OBSERVATION)), synthesis.MIN_OVERLAP)
        self.assertIn(
            SHORT_OBSERVATION,
            synthesis.evidence_texts(self.report),
        )

    def test_a_short_observation_copied_into_name_is_refused(self):
        with self.assertRaises(LeadError) as ctx:
            self.lead.specify(
                self.project_id, features=self.features(name=SHORT_OBSERVATION))
        self.assertIn("name", str(ctx.exception))
        self.assertIn("관측", str(ctx.exception))

    def test_a_short_observation_copied_into_user_task_is_refused(self):
        with self.assertRaises(LeadError) as ctx:
            self.lead.specify(
                self.project_id,
                features=self.features(user_task=SHORT_OBSERVATION))
        self.assertIn("user_task", str(ctx.exception))

    def test_a_short_observation_copied_into_acceptance_is_refused(self):
        with self.assertRaises(LeadError) as ctx:
            self.lead.specify(
                self.project_id,
                features=self.features(acceptance=[SHORT_OBSERVATION]))
        self.assertIn("acceptance[0]", str(ctx.exception))

    def test_nothing_is_stored_when_a_short_observation_is_copied(self):
        with self.assertRaises(LeadError):
            self.lead.specify(
                self.project_id, features=self.features(name=SHORT_OBSERVATION))
        self.assertIsNone(
            self.company.artifact(self.project_id, contracts.PRODUCT_SPEC))

    def test_punctuation_only_variants_of_a_short_observation_are_refused(self):
        """정규화가 같으면 같은 문장이다."""
        for disguise in (SHORT_OBSERVATION + "!!!",
                         SHORT_OBSERVATION.replace(" ", ""),
                         "  " + SHORT_OBSERVATION + " . "):
            with self.subTest(disguise=disguise):
                with self.assertRaises(LeadError):
                    self.lead.specify(
                        self.project_id, features=self.features(name=disguise))

    def test_a_short_feature_wording_of_its_own_is_allowed(self):
        """짧다고 막지 않는다. 관측과 다르면 통과해야 한다."""
        spec = self.lead.specify(self.project_id, features=self.features(
            name="지도 저장",
            user_task="장소를 저장한다",
            acceptance=["저장된다"],
        ))
        self.assertEqual(spec["scope"], ["지도 저장"])
        self.assertEqual(spec["acceptance_criteria"], ["저장된다"])

    def test_a_short_partial_overlap_stays_allowed(self):
        """부분 복사 정책은 그대로 둔다 - 임계값 아래 조각은 우연히 겹친다."""
        piece = SHORT_OBSERVATION.split()[0]          # "재방문율이"
        self.assertNotEqual(
            synthesis.normalize(piece), synthesis.normalize(SHORT_OBSERVATION))
        spec = self.lead.specify(
            self.project_id, features=self.features(name=piece))
        self.assertEqual(spec["scope"], [piece])

    def test_long_observations_still_lose_on_partial_copies(self):
        """짧은 쪽 규칙을 더하면서 긴 쪽 규칙이 느슨해지지 않았는지 본다."""
        with self.assertRaises(LeadError):
            self.lead.specify(
                self.project_id,
                features=self.features(acceptance=[RUN_A_OBSERVATION[:30]]))


# ========== 10. MAJOR-2 — 방향 결정을 부서가 대신 내리지 않는다


class NonContinueVerdictTest(CompanyCase):
    """검증이 뒤집힌 프로젝트. decide() 는 PIVOT 이다."""

    OBSERVATIONS = REFUTED

    def setUp(self) -> None:
        super().setUp()
        self.assertEqual(self.report["verdict"], "invalidated")
        self.assertEqual(self.lead.decide(self.project_id), "PIVOT")

    def test_specify_is_refused(self):
        with self.assertRaises(LeadError) as ctx:
            self.lead.specify(self.project_id, features=self.features())
        self.assertIn("PIVOT", str(ctx.exception))

    def test_no_product_spec_is_created(self):
        with self.assertRaises(LeadError):
            self.lead.specify(self.project_id, features=self.features())
        self.assertIsNone(
            self.company.artifact(self.project_id, contracts.PRODUCT_SPEC))

    def test_no_pivot_decision_is_invented(self):
        """되돌리기로 한 것은 사람이 적는다. 명세하려다 대신 적히면 안 된다."""
        with self.assertRaises(LeadError):
            self.lead.specify(self.project_id, features=self.features())
        self.assertIsNone(
            self.company.artifact(self.project_id, contracts.DECISION_RECORD))
        self.assertEqual(
            list(self.conn.execute(
                "SELECT * FROM decisions WHERE project_id = ?",
                (self.project_id,))),
            [])

    def test_the_pivot_gate_stays_shut(self):
        """부서 호출만으로 게이트가 열리면 게이트가 아니다."""
        before = gates.evaluate(self.conn, self.project_id, state.PIVOT)
        self.assertFalse(before.ok)
        with self.assertRaises(LeadError):
            self.lead.specify(self.project_id, features=self.features())
        after = gates.evaluate(self.conn, self.project_id, state.PIVOT)
        self.assertFalse(after.ok, after.report())
        self.assertTrue(
            any(contracts.DECISION_RECORD in reason for reason in after.reasons))

    def test_a_human_recorded_decision_still_opens_it(self):
        """막은 것은 자동 생성이지 사람의 결정이 아니다."""
        self.lead.record_decision(self.project_id, "PIVOT")
        self.assertTrue(
            gates.evaluate(self.conn, self.project_id, state.PIVOT).ok)


class InconclusiveVerdictTest(CompanyCase):
    """관측이 얇아 판정이 서지 않는 경우도 CONTINUE 가 아니다."""

    OBSERVATIONS = THIN

    def test_more_research_stops_specify(self):
        self.assertEqual(self.lead.decide(self.project_id), "MORE_RESEARCH")
        with self.assertRaises(LeadError) as ctx:
            self.lead.specify(self.project_id, features=self.features())
        self.assertIn("MORE_RESEARCH", str(ctx.exception))
        self.assertIsNone(
            self.company.artifact(self.project_id, contracts.PRODUCT_SPEC))
        self.assertIsNone(
            self.company.artifact(self.project_id, contracts.DECISION_RECORD))


class ContinuePathUnchangedTest(CompanyCase):
    """CONTINUE 경로는 고치기 전과 같아야 한다."""

    def test_specify_still_produces_a_product_spec(self):
        spec = self.lead.specify(self.project_id, features=self.features())
        self.assertEqual(spec["artifact_type"], contracts.PRODUCT_SPEC)
        self.assertEqual(contracts.problems(spec), [])

    def test_the_continue_decision_is_recorded_once(self):
        self.lead.specify(self.project_id, features=self.features())
        self.lead.specify(self.project_id, features=self.features())
        rows = list(self.conn.execute(
            "SELECT * FROM decisions WHERE project_id = ?", (self.project_id,)))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["decision"], "proceed")

    def test_an_existing_continue_record_is_reused(self):
        first = self.lead.record_decision(self.project_id, "CONTINUE")
        self.lead.specify(self.project_id, features=self.features())
        latest = self.company.artifact(self.project_id, contracts.DECISION_RECORD)
        self.assertEqual(latest["artifact_id"], first["artifact_id"])

    def test_product_ready_still_opens(self):
        self.lead.specify(self.project_id, features=self.features())
        self.assertTrue(
            gates.evaluate(self.conn, self.project_id, state.PRODUCT_READY).ok)


# =============================== 8. 그래프는 그대로다


class GraphUntouchedTest(unittest.TestCase):
    def test_the_graph_still_matches_the_runtime(self):
        from company.graph import validate
        report = validate()
        self.assertTrue(report.ok, report.render())

    def test_no_new_gate_was_wired(self):
        """판정자는 강해졌지만 게이트 배선은 **세어 둔 만큼만** 늘어야 한다.

        ACP-0022 가 `VALIDATION -> PRODUCT_READY` 에 소산 판정을 걸어 6 -> 7 이
        됐다. 이 수는 "아무도 모르게 게이트가 늘지 않았다" 를 지키는 자리이므로
        **줄이지 않고 올린다** — 세지 않게 만들면 지키던 것을 잃는다.

        ACP-0025 는 수를 늘리지 않는다. `DESIGNING -> DESIGN_READY` 의 판정자를
        `quality.problems` 에서 `gates._design_ready_problems` 로 **바꾼다** —
        그 안에서 `quality.problems` 를 그대로 부르고 비평의 `ANONYMOUS_RULE`
        만 더한다. 판정자가 바뀌었다는 사실 자체를 여기서 못박는다.
        """
        #: ACP-0030 이 둘을 더해 8 -> 10 이 됐다: Founder 승인 실험
        #: (`VALIDATION -> EXPERIMENT`)과, 실측으로 판정이 하나도 없던
        #: `ITERATING -> PRODUCT_READY` 에 같은 소산 판정을 건 것.
        #: 뒤엣것이 없으면 실험 제품이 측정 루프를 돌아 검증 없이
        #: 제품 상태로 들어온다.
        #:
        #: ACP-0026 이 `VALIDATION -> DISCOVERY` 재진입 문을 걸어 7 -> 8 이
        #: 됐다. **줄이지 않고 올린다** — 세지 않게 만들면 지키던 것을 잃는다.
        self.assertEqual(len(gates.QUALITY), 10)
        #: ACP-0030 이 `product experiment` 를 더해 4 -> 5 다.
        #: **실험 승인은 출시 승인을 포함하지 않는다** — 둘은 다른 사안이고
        #: `RELEASE_READY -> LAUNCHED` 의 승인은 그대로 따로 받는다.
        self.assertEqual(len(gates.APPROVAL_REQUIRED), 5)
        self.assertIs(
            gates.QUALITY[(state.DESIGNING, state.DESIGN_READY)][1],
            gates._design_ready_problems)
        #: 게이트의 축을 **버리지 않았다** — 비평은 더해진 것이지 대체가 아니다.
        empty = {"user_flows": [], "screen_specs": []}
        self.assertEqual(gates._design_ready_problems(empty, {}),
                         quality.problems(empty, {}))


if __name__ == "__main__":
    unittest.main()
