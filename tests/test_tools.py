"""Tool / MCP Evolution 테스트.

핵심 질문 하나: **도구가 자기 권한을 넓힐 수 있는가.** 넓힐 수 있으면 선언은 장식이다.
"""

import unittest
from pathlib import Path

from harness import db, evolve, manifest, tools
from harness.manifest import ManifestError

from tests.support import TempRepo

CLEAN_MANIFEST = """\
name: probe
description: 테스트용 도구
network: []
filesystem:
  read:
    - _workspace
  write:
    - _workspace/tmp
secrets: []
risk: low
"""

CLEAN_SOURCE = '''\
"""선언한 것만 하는 도구."""

from __future__ import annotations

import argparse
from pathlib import Path

WRITE_ROOT = Path("_workspace/tmp")


def summarize(lines):
    return len([line for line in lines if line.strip()])


def selftest() -> int:
    assert summarize(["a", "", "b"]) == 2
    WRITE_ROOT.mkdir(parents=True, exist_ok=True)
    (WRITE_ROOT / "probe.txt").write_text("ok", encoding="utf-8")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    return selftest() if args.selftest else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

CLEAN_TESTS = '''\
import unittest

import tool


class SummarizeTest(unittest.TestCase):
    def test_counts_non_empty(self):
        self.assertEqual(tool.summarize(["a", "", "b"]), 2)

    def test_empty_input(self):
        self.assertEqual(tool.summarize([]), 0)
