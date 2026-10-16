"""검증 등급 — 이 unit 을 끝냈다고 말하려면 무엇을 돌려야 하는가.

## 왜 세 등급인가

Company Project #3 은 task 56개마다 **전체 스위트**를 돌았다. 회귀 56번 중
새로 알게 된 것은 거의 없었고, 대부분은 방금 만진 곳과 아무 상관 없는
테스트였다. 그렇다고 전부 좁게 돌면, 서로 다른 capability 가 부딪히는 것을
아무도 보지 못한 채 끝난다.

    targeted      그 capability 의 테스트          bundle 안의 보통 unit
    integration   그 capability 통합 테스트        bundle 의 마지막 unit
    full          전체 스위트 1회                  phase 마지막 bundle 의 마지막 unit

등급은 unit 마다 **정확히 하나**다. 둘이면 무엇을 돌렸는지 기록이 두 벌이
되고, 없으면 그 unit 은 아무것도 돌리지 않고 끝난다.

## 두 가지를 막는다

1. **등급을 못 받은 unit.** 계획을 만들다 unit 하나가 표에서 빠지면, 그 일은
   검증 없이 완료된다. 그래서 선언된 쪽(bundle 이 들고 있는 unit)과 매겨진
   쪽(등급표)을 맞춰 본다 - `units.assert_every_requirement_is_carried()` 와
   같은 방식이고, 매겨진 쪽을 bundle 에서 다시 계산하지 않는다. 다시 계산하면
   등급을 매기다 빠뜨려도 검사가 같이 빠뜨린다.
2. **full 이 0개인 계획.** 전체 회귀가 한 번도 돌지 않는 계획은 "빠른 계획"이
   아니라 "검증이 사라진 계획"이다. 이번에 줄인 시간만큼 아무도 보지 않는
   자리가 늘어난다.

## 경계

이 파일도 `harness` 를 import 하지 않는다. 등급을 실제 명령
(`regression_command`)으로 바꾸는 것은 Adapter 의 일이다.
"""

from __future__ import annotations

from dataclasses import dataclass

from .requirements import PlanningError

#: 등급 이름. 이 셋 말고는 없다.
TARGETED = "targeted"
INTEGRATION = "integration"
FULL = "full"
TIERS = (TARGETED, INTEGRATION, FULL)


@dataclass(frozen=True)
class UnitVerification:
    """unit 하나가 무엇으로 검증되는가.

        unit_id     어느 실행 단위인가
        capability  어느 묶음에 속한 unit 인가 (되짚기용)
        phase       어느 단계인가 (전체 회귀 자리를 정한 근거)
        tier        targeted | integration | full
    """

    unit_id: str
    capability: str
    phase: str
    tier: str

    def __post_init__(self) -> None:
        if not str(self.unit_id or "").strip():
            raise PlanningError(
                f"unit_id 가 비어 있다 (받은 값: {self.unit_id!r}). 어느 "
                f"실행 단위의 등급인지 말하지 않으면 맞춰 볼 수 없다"
            )
        if self.tier not in TIERS:
            raise PlanningError(
                f"알 수 없는 검증 등급이다: {self.tier!r} (unit_id: "
                f"{self.unit_id!r}, 기대한 값: {list(TIERS)}). 이름을 모르는 "
                f"등급은 어떤 명령으로도 바뀌지 않는다"
            )


