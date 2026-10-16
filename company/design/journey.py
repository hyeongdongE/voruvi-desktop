"""사용자 여정 — 화면은 feature 개수가 아니라 여정 단계에서 나온다.

## 왜 이 모듈인가

`skills.ux_flows` 는 feature 하나마다 화면 3개(entry/action/result)를 찍는다.
feature 10개면 화면 30개다. 그 30개는 여정이 아니라 **곱셈의 결과**다 —
사용자는 기능 개수만큼 화면을 지나지 않는다. 같은 자리에서 여러 일을 한다.

여기서는 feature 집합의 **모양**이 화면 수를 정한다. 각 feature 를 사용자
여정의 어느 단계에 속하는지로 분류하고, 같은 단계에 떨어진 feature 들은
화면을 **공유**한다. 그래서 화면 수는 "몇 단계가 실제로 쓰이는가" 이고,
feature 수의 배수가 아니다.

## 여정 단계

    entry     진입/식별 — 제품에 들어와 자기 작업 공간을 연다 (항상 있다)
    intake    첫 데이터 투입 — 무언가를 처음 넣는다
    work      반복 작업 — 넣은 것을 고치고 처리한다
    overview  현황 확인 — 지금 어디까지 왔는지 본다 (항상 있다)

단계 배정은 **제품이 밝힌다** (`journey_stage`). 밝히지 않으면 `unknown` 이고
추측하지 않는다 — 앞선 판은 문장에서 어휘로 맞혔고, 그것이 G0 실측 F-05 에서
6개 feature 를 전부 `intake` 로 보냈다 (§stage_of).

## ui="supporting"

Product 는 `ui` 로 user_facing / supporting 이라는 **의미적 의도**까지만
말한다 (company/contracts/feature.py). supporting feature 는 전용 화면을
만들지 않는다 — 그 효과가 **관측되는 공유 화면**의 `verifies` 에 완료
조건을 싣고, 흐름은 실재하는 공유 화면들을 지난다.

## 이 모듈이 하지 않는 것

harness 를 import 하지 않는다. DB 도 상태도 모른다. features 목록을 받아
(user_flows, screen_specs) 를 돌려줄 뿐이다.

배선은 `company/design/lead.py` 가 한다 — 이 문단은 세 판에 걸쳐 "배선은
다음 task 의 몫" 이라고 적혀 있었는데 그동안 이미 배선돼 있었다 (지적
#368·#374·#377, 같은 것이 네 번 지적됐다). 기록이 코드보다 늦으면 읽는
사람이 코드가 아니라 기록을 믿는다.
"""

from __future__ import annotations

import re

from ..contracts.feature import UI_CHOICES

#: 여정 단계의 정식 순서. 화면 순서와 흐름 steps 순서가 여기서 나온다.
STAGE_ENTRY = "entry"
STAGE_INTAKE = "intake"
STAGE_WORK = "work"
STAGE_OVERVIEW = "overview"
STAGE_ORDER = (STAGE_ENTRY, STAGE_INTAKE, STAGE_WORK, STAGE_OVERVIEW)

#: 제품이 자기 단계를 밝히는 칸. 계약(`company/contracts/feature.py`)은 아직
#: 이 칸을 선언하지 않지만 계약은 **선언되지 않은 키를 거부하지 않으므로**
#: 지금도 실을 수 있다. 정식 선언은 헌법 변경이라 ACP 로 사람에게 올린다.
STAGE_FIELD = "journey_stage"

#: 이 기능이 필요로 하는 부품. 제품이 말하는 것이고 판정 모듈은 그 이름을
#: 알지 못한다 — 옮길 뿐이다. G0 실측(F-06): 카탈로그가 열 개 고정이라
#: 집중 타이머에 타이머도 진행 표시도 세션 카드도 없었다.
COMPONENTS_FIELD = "ui_components"

#: 이 기능이 자기 화면의 주 행동인가. 말하지 않으면 `feature_id` 순으로
#: 결정적으로 고른다 — 입력 순서로 고르면 목록을 뒤집는 것만으로 화면의
#: 주 행동이 바뀐다 (리뷰 실측).
PRIMARY_FIELD = "primary"

