"""Run A/B 에서 두 번 반복된 문제 셋을 닫았는지 본다.

    1. 외부 레퍼런스가 설계에 도달하지 않는다        -> providers_from_file 로 연결
    2. 리뷰가 자기 생성물을 자기 기준으로 검사한다   -> ProductSpec 을 기준으로 본다
    3. DESIGN_READY 다음으로 갈 운영 경로가 없다     -> engineering submit/collect

## 통과만 시키는 테스트를 쓰지 않는다

각 항목마다 **막혀야 하는 입력**을 함께 넣는다. 특히 3번은 실제 하네스를
끝까지 돌린다 - 대역으로 끝내면 "이었으면 좋겠다" 를 검사하는 것이 된다.
"""

from __future__ import annotations

import ast
import contextlib
import io
import json
import os
import unittest
from pathlib import Path

from company import cli, contracts, db, gates, lifecycle, state
from company.adapters import engineering as adapter
from company.design import (DesignError, DesignLead, quality, references,
                            review)
from company.design import sources as design_sources
from company.orchestrator import Orchestrator
from company.product import ProductGTMLead, synthesis
from company.product import skills as product_skills
from harness import cli as harness_cli
from harness import db as harness_db
from harness import tasks as harness_tasks
from tests.company_fixtures import feature
from tests.governed_review_fixture import promote_governed_review
from tests.support import TempRepo

ROOT = Path(__file__).resolve().parents[1]
PROJECT_DIR = ROOT / "projects" / "project1"
REFERENCES = PROJECT_DIR / "references.json"
SOURCES = PROJECT_DIR / "sources.json"
INPUTS = PROJECT_DIR / "inputs.json"

OBSERVED = {
    "problem": [product_skills.SourceRecord("BrightLocal", "리뷰 신뢰가 떨어진다")],
    "target_user": [product_skills.SourceRecord("TODAY.com", "35세 미만이 대부분")],
    "customer": [
        product_skills.SourceRecord("BrightLocal", "지인 추천을 더 믿는다"),
        product_skills.SourceRecord("YouGov", "절반 이상이 지인에게 묻는다"),
    ],
    "pricing": [product_skills.SourceRecord("Mapstr", "유료 티어가 있다")],
    "distribution": [product_skills.SourceRecord("TODAY.com", "초대로 들어온다")],
}

FEATURES = [
    feature("f-log", "개인 맛집 기록", "다녀온 식당을 내 지도에 남긴다",
            ["친구가 없어도 저장하고 다시 찾을 수 있다"]),
    feature("f-invite", "1:1 초대", "아는 사람 한 명을 초대해 연결한다",
            ["수락 전에는 어떤 추천도 흐르지 않는다"]),
]

#: 임시 저장소에는 이 프로젝트의 harness/ tests/ 가 없다.
ALWAYS_PASS = 'python -c "import sys; sys.exit(0)"'
VERIFICATION = {
    "test_command": ALWAYS_PASS,
    "build_command": ALWAYS_PASS,
    "regression_command": ALWAYS_PASS,
}


class PipelineCase(unittest.TestCase):
    """DESIGNING 까지 와 있는 프로젝트 하나."""

    def setUp(self) -> None:
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        # 하네스 지문은 워크트리 전체를 본다. 상태 DB 가 섞이면 방금 통과한
        # 검증이 STALE 이 된다 (e2e 와 같은 이유).
        self.repo.write(".gitignore", "_workspace/\n")
        self.conn = db.connect(self.repo.root)
        self.addCleanup(self.conn.close)
        self.company = Orchestrator(self.conn)
        self.project_id = self.company.create_project("레퍼런스 파이프라인")
        self.lead = ProductGTMLead(
            self.company, product_skills.FixtureSourceProvider(OBSERVED))

        self.company.transition(self.project_id, state.DISCOVERY)
        self.lead.discover(self.project_id, "아는 사람이 추천한 식당만 쌓이는 지도")
        self.company.transition(self.project_id, state.VALIDATION)
        self.report = self.lead.validate(self.project_id)
        self.lead.specify(self.project_id, features=self.features())
        self.company.transition(self.project_id, state.PRODUCT_READY)
        self.company.transition(self.project_id, state.DESIGNING)
        self.design = DesignLead(self.company)

    def features(self) -> list[dict]:
        ref = synthesis.insights_from(self.report)[0]["insight_id"]
        return [dict(item, insight_ref=ref) for item in FEATURES]

    def product_spec(self) -> dict:
        return self.company.artifact(self.project_id, contracts.PRODUCT_SPEC)

    def providers(self):
        return design_sources.providers_from_file(REFERENCES)


