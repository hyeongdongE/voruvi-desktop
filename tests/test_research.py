"""조사 절차 — **Agent 를 지운 것이지 조사를 지운 것이 아니다.**

여기서 못 박는 것은 넷이다. 출처 없는 문장을 거부하는가, 급으로 충돌을
가리되 **같은 급이면 고르지 않는가**, 약한 근거를 약하다고 적는가, 그리고
라이선스가 불분명한 출처의 **재사용 경로를 코드가 막는가.**
"""
from __future__ import annotations

import unittest
from pathlib import Path

from supervisor.artifacts import RESEARCH_ARTIFACT, REQUIRED_FIELDS
from supervisor.research import (
    Claim, ResearchError, Source, conduct, ledger_rows, reusable,
)


def official(sid="S1", license="Apache-2.0", usage="OBSERVED"):
    return Source(id=sid, title="공식 문서", url="https://example.com/docs",
                  tier="official_docs", license=license, usage_method=usage,
                  retrieved_at="2026-09-16")


def blog(sid="S2", license="UNKNOWN", usage="OBSERVED"):
    return Source(id=sid, title="어떤 블로그 글", url="https://blog.example/x",
                  tier="third_party", license=license, usage_method=usage,
                  retrieved_at="2026-09-16")


class SourceDisciplineTest(unittest.TestCase):

    def test_a_claim_without_a_source_is_refused(self):
        """**출처 없는 문장은 조사가 아니라 인상이다.**"""
        with self.assertRaises(ResearchError) as caught:
            conduct("무엇이 맞나", [official()],
                    [Claim(id="C1", statement="이렇게 하면 된다")])
        self.assertIn("받치는 출처가 없다", str(caught.exception))

    def test_citing_a_source_that_is_not_listed_is_refused(self):
        with self.assertRaises(ResearchError) as caught:
            conduct("무엇이 맞나", [official()],
                    [Claim(id="C1", statement="x", supported_by=["S9"])])
        self.assertIn("목록에 없는 출처", str(caught.exception))

    def test_a_source_without_an_address_is_refused(self):
        """다시 확인할 수 없는 출처는 출처가 아니다."""
        nowhere = Source(id="S1", title="들은 이야기", url="",
                         tier="third_party")
        with self.assertRaises(ResearchError):
            conduct("무엇이 맞나", [nowhere],
                    [Claim(id="C1", statement="x", supported_by=["S1"])])

    def test_research_with_no_sources_at_all_is_refused(self):
        with self.assertRaises(ResearchError):
            conduct("무엇이 맞나", [], [])


class LicenseGateTest(unittest.TestCase):
    """**UNKNOWN 라이선스는 코드 재사용 경로를 막는다.**"""

    def test_unknown_license_cannot_be_reused(self):
        with self.assertRaises(ResearchError) as caught:
            conduct("어떻게 짜나", [blog(usage="REUSED")],
                    [Claim(id="C1", statement="x", supported_by=["S2"])])
        self.assertIn("재사용하지 않는다", str(caught.exception))

    def test_unknown_license_cannot_be_adapted_either(self):
        """고쳐 쓰는 것도 가져오는 것이다."""
        with self.assertRaises(ResearchError):
            conduct("어떻게 짜나", [blog(usage="ADAPTED")],
                    [Claim(id="C1", statement="x", supported_by=["S2"])])

    def test_unknown_license_may_still_be_observed(self):
        """읽고 요구사항으로 환원하는 것까지 막지는 않는다."""
        done = conduct("어떻게 짜나", [blog(usage="OBSERVED")],
                       [Claim(id="C1", statement="x", supported_by=["S2"])])
        self.assertEqual(reusable(done), [])

    def test_a_clear_license_may_be_reused(self):
        done = conduct("어떻게 짜나", [official(usage="ADAPTED")],
                       [Claim(id="C1", statement="x", supported_by=["S1"])])
        self.assertEqual(reusable(done), ["S1"])

    def test_every_unclear_spelling_is_treated_the_same(self):
        for wording in ("", "UNKNOWN", "unlicensed", "Proprietary",
                        "All Rights Reserved", "see license"):
            with self.subTest(wording=wording):
                with self.assertRaises(ResearchError):
                    conduct("x", [blog(license=wording, usage="REUSED")],
                            [Claim(id="C1", statement="x",
                                   supported_by=["S2"])])


class ConflictTest(unittest.TestCase):

    def test_a_higher_tier_source_wins_and_the_reason_is_recorded(self):
        done = conduct(
            "기본값이 무엇인가", [official(), blog()],
            [Claim(id="C1", statement="기본값은 30초", supported_by=["S1"],
                   contradicts=["C2"]),
             Claim(id="C2", statement="기본값은 60초", supported_by=["S2"])])
        conflicts = done.body["conflicts"]
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]["resolution"], "by_tier")
        self.assertEqual(conflicts[0]["winner"], "C1")
        self.assertIn("1급", conflicts[0]["why"])

    def test_equal_tiers_are_left_unresolved_on_purpose(self):
        """**고르지 않는다.** 임의로 고른 것을 결론처럼 보이게 하지 않는다."""
        done = conduct(
            "기본값이 무엇인가", [blog("S2"), blog("S3")],
            [Claim(id="C1", statement="30초", supported_by=["S2"],
                   contradicts=["C2"]),
             Claim(id="C2", statement="60초", supported_by=["S3"])])
        conflict = done.body["conflicts"][0]
        self.assertEqual(conflict["resolution"], "unresolved")
        self.assertEqual(conflict["winner"], "")
        self.assertTrue(done.body["open_questions"])

    def test_a_contested_claim_is_marked_contested(self):
        done = conduct(
            "기본값이 무엇인가", [blog("S2"), blog("S3")],
            [Claim(id="C1", statement="30초", supported_by=["S2"],
                   contradicts=["C2"]),
             Claim(id="C2", statement="60초", supported_by=["S3"])])
        status = {c["id"]: c["status"] for c in done.body["claims"]}
        self.assertEqual(status, {"C1": "CONTESTED", "C2": "CONTESTED"})

    def test_contradicting_a_claim_that_does_not_exist_is_recorded(self):
        done = conduct("x", [official()],
                       [Claim(id="C1", statement="x", supported_by=["S1"],
                              contradicts=["C9"])])
        self.assertEqual(done.body["conflicts"][0]["resolution"],
                         "unresolved")


