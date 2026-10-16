"""구현 매핑 — 디자인한 컴포넌트를 무엇으로 만들 수 있는가.

## shadcn/ui 는 영감이 아니라 구현 후보다

shadcn 기본 스타일을 그대로 제품 디자인으로 쓰지 않는다. 순서는 반대다.

    Design Component -> Component Intent -> Implementation Mapping
                     -> shadcn primitive -> **우리 토큰을 입힌다**

디자인 시스템이 먼저이고 primitive 는 그 의도를 실현하는 바닥이다. 그래서
매핑은 토큰을 바꾸지 않는다 - `apply()` 가 돌려주는 것에는 언제나 그
컴포넌트가 원래 쓰던 토큰이 그대로 들어 있다.

## 왜 Engineering 이 이것을 받아야 하나

엔지니어링이 "이 modal 은 뭘로 만들지, 버튼 계층은 어떻게 하지" 를 처음부터
정해야 한다면 핸드오프가 부족한 것이다. 의도와 후보를 함께 넘긴다.
"""

from __future__ import annotations

#: 디자인이 말하는 종류 -> 구현 후보 primitive.
#: 없는 종류는 후보 없이 넘어간다 - 지어내지 않는다.
PRIMITIVES: dict[str, str] = {
    "button": "shadcn/ui Button",
    "input": "shadcn/ui Input",
    "card": "shadcn/ui Card",
    "navigation": "shadcn/ui NavigationMenu",
    "modal": "shadcn/ui Dialog",
    "bottom_sheet": "shadcn/ui Sheet",
    "tabs": "shadcn/ui Tabs",
    "select": "shadcn/ui Select",
    "feedback": "shadcn/ui Alert",
    "empty_state": "shadcn/ui Card (빈 상태 구성)",
    "loading": "shadcn/ui Skeleton",
    "error": "shadcn/ui Alert (destructive)",
}

#: 알맞은 primitive 가 없을 때. 만들어 내지 않는다.
NO_DIRECT_PRIMITIVE = "NO_DIRECT_PRIMITIVE"

UNMAPPED = ""


def primitive_for(kind: str) -> str:
    """그 종류의 구현 후보. 모르면 빈 문자열 - 없는 것을 지어내지 않는다."""
    return PRIMITIVES.get(kind, UNMAPPED)


def apply(components: list[dict]) -> list[dict]:
    """컴포넌트마다 구현 후보를 붙인다. **토큰은 건드리지 않는다.**

    알맞은 primitive 가 없으면 `NO_DIRECT_PRIMITIVE` 로 남긴다. 비슷해 보이는
    것을 억지로 붙이면 엔지니어링이 그것을 정답으로 읽는다.
    """
    mapped = []
    for component in components:
        entry = dict(component)
        entry["primitive"] = primitive_for(
            entry.get("kind", "")) or NO_DIRECT_PRIMITIVE
        mapped.append(entry)
    return mapped


def handoff_lines(components: list[dict]) -> list[str]:
    """엔지니어링이 그대로 읽는 줄. 의도와 후보와 토큰을 함께 준다."""
    lines = []
    for component in components:
        candidate = component.get("primitive")
        if not candidate or candidate == NO_DIRECT_PRIMITIVE:
            continue
        tokens = ", ".join(component.get("tokens") or [])
        lines.append(
            f"{component['component_id']}({component.get('kind')}) "
            f"-> {candidate} / 토큰: {tokens}")
    return lines


def overrides_design_system(components: list[dict], token_names: set[str]) -> list[str]:
    """구현 후보가 디자인 시스템을 덮어썼는지.

    primitive 를 붙이면서 토큰이 사라지거나 시스템 밖 값이 들어오면 그때부터
    제품의 시각 언어는 shadcn 의 것이 된다.
    """
    found = []
    for component in components:
        tokens = component.get("tokens") or []
        if not tokens:
            found.append(f"{component.get('component_id')}: 토큰이 비었다")
            continue
        outside = [t for t in tokens if t not in token_names]
        if outside:
            found.append(f"{component.get('component_id')}: 시스템 밖 토큰 {outside}")
    return found
