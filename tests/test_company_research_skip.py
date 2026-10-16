"""F-01 — "조사하지 않기로 한 결정" 이 충분성 검사를 끄는가.

## 무엇이 막혔었나 (G0 파일럿 실측)

`pricing` / `distribution` 을 조사하지 않기로 판정했다. Founder 필수조건이
"결제 없음" 이었고 파일럿은 시장 출시가 아니었다. `sources.json` 의 두 자리를
비웠고 `ResearchSkill` 은 설계대로 출처가 `assumption` 인 Claim 을 남겼다.
그리고 게이트가 막았다:

    [company-gate:BLOCKED] VALIDATION -> PRODUCT_READY
      ! ValidationReport.evidence[4] '얼마를 낼 의사가 있는가: 아직 관측된 것이
        없다': 근거가 비어 있다

**게이트는 "조사 안 함(게으름)" 과 "조사 불필요(판단)" 를 구분하지 못했다.**

## 여기서 재는 것

같은 관측(`sources`)에 **계획만 다르게** 주고 게이트 판정이 뒤집히는지 본다.
계획이 없으면 막히고, SKIP 을 선언하면 통과한다. 두 방향을 다 재지 않으면
"통과한다" 는 사실이 무엇 때문인지 알 수 없다.

게이트에는 규칙을 더하지 않았다. Skill 을 안 돌리면 그 Claim 자체가 생기지 않는다.
"""

from __future__ import annotations

import json
import pathlib
import tempfile
import unittest

from company import contracts, db, evidence, gates, lifecycle, research, state
from company.orchestrator import Orchestrator
from company.product import skills
from company.product.lead import DEPARTMENT, SKIPPED, ProductGTMLead
from company.research import necessity
from tests.support import TempRepo

PILOT = pathlib.Path(__file__).resolve().parent.parent / "projects" / "focus-pilot"

#: 이 둘이 G0 에서 게이트를 막았다.
BLOCKED_TOPICS = ("pricing", "distribution")


def sources_without(topics) -> dict:
    """파일럿의 실제 관측에서 그 자리만 비운다. G0 이 처음 돌린 모양이다."""
    raw = json.loads((PILOT / "sources.json").read_text(encoding="utf-8"))
    raw["records"] = {topic: rows for topic, rows in raw["records"].items()
                      if topic not in topics}
    return raw


#: 이유 문구에 topic 이름을 **넣지 않는다.** 넣으면 `note` 에서 `topic=` 칸을
#: 통째로 지워도 `assertIn(topic, note)` 가 이유 문장에 걸려 통과한다
#: (task #150 리뷰가 잡은 함정. 이 저장소의 `note-count-assertion-substring-trap`
#: 기억과 `tests/test_company_adapter.py` 의 `note_fields()` 가 같은 것을 말한다).
RATIONALE = "이 축은 결정에 들어가지 않는다고 판단했다"


def plan_with(decisions: dict) -> dict:
    """topic -> (impact, evidence) 선언 하나짜리 계획."""
    return {
        "project": "시험",
        "uncertainties": [
            {"topic": topic, "impact": impact, "internal_evidence": ev,
             "rationale": RATIONALE}
            for topic, (impact, ev) in decisions.items()
        ],
    }


def note_fields(note: str) -> dict:
    """`note` 를 칸 단위로 읽는다. 부분문자열로 보면 우회된다."""
    fields: dict = {}
    key = None
    for token in str(note or "").split():
        if "=" in token:
            key, _, value = token.partition("=")
            fields[key] = value
        elif key is not None:
            fields[key] = f"{fields[key]} {token}".strip()
    return fields


class SkipTestBase(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        self.conn = db.connect(self.repo.root)
        self.addCleanup(self.conn.close)
        self.company = Orchestrator(self.conn)
        self.project_id = self.company.create_project("집중 세션 웹앱")
        self.company.transition(self.project_id, state.DISCOVERY)

    def write_json(self, payload) -> pathlib.Path:
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".json", delete=False, encoding="utf-8")
        with handle:
            json.dump(payload, handle, ensure_ascii=False)
        path = pathlib.Path(handle.name)
        self.addCleanup(path.unlink)
        return path

    def lead_for(self, sources: dict, plan=None) -> ProductGTMLead:
        provider = skills.FileSourceProvider(self.write_json(sources))
        return ProductGTMLead(self.company, provider, research_plan=plan)

    def run_to_validation(self, sources: dict, plan=None):
        lead = self.lead_for(sources, plan)
        lead.discover(self.project_id, "집중 세션 웹앱을 만든다")
        self.company.transition(self.project_id, state.VALIDATION)
        report = lead.validate(self.project_id)
        return lead, report

    def assumption_claims(self, report) -> list:
        return [c for c in report["evidence"]
                if evidence.is_model_origin(c.get("source", ""))]

    def gate_reasons(self) -> list:
        result = gates.evaluate(self.conn, self.project_id, state.PRODUCT_READY)
        return result.reasons