# ===================== 1. 레퍼런스가 실제로 설계에 들어온다


class ReferencePipelineTest(PipelineCase):
    def test_without_providers_nothing_arrives(self):
        """예전 동작 — 연결이 없으면 참고가 하나도 오지 않는다."""
        body = self.design.draft(self.project_id)
        self.assertEqual(body["reference_digests"], [])
        self.assertTrue(self.design.last_routing.skipped)

    def test_a_connected_provider_reaches_the_design_spec(self):
        spec = self.design.design(self.project_id, providers=self.providers())
        digests = spec["reference_digests"]
        self.assertTrue(digests)
        for entry in digests:
            self.assertTrue(entry["adopt_principles"])
            self.assertTrue(entry["avoid_copying"])
            self.assertTrue(entry["url"])
            self.assertEqual(contracts.DIGEST.problems(entry), [])

    def test_the_digest_carries_provenance_not_the_body(self):
        spec = self.design.design(self.project_id, providers=self.providers())
        entry = spec["reference_digests"][0]
        self.assertIn("saasui", entry["source"])
        self.assertTrue(entry["observed_pattern"])
        self.assertNotIn("body", entry)

    def test_each_reference_is_tied_to_a_flow(self):
        """어디에도 이어지지 않은 참고는 장식이다."""
        spec = self.design.design(self.project_id, providers=self.providers())
        flow_ids = {f["flow_id"] for f in spec["user_flows"]}
        flow_names = {f["name"] for f in spec["user_flows"]}
        for entry in spec["reference_digests"]:
            related = entry.get("related_screen_or_flow")
            self.assertTrue(related)
            self.assertTrue(related in flow_ids or related in flow_names, related)

    def test_review_sees_the_reference_axis(self):
        """digest 가 있으면 레퍼런스 관점이 실제로 판단한다."""
        body = self.design.draft(self.project_id, providers=self.providers())
        stripped = json.loads(json.dumps(body))
        stripped["reference_digests"][0]["avoid_copying"] = []
        result = review.review(stripped, self.product_spec())
        self.assertFalse(result.ok)
        self.assertTrue(any("베끼지 않을" in f.detail for f in result.findings))

    def test_the_router_records_what_it_skipped(self):
        """연결이 없는 참고처는 조용히 넘어가지 않는다."""
        self.design.draft(self.project_id)
        self.assertTrue(any("Provider 가 없다" in why or "UNAVAILABLE" in why
                            for why in self.design.last_routing.skipped))

    def test_the_cli_can_connect_references(self):
        code = cli.main(["--root", str(self.repo.root), "design",
                         "--project", str(self.project_id),
                         "--references", str(REFERENCES)])
        self.assertEqual(code, 0)
        spec = self.company.artifact(self.project_id, contracts.DESIGN_SPEC)
        self.assertTrue(spec["reference_digests"])


class ReferenceFileTest(unittest.TestCase):
    """파일이 잘못돼 있으면 어디가 왜 잘못됐는지 말해야 한다."""

    def test_the_tracked_reference_file_loads(self):
        providers = design_sources.providers_from_file(REFERENCES)
        saasui = providers[design_sources.SAASUI]
        self.assertTrue(saasui.available())
        self.assertEqual(saasui.state(), design_sources.AVAILABLE)

    def test_unlisted_sources_stay_unavailable(self):
        providers = design_sources.providers_from_file(REFERENCES)
        for name in (design_sources.LAPA_NINJA, design_sources.CODROPS):
            self.assertFalse(providers[name].available(), name)

    def test_a_missing_file_says_so(self):
        with self.assertRaises(design_sources.ReferenceFileError) as ctx:
            design_sources.providers_from_file(PROJECT_DIR / "없는파일.json")
        self.assertIn("없는파일", str(ctx.exception))

    def test_an_unknown_source_is_refused(self):
        with _temp_json({"references": [{
                "reference_id": "x", "source": "dribbble", "title": "t",
                "observed_pattern": "p", "adopt": ["a"]}]}) as path:
            with self.assertRaises(design_sources.ReferenceFileError) as ctx:
                design_sources.providers_from_file(path)
            self.assertIn("dribbble", str(ctx.exception))

    def test_a_reference_without_adopt_is_refused(self):
        """무엇을 가져올지 없는 참고는 '다 베껴도 된다' 와 같다."""
        with _temp_json({"references": [{
                "reference_id": "x", "source": "saasui", "title": "t",
                "observed_pattern": "p", "adopt": []}]}) as path:
            with self.assertRaises(design_sources.ReferenceFileError) as ctx:
                design_sources.providers_from_file(path)
            self.assertIn("adopt", str(ctx.exception))


