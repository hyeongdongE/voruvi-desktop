"""ExecutionUnit — implementer 한 명이 한 번에 하는 일.

## Requirement 와 무엇이 다른가

    Requirement     무엇이 참이어야 하는가          하나도 빠지면 안 된다
    ExecutionUnit   누가 한 번에 무엇을 하는가      묶을 수 있다

지금까지는 이 둘이 1:1 이었다. 완료 조건 16개 + 화면 30개 + 흐름 10개가
그대로 하네스 task 56개가 됐고, 착수·리뷰·전체 회귀를 56번 돌았다. 실제로
Phase A 의 계정 관련 완료 조건 6개는 코드 한 덩어리로 함께 충족됐다 -
구현은 한 번, 절차는 여섯 번이었다.

그래서 unit 하나는 Requirement 를 **여럿 실을 수 있다.** 대신 요구가
사라지는 것은 허용하지 않는다. 묶는 것과 빠뜨리는 것은 다르다.

## 커버리지 자기검사 — 무엇과 무엇을 비교하나

    선언된 것    Requirement 목록을 그대로 읽는다
    실린 것      unit 들이 **실제로 들고 있는** requirement_id

실린 쪽을 명세나 Requirement 목록에서 다시 계산하면 안 된다. 묶는 계산을
두 번 하면 묶기가 틀렸을 때 검사도 같이 틀리고, 검사는 항상 통과한다.
`company/adapters/engineering.py::_assert_design_went_down()` 과 같은
철학이다 - 거기서도 검사가 보는 것은 "요청 안에 실제로 무엇이 있는가"
하나뿐이다.

## 결정성

같은 입력이면 unit 목록과 순서가 항상 같아야 한다. 그래서 순서를 만드는
자리에 set 을 쓰지 않는다 - 묶음의 순서는 **요구가 처음 나타난 순서**이고,
그 순서는 list 순회로만 만든다. (`_ordered_unique()` 가 list 순회인 것과
같은 이유다.) 순서가 흔들리면 같은 명세를 두 번 적재했을 때 다른 계획이
나오고, 두 실행을 비교할 수 없게 된다.

## 경계

이 파일도 `harness` 를 import 하지 않는다. unit 을 하네스 task 로 옮기는
것은 Adapter 의 일이다.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .requirements import PlanningError, Requirement

#: unit_id 형식. 요구(`c1` / `s-..` / `f-..`)와 실행 단위를 id 만 보고
#: 구분할 수 있어야 한다.
UNIT_ID_PREFIX = "u"


@dataclass(frozen=True)
class ExecutionUnit:
    """한 번에 하는 일 하나.

        unit_id        계획 안에서 유일한 이름
        objective      한 번에 무엇을 하는가 (사람이 읽는 한 줄)
        requirements   이 unit 이 만족시키는 요구들 (입력 순서 그대로)

    요구를 id 만 들고 다니지 않는 이유는, 이 unit 이 무엇을 만족해야 하는지
    (statement) 와 어디서 온 요구인지(source_ref) 를 나중에 되짚을 수 있어야
    하기 때문이다. id 만 남기면 묶는 순간 명세와의 사슬이 끊긴다.
    """

    unit_id: str
    objective: str
    requirements: tuple[Requirement, ...] = field(default=())

    def __post_init__(self) -> None:
        if not str(self.unit_id or "").strip():
            raise PlanningError(
                f"unit_id 가 비어 있다 (받은 값: {self.unit_id!r}). "
                f"이름 없는 unit 은 커버리지 검사가 겹침을 알려 줄 때 어느 "
                f"unit 인지 말할 수 없다"
            )
        if not isinstance(self.requirements, (list, tuple)):
            raise PlanningError(
                f"unit {self.unit_id!r} 의 requirements 가 목록이 아니다 "
                f"(받은 값: {self.requirements!r}, 받은 것: "
                f"{type(self.requirements).__name__}). Requirement 의 "
                f"목록이어야 무엇을 만족시키는지 셀 수 있다"
            )
        object.__setattr__(self, "requirements", tuple(self.requirements))

        for position, record in enumerate(self.requirements):
            if not isinstance(record, Requirement):
                raise PlanningError(
                    f"unit {self.unit_id!r} 의 requirements[{position}] 이 "
                    f"Requirement 가 아니다 (받은 값: {record!r}, 받은 것: "
                    f"{type(record).__name__})"
                )
        if not self.requirements:
            raise PlanningError(
                f"unit {self.unit_id!r} 이 요구를 하나도 싣지 않았다 "
                f"(받은 것: 0개). 무엇을 만족시키는지 말하지 않는 실행 "
                f"단위는 끝났는지 판정할 수 없다"
            )

        seen: dict[str, int] = {}
        for position, record in enumerate(self.requirements):
            earlier = seen.get(record.requirement_id)
            if earlier is not None:
                raise PlanningError(
                    f"unit {self.unit_id!r} 이 같은 요구를 두 번 싣고 있다: "
                    f"{record.requirement_id!r} (requirements[{earlier}] 와 "
                    f"requirements[{position}]). 같은 요구를 두 번 세면 "
                    f"커버리지가 실제보다 커 보인다"
                )
            seen[record.requirement_id] = position

        if not str(self.objective or "").strip():
            raise PlanningError(
                f"unit {self.unit_id!r} 의 objective 가 비어 있다 (받은 값: "
                f"{self.objective!r}). 무엇을 하는 일인지 말하지 않는 unit 은 "
                f"착수할 수 없다"
            )

    @property
    def requirement_ids(self) -> tuple[str, ...]:
        """이 unit 이 **실제로 들고 있는** 요구의 id. 실린 순서 그대로.

        커버리지 검사가 세는 것이 이 값이다. Requirement 목록을 다시 읽지
        않는다 - 묶기가 요구를 빠뜨렸을 때 그것이 보이는 자리가 여기뿐이다.
        """
        return tuple(record.requirement_id for record in self.requirements)


def one_unit_per_requirement(requirement: Requirement) -> str:
    """지금까지의 번역과 같은 묶음: 요구 하나가 곧 실행 단위 하나.

    기본값으로 두는 이유는, 묶는 규칙을 정하는 것이 이 모듈의 일이 아니기
    때문이다. 여기서는 "묶을 수 있다"는 것과 "묶어도 빠지지 않는다"는 것만
    보장한다. 무엇을 묶을지는 부르는 쪽이 말한다.
    """
    return requirement.requirement_id


def plan_units(requirements, group_key=None) -> tuple[ExecutionUnit, ...]:
    """Requirement 목록을 ExecutionUnit 목록으로 묶는다.

    `group_key` 는 요구 하나를 받아 **묶음 이름**을 돌려주는 함수다. 같은
    이름을 받은 요구들이 unit 하나에 함께 실린다. 주지 않으면 요구 하나당
    unit 하나(지금까지의 번역)다.

    unit 의 순서는 묶음 이름이 **처음 나타난 순서**이고, unit 안의 요구
    순서는 입력 순서다. 둘 다 list 순회로만 만든다 - 같은 입력이 항상 같은
    계획이어야 한다.

    돌려주기 직전에 커버리지 자기검사를 돈다. 묶다가 요구를 빠뜨려도 계획은
    그럴듯하게 만들어지므로(unit 이 몇 개든 형식상 멀쩡하다), 여기서 막지
    않으면 빠진 채로 하네스에 내려간다.
    """
    records = tuple(requirements or ())
    if not records:
        raise PlanningError(
            "Requirement 가 하나도 없다 (받은 것: 0개). 참이어야 할 것이 "
            "없으면 만들 실행 단위도 없다 - 빈 계획은 언제나 끝나 있다"
        )

    key_of = group_key or one_unit_per_requirement
    order: list[str] = []
    grouped: dict[str, list[Requirement]] = {}

    for position, record in enumerate(records):
        if not isinstance(record, Requirement):
            raise PlanningError(
                f"requirements[{position}] 이 Requirement 가 아니다 (받은 값: "
                f"{record!r}, 받은 것: {type(record).__name__})"
            )
        key = str(key_of(record) or "").strip()
        if not key:
            raise PlanningError(
                f"묶음 이름이 비어 있다 (requirement_id: "
                f"{record.requirement_id!r}, group_key 가 돌려준 값: "
                f"{key_of(record)!r}). 이름 없는 묶음은 어느 unit 에 실린 "
                f"것인지 말할 수 없다"
            )
        if key not in grouped:
            # 순서는 list 로 만든다. dict/set 순회로 만들면 같은 입력이
            # 다른 계획이 될 여지를 남긴다.
            order.append(key)
            grouped[key] = []
        grouped[key].append(record)

    units = tuple(
        ExecutionUnit(
            unit_id=f"{UNIT_ID_PREFIX}{index}",
            objective=_objective(key, grouped[key]),
            requirements=tuple(grouped[key]),
        )
        for index, key in enumerate(order, start=1)
    )
    assert_every_requirement_is_carried(records, units)
    return units


def carried_requirement_ids(units) -> tuple[str, ...]:
    """unit 들이 **실제로 실은** requirement_id. 실린 순서 그대로.

    `EngineeringRequest.screen_ids()` 와 같은 자리다. 무엇을 묶으려 했는가가
    아니라 무엇이 실렸는가를 읽는다. 이 함수가 Requirement 목록을 보게 되면
    커버리지 검사는 자기 자신을 검사하는 것이 된다.
    """
    ids: list[str] = []
    for unit in units or ():
        ids.extend(unit.requirement_ids)
    return tuple(ids)


def assert_every_requirement_is_carried(requirements, units) -> None:
    """선언된 요구가 전부, 한 번씩만 unit 에 실렸는가.

    세 가지를 한 메시지에 담는다. 하나만 말하면 고치고 다시 돌리기를
    반복하게 된다.

        누락    선언됐지만 어느 unit 에도 없는 요구
        중복    두 unit 이 같은 요구를 실었다 (어느 unit 들인지 함께 말한다)
        미상    unit 이 선언되지 않은 요구를 싣고 있다

    미상까지 보는 이유: id 를 잘못 적어 실은 unit 은 "무언가는 실었으므로"
    개수만 세면 멀쩡해 보인다. 그러면 진짜 요구는 누락인데 총계는 맞는다.
    """
    declared = [record.requirement_id for record in (requirements or ())]
    carriers = _carriers(units)

    missing = [
        requirement_id for requirement_id in declared
        if requirement_id not in carriers
    ]
    duplicated = [
        (requirement_id, unit_ids)
        for requirement_id, unit_ids in carriers.items()
        if len(unit_ids) > 1
    ]
    unknown = [
        requirement_id for requirement_id in carriers
        if requirement_id not in set(declared)
    ]
    if not missing and not duplicated and not unknown:
        return

    parts: list[str] = []
    if missing:
        parts.append(
            f"requirement {len(missing)}개가 어느 unit 에도 실리지 않았다: "
            + ", ".join(missing))
    if duplicated:
        parts.append(
            f"requirement {len(duplicated)}개가 두 곳 이상에 실렸다: "
            + ", ".join(
                f"{requirement_id} -> {', '.join(unit_ids)}"
                for requirement_id, unit_ids in duplicated))
    if unknown:
        parts.append(
            f"선언되지 않은 requirement {len(unknown)}개가 실렸다: "
            + ", ".join(unknown))

    raise PlanningError(
        "실행 단위가 요구를 그대로 싣지 않았다 - " + " / ".join(parts)
        + f". (선언된 요구 {len(declared)}개: {declared}, "
        f"실제로 실린 요구 {len(carriers)}개: {list(carriers)}) "
        "빠진 채로 적재하면 명세에만 있고 아무도 만들지 않는 요구가 생긴다 - "
        "그래서 계획을 만들지 않는다"
    )


def _carriers(units) -> dict[str, list[str]]:
    """requirement_id -> 그것을 실은 unit_id 들. **unit 만 보고 만든다.**"""
    carriers: dict[str, list[str]] = {}
    seen_units: dict[str, int] = {}

    for position, unit in enumerate(units or ()):
        unit_id = str(getattr(unit, "unit_id", "") or "").strip()
        if not unit_id:
            raise PlanningError(
                f"units[{position}] 에 unit_id 가 없다 (받은 값: {unit!r}). "
                f"어느 unit 이 무엇을 실었는지 말할 수 없다"
            )
        if unit_id in seen_units:
            raise PlanningError(
                f"unit_id 가 중복이다: {unit_id!r} (units[{seen_units[unit_id]}] "
                f"과 units[{position}]). 겹치면 커버리지 검사가 알려 주는 "
                f"unit 이름이 어느 쪽인지 알 수 없다"
            )
        seen_units[unit_id] = position
        for requirement_id in unit.requirement_ids:
            carriers.setdefault(requirement_id, []).append(unit_id)
    return carriers


def _objective(key: str, records: list[Requirement]) -> str:
    """이 unit 이 한 번에 무엇을 하는가.

    요구가 하나면 그 요구가 곧 목표다. 여럿이면 묶음 이름과 개수를 앞에
    세운다 - 몇 개를 한 번에 하는지가 착수 전에 보여야 한다. 전체 목록은
    `unit.requirements` 에 그대로 남아 있다.
    """
    if len(records) == 1:
        return records[0].statement
    return (
        f"{key}: {len(records)}개 요구를 한 번에 만족한다 - "
        f"{records[0].statement} 외 {len(records) - 1}건"
    )
