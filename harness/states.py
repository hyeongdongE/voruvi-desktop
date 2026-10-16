"""Task 상태 기계.

허용된 전이만 통과시킨다. 상태를 문자열로 아무 데나 대입하면 규칙이 없는 것과
같으므로, 상태 변경은 전부 이 모듈을 거친다.

    PLANNED ──▶ READY ──▶ RUNNING ──▶ VERIFYING ──▶ REVIEWING ──▶ COMPLETED
       │          │          │            │             │
       │          │          └────────────┴─────────────┴──▶ FAILED
       │          │                                            │
       │          └────────────────── BLOCKED ◀────────────────┘
       └──────────────────────────────▶  (의존성 미충족 / 시도 소진)

COMPLETED 는 종료 상태다. 완료된 작업을 되돌리려면 새 task 를 만들어야 한다.
"""

from __future__ import annotations

PLANNED = "PLANNED"
READY = "READY"
RUNNING = "RUNNING"
VERIFYING = "VERIFYING"
REVIEWING = "REVIEWING"
FAILED = "FAILED"
BLOCKED = "BLOCKED"
COMPLETED = "COMPLETED"

ALL = (PLANNED, READY, RUNNING, VERIFYING, REVIEWING, FAILED, BLOCKED, COMPLETED)

TERMINAL = frozenset({COMPLETED})

#: 진행 중으로 간주하는 상태 (다른 task 를 동시에 시작하지 않기 위한 판단 기준)
IN_FLIGHT = frozenset({RUNNING, VERIFYING, REVIEWING})

ALLOWED: dict[str, frozenset[str]] = {
    PLANNED: frozenset({READY, BLOCKED}),
    READY: frozenset({RUNNING, BLOCKED}),
    RUNNING: frozenset({VERIFYING, FAILED, BLOCKED}),
    VERIFYING: frozenset({REVIEWING, FAILED, BLOCKED}),
    REVIEWING: frozenset({COMPLETED, FAILED, BLOCKED}),
    FAILED: frozenset({READY, BLOCKED}),
    BLOCKED: frozenset({READY, PLANNED}),
    COMPLETED: frozenset(),
}

#: 각 상태에서 다음에 무엇을 해야 하는지 (에이전트에게 보여줄 안내)
NEXT_ACTION = {
    PLANNED: "의존성 확인 후 READY 로 (`harness task refresh`)",
    READY: "implementer 착수 (`harness task start <id>`)",
    RUNNING: "구현 후 `harness task verify <id>`",
    VERIFYING: "`harness test run --task <id>`",
    REVIEWING: "reviewer 판정 (`harness review pass|fail --task <id>`)",
    FAILED: "지적사항 수정 후 `harness task retry <id>`",
    BLOCKED: "사람 개입 필요 (`harness task unblock <id>`)",
    COMPLETED: "없음",
}


class TransitionError(ValueError):
    """허용되지 않은 상태 전이."""


def is_valid(status: str) -> bool:
    return status in ALL


def can(from_status: str, to_status: str) -> bool:
    return to_status in ALLOWED.get(from_status, frozenset())


def check(from_status: str, to_status: str) -> None:
    """전이가 불가능하면 TransitionError 를 던진다."""
    if not is_valid(from_status):
        raise TransitionError(f"알 수 없는 현재 상태: {from_status}")
    if not is_valid(to_status):
        raise TransitionError(f"알 수 없는 목표 상태: {to_status}")
    if from_status == to_status:
        raise TransitionError(f"{from_status} → {to_status}: 동일 상태로의 전이는 무의미하다")
    if not can(from_status, to_status):
        allowed = ", ".join(sorted(ALLOWED[from_status])) or "(없음 - 종료 상태)"
        raise TransitionError(
            f"{from_status} → {to_status} 는 허용되지 않는다. 가능: {allowed}"
        )