class _temp_json:
    def __init__(self, body: dict) -> None:
        self.body = body
        self.repo = TempRepo()

    def __enter__(self) -> Path:
        path = self.repo.root / "references.json"
        path.write_text(json.dumps(self.body, ensure_ascii=False), encoding="utf-8")
        return path

    def __exit__(self, *exc) -> None:
        self.repo.cleanup()


# ===================== 2. 인용은 조용히 사라지지 않는다


class UnresolvedCitationTest(PipelineCase):
    def test_an_unresolved_hint_becomes_a_finding(self):
        hint = "SaaSUI 처럼 사이드바에 주 목적지를 둔다"
        interpretation = references.interpret([hint])
        self.assertIn(hint, interpretation.unresolved)

        body = self.design.draft(self.project_id, [hint])
        result = review.review(body, self.product_spec(), interpretation)
        self.assertFalse(result.ok)
        self.assertTrue(any("원칙으로 옮기지 못했다" in f.detail
                            for f in result.findings))

    def test_design_refuses_while_a_citation_is_unresolved(self):
        with self.assertRaises(DesignError) as ctx:
            self.design.design(self.project_id, ["아무도 모르는 표현"])
        self.assertIn("원칙으로 옮기지 못했다", str(ctx.exception))
        self.assertIsNone(
            self.company.artifact(self.project_id, contracts.DESIGN_SPEC))

    def test_a_recognised_hint_passes(self):
        spec = self.design.design(self.project_id, ["밀도 높게, 장식은 줄여서"])
        self.assertIsNotNone(spec)

    def test_a_reference_file_is_the_other_way_to_answer_it(self):
        """힌트를 못 알아들으면 근거를 파일로 넣으면 된다."""
        spec = self.design.design(self.project_id, providers=self.providers())
        self.assertTrue(spec["reference_digests"])


# ===================== 3. 리뷰가 독립 기준으로 본다


