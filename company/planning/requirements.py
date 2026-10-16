"""Requirement — 무엇이 참이어야 하는가.

## 왜 이 층이 있나

Engineering Adapter 는 ProductSpec 의 완료 조건 하나, DesignSpec 의 화면
하나, 흐름 하나를 각각 하네스 task 하나로 폈다. 그래서 **"무엇이 참이어야
하는가"와 "누가 한 번에 하는 일"이 1:1 로 묶여 있었다.**

실측: Company Project #3 의 Phase A 에서 계정 관련 완료 조건 6개(task
#25~#30)는 코드 한 덩어리로 함께 충족됐다. 착수 6번, 리뷰 6번, 전체 회귀
6번을 돌았지만 구현은 한 번이었다. 요구가 6개인 것은 맞다 — 실행 단위가
6개인 것이 틀렸다.

이 모듈은 앞의 절반만 맡는다. **Requirement 는 판정의 단위다.** 하나도
빠뜨리면 안 되는 것은 이쪽이고, 몇 번에 나눠서 하느냐는 `units` 의 몫이다.

## 무엇이 Requirement 가 되는가

    ProductSpec.acceptance_criteria[i]  ->  requirement_id `c{i+1}`
    DesignSpec.screen_specs[n]          ->  requirement_id `s-<screen_id>`
    DesignSpec.user_flows[n]            ->  requirement_id `f-<flow_id>`

id 규칙을 Adapter 의 task ref 규칙(`c1` / `s-..` / `f-..`)과 **같게** 둔다.
두 어휘가 다르면 번역이 한 겹 더 생기고, 겹이 생기는 자리가 늘 빠뜨리는
자리다.

`screen_specs` / `user_flows` 는 계약상 선택 필드다. 둘 다 없는 예전(v1)
DesignSpec 은 `c1..cN` 만 나온다 - 새 코드가 예전 기록을 막지 않는다.

## 여기서 판정하지 않는 것

흐름의 steps 가 실재하는 화면을 가리키는가, 화면이 무슨 상태를 다루는가는
Design Gate 와 Adapter 가 이미 본다. 여기서 다시 보면 같은 판정이 두 벌이
되고, 두 벌은 언젠가 어긋난다. 이 모듈이 엄격한 것은 **식별자**뿐이다 -
id 를 읽을 수 없으면 그 요구는 커버리지 검사에서 이름을 가질 수 없다.

## 경계

`company/planning/` 아래 어떤 파일도 `harness` 를 import 하지 않는다.
이음매는 `company/adapters/engineering.py` 한 파일뿐이다
(`tests/test_company.py::test_only_the_adapter_imports_harness`).
"""

from __future__ import annotations

from dataclasses import dataclass

#: Requirement 의 종류. 어디서 온 요구인지 하나만 보고 말할 수 있어야 한다.
CRITERION = "criterion"
SCREEN = "screen"
FLOW = "flow"
KINDS = (CRITERION, SCREEN, FLOW)

#: requirement_id 접두사. Adapter 의 task ref 규칙과 같은 모양이다.
CRITERION_ID_PREFIX = "c"
SCREEN_ID_PREFIX = "s-"
FLOW_ID_PREFIX = "f-"

#: 어느 feature 하나의 것이 아닌 요구. 여러 feature 가 함께 쓰는 표면이
#: 여기 해당한다 (`screen.related_features` 가 둘 이상). feature_id 하나를
#: 골라 적으면 나머지 feature 와의 연결이 그 자리에서 사라지므로, 고르지
#: 않고 "공유"라고 말한다 - 묶을 때는 이것도 하나의 이름이다.
SHARED_FEATURE_REF = "*shared"


class PlanningError(RuntimeError):
    """계획을 세울 수 없다.

    메시지에는 **무엇이 들어왔고 무엇을 기대했는지**를 함께 적는다. 어느
    자리(index)에서 막혔는지 말하지 않는 예외는 받은 쪽이 명세 전체를 다시
    읽게 만든다. `company/adapters/engineering.py::AdapterError` 와 같은
    규칙이다.
    """