def assign_tiers(bundles) -> tuple[UnitVerification, ...]:
    """bundle 목록 -> unit 마다 등급 하나. bundle 순서, unit 순서 그대로.

        bundle 의 마지막 unit                  -> integration
        phase 마지막 bundle 의 마지막 unit     -> full
        그 밖의 unit                           -> targeted

    phase 의 마지막 bundle 은 **주어진 순서에서 그 phase 가 마지막으로
    나오는 자리**다. phase 가 번갈아 나와도 마지막에 선 것이 그 phase 를
    닫는다.

    돌려주기 직전에 `assert_every_unit_has_one_tier()` 를 자기 결과에 돌린다.
    등급을 매기다 하나 빠뜨려도 표는 형식상 멀쩡하기 때문이다.
    """
    records = tuple(bundles or ())
    if not records:
        raise PlanningError(
            "capability bundle 이 하나도 없다 (받은 것: 0개). 세울 것이 없으면 "
            "무엇을 돌려야 하는지도 없다"
        )

    last_bundle_of_phase: dict[str, int] = {}
    for position, bundle in enumerate(records):
        # 모양을 먼저 확인한다. phase 부터 물으면 bundle 이 아닌 것이 들어와도
        # "phase 가 없다"고만 말하게 되고, 그것은 무엇이 잘못됐는지 가린다.
        _units_of(bundle, position)
        phase = _phase_of(bundle, position)
        last_bundle_of_phase[phase] = position

    assignments: list[UnitVerification] = []
    for position, bundle in enumerate(records):
        phase = _phase_of(bundle, position)
        units = _units_of(bundle, position)
        closes_phase = last_bundle_of_phase[phase] == position
        for index, unit_id in enumerate(units):
            last_in_bundle = index == len(units) - 1
            if last_in_bundle and closes_phase:
                tier = FULL
            elif last_in_bundle:
                tier = INTEGRATION
            else:
                tier = TARGETED
            assignments.append(UnitVerification(
                unit_id=unit_id,
                capability=str(getattr(bundle, "capability", "")),
                phase=phase,
                tier=tier,
            ))

    verifications = tuple(assignments)
    assert_every_unit_has_one_tier(records, verifications)
    return verifications


def tier_by_unit(assignments) -> dict[str, str]:
    """unit_id -> 등급. 매겨진 순서 그대로 (기록의 삽입 순서)."""
    found: dict[str, str] = {}
    for record in assignments or ():
        found[str(getattr(record, "unit_id", "") or "")] = str(
            getattr(record, "tier", "") or "")
    return found


def graded_unit_ids(assignments) -> tuple[str, ...]:
    """등급표가 **실제로 부른** unit_id. 부른 순서 그대로, 중복도 그대로."""
    return tuple(
        str(getattr(record, "unit_id", "") or "")
        for record in assignments or ()
    )


