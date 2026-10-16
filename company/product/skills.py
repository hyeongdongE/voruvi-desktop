"""Product + GTM Lead 가 갈아 끼우는 전문 기능.

## 왜 Agent 를 늘리지 않나

시장조사·경쟁분석·고객조사·가격·유통을 각각 Agent 로 만들면, 서로 말을 주고
받게 하는 배관이 기능보다 커진다. 상시로 서 있는 것은 **Lead 하나**이고,
전문 기능은 Skill 로 붙였다 떼었다 한다.

Skill 은 상태를 갖지 않는다. 무엇을 알아볼지(`topic`)와 무엇을 묻는지
(`question`)를 들고, 밖에서 관측된 것을 Claim 기록으로 옮길 뿐이다.

## 외부 정보의 경계

실제 시장 정보는 이 코드가 만들어 낼 수 없다. `SourceProvider` 가 그
경계이고, 테스트는 `FixtureSourceProvider` 로 결정적인 값을 넣는다.
나중에 진짜 조사 도구가 붙어도 `lookup()` 하나만 맞추면 된다.

## 관측이 없을 때 무엇을 하나

**지어내지 않는다.** 관측이 없으면 출처가 `assumption` 인 Claim 을 남긴다.
그 Claim 은 `company/evidence.py` 기준으로 뒷받침되지 않으므로 게이트를
열지 못한다. 모르는 것을 모른다고 적는 편이, 아는 척한 기록보다 낫다.
"""

from __future__ import annotations

import json
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from ..contracts import REFUTES, SUPPORTS, claim
from ..research import necessity

#: 관측이 없을 때 쓰는 출처. evidence.MODEL_ORIGINS 에 들어 있어서
#: 근거로 인정되지 않는다 - 그것이 의도다.
NO_OBSERVATION = "assumption"

#: Claim 이 어느 가설을 향하는지 적는 칸 이름. 계약(`company/contracts/claim.py`)이
#: 아직 선언하지 않은 선택 칸이라 이름을 한 곳에서만 쓴다 — 두 곳에 적으면
#: 언젠가 오타로 갈라지고, 그때 집계는 조용히 예전처럼 돈다.
HYPOTHESIS_REF = "hypothesis_ref"


def normalize_hypothesis(text) -> str:
    """가설 문자열을 비교할 수 있는 모양으로 만든다.

    **`NFC` 정규화 + 앞뒤 공백 제거.** 이것이 없으면 사람 눈에 완전히 같은 두
    문자열이 다른 것으로 판정된다 — 한글은 조합형(NFD)과 완성형(NFC)이 바이트로
    다르고, 파일을 만든 도구에 따라 어느 쪽이든 나온다 (task #151 리뷰 실측:
    `NFD(founder_goal)` 를 ref 로 주면 판정이 뒤집혔다).

    어긋난 ref 는 **언제나 근거를 버리는 쪽**이고, 반박 관측이 버려지면 판정은
    좋아진다. 조용히 좋아지는 실패는 가장 나쁜 종류다.
    """
    return unicodedata.normalize("NFC", str(text or "")).strip()


def hypothesis_of(record: dict) -> str:
    """이 Claim 이 향하는 가설. 밝히지 않았으면 빈 문자열."""
    if not isinstance(record, dict):
        return ""
    return normalize_hypothesis(record.get(HYPOTHESIS_REF))

# 태도(SUPPORTS / REFUTES)는 Claim 계약이 정의한 것을 그대로 쓴다.
# 두 곳에서 따로 정의하면 언젠가 갈라진다.


@dataclass(frozen=True)
class SourceRecord:
    """밖에서 관측된 것 하나.

    `origin` 이 곧 근거의 출처다. 여기에 모델 자신을 적으면 게이트가 걸러낸다.
    """

    origin: str
    observation: str
    stance: str = SUPPORTS
    #: 이 관측이 **어느 가설을 향하는가**. 비어 있으면 지금 판정 중인 가설을
    #: 향하는 것으로 본다 (예전 기록 호환).
    #:
    #: G0 실측 F-02: `_weigh()` 가 모든 topic 의 Claim 을 한 통에 넣고 세어,
    #: "타이머에 돈을 안 낸다" 는 관측 3건이 "집중 세션 웹앱을 만든다" 는 가설을
    #: 반박한 것으로 계산됐다. 판정이 validated -> invalidated 로 뒤집혔다.
    #: 성실하게 조사할수록(반박 관측을 정직하게 남길수록) 판정이 나빠지는
    #: 역인센티브다. 어느 관측이 어느 가설을 향하는지는 **관측 파일만** 정한다.
    hypothesis_ref: str = ""

    def refutes(self) -> bool:
        return self.stance == REFUTES


