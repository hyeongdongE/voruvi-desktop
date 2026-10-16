"""Insight — 관측을 해석한 문장.

Artifact 가 아니다. `ProductSpec.insights` 안에 들어가는 부품이다.

## 왜 관측과 따로 두나

Run A 에서 관측 문장이 그대로 MVP 범위가 됐다. "리뷰 신뢰가 79%에서 42%로
떨어졌다" 는 **관측**이지 만들 것이 아니다. 그 사이에는 두 번의 단계가 있다.

    Evidence   밖에서 관측된 것              SourceProvider 가 가져온다
    Insight    그것이 무엇을 뜻하는가        부서가 해석한다  <- 이 파일
    Decision   그래서 무엇을 만들 것인가     **사람이 정한다**
    Feature    그 결정을 적은 명세           company/contracts/feature.py

Insight 는 두 번째 칸이다. 관측을 요약하되 **기능을 말하지 않는다.** 기능을
말하기 시작하면 해석과 결정의 경계가 사라지고, 나중에 누가 무엇을 정했는지
알 수 없게 된다 - Run A 에서 실제로 그렇게 됐다.

    insight_id      기능이 이것을 참조한다 (Feature.insight_ref)
    statement       관측이 무엇을 뜻하는가
    evidence_refs   이 해석을 받치는 관측들. 비어 있으면 해석이 아니라 짐작이다
"""

from __future__ import annotations

from .base import Field, RecordSpec

INSIGHT = RecordSpec(
    name="Insight",
    fields=(
        Field("insight_id", str),
        Field("statement", str),
        Field("evidence_refs", list),
    ),
)


def insight(insight_id: str, statement: str, evidence_refs: list[str]) -> dict:
    """해석 하나. 계약을 지키는 모양으로 만들어 준다."""
    return {
        "insight_id": insight_id,
        "statement": statement,
        "evidence_refs": list(evidence_refs),
    }
