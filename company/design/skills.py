"""Design Lead 가 갈아 끼우는 전문 능력.

Product 쪽과 같은 규칙이다 — 상시로 서 있는 것은 **Lead 하나**이고,
UX Researcher / UI Designer / Interaction Designer 를 각각 세우지 않는다.
필요성이 실제로 확인되기 전까지 Subagent 를 늘리지 않는다.

    Design Lead
       ├─ UX Flow          MVP Feature -> 흐름과 화면
       ├─ UI Composition   화면의 배치와 주/보조 행동
       ├─ Design System    토큰과 컴포넌트 카탈로그
       ├─ Visual Design    Visual Direction (인상)
       ├─ Responsive       화면 크기 규칙
       ├─ Accessibility    접근성 규칙
       ├─ Motion           모션 방향
       └─ Design Review    (review.py — 만든 뒤 따로 본다)

각 Skill 은 상태를 갖지 않는다. 앞 단계의 결과를 받아 다음 조각을 만들 뿐이다.
전부 결정적이다 — 같은 ProductSpec 이면 같은 디자인이 나온다. 실행할 때마다
화면 구조가 달라지면 게이트 판정도 달라지고, 그러면 판정을 신뢰할 수 없다.
"""

from __future__ import annotations

import re

from ..contracts import design as design_contract
from . import references, rules

#: 흐름의 뼈대. 어떤 기능이든 최소 이 세 걸음은 지난다.
#: 진입 -> 실제로 하는 일 -> 결과 확인.
FLOW_STEPS = ("entry", "action", "result")

#: 모든 화면이 기본으로 다루는 상태.
BASE_STATES = ("default",)


def slug(text: str, fallback: str = "x") -> str:
    """식별자로 쓸 수 있는 형태로. 한글도 그대로 두면 읽기 좋다."""
    cleaned = re.sub(r"[^0-9A-Za-z가-힣]+", "-", str(text)).strip("-").lower()
    return cleaned[:32] or fallback


# ------------------------------------------------------- UX Flow Skill

def normalize_feature(item) -> dict:
    """문자열이든 Feature 기록이든 같은 모양으로 만든다.

    예전 ProductSpec 은 `scope` 에 문자열만 담았다. 그 판을 읽을 수 있어야
    지난 기록을 다시 열 수 있으므로 여기서 받아 준다 - 다만 `user_task` 가
    비어 있으므로 Design Gate 의 intent 검사에서 막힌다
    (`company/design/quality.py`). 읽는 것과 통과시키는 것은 다르다.
    """
    if isinstance(item, dict):
        label = str(item.get("name") or item.get("feature_id") or "")
        return {
            "feature_id": str(item.get("feature_id") or label),
            "name": label,
            "user_task": str(item.get("user_task") or ""),
            "acceptance": [str(line) for line in (item.get("acceptance") or ())],
        }
    text = str(item)
    return {"feature_id": text, "name": text, "user_task": "", "acceptance": []}


def ux_flows(features: list) -> tuple[list[dict], list[dict]]:
    """MVP Feature 하나마다 흐름 하나와 그 흐름이 지나는 화면들.

    **기능이 조용히 사라지지 않게** 하는 곳이 여기다. 흐름은 항상 기능에서
    나오고, `feature_ref` 로 어디서 나왔는지 들고 다닌다.

    Run A 뒤에 `user_task` 와 `verifies` 가 붙었다. 흐름이 어떤 사용자 과업을
    위한 것인지, 어떤 완료 조건을 확인하는지를 들고 다니지 않으면, 게이트가
    볼 수 있는 것은 "흐름이 몇 개인가" 뿐이다.
    """
    flows: list[dict] = []
    screens: list[dict] = []

    for index, item in enumerate(features, start=1):
        entry = normalize_feature(item)
        base = f"f{index}-{slug(entry['name'])}"
        steps = [f"{base}-{step}" for step in FLOW_STEPS]
        flows.append({
            "flow_id": f"flow-{base}",
            "name": f"{entry['name']} 흐름",
            "feature_ref": entry["feature_id"],
            # 무엇을 하려는 흐름인가. ProductSpec 이 정한 의도를 그대로 들고 온다.
            "user_task": entry["user_task"],
            "steps": steps,
            # 기능마다 정상 경로가 하나씩 있다. 예외 경로는 상태로 다룬다.
            "happy_path": True,
        })
        screens.extend(_screens_for(entry, base, steps))
    return flows, screens