class ReviewIndependenceTest(PipelineCase):
    def test_review_catches_what_the_gate_ux_judge_cannot(self):
        """리뷰가 게이트 판정자를 그대로 부르면 이 검사는 통과할 수 없다.

        아래 두 결함은 `quality.ux_verdict` 가 보지 않는 것이다 - 흐름 수,
        화면 연결, 상태 목록은 그대로이기 때문이다. 리뷰가 ProductSpec 을
        기준으로 따로 보기 때문에 걸린다.
        """
        drifted = json.loads(json.dumps(self.design.draft(self.project_id)))
        drifted["user_flows"][0]["user_task"] = "전혀 다른 것을 한다"

        cloned = json.loads(json.dumps(self.design.draft(self.project_id)))
        purpose = cloned["screen_specs"][0]["purpose"]
        for screen in cloned["screen_specs"]:
            screen["purpose"] = purpose

        for label, body in (("과업 drift", drifted), ("화면 목적 복제", cloned)):
            with self.subTest(label=label):
                self.assertTrue(
                    quality.ux_verdict(body, self.product_spec()).ok,
                    f"{label}: 게이트 UX 판정자는 이것을 보지 못한다")
                self.assertFalse(
                    review.review(body, self.product_spec()).ok,
                    f"{label}: 리뷰는 잡아야 한다")

    def test_a_structurally_complete_design_on_a_meaningless_spec_fails(self):
        """구조는 갖췄지만 Product intent 가 없는 명세 위에 선 설계."""
        body = self.design.draft(self.project_id)
        legacy = dict(self.product_spec())
        legacy.pop("features")
        result = review.review(body, legacy)
        self.assertFalse(result.ok)
        self.assertTrue(any("Feature 선언이 없다" in f.detail
                            for f in result.findings))

    def test_a_flow_that_drifts_from_the_user_task_is_caught(self):
        body = self.design.draft(self.project_id)
        body["user_flows"][0]["user_task"] = "다른 것을 한다"
        result = review.review(body, self.product_spec())
        self.assertTrue(any("다른 과업" in f.detail for f in result.findings))

    def test_an_unverified_acceptance_criterion_is_caught(self):
        body = self.design.draft(self.project_id)
        for screen in body["screen_specs"]:
            screen["verifies"] = []
        result = review.review(body, self.product_spec())
        self.assertTrue(any("확인하지 않는 완료 조건" in f.detail
                            for f in result.findings))

    def test_a_flow_for_an_undeclared_feature_is_caught(self):
        body = self.design.draft(self.project_id)
        body["user_flows"][0]["feature_ref"] = "f-없는기능"
        result = review.review(body, self.product_spec())
        self.assertTrue(any("ProductSpec 에 없는 기능" in f.detail
                            for f in result.findings))

    def test_duplicated_screen_purposes_are_caught(self):
        body = self.design.draft(self.project_id)
        purpose = body["screen_specs"][0]["purpose"]
        for screen in body["screen_specs"]:
            screen["purpose"] = purpose
        result = review.review(body, self.product_spec())
        self.assertTrue(any("같은 화면 목적" in f.detail for f in result.findings))

    def test_accessibility_rules_stay_independent(self):
        body = self.design.draft(self.project_id)
        body["accessibility_rules"] = []
        result = review.review(body, self.product_spec())
        self.assertTrue(any("접근성" in f.detail for f in result.findings))

    def test_a_good_design_still_passes(self):
        body = self.design.draft(self.project_id, providers=self.providers())
        result = review.review(body, self.product_spec(),
                               self.design.last_interpretation)
        self.assertTrue(result.ok, result.report())


# ===================== 4. DESIGN_READY 다음으로 갈 운영 경로


