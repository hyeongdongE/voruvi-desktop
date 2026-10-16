"""Coverage Matrix — **지도가 거짓말을 하지 못하게 한다.**

지도의 위험은 빈칸이 아니라 **가짜로 채운 칸**이다. 확인할 수 없는 자리를
`AGENT_SECONDARY` 로 적어 두면 표는 예뻐지고 제품은 그만큼 못 미친다.
그래서 여기서 못 박는 것은 「몇 퍼센트 덮였나」가 아니라 —

    빠진 업무가 없는가            146개 업무마다 줄이 있는가
    없는 Agent 를 적지 않았는가   owner 가 실제로 등록된 Agent 인가
    안 덮으면 이유를 적었는가     EXTERNAL·NOT_APPLICABLE 에 note 가 있는가
    P0 를 조용히 비우지 않았는가
    반쪽을 온전한 것으로 세지 않는가
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

from evaluation import coverage as cov


class MatrixIntegrityTest(unittest.TestCase):

    def test_the_matrix_has_no_self_inflicted_problems(self):
        self.assertEqual(cov.problems(), [])

    def test_every_task_in_the_capability_map_has_a_row(self):
        """**빠진 업무는 덮인 업무가 아니다.**"""
        missing = [r["id"] for r in cov.matrix() if r["value"] == "MISSING"]
        self.assertEqual(missing, [])

    def test_the_matrix_does_not_cover_tasks_that_do_not_exist(self):
        ids = {t["id"] for t in cov.tasks()}
        self.assertEqual(sorted(set(cov.COVERAGE) - ids), [])

    def test_every_value_comes_from_the_vocabulary(self):
        for row in cov.matrix():
            self.assertIn(row["value"], cov.VALUES, row["id"])

    def test_agent_owners_are_registered_agents(self):
        from registry.store import Store, seed_dir
        known = {a.agent_id for a in Store(seed_dir()).all()}
        for row in cov.matrix():
            if row["value"] in cov.AGENT_VALUES:
                self.assertIn(row["owner"], known, row["id"])

    def test_the_rejected_example_never_owns_a_task(self):
        """거부 사례는 **쓰라고 둔 것이 아니다.**"""
        for row in cov.matrix():
            self.assertNotEqual(row["owner"], "overreaching-reviewer",
                                row["id"])


class HonestyTest(unittest.TestCase):

    def test_not_covering_something_requires_a_reason(self):
        for row in cov.matrix():
            if row["value"] in cov.UNCOVERED:
                self.assertTrue(row["note"].strip(), row["id"])

    def test_no_p0_task_is_left_uncovered(self):
        holes = [r["id"] for r in cov.matrix()
                 if r["priority"] == "P0" and r["value"] in cov.UNCOVERED]
        self.assertEqual(holes, [])

    def test_partial_p0_coverage_is_listed_as_a_gap(self):
        """**반쪽은 반쪽이라고 적는다.** 지금 P0 세 자리가 그렇다.

        `backend.transaction` 은 코드 모양까지만 보고 실제 경합을 재현하지
        않는다. `security.dependency` 는 고정 규율까지이고 CVE 매칭은 외부
        DB 가 있어야 한다. `legal.dep_license` 는 파이썬이 탐지하되 **결론은
        사람이 낸다.** 셋 다 표에서는 덮인 칸으로 보이므로 따로 모은다.
        """
        partial = {r["id"]: r["gap"] for r in cov.gaps()
                   if r["priority"] == "P0"}
        self.assertEqual(partial, {
            "backend.transaction": "반쪽",
            "security.dependency": "반쪽",
            "legal.dep_license": "사람 확정 필요"})

    def test_the_unverifiable_p1_areas_are_named_not_hidden(self):
        """확인 못 하는 P1 을 `AGENT_*` 로 덮어 적지 않았는가."""
        named = {r["id"] for r in cov.matrix()
                 if r["priority"] == "P1" and r["value"] == cov.EXTERNAL}
        self.assertTrue(
            {"backend.concurrency", "frontend.browser", "db.db_transaction",
             "test.e2e", "ux.usability"} <= named)

    def test_research_is_a_workflow_and_not_an_agent(self):
        """**Agent 를 지운 것이지 조사를 지운 것이 아니다.**"""
        for task_id in ("research.technical", "research.source_verify",
                        "research.official_docs"):
            row = cov.COVERAGE[task_id]
            self.assertEqual(row["value"], cov.WORKFLOW, task_id)
            self.assertEqual(row["owner"], "supervisor.research", task_id)

    def test_hard_controls_are_not_assigned_to_agents(self):
        """회귀와 라이선스 판정은 **모델이 아니라 파이썬이** 한다."""
        for task_id in ("test.regression", "legal.dep_license"):
            self.assertEqual(cov.COVERAGE[task_id]["value"],
                             cov.DETERMINISTIC_CONTROL, task_id)

    def test_irreversible_operations_belong_to_a_human(self):
        for task_id in ("devops.deployment", "devops.rollback", "cloud.iam",
                        "sre.incident", "legal.privacy"):
            self.assertEqual(cov.COVERAGE[task_id]["value"], cov.HUMAN,
                             task_id)


class GeneratedFilesTest(unittest.TestCase):
    """**생성물이 소스와 갈라지면 둘 다 못 믿는다.**"""

    def test_the_written_json_matches_what_the_code_produces(self):
        path = Path("evaluation/coverage-matrix.json")
        self.assertTrue(path.exists(), "먼저 python -m evaluation.coverage")
        on_disk = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(on_disk["rows"], cov.matrix())
        self.assertEqual(on_disk["summary"], cov.summary())

    def test_the_written_markdown_matches_what_the_code_produces(self):
        path = Path("docs/agents/COVERAGE-MATRIX.md")
        self.assertEqual(path.read_text(encoding="utf-8"), cov.render())

    def test_the_markdown_says_it_is_generated(self):
        body = Path("docs/agents/COVERAGE-MATRIX.md").read_text(
            encoding="utf-8")
        self.assertIn("손으로 고치지 마라", body)


if __name__ == "__main__":
    unittest.main()