def _screens_for(entry: dict, base: str, steps: list[str]) -> list[dict]:
    """한 기능의 세 화면. 각 화면이 무엇을 위한 것인지와 어떤 상태를 다루는지.

    상태를 화면마다 나눈 이유: 셋을 한 화면에 몰면 "로딩을 다룬다" 는 말이
    어느 화면에서 참인지 알 수 없다.

    완료 조건(`verifies`)은 결과 화면이 진다. 무엇을 보고 됐다고 할지가
    확인하는 자리에 있어야 하기 때문이다.
    """
    entry_id, action, result = steps
    feature = entry["name"]
    ref = entry["feature_id"]
    task = entry["user_task"]
    return [
        {
            "screen_id": entry_id,
            "purpose": f"{feature} 를 시작한다",
            "related_features": [ref],
            "task_ref": task,
            "verifies": [],
            "layout": "single-column",
            "components": ["nav-primary", "card-summary", "button-primary"],
            "primary_action": f"{feature} 시작",
            "secondary_actions": ["뒤로"],
            # 목록을 불러오는 자리다. 비어 있을 수도 있다.
            "states": [*BASE_STATES, "loading", "empty"],
            "responsive_behavior": "compact 에서 카드 1열, wide 에서 2열",
        },
        {
            "screen_id": action,
            "purpose": f"{feature} 를 수행한다",
            "related_features": [ref],
            "task_ref": task,
            "verifies": [],
            "layout": "form",
            "components": ["nav-primary", "input-text", "button-primary"],
            "primary_action": "제출",
            "secondary_actions": ["취소"],
            # 입력이 틀릴 수 있는 자리다.
            "states": [*BASE_STATES, "loading", "error"],
            "responsive_behavior": "compact 에서 전체 너비, wide 에서 중앙 정렬",
        },
        {
            "screen_id": result,
            "purpose": f"{feature} 결과를 확인한다",
            "related_features": [ref],
            "task_ref": task,
            "verifies": list(entry["acceptance"]),
            "layout": "single-column",
            "components": ["nav-primary", "card-summary", "feedback-inline"],
            "primary_action": "확인",
            "secondary_actions": ["처음으로"],
            "states": [*BASE_STATES, "success", "error"],
            "responsive_behavior": "compact 에서 세로 스택, wide 에서 2열",
        },
    ]


# ------------------------------------------------ UI Composition Skill

def interactions(screens: list[dict]) -> list[dict]:
    """화면의 주 행동을 인터랙션으로 내린다.

    추적의 마지막 고리다: Screen -> Component -> Interaction.
    주 행동이 인터랙션으로 내려오지 않으면 그 화면은 그림일 뿐이다.
    """
    found = []
    for screen in screens:
        components = screen.get("components") or []
        target = next(
            (c for c in components if c.startswith(("button", "input"))),
            components[0] if components else "button-primary",
        )
        found.append({
            "interaction_id": f"ix-{screen['screen_id']}",
            "screen_ref": screen["screen_id"],
            "component_ref": target,
            "trigger": f"{screen['primary_action']} 누름",
            "result": f"{screen['purpose']} 를 진행한다",
            "motion": "160ms ease-out, 위치 이동 없음",
        })
    return found


# ------------------------------------------------- Design System Skill

