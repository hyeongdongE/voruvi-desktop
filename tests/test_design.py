"""Focused design contract used by project-bound UX work verification.

The larger design suites remain in test_company_design; this checks the
approved ProductSpec -> DesignSpec binding that a design handoff depends on.
"""

import unittest

from company import contracts, db
from company.design import DesignLead
from company.design import quality
from company.orchestrator import Orchestrator
from tests.company_fixtures import feature, insight_for
from tests.support import TempRepo
from supervisor.artifacts import Artifact, CODE_REVIEW, DESIGN_SPEC, Handoff
from supervisor.pipeline import _prompt


class DesignPlanBindingTest(unittest.TestCase):
    def test_si_planning_flows_supply_existing_product_intent_to_design(self):
        product = {
            "acceptance_criteria": ["AC-1: 팀원이 일정을 다시 조회할 수 있다"],
            "planning": {
                "requirements": [{"id": "FR-1", "acceptance_criteria": ["AC-1"]}],
                "user_flows": [{"goal": "팀 일정 관리", "requirement_ids": ["FR-1"]}],
            },
        }
        features = quality.intent_of(product)
        self.assertEqual(len(features), 1)
        self.assertEqual(features[0]["user_task"], "팀 일정 관리")
        self.assertEqual(features[0]["acceptance"], product["acceptance_criteria"])
        self.assertEqual(product.get("features"), None)
        product["planning"]["requirements"][0]["acceptance_criteria"] = ["AC-unknown"]
        self.assertEqual(quality.intent_of(product)[0]["acceptance"], [])

    def test_draft_names_its_exact_product_spec(self):
        repo = TempRepo()
        self.addCleanup(repo.cleanup)
        conn = db.connect(repo.root)
        self.addCleanup(conn.close)
        company = Orchestrator(conn)
        project_id = company.create_project("Design binding")
        item = feature("f-work", "할 일 관리", "프로젝트 할 일을 확인한다",
                       ["프로젝트 할 일을 확인할 수 있다"])
        spec = company.save_artifact(
            project_id, contracts.PRODUCT_SPEC,
            problem="팀별 할 일이 흩어져 있다", scope=[item["name"]],
            acceptance_criteria=["프로젝트 할 일을 확인할 수 있다"],
            features=[item], insights=insight_for([item]),
            non_goals=["실시간 채팅"], target_user="팀 프로젝트 참여자",
            value_proposition="한 곳에서 현재 할 일을 확인한다",
            success_metrics=[contracts.criterion(
                "activation", "at_least", 0.3, window="7d",
                role="supporting")],
            gtm_plan={"pricing": [], "distribution": [], "channels": []})
        draft = DesignLead(company).draft(project_id)
        self.assertEqual(draft["product_spec_artifact_id"],
                         spec["artifact_id"])


class DesignPromptTruthTest(unittest.TestCase):
    class _Facts:
        def render(self):
            return "verified fixture"

    def test_producer_reports_only_unresolved_findings(self):
        prompt = _prompt(DESIGN_SPEC, "Correct a prior Design", self._Facts(),
                         Handoff(), [])
        self.assertIn("이번 산출물에서 해결한 결함은 현재 finding이", prompt)
        self.assertIn("고친 결함을 findings에 다시 올리지 마라", prompt)

    def test_design_review_does_not_claim_runtime_qa_pass(self):
        handoff = Handoff()
        handoff.put(Artifact(DESIGN_SPEC, "ui-designer", body={"layout": []}))
        prompt = _prompt(CODE_REVIEW, "Review the Design", self._Facts(),
                         handoff, [])
        self.assertIn("only criteria this exact design artifact can establish", prompt)
        self.assertIn("Runtime-only browser or implementation criteria", prompt)
        self.assertIn("do not claim they passed", prompt)


if __name__ == "__main__":
    unittest.main()