class EngineeringLifecycleTest(PipelineCase):
    """실제 하네스를 끝까지 돌린다. 대역으로 끝내지 않는다."""

    def setUp(self) -> None:
        super().setUp()
        self.design.design(self.project_id, providers=self.providers())
        self.company.transition(self.project_id, state.DESIGN_READY)

    def drive_harness(self, run_id: str) -> list[int]:
        goal_id = adapter.parse_run_id(run_id)
        conn = harness_db.connect(self.repo.root)
        try:
            task_ids = [row["id"] for row in harness_tasks.goal_tasks(conn, goal_id)]
        finally:
            conn.close()
        for task_id in task_ids:
            ref = str(task_id)
            promoted = promote_governed_review(self.repo.root, task_id)
            self.assertEqual(promoted["task_id"], task_id)
            self.assertEqual(self._harness(["complete", "--task", ref]), 0)
        return task_ids

    def test_manual_review_pass_does_not_complete(self):
        self.company.transition(self.project_id, state.BUILDING)
        run_id = lifecycle.submit(self.conn, self.project_id, VERIFICATION,
                                  root=self.repo.root)
        goal_id = adapter.parse_run_id(run_id)
        conn = harness_db.connect(self.repo.root)
        try:
            task_id = harness_tasks.goal_tasks(conn, goal_id)[0]["id"]
        finally:
            conn.close()
        ref = str(task_id)
        for argv in (["task", "start", ref], ["task", "verify", ref],
                     ["test", "run", "--task", ref],
                     ["review", "pass", "--task", ref,
                      "--summary", "manual fixture"]):
            self.assertEqual(self._harness(argv), 0)
        self.assertNotEqual(self._harness(["complete", "--task", ref]), 0)

    def _harness(self, argv: list[str]) -> int:
        origin = os.getcwd()
        os.chdir(self.repo.root)
        try:
            sink = io.StringIO()
            with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
                return harness_cli.main(list(argv))
        finally:
            os.chdir(origin)

    def test_submit_collect_reaches_build_ready(self):
        self.company.transition(self.project_id, state.BUILDING)
        run_id = lifecycle.submit(self.conn, self.project_id, VERIFICATION,
                                  root=self.repo.root)
        self.assertTrue(run_id.startswith(adapter.RUN_ID_PREFIX))

        self.drive_harness(run_id)
        result = lifecycle.collect(self.conn, self.project_id, run_id,
                                   VERIFICATION, root=self.repo.root)
        self.assertEqual(result["artifact_type"], contracts.ENGINEERING_RESULT)
        self.assertTrue(result["tests_passed"])
        self.assertEqual(contracts.problems(result), [])

        lifecycle.advance(self.conn, self.project_id, state.BUILD_READY)
        self.assertEqual(
            self.company.state_of(self.project_id), state.BUILD_READY)

    def test_collect_before_the_harness_finishes_is_refused(self):
        """끝나지 않은 실행에는 EngineeringResult 가 없다."""
        self.company.transition(self.project_id, state.BUILDING)
        run_id = lifecycle.submit(self.conn, self.project_id, VERIFICATION,
                                  root=self.repo.root)
        with self.assertRaises(adapter.AdapterError):
            lifecycle.collect(self.conn, self.project_id, run_id, VERIFICATION,
                              root=self.repo.root)
        self.assertIsNone(
            self.company.artifact(self.project_id, contracts.ENGINEERING_RESULT))
        failed = [
            row for row in db.rows(self.conn, "department_runs", self.project_id)
            if row["department"] == "engineering" and row["status"] == "failed"
        ]
        self.assertTrue(failed)

    def test_build_ready_is_blocked_without_an_engineering_result(self):
        self.company.transition(self.project_id, state.BUILDING)
        with self.assertRaises(Exception) as ctx:
            lifecycle.advance(self.conn, self.project_id, state.BUILD_READY)
        self.assertIn(contracts.ENGINEERING_RESULT, str(ctx.exception))

    def test_verification_must_be_given(self):
        """Company 는 이 프로젝트를 무엇으로 검증하는지 모른다."""
        with self.assertRaises(adapter.AdapterError):
            lifecycle.submit(self.conn, self.project_id, {},
                             root=self.repo.root)

    def submit_via_cli(self) -> str:
        """CLI 로 적재하고 **화면에 찍힌 것** 을 돌려준다.

        exit code 만 보면 출력이 통째로 사라져도 초록이다. 적재한 자리에서
        무엇이 얼마나 내려갔는지 보이지 않으면, 화면 0개로 내려간 것을
        이미 그 위에 쌓은 뒤에야 알게 된다.
        """
        sink = io.StringIO()
        with contextlib.redirect_stdout(sink):
            code = cli.main(["--root", str(self.repo.root), "engineering", "submit",
                             "--project", str(self.project_id),
                             "--test-command", ALWAYS_PASS,
                             "--build-command", ALWAYS_PASS,
                             "--regression-command", ALWAYS_PASS])
        self.assertEqual(code, 0)
        return sink.getvalue()

    def test_the_submit_cli_shows_how_many_screens_and_flows_went_down(self):
        self.company.transition(self.project_id, state.BUILDING)
        design = self.company.artifact(self.project_id, contracts.DESIGN_SPEC)
        screens = len(design["screen_specs"])
        flows = len(design["user_flows"])
        self.assertTrue(screens and flows, (screens, flows))

        printed = self.submit_via_cli()
        fields = {}
        for token in printed.split():
            key, _, value = token.partition("=")
            fields.setdefault(key, value)

        self.assertEqual(fields.get("screens"), str(screens), printed)
        self.assertEqual(fields.get("flows"), str(flows), printed)

    def test_the_cli_exposes_submit_and_collect(self):
        self.company.transition(self.project_id, state.BUILDING)
        printed = self.submit_via_cli()
        self.assertIn("screens=", printed)
        self.assertIn("flows=", printed)
        run_id = self.company.artifact(self.project_id, contracts.PRODUCT_SPEC) and [
            row["external_ref"]
            for row in db.rows(self.conn, "department_runs", self.project_id)
            if row["department"] == "engineering" and row["external_ref"]
        ][-1]
        self.drive_harness(run_id)
        code = cli.main(["--root", str(self.repo.root), "engineering", "collect",
                         "--project", str(self.project_id), "--run", run_id,
                         "--test-command", ALWAYS_PASS,
                         "--build-command", ALWAYS_PASS,
                         "--regression-command", ALWAYS_PASS])
        self.assertEqual(code, 0)
        self.assertIsNotNone(
            self.company.artifact(self.project_id, contracts.ENGINEERING_RESULT))