#: 밝히지 않은 feature 가 떨어지는 자리. **추측의 결과가 아니라 추측하지
#: 않았다는 표시다.**
#:
#: 앞선 판은 여기에 어휘 목록(`STAGE_KEYWORDS`)이 있었고, 그것으로 단계를
#: 맞혔다. 그 목록은 CRM 형이어서 `집중`·`타이머`·`세션` 이 하나도 없었고,
#: G0 에서 6개 feature 를 **전부** `intake` 로 보냈다. 목록을 늘리는 것은
#: 고침이 아니다 — 다음 제품에서 같은 자리가 다시 무너진다. 판정 모듈은
#: 제품 지식을 들고 있지 않는다.
STAGE_UNKNOWN = "unknown"

#: 제품이 말할 수 있는 값. `unknown` 은 여기 없다 — 그것은 제품이 고르는
#: 값이 아니라 **말하지 않았다는 사실**이다.
DECLARABLE_STAGES = STAGE_ORDER

#: 여정의 시작과 끝은 feature 집합과 무관하게 항상 있다. 사용자는 언제나
#: 들어오고(entry), 언제나 어디까지 왔는지 본다(overview). 이 두 화면이
#: 로딩·빈 상태(entry)와 성공·오류(overview)를 항상 커버한다.
ALWAYS_STAGES = (STAGE_ENTRY, STAGE_OVERVIEW)

#: 화면의 뼈대. 컴포넌트는 단계가 달라도 재사용된다 — 화면마다 새 부품을
#: 만들면 시스템이 아니다 (quality.visual_verdict 의 component_reuse).
_SCREEN_SHAPES = {
    STAGE_ENTRY: dict(
        purpose="제품에 들어와 자기 작업 공간을 식별한다",
        layout="single-column",
        components=["nav-primary", "card-summary", "button-primary"],
        primary_action="작업 공간 열기",
        secondary_actions=["도움말"],
        states=["default", "loading", "empty"],
        responsive_behavior="compact 에서 카드 1열, wide 에서 2열",
    ),
    STAGE_INTAKE: dict(
        purpose="첫 데이터를 투입한다",
        layout="form",
        components=["nav-primary", "input-text", "button-primary"],
        primary_action="저장",
        secondary_actions=["취소"],
        states=["default", "loading", "error"],
        responsive_behavior="compact 에서 전체 너비, wide 에서 중앙 정렬",
    ),
    STAGE_WORK: dict(
        purpose="넣어 둔 것을 고치고 처리한다",
        layout="master-detail",
        components=["nav-primary", "input-text", "card-summary",
                    "button-primary"],
        primary_action="변경 저장",
        secondary_actions=["되돌리기"],
        states=["default", "error"],
        responsive_behavior="compact 에서 목록/상세 전환, wide 에서 2분할",
    ),
    STAGE_OVERVIEW: dict(
        purpose="지금까지의 현황을 확인한다",
        layout="dashboard",
        components=["nav-primary", "card-summary", "feedback-inline"],
        primary_action="새로고침",
        secondary_actions=["처음으로"],
        states=["default", "success", "error"],
        responsive_behavior="compact 에서 세로 스택, wide 에서 격자",
    ),
}


class JourneyError(ValueError):
    """features 입력이 여정을 만들 수 없는 모양이다. 무엇이 틀렸는지 담는다."""


def slug(text: str, fallback: str = "x") -> str:
    """식별자로 쓸 수 있는 형태로. 한글도 그대로 두면 읽기 좋다."""
    cleaned = re.sub(r"[^0-9A-Za-z가-힣]+", "-", str(text)).strip("-").lower()
    return cleaned[:32] or fallback


def _screen_id(stage: str) -> str:
    """단계의 화면 식별자. feature 의 이름/식별자는 여기 들어가지 않는다 —
    화면은 단계의 것이지 어느 한 feature 의 것이 아니다."""
    return f"jr-{stage}"


