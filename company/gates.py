"""Company Gate — 상태를 넘어가도 되는지 판정한다.

게이트가 보는 것은 일곱이다. `_judge` 가 이 순서로 본다.

    1. 지금 상태에서 그 상태로 가는 길이 있는가        (state.can)
    2. 그 상태가 요구하는 Artifact 가 있는가            (REQUIRED)
    3. 그 Artifact 들이 계약을 지키는가                 (contracts.problems)
    4. 적힌 근거가 실제로 뒷받침되는가                  (SUFFICIENCY)
    5. 그 상태 고유의 품질 기준을 넘는가                (QUALITY)
    6. 그 결과가 현재 명세에서 나온 것인가              (FRESHNESS)
    7. 사람 승인이 필요한 전이면 승인이 있는가          (APPROVAL_REQUIRED)

넷째는 Stage C3 에서 붙었다. 계약(3)은 모양을 보고, 충분성(4)은 내용을 본다.
모양만 보면 근거 칸이 비어 있고 confidence 만 0.95 인 기록이 통과한다.
그런 것이 통과하면 게이트는 자기 서명이다. 자세한 규칙은
`company/evidence.py` 에 있다.

다섯째는 Stage C4 에서 붙었다. 상태마다 넘어야 할 기준이 다르기 때문이다 —
`DESIGN_READY` 는 UX 축과 Visual 축을 **둘 다** 넘어야 한다. 판정 규칙은
그 부서 쪽(`company/design/quality.py`)에 두고 여기서는 부르기만 한다.
게이트가 부서마다의 기준을 다 알고 있으면 부서가 늘 때마다 게이트가 커진다.

여섯째는 명세가 개정된 뒤에 붙었다. Artifact 가 있는가만 보면 개정 전 결과
하나로 상태가 유지된다 - Project 3 이 그랬다. 규칙은 `company/freshness.py` 에
있고 여기서는 어느 전이에 거는지만 안다 (FRESHNESS).

일곱째는 Stage C6 에서 붙었다. 되돌리기 어렵거나 돈이 드는 전이 - 출시,
스케일 투자, 대규모 피벗, 사업 중단 - 는 사람이 승인해야 넘어간다.
게이트를 통과했다는 것과 해도 된다는 것은 다르다.

## 무엇을 보지 않는가

Agent 의 자기평가와 LLM confidence 는 **보지 않는다.** 만드는 쪽이 스스로
"잘 됐다"고 말하면 그것은 게이트가 아니라 자기 서명이다. 여기서 보는 것은
저장소에 실제로 존재하는 것뿐이다.

## 왜 저장된 Artifact 를 다시 검증하나

`Orchestrator.save_artifact()` 가 이미 계약을 확인했다. 그래도 여기서 다시
본다 — **게이트는 저장소를 신뢰하지 않는다.** 손으로 넣은 행, 예전 스키마로
남은 행, 마이그레이션이 반쯤 된 행이 통과하면 게이트가 있으나 마나가 된다.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from . import approvals, contracts, db, evidence, freshness, state
from .design import critic as design_critic
from .design import quality as design_quality
from .metrics import decision as metrics_decision
from .product import lineage as product_lineage

#: 목표 상태 -> 그 상태로 넘어가기 위해 있어야 하는 Artifact
#:
#: 없는 상태는 요구 Artifact 가 없다는 뜻이다 (예: LAUNCHED). 상태를 넘기는
#: 것 자체가 일이 아니라, 일의 결과가 남아 있어야 넘어간다는 것이 규칙이다.
REQUIRED: dict[str, tuple[str, ...]] = {
    state.DISCOVERY: (),
    state.VALIDATION: (contracts.OPPORTUNITY_BRIEF,),
    state.PRODUCT_READY: (contracts.VALIDATION_REPORT, contracts.PRODUCT_SPEC),
    state.DESIGNING: (contracts.PRODUCT_SPEC,),
    # DesignSpec 만으로는 기능이 빠졌는지 알 수 없다. 대조할 ProductSpec 이 필요하다.
    state.DESIGN_READY: (contracts.PRODUCT_SPEC, contracts.DESIGN_SPEC),
    state.BUILDING: (contracts.DESIGN_SPEC,),
    state.BUILD_READY: (contracts.ENGINEERING_RESULT,),
    state.RELEASE_READY: (contracts.ENGINEERING_RESULT,),
    state.LAUNCHED: (),
    state.MEASURING: (),
    state.ITERATING: (contracts.METRICS_SNAPSHOT, contracts.DECISION_RECORD),
    state.SCALE: (contracts.METRICS_SNAPSHOT, contracts.DECISION_RECORD),
    # 되돌리거나 접는 것도 근거가 있어야 한다. 근거 없는 중단은 기록이 아니다.
    state.PIVOT: (contracts.DECISION_RECORD,),
    #: 실험은 셋 위에 선다 — 검증 결과, 그 위의 판정, 그리고 헌장.
    state.EXPERIMENT: (contracts.VALIDATION_REPORT,
                       contracts.DECISION_RECORD,
                       contracts.EXPERIMENT_CHARTER),
    state.KILLED: (contracts.DECISION_RECORD,),
}


#: 목표 상태 -> 내용까지 봐야 하는 검사. Artifact 가 있고 계약을 지킨
#: 뒤에도 여기서 한 번 더 걸린다.
#:
#: (artifact_type, 필드 이름, 최소 건수)
SUFFICIENCY: dict[str, tuple[tuple[str, str, int], ...]] = {
    # 제품화 판단은 검증 근거 위에서만 이뤄진다.
    state.PRODUCT_READY: ((contracts.VALIDATION_REPORT, "evidence", 1),),
    # 되돌리거나 접는 것도 근거가 있어야 한다.
    state.PIVOT: ((contracts.DECISION_RECORD, "evidence", 1),),
    state.KILLED: ((contracts.DECISION_RECORD, "evidence", 1),),
    state.ITERATING: ((contracts.DECISION_RECORD, "evidence", 1),),
    state.SCALE: ((contracts.DECISION_RECORD, "evidence", 1),),
}

#: 목표 상태 -> 비어 있으면 안 되는 목록 필드.
#:
#: 계약은 타입만 본다. `acceptance_criteria: []` 는 리스트이므로 계약을
#: 통과하지만, 무엇을 만족해야 끝인지 없는 명세다.
NON_EMPTY: dict[str, tuple[tuple[str, str], ...]] = {
    #: 헌장의 두 칸은 비면 안 된다. 판정자도 같은 것을 보지만, 여기 있어야
    #: 그래프 선언과 런타임이 한 곳에서 맞는다.
    state.EXPERIMENT: (
        (contracts.EXPERIMENT_CHARTER, "known_refutations"),
        (contracts.EXPERIMENT_CHARTER, "behavioural_metrics")),
    state.PRODUCT_READY: ((contracts.PRODUCT_SPEC, "acceptance_criteria"),),
}

#: (출발 상태, 목표 상태) -> 그 전이 고유의 품질 판정.
#: (필요한 artifact_type 들, 판정 함수)
#:
#: 판정 함수는 해당 payload 들을 순서대로 받아 막힌 이유 목록을 돌려준다.
#: 빈 목록이면 통과다. 규칙 자체는 부서 쪽에 있다.
#:
#: 출발 상태까지 보는 이유: 같은 목표 상태라도 어디서 왔느냐에 따라 기준이
#: 다르다. `PIVOT` 은 검증 단계에서 오면 근거만 보면 되지만, 측정 단계에서
#: 오면 숫자와 대조해야 한다.
#:
#: **DESIGN_READY 는 두 눈으로 본다.** 게이트의 축(`design_quality.problems`)은
#: 셀 수 있는 것을 보고, 비평(`design_critic`)은 이 설계가 어느 제품의
#: 것인지를 말하는지 본다.
#:
#: G0 실측(F-07): 진짜 산출물 `DesignSpec-1f1bde5d768f` 를 같은 프로젝트의
#: `ProductSpec-5166bf7f2bbf` 와 함께 잰 값 —
#:
#:     게이트 막는 이유 0건  /  비평 되돌림 3건
#:
#: **세 규칙 중 `ANONYMOUS_RULE` 하나만 건다.** 셋 다 G0 을 막지만
#: `JOURNEY_RULE`·`UNIFORM_RULE` 을 함께 걸면 canonical 회귀가 210건 깨진다
#: (실측 failures=9 errors=201). 모든 feature 가 같은 화면에서 관측되는
#: 설계를 되돌리는데 기존 fixture 대부분이 그 모양이라 **정상 경로를 막는다.**
#: 두 규칙을 걸려면 먼저 그 과잉 발화를 좁혀야 하고, 그것은 이 제안서의
#: 범위가 아니다 (`company/design/critic.py` 의 「이 비평이 지나치게
#: 되돌리는 것」).
def _design_ready_problems(design_spec: dict, product_spec: dict) -> list[str]:
    return (design_quality.problems(design_spec, product_spec)
            + [why for rule, why in design_critic.findings(design_spec)
               if rule == design_critic.ANONYMOUS_RULE])


QUALITY: dict[tuple[str, str], tuple[tuple[str, ...], object]] = {
    (state.DESIGNING, state.DESIGN_READY): (
        (contracts.DESIGN_SPEC, contracts.PRODUCT_SPEC),
        _design_ready_problems,
    ),
}
#: **"더 알아본다" 판정 위에서만, 그 판정이 지금 것일 때만, 한 번만 열린다.**
#:
#: 실측(프로젝트 #5 Lumina): `decide -> MORE_RESEARCH` 는 상태를 VALIDATION 에
#: 두는데 `discover` 는 DISCOVERY 에서만 돈다. 그래서 "더 알아보라" 는 판정을
#: 받고 관측 17건을 모아도 그 조사를 OpportunityBrief 에 반영할 길이 없었다.
#:
#: 세 가지를 본다. 앞의 둘이 없으면 **stale authority** 이고, 셋째가 없으면
#: **authority replay** 다. 둘 다 실측으로 도달했다:
#:
#:   판정만 보면   -> 새 검증 주기에서도 옛 MORE_RESEARCH 가 문을 연다
#:   소산까지 보면 -> 같은 보고서로 두 번 되돌아갈 수 있다 (실제 전이 성공)
#:
#: 셋째 조건은 **권한의 소진**을 구조로 정의한다. 재진입의 효과는 새 조사이므로,
#: 그 조사가 이미 일어났다면 보고서는 지금 조사 위에 선 것이 아니다.
#:
#: 판정 근거는 **artifact id 두 개의 포함 여부**뿐이다 — 문장도, 시각도,
#: 생성 순서도 보지 않는다. 밝히지 않은 예전 기록은 **닫는 쪽**으로 판정한다.
#: `lineage.py` 와 같은 규율 — 판정 코드에 첨자를 두지 않는다.
KILL_DECISION = "kill"
#: 그 값이 실제로 존재하는 판정인지 **불러올 때** 확인한다. 이름이 바뀌면
#: 조용히 문이 열리는 대신 여기서 선다 (독립 리뷰 지적 m7).
assert KILL_DECISION in contracts.decision.DECISIONS, (
    f"{KILL_DECISION!r} 은 DECISIONS 에 없다 — 접기 판정을 못 알아본다")
MORE_RESEARCH_DECISION = "iterate"


def approval_subject(from_state: str, to_state: str) -> str | None:
    """이 간선에 사람 승인이 필요하면 그 사안. 없으면 None.

    **표를 읽는 자리는 여기 하나다.** 두 곳에서 읽으면 규칙이 두 벌이 되고,
    두 벌은 언젠가 어긋난다 (`test_both_judgements_run_the_same_body`).
    """
    return APPROVAL_REQUIRED.get((from_state, to_state))


def authority_of(conn, project_id: int, from_state: str, to_state: str):
    """이 간선의 권한을 이루는 id 들. 하나라도 없으면 None.

    `CONSUMES_APPROVAL` 에 든 간선이면 **사람 승인 줄의 id 가 뒤에 붙는다.**
    게이트와 영수증이 같은 것을 보게 하려고 한 곳에 둔다 — 두 곳이 다른
    권한을 세면 한 번 쓴 권한을 다시 쓰게 된다.
    """
    used_for = CONSUMES.get((from_state, to_state))
    if used_for is None:
        return None
    pair = db.authority_pair(conn, project_id, used_for)
    if pair is None:
        return None
    if (from_state, to_state) in CONSUMES_APPROVAL:
        subject = approval_subject(from_state, to_state)
        token = approvals.latest_approval_token(conn, project_id, subject)
        if token is None:
            return None
        pair = pair + [token]
    return pair


def _experiment_authority_problems(charter: dict, report: dict,
                                   decision_record: dict) -> list[str]:
    """Founder 가 승인한 실험인가. **검증되었는가를 묻지 않는다.**

    이 판정은 `verdict` 를 보지 않는다 — 보면 안 된다. 실험 경로가 존재하는
    이유가 "검증되지 않았다" 이기 때문이다. 대신 묻는 것은 넷이다.

        1. 헌장이 **지금** 보고서와 판정 위에 서 있는가 (id 로만)
        2. 알려진 반증을 옮겨 적었는가 — 못 본 척하는 실험을 막는다
        3. 무엇을 행동으로 잴 것인지 적었는가
        4. 접기로 한 제품을 되살리려는 것이 아닌가

    사람 승인은 이 함수가 보지 않는다. `APPROVAL_REQUIRED` 가 따로 본다 —
    승인과 판정을 한 함수에 섞으면 "승인이 곧 판정" 이 된다.

    권한의 일회성은 `CONSUMES` 가 집행한다. 여기서 다시 세지 않는다.
    """
    now_report = str((report or {}).get("artifact_id") or "")
    now_decision = str((decision_record or {}).get("artifact_id") or "")
    stood_on = [str(item) for item
                in ((charter or {}).get("source_artifacts") or [])]

    if now_report not in stood_on:
        return [
            f"이 헌장은 지금 보고서 위에 서 있지 않다 — 헌장의 출처는 "
            f"{stood_on or '(밝히지 않음)'} 인데 지금 보고서는 {now_report!r} 다. "
            f"실험 권한은 그것을 만든 검증 주기에만 붙는다"
        ]
    if now_decision not in stood_on:
        return [
            f"이 헌장은 지금 판정 위에 서 있지 않다 — 헌장의 출처는 "
            f"{stood_on} 인데 지금 판정은 {now_decision!r} 다"
        ]
    if str((decision_record or {}).get("decision") or "") == KILL_DECISION:
        return [
            "접기로 한 제품이다. 실험 권한으로 되살리지 않는다 — 되살리려면 "
            "그 판정부터 사람이 다시 내려야 한다"
        ]
    #: **비어 있지 않은지가 아니라 무엇이 적혀 있는지를 본다.** 계약이
    #: 항목의 모양을 강제해도 `[{"claim": ""}]` 은 모양을 만족한다 — 두 글자
    #: 더 쓰면 통과하는 문은 문이 아니다 (독립 리뷰 실측 m3).
    if not [line for line in ((charter or {}).get("known_refutations") or [])
            if str((line or {}).get("claim") or "").strip()]:
        return [
            "알려진 반증이 비어 있다. 무엇을 알고도 만드는지 적지 않은 실험은 "
            "실험이 아니다"
        ]
    if not [m for m in ((charter or {}).get("behavioural_metrics") or [])
            if str((m or {}).get("event") or "").strip()
            and str((m or {}).get("success") or "").strip()]:
        return [
            "무엇을 행동으로 잴 것인지 적혀 있지 않다. 재지 않는 실험은 "
            "근거를 만들지 못한다"
        ]
    return []


def _more_research_reentry_problems(decision_record: dict,
                                    report: dict,
                                    brief: dict) -> list[str]:
    made = str((decision_record or {}).get("decision") or "")
    if made != MORE_RESEARCH_DECISION:
        return [
            f"다시 조사하러 돌아가려면 '더 알아본다' 판정이 있어야 한다 — "
            f"지금 DecisionRecord 의 판정은 {made or '(없음)'!r} 다"
        ]

    came_from = [str(item) for item
                 in ((decision_record or {}).get("source_artifacts") or [])]
    now_report = str((report or {}).get("artifact_id") or "")
    if now_report not in came_from:
        return [
            f"그 판정은 지금 보고서에서 나온 것이 아니다 — 판정의 출처는 "
            f"{came_from or '(밝히지 않음)'} 인데 지금 보고서는 {now_report!r} 다. "
            f"다시 알아보려면 지금 보고서 위에서 새로 판정해야 한다"
        ]

    stood_on = [str(item) for item
                in ((report or {}).get("source_artifacts") or [])]
    now_brief = str((brief or {}).get("artifact_id") or "")
    if now_brief not in stood_on:
        return [
            f"이 판정으로는 이미 다시 조사했다 — 보고서가 선 조사는 "
            f"{stood_on or '(밝히지 않음)'} 인데 지금 조사는 {now_brief!r} 다. "
            f"다시 알아보려면 지금 조사 위에서 새로 검증하고 판정해야 한다"
        ]
    return []


#: 명세는 **validated 판정 위에서만** 서고, 자기가 어느 보고서에서 나왔는지
#: 말해야 한다.
#:
#: G0 실측 F-03: `verdict=invalidated` 이고 `decision=pivot` 인 프로젝트가
#: PRODUCT_READY 를 통과했다. 부서(`specify()`)는 올바르게 거부했는데 게이트는
#: 통과시켰다 — `REQUIRED` 는 Artifact 가 있는지만 보고 `SUFFICIENCY` 는 근거가
#: 하나 이상인지만 보기 때문이다. 통과한 명세는 개정 **전**(validated) 보고서로
#: 쓴 것이었고, 어느 보고서에서 나왔는지 적을 칸조차 없었다.
#:
#: `company/freshness.py` 가 적어 둔 문장이 여기에도 그대로 해당한다 —
#: **"낡음이 태어나는 자리에 규칙이 없으면 그 자리가 스스로를 건강하다고
#: 보고한다."** 그 문장은 BUILD_READY 에 대해 쓰였는데, 명세가 태어나는 자리는
#: PRODUCT_READY 다.
#:
#: 규칙 종류는 **정합성**(같은 명세 안의 두 칸이 서로를 반박하지 않는가)과
#: **소산**(이 결과가 어느 입력에서 나왔는가)이다. 새 count/coverage 임계값은
#: 하나도 없다.
#:
#: `gate_problems` 는 `problems` 와 **다르다** — 소산을 밝히지 않은 명세를 막지
#: 않는다. `source_artifacts` 는 G1 에서 생긴 칸이고 그 전 기록에는 없다.
#: 없다는 이유로 막으면 예전 기록 전부를 소급해 무효로 만든다 — 실측치는 제안서
#: ACP-0022 의 영향 범위에 있다. "밝히지 않았다" 는 G0 이 증명한 것이 아니다.
QUALITY[(state.VALIDATION, state.PRODUCT_READY)] = (
    (contracts.PRODUCT_SPEC, contracts.VALIDATION_REPORT),
    product_lineage.gate_problems,
)

#: 다시 조사하러 돌아가는 문. 판정이 열고, 한 번 쓰면 닫힌다.
QUALITY[(state.VALIDATION, state.DISCOVERY)] = (
    (contracts.DECISION_RECORD, contracts.VALIDATION_REPORT,
     contracts.OPPORTUNITY_BRIEF),
    _more_research_reentry_problems,
)

#: **Founder 가 승인한 실험.** verdict 를 보지 않는 유일한 제작 경로다 —
#: 그것이 이 간선의 뜻이고, 그래서 `PRODUCT_READY` 와 이름부터 다르다.
#: 검증되었다는 주장이 아니라 "검증되지 않았음을 알고 만든다" 는 기록 위에 선다.
QUALITY[(state.VALIDATION, state.EXPERIMENT)] = (
    (contracts.EXPERIMENT_CHARTER, contracts.VALIDATION_REPORT,
     contracts.DECISION_RECORD),
    _experiment_authority_problems,
)

#: **되돌아오는 문을 막는다.** 실측: 이 간선에는 QUALITY·FRESHNESS·APPROVAL 이
#: 하나도 걸려 있지 않았다. 그래서 실험 제품이 측정 루프
#: (`LAUNCHED -> MEASURING -> ITERATING`)를 돌아 검증 없이 `PRODUCT_READY` 로
#: 들어올 수 있었다. `VALIDATION -> PRODUCT_READY` 와 **같은 판정**을 건다 —
#: 실험을 거쳤다는 이유로 통과하는 자리를 만들지 않는다.
QUALITY[(state.ITERATING, state.PRODUCT_READY)] = (
    (contracts.PRODUCT_SPEC, contracts.VALIDATION_REPORT),
    product_lineage.gate_problems,
)

#: 출시는 성공 기준 위에서만 이뤄진다. 만드는 것까지는 기준 없이도 된다.
QUALITY[(state.RELEASE_READY, state.LAUNCHED)] = (
    (contracts.PRODUCT_SPEC,),
    metrics_decision.launch_problems,
)

QUALITY.update({
    (state.MEASURING, to_state): (
        (contracts.DECISION_RECORD, contracts.METRICS_SNAPSHOT,
         contracts.PRODUCT_SPEC),
        metrics_decision.problems,
    )
    for to_state in (state.ITERATING, state.SCALE, state.PIVOT, state.KILLED)
})

#: 결과가 **현재 명세에서 나온 것인지**까지 봐야 하는 전이.
#:
#: QUALITY 와 따로 두는 이유: 판정에 payload 만으로는 부족하고, lineage 칸이
#: 없는 예전 EngineeringResult 를 적재 기록(department_runs)으로 되짚으려면
#: conn 이 필요하다. 규칙 자체는 `company/freshness.py` 에 있고 여기는
#: 어느 전이에 거는지만 안다.
#:
#: `BUILDING -> BUILD_READY` 도 여기 있다. 처음에는 없었다 - "만드는 것까지는
#: 낡은 명세로도 된다" 는 이유였다. 그런데 `revalidate()` 가 같은 표를
#: `(entered_from, current)` 로 조회하면서 전제가 뒤집혔다: 키가 없으면
#: **이미 BUILD_READY 를 점유한 프로젝트의 재평가도 freshness 를 건너뛴다.**
#: 그래서 낡은 결과로 들어온 BUILD_READY 가 "지금 다시 봐도 만족한다" 고
#: 말하고, 반드시 freshness 로 막힐 다음 행동(릴리스 준비)을 지시했다.
#: 낡음이 태어나는 자리가 스스로를 건강하다고 보고하면 나머지 표시 층은
#: 아무 소용이 없다. 그래서 낡음은 태어나는 자리에서 막는다.
FRESHNESS: dict[tuple[str, str], object] = {
    (state.BUILDING, state.BUILD_READY): freshness.problems,
    (state.BUILD_READY, state.RELEASE_READY): freshness.problems,
    (state.RELEASE_READY, state.LAUNCHED): freshness.problems,
}

#: freshness 판정이 읽는 Artifact. 순서대로 판정 함수에 넘긴다.
FRESHNESS_NEEDS: tuple[str, ...] = (
    contracts.ENGINEERING_RESULT, contracts.PRODUCT_SPEC, contracts.DESIGN_SPEC,
)

#: (출발 상태, 목표 상태) -> **그 간선을 여는 권한을 이루는 Artifact 들.**
#:
#: 여기 적힌 간선은 같은 권한으로 두 번 지날 수 없다. `transition()` 이 성공한
#: 전이의 권한 id 를 영수증으로 남기고, 게이트가 그 영수증을 본다.
#:
#: 실측(ACP-0026 적용 후): 소진을 "새 조사가 생겼는가" 로 정의했더니 재조사
#: 없이 왕복하면 같은 권한으로 **6회** 지날 수 있었다. 소진은 효과가 아니라
#: **사용**으로 정의해야 한다.
CONSUMES: dict[tuple[str, str], tuple[str, ...]] = {
    (state.VALIDATION, state.DISCOVERY): (
        contracts.DECISION_RECORD, contracts.VALIDATION_REPORT),
    #: 실험 권한도 한 번만 쓴다. 같은 검증 주기로 두 번 실험하지
    #: 못한다 — 다시 하려면 새로 검증하고 새로 승인받아야 한다.
    (state.VALIDATION, state.EXPERIMENT): (
        contracts.EXPERIMENT_CHARTER, contracts.VALIDATION_REPORT),
}

#: 그 권한에서 **한 번 쓰면 끝인** artifact.
#:
#: 쌍 전체만 보면 판정 한 장을 다시 찍는 것으로 새 권한이 된다 — 제약받는
#: 당사자가 `company decide` 한 번으로 문을 다시 연다. 실측: 재검증 없이
#: `decide` 만 8번 다시 불러 **8/8 통과**했고 보고서는 그대로였다.
#: 소진되는 쪽을 단독으로도 막아야 검증을 건너뛰는 문이 실제로 닫힌다.
#: 이 간선은 artifact 뿐 아니라 **사람 승인 한 줄도** 함께 소진한다.
#:
#: 실험 권한은 "이 검증 결과를 보고 Founder 가 내린 결정" 이다. 승인을
#: 소진하지 않으면 그 결정이 프로젝트에 **영구히** 붙어, 새로 검증하고 새
#: 헌장을 써도 사람에게 다시 묻지 않고 문이 열린다. Founder 조건 4·5 가
#: 요구하는 것은 그 반대다.
CONSUMES_APPROVAL: frozenset[tuple[str, str]] = frozenset({
    (state.VALIDATION, state.EXPERIMENT),
})

SPENT_BY: dict[tuple[str, str], str] = {
    (state.VALIDATION, state.DISCOVERY): contracts.VALIDATION_REPORT,
    #: 같은 보고서로는 실험도 한 번뿐이다.
    (state.VALIDATION, state.EXPERIMENT): contracts.VALIDATION_REPORT,
}

#: 들어올 때 **한 번 판정하고 마는** 간선.
#:
#: 이 간선의 품질 조건은 들어온 **뒤에 일부러 거짓이 된다**. 다시 조사하러
#: 돌아간 프로젝트가 실제로 다시 조사하면, 보고서가 선 조사가 옛것이 되기
#: 때문이다. 즉 **시킨 일을 한 것이 낡음의 원인**이 된다.
#:
#: 실측: 정당하게 재진입해 재조사한 프로젝트가 CLI status·`revalidate`·
#: run_report 세 곳에서 모두 "낡음" 으로 떴다.
#:
#: 그래서 **점유 재판정(`revalidate`)에서만** 이 조건을 다시 묻지 않는다.
#: 전이 판정(`evaluate`)은 그대로 엄격하다 — 문을 지나려면 여전히 이 조건을
#: 만족해야 하고, `CONSUMES` 의 일회성 판정도 그대로다. 그리고 빼 주는 것은
#: **그 문을 실제로 통과한 기록이 있을 때뿐**이다
#: (`db.entry_was_authorized`). 기록이 없으면(legacy·위조·비인가) 예전처럼
#: 낡음으로 뜬다.
CONSUMED_AT_ENTRY: frozenset = frozenset({
    (state.VALIDATION, state.DISCOVERY),
    #: 실험 권한도 들어올 때 한 번 쓰고 만다. 넣지 않으면 정당하게 실험에
    #: 들어간 프로젝트가 **들어가자마자** 세 표시 층에서 "낡음" 으로 뜬다 —
    #: ACP-0028 이 없앤 바로 그 상태다 (독립 리뷰 실측).
    (state.VALIDATION, state.EXPERIMENT),
})

#: (출발 상태, 목표 상태) -> 사람이 승인해야 하는 사안.
#:
#: 되돌리기 어렵거나, 돈이 들거나, 밖에 영향을 남기는 전이다. 사안 이름은
#: `company/approvals.py` 한 곳에서만 정의된다 - 제안을 올리는 쪽과 문을 여는
#: 쪽이 각자 문자열을 들고 있으면, 승인이 있는데도 문이 열리지 않는 실패가
#: 생긴다.
APPROVAL_REQUIRED: dict[tuple[str, str], str] = {
    #: **실험 권한은 출시 권한을 포함하지 않는다.**
    #: `RELEASE_READY -> LAUNCHED` 의 승인은 그대로 따로 받는다.
    (state.VALIDATION, state.EXPERIMENT): approvals.PRODUCT_EXPERIMENT,
    (state.RELEASE_READY, state.LAUNCHED): approvals.PRODUCTION_RELEASE,
    (state.MEASURING, state.SCALE): approvals.SCALE_INVESTMENT,
    (state.MEASURING, state.PIVOT): approvals.MAJOR_PIVOT,
    (state.MEASURING, state.KILLED): approvals.SHUT_DOWN,
}

APPROVED = approvals.APPROVED


class GateError(RuntimeError):
    """게이트가 막았다. 메시지에 무엇이 왜 막혔는지 전부 담는다."""


@dataclass
class GateResult:
    ok: bool
    from_state: str
    to_state: str
    reasons: list[str] = field(default_factory=list)
    evidence: dict[str, str] = field(default_factory=dict)

    def report(self) -> str:
        head = "PASS" if self.ok else "BLOCKED"
        lines = [f"[company-gate:{head}] {self.from_state} -> {self.to_state}"]
        for artifact_type, artifact_id in sorted(self.evidence.items()):
            lines.append(f"  - {artifact_type}: {artifact_id}")
        lines.extend(f"  ! {reason}" for reason in self.reasons)
        return "\n".join(lines)


def required_for(to_state: str) -> tuple[str, ...]:
    return REQUIRED.get(to_state, ())


def si_delivery_required(conn: sqlite3.Connection, project_id: int,
                         to_state: str) -> bool:
    """Only SI Projects add delivery predicates to existing final gates."""
    return (to_state in {state.RELEASE_READY, state.LAUNCHED}
            and conn.execute("SELECT 1 FROM projects WHERE id=? AND si_delivery=1",
                             (project_id,)).fetchone() is not None)


def si_planning_required(conn: sqlite3.Connection, project_id: int,
                         to_state: str) -> bool:
    """New SI Projects must pass the existing Gate before design starts."""
    return (to_state in {state.PRODUCT_READY, state.DESIGNING,
                         state.DESIGN_READY, state.BUILDING,
                         state.BUILD_READY, state.RELEASE_READY, state.LAUNCHED}
            and conn.execute(
                "SELECT 1 FROM projects AS p LEFT JOIN project_requests AS r"
                " ON r.project_id=p.id WHERE p.id=? AND p.si_delivery=1"
                " AND COALESCE(r.planning_contract_version,2)>=2", (project_id,)
            ).fetchone() is not None)


def si_harness_required(conn: sqlite3.Connection, project_id: int,
                        to_state: str) -> bool:
    return (si_delivery_required(conn, project_id, to_state)
            or si_planning_required(conn, project_id, to_state))


def _si_planning_reasons(conn: sqlite3.Connection, project_id: int,
                         to_state: str) -> list[str]:
    if not si_planning_required(conn, project_id, to_state):
        return []
    main = next((row[2] for row in conn.execute("PRAGMA database_list")
                 if row[1] == "main"), "")
    if not main:
        return ["PLANNING_NOT_READY: Company DB has no durable root"]
    root = Path(main).resolve().parent.parent
    harness_path = root / "_workspace" / "harness.db"
    from .planning_quality import planning_conditions
    try:
        with sqlite3.connect(f"file:{harness_path}?mode=ro", uri=True) as harness_conn:
            harness_conn.row_factory = sqlite3.Row
            harness_conn.execute("PRAGMA query_only=ON")
            return [f"PLANNING_NOT_READY: {reason}" for reason in
                    planning_conditions(conn, harness_conn, root, project_id)]
    except (OSError, sqlite3.Error, ValueError) as exc:
        return [f"PLANNING_NOT_READY: Harness state unavailable ({exc})"]


def _si_delivery_reasons(conn: sqlite3.Connection, project_id: int,
                         to_state: str) -> list[str]:
    if not si_delivery_required(conn, project_id, to_state):
        return []
    main = next((row[2] for row in conn.execute("PRAGMA database_list")
                 if row[1] == "main"), "")
    if not main:
        return ["DELIVERY_NOT_READY: Company DB has no durable root"]
    root = Path(main).resolve().parent.parent
    harness_path = root / "_workspace" / "harness.db"
    from .delivery_spine import DeliverySpineError, delivery_conditions
    try:
        with sqlite3.connect(f"file:{harness_path}?mode=ro", uri=True) as harness_conn:
            harness_conn.row_factory = sqlite3.Row
            harness_conn.execute("PRAGMA query_only=ON")
            return [f"DELIVERY_NOT_READY: {reason}" for reason in
                    delivery_conditions(conn, harness_conn, root, project_id)]
    except (OSError, sqlite3.Error, ValueError, DeliverySpineError) as exc:
        return [f"DELIVERY_NOT_READY: Harness state unavailable ({exc})"]


def evaluate(
    conn: sqlite3.Connection, project_id: int, to_state: str
) -> GateResult:
    """넘어가도 되는지 판정한다. 부작용 없음 — 기록도 상태 변경도 하지 않는다."""
    project = conn.execute(
        "SELECT * FROM projects WHERE id = ?", (project_id,)
    ).fetchone()
    if project is None:
        return GateResult(False, "?", to_state, [f"project {project_id} 없음"])

    from_state = project["state"]
    result = GateResult(ok=True, from_state=from_state, to_state=to_state)

    # 1. 전이가 허용되는가. 재평가(revalidate)에는 없는 검사다 — 이미 점유
    #    중인 상태에는 갈 길이 있는지 물을 이유가 없다.
    try:
        state.check(from_state, to_state)
    except state.TransitionError as exc:
        result.ok = False
        result.reasons.append(str(exc))
        # 갈 수 없는 곳이면 무엇이 더 필요한지 따질 이유가 없다.
        return result

    _judge(conn, project_id, from_state, to_state, result)
    return result


def revalidate(conn: sqlite3.Connection, project_id: int) -> GateResult:
    """지금 **점유 중인** 상태가 아직 자기 진입 조건을 만족하는지 판정한다.

    게이트는 `transition()` 시점에만 소비된다. 그 뒤 명세가 개정되면 라벨은
    그대로인데 진입 조건은 더 이상 만족되지 않을 수 있다 — Project 3 의
    `RELEASE_READY` 가 정확히 그 모양이었다. 출시는 다음 게이트가 막지만,
    **라벨을 읽는 사람은 그 사실을 알 방법이 없었다.**

    상태를 되돌리지 않는다. 여기서 하는 일은 판정을 말하는 것뿐이고,
    강등 경로는 만들지 않는다 (개정 경로는 그대로 `ITERATING` 이다).
    전이 허용 검사(`state.check`)만 빼고 판정 규칙은 `evaluate()` 와 **같은
    코드**(`_judge`)를 쓴다 — 규칙을 복제하면 두 판정이 언젠가 어긋난다.
    """
    project = conn.execute(
        "SELECT * FROM projects WHERE id = ?", (project_id,)
    ).fetchone()
    if project is None:
        return GateResult(False, "?", "?", [f"project {project_id} 없음"])

    current = project["state"]
    # QUALITY / APPROVAL_REQUIRED 는 (출발, 목표) 로 키잉된다. 지금 상태로
    # 들어올 때의 출발 상태가 그 키의 앞자리다. 이력이 없으면(IDEA 초기)
    # None 이고, 그 키들은 걸리지 않는다.
    entered_from = _entered_from(conn, project_id, current)
    result = GateResult(ok=True, from_state=entered_from or "?",
                        to_state=current)
    _judge(conn, project_id, entered_from, current, result,
           occupying=True)
    return result


def _entered_from(conn: sqlite3.Connection, project_id: int,
                  current: str) -> str | None:
    """지금 상태로 들어온 마지막 전이의 출발 상태. 없으면 None.

    프로젝트 생성 기록은 `from_state` 가 비어 있다 — 그때는 출발 상태가
    없는 것이 사실이므로 지어내지 않는다.
    """
    row = conn.execute(
        "SELECT from_state FROM project_transitions"
        " WHERE project_id = ? AND to_state = ? ORDER BY id DESC LIMIT 1",
        (project_id, current),
    ).fetchone()
    if row is None or not row["from_state"]:
        return None
    return str(row["from_state"])


def _judge(
    conn: sqlite3.Connection,
    project_id: int,
    from_state: str | None,
    to_state: str,
    result: GateResult,
    occupying: bool = False,
) -> None:
    """`to_state` 가 요구하는 것을 전부 본다. `result` 에 판정을 적는다.

    `evaluate()`(전이) 와 `revalidate()`(점유) 가 이 함수 하나를 공유한다.
    전이 허용 검사만 부르는 쪽에 있다. 부작용은 없다 — 읽기만 한다.

    `from_state` 가 None 이면 (출발, 목표) 로 키잉된 검사(QUALITY /
    FRESHNESS / APPROVAL_REQUIRED)는 걸리지 않는다.
    """
    payloads: dict[str, dict] = {}

    si_planning_project = conn.execute(
        "SELECT 1 FROM projects AS p JOIN project_requests AS r"
        " ON r.project_id=p.id WHERE p.id=? AND p.si_delivery=1"
        " AND r.planning_contract_version>=2", (project_id,),
    ).fetchone() is not None
    # An SI client's authenticated request and independently reviewed Plan
    # are the validation input.  The older startup/market-validation artifact
    # path remains mandatory for non-SI projects; fabricating market research
    # for an SI delivery would be weaker than the exact Planning Gate below.
    required_artifacts = (
        () if si_planning_project and to_state == state.VALIDATION else
        (contracts.PRODUCT_SPEC,) if si_planning_project and
        to_state == state.PRODUCT_READY else required_for(to_state)
    )
    if si_planning_project and to_state == state.VALIDATION:
        from .delivery_spine import DeliverySpineError, project_request
        try:
            project_request(conn, project_id)
        except DeliverySpineError as exc:
            result.ok = False
            result.reasons.append(f"PROJECT_REQUEST_INVALID: {exc}")

    for artifact_type in required_artifacts:
        row = conn.execute(
            "SELECT * FROM artifacts"
            " WHERE project_id = ? AND artifact_type = ?"
            " ORDER BY id DESC LIMIT 1",
            (project_id, artifact_type),
        ).fetchone()

        # 2. 요구 Artifact 가 있는가
        if row is None:
            result.ok = False
            result.reasons.append(f"{to_state} 로 가려면 {artifact_type} 이 필요하다")
            continue

        # 3. 계약을 지키는가
        try:
            payload = json.loads(row["payload"])
        except (json.JSONDecodeError, ValueError) as exc:
            result.ok = False
            result.reasons.append(f"{artifact_type}: payload 를 읽을 수 없다 ({exc})")
            continue

        problems = contracts.problems(payload)
        if problems:
            result.ok = False
            result.reasons.extend(f"{artifact_type}: {p}" for p in problems)
            continue

        result.evidence[artifact_type] = row["artifact_id"]
        payloads[artifact_type] = payload

    # 4. 적힌 근거가 실제로 뒷받침되는가
    sufficiency = (() if si_planning_project and
                   to_state == state.PRODUCT_READY else
                   SUFFICIENCY.get(to_state, ()))
    for artifact_type, field_name, minimum in sufficiency:
        payload = payloads.get(artifact_type)
        if payload is None:
            continue  # 앞 단계에서 이미 막혔다
        found = evidence.problems(
            payload.get(field_name), f"{artifact_type}.{field_name}", minimum
        )
        if found:
            result.ok = False
            result.reasons.extend(found)

    for artifact_type, field_name in NON_EMPTY.get(to_state, ()):
        payload = payloads.get(artifact_type)
        if payload is None:
            continue
        if not payload.get(field_name):
            result.ok = False
            result.reasons.append(
                f"{artifact_type}.{field_name} 이 비어 있다"
            )

    #: **들어올 때 한 번 쓰고 마는 조건**은 점유 재판정에서 묻지 않는다.
    #: 빼 주는 것은 그 문을 실제로 통과한 기록이 있을 때뿐이다 — 기록이
    #: 없으면(legacy·위조·비인가) 예전처럼 낡음으로 뜬다.
    #:
    #: 전이 판정은 `occupying=False` 로 부르므로 이 면제가 걸리지 않는다.
    spent_at_entry = (
        occupying
        and (from_state, to_state) in CONSUMED_AT_ENTRY
        and db.entry_was_authorized(conn, project_id, from_state, to_state)
    )

    # 5. 그 전이 고유의 품질 기준
    needed, judge = QUALITY.get((from_state, to_state), ((), None))
    if (si_planning_project and from_state == state.VALIDATION and
            to_state == state.PRODUCT_READY):
        needed, judge = (), None
    if spent_at_entry:
        judge = None
    if judge is not None:
        missing = [name for name in needed if name not in payloads]
        for artifact_type in missing:
            payload, why = _load(conn, project_id, artifact_type)
            if payload is None:
                result.ok = False
                result.reasons.append(why)
            else:
                payloads[artifact_type] = payload
        if all(name in payloads for name in needed):
            found = judge(*(payloads[name] for name in needed))
            if found:
                result.ok = False
                result.reasons.extend(found)

    # 5b. 결과가 현재 명세에서 나왔는가. 규칙은 company/freshness.py 에 있다.
    judge = FRESHNESS.get((from_state, to_state))
    if judge is not None:
        for artifact_type in FRESHNESS_NEEDS:
            if artifact_type in payloads:
                continue
            payload, why = _load(conn, project_id, artifact_type)
            if payload is None:
                result.ok = False
                result.reasons.append(why)
            else:
                payloads[artifact_type] = payload
        if all(name in payloads for name in FRESHNESS_NEEDS):
            found = judge(conn, project_id,
                          *(payloads[name] for name in FRESHNESS_NEEDS))
            if found:
                result.ok = False
                result.reasons.extend(found)

    # 5c. 그 권한을 이미 썼는가. **한 번 쓴 권한은 다시 쓰지 못한다.**
    #:
    #: 점유 재판정에서는 묻지 않는다. 정당하게 들어온 프로젝트에는 그
    #: 영수증이 **반드시** 있기 때문이다 — 다시 물으면 "제대로 들어왔다" 가
    #: 곧 "낡았다" 가 된다. 문을 지키는 것은 `evaluate` 쪽 호출이다.
    used_for = None if spent_at_entry else CONSUMES.get((from_state, to_state))
    if used_for is not None:
        pair = authority_of(conn, project_id, from_state, to_state)
        spent_by = SPENT_BY.get((from_state, to_state))
        if pair is not None:
            if db.authority_used(conn, project_id, from_state, to_state, pair):
                result.ok = False
                result.reasons.append(
                    f"이 권한은 이미 썼다 — {list(used_for)} = {pair} 로 이 "
                    f"간선을 이미 지났다. 다시 가려면 새로 검증하고 새로 "
                    f"판정해야 한다")
            elif spent_by is not None and db.authority_component_used(
                    conn, project_id, from_state, to_state,
                    pair[used_for.index(spent_by)]):
                result.ok = False
                result.reasons.append(
                    f"이 {spent_by} 로는 이 간선을 이미 지났다 — 판정만 다시 "
                    f"찍어서는 다시 갈 수 없다. 새로 검증해야 한다")
            #: 승인 줄도 성분이다. 새 검증 주기에 **옛 승인**을 들고 오면
            #: 여기서 선다 — 사람에게 다시 물어야 한다.
            elif ((from_state, to_state) in CONSUMES_APPROVAL
                    and db.authority_component_used(
                        conn, project_id, from_state, to_state, pair[-1])):
                result.ok = False
                result.reasons.append(
                    "이 사람 승인으로는 이 간선을 이미 지났다 — 승인 한 줄은 "
                    "한 번만 쓰인다. 새 검증 주기에는 새 승인이 필요하다")

    # 6. 사람 승인
    subject = approval_subject(from_state, to_state)
    if subject is not None and not approvals.is_approved(conn, project_id, subject):
        result.ok = False
        result.reasons.append(
            f"사람 승인이 필요하다: {subject!r}. 승인 없이 넘어가지 않는다"
        )

    # SI delivery is another conjunct of the *existing* Company Gate.  The
    # projection in delivery_spine never grants a transition by itself.
    delivery_reasons = _si_delivery_reasons(conn, project_id, to_state)
    if delivery_reasons:
        result.ok = False
        result.reasons.extend(delivery_reasons)
    planning_reasons = _si_planning_reasons(conn, project_id, to_state)
    if si_planning_required(conn, project_id, to_state) and to_state in {
            state.DESIGN_READY, state.BUILDING, state.BUILD_READY,
            state.RELEASE_READY, state.LAUNCHED}:
        design = payloads.get(contracts.DESIGN_SPEC)
        product = payloads.get(contracts.PRODUCT_SPEC)
        if product is None:
            product, _ = _load(conn, project_id, contracts.PRODUCT_SPEC)
        if design is None:
            design, _ = _load(conn, project_id, contracts.DESIGN_SPEC)
        if (product is None or design is None or
                design.get("product_spec_artifact_id") != product.get("artifact_id")):
            planning_reasons.append("DESIGN_PLAN_VERSION_MISMATCH")
    if planning_reasons:
        result.ok = False
        result.reasons.extend(planning_reasons)


def _load(conn: sqlite3.Connection, project_id: int,
          artifact_type: str) -> tuple[dict | None, str]:
    """게이트가 추가로 봐야 하는 Artifact 를 읽는다. 계약도 함께 본다."""
    row = conn.execute(
        "SELECT * FROM artifacts"
        " WHERE project_id = ? AND artifact_type = ?"
        " ORDER BY id DESC LIMIT 1",
        (project_id, artifact_type),
    ).fetchone()
    if row is None:
        return None, f"판정에 {artifact_type} 이 필요하다"
    try:
        payload = json.loads(row["payload"])
    except (json.JSONDecodeError, ValueError) as exc:
        return None, f"{artifact_type}: payload 를 읽을 수 없다 ({exc})"
    found = contracts.problems(payload)
    if found:
        return None, f"{artifact_type}: {found[0]}"
    return payload, ""