# ===================== 5. 남의 실행을 가져올 수 없다


class EngineeringOwnershipTest(EngineeringLifecycleTest):
    """`engineering_run_id` 만 알면 남의 결과를 가져갈 수 있으면 안 된다."""

    def completed_run(self) -> str:
        self.company.transition(self.project_id, state.BUILDING)
        run_id = lifecycle.submit(self.conn, self.project_id, VERIFICATION,
                                  root=self.repo.root)
        self.drive_harness(run_id)
        return run_id

    def second_project_at_building(self) -> int:
        """같은 DB 안의 다른 프로젝트. 스스로 적재한 적은 없다."""
        other = self.company.create_project("남의 프로젝트")
        lead = ProductGTMLead(
            self.company, product_skills.FixtureSourceProvider(OBSERVED))
        self.company.transition(other, state.DISCOVERY)
        lead.discover(other, "다른 제품")
        self.company.transition(other, state.VALIDATION)
        report = lead.validate(other)
        ref = synthesis.insights_from(report)[0]["insight_id"]
        lead.specify(other, features=[
            dict(item, insight_ref=ref) for item in FEATURES])
        self.company.transition(other, state.PRODUCT_READY)
        self.company.transition(other, state.DESIGNING)
        DesignLead(self.company).design(other, providers=self.providers())
        self.company.transition(other, state.DESIGN_READY)
        self.company.transition(other, state.BUILDING)
        return other

    def test_another_project_cannot_collect_the_run(self):
        run_id = self.completed_run()
        other = self.second_project_at_building()
        with self.assertRaises(adapter.AdapterError) as ctx:
            lifecycle.collect(self.conn, other, run_id, VERIFICATION,
                              root=self.repo.root)
        self.assertIn("적재한 실행이 아니다", str(ctx.exception))

    def test_no_artifact_is_created_for_the_other_project(self):
        run_id = self.completed_run()
        other = self.second_project_at_building()
        with self.assertRaises(adapter.AdapterError):
            lifecycle.collect(self.conn, other, run_id, VERIFICATION,
                              root=self.repo.root)
        self.assertIsNone(
            self.company.artifact(other, contracts.ENGINEERING_RESULT))

    def test_the_other_project_cannot_reach_build_ready(self):
        """게이트 우회가 되지 않는지가 핵심이다."""
        run_id = self.completed_run()
        other = self.second_project_at_building()
        with self.assertRaises(adapter.AdapterError):
            lifecycle.collect(self.conn, other, run_id, VERIFICATION,
                              root=self.repo.root)
        result = gates.evaluate(self.conn, other, state.BUILD_READY)
        self.assertFalse(result.ok)
        self.assertTrue(
            any(contracts.ENGINEERING_RESULT in reason
                for reason in result.reasons), result.report())

    def test_a_run_that_was_never_submitted_is_refused(self):
        self.company.transition(self.project_id, state.BUILDING)
        with self.assertRaises(adapter.AdapterError) as ctx:
            lifecycle.collect(self.conn, self.project_id,
                              f"{adapter.RUN_ID_PREFIX}999", VERIFICATION,
                              root=self.repo.root)
        self.assertIn("적재한 실행이 아니다", str(ctx.exception))
        self.assertIsNone(
            self.company.artifact(self.project_id, contracts.ENGINEERING_RESULT))

    def test_the_same_run_cannot_be_collected_twice(self):
        run_id = self.completed_run()
        first = lifecycle.collect(self.conn, self.project_id, run_id,
                                  VERIFICATION, root=self.repo.root)
        with self.assertRaises(adapter.AdapterError) as ctx:
            lifecycle.collect(self.conn, self.project_id, run_id, VERIFICATION,
                              root=self.repo.root)
        self.assertIn("이미 결과로 옮긴", str(ctx.exception))
        stored = [
            payload for payload in self.company.artifacts(self.project_id)
            if payload["artifact_type"] == contracts.ENGINEERING_RESULT
        ]
        self.assertEqual(len(stored), 1)
        self.assertEqual(stored[0]["artifact_id"], first["artifact_id"])

    def test_the_owner_still_collects_normally(self):
        run_id = self.completed_run()
        result = lifecycle.collect(self.conn, self.project_id, run_id,
                                   VERIFICATION, root=self.repo.root)
        self.assertEqual(result["artifact_type"], contracts.ENGINEERING_RESULT)
        lifecycle.advance(self.conn, self.project_id, state.BUILD_READY)
        self.assertEqual(
            self.company.state_of(self.project_id), state.BUILD_READY)


