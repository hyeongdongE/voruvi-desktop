"""DecisionRecord — 무엇을 왜 결정했나.

`evidence` 가 필수다. 근거 없는 결정은 기록해도 나중에 검토할 수 없다.
하네스에서 reviewer 가 FAIL 에 반드시 finding 을 남기는 것과 같은 이유다.

schema_version 2 에서 `metrics_ref` 와 `next_hypothesis` 가 붙었다. 출시 뒤
판정은 **어느 측정을 보고** 내린 것인지, 그리고 **다음에 무엇을 확인할
것인지**가 함께 있어야 한다. 선택 필드인 것은 측정 전 판정(검증 단계)에는
측정이 없기 때문이고, 측정 뒤 판정에서는 Gate 가 요구한다.
"""

from __future__ import annotations

from .base import Field, Spec, register

ARTIFACT_TYPE = "DecisionRecord"

DECISIONS = ("proceed", "iterate", "pivot", "scale", "kill")

SPEC = register(Spec(
    artifact_type=ARTIFACT_TYPE,
    schema_version=2,
    body=(
        Field("question", str),
        Field("decision", str, choices=DECISIONS),
        Field("rationale", str),
        Field("evidence", list),
        # 측정 뒤의 판정은 아래 둘이 있어야 한다. 측정 전 판정(C3)에는 없다.
        #: **이 판정이 어느 ValidationReport 에서 나왔는가.**
        #:
        #: `ProductSpec.source_artifacts` 와 같은 자리, 같은 이유다 — 판정의
        #: 권한은 그것을 만든 보고서에 귀속된다. 이 칸이 없으면 "지금 보고서의
        #: 판정인가" 를 구조로 물을 수 없고 문장이나 시각으로 짐작하게 된다.
        #:
        #: `schema_version` 은 올리지 않는다 (선택 칸, `product.py` 선례).
        Field("source_artifacts", list, required=False),
        Field("metrics_ref", str, required=False),
        Field("next_hypothesis", str, required=False),
    ),
))
