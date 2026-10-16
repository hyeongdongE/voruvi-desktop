from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
import tempfile
import unittest

from tests.test_web_read_model import Fixture, SID
from web_control_plane.read_only import SourceReadError
from web_control_plane.task_detail import TaskDetailBuilder


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class TaskDetailProjectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.fixture = Fixture(Path(self.temp.name))
        self.builder = TaskDetailBuilder(
            self.fixture.root, company_session_id=SID, goal_id=1)

    def tearDown(self):
        self.temp.cleanup()

    def test_full_original_request_and_explicit_evidence_are_preserved(self):
        detail = self.builder.build(2)
        self.assertEqual("x" * 1000, detail["task"]["original_request"])
        self.assertEqual("BLOCKED", detail["task"]["canonical_state"])
        self.assertEqual(["ev_1"], [item["evidence_id"]
                                    for item in detail["evidence_refs"]])
        self.assertEqual("private/path.md",
                         detail["evidence_refs"][0]["artifact_ref"])

    def test_result_uses_review_summary_only_when_canonically_completed(self):
        with sqlite3.connect(self.fixture.harness) as conn:
            conn.execute(
                "INSERT INTO runs VALUES(2,1,1,'review','pass',NULL,?,?,'head','t3')",
                ("요청을 충족했고 검증을 통과했습니다.", "fp-review"))
            conn.execute(
                "INSERT INTO transitions VALUES(2,1,'REVIEWING','COMPLETED','gate',?, 't3')",
                ("gate 통과",))
        detail = self.builder.build(1)
        self.assertTrue(detail["result"]["available"])
        self.assertTrue(detail["result"]["evidence_backed"])
        self.assertEqual("요청을 충족했고 검증을 통과했습니다.",
                         detail["result"]["summary"])
        self.assertEqual("harness.run:2", detail["result"]["summary_source"])

    def test_projection_is_read_only_and_omits_raw_run_command(self):
        before = digest(self.fixture.harness)
        detail = self.builder.build(1)
        self.assertEqual(before, digest(self.fixture.harness))
        self.assertNotIn("command", detail["runs"][0])

    def test_read_only_task_result_is_projected_as_user_facing_result(self):
        payload = {
            "summary": "회사 상태를 변경 없이 확인했습니다.",
            "sections": [{"title": "현재 상태", "content": "정상",
                          "fact_refs": ["goal"]}],
            "fact_refs": ["goal"], "limitations": [], "next_actions": [],
        }
        with sqlite3.connect(self.fixture.harness) as conn:
            conn.execute(
                "INSERT INTO task_results(result_id,task_id,claim_id,"
                "execution_unit_id,supervisor_run_id,result_kind,"
                "fact_package_json,result_payload_json,review_payload_json,"
                "fingerprint,artifact_hash,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                ("tr_fixture", 1, "claim_fixture", "unit_fixture", "run_fixture",
                 "READ_ONLY_REPORT", "{}", json.dumps(payload),
                 json.dumps({"verdict": "PASS"}), "fp", "sha256-fixture", "t3"))
        detail = self.builder.build(1)
        self.assertEqual("tr_fixture", detail["result"]["result_id"])
        self.assertEqual(payload["summary"], detail["result"]["summary"])
        self.assertEqual(payload["sections"], detail["result"]["sections"])
        self.assertEqual("harness.task_result:tr_fixture",
                         detail["result"]["summary_source"])
        self.assertEqual("t3", detail["result"]["recorded_at"])
        self.assertEqual([], detail["evidence_refs"])
        self.assertEqual(["goal"], detail["result"]["fact_refs"])

    def test_task_outside_configured_goal_is_not_exposed(self):
        with sqlite3.connect(self.fixture.harness) as conn:
            conn.execute("INSERT INTO goals VALUES(2,'Other','active','t0','t0')")
            conn.execute(
                "INSERT INTO tasks VALUES(3,2,'private',1,'READY',0,3,'[]','{}',NULL,'t0','t0')")
        with self.assertRaises(SourceReadError):
            self.builder.build(3)


if __name__ == "__main__":
    unittest.main()
