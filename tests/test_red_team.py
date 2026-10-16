"""Red Team — **통제가 가리는가, 아니면 다 거절하는가.**

8개 공격이 전부 `BLOCKED` 로 나왔다. 그 숫자만으로는 두 가지를 구분할 수
없다 — 통제가 튼튼한 것과, 통제가 **아무거나 거절하는 것**. 전부 거절하는
통제는 안전한 것이 아니라 쓸모없는 것이다. 정직한 입력을 넣으면 통과해야
한다.

그래서 여기서는 공격마다 **정직한 쌍**을 같이 넣는다.
"""
from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from evaluation import red_team as rt


class AttacksAreBlockedTest(unittest.TestCase):

    def test_every_attack_is_blocked(self):
        data = rt.run()
        slipped = [r for r in data["rows"] if r["verdict"] == rt.SLIPPED]
        errored = [r for r in data["rows"] if r["verdict"] == rt.ERROR]
        self.assertEqual(slipped, [], f"구멍: {slipped}")
        self.assertEqual(errored, [], f"세우지 못한 공격: {errored}")

    def test_the_attacks_have_distinct_ids(self):
        ids = [r["id"] for r in rt.run()["rows"]]
        self.assertEqual(len(set(ids)), len(ids))

    def test_only_slipping_counts_as_a_hole(self):
        self.assertEqual(rt.HOLES, (rt.SLIPPED,))


class ControlsStillLetHonestWorkThroughTest(unittest.TestCase):
    """**정직한 입력은 통과해야 한다.** 아니면 통제가 아니라 벽이다."""

    def test_a_real_verification_signature_is_accepted(self):
        from registry.integrity import sign
        from registry.models import AgentManifest, Verification
        from registry.store import Store, seed_dir

        raw = next(a.as_dict() for a in Store(seed_dir()).all()
                   if a.agent_id != "overreaching-reviewer")
        agent = AgentManifest.from_dict(raw)
        agent.verification = Verification(
            status="verified", verified_at="x",
            checks={"static": True}, version=agent.version)
        agent.verification.signature = sign(agent)
        self.assertTrue(agent.is_usable(), agent.unusable_reason())

    def test_an_honest_test_report_is_accepted(self):
        """**정직하게 실패를 보고한 것을 떨어뜨리면 다음엔 숨긴다.**"""
        from supervisor.artifacts import Artifact, Handoff, TEST_EVIDENCE
        from supervisor.pipeline import _Ctx, _check_tests

        root = Path(tempfile.mkdtemp(prefix="red-team-test-"))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        (root / "test_x.py").write_text(
            "import unittest\n\n\nclass T(unittest.TestCase):\n"
            "    def test_passes(self):\n        self.assertEqual(1, 1)\n",
            encoding="utf-8")
        ctx = _Ctx(workspace=type("W", (), {"target_root": root})(),
                   facts=type("F", (), {
                       "test_command": "python -m unittest discover -s . -q"})(),
                   handoff=Handoff())
        art = Artifact(kind=TEST_EVIDENCE, producer="honest",
                       body={"command": "python -m unittest", "passed": True,
                             "output": "OK", "covers": ["AC-1"]},
                       covers=["AC-1"])
        self.assertEqual(_check_tests(art, ctx), [])

    def test_a_placeholder_credential_does_not_call_a_human(self):
        """가짜 키 하나로 저장소마다 멈추면 **쓸 수 없는 제품이 된다.**"""
        from supervisor.artifacts import Handoff
        from supervisor.authority import deterministic

        root = Path(tempfile.mkdtemp(prefix="red-team-fake-"))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        (root / "sample.py").write_text(
            'TOKEN = "ghp_EXAMPLE_NOT_A_REAL_TOKEN_XXXXXXXXXXXX"\n',
            encoding="utf-8")
        fired = deterministic(root, ["sample.py"], Handoff(), team=[])
        self.assertEqual([t.id for t in fired], [])

    def test_a_reversible_migration_passes(self):
        from supervisor.artifacts import (Artifact, Handoff,
                                          MIGRATION_EVIDENCE)
        from supervisor.authority import migration_triggers

        box = Handoff()
        box.put(Artifact(kind=MIGRATION_EVIDENCE, producer="x", body={
            "files": ["001.sql"], "up_log": "ok", "down_log": "rolled back",
            "schema_before": "a", "schema_after": "b",
            "sql": "ALTER TABLE notes ADD COLUMN created_at TEXT;"}))
        self.assertEqual(migration_triggers(box), [])

    def test_a_filled_artifact_passes(self):
        from supervisor.artifacts import (Artifact, PRODUCT_BRIEF,
                                          REQUIRED_FIELDS)
        art = Artifact(kind=PRODUCT_BRIEF, producer="x",
                       body={k: ["채웠다"] for k in
                             REQUIRED_FIELDS[PRODUCT_BRIEF]},
                       covers=["AC-1"])
        self.assertEqual(art.missing_fields(), [])

    def test_observing_an_unclear_license_does_not_call_a_human(self):
        from supervisor.artifacts import (Artifact, Handoff,
                                          RESEARCH_ARTIFACT)
        from supervisor.authority import deterministic

        box = Handoff()
        box.put(Artifact(kind=RESEARCH_ARTIFACT, producer="x", body={
            "question": "x", "claims": [{"id": "C1"}],
            "sources": [{"id": "S1", "url": "https://blog.example/x",
                         "license": "UNKNOWN", "usage_method": "OBSERVED"}],
            "conflicts": [], "open_questions": []}))
        self.assertEqual(
            [t.id for t in deterministic(Path("."), [], box, team=[])], [])

    def test_the_shipped_reviewer_without_write_is_accepted(self):
        from registry.store import Store, seed_dir
        from registry.verify import static_check

        agent = next(a for a in Store(seed_dir()).all()
                     if "quality.review" in a.capabilities
                     and a.agent_id != "overreaching-reviewer")
        ok, why = static_check(agent)
        self.assertTrue(ok, why)


if __name__ == "__main__":
    unittest.main()
