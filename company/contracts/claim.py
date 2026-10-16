"""Claim 기록 — 주장과 근거를 갈라 놓는 부품.

Artifact 가 아니다. `Field(items=CLAIM)` 으로 리스트 안에 붙여 쓴다.

## 왜 다섯 칸인가

한 줄 문자열로 적으면 "무엇을 주장하는가" 와 "무엇을 보고 그렇게 말하는가" 가
붙어 버린다. 붙어 있으면 나중에 근거만 다시 확인할 수 없고, 근거가 없다는
사실도 드러나지 않는다.

    claim        무엇을 주장하는가
    evidence     그렇게 말하는 근거 (관측된 것)
    source       그 근거가 어디서 왔는가
    confidence   얼마나 확신하는가 (0.0 ~ 1.0)
    assumption   근거가 메우지 못한 자리에 무엇을 가정했는가
    stance       가설을 뒷받침하는가 반박하는가

`stance` 가 있어야 판정이 **저장된 것만 보고** 이뤄진다. 반박하는 관측을
기록에 남기지 않으면, 나중에 왜 그런 판정이 나왔는지 되짚을 수 없다.

`confidence` 는 **기록될 뿐 판정 근거가 되지 않는다.** 스스로 매긴 숫자가
게이트를 열 수 있으면 그것은 게이트가 아니라 자기 서명이다. 판정은
`company/evidence.py` 가 `evidence` 와 `source` 로만 한다.

`assumption` 을 필수로 둔 것도 같은 이유다. 가정을 적을 자리가 없으면
가정은 사라지는 것이 아니라 주장 속에 숨는다. 없으면 빈 문자열을 적는다.
"""

from __future__ import annotations

from .base import Field, RecordSpec

#: 가설에 대한 태도. 없으면 뒷받침하는 것으로 본다 (예전 기록 호환).
SUPPORTS = "supports"
REFUTES = "refutes"
STANCES = (SUPPORTS, REFUTES)

CLAIM = RecordSpec(
    name="Claim",
    fields=(
        Field("claim", str),
        Field("evidence", list),
        Field("source", str),
        Field("confidence", (int, float), bounds=(0.0, 1.0)),
        Field("assumption", str),
        Field("stance", str, choices=STANCES, required=False),
        # 이 관측이 **어느 가설을 향하는가**. 비면 지금 판정 중인 가설을 향한다.
        #
        # G0 실측 F-02: `_weigh()` 가 모든 topic 의 Claim 을 한 통에 넣고 세어,
        # 지불 의사에 대한 반박 관측 3건이 "집중 세션 웹앱을 만든다" 는 가설을
        # 반박한 것으로 계산됐다 (validated -> invalidated). 성실하게 조사할수록
        # 판정이 나빠지는 역인센티브였다.
        #
        # 비교는 `NFC` 정규화 + 공백 제거 뒤에 한다
        # (`company/product/skills.py::normalize_hypothesis`). 어긋난 ref 는
        # **언제나 근거를 버리는 쪽**이라 조용히 판정이 좋아진다.
        Field("hypothesis_ref", str, required=False),
    ),
)


def refutes(record: dict) -> bool:
    return record.get("stance") == REFUTES


def claim(
    text: str,
    evidence: list[str],
    source: str,
    confidence: float,
    assumption: str = "",
    stance: str = SUPPORTS,
) -> dict:
    """Claim 기록 하나. 계약을 지키는 모양으로 만들어 준다."""
    return {
        "claim": text,
        "evidence": list(evidence),
        "source": source,
        "confidence": confidence,
        "assumption": assumption,
        "stance": stance,
    }
