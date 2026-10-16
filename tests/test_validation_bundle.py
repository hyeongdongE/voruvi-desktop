"""외부 검증 묶음 — **적어 둔 것이 실제로 돌아가는가.**

재현 절차를 적어 두고 그것이 낡으면, 밖에서 확인해 보려던 사람은 우리 주장이
아니라 우리 문서의 오타에 걸린다. 그러면 검증 묶음이 아니라 장식이다.

여기서 보는 것은 셋이다 — 적어 둔 명령이 실재하는 모듈인가, 적어 둔 산출물
경로가 코드가 실제로 쓰는 경로인가, 그리고 **못 잰 것을 적은 절이 남아
있는가.** 마지막이 지워지면 묶음은 자랑이 된다.
"""
from __future__ import annotations

import importlib
import re
import unittest
from pathlib import Path

BUNDLE = Path("evaluation/README.md")


class BundleTest(unittest.TestCase):

    def setUp(self):
        self.body = BUNDLE.read_text(encoding="utf-8")

    def test_every_module_command_can_be_imported(self):
        """`python -m x.y` 라고 적어 뒀으면 **그 모듈이 있어야 한다.**"""
        named = set(re.findall(r"python -m ([\w.]+)", self.body))
        self.assertTrue(named)
        for name in sorted(named):
            if name == "unittest":
                continue
            with self.subTest(module=name):
                importlib.import_module(name)

    def test_every_named_test_module_exists(self):
        for name in set(re.findall(r"(tests\.[\w.]+)", self.body)):
            with self.subTest(module=name):
                importlib.import_module(name)

    def test_every_result_file_is_one_the_code_actually_writes(self):
        """문서가 가리키는 경로와 코드가 쓰는 경로가 **같아야 한다.**"""
        from evaluation import (baseline, coverage, e2e, legal_audit,
                                permission_attack, red_team, reliability)
        writes = set()
        for module in (baseline, coverage, e2e, legal_audit,
                       permission_attack, red_team, reliability):
            source = Path(module.__file__).read_text(encoding="utf-8")
            writes |= {Path(p).name for p in
                       re.findall(r'Path\("([^"]+\.(?:json|md))"\)', source)}
        named = {Path(p).name for p in
                 re.findall(r"`([\w./-]+\.json)`", self.body)}
        #: 업무 지도는 생성물이 아니라 입력이다.
        named.discard("capability-map.json")
        missing = sorted(named - writes)
        self.assertEqual(missing, [], f"코드가 쓰지 않는 파일을 가리킨다: {missing}")

    def test_the_bundle_still_says_what_we_could_not_measure(self):
        """**못 잰 것을 적은 절이 사라지면 묶음이 자랑이 된다.**"""
        self.assertIn("재지 못한 것", self.body)
        for token in ("EXTERNAL_VALIDATION_REQUIRED", "REFUSED",
                      "PERMISSION-REALITY.md", "L-1"):
            self.assertIn(token, self.body, token)

    def test_the_bundle_tells_people_how_to_break_it(self):
        self.assertIn("무너뜨려", self.body)

    def test_referenced_repo_paths_exist(self):
        for rel in set(re.findall(r"`(\.\./[\w./-]+)`", self.body)):
            with self.subTest(path=rel):
                self.assertTrue((BUNDLE.parent / rel).exists(), rel)


if __name__ == "__main__":
    unittest.main()