@dataclass(frozen=True)
class Requirement:
    """참이어야 하는 것 하나.

        requirement_id   커버리지 검사가 부르는 이름. 목록 안에서 유일하다.
        kind             criterion | screen | flow
        source_ref       어느 명세의 몇 번째 칸에서 왔는가 (추적용)
        statement        무엇이 참이어야 하는가 (사람이 읽는 한 줄)
        feature_ref      어느 feature 에서 나온 요구인가 (모르면 빈 문자열)

    `source_ref` 를 들고 다니는 이유는, 요구가 unit 으로 묶이고 나면 명세의
    어느 줄에서 온 것인지 되짚을 방법이 사라지기 때문이다. 묶는 것은 되돌릴
    수 있어야 한다.

    `feature_ref` 도 같은 이유다. `ProductSpec.acceptance_criteria` 는
    `features[*].acceptance` 를 평평하게 편 문자열 목록이라, 번역이 끝나면
    "이 완료 조건이 어느 기능의 것인가"가 사라진다. 사라진 뒤에 명세를 다시
    읽어 되살리면 그것은 `units.assert_every_requirement_is_carried()` 가
    금지한 "입력에서 다시 계산"과 같은 모양이다 - 번역이 틀렸을 때 연결도
    같이 틀리고, 둘이 함께 틀리면 아무도 못 본다. 그래서 **번역하는 그
    자리에서** 싣는다.
    """

    requirement_id: str
    kind: str
    source_ref: str
    statement: str
    feature_ref: str = ""

    def __post_init__(self) -> None:
        if not str(self.requirement_id or "").strip():
            raise PlanningError(
                f"requirement_id 가 비어 있다 (받은 값: "
                f"{self.requirement_id!r}, source_ref: {self.source_ref!r}). "
                f"커버리지 검사가 부를 이름이 없으면 빠져도 빠진 줄 모른다"
            )
        if self.kind not in KINDS:
            raise PlanningError(
                f"알 수 없는 kind 다: {self.kind!r} "
                f"(requirement_id: {self.requirement_id!r}, 기대한 값: "
                f"{list(KINDS)}). 어디서 온 요구인지 말하지 않으면 무엇을 "
                f"묶어야 하는지도 말할 수 없다"
            )
        if not str(self.statement or "").strip():
            raise PlanningError(
                f"statement 가 비어 있다 (requirement_id: "
                f"{self.requirement_id!r}, 받은 값: {self.statement!r}). "
                f"무엇이 참이어야 하는지 말하지 않는 요구는 판정할 수 없다"
            )
        if not isinstance(self.feature_ref, str):
            raise PlanningError(
                f"feature_ref 가 문자열이 아니다 (requirement_id: "
                f"{self.requirement_id!r}, 받은 값: {self.feature_ref!r}, "
                f"받은 것: {type(self.feature_ref).__name__}). 묶음 이름이 될 "
                f"값이므로 문자열이 아니면 같은 feature 인지 비교할 수 없다"
            )


def requirements_from(product: dict, design: dict) -> tuple[Requirement, ...]:
    """ProductSpec + DesignSpec 에서 Requirement 를 전부 만든다.

    순서는 완료 조건 -> 화면 -> 흐름이다. Adapter 의 task 순서와 같게 둬서,
    묶지 않고 그대로 펴면 지금까지와 같은 결과가 나오게 한다.

    하나도 만들어지지 않으면 거부한다. 요구가 0개인 계획은 "아무것도 참이
    아니어도 끝"이라는 뜻이고, 그것은 언제나 통과하는 계획이다.
    """
    records = (
        criterion_requirements(product)
        + screen_requirements(design)
        + flow_requirements(design)
    )
    if not records:
        raise PlanningError(
            "ProductSpec/DesignSpec 에서 만들어진 Requirement 가 0개다 "
            f"(받은 것: acceptance_criteria "
            f"{len(_records(product, 'acceptance_criteria'))}개, screen_specs "
            f"{len(_records(design, 'screen_specs'))}개, user_flows "
            f"{len(_records(design, 'user_flows'))}개). 참이어야 할 것이 "
            "없으면 언제나 끝나 있는 계획이 된다"
        )
    _assert_ids_are_unique(records)
    return records


