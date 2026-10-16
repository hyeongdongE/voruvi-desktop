"""F-02 — 다른 가설을 향한 관측이 판정을 뒤집지 않는가.

## 무엇이 뒤집혔었나 (G0 파일럿 실측)

`pricing` 에 정직한 관측 3건을 넣었다. 전부 반박이었다 — "타이머치고 우스울 만큼
비싸다", "고작 타이머 하나에 꽤 비싸다", "무료가 이 범주의 기본선이다".

    1차 (pricing 없음)  verdict=validated    evidence=6
    2차 (pricing 3건)   verdict=invalidated  evidence=10

그 관측들은 **지불 의사**에 대한 것이고, 판정 중인 가설은 "집중 세션 웹앱을
만든다" 였다. `_weigh()` 가 모든 topic 의 Claim 을 한 통에 넣고 세었기 때문에
서로 다른 물음의 답이 한 판정을 갈랐다.

**성실하게 조사할수록 판정이 나빠진다.** 반박 관측을 정직하게 남기는 것이
벌받는 규칙이었다.

## 여기서 재는 것

같은 관측에 **가설 귀속만 밝히고** 판정이 되돌아오는지. 그리고 빠지는 것이
집계에서일 뿐, `evidence` 에는 그대로 남는지 — 반박 관측을 지우지 않는다는
규칙은 그대로여야 한다.
"""

from __future__ import annotations

import json
import pathlib
import unicodedata
import tempfile
import unittest

from company import contracts, db, state
from company.contracts.claim import CLAIM
from company.orchestrator import Orchestrator
from company.product import lead as lead_module
from company.product import skills
from company.product.lead import ProductGTMLead
from tests.support import TempRepo

PILOT = pathlib.Path(__file__).resolve().parent.parent / "projects" / "focus-pilot"

#: 다른 물음을 향한 관측이 실린 자리. G0 에서 이 셋이 판정을 뒤집었다.
OFF_TOPIC = "pricing"
OTHER_HYPOTHESIS = "집중 세션 앱에 돈을 낼 의사가 있다"


def pilot_sources() -> dict:
    return json.loads((PILOT / "sources.json").read_text(encoding="utf-8"))


def founder_goal() -> str:
    return json.loads(
        (PILOT / "inputs.json").read_text(encoding="utf-8"))["founder_goal"]


class HypothesisTestBase(unittest.TestCase):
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

    def validate_with(self, sources: dict):
        provider = skills.FileSourceProvider(self.write_json(sources))
        lead = ProductGTMLead(self.company, provider)
        lead.discover(self.project_id, founder_goal())
        self.company.transition(self.project_id, state.VALIDATION)
        return lead, lead.validate(self.project_id)

    def verdict_note(self) -> str:
        rows = [row["note"] for row
                in db.rows(self.conn, "department_runs", self.project_id)
                if "verdict=" in (row["note"] or "")]
        self.assertTrue(rows, "판정 기록이 없다")
        return rows[-1]

    def note_fields(self, note: str) -> dict:
        return dict(token.split("=", 1) for token in note.split() if "=" in token)


