"""SuccessCriterion — 이 제품에서 무엇을 성공이라고 부르기로 했는가.

Artifact 가 아니다. `ProductSpec.success_metrics` 안에 들어가는 부품이다.

## 왜 숫자를 여기 두나

"activation 20% 미만이면 개선" 같은 문장을 코드에 상수로 박으면, 그것은 이
저장소의 모든 제품에 적용되는 **보편적 진리**가 된다. 그런 진리는 없다.
링크 저장 도구의 좋은 재방문율과 세금 신고 도구의 좋은 재방문율은 다르다.

그래서 기준은 **제품이 스스로 선언한다.** 판정 코드는 숫자를 갖지 않고,
선언된 기준과 측정값을 비교하기만 한다.

## 언제 정하나

`ProductSpec` 을 쓸 때, 즉 **측정하기 전**이다. 측정한 뒤에 기준을 정하면
숫자를 보고 골대를 옮기게 된다.

    metric      어떤 지표인가 (MetricsSnapshot.metrics 의 키)
    direction   at_least(이상이어야 좋다) / at_most(이하여야 좋다)
    target      경계값
    window      어느 구간 기준인가
    role        core / supporting / stop

## role 이 판정을 가른다

    core        제품 가설을 지탱하는 지표. 무너지면 방향이 틀렸다는 뜻이다
    supporting  개선의 여지를 가리키는 지표. 못 미치면 다듬는다
    stop        여기 걸리면 접기로 미리 정해 둔 조건

`stop` 은 **조건이 참일 때** 발동한다. `{metric: paid_users,
direction: at_most, target: 0}` 은 "유료 사용자가 0 이하면 접는다" 는 뜻이다.
"""

from __future__ import annotations

from .base import Field, RecordSpec

AT_LEAST = "at_least"
AT_MOST = "at_most"
DIRECTIONS = (AT_LEAST, AT_MOST)

CORE = "core"
SUPPORTING = "supporting"
STOP = "stop"
ROLES = (CORE, SUPPORTING, STOP)

CRITERION = RecordSpec(
    name="SuccessCriterion",
    fields=(
        Field("metric", str),
        Field("direction", str, choices=DIRECTIONS),
        Field("target", (int, float)),
        Field("window", str),
        Field("role", str, choices=ROLES),
    ),
)


def criterion(metric: str, direction: str, target: float,
              window: str = "7d", role: str = SUPPORTING) -> dict:
    """기준 하나. 계약을 지키는 모양으로 만들어 준다."""
    return {
        "metric": metric,
        "direction": direction,
        "target": target,
        "window": window,
        "role": role,
    }


def holds(entry: dict, value: float) -> bool:
    """측정값이 이 기준을 만족하는가."""
    target = entry.get("target")
    if entry.get("direction") == AT_MOST:
        return value <= target
    return value >= target