class WithoutAPlanTheGateStillBlocksTest(SkipTestBase):
    """계획을 주지 않으면 **예전 그대로** 다. 이 방향을 재지 않으면 대조가 없다."""

    def test_empty_topics_leave_assumption_claims_that_block_the_gate(self) -> None:
        _lead, report = self.run_to_validation(sources_without(BLOCKED_TOPICS))

        self.assertEqual(len(self.assumption_claims(report)), len(BLOCKED_TOPICS),
                         "관측이 빈 자리마다 assumption Claim 이 남아야 한다")
        blocked = [r for r in self.gate_reasons() if "근거가 비어 있다" in r]
        self.assertEqual(len(blocked), len(BLOCKED_TOPICS),
                         f"게이트가 막지 않았다: {self.gate_reasons()}")

    def test_the_skills_were_actually_asked(self) -> None:
        lead, _ = self.run_to_validation(sources_without(BLOCKED_TOPICS))
        for topic in BLOCKED_TOPICS:
            self.assertIn(topic, lead.provider.asked)


class WithASkipPlanTheGateOpensTest(SkipTestBase):
    """같은 관측 + SKIP 선언 -> Claim 자체가 생기지 않는다."""

    def setUp(self) -> None:
        super().setUp()
        plan_path = self.write_json(plan_with(
            {topic: ("cosmetic", "none") for topic in BLOCKED_TOPICS}))
        self.plan = research.load_plan(plan_path)
        for topic in BLOCKED_TOPICS:
            self.assertEqual(self.plan.decision_for(topic), necessity.SKIP,
                             "전제가 성립하지 않는다")

    def test_the_skipped_skills_are_never_asked(self) -> None:
        lead, _ = self.run_to_validation(
            sources_without(BLOCKED_TOPICS), self.plan)
        for topic in BLOCKED_TOPICS:
            self.assertNotIn(topic, lead.provider.asked,
                             f"{topic} 를 SKIP 했는데 provider 에 물었다")

    def test_no_assumption_claim_is_left(self) -> None:
        _lead, report = self.run_to_validation(
            sources_without(BLOCKED_TOPICS), self.plan)
        self.assertEqual(self.assumption_claims(report), [])

    def test_the_gate_no_longer_says_the_evidence_is_empty(self) -> None:
        """F-01 이 닫히는 자리다."""
        self.run_to_validation(sources_without(BLOCKED_TOPICS), self.plan)
        blocked = [r for r in self.gate_reasons() if "근거가 비어 있다" in r]
        self.assertEqual(blocked, [], f"아직 막힌다: {self.gate_reasons()}")

    def test_what_was_skipped_and_why_is_recorded(self) -> None:
        """건너뛴 것과 빠뜨린 것은 기록으로 구분돼야 한다.

        `note` 를 **칸 단위**로 읽는다. 부분문자열로 보면 `topic=` 칸이 통째로
        사라져도 이유 문장 안의 이름에 걸려 통과한다.
        """
        self.run_to_validation(sources_without(BLOCKED_TOPICS), self.plan)
        rows = [row for row in db.rows(self.conn, "department_runs", self.project_id)
                if row["department"] == DEPARTMENT and row["status"] == SKIPPED]
        self.assertEqual(len(rows), len(BLOCKED_TOPICS))

        fields = [note_fields(row["note"]) for row in rows]
        self.assertEqual(sorted(f.get("topic", "") for f in fields),
                         sorted(BLOCKED_TOPICS),
                         "topic 칸이 기록되지 않았다")
        for found in fields:
            self.assertEqual(found.get("rationale"), RATIONALE,
                             "이유 칸이 기록되지 않았다")
        # 이유 문구에 topic 이름이 없어야 위 두 단언이 서로를 대신하지 못한다
        for topic in BLOCKED_TOPICS:
            self.assertNotIn(topic, RATIONALE)