class SourceFileError(ValueError):
    """관측 파일을 쓸 수 없다. 어느 자리가 왜 잘못됐는지 메시지에 담는다."""


class SourceProvider(Protocol):
    """외부 정보를 가져오는 곳. 이 인터페이스가 바깥과의 경계다."""

    def lookup(self, topic: str) -> list[SourceRecord]:
        """주제 하나에 대해 관측된 것들."""


class FixtureSourceProvider:
    """정해진 값만 돌려주는 Provider. 테스트와 예제용.

    같은 주제에는 언제나 같은 것을 같은 순서로 돌려준다. 조사 결과가 실행할
    때마다 달라지면 게이트 판정도 달라지고, 그러면 판정을 신뢰할 수 없다.
    """

    def __init__(self, records: dict[str, list[SourceRecord]] | None = None) -> None:
        self.records = {topic: list(items) for topic, items in (records or {}).items()}
        self.asked: list[str] = []

    def lookup(self, topic: str) -> list[SourceRecord]:
        self.asked.append(topic)
        return list(self.records.get(topic, ()))


class FileSourceProvider:
    """추적되는 JSON 파일에서 관측을 읽는 Provider.

    Run A 는 관측을 `_workspace/` 안의 파이썬 모듈에 넣고 돌렸다. 그 자리는
    git 이 무시하므로 **무엇을 넣어서 그 판정이 나왔는지 남지 않았다.**
    이 Provider 는 추적되는 파일 하나만 읽는다 - 같은 파일이면 같은 관측이
    나오므로 판정을 다시 확인할 수 있다.

        {"records": {"problem": [{"origin": "...(출처와 URL)",
                                  "observation": "...",
                                  "stance": "supports"}]}}

    `origin` 이 곧 근거의 출처다. 모델 자신을 적으면 게이트가 걸러낸다
    (`company/evidence.py`) - 그래서 여기서는 막지 않고 그대로 싣는다.
    """

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.records = _load_records(self.path)
        self.asked: list[str] = []

    def lookup(self, topic: str) -> list[SourceRecord]:
        self.asked.append(topic)
        return list(self.records.get(topic, ()))

    def topics(self) -> list[str]:
        return sorted(self.records)


def _load_records(path: Path) -> dict[str, list[SourceRecord]]:
    if not path.is_file():
        raise SourceFileError(f"{path}: 관측 파일이 없다")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SourceFileError(f"{path}: 읽을 수 없다 ({exc})") from exc

    records = raw.get("records") if isinstance(raw, dict) else None
    if not isinstance(records, dict):
        raise SourceFileError(
            f"{path}: 최상위에 records object 가 있어야 한다 "
            f"(지금 {type(records).__name__})")

    found: dict[str, list[SourceRecord]] = {}
    for topic, items in records.items():
        if not isinstance(items, list):
            raise SourceFileError(
                f"{path}: records[{topic!r}] 은 배열이어야 한다 "
                f"(지금 {type(items).__name__})")
        parsed: list[SourceRecord] = []
        for index, entry in enumerate(items):
            parsed.append(_record(path, topic, index, entry))
        found[str(topic)] = parsed
    return found


def _record(path: Path, topic: str, index: int, entry) -> SourceRecord:
    where = f"{path}: records[{topic!r}][{index}]"
    if not isinstance(entry, dict):
        raise SourceFileError(f"{where} 이 object 가 아니다 "
                              f"(지금 {type(entry).__name__})")
    origin = str(entry.get("origin") or "").strip()
    observation = str(entry.get("observation") or "").strip()
    stance = str(entry.get("stance") or SUPPORTS).strip()
    if not origin:
        raise SourceFileError(
            f"{where}.origin 이 비어 있다. 출처 없는 관측은 근거가 아니다")
    if not observation:
        raise SourceFileError(f"{where}.observation 이 비어 있다")
    if stance not in (SUPPORTS, REFUTES):
        raise SourceFileError(
            f"{where}.stance={stance!r} 는 알 수 없다. "
            f"가능: {SUPPORTS!r} / {REFUTES!r}")
    # 선택 칸이다. 없으면 지금 판정 중인 가설을 향하는 것으로 본다.
    # 다만 **모양이 틀린 것은 거부한다** — `stance` 와 같은 규칙이다.
    # 조용히 `str()` 로 삼키면 `["가설"]` 이 `"['가설']"` 이 되어 어느 가설과도
    # 맞지 않고, 그 관측은 근거에서 소리 없이 사라진다.
    raw_ref = entry.get("hypothesis_ref")
    if raw_ref is not None and not isinstance(raw_ref, str):
        raise SourceFileError(
            f"{where}.hypothesis_ref 는 문자열이어야 한다 "
            f"(지금 {type(raw_ref).__name__}). 어긋난 값은 어느 가설과도 맞지 "
            f"않아 그 관측이 판정에서 조용히 빠진다")
    return SourceRecord(
        origin=origin, observation=observation, stance=stance,
        hypothesis_ref=normalize_hypothesis(raw_ref),
    )