def _normalize(item, position: int) -> dict:
    """Feature 기록을 같은 모양으로. 틀린 것은 여기서 이름을 불러 준다."""
    if not isinstance(item, dict):
        raise JourneyError(
            f"features[{position}]: Feature 기록(dict)이 아니다 "
            f"({type(item).__name__}). company/contracts/feature.py 를 보라")
    label = str(item.get("name") or item.get("feature_id") or "")
    ui = item.get("ui")
    if ui is not None and ui not in UI_CHOICES:
        raise JourneyError(
            f"features[{position}] ({label or '이름 없음'}): ui={ui!r} 는 "
            f"허용되지 않는다. 가능: {list(UI_CHOICES)}. Product 는 surface "
            f"명칭이 아니라 의미적 의도만 말할 수 있다")
    normalized = {
        "feature_id": str(item.get("feature_id") or label),
        "name": label,
        "user_task": str(item.get("user_task") or ""),
        "acceptance": [str(line) for line in (item.get("acceptance") or ())],
        "supporting": ui == "supporting",
    }
    #: **제품이 밝힌 단계를 여기서 떨어뜨리면 안 된다.** 이 함수는 기록을
    #: 같은 모양으로 다시 짓는데, 새 칸을 옮겨 적지 않으면 `stage_of()` 는
    #: 선언을 보지 못하고 "밝히지 않았다" 로 읽는다 — 제품이 말했는데도
    #: 말하지 않은 것이 된다.
    declared = item.get(STAGE_FIELD)
    if declared is not None:
        normalized[STAGE_FIELD] = declared
    raw_components = item.get(COMPONENTS_FIELD)
    if isinstance(raw_components, (list, tuple)):
        #: 이름과 **종류**를 함께 받는다. 종류를 이름에서 유추하면 판정
        #: 모듈이 제품 어휘를 갖게 된다 (F-05 의 병). 종류가 없는 항목은
        #: 카탈로그에 오를 수 없으므로 거부한다 — 조용히 버리면 화면은
        #: 그 부품을 쓰는데 시스템에는 없는 상태가 된다.
        declared = []
        for position, entry in enumerate(raw_components):
            if isinstance(entry, dict):
                cid = str(entry.get("component_id") or "").strip()
                kind = str(entry.get("kind") or "").strip()
            else:
                cid, kind = str(entry).strip(), ""
            if not cid:
                continue
            if not kind:
                raise JourneyError(
                    f"features[{position}] ({label or '이름 없음'}): "
                    f"{COMPONENTS_FIELD}[{position}] 에 kind 가 없다 "
                    f"({entry!r}). 부품이 어떤 종류인지는 제품이 안다 — "
                    f"판정 코드가 이름에서 유추하지 않는다")
            declared.append({"component_id": cid, "kind": kind})
        normalized[COMPONENTS_FIELD] = declared
    normalized[PRIMARY_FIELD] = bool(item.get(PRIMARY_FIELD))
    return normalized


def stage_of(entry: dict) -> str:
    """이 feature 는 여정의 어느 단계에 속하나. **제품이 말한 대로.**

    밝히지 않았으면 `STAGE_UNKNOWN` 이다 — 추측하지 않는다.

    ## 왜 문장에서 맞히지 않나 (G0 실측 F-05)

    앞선 판은 `user_task` 와 `acceptance` 를 이어 붙여 어휘 목록의
    부분문자열을 찾았다. 세 가지가 함께 틀렸다.

        어휘가 판정 코드에 있다   목록이 CRM 형이라 집중·타이머·세션이 없다
        부정문을 긍정으로 읽는다   "계정 생성이나 설치 없이" -> 생성(intake)
        처음 걸리는 것이 이긴다    뒤에 더 맞는 단어가 있어도 보지 않는다

    결과: 6개 feature 가 전부 `intake`, `work` 는 빈 채로 집중 타이머 앱의
    **세션 화면이 설계에 존재하지 않았다.** 그리고 아무 말도 나오지 않았다.

    문장에서 맞히는 한 이 셋 중 어느 것도 사라지지 않는다. 그래서 맞히기를
    그만둔다. 제품이 아는 것을 제품이 말하게 한다.
    """
    declared = entry.get(STAGE_FIELD)
    if declared is None:
        return STAGE_UNKNOWN
    #: **틀리게 말한 것과 말하지 않은 것은 다르다.** `"Work"` 같은 오타를
    #: 조용히 `unknown` 으로 삼키면 제품은 말했다고 믿고 설계는 못 들은 채로
    #: 간다 — 그 어긋남이 F-05 의 모양이다. 잘못된 `ui` 값이 `JourneyError`
    #: 를 내는 것과 같이 대한다 (`_normalize`).
    value = str(declared).strip()
    if value not in DECLARABLE_STAGES:
        raise JourneyError(
            f"journey_stage={declared!r} 는 허용되지 않는다. "
            f"가능: {list(DECLARABLE_STAGES)}. 밝히지 않으려면 칸을 두지 "
            f"마라 — 그러면 {STAGE_UNKNOWN!r} 로 남는다")
    return value