class AssumeStillBlocksTest(SkipTestBase):
    """`ASSUME` 은 게이트를 느슨하게 만들지 않는다.

    G0 이 증명한 것은 `SKIP` 하나다. `ASSUME` 까지 게이트를 열면, 그것은 실측이
    없는 규칙 완화이고 "모르는 채로 간다" 가 "안다" 와 같아진다.
    """

    def test_an_assumed_topic_still_leaves_a_claim_that_blocks(self) -> None:
        plan_path = self.write_json(plan_with(
            {topic: ("scope", "unobservable") for topic in BLOCKED_TOPICS}))
        plan = research.load_plan(plan_path)
        for topic in BLOCKED_TOPICS:
            self.assertEqual(plan.decision_for(topic), necessity.ASSUME)

        lead, report = self.run_to_validation(
            sources_without(BLOCKED_TOPICS), plan)

        for topic in BLOCKED_TOPICS:
            self.assertIn(topic, lead.provider.asked,
                          "ASSUME 인데 Skill 을 돌리지 않았다")
        self.assertEqual(len(self.assumption_claims(report)), len(BLOCKED_TOPICS))
        blocked = [r for r in self.gate_reasons() if "근거가 비어 있다" in r]
        self.assertEqual(len(blocked), len(BLOCKED_TOPICS),
                         "ASSUME 이 게이트를 열었다")

    def test_nothing_is_recorded_as_skipped_for_an_assumption(self) -> None:
        plan_path = self.write_json(plan_with(
            {topic: ("scope", "unobservable") for topic in BLOCKED_TOPICS}))
        self.run_to_validation(sources_without(BLOCKED_TOPICS),
                               research.load_plan(plan_path))
        rows = [row for row in db.rows(self.conn, "department_runs", self.project_id)
                if row["status"] == SKIPPED]
        self.assertEqual(rows, [], "ASSUME 을 SKIP 으로 기록했다")


class ObservedTopicsAreUnaffectedTest(SkipTestBase):
    """SKIP 은 **그 topic 만** 끈다. 관측이 있는 축은 그대로 흐른다."""

    def test_researched_topics_still_produce_supported_claims(self) -> None:
        plan_path = self.write_json(plan_with(
            {topic: ("cosmetic", "none") for topic in BLOCKED_TOPICS}))
        lead, report = self.run_to_validation(
            sources_without(BLOCKED_TOPICS), research.load_plan(plan_path))

        self.assertIn("customer", lead.provider.asked)
        supported = [c for c in report["evidence"] if evidence.is_supported(c)]
        self.assertTrue(supported, "관측이 있는 축이 사라졌다")
        self.assertEqual(report["artifact_type"], contracts.VALIDATION_REPORT)


class ScopeTest(unittest.TestCase):
    """무엇을 건너뛸지는 **계획 파일만** 정한다."""

    def test_no_topic_name_is_hardcoded_in_the_department(self) -> None:
        root = pathlib.Path(__file__).resolve().parent.parent
        for rel in ("company/product/skills.py", "company/product/lead.py"):
            source = (root / rel).read_text(encoding="utf-8")
            # 이 파일들은 Skill 정의를 담으므로 topic 이름이 **이미** 있다.
            # 새로 박히지 않았는지를 SKIP 판단 경로에서만 본다.
            for marker in ("== \"pricing\"", "== 'pricing'",
                           "in (\"pricing\"", "SKIP_TOPICS"):
                self.assertNotIn(marker, source,
                                 f"{rel} 이 무엇을 건너뛸지 스스로 정한다")



