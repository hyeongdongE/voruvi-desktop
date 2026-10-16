"""Design Gate — UX 축과 Visual 축을 따로 본다.

## 왜 두 축인가

기능이 다 놓여 있어도 쓰기 불편하면 UX 가 실패한 것이고, 흐름이 완벽해도
화면마다 스타일이 다르면 Visual 이 실패한 것이다. 둘은 서로를 메우지 못한다.
**하나만 통과하면 DESIGN_READY 가 아니다.**

## 어떻게 판정하나

"예쁘다" 를 물어보지 않는다. 물어볼 상대도 없고, 물어봤자 답은 자기평가다.
대신 **구조**를 본다.

    "Typography 가 아름다운가"      -> 물어볼 수 없다
    "Typography 위계가 2단계 이상인가"  -> 셀 수 있다

    "화면들이 잘 어울리는가"          -> 물어볼 수 없다
    "모든 화면이 같은 컴포넌트 카탈로그와 같은 토큰을 쓰는가" -> 확인할 수 있다

셀 수 있는 것만 게이트에 넣었다. 이것이 좋은 디자인을 보장하지는 않는다.
다만 **나쁜 디자인이 조용히 통과하는 것**은 막는다. 그것이 게이트가 할 수
있는 일의 전부다.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..contracts import design as design_contract

#: 화면 전체에서 최소 한 번은 다뤄야 하는 상태.
#: 로딩·빈 상태·오류를 아무 화면도 다루지 않는 설계는 행복한 경로만 그린 것이다.
#: 성공도 마찬가지다 - 끝났다는 것을 알려 주지 않으면 사용자는 다시 누른다.
REQUIRED_STATES = ("loading", "empty", "error", "success")

#: 위계라고 부르려면 최소 몇 단계가 있어야 하는가.
MIN_TYPE_LEVELS = 3
MIN_COLOR_TOKENS = 3
MIN_SPACING_STEPS = 3

#: 재사용이라고 부르려면 최소 몇 화면에서 쓰여야 하는가.
MIN_REUSE_SCREENS = 2


@dataclass
class Verdict:
    """한 축의 판정. 통과한 검사와 막힌 이유를 함께 들고 다닌다."""

    axis: str
    ok: bool = True
    reasons: list[str] = field(default_factory=list)
    checked: list[str] = field(default_factory=list)

    def require(self, condition: bool, name: str, reason: str) -> None:
        self.checked.append(name)
        if not condition:
            self.ok = False
            self.reasons.append(f"[{self.axis}] {reason}")

    def report(self) -> str:
        head = "PASS" if self.ok else "BLOCKED"
        lines = [f"[{self.axis}:{head}] 검사 {len(self.checked)}건"]
        lines.extend(f"  ! {reason}" for reason in self.reasons)
        return "\n".join(lines)


def features_of(product_spec: dict) -> list[str]:
    """추적해야 할 MVP Feature 의 **식별자** 목록.

    Feature 선언이 있으면 `feature_id` 다 - 흐름이 `feature_ref` 로 가리키는
    것과 같은 값이어야 추적이 성립한다. 예전 판(문자열 scope)이면 그 문자열
    자체가 식별자다. 둘 다 비면 추적할 것이 없고, 그것은 Product 쪽 문제다.
    """
    declared = intent_of(product_spec)
    if declared:
        return [str(entry.get("feature_id") or entry.get("name") or "")
                for entry in declared]
    scope = product_spec.get("scope") or []
    return list(scope) if scope else list(product_spec.get("acceptance_criteria") or [])


def feature_names_of(product_spec: dict) -> list[str]:
    """사람이 읽는 이름. 식별자와 달리 글자를 맞춰 보는 자리에 쓴다."""
    declared = intent_of(product_spec)
    if declared:
        return [str(entry.get("name") or entry.get("feature_id") or "")
                for entry in declared]
    return features_of(product_spec)


def intent_of(product_spec: dict) -> list[dict]:
    """Product intent from explicit Features or the approved SI planning flows.

    Phase 5 SI plans express user intent as flows linked to requirements rather
    than the older optional Feature list.  This is a derived Design input, not
    a rewrite of the canonical ProductSpec or an invented client requirement.
    """
    declared = [
        entry for entry in (product_spec.get("features") or [])
        if isinstance(entry, dict)
    ]
    if declared:
        return declared
    planning = product_spec.get("planning")
    if not isinstance(planning, dict):
        return []
    requirements = {
        entry.get("id"): entry for entry in planning.get("requirements", [])
        if isinstance(entry, dict) and isinstance(entry.get("id"), str)
    }
    criteria = {
        line.split(":", 1)[0].strip(): line
        for line in product_spec.get("acceptance_criteria", [])
        if isinstance(line, str) and ":" in line
    }
    result = []
    for number, flow in enumerate(planning.get("user_flows", []), 1):
        if not isinstance(flow, dict) or not str(flow.get("goal") or "").strip():
            continue
        acceptance = []
        for ref in flow.get("requirement_ids", []):
            requirement = requirements.get(ref) or {}
            for criterion in requirement.get("acceptance_criteria", []):
                actual = criteria.get(criterion)
                if actual and actual not in acceptance:
                    acceptance.append(actual)
        result.append({
            "feature_id": f"planning-flow-{number}",
            "name": flow["goal"],
            "user_task": flow["goal"],
            "insight_ref": f"planning:{number}",
            "acceptance": acceptance,
        })
    return result


# -------------------------------------------------------- Intent 축

def intent_verdict(spec: dict, product_spec: dict) -> Verdict:
    """디자인이 **무엇을 위한 것인지** ProductSpec 과 맞는지.

    Run A 에서 Design 은 관측 문장으로 화면을 그리고도 통과했다. UX 축이 본
    것은 "흐름이 있는가 / 기능이 흐름에 연결됐는가" 였고, 그 기능이라는 것이
    관측 문장이어도 셀 수는 있었기 때문이다.

    여기서 보는 것은 셈이 아니라 **의도의 일치**다.

        1. ProductSpec 이 Feature 로 의도를 선언했는가 (문자열 scope 만으로는 모른다)
        2. 기능마다 사용자 과업(user_task)과 완료 조건(acceptance)이 있는가
        3. 흐름이 그 과업을 그대로 들고 있는가 (설계가 조용히 다른 것을 만들지 않았는가)
        4. 완료 조건이 어느 화면에서 확인되는가

    3번이 핵심이다. 흐름의 개수는 생성기가 언제나 맞출 수 있지만, **흐름이
    가리키는 과업이 ProductSpec 의 과업과 다르면** 여기서 걸린다.
    """
    verdict = Verdict("intent")
    features = intent_of(product_spec)

    verdict.require(
        bool(features), "product_intent",
        "ProductSpec 에 Feature 선언이 없다. scope 문장만으로는 무엇을 위한 "
        "설계인지 알 수 없다 (company/contracts/feature.py)",
    )
    if not features:
        return verdict

    flows = spec.get("user_flows") or []
    by_ref = {flow.get("feature_ref"): flow for flow in flows}
    verified = {
        line
        for screen in (spec.get("screen_specs") or [])
        for line in (screen.get("verifies") or [])
    }

    for entry in features:
        ref = str(entry.get("feature_id") or "")
        task = str(entry.get("user_task") or "").strip()
        acceptance = [str(line) for line in (entry.get("acceptance") or ())]

        verdict.require(
            bool(task), f"user_task:{ref}",
            f"{ref}: ProductSpec 에 사용자 과업이 없다",
        )
        verdict.require(
            bool(acceptance), f"acceptance:{ref}",
            f"{ref}: ProductSpec 에 완료 조건이 없다",
        )

        flow = by_ref.get(ref)
        verdict.require(
            flow is not None, f"flow_for:{ref}",
            f"{ref}: 이 기능을 위한 흐름이 없다",
        )
        if flow is None:
            continue

        verdict.require(
            str(flow.get("user_task") or "").strip() == task,
            f"task_match:{ref}",
            f"{ref}: 흐름이 다른 과업을 가리킨다 — ProductSpec {task!r} / "
            f"DesignSpec {flow.get('user_task')!r}",
        )
        missing = [line for line in acceptance if line not in verified]
        verdict.require(
            not missing, f"acceptance_covered:{ref}",
            f"{ref}: 어느 화면에서도 확인하지 않는 완료 조건이 있다: {missing}",
        )

    return verdict


# ------------------------------------------------------------ UX 축

def ux_verdict(spec: dict, product_spec: dict) -> Verdict:
    """UX 구조가 갖춰졌는지. ProductSpec 과 대조해 누락을 찾는다."""
    verdict = Verdict("ux")

    flows = spec.get("user_flows") or []
    screens = spec.get("screen_specs") or []
    screen_ids = {screen.get("screen_id") for screen in screens}

    verdict.require(bool(flows), "user_flow", "User Flow 가 하나도 없다")
    verdict.require(bool(screens), "screen", "Screen 명세가 하나도 없다")
    verdict.require(
        any(flow.get("happy_path") for flow in flows),
        "happy_path", "Happy Path 로 표시된 흐름이 없다",
    )

    # 추적: 모든 MVP Feature 가 어떤 흐름에 연결되어야 한다.
    traced = {flow.get("feature_ref") for flow in flows}
    missing = [f for f in features_of(product_spec) if f not in traced]
    verdict.require(
        not missing,
        "feature_traceability",
        f"흐름에 연결되지 않은 MVP Feature: {missing}",
    )

    # 흐름이 가리키는 화면이 실제로 명세되어 있어야 한다.
    dangling = sorted({
        step
        for flow in flows
        for step in (flow.get("steps") or [])
        if step not in screen_ids
    })
    verdict.require(
        not dangling, "flow_screen_link", f"명세가 없는 화면을 가리킨다: {dangling}"
    )

    covered = {state for screen in screens for state in (screen.get("states") or [])}
    for state in REQUIRED_STATES:
        verdict.require(
            state in covered, f"state_{state}",
            f"어떤 화면도 {state} 상태를 다루지 않는다",
        )

    verdict.require(
        bool(spec.get("responsive_rules")),
        "responsive", "Responsive 규칙이 없다",
    )
    verdict.require(
        bool(spec.get("accessibility_rules")),
        "accessibility", "Accessibility 규칙이 없다",
    )
    return verdict


# -------------------------------------------------------- Visual 축

def visual_verdict(spec: dict) -> Verdict:
    """Visual 언어가 시스템으로 서 있는지. 화면마다 즉흥이면 막는다."""
    verdict = Verdict("visual")

    tokens = spec.get("design_tokens") or {}
    direction = spec.get("visual_direction") or {}
    components = spec.get("components") or []
    screens = spec.get("screen_specs") or []

    missing_groups = [g for g in design_contract.TOKEN_GROUPS if not tokens.get(g)]
    verdict.require(
        not missing_groups, "design_tokens",
        f"Design Token 이 비어 있는 묶음: {missing_groups}",
    )
    verdict.require(
        len(tokens.get("typography") or ()) >= MIN_TYPE_LEVELS,
        "type_hierarchy",
        f"Typography 위계가 {MIN_TYPE_LEVELS}단계 미만이다",
    )
    verdict.require(
        len(tokens.get("color") or ()) >= MIN_COLOR_TOKENS,
        "color_system", f"Color 토큰이 {MIN_COLOR_TOKENS}개 미만이다",
    )
    verdict.require(
        len(tokens.get("spacing") or ()) >= MIN_SPACING_STEPS,
        "spacing_system", f"Spacing 단계가 {MIN_SPACING_STEPS}개 미만이다",
    )

    missing_keys = [k for k in design_contract.DIRECTION_KEYS if not direction.get(k)]
    verdict.require(
        bool(direction), "visual_direction", "Visual Direction 이 없다",
    )
    verdict.require(
        not missing_keys, "direction_complete",
        f"Visual Direction 에서 비어 있는 칸: {missing_keys}",
    )

    # 컴포넌트가 카탈로그 안에 있고, 카탈로그가 토큰 위에 서 있어야 한다.
    catalog = {c.get("component_id") for c in components}
    used = [cid for screen in screens for cid in (screen.get("components") or [])]
    unknown = sorted({cid for cid in used if cid not in catalog})
    verdict.require(
        bool(components), "component_catalog", "컴포넌트 카탈로그가 비어 있다",
    )
    verdict.require(
        not unknown, "component_consistency",
        f"카탈로그에 없는 컴포넌트를 쓴다: {unknown}",
    )

    token_names = {
        name for group in design_contract.TOKEN_GROUPS
        for name in (tokens.get(group) or ())
    }
    off_system = sorted({
        f"{c.get('component_id')}.{token}"
        for c in components
        for token in (c.get("tokens") or ())
        if token not in token_names
    })
    verdict.require(
        not off_system, "token_consistency",
        f"디자인 시스템 밖의 값을 쓰는 컴포넌트: {off_system}",
    )

    reuse = max(
        (sum(1 for screen in screens
             if cid in (screen.get("components") or []))
         for cid in catalog),
        default=0,
    )
    verdict.require(
        reuse >= MIN_REUSE_SCREENS or len(screens) < MIN_REUSE_SCREENS,
        "component_reuse",
        "여러 화면에서 재사용되는 컴포넌트가 없다 (화면마다 새로 만들고 있다)",
    )

    without_layout = [
        screen.get("screen_id") for screen in screens
        if not str(screen.get("layout") or "").strip()
    ]
    verdict.require(
        not without_layout, "layout_hierarchy",
        f"배치가 정해지지 않은 화면: {without_layout}",
    )

    without_primary = [
        screen.get("screen_id") for screen in screens
        if not screen.get("primary_action")
    ]
    verdict.require(
        not without_primary, "action_hierarchy",
        f"주 행동이 정해지지 않은 화면: {without_primary}",
    )
    return verdict


# --------------------------------------------------------- 두 축 합치기

def problems(spec: dict, product_spec: dict) -> list[str]:
    """세 축 모두 통과해야 빈 목록이 나온다.

    한쪽만 통과한 것을 통과라고 부르지 않는다. 부르는 순간 나머지 축은
    있으나 마나가 된다.

    Run A 감사 뒤 Intent 축이 붙었다. UX/Visual 은 DesignSpec 안의 구조만
    봤고, 그래서 관측 문장으로 만든 설계도 통과했다. 게이트를 새로 만들지
    않았다 - 이 함수가 이미 `DESIGNING -> DESIGN_READY` 의 판정자다.
    """
    intent = intent_verdict(spec, product_spec)
    ux = ux_verdict(spec, product_spec)
    visual = visual_verdict(spec)
    return intent.reasons + ux.reasons + visual.reasons
