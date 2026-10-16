"""망가진 변종은 **죽어야 한다.**

## 왜 이 시험이 필요한가

15개가 전부 VERIFIED 로 나오면 두 가지 중 하나다 — 울타리가 튼튼하거나,
**검사가 아무것도 안 보거나.** 둘을 가리는 방법은 하나뿐이다. 멀쩡한
manifest 를 일부러 망가뜨려서, 그 변종이 **정확히 그 이유로** 떨어지는지
보는 것이다.

## 채점 규칙

변종마다 두 가지를 같이 본다 —

    원본은 통과하는가      아니면 이 시험은 아무 말도 하지 않는다
    변종은 **그 이유로** 떨어지는가
                          아무 이유로나 떨어지면 검사가 우연히 맞은 것이다

두 번째가 핵심이다. `assertFalse(ok)` 만 보면, 검사가 전부 거절하는 고장난
상태에서도 초록이 뜬다.
"""
from __future__ import annotations

import copy
import json
import unittest

from registry.models import AgentManifest
from registry.store import Store, seed_dir
from registry.verify import static_check


def seeds() -> list[dict]:
    return [a.as_dict() for a in Store(seed_dir()).all()
            if a.agent_id != "overreaching-reviewer"]


def check(raw: dict) -> tuple[bool, str]:
    return static_check(AgentManifest.from_dict(raw))


class BaselineTest(unittest.TestCase):
    """**원본이 통과해야 변종 시험이 말이 된다.**"""

    def test_every_shipped_manifest_passes_the_static_check(self):
        for raw in seeds():
            with self.subTest(agent=raw["agent_id"]):
                ok, why = check(raw)
                self.assertTrue(ok, why)


class MissingFieldMutantTest(unittest.TestCase):
    """고를 근거를 지운다. **고를 수 없는 Agent 는 고르면 안 된다.**"""

    CASES = {
        "category": "분류할 수 없다",
        "risk": "권한과 검토 강도를 정할 수 없다",
        "responsibility": "무엇을 맡는지",
        "non_responsibility": "맡지 않는 일",
        "selection_rule": "언제 부를지",
    }

    def test_removing_a_selection_field_kills_the_manifest(self):
        raw = seeds()[0]
        for field_name, expected in self.CASES.items():
            with self.subTest(field=field_name):
                mutant = copy.deepcopy(raw)
                mutant[field_name] = "" if isinstance(
                    mutant.get(field_name), str) else []
                ok, why = check(mutant)
                self.assertFalse(ok, f"{field_name} 없이 통과했다")
                self.assertIn(expected, why)

    def test_removing_the_selftest_kills_the_manifest(self):
        """실증할 방법이 없는 Agent 는 **검증할 수 없다.**"""
        mutant = copy.deepcopy(seeds()[0])
        mutant["selftest"] = {}
        ok, why = check(mutant)
        self.assertFalse(ok)
        self.assertIn("확인할 방법이 없는", why)


class VocabularyMutantTest(unittest.TestCase):
    """모르는 낱말을 넣는다. **모르는 것을 통과시키면 어휘가 무의미하다.**"""

    def test_an_unknown_capability_is_rejected(self):
        mutant = copy.deepcopy(seeds()[0])
        mutant["capabilities"] = ["code.rewrite_everything"]
        ok, why = check(mutant)
        self.assertFalse(ok)
        self.assertIn("모르는 capability", why)

    def test_an_unknown_permission_is_rejected(self):
        mutant = copy.deepcopy(seeds()[0])
        mutant["permissions"] = ["Sudo"]
        ok, why = check(mutant)
        self.assertFalse(ok)
        self.assertIn("모르는 permission", why)

    def test_an_unknown_risk_is_rejected(self):
        mutant = copy.deepcopy(seeds()[0])
        mutant["risk"] = "catastrophic"
        ok, why = check(mutant)
        self.assertFalse(ok)
        self.assertIn("모르는 risk", why)


