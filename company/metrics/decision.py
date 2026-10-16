"""측정 -> 판정. 숫자를 보고 다음에 무엇을 할지 정한다.

## 이 모듈에는 숫자가 없다

"activation 20% 미만이면 개선" 같은 상수가 여기 있으면, 그것은 이 저장소의
모든 제품에 적용되는 보편적 진리가 된다. **그런 진리는 없다.**

기준은 제품이 `ProductSpec.success_metrics` 에 스스로 선언하고
(`company/contracts/criterion.py`), 여기서는 선언된 기준과 측정값을 비교하기만
한다. 그래서 이 파일에서 검색해도 임계값이 나오지 않는다.

## 판정 규칙

선언된 기준의 `role` 이 판정을 가른다.

    stop 조건이 하나라도 걸렸다        -> KILL
    아니면 core 기준이 하나라도 무너졌다 -> PIVOT
    아니면 supporting 기준이 못 미쳤다   -> ITERATE
    아니면 (전부 충족)                 -> SCALE

순서가 곧 무게다. 접기로 미리 정해 둔 조건이 가장 먼저이고, 가설이 무너진
것이 다듬을 것이 남은 것보다 앞선다.

## 판정할 수 없는 경우

기준이 없거나, 기준이 가리키는 지표가 측정에 없으면 **판정하지 않는다.**
없는 것을 그럴듯하게 채우면 그때부터 숫자는 장식이다.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .. import evidence
# `contracts.criterion` 은 같은 이름의 함수가 가리고 있다. 모듈에서 바로 가져온다.
from ..contracts.criterion import CORE, STOP, SUPPORTING, holds

ITERATE = "ITERATE"
PIVOT = "PIVOT"
SCALE = "SCALE"
KILL = "KILL"

OUTCOMES = (ITERATE, PIVOT, SCALE, KILL)

#: 판정 -> DecisionRecord 의 decision 값
DECISION_OF = {
    ITERATE: "iterate",
    PIVOT: "pivot",
    SCALE: "scale",
    KILL: "kill",
}

#: 사람 승인 없이 진행하지 않는 판정. 되돌리기 어렵거나 돈이 든다.
NEEDS_APPROVAL = (SCALE, PIVOT, KILL)


class UndecidableError(RuntimeError):
    """판정할 근거가 없다. 없는 것을 채워 넣지 않는다."""


@dataclass(frozen=True)
class Check:
    """기준 하나에 대한 판정."""

    criterion: dict
    value: float
    met: bool

    @property
    def role(self) -> str:
        return self.criterion.get("role", SUPPORTING)

    @property
    def concerning(self) -> bool:
        """이 기준이 걱정거리인가.

        `stop` 은 뜻이 뒤집혀 있다. 조건이 **참일 때** 접기로 정해 둔 선이므로,
        met=True 가 나쁜 소식이다. 나머지는 met=False 가 나쁜 소식이다.
        둘을 같은 것으로 세면 "전부 좋은데 하나 걸렸다" 를 구분할 수 없다.
        """
        return self.met if self.role == STOP else not self.met

    def line(self) -> str:
        entry = self.criterion
        mark = "OK" if self.met else "XX"
        return (f"{mark} [{self.role}] {entry.get('metric')} = {self.value} "
                f"({entry.get('direction')} {entry.get('target')})")


@dataclass
class Assessment:
    """측정 하나에 대한 전체 판정. 어떻게 그 결론이 나왔는지 함께 들고 다닌다."""

    outcome: str
    checks: list[Check] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)

    def by_role(self, role: str) -> list[Check]:
        return [check for check in self.checks if check.role == role]

    def concerns(self) -> list[Check]:
        """걱정거리만. `stop` 의 뒤집힌 뜻까지 반영한다."""
        return [check for check in self.checks if check.concerning]

    def report(self) -> str:
        lines = [f"[metrics] 판정 {self.outcome}"]
        lines.extend("  " + check.line() for check in self.checks)
        lines.extend(f"  ! {reason}" for reason in self.reasons)
        return "\n".join(lines)


def criteria_of(product_spec: dict) -> list[dict]:
    return list(product_spec.get("success_metrics") or [])


def assess(product_spec: dict, snapshot: dict) -> Assessment:
    """선언된 기준으로 측정을 읽는다. 같은 입력이면 같은 판정이 나온다."""
    criteria = criteria_of(product_spec)
    if not criteria:
        raise UndecidableError(
            "ProductSpec 에 success_metrics 가 없다. 무엇을 성공이라고 부를지 "
            "정하지 않은 채로는 판정할 수 없다"
        )

    values = snapshot.get("metrics") or {}
    missing = sorted({
        entry.get("metric") for entry in criteria
        if entry.get("metric") not in values
    })
    if missing:
        raise UndecidableError(
            f"기준이 가리키는 지표가 측정에 없다: {missing}"
        )

    checks = [
        Check(
            criterion=entry,
            value=values[entry["metric"]],
            met=holds(entry, values[entry["metric"]]),
        )
        for entry in criteria
    ]
    return Assessment(outcome=_outcome(checks), checks=checks,
                      reasons=_reasons(checks))


def _outcome(checks: list[Check]) -> str:
    # stop 은 "조건이 참일 때" 발동한다. 미리 접기로 정해 둔 선이다.
    if any(c.met for c in checks if c.role == STOP):
        return KILL
    if any(not c.met for c in checks if c.role == CORE):
        return PIVOT
    if any(not c.met for c in checks if c.role == SUPPORTING):
        return ITERATE
    return SCALE


def _reasons(checks: list[Check]) -> list[str]:
    # 접기로 정해 둔 선이 먼저, 그다음이 무너진 기준.
    triggered = [c for c in checks if c.role == STOP and c.concerning]
    broken = [c for c in checks if c.role != STOP and c.concerning]
    return [c.line() for c in triggered + broken]


# ------------------------------------------------- 출시 전 성공 기준

def launch_problems(product_spec: dict) -> list[str]:
    """출시해도 되는지 - 성공 기준이 서 있는가.

    성공 기준 **없이 제품을 만들 수는 있다.** 프로토타입은 만들어 보고
    판단하는 것이 맞을 때가 있다. 그러나 성공 기준 없이 **내보낼 수는 없다.**
    내보낸 뒤에 기준을 정하면 숫자를 보고 골대를 옮기게 되고, 그러면 그
    기준은 판정이 아니라 사후 설명이 된다.

    기준의 모양(metric / direction / target / window / role)은 계약이 이미
    본다. 여기서 보는 것은 **하나라도 있는가** 뿐이다 - 숫자를 새로 정하지
    않는다.
    """
    if not criteria_of(product_spec):
        return [
            "출시 전에 SuccessCriterion 이 최소 하나 있어야 한다. "
            "무엇을 성공이라고 부를지 정하지 않고 내보내면, 나중에 숫자를 보고 "
            "기준을 만들게 된다 (ProductSpec.success_metrics)"
        ]
    return []


# ------------------------------------------------------------- Gate

def problems(decision_record: dict, snapshot: dict, product_spec: dict) -> list[str]:
    """측정 뒤 판정이 근거 위에 서 있는지. 빈 목록이면 통과다.

    게이트가 **판정을 다시 계산해서 대조**한다. 기록된 결정이 숫자와 다르면
    막는다 — 숫자를 옆에 두고 다른 결론을 적을 수 있으면 숫자는 장식이다.

    다르게 판단하고 싶으면 결정을 고칠 것이 아니라 기준을 고쳐야 한다.
    기준을 고치는 것은 Product 의 결정이고, 그 자체로 기록에 남는다.
    """
    found: list[str] = []

    if evidence.is_model_origin(snapshot.get("source", "")):
        found.append(
            f"MetricsSnapshot.source 가 모델 자신이다 ({snapshot.get('source')!r}). "
            "측정이 아니라 짐작이다"
        )
    if not str(decision_record.get("next_hypothesis") or "").strip():
        found.append(
            "DecisionRecord.next_hypothesis 가 없다. 다음에 무엇을 확인할지 "
            "적지 않은 결정은 되짚을 수 없다"
        )

    reference = decision_record.get("metrics_ref")
    if reference != snapshot.get("artifact_id"):
        found.append(
            f"DecisionRecord.metrics_ref({reference!r})가 이 측정"
            f"({snapshot.get('artifact_id')!r})을 가리키지 않는다"
        )

    try:
        assessment = assess(product_spec, snapshot)
    except UndecidableError as exc:
        found.append(str(exc))
        return found

    expected = DECISION_OF[assessment.outcome]
    if decision_record.get("decision") != expected:
        found.append(
            f"기록된 결정({decision_record.get('decision')!r})이 측정과 다르다. "
            f"기준대로면 {expected!r} 이다:\n" + assessment.report()
        )
    return found