class TheF02FlipTest(HypothesisTestBase):
    """G0 실측을 그대로 재현하고, 귀속만 밝혀 되돌린다."""

    def tagged_sources(self) -> dict:
        raw = pilot_sources()
        for record in raw["records"][OFF_TOPIC]:
            record["hypothesis_ref"] = OTHER_HYPOTHESIS
        return raw

    def test_todays_input_still_reproduces_the_flipped_verdict(self) -> None:
        """전제 확인 — 이것이 성립하지 않으면 아래 시험은 아무 말도 하지 않는다."""
        _lead, report = self.validate_with(pilot_sources())
        self.assertEqual(report["verdict"], "invalidated")
        #: 24 = 검증 10 + 관측에 뿌리내린 discovery 14 (실측). 앞선 판의 10 은
        #: 검증만 세던 때의 수다 — **역사 고정이지 불변이 아니다.**
        #: 이 변경이 바꾸려는 것이 정확히 "몇 건이 흐르는가" 이므로,
        #: 그 수를 못박은 단언은 함께 움직인다. 같은 시험의 verdict 단언과
        #: tagged 단언은 **그대로 통과한다** — 그쪽이 불변이다.
        self.assertEqual(len(report["evidence"]), 24)
        self.assertEqual(self.note_fields(self.verdict_note())["off_hypothesis"],
                         "0")

    def test_naming_the_other_hypothesis_restores_the_verdict(self) -> None:
        """F-02 가 닫히는 자리다."""
        _lead, report = self.validate_with(self.tagged_sources())
        self.assertEqual(report["verdict"], "validated")

    def test_the_off_hypothesis_claims_are_still_in_the_evidence(self) -> None:
        """반박하는 관측을 지우지 않는다는 규칙은 그대로다."""
        _lead, report = self.validate_with(self.tagged_sources())
        #: 24 = 검증 10 + 관측에 뿌리내린 discovery 14 (실측). 앞선 판의 10 은
        #: 검증만 세던 때의 수다 — **역사 고정이지 불변이 아니다.**
        #: 이 변경이 바꾸려는 것이 정확히 "몇 건이 흐르는가" 이므로,
        #: 그 수를 못박은 단언은 함께 움직인다. 같은 시험의 verdict 단언과
        #: tagged 단언은 **그대로 통과한다** — 그쪽이 불변이다.
        self.assertEqual(len(report["evidence"]), 24,
                         "집계에서 빼는 것과 기록에서 지우는 것은 다르다")
        tagged = [c for c in report["evidence"]
                  if skills.hypothesis_of(c) == OTHER_HYPOTHESIS]
        self.assertEqual(len(tagged), 3)

    def test_how_many_were_set_aside_is_recorded(self) -> None:
        """몇 건이 왜 빠졌는지 남지 않으면 판정을 되짚을 수 없다."""
        self.validate_with(self.tagged_sources())
        fields = self.note_fields(self.verdict_note())
        self.assertEqual(fields["off_hypothesis"], "3")
        self.assertEqual(fields["verdict"], "validated")
        self.assertEqual(fields["refuting"], "2",
                         "빠진 3건이 반박 쪽에서 실제로 빠져야 한다")


class ClaimsWithoutARefAreUnchangedTest(HypothesisTestBase):
    """밝히지 않은 Claim 은 **지금 가설을 향하는 것**으로 본다.

    예전 기록이 전부 그렇다. 밝히지 않았다는 이유로 근거를 버리면 판정이
    조용히 달라진다.
    """

    def test_the_untagged_pilot_input_behaves_exactly_as_before(self) -> None:
        _lead, report = self.validate_with(pilot_sources())
        self.assertEqual(report["verdict"], "invalidated")
        #: 24 = 검증 10 + 관측에 뿌리내린 discovery 14 (실측). 앞선 판의 10 은
        #: 검증만 세던 때의 수다 — **역사 고정이지 불변이 아니다.**
        #: 이 변경이 바꾸려는 것이 정확히 "몇 건이 흐르는가" 이므로,
        #: 그 수를 못박은 단언은 함께 움직인다. 같은 시험의 verdict 단언과
        #: tagged 단언은 **그대로 통과한다** — 그쪽이 불변이다.
        self.assertEqual(len(report["evidence"]), 24)

    def test_a_claim_without_a_ref_has_no_such_key_at_all(self) -> None:
        """빈 문자열을 넣으면 "밝히지 않았다" 와 "빈 가설" 이 같아 보인다."""
        provider = skills.FixtureSourceProvider({
            "problem": [skills.SourceRecord("어디서 왔나", "무엇이 관측됐나")]})
        made = skills.PROBLEM.run(provider)
        self.assertEqual(len(made), 1)
        self.assertNotIn(skills.HYPOTHESIS_REF, made[0])
        self.assertEqual(skills.hypothesis_of(made[0]), "")

    def test_a_ref_that_matches_the_hypothesis_is_counted(self) -> None:
        raw = pilot_sources()
        for record in raw["records"][OFF_TOPIC]:
            record["hypothesis_ref"] = founder_goal()
        _lead, report = self.validate_with(raw)
        self.assertEqual(report["verdict"], "invalidated",
                         "같은 가설을 향한다고 밝혔는데 집계에서 빠졌다")
        self.assertEqual(self.note_fields(self.verdict_note())["off_hypothesis"],
                         "0")