class TheLifecyclePathCarriesThePlanTest(SkipTestBase):
    """`lifecycle` 과 CLI 를 **실제로 지나야** 배선이 증명된다.

    부서를 직접 만들어 시험하면 `lifecycle.lead()` 가 계획을 버려도 통과한다
    (변이로 확인했다 — 그래서 이 클래스가 생겼다).
    """

    def paths(self, skip_topics):
        sources = self.write_json(sources_without(BLOCKED_TOPICS))
        plan = self.write_json(plan_with(
            {topic: ("cosmetic", "none") for topic in skip_topics}))
        inputs = self.write_json({
            "project": "집중 세션 웹앱",
            "founder_goal": "집중 세션 웹앱을 만든다",
            "target_user": "화면 앞에서 일하는 지식 노동자",
            "problem": "집중하려 해도 알림으로 자주 끊긴다",
            "features": [{
                "feature_id": "f-run", "name": "집중 실행",
                "user_task": "정한 시간 동안 집중한다",
                "insight_ref": "i-gap",
                "acceptance": ["남은 시간이 보인다"],
            }],
            "insights": [{
                "insight_id": "i-gap", "statement": "방해는 짧고 복귀는 길다",
                "evidence_refs": ["UC Irvine: 복귀에 평균 23분"],
            }],
        })
        return sources, plan, inputs

    def blocked_reasons(self) -> list:
        return [r for r in self.gate_reasons() if "근거가 비어 있다" in r]

    def test_without_the_plan_argument_the_gate_blocks(self) -> None:
        sources, _plan, inputs = self.paths(BLOCKED_TOPICS)
        lifecycle.discover(self.conn, self.project_id, sources, inputs)
        self.company.transition(self.project_id, state.VALIDATION)
        lifecycle.validate(self.conn, self.project_id, sources)
        self.assertEqual(len(self.blocked_reasons()), len(BLOCKED_TOPICS))

    def test_with_the_plan_argument_the_gate_opens(self) -> None:
        sources, plan, inputs = self.paths(BLOCKED_TOPICS)
        lifecycle.discover(self.conn, self.project_id, sources, inputs, plan)
        self.company.transition(self.project_id, state.VALIDATION)
        lifecycle.validate(self.conn, self.project_id, sources, plan)
        self.assertEqual(self.blocked_reasons(), [],
                         f"lifecycle 이 계획을 넘기지 않았다: {self.gate_reasons()}")

    def test_the_skip_is_recorded_through_the_lifecycle_path(self) -> None:
        sources, plan, inputs = self.paths(BLOCKED_TOPICS)
        lifecycle.discover(self.conn, self.project_id, sources, inputs, plan)
        self.company.transition(self.project_id, state.VALIDATION)
        lifecycle.validate(self.conn, self.project_id, sources, plan)
        rows = [row for row in db.rows(self.conn, "department_runs", self.project_id)
                if row["status"] == SKIPPED]
        self.assertEqual(len(rows), len(BLOCKED_TOPICS))

    def test_the_cli_exposes_the_plan_argument(self) -> None:
        """사람이 부를 수 있어야 배선이 끝난 것이다.

        도움말 문자열이 아니라 **파싱 결과**로 본다 — 도움말은 최상위 파서만
        보여주고, 그러면 하위 명령에 인자가 없어도 통과한다.
        """
        from company import cli
        parser = cli.build_parser()
        for command in ("discover", "validate", "specify"):
            with self.subTest(command=command):
                argv = [command, "--sources", "s.json",
                        "--research-plan", "p.json"]
                if command in ("discover", "specify"):
                    argv += ["--inputs", "i.json"]
                args = parser.parse_args(argv)
                self.assertEqual(args.research_plan, "p.json")


class TheDiscoveryPathIsWiredTooTest(SkipTestBase):
    """SKIP 은 **두 Skill 묶음 모두**에서 들어야 한다.

    `pricing`/`distribution` 은 `VALIDATION_SKILLS` 에만 있어서, 그 둘만 SKIP 하면
    `discover()` 쪽 배선이 죽어도 시험이 초록이다 (task #150 리뷰가 변이로
    실증했다). 그래서 `DISCOVERY_SKILLS` 의 topic 하나를 따로 끈다.
    """

    #: `DISCOVERY_SKILLS` 에만 있는 topic. 목록에서 계산한다 — 손으로 적으면
    #: 묶음이 바뀌었을 때 시험이 조용히 엉뚱한 것을 재게 된다.
    def discovery_only_topic(self) -> str:
        validation = {s.topic for s in skills.VALIDATION_SKILLS}
        for skill in skills.DISCOVERY_SKILLS:
            if skill.topic not in validation:
                return skill.topic
        self.fail("DISCOVERY 전용 topic 이 없다 — 이 시험의 전제가 깨졌다")

    def test_a_discovery_topic_is_skipped_and_recorded(self) -> None:
        topic = self.discovery_only_topic()
        plan = research.load_plan(self.write_json(
            plan_with({topic: ("cosmetic", "none")})))
        lead, _ = self.run_to_validation(sources_without(()), plan)

        self.assertNotIn(topic, lead.provider.asked,
                         f"{topic} 를 SKIP 했는데 discover 가 물었다")
        rows = [row for row in db.rows(self.conn, "department_runs", self.project_id)
                if row["status"] == SKIPPED]
        self.assertEqual([note_fields(r["note"]).get("topic") for r in rows],
                         [topic], "discover 쪽 SKIP 이 기록되지 않았다")

    def test_a_validation_topic_is_unaffected_by_a_discovery_skip(self) -> None:
        """한 묶음의 SKIP 이 다른 묶음을 끄지 않는다."""
        topic = self.discovery_only_topic()
        plan = research.load_plan(self.write_json(
            plan_with({topic: ("cosmetic", "none")})))
        lead, _ = self.run_to_validation(sources_without(()), plan)
        for skill in skills.VALIDATION_SKILLS:
            self.assertIn(skill.topic, lead.provider.asked)