def design_system(interpretation: references.Interpretation,
                  digests: list[dict] | None = None) -> tuple[dict, list[dict]]:
    """토큰과 컴포넌트 카탈로그.

    화면마다 새 스타일을 만들지 않으려면 **먼저 시스템이 있어야 한다.**
    레퍼런스 해석은 여기서 값으로 바뀐다 — 밀도가 compact 면 간격 단계가
    좁아지고, 장식이 minimal 이면 그림자가 얕아진다.
    """
    principles = dict(interpretation.principles)
    # 레퍼런스에서 뽑은 원칙은 **기존 시스템 위에 얹힌다.** 우선순위는
    # Product Intent > 우리 시스템 > 규칙 > 레퍼런스 순이므로, 이미 정해진
    # 축은 덮지 않고 비어 있는 축만 채운다.
    for entry in digests or []:
        for axis, value in (entry.get("principles") or {}).items():
            principles.setdefault(axis, value)
    density = principles.get("density", "balanced")
    decoration = principles.get("decoration", "restrained")

    spacing = {
        "compact": ["4", "8", "12", "16", "24"],
        "comfortable": ["4", "8", "16", "24", "40"],
        "spacious": ["8", "16", "24", "40", "64"],
    }.get(density, ["4", "8", "16", "24", "32"])

    elevation = (["flat", "raised"] if decoration in ("minimal", "restrained")
                 else ["flat", "raised", "overlay", "floating"])

    tokens = {
        "color": ["surface", "surface-muted", "text", "text-muted",
                  "accent", "danger", "success"],
        "typography": ["display", "title", "body", "caption"],
        "spacing": spacing,
        "radius": ["sharp", "soft", "round"],
        "elevation": elevation,
    }

    components = [
        _component("nav-primary", "navigation", ["surface", "text", spacing[1]]),
        _component("button-primary", "button", ["accent", "body", spacing[1], "soft"],
                   ["primary", "secondary", "ghost"]),
        _component("input-text", "input", ["surface", "body", spacing[1], "soft"],
                   ["default", "invalid"]),
        _component("card-summary", "card",
                   ["surface", "body", spacing[2], "soft", elevation[-1]]),
        _component("modal-confirm", "modal",
                   ["surface", "title", spacing[3], "soft", elevation[-1]]),
        _component("sheet-detail", "bottom_sheet",
                   ["surface", "body", spacing[2], "round", elevation[-1]]),
        _component("feedback-inline", "feedback",
                   ["danger", "caption", spacing[0]], ["error", "success"]),
        _component("state-empty", "empty_state",
                   ["surface-muted", "body", spacing[3]]),
        _component("state-loading", "loading", ["surface-muted", spacing[2]]),
        _component("state-error", "error", ["danger", "body", spacing[2]]),
    ]
    return tokens, components


def _component(component_id: str, kind: str, tokens: list[str],
               variants: list[str] | None = None) -> dict:
    entry = {"component_id": component_id, "kind": kind, "tokens": list(tokens)}
    if variants:
        entry["variants"] = list(variants)
    return entry


def state_catalog() -> dict:
    """상태마다 어떻게 보일지 시스템 차원에서 한 번만 정한다.

    화면마다 로딩을 다르게 그리면 그것은 시스템이 아니다.
    """
    return {
        "default": "기본 표면, 주 행동 1개만 강조",
        "loading": "자리표시자 유지, 레이아웃 이동 없음",
        "empty": "무엇을 하면 되는지 한 줄 + 주 행동 1개",
        "error": "무엇이 잘못됐고 다음에 무엇을 할지, 되돌릴 길 제공",
        "success": "결과를 먼저 보여주고 다음 행동을 제안",
    }


# -------------------------------------------------- Visual Design Skill

