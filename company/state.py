"""Company 상태 기계.

허용된 전이만 통과시킨다. 상태를 문자열로 아무 데나 대입하면 규칙이 없는 것과
같으므로, 상태 변경은 전부 이 모듈을 거친다. `harness/states.py` 와 같은 규약이다.

            ┌───────────────┐   판정이 `MORE_RESEARCH` 면 다시 조사하러
            ▼               │   돌아간다 (ACP-0026).
    IDEA ─▶ DISCOVERY ─▶ VALIDATION ─┬─▶ PRODUCT_READY ─▶ DESIGNING ─▶ DESIGN_READY
                                     ├─▶ EXPERIMENT ─▶ DESIGNING
                                     │                                      │
                                     ├─▶ PIVOT                              ▼
                                     └─▶ KILLED                          BUILDING
                                                                            │
    LAUNCHED ◀─ RELEASE_READY ◀─ BUILD_READY ◀──────────────────────────────┘
       │
       ▼
    MEASURING ─┬─▶ ITERATING ─▶ PRODUCT_READY
               ├─▶ PIVOT
               ├─▶ SCALE
               └─▶ KILLED

임의 상태 건너뛰기는 차단된다. IDEA 에서 BUILDING 으로 갈 방법은 없다.

## 명세에 없어 이 파일이 정한 것

요구된 전이 목록에는 `PIVOT` / `SCALE` / `KILLED` 에서 **나가는** 길이 없었다.
셋 다 나가는 길이 없으면 종료 상태가 되는데, 피벗과 스케일은 종료가 아니다.
그래서 각각 최소 한 줄만 정했다. 넓히지 않았다.

- `VALIDATION ─▶ DISCOVERY` : "더 알아본다" 판정을 받으면 되돌아간다. 문을
  여는 것은 판정이고, 그 판정이 지금 보고서의 것인지는 게이트가 본다
  (ACP-0026). 판정 없이 돌아가는 길은 검증을 건너뛰는 문이다.
- `VALIDATION ─▶ EXPERIMENT` : Founder 가 위험을 알고 승인한 실험이다.
  **검증되었다는 뜻이 아니다.** 그래서 `PRODUCT_READY` 와 다른 자리이고,
  여기서 `PRODUCT_READY` 로 가는 길은 없다.
- `EXPERIMENT ─▶ DISCOVERY` : 실험이 끝나면 얻은 행동 근거로 다시 조사한다.
- `PIVOT ─▶ DISCOVERY` : 피벗은 다시 알아보는 것이다. 검증을 건너뛰지 않는다.
- `SCALE ─▶ MEASURING` : 키우는 중에도 측정은 계속된다.
- `KILLED` : 종료 상태. 되살리려면 새 프로젝트를 만든다.
"""

from __future__ import annotations

IDEA = "IDEA"
DISCOVERY = "DISCOVERY"
VALIDATION = "VALIDATION"
PRODUCT_READY = "PRODUCT_READY"
EXPERIMENT = "EXPERIMENT"
DESIGNING = "DESIGNING"
DESIGN_READY = "DESIGN_READY"
BUILDING = "BUILDING"
BUILD_READY = "BUILD_READY"
RELEASE_READY = "RELEASE_READY"
LAUNCHED = "LAUNCHED"
MEASURING = "MEASURING"
ITERATING = "ITERATING"
PIVOT = "PIVOT"
SCALE = "SCALE"
KILLED = "KILLED"

#: 프로젝트가 시작하는 상태
INITIAL = IDEA

ALL = (
    IDEA, DISCOVERY, VALIDATION, PRODUCT_READY, EXPERIMENT,
    DESIGNING, DESIGN_READY,
    BUILDING, BUILD_READY, RELEASE_READY, LAUNCHED, MEASURING, ITERATING,
    PIVOT, SCALE, KILLED,
)

TERMINAL = frozenset({KILLED})

ALLOWED: dict[str, frozenset[str]] = {
    IDEA: frozenset({DISCOVERY}),
    DISCOVERY: frozenset({VALIDATION}),
    #: DISCOVERY 로 돌아가는 길은 **"더 알아본다" 판정이 있고, 그 판정이
    #: 지금 보고서의 것이며, 아직 쓰이지 않았을 때만** 열린다. 게이트가 그
    #: 셋을 본다 (`company/gates.py`).
    VALIDATION: frozenset({PRODUCT_READY, EXPERIMENT, PIVOT, KILLED,
                           DISCOVERY}),
    #: 실험은 제작 파이프라인을 그대로 타고, 끝나면 다시 조사로
    #: 돌아간다. **PRODUCT_READY 로 가는 길은 없다** — 실험을 거쳤다는
    #: 이유로 검증을 건너뛰지 못한다.
    EXPERIMENT: frozenset({DESIGNING, DISCOVERY}),
    PRODUCT_READY: frozenset({DESIGNING}),
    DESIGNING: frozenset({DESIGN_READY}),
    DESIGN_READY: frozenset({BUILDING}),
    BUILDING: frozenset({BUILD_READY}),
    BUILD_READY: frozenset({RELEASE_READY}),
    RELEASE_READY: frozenset({LAUNCHED}),
    LAUNCHED: frozenset({MEASURING}),
    MEASURING: frozenset({ITERATING, PIVOT, SCALE, KILLED}),
    ITERATING: frozenset({PRODUCT_READY}),
    PIVOT: frozenset({DISCOVERY}),
    SCALE: frozenset({MEASURING}),
    KILLED: frozenset(),
}

#: 각 상태에서 다음에 무엇을 해야 하는지 (사람에게 보여줄 안내)
NEXT_ACTION = {
    IDEA: "기회를 정리한다 (OpportunityBrief)",
    DISCOVERY: "가설을 검증한다 (ValidationReport)",
    VALIDATION: "판정한다 (DecisionRecord) — 제품화 / 피벗 / 중단",
    PRODUCT_READY: "디자인 착수",
    EXPERIMENT: "실험 제품 설계 착수 — 검증되지 않았음을 알고 만든다",
    DESIGNING: "디자인 산출 (DesignSpec)",
    DESIGN_READY: "구현 착수",
    BUILDING: "구현 결과 기록 (EngineeringResult)",
    BUILD_READY: "릴리스 준비",
    RELEASE_READY: "출시",
    LAUNCHED: "측정 시작",
    MEASURING: "측정 결과로 판정 (MetricsSnapshot + DecisionRecord)",
    ITERATING: "다음 제품 사이클",
    PIVOT: "다시 알아본다",
    SCALE: "계속 측정한다",
    KILLED: "없음",
}


class TransitionError(ValueError):
    """허용되지 않은 상태 전이."""


def is_valid(state: str) -> bool:
    return state in ALL


def can(from_state: str, to_state: str) -> bool:
    return to_state in ALLOWED.get(from_state, frozenset())


def check(from_state: str, to_state: str) -> None:
    """전이가 불가능하면 TransitionError 를 던진다."""
    if not is_valid(from_state):
        raise TransitionError(f"알 수 없는 현재 상태: {from_state}")
    if not is_valid(to_state):
        raise TransitionError(f"알 수 없는 목표 상태: {to_state}")
    if from_state == to_state:
        raise TransitionError(f"{from_state} -> {to_state}: 동일 상태로의 전이는 무의미하다")
    if not can(from_state, to_state):
        allowed = ", ".join(sorted(ALLOWED[from_state])) or "(없음 - 종료 상태)"
        raise TransitionError(
            f"{from_state} -> {to_state} 는 허용되지 않는다. 가능: {allowed}"
        )
