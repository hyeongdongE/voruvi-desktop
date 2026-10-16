"""Capability bundle — 함께 서는 요구들과, 그들 사이의 순서.

## 왜 이 층이 있나

`units` 는 "누가 한 번에 무엇을 하는가"까지 말한다. 그러나 실행 단위를
**어떤 순서로** 세울지는 말하지 않는다. Company Project #3 은 그 순서를
말하지 않은 채 task 56개를 id 순서로 세웠다. 순서를 말하지 않으면 착수
순서는 번역 순서가 되고, 번역 순서는 명세를 적은 순서일 뿐이다.

    Requirement    무엇이 참이어야 하는가
    ExecutionUnit  누가 한 번에 무엇을 하는가
    Capability     무엇을 할 수 있게 되는 것인가   <- 여기
    depends_on     무엇이 먼저 있어야 하는가       <- 여기

## capability 는 규칙이 아니라 데이터에서 나온다

**"feature 하나당 capability 하나" 같은 고정 규칙을 두지 않는다.** 그것은
이 Goal 이 없애려는 "기능 하나당 화면 셋"과 같은 병이다 - 입력이 무엇이든
개수가 먼저 정해져 있으면, 그 개수는 명세가 아니라 코드가 말한 것이다.

기본 묶음 이름은 `Requirement.feature_ref` 다. 명세가 기능 다섯 개를 말하면
다섯이고, 화면 둘이 여러 기능을 함께 쓰면(`*shared`) 하나가 더 붙고, 어느
기능에도 걸리지 않는 완료 조건이 셋이면 셋이 더 붙는다. 개수는 **세어 본
결과**이지 정한 값이 아니다.

어느 feature 에서 왔는지 모르는 요구는 다른 것과 묶지 않고 자기 이름으로
혼자 선다 (`미상:c7`). 모르는 것을 한 자루에 담으면 그 unit 은 무엇을 하는
일인지 말할 수 없게 되고, 그것은 1:1 보다 나쁘다.

## 순서

`depends_on` 은 capability 사이의 "무엇이 먼저 있어야 하는가"다. 같은 입력이면
항상 같은 순서가 나와야 하므로, 위상 정렬의 동점은 **처음 나타난 순서**로
푼다 (사전순도, 해시 순회도 아니다).

순환은 여기서 거부한다. 하네스의 `add_dependency()` 도 순환을 거부하지만,
거기서 터지면 절반만 적재된 goal 이 남는다. 그리고 사이클에 낀 capability 를
**전부** 말한다 - 하나만 말하면 고치고 다시 돌리기를 반복하게 된다.

## 이름에 대하여

이 파일은 상태 기계(`company/state.py` 와 그 그림)와 아무 관계가 없다. 그래서
그쪽 어휘를 빌려 오지 않는다 - `dependencies` / `order` / `bundle` 로만 말한다.
같은 낱말을 두 층이 다른 뜻으로 쓰기 시작하면, 읽는 사람이 매번 어느 쪽인지
되물어야 한다.

## 경계

이 파일도 `harness` 를 import 하지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .requirements import PlanningError, Requirement
from .units import (ExecutionUnit, assert_every_requirement_is_carried,
                    one_unit_per_requirement, plan_units)

#: feature 를 알 수 없는 요구의 묶음 이름 접두사. 혼자 서는 것이 보인다.
UNATTRIBUTED_PREFIX = "미상:"

#: phase 를 말하지 않으면 계획 전체가 한 phase 다. 그러면 마지막 bundle 의
#: 마지막 unit 하나가 전체 회귀를 진다 (`tiers`).
DEFAULT_PHASE = "phase-1"


def capability_of(requirement: Requirement) -> str:
    """기본 묶음 이름: 이 요구가 나온 feature.

    `feature_ref` 가 비어 있으면 - 즉 번역이 연결을 찾지 못했으면 - 자기
    requirement_id 로 혼자 선다. 조용히 다른 묶음에 얹지 않는다.
    """
    if not isinstance(requirement, Requirement):
        raise PlanningError(
            f"Requirement 가 아니다 (받은 값: {requirement!r}, 받은 것: "
            f"{type(requirement).__name__}). capability 는 요구에서 나온다"
        )
    ref = str(requirement.feature_ref or "").strip()
    if ref:
        return ref
    return f"{UNATTRIBUTED_PREFIX}{requirement.requirement_id}"


@dataclass(frozen=True)
class CapabilityBundle:
    """한 capability 를 세우는 실행 단위들.

        capability   무엇을 할 수 있게 되는가 (계획 안에서 유일한 이름)
        units        그것을 세우는 ExecutionUnit 들 (실린 순서 그대로)
        depends_on   먼저 서 있어야 하는 capability 들
        phase        어느 단계에 속하는가 (`tiers` 가 전체 회귀 자리를 정한다)
    """

    capability: str
    units: tuple[ExecutionUnit, ...] = field(default=())
    depends_on: tuple[str, ...] = field(default=())
    phase: str = DEFAULT_PHASE

    def __post_init__(self) -> None:
        if not str(self.capability or "").strip():
            raise PlanningError(
                f"capability 이름이 비어 있다 (받은 값: {self.capability!r}). "
                f"이름이 없으면 무엇이 무엇보다 먼저인지 말할 수 없다"
            )
        if not isinstance(self.units, (list, tuple)):
            raise PlanningError(
                f"capability {self.capability!r} 의 units 가 목록이 아니다 "
                f"(받은 값: {self.units!r}, 받은 것: "
                f"{type(self.units).__name__})"
            )
        object.__setattr__(self, "units", tuple(self.units))
        for position, unit in enumerate(self.units):
            if not isinstance(unit, ExecutionUnit):
                raise PlanningError(
                    f"capability {self.capability!r} 의 units[{position}] 이 "
                    f"ExecutionUnit 이 아니다 (받은 값: {unit!r}, 받은 것: "
                    f"{type(unit).__name__})"
                )
        if not self.units:
            raise PlanningError(
                f"capability {self.capability!r} 이 실행 단위를 하나도 갖고 "
                f"있지 않다 (받은 것: 0개). 아무도 세우지 않는 capability 는 "
                f"의존만 만들고 끝나지 않는다"
            )
        if not isinstance(self.depends_on, (list, tuple)):
            raise PlanningError(
                f"capability {self.capability!r} 의 depends_on 이 목록이 "
                f"아니다 (받은 값: {self.depends_on!r}, 받은 것: "
                f"{type(self.depends_on).__name__})"
            )
        object.__setattr__(
            self, "depends_on",
            tuple(str(name).strip() for name in self.depends_on))
        if not str(self.phase or "").strip():
            raise PlanningError(
                f"capability {self.capability!r} 의 phase 가 비어 있다 (받은 "
                f"값: {self.phase!r}). phase 를 모르면 전체 회귀를 어느 unit 이 "
                f"지는지 정할 수 없다"
            )

    @property
    def unit_ids(self) -> tuple[str, ...]:
        """이 bundle 이 **실제로 들고 있는** unit 의 id. 실린 순서 그대로."""
        return tuple(unit.unit_id for unit in self.units)

    @property
    def requirement_ids(self) -> tuple[str, ...]:
        """이 bundle 이 실은 요구. unit 에게 물어서 만든다."""
        ids: list[str] = []
        for unit in self.units:
            ids.extend(unit.requirement_ids)
        return tuple(ids)


def plan_bundles(requirements, dependencies=None, capability_key=None,
                 unit_key=None, phase_of=None) -> tuple[CapabilityBundle, ...]:
    """Requirement 목록 -> capability bundle 목록. 의존 순서대로.

        capability_key  요구 하나 -> 묶음 이름 (기본: `capability_of`)
        unit_key        요구 하나 -> 실행 단위 이름 (기본: 요구 하나당 unit 하나)
        dependencies    capability -> 먼저 서 있어야 하는 capability 들
        phase_of        capability -> phase 이름 (기본: 계획 전체가 한 phase)

    unit 은 `plan_units()` 가 만든다. 그래서 unit_id 는 계획 전체에서
    유일하고, unit 안의 요구 순서는 입력 순서다.

    실행 단위 하나가 capability 둘을 걸치면 거부한다. 그 unit 은 "무엇을 할
    수 있게 되는 일"인지 하나로 말할 수 없고, 그러면 무엇 다음에 오는지도
    말할 수 없다.

    돌려주기 직전에 커버리지 자기검사를 다시 돈다. 이번에 세는 것은
    **bundle 이 실제로 들고 있는 unit** 이 실은 요구다 - 묶고 정렬하다가 하나
    흘려도 계획은 형식상 멀쩡하기 때문이다.
    """
    records = tuple(requirements or ())
    units = plan_units(records, group_key=unit_key or one_unit_per_requirement)

    name_of = capability_key or capability_of
    capability_by_requirement: dict[str, str] = {}
    for record in records:
        name = str(name_of(record) or "").strip()
        if not name:
            raise PlanningError(
                f"capability 이름이 비어 있다 (requirement_id: "
                f"{record.requirement_id!r}, capability_key 가 돌려준 값: "
                f"{name_of(record)!r}). 이름 없는 묶음은 순서를 가질 수 없다"
            )
        capability_by_requirement[record.requirement_id] = name

    order: list[str] = []
    units_by_capability: dict[str, list[ExecutionUnit]] = {}
    for unit in units:
        names: list[str] = []
        for requirement_id in unit.requirement_ids:
            name = capability_by_requirement[requirement_id]
            if name not in names:
                names.append(name)
        if len(names) > 1:
            raise PlanningError(
                f"실행 단위 {unit.unit_id!r} 이 capability 여러 개를 걸치고 "
                f"있다: {', '.join(names)} (실은 요구: "
                f"{', '.join(unit.requirement_ids)}). 한 번에 하는 일이 무엇을 "
                f"할 수 있게 되는 일인지 하나로 말할 수 없으면, 그 일이 무엇 "
                f"다음에 오는지도 말할 수 없다"
            )
        name = names[0]
        if name not in units_by_capability:
            order.append(name)
            units_by_capability[name] = []
        units_by_capability[name].append(unit)

    declared = _prerequisites(order, dependencies)
    ordered = order_capabilities(order, dependencies)

    phase_name = phase_of or (lambda capability: DEFAULT_PHASE)
    bundles = tuple(
        CapabilityBundle(
            capability=name,
            units=tuple(units_by_capability[name]),
            depends_on=tuple(declared[name]),
            phase=str(phase_name(name) or "").strip() or DEFAULT_PHASE,
        )
        for name in ordered
    )
    assert_every_requirement_is_carried(records, bundled_units(bundles))
    return bundles


def bundled_units(bundles) -> tuple[ExecutionUnit, ...]:
    """bundle 들이 **실제로 들고 있는** unit. 실린 순서 그대로.

    `units.carried_requirement_ids()` 와 같은 자리다. 무엇을 묶으려 했는가가
    아니라 무엇이 실렸는가를 읽는다.
    """
    found: list[ExecutionUnit] = []
    for bundle in bundles or ():
        found.extend(bundle.units)
    return tuple(found)


def order_capabilities(capabilities, dependencies=None) -> tuple[str, ...]:
    """capability 를 "먼저 있어야 하는 것"이 앞에 오도록 세운다.

    같은 입력이면 항상 같은 순서다. 동점(서로 기다리지 않는 것들)은 **처음
    나타난 순서**로 푼다 - 사전순으로 풀면 이름만 바꿔도 착수 순서가 바뀌고,
    해시 순회로 풀면 같은 명세가 실행마다 다른 계획이 된다.

    한 번에 한 겹씩 세운다. 그래서 아무것도 기다리지 않는 capability 는
    선언 순서 그대로 앞에 서고, 무언가를 기다리는 것만 뒤로 밀린다.
    """
    names = _names(capabilities)
    prerequisites = _prerequisites(names, dependencies)

    placed: list[str] = []
    settled: set[str] = set()
    waiting = list(names)
    while waiting:
        # 순서를 만드는 것은 언제나 list 순회다. set 은 "이미 세웠는가"를
        # 묻는 데만 쓴다 - 물어보는 데는 순서가 없다.
        ready = [
            name for name in waiting
            if all(earlier in settled for earlier in prerequisites[name])
        ]
        if not ready:
            raise PlanningError(_cycle_message(waiting, prerequisites))
        for name in ready:
            placed.append(name)
            settled.add(name)
        waiting = [name for name in waiting if name not in settled]
    return tuple(placed)


def _names(capabilities) -> list[str]:
    """capability 이름 목록. 처음 나타난 순서, 중복 없이."""
    names: list[str] = []
    for position, value in enumerate(capabilities or ()):
        name = str(value or "").strip()
        if not name:
            raise PlanningError(
                f"capabilities[{position}] 의 이름이 비어 있다 (받은 값: "
                f"{value!r}). 이름이 없으면 순서를 말할 수 없다"
            )
        if name not in names:
            names.append(name)
    if not names:
        raise PlanningError(
            "capability 가 하나도 없다 (받은 것: 0개). 세울 것이 없으면 "
            "순서도 없다"
        )
    return names


def _prerequisites(names, dependencies) -> dict[str, list[str]]:
    """capability -> 먼저 서 있어야 하는 capability 들. 선언 순서 그대로.

    모르는 이름을 가리키는 의존은 거부한다. 그대로 두면 "그런 capability 는
    없으니 기다릴 것도 없다"가 되어, 오타 하나가 순서를 조용히 지운다.
    """
    known = list(names)
    prerequisites: dict[str, list[str]] = {name: [] for name in known}
    unknown: list[str] = []

    for holder, earlier_names in _pairs(dependencies):
        if holder not in prerequisites:
            if holder not in unknown:
                unknown.append(holder)
            continue
        for earlier in earlier_names:
            if earlier not in prerequisites:
                if earlier not in unknown:
                    unknown.append(earlier)
                continue
            if earlier not in prerequisites[holder]:
                prerequisites[holder].append(earlier)

    if unknown:
        raise PlanningError(
            f"없는 capability 를 가리키는 의존이 {len(unknown)}개 있다: "
            + ", ".join(unknown)
            + f". (계획에 있는 capability {len(known)}개: {known}) "
            "가리키는 것이 없으면 그 의존은 아무것도 기다리지 않는다 - "
            "순서가 조용히 사라지는 대신 여기서 막는다"
        )
    return prerequisites


def _pairs(dependencies):
    """의존 선언을 (capability, 먼저 와야 하는 것들) 로 편다.

    기록(dict)도 (이름, 목록) 쌍의 목록도 받는다. 기록은 삽입 순서대로 읽는다 -
    메시지에 나오는 순서가 선언 순서와 같아야 어디를 고칠지 보인다.
    """
    if dependencies is None:
        return []
    if isinstance(dependencies, dict):
        items = list(dependencies.items())
    elif isinstance(dependencies, (list, tuple)):
        items = list(dependencies)
    else:
        raise PlanningError(
            f"dependencies 가 기록도 목록도 아니다 (받은 값: {dependencies!r}, "
            f"받은 것: {type(dependencies).__name__}). capability -> 먼저 와야 "
            f"하는 capability 들 이어야 한다"
        )

    pairs: list[tuple[str, list[str]]] = []
    for position, item in enumerate(items):
        if not (isinstance(item, (list, tuple)) and len(item) == 2):
            raise PlanningError(
                f"dependencies[{position}] 가 (capability, 먼저 와야 하는 것들) "
                f"쌍이 아니다 (받은 값: {item!r})"
            )
        holder, earlier_names = item
        holder = str(holder or "").strip()
        if not holder:
            raise PlanningError(
                f"dependencies[{position}] 의 capability 이름이 비어 있다 "
                f"(받은 값: {item!r}). 누가 무엇을 기다리는지 말해야 한다"
            )
        if isinstance(earlier_names, str) or not isinstance(
                earlier_names, (list, tuple)):
            raise PlanningError(
                f"capability {holder!r} 의 의존이 목록이 아니다 (받은 값: "
                f"{earlier_names!r}, 받은 것: {type(earlier_names).__name__}). "
                f"목록이어야 몇 개를 기다리는지 셀 수 있다"
            )
        cleaned: list[str] = []
        for earlier in earlier_names:
            name = str(earlier or "").strip()
            if not name:
                raise PlanningError(
                    f"capability {holder!r} 이 이름 없는 것을 기다린다 (받은 "
                    f"값: {earlier!r}). 무엇을 기다리는지 말하지 않는 의존은 "
                    f"순서를 만들지 못한다"
                )
            cleaned.append(name)
        pairs.append((holder, cleaned))
    return pairs


def _cycle_message(waiting: list[str], prerequisites) -> str:
    """순환에 낀 capability 를 **전부** 말한다.

    남은 것을 전부 쏟지 않는 이유: 순환 뒤에 줄 서 있는 것은 자기 잘못이
    아니다. 자기 자신에게 되돌아올 수 있는 것만 사이클의 구성원이고, 나머지는
    "그 뒤에 막혀 있다"고 따로 말한다. 고칠 자리는 앞쪽이다.
    """
    allowed = list(waiting)
    members = [
        name for name in allowed
        if _reaches(name, name, prerequisites, allowed)
    ]
    blocked = [name for name in allowed if name not in members]

    routes: list[str] = []
    shown: list[str] = []
    for name in members:
        if name in shown:
            continue
        route = _route_back(name, prerequisites, members)
        shown.extend(step for step in route if step not in shown)
        routes.append(" -> ".join(route))

    message = (
        f"capability 의존이 순환한다 - 사이클에 낀 capability {len(members)}개: "
        + ", ".join(members)
        + ". (X -> Y 는 X 가 Y 를 기다린다는 뜻: " + " / ".join(routes) + ")"
    )
    if blocked:
        message += (
            f" 그 뒤에 막혀 있는 capability {len(blocked)}개: "
            + ", ".join(blocked) + "."
        )
    return message + " 순환하는 순서로는 아무것도 먼저 시작할 수 없다"


def _reaches(start: str, target: str, prerequisites, allowed) -> bool:
    """`start` 가 기다리는 것을 따라가면 `target` 에 닿는가."""
    reachable = set(allowed)
    seen: set[str] = set()
    stack = [name for name in prerequisites.get(start, ()) if name in reachable]
    while stack:
        name = stack.pop()
        if name == target:
            return True
        if name in seen:
            continue
        seen.add(name)
        stack.extend(
            earlier for earlier in prerequisites.get(name, ())
            if earlier in reachable
        )
    return False


def _route_back(start: str, prerequisites, members) -> list[str]:
    """`start` 에서 출발해 `start` 로 돌아오는 길 하나. 선언 순서로 찾는다.

    메시지에 쓰는 예시일 뿐이므로 가장 짧은 길일 필요는 없다. 다만 같은
    입력이면 같은 길이어야 해서 list 순회로만 고른다.
    """
    route = [start]
    current = start
    while len(route) <= len(members) + 1:
        step = next(
            (name for name in prerequisites.get(current, ())
             if name in members
             and (name == start
                  or _reaches(name, start, prerequisites, members))),
            None,
        )
        if step is None:
            return route
        route.append(step)
        if step == start:
            return route
        current = step
    return route