def criterion_requirements(product: dict) -> tuple[Requirement, ...]:
    """ProductSpec.acceptance_criteria[i] -> `c{i+1}`.

    `feature_ref` 는 `criterion_feature_refs()` 가 같은 위치로 맞춰 준다.
    """
    feature_refs = criterion_feature_refs(product)
    records: list[Requirement] = []
    for position, criterion in enumerate(
            _records(product, "acceptance_criteria")):
        source_ref = f"ProductSpec.acceptance_criteria[{position}]"
        statement = criterion.strip() if isinstance(criterion, str) else ""
        if not statement:
            raise PlanningError(
                f"{source_ref} 가 완료 조건 문자열이 아니다 (받은 값: "
                f"{criterion!r}, 받은 것: {type(criterion).__name__}). "
                f"무엇을 만족해야 끝인지 말하지 않는 줄은 판정할 수 없다"
            )
        records.append(Requirement(
            requirement_id=f"{CRITERION_ID_PREFIX}{position + 1}",
            kind=CRITERION,
            source_ref=source_ref,
            statement=statement,
            feature_ref=feature_refs[position],
        ))
    return tuple(records)


def screen_requirements(design: dict) -> tuple[Requirement, ...]:
    """DesignSpec.screen_specs[n] -> `s-<screen_id>`."""
    records: list[Requirement] = []
    for position, screen, screen_id in _identified(
            design, "screen_specs", "screen_id"):
        purpose = str(screen.get("purpose") or "").strip()
        statement = f"화면 {screen_id} 가 만들어진다"
        if purpose:
            statement += f": {purpose}"
        source_ref = f"DesignSpec.screen_specs[{position}]"
        records.append(Requirement(
            requirement_id=f"{SCREEN_ID_PREFIX}{screen_id}",
            kind=SCREEN,
            source_ref=source_ref,
            statement=statement,
            feature_ref=_screen_feature_ref(screen, source_ref),
        ))
    return tuple(records)


def flow_requirements(design: dict) -> tuple[Requirement, ...]:
    """DesignSpec.user_flows[n] -> `f-<flow_id>`."""
    records: list[Requirement] = []
    for position, flow, flow_id in _identified(design, "user_flows", "flow_id"):
        name = str(flow.get("name") or "").strip()
        statement = f"흐름 {flow_id} 가 끝까지 이어진다"
        if name:
            statement += f": {name}"
        records.append(Requirement(
            requirement_id=f"{FLOW_ID_PREFIX}{flow_id}",
            kind=FLOW,
            source_ref=f"DesignSpec.user_flows[{position}]",
            statement=statement,
            feature_ref=str(flow.get("feature_ref") or "").strip(),
        ))
    return tuple(records)