class WeighTest(unittest.TestCase):
    """집계 함수 자체. 가설을 주지 않으면 예전 그대로다."""

    def make(self, stance: str, ref: str | None = None) -> dict:
        record = contracts.claim(
            "무엇을 주장한다", evidence=["관측된 것"], source="어디서 왔나",
            confidence=0.5, stance=stance)
        if ref is not None:
            record[skills.HYPOTHESIS_REF] = ref
        return record

    def test_a_ref_with_surrounding_whitespace_still_matches(self) -> None:
        """`hypothesis_of()` 의 정규화를 직접 못박는다 (task #151 리뷰 이월).

        비교에 닿는 ref 는 대개 `_record_from()` 에서 이미 정리되지만, 그 한
        경로에만 기대면 다른 경로로 들어온 값이 조용히 어긋난다.
        """
        record = self.make("supports", "  우리 가설  ")
        self.assertEqual(skills.hypothesis_of(record), "우리 가설")
        supporting, _ = lead_module._weigh([record], "우리 가설")
        self.assertEqual(len(supporting), 1, "공백 때문에 근거가 버려졌다")

    def test_without_a_hypothesis_everything_is_counted(self) -> None:
        claims = [self.make("supports"), self.make("refutes", "다른 가설")]
        supporting, refuting = lead_module._weigh(claims)
        self.assertEqual((len(supporting), len(refuting)), (1, 1))

    def test_with_a_hypothesis_the_others_drop_out_of_the_count(self) -> None:
        claims = [self.make("supports"), self.make("refutes", "다른 가설")]
        supporting, refuting = lead_module._weigh(claims, "우리 가설")
        self.assertEqual((len(supporting), len(refuting)), (1, 0))
        self.assertEqual(
            len(lead_module._off_hypothesis(claims, "우리 가설")), 1)

    def test_unsupported_claims_are_never_off_hypothesis(self) -> None:
        """근거 없는 Claim 은 애초에 무게를 싣지 못한다. 두 번 세지 않는다."""
        empty = contracts.claim("무엇", evidence=[], source="assumption",
                                confidence=0.1)
        empty[skills.HYPOTHESIS_REF] = "다른 가설"
        self.assertEqual(lead_module._off_hypothesis([empty], "우리 가설"), [])


class TheContractIsUntouchedTest(unittest.TestCase):
    """계약 파일을 고치지 않았다. 선언되지 않은 칸은 계약이 보지 않는다."""

    def test_a_claim_carrying_the_ref_still_satisfies_the_contract(self) -> None:
        record = contracts.claim("무엇", evidence=["관측"], source="출처",
                                 confidence=0.5)
        record[skills.HYPOTHESIS_REF] = "어느 가설"
        self.assertEqual(CLAIM.problems(record), [])

    def test_a_report_carrying_tagged_claims_still_satisfies_the_contract(self) -> None:
        record = contracts.claim("무엇", evidence=["관측"], source="출처",
                                 confidence=0.5)
        record[skills.HYPOTHESIS_REF] = "어느 가설"
        payload = {
            "artifact_id": "ValidationReport-000000000000",
            "project_id": 1,
            "schema_version": 2,
            "artifact_type": contracts.VALIDATION_REPORT,
            "created_at": "2026-08-28T00:00:00+00:00",
            "hypothesis": "우리 가설", "method": "desk research",
            "evidence": [record], "verdict": "validated",
        }
        self.assertEqual(contracts.problems(payload), [])

    def test_the_field_works_declared_or_not(self) -> None:
        """ACP-0021 적용 여부에 따라 **양쪽 모두** 초록이어야 한다.

        선언 전에는 계약이 보지 않는 선택 칸이고, 선언 뒤에는 계약이 모양까지
        본다. 어느 쪽이든 동작은 같아야 한다 — 그것이 "지금 적용하지 않아도
        동작한다" 는 이 제안의 근거다.
        """
        declared = [field.name for field in CLAIM.fields]
        record = contracts.claim("무엇", evidence=["관측"], source="출처",
                                 confidence=0.5)
        record[skills.HYPOTHESIS_REF] = "어느 가설"
        self.assertEqual(CLAIM.problems(record), [])

        if skills.HYPOTHESIS_REF not in declared:
            return
        # 선언된 뒤에는 모양이 틀린 값을 계약이 잡는다 — 그것이 적용의 값이다.
        wrong = dict(record)
        wrong[skills.HYPOTHESIS_REF] = 123
        self.assertNotEqual(CLAIM.problems(wrong), [],
                            "선언됐는데 모양을 보지 않는다")