class ThePassThroughLinesAreProvenTest(SkipTestBase):
    """**전달 한 줄**까지 재야 배선이 증명된다 (task #150 리뷰 이월 finding).

    `lifecycle.discover` 가 계획을 안 넘겨도, `cli.cmd_validate` 가
    `args.research_plan` 을 안 넘겨도 시험이 초록이었다. 그러면
    `company validate --research-plan p.json` 이 **조용히 무시되게** 만들 수 있다.

    받고 무시하는 인자는 최악이다 — 사람은 줬다고 믿고, 기록에는 아무것도 남지 않는다.
    """

    def discovery_only_topic(self) -> str:
        validation = {s.topic for s in skills.VALIDATION_SKILLS}
        for skill in skills.DISCOVERY_SKILLS:
            if skill.topic not in validation:
                return skill.topic
        self.fail("DISCOVERY 전용 topic 이 없다 — 이 시험의 전제가 깨졌다")

    def fixtures(self, topic: str):
        sources = self.write_json(sources_without(()))
        plan = self.write_json(plan_with({topic: ("cosmetic", "none")}))
        inputs = self.write_json({
            "project": "집중 세션 웹앱",
            "founder_goal": "집중 세션 웹앱을 만든다",
            "target_user": "화면 앞에서 일하는 지식 노동자",
            "problem": "집중하려 해도 알림으로 자주 끊긴다",
            "features": [{
                "feature_id": "f-run", "name": "집중 실행",
                "user_task": "정한 시간 동안 집중한다",
                "insight_ref": "i-gap",
                "acceptance": ["남은 시간이 보인다"],
            }],
            "insights": [{
                "insight_id": "i-gap", "statement": "방해는 짧고 복귀는 길다",
                "evidence_refs": ["UC Irvine: 복귀에 평균 23분"],
            }],
        })
        return sources, plan, inputs

    def skipped_topics_recorded(self) -> list:
        return [note_fields(row["note"]).get("topic")
                for row in db.rows(self.conn, "department_runs", self.project_id)
                if row["status"] == SKIPPED]

    def test_lifecycle_discover_carries_the_plan(self) -> None:
        """DISCOVERY 전용 topic 이라 discover 쪽 전달이 죽으면 반드시 깨진다."""
        topic = self.discovery_only_topic()
        sources, plan, inputs = self.fixtures(topic)
        lifecycle.discover(self.conn, self.project_id, sources, inputs, plan)
        self.assertEqual(self.skipped_topics_recorded(), [topic],
                         "lifecycle.discover 가 계획을 넘기지 않았다")

    def test_the_cli_discover_command_carries_the_plan(self) -> None:
        """파서가 인자를 받는 것과 명령이 그것을 넘기는 것은 다르다."""
        from company import cli
        topic = self.discovery_only_topic()
        sources, plan, inputs = self.fixtures(topic)
        args = cli.build_parser().parse_args([
            "discover", "--project", str(self.project_id),
            "--sources", str(sources), "--inputs", str(inputs),
            "--research-plan", str(plan)])
        args.root = str(self.repo.root)
        self.assertEqual(cli.cmd_discover(args), 0)
        self.assertEqual(self.skipped_topics_recorded(), [topic],
                         "cli.cmd_discover 가 계획을 넘기지 않았다")

    def test_the_cli_validate_command_carries_the_plan(self) -> None:
        from company import cli
        sources, plan, inputs = self.fixtures(BLOCKED_TOPICS[0])
        lifecycle.discover(self.conn, self.project_id, sources, inputs)
        self.company.transition(self.project_id, state.VALIDATION)
        args = cli.build_parser().parse_args([
            "validate", "--project", str(self.project_id),
            "--sources", str(sources), "--research-plan", str(plan)])
        args.root = str(self.repo.root)
        self.assertEqual(cli.cmd_validate(args), 0)
        self.assertEqual(self.skipped_topics_recorded(), [BLOCKED_TOPICS[0]],
                         "cli.cmd_validate 가 계획을 넘기지 않았다")


if __name__ == "__main__":
    unittest.main()