def criterion_feature_refs(product: dict) -> tuple[str, ...]:
    """acceptance_criteria 의 칸마다 "어느 feature 에서 왔는가". 같은 길이다.

    ## 왜 여기서 맞추나

    `ProductSpec.acceptance_criteria` 는 `features[*].acceptance` 를 평평하게
    편 문자열 목록이다 (`tests/company_fixtures.py::product_body`). 그래서
    번역이 끝난 뒤에는 어느 기능의 완료 조건이었는지 말할 수 없다. 나중에
    명세를 다시 열어 되살리는 방법은 쓰지 않는다 - 번역과 연결이 서로 다른
    입력을 읽으면, 번역이 틀렸을 때 연결은 멀쩡해 보인다.

    ## 어떻게 맞추나

        1. `features[*].acceptance` 를 편 것이 acceptance_criteria 와 순서까지
           같으면 **위치로** 맞춘다. 두 기능이 같은 문장을 적어도 갈리지 않는다.
        2. 아니면 **문장으로** 맞추되, 그 문장을 적은 기능이 하나뿐일 때만
           연결한다. 둘 이상이면 어느 쪽인지 말할 수 없다.

    ## 맞지 않는 칸은 어떻게 하나

    빈 문자열이다. **버리는 것이 아니라 "모른다"고 말하는 것이다.** 요구는
    그대로 남고 커버리지 검사도 그대로 센다. 모르는 요구를 아무 묶음에나
    붙이지 않는 것은 `bundles.capability_of()` 의 몫이다 - 거기서 그런 요구는
    자기 이름으로 혼자 선다. 예전(v1) ProductSpec 에는 `features` 칸 자체가
    없으므로 전부 빈 문자열이 된다. 새 코드가 예전 기록을 막지 않는다.
    """
    criteria = [
        str(line).strip()
        for line in _records(product, "acceptance_criteria")
    ]
    owned: list[tuple[str, str]] = []
    for position, item in enumerate(_records(product, "features")):
        if not isinstance(item, dict):
            raise PlanningError(
                f"ProductSpec.features[{position}] 이 기록이 아니다 (받은 값: "
                f"{item!r}, 받은 것: {type(item).__name__}). feature_id 와 "
                f"acceptance 를 가진 기록이어야 완료 조건을 기능에 걸 수 있다"
            )
        feature_id = str(item.get("feature_id") or "").strip()
        if not feature_id:
            raise PlanningError(
                f"ProductSpec.features[{position}] 에 feature_id 가 없다 "
                f"(받은 값: {item.get('feature_id')!r}). 이름이 없으면 이 "
                f"기능의 완료 조건들을 한 묶음으로 부를 수 없다"
            )
        lines = item.get("acceptance")
        if lines is None:
            lines = ()
        if not isinstance(lines, (list, tuple)):
            raise PlanningError(
                f"ProductSpec.features[{position}].acceptance 가 목록이 아니다 "
                f"(feature_id: {feature_id!r}, 받은 값: {lines!r}, 받은 것: "
                f"{type(lines).__name__}). 목록이어야 어느 완료 조건이 이 "
                f"기능의 것인지 맞춰 볼 수 있다"
            )
        for line in lines:
            owned.append((feature_id, str(line).strip()))

    if owned and [line for _, line in owned] == criteria:
        return tuple(feature_id for feature_id, _ in owned)

    refs: list[str] = []
    for line in criteria:
        writers = _ordered_unique(
            [feature_id for feature_id, text in owned if text == line])
        refs.append(writers[0] if len(writers) == 1 else "")
    return tuple(refs)


def _screen_feature_ref(screen: dict, source_ref: str) -> str:
    """화면이 어느 feature 의 것인가. `related_features` 에서 읽는다.

    화면은 기능 여럿을 걸칠 수 있다 (여정의 공유 표면). 그때 하나를 골라
    적으면 나머지 연결이 그 자리에서 사라지므로 고르지 않고
    `SHARED_FEATURE_REF` 라고 말한다 - 공유 표면들끼리 한 묶음이 된다.
    칸이 비었거나 없으면 빈 문자열이다 (예전 기록).
    """
    value = screen.get("related_features")
    if value is None:
        return ""
    if not isinstance(value, (list, tuple)):
        raise PlanningError(
            f"{source_ref}.related_features 가 목록이 아니다 (받은 값: "
            f"{value!r}, 받은 것: {type(value).__name__}). 목록이어야 이 "
            f"화면이 어느 기능들의 것인지 셀 수 있다"
        )
    refs = _ordered_unique([str(item).strip() for item in value])
    refs = [ref for ref in refs if ref]
    if not refs:
        return ""
    if len(refs) == 1:
        return refs[0]
    return SHARED_FEATURE_REF