def declared_components(features: list) -> list[dict]:
    """제품이 밝힌 부품 전부. **카탈로그에 올릴 것**이다.

    화면에만 싣고 카탈로그에 올리지 않으면 visual 축이 "카탈로그에 없는
    컴포넌트를 쓴다" 로 막는다 — 그리고 그것이 맞다. 시스템 밖에서 부품을
    즉흥으로 만드는 것을 막는 검사이기 때문이다.
    """
    seen: dict[str, dict] = {}
    for position, item in enumerate(features):
        entry = item if isinstance(item, dict) else {}
        for component in _normalize(entry, position).get(COMPONENTS_FIELD, ()):
            seen.setdefault(component["component_id"], component)
    return [dict(value) for value in seen.values()]


def user_journey(features: list) -> tuple[list[dict], list[dict]]:
    """features 집합 → (user_flows, screen_specs).

    화면 수는 **실제로 쓰인 여정 단계의 수**다. feature 가 늘어도 같은
    단계에 떨어지면 화면은 늘지 않는다. 결정적이다 — 순서를 만드는 자리에
    set 순회가 없다 (`STAGE_ORDER` 와 입력 순서만 쓴다).
    """
    if not features:
        raise JourneyError(
            "features 가 비어 있다. 여정은 feature 집합에서 나온다 — "
            "무엇을 만들지 없이 화면을 정할 수 없다")

    entries = [_normalize(item, i) for i, item in enumerate(features)]

    seen: list[str] = []
    for entry in entries:
        if entry["feature_id"] in seen:
            raise JourneyError(
                f"feature_id 중복: {entry['feature_id']!r}. 흐름은 "
                f"feature_ref 로 기능을 가리키므로 식별자가 겹치면 "
                f"어느 기능의 흐름인지 알 수 없다")
        seen.append(entry["feature_id"])

    for entry in entries:
        entry["stage"] = stage_of(entry)

    # 화면이 서는 단계: 항상 있는 entry/overview + user_facing feature 가
    # 실제로 떨어진 단계. supporting feature 는 단계를 **열지 못한다** —
    # 전용 화면이 없다는 선언이기 때문이다.
    occupied = [e["stage"] for e in entries if not e["supporting"]]
    stages = [s for s in STAGE_ORDER if s in ALWAYS_STAGES or s in occupied]
    screen_ids = {stage: _screen_id(stage) for stage in stages}

    # feature 의 효과가 관측되는 화면. supporting feature 의 단계에 화면이
    # 없으면 overview 로 간다 — 효과는 결국 현황에서 드러난다.
    def observed_at(entry: dict) -> str:
        return screen_ids.get(entry["stage"], screen_ids[STAGE_OVERVIEW])

    flows: list[dict] = []
    for entry in entries:
        target = observed_at(entry)
        steps = [screen_ids[STAGE_ENTRY]]
        if target != steps[-1]:
            steps.append(target)
        else:
            # 진입 단계의 feature 도 여정은 확인까지 이어진다.
            steps.append(screen_ids[STAGE_OVERVIEW])
        flows.append({
            "flow_id": f"flow-{slug(entry['feature_id'])}",
            "name": f"{entry['name']} 여정",
            "feature_ref": entry["feature_id"],
            # ProductSpec 이 정한 의도를 그대로 들고 다닌다 — intent 축이
            # 이 값이 feature 와 정확히 같은지 본다.
            "user_task": entry["user_task"],
            "steps": steps,
            "happy_path": True,
        })

    def _spoken(stage: str) -> list[dict]:
        """이 화면의 말을 정하는 feature 들.

        **입력 순서로 고르지 않는다.** 목록을 재배열하는 것만으로 화면의
        주 행동이 바뀌면, 그것은 제품이 정한 것이 아니라 배열이 정한 것이다
        (리뷰 실측: 파일럿 입력을 뒤집자 `jr-work` 의 주 행동이 '집중 세션
        실행' 에서 '완료와 회고' 로 바뀌었다). `feature_id` 는 제품이 붙인
        이름이고 재배열해도 변하지 않으므로 그것으로 정렬한다.

        `supporting` 은 뺀다 — 전용 화면을 만들지 않는다는 선언은 그 화면이
        **무엇을 하는 곳인지 말할 때도** 같이 지킨다. 그 기능의 완료 조건은
        `verifies` 로 여전히 실린다.
        """
        here = [e for e in entries
                if observed_at(e) == screen_ids[stage] and not e["supporting"]]
        #: 제품이 주 행동이라고 말한 것을 앞에 둔다. 말하지 않았으면
        #: `feature_id` 순 — 결정적이되 지어내지 않는다.
        return sorted(here, key=lambda e: (not e.get(PRIMARY_FIELD),
                                           e["feature_id"]))

    def _purpose(stage: str, shape: dict) -> str:
        """화면의 목적 — 제품이 한 말로.

        `_SCREEN_SHAPES` 의 문구는 단계별 상수라 어느 제품이든 같다. 집중
        타이머의 세션 화면이 "넣어 둔 것을 고치고 처리한다" 가 되는 자리가
        그것이다 (F-06). 실린 feature 가 있으면 **그 feature 의 말**을 쓴다.
        """
        spoken = [e["user_task"] for e in _spoken(stage) if e["user_task"]]
        return " / ".join(spoken) if spoken else shape["purpose"]

    def _primary(stage: str, shape: dict) -> str:
        """주 행동 — 제품이 한 말로.

        `저장` · `변경 저장` · `새로고침` 은 여정 단계의 일반 동사이지 이
        제품의 행동이 아니다. 실린 feature 가 있으면 그 이름을 쓴다.
        """
        spoken = _spoken(stage)
        return spoken[0]["name"] if spoken else shape["primary_action"]

    screens: list[dict] = []
    for stage in stages:
        shape = _SCREEN_SHAPES[stage]
        # 항상 있는 화면(entry/overview)은 여정 전체의 것이다 — 모든 기능이
        # 들어오고(entry) 확인한다(overview). 여기를 비워 두면 그 화면은
        # 어느 기능의 것도 아닌 것이 되고, 계획(company/planning)이 그 요구를
        # 주인 없는 것으로 세운다.
        related = [e["feature_id"] for e in entries
                   if observed_at(e) == screen_ids[stage]
                   or stage in ALWAYS_STAGES]
        verifies = [line for e in entries
                    if observed_at(e) == screen_ids[stage]
                    for line in e["acceptance"]]
        screens.append({
            "screen_id": screen_ids[stage],
            "purpose": _purpose(stage, shape),
            "related_features": related,
            # 완료 조건은 효과가 관측되는 화면이 진다. supporting feature 의
            # 조건도 여기 실린다 — 전용 화면이 없다고 확인이 없어지진 않는다.
            "verifies": verifies,
            "layout": shape["layout"],
            #: 시스템 부품 + **제품이 말한 부품.** 말하지 않았으면 시스템
            #: 것만 남는다 — 이 모듈은 부품 이름을 지어내지 않는다.
            "components": list(shape["components"]) + [
                name for name in dict.fromkeys(
                    c["component_id"] for e in _spoken(stage)
                    for c in e.get(COMPONENTS_FIELD, ()))
                if name not in shape["components"]],
            "primary_action": _primary(stage, shape),
            "secondary_actions": list(shape["secondary_actions"]),
            "states": list(shape["states"]),
            "responsive_behavior": shape["responsive_behavior"],
        })
    return flows, screens
