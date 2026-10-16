"""DesignSpec — 무엇을 어떻게 보이고 어떻게 느껴지게 할 것인가.

## v1 과 v2

v1 은 `flows` / `screens` / `constraints` 세 개의 평평한 목록이었다. 사람이
읽기에는 충분하지만 **기계가 판정할 수 없다.** "화면이 있다" 와 "그 화면이
빈 상태를 다룬다" 를 구분할 수 없기 때문이다.

v2 는 그 셋을 그대로 두고(색인 역할) 구조화된 칸을 **선택 필드로** 얹었다.
예전 기록을 한꺼번에 고치지 않고도 계약을 넓힐 수 있어야 한다.

    flows / screens / constraints   사람이 읽는 색인
    user_flows / screen_specs / ..  게이트가 판정하는 명세

## 왜 이렇게 잘게 쪼개나

Design Gate 는 두 축을 본다 — UX 와 Visual. 둘 다 "예쁘다/좋다" 같은
자기평가가 아니라 **구조로** 판정해야 한다. 판정하려면 판정할 것이 기록에
있어야 하고, 그래서 흐름·화면·컴포넌트·인터랙션이 각각 자기 칸을 갖는다.

## 추적 가능성

    MVP Feature -> Flow -> Screen -> Component -> Interaction

각 기록이 앞 단계를 가리킨다 (`feature_ref`, `steps`, `components`,
`screen_ref`). 이 사슬이 끊기면 Product 기능이 디자인에서 조용히 사라진다.
"""

from __future__ import annotations

from .base import Field, RecordSpec, Spec, register
from .reference import DIGEST

ARTIFACT_TYPE = "DesignSpec"

#: 화면이 다뤄야 할 수 있는 상태들. 전부 다룰 필요는 없지만,
#: 무엇을 다루는지는 적어야 한다.
SCREEN_STATES = ("default", "loading", "empty", "error", "success")

#: Design System 이 반드시 정의해야 하는 토큰 묶음.
#: 빠진 칸은 화면마다 즉흥적으로 정해진다는 뜻이다.
TOKEN_GROUPS = ("color", "typography", "spacing", "radius", "elevation")

#: Visual Direction 이 답해야 하는 것들. 하나라도 비면 그 결정은
#: 화면을 그리는 사람이 그때그때 내리게 된다.
DIRECTION_KEYS = (
    "mood", "visual_keywords", "brand_tone", "typography", "color_strategy",
    "spacing_density", "layout_philosophy", "shape_language", "imagery",
    "icon_style", "motion_style", "do", "dont",
)

FLOW = RecordSpec("Flow", (
    Field("flow_id", str),
    Field("name", str),
    #: 어느 MVP Feature 에서 나온 흐름인가. 이것이 추적의 첫 고리다.
    Field("feature_ref", str),
    #: 거쳐 가는 screen_id 를 순서대로.
    Field("steps", list),
    Field("happy_path", bool),
))

SCREEN = RecordSpec("Screen", (
    Field("screen_id", str),
    Field("purpose", str),
    Field("related_features", list),
    Field("layout", str),
    Field("components", list),
    Field("primary_action", str),
    Field("secondary_actions", list),
    Field("states", list),
    Field("responsive_behavior", str),
))

COMPONENT = RecordSpec("Component", (
    Field("component_id", str),
    Field("kind", str),
    #: 어떤 토큰 묶음을 쓰는가. 토큰을 쓰지 않는 컴포넌트는
    #: 디자인 시스템 밖에 있다는 뜻이다.
    Field("tokens", list),
    Field("variants", list, required=False),
    # 구현 후보 (shadcn 등). 디자인이 정하는 것은 의도이고, 이것은 그 의도를
    # 어떤 primitive 로 만들 수 있는지에 대한 힌트다. 스타일은 여기서 오지 않는다.
    Field("primitive", str, required=False),
))

INTERACTION = RecordSpec("Interaction", (
    Field("interaction_id", str),
    Field("screen_ref", str),
    Field("component_ref", str),
    Field("trigger", str),
    Field("result", str),
    Field("motion", str, required=False),
))

SPEC = register(Spec(
    artifact_type=ARTIFACT_TYPE,
    schema_version=3,
    body=(
        # v1 부터 있던 색인. 사람이 읽는 요약이다.
        Field("flows", list),
        Field("screens", list),
        Field("constraints", list),

        # v2 에서 얹은 명세. 게이트가 보는 것은 이쪽이다.
        Field("user_flows", list, required=False, items=FLOW),
        Field("screen_specs", list, required=False, items=SCREEN),
        Field("components", list, required=False, items=COMPONENT),
        Field("interactions", list, required=False, items=INTERACTION),
        Field("responsive_rules", list, required=False),
        Field("accessibility_rules", list, required=False),
        Field("design_tokens", dict, required=False, keys=TOKEN_GROUPS),
        Field("states", dict, required=False),
        Field("visual_direction", dict, required=False, keys=DIRECTION_KEYS),
        # 어떤 레퍼런스에서 무엇을 배웠나. 원본이 아니라 압축된 기록이다.
        Field("reference_digests", list, required=False, items=DIGEST),
        # Exact approved planning version used by this design.
        Field("product_spec_artifact_id", str, required=False),
    ),
))