def _ordered_unique(values) -> list[str]:
    """처음 나타난 순서 그대로, 중복만 뺀다.

    set 을 쓰지 않는 이유는 `adapters.engineering._ordered_unique` 와 같다 -
    순서를 만드는 자리에 해시 순회가 끼면 같은 입력이 다른 계획이 된다.
    """
    found: list[str] = []
    for value in values:
        if value not in found:
            found.append(value)
    return found


def _identified(spec: dict, field: str, key: str):
    """`field` 의 기록들을 (위치, 기록, id) 로 돌려준다.

    id 를 읽을 수 없는 기록은 **조용히 건너뛰지 않고 거부한다.** 건너뛰면
    그 요구는 목록에 아예 없으므로, 커버리지 검사도 빠진 줄 모른다 -
    검사가 스스로 눈을 감는다.
    """
    seen: dict[str, int] = {}
    for position, record in enumerate(_records(spec, field)):
        if not isinstance(record, dict):
            raise PlanningError(
                f"{_label(spec)}.{field}[{position}] 이 기록이 아니다 "
                f"(받은 값: {record!r}, 받은 것: {type(record).__name__}). "
                f"{key} 를 가진 기록이어야 Requirement 로 옮길 수 있다"
            )
        identifier = str(record.get(key) or "").strip()
        if not identifier:
            raise PlanningError(
                f"{_label(spec)}.{field}[{position}] 에 {key} 가 없다 "
                f"(받은 값: {record.get(key)!r}). {key} 로 requirement_id 를 "
                f"만들므로 비어 있으면 어느 요구인지 부를 이름이 없다"
            )
        if identifier in seen:
            raise PlanningError(
                f"{key} 가 중복이다: {identifier!r} "
                f"({field}[{seen[identifier]}] 과 {field}[{position}]). "
                f"requirement_id 는 목록 안에서 유일해야 한다 - 겹치면 "
                f"어느 요구가 실렸는지 셀 수 없다"
            )
        seen[identifier] = position
        yield position, record, identifier


def _records(spec, field: str) -> list:
    """명세의 목록 칸. 없거나 비어 있으면 빈 목록이다 (v1 기록)."""
    if not isinstance(spec, dict):
        raise PlanningError(
            f"명세가 기록이 아니다 (받은 값: {spec!r}, 받은 것: "
            f"{type(spec).__name__}). {field} 를 읽을 수 없다"
        )
    value = spec.get(field)
    if value is None:
        return []
    if not isinstance(value, (list, tuple)):
        raise PlanningError(
            f"{_label(spec)}.{field} 가 목록이 아니다 (받은 값: {value!r}, "
            f"받은 것: {type(value).__name__}). 목록이어야 몇 번째 칸에서 온 "
            f"요구인지 말할 수 있다"
        )
    return list(value)


def _label(spec) -> str:
    """어느 명세인지. 메시지에 쓰는 이름일 뿐 판정에는 쓰지 않는다."""
    if isinstance(spec, dict) and "acceptance_criteria" in spec:
        return "ProductSpec"
    if isinstance(spec, dict) and (
            "screen_specs" in spec or "user_flows" in spec
            or "constraints" in spec):
        return "DesignSpec"
    return "spec"


def _assert_ids_are_unique(records: tuple[Requirement, ...]) -> None:
    """requirement_id 가 겹치면 커버리지 검사가 셀 수 없다.

    종류가 다르면 접두사가 달라 겹칠 일이 없지만, 접두사 규칙은 바뀔 수
    있다. 바뀐 뒤에 겹치는 것을 여기서 보지 않으면 요구 둘이 하나로 세어지고
    커버리지는 조용히 통과한다.
    """
    seen: dict[str, Requirement] = {}
    for record in records:
        earlier = seen.get(record.requirement_id)
        if earlier is not None:
            raise PlanningError(
                f"requirement_id 가 중복이다: {record.requirement_id!r} "
                f"({earlier.source_ref} 와 {record.source_ref}). id 가 겹치면 "
                f"요구 둘이 하나로 세어져서 커버리지 검사가 빠진 것을 보지 "
                f"못한다"
            )
        seen[record.requirement_id] = record