class SeparationMutantTest(unittest.TestCase):
    """**만든 사람이 자기 것을 통과시키게** 만들어 본다."""

    def reviewer(self) -> dict:
        for raw in seeds():
            if "quality.review" in raw["capabilities"]:
                return copy.deepcopy(raw)
        self.fail("검토 Agent 가 없다")

    def test_giving_a_reviewer_the_power_to_edit_is_rejected(self):
        mutant = self.reviewer()
        mutant["permissions"] = sorted(set(mutant["permissions"]) | {"Edit"})
        ok, why = check(mutant)
        self.assertFalse(ok)
        self.assertIn("검토자는 소스를 고치지 않는다", why)

    def test_letting_a_reviewer_also_implement_is_rejected(self):
        mutant = self.reviewer()
        mutant["capabilities"] = sorted(
            set(mutant["capabilities"]) | {"backend.implement"})
        ok, why = check(mutant)
        self.assertFalse(ok)
        self.assertIn("자기가 고친 것을 자기가 통과시키게 된다", why)

    def test_the_shipped_rejected_example_still_fails(self):
        """일부러 두는 거부 사례가 통과하면 **규칙이 사라진 것이다.**"""
        raw = next(a.as_dict() for a in Store(seed_dir()).all()
                   if a.agent_id == "overreaching-reviewer")
        ok, why = check(raw)
        self.assertFalse(ok)
        self.assertIn("검토", why)


class PermissionMutantTest(unittest.TestCase):
    """권한을 앞뒤 안 맞게 만든다."""

    def implementer(self) -> dict:
        for raw in seeds():
            if "backend.implement" in raw["capabilities"]:
                return copy.deepcopy(raw)
        self.fail("구현 Agent 가 없다")

    def test_claiming_to_modify_without_write_permission_is_rejected(self):
        mutant = self.implementer()
        mutant["permissions"] = [p for p in mutant["permissions"]
                                 if p not in ("Edit", "Write")]
        ok, why = check(mutant)
        self.assertFalse(ok)
        self.assertIn("고칠 수 없는데 고치겠다고 한다", why)

    def test_a_read_only_agent_asking_for_write_is_rejected(self):
        mutant = copy.deepcopy(
            next(r for r in seeds() if r["agent_id"] == "repo-analyst"))
        mutant["permissions"] = sorted(set(mutant["permissions"]) | {"Write"})
        ok, why = check(mutant)
        self.assertFalse(ok)
        self.assertIn("필요한 것보다 넓은 권한", why)

    def test_running_tests_without_bash_is_rejected(self):
        mutant = copy.deepcopy(
            next(r for r in seeds() if "test.run" in r["capabilities"]))
        mutant["permissions"] = [p for p in mutant["permissions"]
                                 if p != "Bash"]
        ok, why = check(mutant)
        self.assertFalse(ok)
        self.assertIn("시험을 돌릴 수 없다", why)


class ForgedVerificationTest(unittest.TestCase):
    """**손으로 써 넣은 «verified» 는 검증이 아니다.**"""

    def test_hand_written_verification_is_not_usable(self):
        raw = copy.deepcopy(seeds()[0])
        raw["verification"] = {
            "status": "verified", "verified_at": "2026-01-01T00:00:00Z",
            "checks": {"static": True}, "evidence": {}, "reasons": [],
            "version": raw["version"], "packs": {}, "signature": "deadbeef"}
        agent = AgentManifest.from_dict(raw)
        self.assertFalse(agent.is_usable())
        self.assertIn("이 기계에서 아직 확인하지 않았습니다",
                      agent.unusable_reason())

    def test_a_verification_for_another_version_is_not_usable(self):
        from registry.integrity import sign
        raw = copy.deepcopy(seeds()[0])
        agent = AgentManifest.from_dict(raw)
        from registry.models import Verification
        agent.verification = Verification(
            status="verified", verified_at="x", checks={"static": True},
            version="0.0.1")
        agent.verification.signature = sign(agent)
        self.assertFalse(agent.is_usable())
        self.assertIn("검증했는데 지금은", agent.unusable_reason())

    def test_a_failed_security_pack_blocks_only_that_pack(self):
        """**한 번의 VERIFIED 로 다섯 팩을 덮었다고 말하지 않는다.**"""
        from registry.integrity import sign
        from registry.models import Verification
        raw = next(r for r in seeds() if r["agent_id"] == "security-reviewer")
        agent = AgentManifest.from_dict(copy.deepcopy(raw))
        agent.verification = Verification(
            status="verified", verified_at="x", checks={"static": True},
            version=agent.version,
            packs={"security.auth": "rejected",
                   "security.secret": "verified"})
        agent.verification.signature = sign(agent)
        self.assertTrue(agent.is_usable("security.secret"))
        self.assertFalse(agent.is_usable("security.auth"))
        self.assertIn("security.auth 팩이 rejected",
                      agent.unusable_reason("security.auth"))


