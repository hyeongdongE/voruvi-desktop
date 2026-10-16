"""ResearchPlan — 무엇을 알아보기로 했는가.

## 왜 Artifact 인가

G0 실측 F-01: `pricing` / `distribution` 을 조사하지 않기로 판정했는데 게이트가
`'근거가 비어 있다'` 로 막았다. **게이트는 "조사 안 함(게으름)" 과 "조사 불필요
(판단)" 를 구분하지 못했다.** 조사 깊이를 스스로 판단하라는 요구와 정면으로
충돌했다.

빠진 것은 게이트의 규칙이 아니라 **판단이 남을 자리**였다. 그 자리가 이것이다.

## 판정은 파일이 적는 것이 아니다

`decision` 칸이 없다. 판정은 `impact` 와 `internal_evidence` 에서
**계산된다** (`company/research/necessity.py`). 파일이 판정을 적을 수 있으면
조사를 건너뛰고 싶은 쪽이 그냥 `SKIP` 이라고 쓰면 되고, 그때 판정 규칙은 장식이다.

    intent          무엇을 만들려는가
    uncertainties   알아볼지 말지를 정해야 하는 물음들
"""

from __future__ import annotations

from .base import Field, RecordSpec, Spec, register

#: 이 불확실성이 틀리면 무엇이 무너지는가. 값은 제품이 고른다.
IMPACTS = ("kill", "scope", "cosmetic")

#: 지금 가진 것으로 답할 수 있는가.
EVIDENCE_LEVELS = ("none", "partial", "sufficient", "unobservable")

UNCERTAINTY = RecordSpec(
    name="Uncertainty",
    fields=(
        Field("topic", str),
        Field("impact", str, choices=IMPACTS),
        Field("internal_evidence", str, choices=EVIDENCE_LEVELS),
        Field("rationale", str),
    ),
)

ARTIFACT_TYPE = "ResearchPlan"

SPEC = register(Spec(
    artifact_type=ARTIFACT_TYPE,
    schema_version=1,
    body=(
        Field("intent", str),
        Field("uncertainties", list, items=UNCERTAINTY),
    ),
))