@dataclass(frozen=True)
class ResearchSkill:
    """관측을 Claim 기록으로 옮기는 기능 하나.

    다섯 가지 조사를 다섯 개의 클래스로 만들지 않은 이유는 하는 일이 같기
    때문이다. 다른 것은 무엇을 묻는가뿐이다.
    """

    name: str
    topic: str
    question: str
    confidence: float = 0.5

    def run(self, provider: SourceProvider) -> list[dict]:
        records = provider.lookup(self.topic)
        if not records:
            return [claim(
                f"{self.question}: 아직 관측된 것이 없다",
                evidence=[],
                source=NO_OBSERVATION,
                confidence=0.1,
                assumption=f"{self.topic} 에 대한 조사가 아직 없다",
            )]
        return [self._claim_from(record) for record in records]

    def _claim_from(self, record: "SourceRecord") -> dict:
        made = claim(
            f"{self.question}: {record.observation}",
            evidence=[record.observation],
            source=record.origin,
            # 스스로 매긴 숫자는 기록만 된다. 게이트는 이것을 보지 않는다.
            confidence=self.confidence,
            stance=record.stance,
        )
        # 계약이 선언하지 않은 칸이라 **있을 때만** 싣는다. 빈 문자열을 넣으면
        # "가설을 밝히지 않았다" 와 "빈 가설을 향한다" 가 같아 보인다.
        if record.hypothesis_ref:
            made[HYPOTHESIS_REF] = record.hypothesis_ref
        return made


# ------------------------------------------------- 기본 Skill 묶음
#
# Product + GTM 의 책임을 주제별로 나눈 것이다. Lead 는 이 목록을 그대로
# 쓰거나, 필요한 것만 골라 갈아 끼운다.

PROBLEM = ResearchSkill(
    "problem-discovery", "problem", "어떤 문제가 관측되는가", 0.6)
TARGET_USER = ResearchSkill(
    "target-user", "target_user", "누구의 문제인가", 0.6)
MARKET = ResearchSkill(
    "market-research", "market", "시장이 어떤 모양인가", 0.5)
COMPETITOR = ResearchSkill(
    "competitor-research", "competitor", "누가 이미 무엇을 하고 있는가", 0.5)
ALTERNATIVES = ResearchSkill(
    "current-alternatives", "alternatives", "지금은 무엇으로 버티고 있는가", 0.5)

#: **문제 대신 무엇을 얻는가.**
#:
#: `problem` 은 지금 겪는 것이고 이것은 그 대신 얻는 것이다 — 다른 질문에
#: 대한 답이다. G2 이후 실측(#365): 두 칸을 같은 문장으로 채우자 고통 진술이
#: 제품의 인상이자 출시 문구가 됐다.
#:
#: Founder 가 `value_proposition` 을 말했으면 그것이 명세에 그대로 실린다
#: (`ProductGTMLead.specify`). 말하지 않았을 때 시스템이 그 자리를 지어내지
#: 않는다 — 대신 **여기서 가설로 세운다.** 가설은 명세가 아니라 관측 위에
#: 서고, 관측이 없으면 다른 Skill 과 똑같이 "아직 관측된 것이 없다" 를
#: confidence 0.1 로 돌려준다. 지어내지 않는다는 것이 그 뜻이다.
#:
#: 값은 **관측에서 온다** — 다른 Skill 과 같은 규칙이다. `value` topic 의
#: 관측이 있으면 그것을 근거로 Claim 을 세우고, 없으면 없다고 말한다.
#: 관측을 합성해 가치 문장을 지어내지 않는다 (사람 결정, 2026-09-02):
#: 그것은 `company/product/synthesis.py` 가 그은 경계 — Insight 는 묶을 뿐
#: 해석하지 않는다 — 를 넘는 일이고 Run A 와 맞닿는다.
#:
#: **이제 검증 기록에 닿는다** (goal #36). 관측에 뿌리내린 가설은
#: `ValidationReport.evidence` 에 함께 실린다 — 출처가 모델이거나 근거가 비어
#: 있으면 승격하지 않는다. 이 문단의 앞선 두 판은 각각 거짓이었다: 처음에는
#: 배선을 확인하지도 않고 "VALIDATION 을 거친다" 고 적었고, 그것을 고친 판은
#: "읽는 쪽이 없다" 고 적었는데 지금은 있다.
#:
#: **저울에는 들어가지 않는다.** 승격분은 `lead.PROMOTED` 표식을 달고,
#: `lead._judged()` 가 `decide()`·`record_decision()`·`specify()` 세 자리
#: 모두에서 그것을 뺀다. `_weigh` 는 지금 판정 중인 가설에 대해 세는 자리이고
#: discovery 가설은 다른 물음의 답이다 — 넣으면 F-02 가 재발한다
#: (실측: 불변 시험 넷이 깨진다).
VALUE = ResearchSkill(
    "value-proposition", "value", "문제 대신 무엇을 얻는가", 0.5)

