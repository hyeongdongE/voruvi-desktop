"""ValidationReport — 가설을 어떻게 확인했고 무엇이 나왔나.

`verdict` 를 자유 문자열로 두지 않는다. 이 값 하나로 제품화 / 피벗 / 중단이
갈리는데, 오타가 그대로 저장되면 판정 근거가 사라진다.

schema_version 2 부터 `evidence` 는 Claim 기록의 목록이다. `verdict` 가
"validated" 라고 적혀 있는 것만으로는 게이트가 열리지 않는다 —
근거가 실제로 붙어 있는지는 `company/evidence.py` 가 따로 본다.
"""

from __future__ import annotations

from .base import Field, Spec, register
from .claim import CLAIM

ARTIFACT_TYPE = "ValidationReport"

VERDICTS = ("validated", "invalidated", "inconclusive")

SPEC = register(Spec(
    artifact_type=ARTIFACT_TYPE,
    schema_version=2,
    body=(
        Field("hypothesis", str),
        Field("method", str),
        Field("evidence", list, items=CLAIM),
        Field("verdict", str, choices=VERDICTS),
        #: **이 보고서가 어느 OpportunityBrief 위에 섰는가.**
        #:
        #: 재진입 권한이 **한 번 쓰면 소진되게** 하는 자리다. 재진입의 효과는
        #: 새 조사(새 brief)이므로, 그 조사가 이미 일어났다면 이 보고서는 지금
        #: 조사 위에 선 것이 아니고 같은 판정으로 또 돌아갈 수 없다.
        #:
        #: 밝히지 않은 예전 보고서는 재진입을 **열지 못한다** — 모르는 것은
        #: 닫는 쪽으로 판정한다.
        #:
        #: `schema_version` 은 올리지 않는다 (선택 칸, `product.py` 선례).
        Field("source_artifacts", list, required=False),
    ),
))
