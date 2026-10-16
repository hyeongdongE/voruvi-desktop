"""Motion — 목적이 있을 때만 쓴다.

## 장식은 모션이 아니다

움직임은 비싸다. 만드는 비용도, 보는 사람의 주의도. 그래서 **무엇을 개선하는지
말할 수 없으면 쓰지 않는다.** 목적은 넷 중 하나여야 한다.

    Comprehension   무슨 일이 일어났는지 이해시킨다
    Feedback        내 동작이 닿았음을 알린다
    Hierarchy       무엇이 먼저인지 보여준다
    Continuity      앞뒤 화면이 같은 것임을 잇는다

넷 중 아무것도 아니면 `NO_MOTION_REFERENCE` 다. 참고를 찾지 않고, 모션도
넣지 않는다.

## Codrops 와 Anime.js 의 역할이 다르다

    Codrops    "이런 패턴이 있다"        -> 영감 · 참고
    Anime.js   "그 패턴은 이렇게 만든다"  -> 구현 후보

**Anime.js 코드가 Design Contract 의 정본이 되어서는 안 된다.** 디자인이
정하는 것은 의도와 패턴이고, 구현 힌트는 그 아래에 붙는다. 라이브러리를
바꿔도 의도는 그대로여야 한다.

## 동작 축소는 선택이 아니다

모션을 넣는 모든 자리에 `prefers-reduced-motion` 대안이 함께 있어야 한다.
없으면 그 모션은 일부 사용자에게 쓸 수 없는 화면을 만든다.
"""

from __future__ import annotations

#: 모션이 정당화되는 목적. 넷 중 하나여야 한다.
COMPREHENSION = "comprehension"
FEEDBACK = "feedback"
HIERARCHY = "hierarchy"
CONTINUITY = "continuity"

PURPOSES = (COMPREHENSION, FEEDBACK, HIERARCHY, CONTINUITY)

#: 목적이 없을 때. 참고를 찾지 않는다.
NO_MOTION_REFERENCE = "NO_MOTION_REFERENCE"

#: 패턴 -> Anime.js 구현 후보. 모르는 패턴은 후보 없이 둔다 - 지어내지 않는다.
HINTS: dict[str, str] = {
    "staggered_reveal":
        "anime.stagger 로 목록 항목을 60ms 간격 순차 등장",
    "fade_in":
        "anime({opacity:[0,1], duration:160, easing:'easeOutQuad'})",
    "slide_in":
        "anime({translateY:[8,0], opacity:[0,1], duration:180})",
    "progress":
        "anime({width:'100%', duration:...}) 로 진행 상태를 잇는다",
    "shared_element":
        "anime timeline 으로 앞뒤 화면의 같은 요소를 잇는다",
    "attention_pulse":
        "anime({scale:[1,1.03,1], duration:200}) 1회. 반복하지 않는다",
}

#: 어떤 모션에도 함께 가는 규칙. 빠지면 못 쓰는 사람이 생긴다.
GUARDRAILS = (
    "prefers-reduced-motion 이면 전환 없이 즉시 최종 상태를 보여준다",
    "전환은 200ms 이내. 응답이 느린 것을 모션으로 감추지 않는다",
    "레이아웃을 흔드는 모션은 쓰지 않는다",
    "반복 재생하지 않는다. 주의를 계속 가져가면 방해가 된다",
)


class MotionError(ValueError):
    """모션을 정당화할 수 없다."""


def justified(purpose: str) -> bool:
    return purpose in PURPOSES


def decide(purpose: str | None) -> str:
    """목적을 받아 참고를 찾을지 정한다.

    목적이 없거나 넷 중 하나가 아니면 `NO_MOTION_REFERENCE` 다. 억지로
    붙이지 않는다 - 목적을 만들어 내는 순간 그 모션은 장식이 된다.
    """
    return purpose if justified(purpose or "") else NO_MOTION_REFERENCE


def hint_for(pattern: str) -> str:
    """그 패턴의 구현 후보. 모르면 빈 문자열."""
    return HINTS.get(pattern, "")


def spec(purpose: str, pattern: str) -> dict:
    """DesignSpec 에 넣는 모션 결정 하나.

    의도와 패턴이 먼저이고 구현 힌트는 그 아래다. 힌트가 없어도 의도는
    남는다 - 라이브러리를 바꿔도 무엇을 하려던 것인지는 그대로여야 한다.
    """
    if not justified(purpose):
        raise MotionError(
            f"모션 목적이 {list(PURPOSES)} 중 하나여야 한다 (받은 것: {purpose!r}). "
            f"목적이 없으면 {NO_MOTION_REFERENCE} 다"
        )
    return {
        "motion_intent": purpose,
        "motion_pattern": pattern,
        "implementation_hint": hint_for(pattern),
        "guardrails": list(GUARDRAILS),
    }


def problems(entries: list[dict]) -> list[str]:
    """모션 결정들이 규칙 위에 서 있는지. 빈 목록이면 통과다."""
    found: list[str] = []
    for entry in entries or []:
        intent = entry.get("motion_intent", "")
        if not justified(intent):
            found.append(
                f"모션 의도가 없거나 알 수 없다: {intent!r} "
                f"(가능: {list(PURPOSES)})")
        if not entry.get("guardrails"):
            found.append(
                f"{intent or '?'}: 동작 축소 대안이 없다. 모션을 못 쓰는 "
                "사용자에게는 화면이 멈춘 것처럼 보인다")
    return found