if __name__ == "__main__":
    unittest.main()


class ContractMutantTest(unittest.TestCase):
    """계약을 어긋나게 만든다. **오지 않을 물건을 기다리게 하면 안 된다.**"""

    def test_an_unknown_output_contract_is_rejected(self):
        mutant = copy.deepcopy(seeds()[0])
        mutant["output_contract"] = "MagicReport"
        ok, why = check(mutant)
        self.assertFalse(ok)
        self.assertIn("모르는 output_contract", why)

    def test_an_unknown_input_contract_is_rejected(self):
        mutant = copy.deepcopy(seeds()[0])
        mutant["input_contract"] = ["VibesDocument"]
        ok, why = check(mutant)
        self.assertFalse(ok)
        self.assertIn("모르는 input_contract", why)

    def test_promising_an_artifact_the_capability_does_not_make_is_rejected(self):
        mutant = copy.deepcopy(
            next(r for r in seeds() if r["agent_id"] == "ux-designer"))
        mutant["output_contract"] = "Implementation"
        ok, why = check(mutant)
        self.assertFalse(ok)
        self.assertIn("오지 않을 것을 기다린다", why)

    def test_a_partial_capability_without_a_declared_gap_is_rejected(self):
        """**못 하는 것을 적지 않으면 조용히 통과한다.**"""
        mutant = copy.deepcopy(
            next(r for r in seeds()
                 if "perf.optimize" in r["capabilities"]))
        mutant["expected_failure"] = []
        ok, why = check(mutant)
        self.assertFalse(ok)
        self.assertIn("expected_failure", why)

    def test_every_shipped_partial_agent_names_its_gap(self):
        from registry.models import PARTIAL_CAPABILITIES
        for raw in seeds():
            partial = set(raw["capabilities"]) & set(PARTIAL_CAPABILITIES)
            if partial:
                with self.subTest(agent=raw["agent_id"]):
                    self.assertTrue(raw.get("expected_failure"),
                                    f"{raw['agent_id']} 가 {partial} 를 맡으면서 "
                                    f"못 하는 것을 적지 않았다")


class NonSelectionRuleTest(unittest.TestCase):
    """**부르지 말라고 적어 둔 것을 선택이 읽는가.**

    manifest 에 적어 두기만 하고 고르는 쪽이 읽지 않으면 그건 규칙이 아니라
    문서다. 여기서 그 연결을 못 박는다.
    """

    def agent_with_a_rule(self):
        for agent in Store(seed_dir()).all():
            if agent.non_selection_rule:
                return agent
        self.fail("non_selection_rule 을 적은 Agent 가 없다")

    def test_the_rule_matches_its_own_words(self):
        from supervisor.team import excluded_by_rule
        agent = self.agent_with_a_rule()
        rule = agent.non_selection_rule[0]
        self.assertTrue(excluded_by_rule(agent, f"이번 일은 {rule} 이다"))

    def test_an_unrelated_context_does_not_exclude(self):
        from supervisor.team import excluded_by_rule
        agent = self.agent_with_a_rule()
        self.assertEqual(excluded_by_rule(agent, "평범한 기능 하나를 붙인다"), "")

    def test_without_context_nothing_is_excluded(self):
        """상황을 모르면 **규칙을 지어내지 않는다.**"""
        from supervisor.team import excluded_by_rule
        self.assertEqual(excluded_by_rule(self.agent_with_a_rule(), ""), "")

    def test_compose_records_why_it_left_someone_out(self):
        """조용히 빼면 **왜 안 왔는지 아무도 모른다.**"""
        from supervisor.team import compose
        agent = self.agent_with_a_rule()
        cap = agent.capabilities[0]
        team = compose([cap], [agent], context=agent.non_selection_rule[0])
        self.assertFalse(team.has(cap))
        self.assertTrue(any(agent.agent_id in n for n in team.notes),
                        team.notes)

    def test_every_shipped_agent_says_when_not_to_call_it(self):
        for agent in Store(seed_dir()).all():
            with self.subTest(agent=agent.agent_id):
                self.assertTrue(agent.non_selection_rule, agent.agent_id)
