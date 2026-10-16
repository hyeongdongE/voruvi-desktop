"""OpportunityBrief — 무엇이 문제이고 누구의 문제인가.

DISCOVERY 로 들어가기 위한 최소 근거다. 아직 검증된 것은 없다: 여기 담기는
것은 **가설**이지 결론이 아니다.

schema_version 2 부터 `hypotheses` 는 문자열이 아니라 Claim 기록이다.
주장과 근거가 한 줄에 섞여 있으면 근거가 없다는 사실이 드러나지 않는다.
`target_user` 와 `alternatives` 는 나중에 붙은 선택 필드다.
"""

from __future__ import annotations

from .base import Field, Spec, register
from .claim import CLAIM

ARTIFACT_TYPE = "OpportunityBrief"

SPEC = register(Spec(
    artifact_type=ARTIFACT_TYPE,
    schema_version=2,
    body=(
        Field("problem", str),
        Field("segment", str),
        Field("hypotheses", list, items=CLAIM),
        Field("sources", list),
        Field("target_user", str, required=False),
        Field("alternatives", list, required=False),
    ),
))