def visual_direction(product_spec: dict,
                     interpretation: references.Interpretation) -> dict:
    """제품이 어떤 인상을 주어야 하는가.

    화면 구조가 아니라 **기준**이다. 화면마다 달라지면 안 되므로 한 곳에서
    한 번만 정하고, Design System 이 그것을 값으로 옮긴다.
    """
    principles = interpretation.principles
    density = principles.get("density", "balanced")
    decoration = principles.get("decoration", "restrained")
    imagery = principles.get("imagery", "supporting")
    motion = principles.get("motion", "functional")
    hierarchy = principles.get("hierarchy", "moderate")

    mood = {
        "compact": ["efficient", "focused", "dense"],
        "comfortable": ["calm", "trustworthy", "lightweight"],
        "spacious": ["calm", "considered", "editorial"],
    }.get(density, ["calm", "trustworthy", "lightweight"])

    return {
        "mood": mood,
        "visual_keywords": sorted({density, decoration, imagery, hierarchy}),
        "brand_tone": (product_spec.get("value_proposition")
                       or "조용하고 분명하게"),
        "typography": f"{hierarchy} 위계, 본문은 읽기 우선",
        "color_strategy": "중립 표면 + 강조색 하나. 상태색은 의미로만 쓴다",
        "spacing_density": density,
        "layout_philosophy": "한 화면에 주 행동 하나. 나머지는 물러난다",
        "shape_language": (
            "부드러운 모서리, 과한 곡률 없음" if decoration != "generous"
            else "둥근 모서리로 친근하게"),
        "imagery": {
            "leading": "이미지가 먼저 말하고 글이 보조한다",
            "supporting": "이미지는 이해를 돕는 자리에만",
            "minimal": "이미지 대신 타이포와 여백으로",
        }.get(imagery, "이미지는 이해를 돕는 자리에만"),
        "icon_style": "단색 선 아이콘, 굵기 일관",
        "motion_style": {
            "instant": "즉시 반응, 전환 애니메이션 최소",
            "functional": "짧고 기능적으로. 과한 애니메이션 없음",
            "gentle": "부드럽게 이어지되 길지 않게",
            "expressive": "전환에 성격을 담되 200ms 이내",
        }.get(motion, "짧고 기능적으로. 과한 애니메이션 없음"),
        "do": [
            "같은 뜻에는 같은 컴포넌트를 쓴다",
            "주 행동은 화면당 하나만 강조한다",
            "빈 상태에서도 다음 행동을 제시한다",
        ],
        "dont": [
            "화면마다 새 스타일을 만들지 않는다",
            "장식을 위해 정보 위계를 흐리지 않는다",
            "애니메이션으로 느린 응답을 감추지 않는다",
        ],
    }


# ----------------------------------------- Responsive / Accessibility

def responsive_rules(interpretation: references.Interpretation) -> list[str]:
    density = interpretation.principles.get("density", "balanced")
    return [
        "compact(<600) / medium(600-1023) / wide(>=1024) 세 구간",
        f"간격 단계는 {density} 기준을 유지하고 구간마다 한 단계씩만 조정",
        "compact 에서 주 행동은 화면 하단에 고정",
        "wide 에서 최대 본문 너비를 두어 줄 길이를 제한",
        "터치 대상은 어느 구간에서도 44x44 이상",
    ]


def accessibility_rules() -> list[str]:
    """규칙은 `rules.py` 한 곳에 있다. 여기서 다시 적지 않는다."""
    return rules.accessibility_rules()


def motion_rules(interpretation: references.Interpretation) -> list[str]:
    style = interpretation.principles.get("motion", "functional")
    return [
        f"모션 성격: {style}",
        "전환은 200ms 이내, 진입은 ease-out",
        "레이아웃을 흔드는 모션은 쓰지 않는다",
        "모션은 상태 변화를 설명할 때만 쓴다",
    ]


# ------------------------------------------------------- 색인 만들기

def summary_index(flows: list[dict], screens: list[dict]) -> tuple[list[str], list[str]]:
    """v1 부터 있던 평평한 목록. 사람이 훑어보는 용도다."""
    return ([flow["name"] for flow in flows],
            [f"{s['screen_id']}: {s['purpose']}" for s in screens])


def constraints(interpretation: references.Interpretation) -> list[str]:
    """엔지니어링이 바로 읽는 제약. Visual Direction 의 요약이다."""
    principles = interpretation.principles
    return [
        f"밀도 {principles.get('density')}",
        f"장식 {principles.get('decoration')}",
        f"모션 {principles.get('motion')}",
        "화면당 주 행동 하나",
        f"상태 {', '.join(design_contract.SCREEN_STATES)} 를 시스템에서 정의",
    ]
