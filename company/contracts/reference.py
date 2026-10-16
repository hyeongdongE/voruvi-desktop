"""ReferenceDigest — 레퍼런스에서 뽑아낸 것만 남긴 기록.

Artifact 가 아니다. `DesignSpec.reference_digests` 안에 들어가는 부품이다.

## 왜 원본을 넘기지 않나

레퍼런스 원본(화면 캡처 설명, 페이지 전문)은 길다. 그것을 다음 단계 Context 로
계속 넘기면 두 가지가 나빠진다.

1. **비용.** 쓰이지 않는 원문이 매 단계 따라다닌다.
2. **복제 유혹.** 원문이 눈앞에 있으면 원칙이 아니라 화면을 따라 그리게 된다.

그래서 고른 직후 이 기록으로 **압축하고 원본은 버린다.** 남는 것은 어디서
왔는지(provenance)와 무엇을 배웠는지(principle)뿐이다.

## adopt 와 avoid 를 왜 나누나

"참고했다" 는 말은 두 가지를 뭉갠다 - 원리를 가져온 것과 모양을 베낀 것.
나눠 적으면 나중에 리뷰가 **무엇을 베끼지 않기로 했는지** 확인할 수 있다.
`avoid_copying` 이 비어 있는 digest 는 "다 가져와도 된다" 고 말하는 것과 같다.

## principles 는 충돌 판정용이다

`company/design/references.py` 와 같은 어휘를 쓴다 (density / decoration /
imagery / motion / hierarchy). 두 레퍼런스가 같은 축에 다른 값을 주장하면
디자인이 화면마다 흔들린다. 리뷰가 그것을 잡으려면 값이 구조로 있어야 한다.
"""

from __future__ import annotations

from .base import Field, RecordSpec

#: 레퍼런스가 무엇에 대한 것인가.
PRODUCT_UI = "product_ui"
LANDING = "landing"
MARKETING = "marketing"
MOTION = "motion"
DESIGN_SYSTEM = "design_system"
REFERENCE_TYPES = (PRODUCT_UI, LANDING, MARKETING, MOTION, DESIGN_SYSTEM)

DIGEST = RecordSpec(
    name="ReferenceDigest",
    fields=(
        Field("reference_id", str),
        Field("source", str),
        Field("task_type", str),
        Field("reference_type", str, choices=REFERENCE_TYPES),
        Field("observed_pattern", str),
        Field("why_relevant", str),
        Field("adopt_principles", list),
        Field("avoid_copying", list),
        Field("risks", list),
        Field("related_screen_or_flow", str),
        # 충돌 판정을 구조로 하기 위한 칸. 없으면 충돌을 볼 수 없다.
        Field("principles", dict, required=False),
        # 출처 추적용. Context 에는 원문 대신 이것만 남는다.
        Field("url", str, required=False),
        # 모션 레퍼런스일 때만. 목적 없는 모션은 장식이므로 의도를 함께 적는다.
        Field("motion_intent", str, required=False),
        Field("motion_pattern", str, required=False),
        Field("implementation_hint", str, required=False),
    ),
)


def digest(reference_id: str, source: str, task_type: str,
           reference_type: str, observed_pattern: str, why_relevant: str,
           adopt_principles: list[str], avoid_copying: list[str],
           risks: list[str] | None = None,
           related_screen_or_flow: str = "",
           principles: dict | None = None, url: str = "",
           motion_intent: str = "", motion_pattern: str = "",
           implementation_hint: str = "") -> dict:
    """Digest 하나. 계약을 지키는 모양으로 만들어 준다."""
    entry = {
        "reference_id": reference_id,
        "source": source,
        "task_type": task_type,
        "reference_type": reference_type,
        "observed_pattern": observed_pattern,
        "why_relevant": why_relevant,
        "adopt_principles": list(adopt_principles),
        "avoid_copying": list(avoid_copying),
        "risks": list(risks or []),
        "related_screen_or_flow": related_screen_or_flow,
        "principles": dict(principles or {}),
        "url": url,
    }
    if motion_intent or motion_pattern or implementation_hint:
        entry["motion_intent"] = motion_intent
        entry["motion_pattern"] = motion_pattern
        entry["implementation_hint"] = implementation_hint
    return entry