CUSTOMER = ResearchSkill(
    "customer-evidence", "customer", "고객이 실제로 무엇을 말하고 했는가", 0.7)
PRICING = ResearchSkill(
    "pricing", "pricing", "얼마를 낼 의사가 있는가", 0.4)
DISTRIBUTION = ResearchSkill(
    "distribution", "distribution", "어디를 통해 닿는가", 0.4)

#: DISCOVERY 에서 도는 것들 - 문제와 시장을 훑는다.
DISCOVERY_SKILLS = (PROBLEM, TARGET_USER, VALUE, MARKET, COMPETITOR,
                    ALTERNATIVES)

#: VALIDATION 에서 도는 것들 - 가설을 확인한다.
VALIDATION_SKILLS = (CUSTOMER, PRICING, DISTRIBUTION)

ALL_SKILLS = DISCOVERY_SKILLS + VALIDATION_SKILLS


def decision_for(plan, topic: str) -> str:
    """이 topic 을 어떻게 하기로 했는가. 계획이 없으면 **예전 그대로** 조사한다.

    계획을 주지 않는 것이 조사를 건너뛰는 방법이 되면 안 된다.
    """
    if plan is None:
        return necessity.DEFAULT
    return plan.decision_for(topic)


def skipped_skills(skills, plan) -> tuple:
    """돌리지 않기로 한 Skill 과 그 이유.

    무엇을 건너뛸지는 **계획 파일만** 정한다. 이 모듈에 topic 이름이 박히면
    그것은 모든 제품에 적용되는 진리가 된다.
    """
    if plan is None:
        return ()
    return tuple(
        (skill, plan.by_topic()[skill.topic])
        for skill in skills
        if skill.topic in plan.by_topic()
        and necessity.skipped(plan.by_topic()[skill.topic].decision)
    )


def run_all(skills, provider: SourceProvider, plan=None) -> list[dict]:
    """Skill 들을 순서대로 돌려 Claim 을 모은다. 순서는 목록 순서 그대로다.

    ## SKIP 은 Skill 을 **아예 돌리지 않는다**

    G0 파일럿에서 `pricing` / `distribution` 을 조사하지 않기로 판정했는데
    게이트가 "근거가 비어 있다" 로 막았다 (F-01). 막은 것은 게이트의 규칙이
    아니라 **`ResearchSkill` 이 남긴 `source="assumption"` Claim** 이었다.
    관측이 없으면 Skill 이 그 Claim 을 남기고, 그 Claim 은 설계대로 근거가
    아니므로 충분성 검사에 걸린다.

    그러므로 게이트에 규칙을 더할 필요가 없다. **Skill 을 안 돌리면 그 Claim
    자체가 생기지 않는다.** 그것이 "이 물음은 우리 것이 아니다" 의 정확한 표현이다.

    `ASSUME` 은 **예전 동작 그대로** 돈다 — 관측이 없으면 assumption Claim 을
    남기고 게이트를 열지 못한다. G0 이 증명한 것은 `SKIP` 하나이고,
    `ASSUME` 으로 게이트를 느슨하게 만들 근거는 없다.
    """
    found: list[dict] = []
    for skill in skills:
        if necessity.skipped(decision_for(plan, skill.topic)):
            continue
        found.extend(skill.run(provider))
    return found