class EvidenceStrengthTest(unittest.TestCase):

    def test_a_claim_held_up_only_by_a_blog_is_unverified(self):
        """**제3자 글 하나는 확인이 아니다.**"""
        done = conduct("x", [blog()],
                       [Claim(id="C1", statement="x", supported_by=["S2"])])
        self.assertEqual(done.body["claims"][0]["status"], "UNVERIFIED")

    def test_the_same_claim_with_official_backing_is_supported(self):
        done = conduct("x", [official(), blog()],
                       [Claim(id="C1", statement="x",
                              supported_by=["S1", "S2"])])
        row = done.body["claims"][0]
        self.assertEqual(row["status"], "SUPPORTED")
        self.assertEqual(row["tier"], 1)

    def test_a_public_benchmark_counts_as_support(self):
        bench = Source(id="S4", title="공개 벤치마크", url="https://b.example",
                       tier="public_benchmark", license="MIT")
        done = conduct("x", [bench],
                       [Claim(id="C1", statement="x", supported_by=["S4"])])
        self.assertEqual(done.body["claims"][0]["status"], "SUPPORTED")


class ArtifactShapeTest(unittest.TestCase):

    def test_the_artifact_passes_its_own_schema(self):
        done = conduct("x", [official()],
                       [Claim(id="C1", statement="x", supported_by=["S1"])])
        self.assertEqual(done.kind, RESEARCH_ARTIFACT)
        for key in REQUIRED_FIELDS[RESEARCH_ARTIFACT]:
            self.assertTrue(done.body.get(key), key)

    def test_conflicts_and_open_questions_are_always_present(self):
        """빈 칸과 **아예 없는 칸**은 다르다."""
        done = conduct("x", [official()],
                       [Claim(id="C1", statement="x", supported_by=["S1"])])
        self.assertIn("conflicts", done.body)
        self.assertIn("open_questions", done.body)

    def test_ledger_rows_carry_the_license_and_usage_method(self):
        """조사와 Source Ledger 가 갈라지지 않게 **한 곳에서** 만든다."""
        done = conduct("x", [official(license="Apache-2.0", usage="INSPIRED")],
                       [Claim(id="C1", statement="x", supported_by=["S1"])])
        row = ledger_rows(done)[0]
        self.assertIn("Apache-2.0", row)
        self.assertIn("INSPIRED", row)


if __name__ == "__main__":
    unittest.main()


class AuthorityWiringTest(unittest.TestCase):
    """조사 결과를 **쓰는 자리**에서도 막는가.

    만든 자리에서만 검사하면, 다른 경로로 들어온 조사나 나중에 손댄 조사는
    그대로 통과한다. 그래서 같은 규칙을 Authority 에도 둔다 — 여기는 모델의
    severity 를 한 글자도 읽지 않는 자리다.
    """

    def handoff_with(self, sources):
        from supervisor.artifacts import Artifact, Handoff, RESEARCH_ARTIFACT
        box = Handoff()
        box.put(Artifact(kind=RESEARCH_ARTIFACT, producer="supervisor.research",
                         body={"question": "x", "claims": [{"id": "C1"}],
                               "sources": sources, "conflicts": [],
                               "open_questions": []}))
        return box

    def test_reusing_an_unclear_license_calls_a_human(self):
        from supervisor.authority import research_triggers
        fired = research_triggers(self.handoff_with([
            {"id": "S2", "url": "https://blog.example/x", "license": "UNKNOWN",
             "usage_method": "REUSED"}]))
        self.assertEqual([t.id for t in fired], ["unclear_license_reuse"])

    def test_observing_an_unclear_license_does_not(self):
        from supervisor.authority import research_triggers
        self.assertEqual(research_triggers(self.handoff_with([
            {"id": "S2", "url": "https://blog.example/x", "license": "UNKNOWN",
             "usage_method": "OBSERVED"}])), [])

    def test_a_clear_license_may_be_adapted_without_a_human(self):
        from supervisor.authority import research_triggers
        self.assertEqual(research_triggers(self.handoff_with([
            {"id": "S1", "url": "https://example.com", "license": "Apache-2.0",
             "usage_method": "ADAPTED"}])), [])

    def test_no_research_artifact_means_no_trigger(self):
        from supervisor.artifacts import Handoff
        from supervisor.authority import research_triggers
        self.assertEqual(research_triggers(Handoff()), [])

    def test_the_trigger_is_part_of_the_deterministic_set(self):
        """`deterministic()` 을 통해서도 나와야 실제로 집행된다."""
        from supervisor.authority import deterministic
        fired = deterministic(Path("."), [], self.handoff_with([
            {"id": "S2", "url": "https://blog.example/x", "license": "",
             "usage_method": "ADAPTED"}]), team=[])
        self.assertIn("unclear_license_reuse", [t.id for t in fired])
