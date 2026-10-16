"""Design Review — 만든 뒤에 따로 한 번 더 본다.

## 왜 만들자마자 게이트로 가지 않나

만드는 눈과 보는 눈은 다르다. 만드는 쪽은 자기가 무엇을 빠뜨렸는지 모른다.
그래서 생성 다음에 **독립된 통과(pass)** 를 한 번 둔다.

Reviewer Agent 를 따로 세우지는 않았다. 필요성이 확인되기 전까지 Subagent 를
늘리지 않는다 — 지금 필요한 것은 다른 관점이지 다른 프로세스가 아니다.
Design Lead 가 자기 결과물을 **네 관점으로 나눠** 다시 본다.

    UX Review            흐름과 상태가 실제로 서 있는가
    Visual Review        시각 언어가 시스템으로 서 있는가
    Consistency Review   화면들이 같은 규칙 위에 있는가
    Accessibility Review 쓸 수 없는 사람이 생기지 않는가

## 게이트와 무엇이 다른가

게이트는 통과/차단만 정한다. 리뷰는 **무엇을 고쳐야 하는지** 남긴다.
지적이 없어도 리뷰를 돌린 기록은 남는다 — 돌리지 않은 것과 지적이 없는 것은
다르다.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import journey, quality, rules

UX = "ux"
VISUAL = "visual"
CONSISTENCY = "consistency"
ACCESSIBILITY = "accessibility"
REFERENCE = "reference"

#: 네 관점. 하나라도 빠지면 리뷰가 아니라 훑어보기다.
#: 레퍼런스를 쓴 경우에만 다섯째가 돈다 - 쓰지 않았으면 볼 것이 없다.
PERSPECTIVES = (UX, VISUAL, CONSISTENCY, ACCESSIBILITY)
REFERENCE_PERSPECTIVE = REFERENCE

#: 접근성에서 최소한 다뤄야 하는 주제. `rules.py` 한 곳에서 온다.
ACCESSIBILITY_TOPICS = rules.ACCESSIBILITY_TOPICS


@dataclass(frozen=True)
class Finding:
    """리뷰 지적 하나. 어느 관점에서 무엇이 왜 문제인가."""

    perspective: str
    detail: str

    def line(self) -> str:
        return f"[{self.perspective}] {self.detail}"


@dataclass
class ReviewResult:
    findings: list[Finding]

    @property
    def ok(self) -> bool:
        return not self.findings

    def by_perspective(self, perspective: str) -> list[Finding]:
        return [f for f in self.findings if f.perspective == perspective]

    def report(self) -> str:
        head = "PASS" if self.ok else f"{len(self.findings)}건 지적"
        lines = [f"[design-review:{head}] 관점 {len(PERSPECTIVES)}개"]
        lines.extend(f"  ! {f.line()}" for f in self.findings)
        return "\n".join(lines)


def review(spec: dict, product_spec: dict, interpretation=None) -> ReviewResult:
    """다섯 관점으로 본다. 관점마다 보는 것이 다르다.

    `interpretation` 은 `references.interpret()` 의 결과다. 해석되지 못한 참고
    표현(`unresolved`)이 여기로 들어와야 조용히 사라지지 않는다 - Run A/B 에서
    인용은 기록됐지만 설계에도 리뷰에도 나타나지 않았다.
    """
    findings: list[Finding] = []
    findings.extend(_ux(spec, product_spec))
    findings.extend(_visual(spec))
    findings.extend(_consistency(spec))
    findings.extend(_accessibility(spec))
    findings.extend(_reference(spec, product_spec, interpretation))
    return ReviewResult(findings)


def _ux(spec: dict, product_spec: dict) -> list[Finding]:
    """**게이트가 쓰는 판정자를 부르지 않는다.**

    Run A/B 에서 리뷰는 두 번 다 지적 0건이었다. 리뷰가 `quality.ux_verdict()`
    를 그대로 불렀고, 그 판정자는 흐름·화면을 세는데 그 흐름·화면은 같은
    생성기가 만든 것이었다 - 생성기가 만든 것을 생성기의 기준으로 검사하면
    언제나 통과한다.

    그래서 여기서는 **Design 이 만들지 않은 것**을 기준으로 본다.

        ProductSpec 의 Feature 선언 (사람이 정한 것)
        그 Feature 의 user_task 와 acceptance
        흐름이 그 과업을 그대로 들고 있는가

    구조 완결성(흐름이 화면을 지나는가)도 보지만, 그것만으로 통과시키지 않는다.
    """
    findings: list[Finding] = []
    flows = spec.get("user_flows") or []
    screens = spec.get("screen_specs") or []
    screen_ids = {screen.get("screen_id") for screen in screens}
    by_ref = {flow.get("feature_ref"): flow for flow in flows}
    verified = {
        line
        for screen in screens
        for line in (screen.get("verifies") or [])
    }

    features = quality.intent_of(product_spec)
    if not features:
        return [Finding(
            UX,
            "ProductSpec 에 Feature 선언이 없다. 무엇을 위한 설계인지 확인할 "
            "기준이 없으므로 구조가 갖춰졌는지만으로 통과시키지 않는다",
        )]

    for entry in features:
        ref = str(entry.get("feature_id") or "")
        task = str(entry.get("user_task") or "").strip()
        acceptance = [str(line) for line in (entry.get("acceptance") or ())]

        if not task:
            findings.append(Finding(
                UX, f"{ref}: ProductSpec 에 사용자 과업이 없다. Product 에 되돌려야 한다"))
        if not acceptance:
            findings.append(Finding(
                UX, f"{ref}: ProductSpec 에 완료 조건이 없다. 무엇이 되면 됐다고 "
                    f"할지 없으면 설계도 확인할 수 없다"))

        flow = by_ref.get(ref)
        if flow is None:
            findings.append(Finding(UX, f"{ref}: 이 기능을 위한 흐름이 없다"))
            continue

        if task and str(flow.get("user_task") or "").strip() != task:
            findings.append(Finding(
                UX,
                f"{ref}: 흐름이 다른 과업을 가리킨다 — ProductSpec {task!r} / "
                f"DesignSpec {flow.get('user_task')!r}",
            ))
        missing = [line for line in acceptance if line not in verified]
        if missing:
            findings.append(Finding(
                UX, f"{ref}: 어느 화면에서도 확인하지 않는 완료 조건이 있다: {missing}"))

    # 구조: 흐름이 화면을 실제로 지나는가.
    for flow in flows:
        steps = flow.get("steps") or []
        if len(steps) < 2:
            findings.append(Finding(
                UX, f"{flow.get('flow_id')}: 걸음이 하나뿐이라 흐름이라 부르기 어렵다"))
        dangling = [step for step in steps if step not in screen_ids]
        if dangling:
            findings.append(Finding(
                UX, f"{flow.get('flow_id')}: 명세가 없는 화면을 가리킨다: {dangling}"))

    # 흐름이 ProductSpec 에 없는 기능을 그린 경우도 어긋남이다.
    declared = {str(entry.get("feature_id") or "") for entry in features}
    for flow in flows:
        if str(flow.get("feature_ref") or "") not in declared:
            findings.append(Finding(
                UX,
                f"{flow.get('flow_id')}: ProductSpec 에 없는 기능을 그린다 "
                f"({flow.get('feature_ref')!r})",
            ))

    # 같은 목적의 화면이 여러 기능에 걸쳐 그대로 복제되면 설계가 아니라 틀이다.
    purposes = [str(screen.get("purpose") or "") for screen in screens]
    duplicated = sorted({p for p in purposes if p and purposes.count(p) > 1})
    if duplicated:
        findings.append(Finding(
            UX, f"서로 다른 기능이 같은 화면 목적을 쓴다: {duplicated}"))

    return findings


def _visual(spec: dict) -> list[Finding]:
    """**게이트가 쓰는 판정자를 부르지 않는다.**

    게이트(`quality.visual_verdict`)는 토큰 묶음이 몇 개인지 센다. 그 토큰은
    같은 생성기가 만든 것이라, 생성기가 언제나 채우는 한 그 검사는 언제나
    통과한다 - 세는 쪽과 만드는 쪽이 같으면 검사가 아니다.

    여기서 보는 것은 **이미 선언된 것들끼리 맞는가** 다. 새 기준을 만들지
    않고, DesignSpec 이 스스로 적어 둔 것을 서로 대조한다.

        컴포넌트가 쓰는 토큰      -> Design System 에 그 토큰이 있는가
        화면이 쓰는 컴포넌트      -> 카탈로그에 그 컴포넌트가 있는가
        Visual Direction 의 주장  -> 토큰이 그 주장을 뒷받침하는가
        선언한 상태 카탈로그      -> 화면들이 그 상태를 실제로 다루는가
        반응형 규칙               -> 화면마다 좁은/넓은 화면 거동이 적혀 있는가

    선언과 실제가 어긋나는 것은 세어서 알 수 없다. 그것이 이 축의 자리다.
    """
    findings: list[Finding] = []
    tokens = spec.get("design_tokens") or {}
    direction = spec.get("visual_direction") or {}
    components = spec.get("components") or []
    screens = spec.get("screen_specs") or []

    if not tokens:
        findings.append(Finding(VISUAL, "Design Token 이 선언되어 있지 않다"))
    if not direction:
        findings.append(Finding(VISUAL, "Visual Direction 이 없다"))
    if not direction.get("do") or not direction.get("dont"):
        findings.append(Finding(
            VISUAL, "Visual Direction 에 지킬 것/하지 말 것이 적혀 있지 않다"))

    # 1. 컴포넌트가 가리키는 토큰이 실제로 선언돼 있는가.
    declared = {str(name) for group in tokens.values() for name in (group or ())}
    for component in components:
        dangling = [
            str(name) for name in (component.get("tokens") or ())
            if str(name) not in declared
        ]
        if dangling:
            findings.append(Finding(
                VISUAL,
                f"{component.get('component_id')}: Design System 에 없는 토큰을 "
                f"쓴다 {dangling}",
            ))

    # 2. 화면이 카탈로그 밖 컴포넌트를 쓰는가.
    catalog = {str(c.get("component_id")) for c in components}
    for screen in screens:
        outside = [
            str(name) for name in (screen.get("components") or ())
            if str(name) not in catalog
        ]
        if outside:
            findings.append(Finding(
                VISUAL,
                f"{screen.get('screen_id')}: 카탈로그에 없는 컴포넌트를 쓴다 "
                f"{outside}",
            ))

    # 3. Visual Direction 이 주장한 것을 토큰이 뒷받침하는가.
    findings.extend(_direction_claims(direction, tokens))

    # 4. 선언한 상태 카탈로그를 화면들이 실제로 다루는가.
    catalog_states = set(spec.get("states") or {})
    covered = {state for s in screens for state in (s.get("states") or ())}
    unused = sorted(catalog_states - covered)
    if catalog_states and unused:
        findings.append(Finding(
            VISUAL,
            f"상태를 선언해 두고 어느 화면도 다루지 않는다: {unused}. "
            f"선언과 화면이 어긋나면 그 상태는 정의되지 않은 것과 같다",
        ))
    stray = sorted(covered - catalog_states) if catalog_states else []
    if stray:
        findings.append(Finding(
            VISUAL, f"카탈로그에 없는 상태를 화면이 쓴다: {stray}"))

    # 5. 반응형 거동이 화면마다 적혀 있는가.
    silent = [s.get("screen_id") for s in screens if not s.get("responsive_behavior")]
    if silent:
        findings.append(Finding(
            VISUAL, f"좁은/넓은 화면 거동이 없는 화면: {silent}"))

    return findings


#: Visual Direction 이 밀도를 뭐라고 부르는가 -> spacing 단계가 최소 몇 개여야 하는가.
#: 숫자를 새로 정하는 것이 아니라, **선언한 말과 선언한 토큰이 맞는지** 본다.
DENSITY_STEPS = {"compact": 4, "balanced": 3, "spacious": 3}

#: 위계를 뭐라고 부르는가 -> typography 단계가 최소 몇 개여야 하는가.
HIERARCHY_LEVELS = {"strong": 4, "moderate": 3, "flat": 2}


def _direction_claims(direction: dict, tokens: dict) -> list[Finding]:
    """선언한 방향과 선언한 토큰이 어긋나는지.

    "강한 위계" 라고 적어 두고 본문·제목 두 단계만 있으면, 그 문장은 설계가
    아니라 희망이다. 게이트는 단계 수만 세므로 이 어긋남을 볼 수 없다.
    """
    findings: list[Finding] = []
    typography = list(tokens.get("typography") or ())
    spacing = list(tokens.get("spacing") or ())

    claimed = str(direction.get("typography") or "")
    for word, minimum in HIERARCHY_LEVELS.items():
        if word in claimed and len(typography) < minimum:
            findings.append(Finding(
                VISUAL,
                f"Visual Direction 은 위계를 {word!r} 라고 적었는데 typography "
                f"단계가 {len(typography)}개다 (최소 {minimum})",
            ))

    density = str(direction.get("spacing_density") or "")
    minimum = DENSITY_STEPS.get(density)
    if minimum is not None and len(spacing) < minimum:
        findings.append(Finding(
            VISUAL,
            f"Visual Direction 은 밀도를 {density!r} 라고 적었는데 spacing "
            f"단계가 {len(spacing)}개다 (최소 {minimum})",
        ))

    for axis, key in (("color_strategy", "color"), ("shape_language", "radius")):
        if direction.get(axis) and not tokens.get(key):
            findings.append(Finding(
                VISUAL,
                f"Visual Direction 이 {axis} 를 적었는데 {key} 토큰이 없다",
            ))
    return findings


def _consistency(spec: dict) -> list[Finding]:
    """화면들이 같은 규칙 위에 있는가.

    게이트는 "카탈로그 밖 컴포넌트가 있는가" 를 본다. 여기서는 한 걸음 더 가서
    **같은 뜻에 다른 것을 쓰고 있지 않은가** 를 본다.
    """
    findings: list[Finding] = []
    screens = spec.get("screen_specs") or []
    catalog = {c["component_id"]: c for c in (spec.get("components") or [])}

    # 화면은 여정 단계에서 나오고 단계마다 배치가 하나다 (journey._SCREEN_SHAPES).
    # 그래서 배치 종류가 단계 수(4)를 넘으면 어느 화면이 어느 규칙 위에 있는지
    # 알 수 없다. 예전 한도(3)는 기능당 3화면 생성기 시절의 값이라, 네 단계가
    # 전부 서는 정상 설계를 즉흥으로 오판했다.
    layouts = {s.get("layout") for s in screens}
    if len(layouts) > max(len(journey.STAGE_ORDER), len(screens) // 2):
        findings.append(Finding(
            CONSISTENCY, f"레이아웃이 화면 수에 비해 너무 여러 갈래다: {sorted(layouts)}"))

    # 같은 종류의 컴포넌트가 여럿이면 어느 것을 써야 할지 알 수 없다.
    kinds: dict[str, list[str]] = {}
    for component_id, component in catalog.items():
        kinds.setdefault(component.get("kind", "?"), []).append(component_id)
    for kind, ids in sorted(kinds.items()):
        if len(ids) > 1:
            findings.append(Finding(
                CONSISTENCY, f"{kind} 컴포넌트가 여럿이다: {sorted(ids)}"))

    # 상태를 다루는 화면인데 그 상태의 시스템 정의가 없다면 화면마다 즉흥이 된다.
    defined = set(spec.get("states") or {})
    used = {state for screen in screens for state in (screen.get("states") or [])}
    missing = sorted(used - defined)
    if missing:
        findings.append(Finding(
            CONSISTENCY, f"화면이 쓰는데 시스템에 정의가 없는 상태: {missing}"))
    return findings


def _accessibility(spec: dict) -> list[Finding]:
    findings: list[Finding] = []
    declared = spec.get("accessibility_rules") or []
    if not declared:
        return [Finding(ACCESSIBILITY, "접근성 규칙이 하나도 없다")]

    for topic in rules.missing_topics(declared):
        findings.append(Finding(
            ACCESSIBILITY, f"접근성 규칙이 {topic} 를 다루지 않는다"))

    # 색만으로 상태를 구분하면 못 보는 사람이 생긴다.
    text = " ".join(declared)
    if "색만" not in text and "color" not in text.lower():
        findings.append(Finding(
            ACCESSIBILITY, "색에만 의존하지 않는다는 규칙이 없다"))
    return findings


def _reference(spec: dict, product_spec: dict,
               interpretation=None) -> list[Finding]:
    """레퍼런스 축.

    보는 것은 다섯이다.

        인용했는데 해석되지 못한 표현이 있는가   <- Run A/B 에서 조용히 사라졌다
        제품 문제와 관련이 있는가
        서로 충돌하는 스타일을 가져오지 않았는가
        복제하지 않았는가 (무엇을 베끼지 않을지 적었는가)
        뽑아낸 원칙이 분명한가
    """
    findings: list[Finding] = []

    for citation in getattr(interpretation, "unresolved", ()) or ():
        findings.append(Finding(
            REFERENCE,
            f"인용했지만 원칙으로 옮기지 못했다: {citation!r}. "
            f"알아듣는 표현으로 바꾸거나, 레퍼런스로 넣어 근거를 남겨야 한다 "
            f"(company/design/references.py 의 어휘 / --references 파일)",
        ))

    digests = spec.get("reference_digests") or []
    if not digests:
        return findings

    known = {s.get("screen_id") for s in (spec.get("screen_specs") or [])}
    known |= {f.get("flow_id") for f in (spec.get("user_flows") or [])}
    known |= {f.get("name") for f in (spec.get("user_flows") or [])}
    haystack = " ".join(quality.feature_names_of(product_spec)).lower()

    for entry in digests:
        label = entry.get("reference_id", "?")
        if not entry.get("adopt_principles"):
            findings.append(Finding(
                REFERENCE, f"{label}: 무엇을 가져올지 적혀 있지 않다"))
        if not entry.get("avoid_copying"):
            findings.append(Finding(
                REFERENCE,
                f"{label}: 무엇을 베끼지 않을지 적혀 있지 않다 "
                "(다 가져와도 된다는 말과 같다)"))

        related = str(entry.get("related_screen_or_flow") or "")
        if related and related not in known:
            findings.append(Finding(
                REFERENCE, f"{label}: 없는 화면/흐름을 가리킨다 ({related})"))
        if not related and entry.get("why_relevant", "").lower() not in haystack:
            # 무엇과 관련 있는지 어디에도 이어져 있지 않다.
            findings.append(Finding(
                REFERENCE, f"{label}: 제품의 어느 부분과 관련되는지 없다"))

    # 같은 축에 다른 값을 주장하면 화면마다 언어가 흔들린다.
    axes: dict[str, dict[str, str]] = {}
    for entry in digests:
        for axis, value in (entry.get("principles") or {}).items():
            axes.setdefault(axis, {})[entry.get("reference_id", "?")] = value
    for axis, claimed in sorted(axes.items()):
        if len(set(claimed.values())) > 1:
            findings.append(Finding(
                REFERENCE,
                f"레퍼런스가 {axis} 에 대해 서로 다른 것을 주장한다: {claimed}"))
    return findings
