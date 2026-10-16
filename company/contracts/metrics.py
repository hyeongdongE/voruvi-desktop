"""MetricsSnapshot — 어느 구간에서 무엇이 얼마였나.

값의 해석(좋다/나쁘다)은 여기 없다. 그것은 판정이고, 판정은 DecisionRecord 다.

`metrics` 는 자유 dict 다. V1 핵심 지표(`CORE_METRICS`)는 이름을 정해 두되,
제품마다 다른 지표를 함께 담을 수 있어야 하기 때문이다. 값은 전부 숫자여야
한다 — 숫자가 아니면 기준과 비교할 수 없다.

schema_version 2 에서 `source` 가 필수가 됐다. 어디서 나온 숫자인지 없으면
그것은 측정이 아니라 짐작이다. C3 의 근거 규칙과 같은 이유이고, 같은
`company/evidence.MODEL_ORIGINS` 로 걸러진다.
"""

from __future__ import annotations

from .base import Field, Spec, register

ARTIFACT_TYPE = "MetricsSnapshot"

#: V1 핵심 지표. 이름을 정해 두면 제품끼리 비교할 수 있다.
#: 이 목록에 없는 지표도 담을 수 있다 - 제품마다 중요한 것이 다르다.
CORE_METRICS = (
    "visitors", "signup", "activation", "retention", "paid_users", "revenue",
)

SPEC = register(Spec(
    artifact_type=ARTIFACT_TYPE,
    schema_version=2,
    body=(
        Field("window", str),
        Field("metrics", dict, value_type=(int, float)),
        Field("sample_size", int),
        Field("source", str),
    ),
))
