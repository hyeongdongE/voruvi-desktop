from __future__ import annotations

import hashlib
import unittest

from web_control_plane.work_request import WorkRequestNeedsCriteria, structure_request


class WorkRequestStructureTest(unittest.TestCase):
    def test_simple_request_stays_lightweight(self):
        original = "  README 문구 한 줄 수정  "
        criteria, meta = structure_request(original)
        self.assertEqual("SIMPLE_REQUEST_DERIVED", meta["acceptance_source"])
        self.assertIn("README", criteria[0])
        self.assertEqual(hashlib.sha256(original.encode()).hexdigest(),
                         meta["original_request_sha256"])

    def test_complex_explicit_sections_preserve_constraints_and_artifacts(self):
        original = ("Implement the import path\nAcceptance criteria:\n"
                    "- Imported models render in Scene 2\n"
                    "- Tests pass\nConstraints:\n- Do not change MeshIds\n"
                    "Non-goals:\n- No new gameplay system\n"
                    "Artifacts:\n- QA report")
        criteria, meta = structure_request(original)
        self.assertEqual(["Imported models render in Scene 2", "Tests pass"], criteria)
        self.assertEqual(["Do not change MeshIds"], meta["constraints"])
        self.assertEqual(["No new gameplay system"], meta["non_goals"])
        self.assertEqual(["QA report"], meta["requested_artifacts"])

    def test_read_only_request_and_operator_supplied_criteria(self):
        criteria, meta = structure_request(
            "현재 상태를 변경 없이 요약해줘.",
            acceptance_criteria=["현재 상태와 근거를 보고한다"])
        self.assertEqual(["현재 상태와 근거를 보고한다"], criteria)
        self.assertEqual("OPERATOR_SUPPLIED", meta["acceptance_source"])

    def test_multi_artifact_and_explicit_constraints(self):
        original = ("Build the release\n완료 조건:\n1. CLI build passes\n"
                    "2. Web smoke passes\n산출물:\n- build log\n- test report\n"
                    "금지:\n- no production reset")
        criteria, meta = structure_request(original)
        self.assertEqual(2, len(criteria))
        self.assertEqual(["build log", "test report"], meta["requested_artifacts"])
        self.assertEqual(["no production reset"], meta["non_goals"])

    def test_ambiguous_or_complex_unstructured_request_requires_criteria(self):
        for original in ("좋게 해줘", "Improve the system " * 20):
            with self.subTest(original=original[:20]), self.assertRaises(WorkRequestNeedsCriteria):
                structure_request(original)

    def test_worker_cannot_submit_empty_or_duplicate_success_contract(self):
        for criteria in ([], ["test", "test"], [" "]):
            with self.subTest(criteria=criteria), self.assertRaises(WorkRequestNeedsCriteria):
                structure_request("small task", acceptance_criteria=criteria)


if __name__ == "__main__":
    unittest.main()