class ScopeTest(unittest.TestCase):
    """어느 관측이 어느 가설을 향하는지는 **관측 파일만** 정한다."""

    def test_no_hypothesis_string_is_hardcoded_in_the_department(self) -> None:
        root = pathlib.Path(__file__).resolve().parent.parent
        for rel in ("company/product/skills.py", "company/product/lead.py"):
            source = (root / rel).read_text(encoding="utf-8")
            for marker in ('== "집중', "== '집중", "HYPOTHESIS_MAP",
                           'hypothesis_ref"] ==', "OFF_TOPICS"):
                self.assertNotIn(marker, source,
                                 f"{rel} 이 어느 관측이 어느 가설인지 스스로 정한다")


class DecideAndSpecifyUseTheSameRuleTest(HypothesisTestBase):
    """판정 뒤의 두 갈림길도 **같은 가설**로 센다.

    `decide()` 는 `invalidated` 일 때 뒷받침이 남았는지로 PIVOT 과 KILL 을 가르고,
    `specify()` 는 뒷받침이 하나도 없으면 명세를 거부한다. 두 곳이 다른 규칙으로
    세면 같은 보고서가 서로 모순된 다음 단계를 가리킨다.
    """

    def report_with(self, supporting_ref: str | None):
        """뒷받침 1건 + 반박 2건짜리 invalidated 보고서를 직접 저장한다.

        `supporting_ref` 를 다른 가설로 주면 뒷받침이 집계에서 빠지고,
        그때 `decide()` 는 방향을 틀 자리가 없다고 답해야 한다.
        """
        def make(stance, ref=None):
            record = contracts.claim(
                "무엇을 주장한다", evidence=["관측된 것"], source="어디서 왔나",
                confidence=0.5, stance=stance)
            if ref:
                record[skills.HYPOTHESIS_REF] = ref
            return record

        self.company.save_artifact(
            self.project_id, contracts.OPPORTUNITY_BRIEF,
            problem="우리 가설", segment="누구", hypotheses=[],
            sources=[], target_user="누구", alternatives=[])
        self.company.transition(self.project_id, state.VALIDATION)
        self.company.save_artifact(
            self.project_id, contracts.VALIDATION_REPORT,
            hypothesis="우리 가설", method="desk research",
            evidence=[make("supports", supporting_ref),
                      make("refutes"), make("refutes")],
            verdict="invalidated")
        return ProductGTMLead(
            self.company, skills.FixtureSourceProvider({}))

    def test_a_supporting_claim_for_our_hypothesis_means_pivot(self) -> None:
        lead = self.report_with(None)
        self.assertEqual(lead.decide(self.project_id), "PIVOT")

    def test_a_supporting_claim_for_another_hypothesis_means_kill(self) -> None:
        """다른 물음의 답은 우리 방향을 지탱하지 못한다."""
        lead = self.report_with("다른 가설")
        self.assertEqual(lead.decide(self.project_id), "KILL",
                         "다른 가설을 향한 근거로 방향을 틀었다")

    def test_specify_refuses_when_the_support_belongs_elsewhere(self) -> None:
        lead = self.report_with("다른 가설")
        lead.record_decision(self.project_id, "KILL")
        with self.assertRaises(Exception) as caught:
            lead.specify(self.project_id, features=[{
                "feature_id": "f", "name": "무엇", "user_task": "무엇을 한다",
                "insight_ref": "i", "acceptance": ["된다"]}])
        self.assertIn("근거", str(caught.exception))