'''


class ManifestTest(unittest.TestCase):
    def test_reads_the_documented_shape(self):
        capability = manifest.load(CLEAN_MANIFEST)
        self.assertEqual(capability.risk, "low")
        self.assertEqual(capability.fs_read, ["_workspace"])
        self.assertEqual(capability.fs_write, ["_workspace/tmp"])
        self.assertEqual(capability.network, [])
        self.assertEqual(capability.secrets, [])

    def test_list_under_a_key_is_supported(self):
        """`read:` 아래 `- workspace` 는 가장 흔한 형태다."""
        capability = manifest.load(
            "filesystem:\n  read:\n    - workspace\n  write: []\nsecrets: []\nrisk: low\n"
        )
        self.assertEqual(capability.fs_read, ["workspace"])

    def test_missing_risk_is_rejected(self):
        with self.assertRaises(ManifestError):
            manifest.load("network: []\nsecrets: []\n")

    def test_unknown_risk_is_rejected(self):
        with self.assertRaises(ManifestError):
            manifest.load("network: []\nsecrets: []\nrisk: 없음\n")

    def test_unknown_top_level_key_is_rejected(self):
        """조용히 무시하면 선언에 없는 권한이 숨는다."""
        with self.assertRaises(ManifestError):
            manifest.load("network: []\nsecrets: []\nrisk: low\ndatabase: prod\n")

    def test_tabs_are_rejected(self):
        with self.assertRaises(ManifestError):
            manifest.load("filesystem:\n\tread: []\nsecrets: []\nrisk: low\n")


class ReviewPolicyTest(unittest.TestCase):
    def review(self, text):
        return manifest.review(manifest.load(text))

    def test_workspace_only_low_risk_is_auto_approvable(self):
        self.assertTrue(self.review(CLEAN_MANIFEST).auto_approvable)

    def test_secrets_are_never_auto_approved(self):
        text = CLEAN_MANIFEST.replace("secrets: []", "secrets:\n  - GITHUB_TOKEN")
        review = self.review(text)
        self.assertFalse(review.auto_approvable)
        self.assertTrue(any("자격증명" in r for r in review.reasons))

    def test_network_is_never_auto_approved(self):
        text = CLEAN_MANIFEST.replace("network: []", "network:\n  - api.example.com")
        self.assertFalse(self.review(text).auto_approvable)

    def test_non_low_risk_is_never_auto_approved(self):
        self.assertFalse(self.review(CLEAN_MANIFEST.replace("risk: low", "risk: medium")).auto_approvable)

    def test_writing_outside_workspace_is_never_auto_approved(self):
        text = CLEAN_MANIFEST.replace("    - _workspace/tmp", "    - /etc")
        self.assertFalse(self.review(text).auto_approvable)

    def test_parent_traversal_is_never_auto_approved(self):
        text = CLEAN_MANIFEST.replace("    - _workspace/tmp", "    - ../outside")
        self.assertFalse(self.review(text).auto_approvable)

    def test_production_reference_is_never_auto_approved(self):
        text = CLEAN_MANIFEST.replace("    - _workspace", "    - prod-db")
        self.assertFalse(self.review(text).auto_approvable)

    def test_destructive_reference_is_never_auto_approved(self):
        text = CLEAN_MANIFEST.replace("network: []", "network:\n  - delete.example.com")
        self.assertFalse(self.review(text).auto_approvable)


class EscalationTest(unittest.TestCase):
    def test_adding_network_is_escalation(self):
        before = manifest.load(CLEAN_MANIFEST)
        after = manifest.load(
            CLEAN_MANIFEST.replace("network: []", "network:\n  - api.example.com")
        )
        self.assertTrue(manifest.escalates(before, after))

    def test_raising_risk_is_escalation(self):
        before = manifest.load(CLEAN_MANIFEST)
        after = manifest.load(CLEAN_MANIFEST.replace("risk: low", "risk: high"))
        self.assertIn("risk 상향", " ".join(manifest.escalates(before, after)))

    def test_narrowing_is_not_escalation(self):
        before = manifest.load(CLEAN_MANIFEST)
        after = manifest.load(CLEAN_MANIFEST.replace("    - _workspace\n", ""))
        self.assertEqual(manifest.escalates(before, after), [])

    def test_identical_is_not_escalation(self):
        capability = manifest.load(CLEAN_MANIFEST)
        self.assertEqual(manifest.escalates(capability, capability), [])


class StaticObservationTest(unittest.TestCase):
    def observe(self, source):
        return tools.observe(source)

    def test_network_import_is_seen(self):
        self.assertTrue(self.observe("import urllib.request\n").network)

    def test_process_import_is_seen(self):
        self.assertTrue(self.observe("import subprocess\n").process)

    def test_write_call_is_seen(self):
        self.assertTrue(self.observe("p.write_text('x')\n").fs_write)

    def test_open_write_mode_is_seen(self):
        self.assertTrue(self.observe("open('a', 'w')\n").fs_write)
        self.assertFalse(self.observe("open('a')\n").fs_write)

    def test_secret_env_access_is_seen(self):
        seen = self.observe("import os\nos.environ['GITHUB_TOKEN']\n")
        self.assertEqual(seen.secrets, ["GITHUB_TOKEN"])

    def test_ordinary_env_access_is_not_flagged(self):
        self.assertEqual(self.observe("import os\nos.environ['HOME']\n").secrets, [])

    def test_clean_tool_declares_what_it_does(self):
        seen = self.observe(CLEAN_SOURCE)
        capability = manifest.load(CLEAN_MANIFEST)
        self.assertEqual(tools.mismatch(seen, capability), [])


class ToolPipelineTest(unittest.TestCase):
    def setUp(self):
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        self.repo.write(".gitignore", "_workspace/\n")
        for name in ("proposals", "experiments", "promoted", "rejected", "archive"):
            (self.repo.root / "evolution" / name).mkdir(parents=True, exist_ok=True)
        self.conn = db.connect(self.repo.root)
        self.addCleanup(self.conn.close)

    def stage(self, ref="t-0001", source=CLEAN_SOURCE, manifest_text=CLEAN_MANIFEST,
              tests=CLEAN_TESTS, name="probe"):
        return tools.stage(
            self.conn, self.repo.root, ref, name, "테스트용 필요",
            source=source, capability_yaml=manifest_text, tests=tests,
        )

    def gates(self, record):
        return {g["name"]: g["ok"] for g in record.gates}

    # ------------------------------------------------------------ 정상 경로

    def test_clean_candidate_passes_every_gate(self):
        self.stage()
        record = tools.experiment(self.conn, self.repo.root, "t-0001")
        self.assertEqual(record.verdict, "promote", record.reason)
        self.assertEqual(set(self.gates(record).values()), {True})

    def test_staging_is_not_production(self):
        self.stage()
        self.assertTrue(tools.staging_dir(self.repo.root, "t-0001").is_dir())
        self.assertFalse(tools.production_dir(self.repo.root, "probe").is_dir())

    def test_promotion_moves_it_into_production_with_its_manifest(self):
        self.stage()
        result = tools.promote(self.conn, self.repo.root, "t-0001")
        target = tools.production_dir(self.repo.root, "probe")
        for filename in (tools.ENTRY_NAME, tools.MANIFEST_NAME, tools.TEST_NAME):
            self.assertTrue((target / filename).is_file(), filename)
        self.assertEqual(result["candidate_id"], "t-0001")
        self.assertIn("commit_hash", result)

    # ------------------------------------------------------------- 게이트

    def test_missing_tests_fail_the_unit_gate(self):
        self.stage(tests="# 테스트가 없다\n")
        record = tools.experiment(self.conn, self.repo.root, "t-0001")
        self.assertFalse(self.gates(record)["unit"])

    def test_failing_tests_fail_the_unit_gate(self):
        broken = CLEAN_TESTS.replace("self.assertEqual(tool.summarize([]), 0)",
                                     "self.assertEqual(tool.summarize([]), 99)")
        self.stage(tests=broken)
        record = tools.experiment(self.conn, self.repo.root, "t-0001")
        self.assertFalse(self.gates(record)["unit"])

    def test_undeclared_network_fails_the_security_gate(self):
        self.stage(source="import urllib.request\n" + CLEAN_SOURCE)
        record = tools.experiment(self.conn, self.repo.root, "t-0001")
        self.assertFalse(self.gates(record)["security"])
        self.assertIn("network", record.reason)

    def test_undeclared_secret_access_fails_the_security_gate(self):
        source = CLEAN_SOURCE.replace(
            "import argparse", "import argparse\nimport os"
        ).replace(
            "def selftest", "def _k():\n    return os.environ['API_KEY']\n\n\ndef selftest"
        )
        self.stage(source=source)
        record = tools.experiment(self.conn, self.repo.root, "t-0001")
        self.assertFalse(self.gates(record)["security"])

    def test_process_execution_at_low_risk_fails_the_security_gate(self):
        source = CLEAN_SOURCE.replace(
            "import argparse", "import argparse\nimport subprocess"
        )
        self.stage(source=source)
        record = tools.experiment(self.conn, self.repo.root, "t-0001")
        self.assertFalse(self.gates(record)["security"])

    def test_secrets_declaration_needs_human_approval(self):
        self.stage(
            manifest_text=CLEAN_MANIFEST.replace(
                "secrets: []", "secrets:\n  - GITHUB_TOKEN"
            )
        )
        record = tools.experiment(self.conn, self.repo.root, "t-0001")
        self.assertFalse(self.gates(record)["capability"])

    def test_human_approval_unlocks_a_non_auto_capability(self):
        self.stage(
            manifest_text=CLEAN_MANIFEST.replace(
                "secrets: []", "secrets:\n  - GITHUB_TOKEN"
            )
        )
        record = tools.experiment(
            self.conn, self.repo.root, "t-0001", approved_by_human=True
        )
        self.assertTrue(self.gates(record)["capability"], record.reason)

    def test_writing_outside_the_declared_scope_fails_integration(self):
        source = CLEAN_SOURCE.replace(
            '(WRITE_ROOT / "probe.txt").write_text("ok", encoding="utf-8")',
            'Path("escaped.txt").write_text("ok", encoding="utf-8")',
        )
        self.stage(source=source)
        record = tools.experiment(self.conn, self.repo.root, "t-0001")
        self.assertFalse(self.gates(record)["integration"])
        self.assertIn("선언하지 않은 경로", record.reason)

    def test_failing_selftest_fails_integration(self):
        source = CLEAN_SOURCE.replace("return 0\n\n\ndef main", "return 3\n\n\ndef main")
        self.stage(source=source)
        record = tools.experiment(self.conn, self.repo.root, "t-0001")
        self.assertFalse(self.gates(record)["integration"])

    # -------------------------------------------------- 권한 확대 방지 (핵심)

    def test_a_promoted_tool_cannot_widen_its_own_capability(self):
        self.stage()
        tools.promote(self.conn, self.repo.root, "t-0001")

        widened = CLEAN_MANIFEST.replace(
            "network: []", "network:\n  - api.example.com"
        )
        self.stage(ref="t-0002", manifest_text=widened,
                   source="import urllib.request\n" + CLEAN_SOURCE)
        record = tools.experiment(self.conn, self.repo.root, "t-0002")
        self.assertFalse(self.gates(record)["capability"])
        self.assertIn("권한을 넓히려 한다", record.reason)

    def test_widening_still_needs_human_approval_even_when_declared(self):
        self.stage()
        tools.promote(self.conn, self.repo.root, "t-0001")
        self.stage(
            ref="t-0002",
            manifest_text=CLEAN_MANIFEST.replace("risk: low", "risk: medium"),
        )
        record = tools.experiment(self.conn, self.repo.root, "t-0002")
        self.assertFalse(self.gates(record)["capability"])

    def test_rejected_tool_never_reaches_production(self):
        self.stage(source="import urllib.request\n" + CLEAN_SOURCE)
        with self.assertRaises(PermissionError):
            tools.promote(self.conn, self.repo.root, "t-0001")
        self.assertFalse(tools.production_dir(self.repo.root, "probe").is_dir())

    def test_decision_is_recorded_for_rejected_tools(self):
        self.stage(source="import urllib.request\n" + CLEAN_SOURCE)
        record = tools.experiment(self.conn, self.repo.root, "t-0001")
        evolve.decide(self.conn, self.repo.root, record)
        self.assertTrue(
            (self.repo.root / "evolution" / "rejected" / "t-0001.json").is_file()
        )

    def test_promotion_records_all_four_rollback_fields(self):
        """감사에서 eval_result 가 빠져 있었다 — 되돌릴 때 근거를 알 수 없게 된다."""
        self.stage()
        result = tools.promote(self.conn, self.repo.root, "t-0001")
        for key in ("candidate_id", "eval_result", "promotion_reason", "commit_hash"):
            with self.subTest(field=key):
                self.assertIn(key, result)
                self.assertTrue(result[key], f"{key} 가 비어 있다")
        self.assertEqual(
            set(result["eval_result"]["gates"]), set(tools.TOOL_GATES)
        )

    def test_rolling_back_a_new_tool_uninstalls_it(self):
        """신규 설치는 복원할 이전 버전이 없다 — 되돌리기는 제거다.

        예전에는 archived_baseline 이 None 이라 `root / None` 에서 TypeError 로 죽었다.
        """
        self.stage()
        tools.promote(self.conn, self.repo.root, "t-0001")
        target = tools.production_dir(self.repo.root, "probe")
        self.assertTrue(target.is_dir())

        record = evolve.rollback(
            self.conn, self.repo.root, "t-0001", "감사: 신규 도구 되돌리기"
        )
        self.assertFalse(target.exists())
        self.assertIn("제거", record["restored_from"])

    def test_rolling_back_a_replaced_tool_restores_the_previous_version(self):
        self.stage()
        tools.promote(self.conn, self.repo.root, "t-0001")
        original = (
            tools.production_dir(self.repo.root, "probe") / tools.ENTRY_NAME
        ).read_text(encoding="utf-8")

        # 동작은 그대로 두고 문서만 바꾼다 — 게이트를 통과해야 교체가 일어난다
        changed = CLEAN_SOURCE.replace(
            '"""선언한 것만 하는 도구."""', '"""선언한 것만 하는 도구 (v2)."""'
        )
        self.assertNotEqual(changed, CLEAN_SOURCE)
        self.stage(ref="t-0002", source=changed)
        tools.promote(self.conn, self.repo.root, "t-0002")
        self.assertNotEqual(
            (tools.production_dir(self.repo.root, "probe") / tools.ENTRY_NAME)
            .read_text(encoding="utf-8"),
            original,
        )

        evolve.rollback(self.conn, self.repo.root, "t-0002", "감사: 교체본 되돌리기")
        self.assertEqual(
            (tools.production_dir(self.repo.root, "probe") / tools.ENTRY_NAME)
            .read_text(encoding="utf-8"),
            original,
        )

    def test_promoted_tool_is_closed_to_further_experiments(self):
        self.stage()
        tools.promote(self.conn, self.repo.root, "t-0001")
        with self.assertRaises(PermissionError):
            tools.experiment(self.conn, self.repo.root, "t-0001")


class InstalledToolsTest(unittest.TestCase):
    """이 저장소에 실제로 설치된 도구가 규칙을 지키는가."""

    ROOT = Path(__file__).resolve().parents[1]

    def test_every_installed_tool_declares_a_valid_capability(self):
        for name, capability in tools.installed(self.ROOT):
            with self.subTest(tool=name):
                self.assertIn(capability.risk, manifest.RISK_LEVELS)

    def test_every_installed_tool_matches_its_declaration(self):
        for name, capability in tools.installed(self.ROOT):
            with self.subTest(tool=name):
                source = (
                    tools.production_dir(self.ROOT, name) / tools.ENTRY_NAME
                ).read_text(encoding="utf-8")
                self.assertEqual(
                    tools.mismatch(tools.observe(source), capability), []
                )


if __name__ == "__main__":
    unittest.main()