def assert_every_unit_has_one_tier(bundles, assignments) -> None:
    """bundle 이 들고 있는 unit 과 등급표를 맞춰 본다.

    네 가지를 한 메시지에 담는다. 하나만 말하면 고치고 다시 돌리기를
    반복하게 된다.

        누락    bundle 에 있는데 등급이 없는 unit
        중복    등급이 두 번 매겨진 unit
        미상    bundle 에 없는 unit 의 등급
        무효    targeted / integration / full 이 아닌 등급

    그리고 마지막으로 **full 이 하나도 없으면** 거부한다. 위 넷이 전부
    깨끗해도, 전체 회귀가 한 번도 돌지 않는 계획은 만들지 않는다.
    """
    declared = _declared_unit_ids(bundles)
    graded: dict[str, list[str]] = {}
    invalid: list[str] = []
    for position, record in enumerate(assignments or ()):
        unit_id = str(getattr(record, "unit_id", "") or "").strip()
        if not unit_id:
            raise PlanningError(
                f"등급표의 {position} 번째 항목에 unit_id 가 없다 (받은 값: "
                f"{record!r}). 어느 unit 의 등급인지 말할 수 없다"
            )
        tier = str(getattr(record, "tier", "") or "").strip()
        if tier not in TIERS:
            invalid.append(f"{unit_id} -> {tier!r}")
        graded.setdefault(unit_id, []).append(tier)

    missing = [unit_id for unit_id in declared if unit_id not in graded]
    duplicated = [
        (unit_id, tiers) for unit_id, tiers in graded.items() if len(tiers) > 1
    ]
    unknown = [
        unit_id for unit_id in graded if unit_id not in set(declared)
    ]

    parts: list[str] = []
    if missing:
        parts.append(
            f"unit {len(missing)}개가 등급을 받지 못했다: " + ", ".join(missing))
    if duplicated:
        parts.append(
            f"unit {len(duplicated)}개가 등급을 두 개 이상 받았다: "
            + ", ".join(
                f"{unit_id} -> {', '.join(tiers)}"
                for unit_id, tiers in duplicated))
    if unknown:
        parts.append(
            f"계획에 없는 unit {len(unknown)}개에 등급이 매겨졌다: "
            + ", ".join(unknown))
    if invalid:
        parts.append(
            f"등급 이름이 {len(invalid)}개 틀렸다: " + ", ".join(invalid)
            + f" (기대한 값: {list(TIERS)})")

    if parts:
        raise PlanningError(
            "검증 등급이 실행 단위와 맞지 않는다 - " + " / ".join(parts)
            + f". (계획의 unit {len(declared)}개: {list(declared)}, 등급이 "
            f"매겨진 unit {len(graded)}개: {list(graded)}) 등급 없는 unit 은 "
            "아무것도 돌리지 않고 끝난다"
        )

    full_units = [
        unit_id for unit_id, tiers in graded.items() if FULL in tiers
    ]
    if not full_units:
        raise PlanningError(
            f"계획 전체에 {FULL} 등급 unit 이 0개다 (unit {len(declared)}개의 "
            f"등급: {[f'{unit_id}={tiers[0]}' for unit_id, tiers in graded.items()]}). "
            f"전체 회귀가 한 번도 돌지 않는 계획은 빠른 것이 아니라 검증이 "
            f"사라진 것이다 - phase 마지막 bundle 의 마지막 unit 이 그것을 진다"
        )


def _declared_unit_ids(bundles) -> tuple[str, ...]:
    """bundle 들이 **실제로 들고 있는** unit_id. 실린 순서 그대로."""
    found: list[str] = []
    seen: dict[str, int] = {}
    for position, bundle in enumerate(bundles or ()):
        for unit_id in _units_of(bundle, position):
            earlier = seen.get(unit_id)
            if earlier is not None:
                raise PlanningError(
                    f"unit_id 가 두 bundle 에 들어 있다: {unit_id!r} "
                    f"(bundles[{earlier}] 와 bundles[{position}]). 같은 일이 "
                    f"두 곳에 있으면 등급도 두 번 매겨진다"
                )
            seen[unit_id] = position
            found.append(unit_id)
    if not found:
        raise PlanningError(
            "bundle 이 들고 있는 실행 단위가 하나도 없다 (받은 bundle "
            f"{len(tuple(bundles or ()))}개). 등급을 매길 대상이 없다"
        )
    return tuple(found)


def _units_of(bundle, position: int) -> tuple[str, ...]:
    """bundle 이 들고 있는 unit_id. bundle 에게 물어서 만든다."""
    unit_ids = getattr(bundle, "unit_ids", None)
    if unit_ids is None:
        raise PlanningError(
            f"bundles[{position}] 이 capability bundle 이 아니다 (받은 값: "
            f"{bundle!r}, 받은 것: {type(bundle).__name__}). unit_ids 를 "
            f"물어볼 수 없으면 무엇에 등급을 매길지 알 수 없다"
        )
    return tuple(unit_ids)


def _phase_of(bundle, position: int) -> str:
    """이 bundle 이 속한 phase. 비어 있으면 거부한다."""
    phase = str(getattr(bundle, "phase", "") or "").strip()
    if not phase:
        raise PlanningError(
            f"bundles[{position}] 에 phase 가 없다 (받은 값: {bundle!r}). "
            f"phase 를 모르면 전체 회귀를 어느 unit 이 지는지 정할 수 없다"
        )
    return phase