class TheComparisonRuleIsPinnedTest(HypothesisTestBase):
    """비교 규칙을 못박는다 — 어긋난 ref 는 **언제나 근거를 버리는 쪽**이다.

    task #151 리뷰 실측: `NFD(founder_goal)` 를 ref 로 주면 사람 눈에 완전히 같은
    문자열인데 판정이 뒤집혔다. 조용히 **좋아지는** 실패라 가장 나쁜 종류다.
    """

    def with_ref(self, ref: str) -> dict:
        raw = pilot_sources()
        for record in raw["records"][OFF_TOPIC]:
            record["hypothesis_ref"] = ref
        return raw

    def test_a_composed_and_decomposed_form_are_the_same_hypothesis(self) -> None:
        """한글은 조합형(NFD)과 완성형(NFC)이 바이트로 다르다."""
        decomposed = unicodedata.normalize("NFD", founder_goal())
        self.assertNotEqual(decomposed, founder_goal(), "전제가 성립하지 않는다")
        _lead, report = self.validate_with(self.with_ref(decomposed))
        self.assertEqual(report["verdict"], "invalidated",
                         "눈에 같은 문자열인데 근거가 버려졌다")
        self.assertEqual(self.note_fields(self.verdict_note())["off_hypothesis"],
                         "0")

    def test_surrounding_whitespace_is_the_same_hypothesis(self) -> None:
        _lead, report = self.validate_with(
            self.with_ref(f"  {founder_goal()}\n"))
        self.assertEqual(report["verdict"], "invalidated")

    def test_a_genuinely_different_hypothesis_still_drops_out(self) -> None:
        """정규화가 판별력까지 없애지는 않는다."""
        _lead, report = self.validate_with(self.with_ref(OTHER_HYPOTHESIS))
        self.assertEqual(report["verdict"], "validated")
        self.assertEqual(self.note_fields(self.verdict_note())["off_hypothesis"],
                         "3")

    def test_a_one_character_difference_is_a_different_hypothesis(self) -> None:
        """정규화는 **모양**만 맞춘다. 내용이 다르면 다른 가설이다."""
        _lead, report = self.validate_with(
            self.with_ref(founder_goal()[:-1] + "X"))
        self.assertEqual(report["verdict"], "validated",
                         "한 글자 다른 것을 같은 가설로 봤다")

    def test_a_partial_match_is_not_a_match(self) -> None:
        """부분문자열 비교로 무디어지지 않는다."""
        _lead, report = self.validate_with(self.with_ref(founder_goal()[:10]))
        self.assertEqual(report["verdict"], "validated")

    def test_which_hypothesis_took_the_evidence_away_is_recorded(self) -> None:
        """건수만 남기면 오타와 진짜 다른 물음을 구분할 수 없다."""
        self.validate_with(self.with_ref(OTHER_HYPOTHESIS))
        rows = [row for row in db.rows(self.conn, "department_runs", self.project_id)
                if row["status"] == lead_module.OFF_HYPOTHESIS]
        self.assertEqual(len(rows), 1)
        fields = self.note_fields(rows[0]["note"])
        self.assertEqual(fields["count"], "3")
        self.assertEqual(rows[0]["note"].split("hypothesis_ref=", 1)[1],
                         OTHER_HYPOTHESIS)

    def test_nothing_is_recorded_when_nothing_was_set_aside(self) -> None:
        self.validate_with(pilot_sources())
        rows = [row for row in db.rows(self.conn, "department_runs", self.project_id)
                if row["status"] == lead_module.OFF_HYPOTHESIS]
        self.assertEqual(rows, [])


class AMalformedRefIsRefusedTest(unittest.TestCase):
    """모르는 모양은 거부한다 — `stance` 와 같은 규칙이다.

    조용히 `str()` 로 삼키면 `["가설"]` 이 `"['가설']"` 이 되어 어느 가설과도
    맞지 않고, 그 관측은 근거에서 소리 없이 사라진다.
    """

    def write(self, ref) -> pathlib.Path:
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".json", delete=False, encoding="utf-8")
        with handle:
            json.dump({"records": {"problem": [{
                "origin": "어디서 왔나", "observation": "무엇이 관측됐나",
                "stance": "supports", "hypothesis_ref": ref}]}},
                handle, ensure_ascii=False)
        path = pathlib.Path(handle.name)
        self.addCleanup(path.unlink)
        return path

    def test_a_list_is_refused_with_its_place(self) -> None:
        with self.assertRaises(skills.SourceFileError) as caught:
            skills.FileSourceProvider(self.write(["다른 가설"]))
        message = str(caught.exception)
        self.assertIn("hypothesis_ref", message)
        self.assertIn("문자열이어야 한다", message)

    def test_a_number_is_refused(self) -> None:
        with self.assertRaises(skills.SourceFileError):
            skills.FileSourceProvider(self.write(123))

    def test_a_string_is_accepted_and_normalized(self) -> None:
        provider = skills.FileSourceProvider(
            self.write(f"  {unicodedata.normalize('NFD', '우리 가설')}  "))
        record = provider.lookup("problem")[0]
        self.assertEqual(record.hypothesis_ref, "우리 가설")


if __name__ == "__main__":
    unittest.main()