# ===================== 6. Visual 축도 독립 기준으로 본다


class VisualIndependenceTest(PipelineCase):
    def setUp(self) -> None:
        super().setUp()
        self.body = self.design.draft(self.project_id, providers=self.providers())
        self.spec = self.company.artifact(self.project_id, contracts.PRODUCT_SPEC)

    def mutate(self, **changes) -> dict:
        body = json.loads(json.dumps(self.body))
        body.update(changes)
        return body

    def test_visual_review_does_not_call_the_gate_judge(self):
        """구조적 확인 — 판정자 호출이 코드에 없어야 한다."""
        tree = ast.parse((ROOT / "company" / "design" / "review.py").read_text(
            encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name == "_visual":
                called = {
                    ast.unparse(inner.func)
                    for inner in ast.walk(node)
                    if isinstance(inner, ast.Call)
                    and isinstance(inner.func, ast.Attribute)
                }
                self.assertNotIn("quality.visual_verdict", called)
                self.assertFalse([c for c in called if c.endswith("_verdict")])
                return
        self.fail("_visual 을 찾지 못했다")

    def test_a_dangling_token_is_caught(self):
        """게이트도 보는 것이지만, 리뷰가 스스로 보는지 확인한다.

        게이트를 부르지 않게 됐으므로 이런 기본 결함까지 리뷰가 놓치면
        독립화가 아니라 축소가 된다.
        """
        body = json.loads(json.dumps(self.body))
        body["components"][0]["tokens"] = ["없는-토큰"]
        result = review.review(body, self.spec)
        self.assertFalse(result.ok)
        self.assertTrue(any("없는 토큰" in f.detail for f in result.findings))

    def test_a_state_declared_but_never_used_is_caught(self):
        body = json.loads(json.dumps(self.body))
        body["states"] = dict(body["states"], offline="연결이 끊겼을 때")
        self.assertTrue(quality.visual_verdict(body).ok)
        result = review.review(body, self.spec)
        self.assertTrue(any("어느 화면도 다루지 않는다" in f.detail
                            for f in result.findings))

    def test_a_direction_claim_the_tokens_do_not_support_is_caught(self):
        body = json.loads(json.dumps(self.body))
        body["design_tokens"]["typography"] = ["title", "body", "caption"]
        body["visual_direction"]["typography"] = "strong 위계, 본문은 읽기 우선"
        self.assertTrue(quality.visual_verdict(body).ok,
                        "게이트 최소치(3단계)는 충족한다")
        result = review.review(body, self.spec)
        self.assertTrue(any("위계를" in f.detail for f in result.findings))

    def test_a_screen_using_an_uncatalogued_component_is_caught(self):
        body = json.loads(json.dumps(self.body))
        body["screen_specs"][0]["components"] = ["카탈로그-밖-버튼"]
        result = review.review(body, self.spec)
        self.assertTrue(any("카탈로그에 없는 컴포넌트" in f.detail
                            for f in result.findings))

    def test_a_screen_without_responsive_behaviour_is_caught(self):
        body = json.loads(json.dumps(self.body))
        body["screen_specs"][0]["responsive_behavior"] = ""
        result = review.review(body, self.spec)
        self.assertTrue(any("화면 거동이 없는" in f.detail
                            for f in result.findings))

    def test_a_good_design_still_passes(self):
        result = review.review(self.body, self.spec,
                               self.design.last_interpretation)
        self.assertTrue(result.ok, result.report())


if __name__ == "__main__":
    unittest.main()
