"""테스트가 함께 쓰는 Company Artifact 본문.

## 왜 손으로 적지 않나

Stage C4 부터 `DESIGN_READY` 는 UX 축과 Visual 축을 둘 다 넘어야 한다. 흐름과
화면, 토큰과 컴포넌트, Visual Direction 이 서로 맞물려 있어서 손으로 적으면
게이트 규칙이 바뀔 때마다 fixture 가 조용히 낡는다.

그래서 **진짜 생성기**(`company.design.skills`)로 만든다. 게이트가 보는 것과
fixture 가 만드는 것이 같은 코드에서 나오므로 어긋나지 않는다.
"""

from __future__ import annotations

from company import contracts, freshness
from company.design import lead as design_lead
from company.design import references


def feature(feature_id: str, name: str, user_task: str,
            acceptance: list[str] | None = None,
            insight_ref: str = "i1", journey_stage: str | None = None) -> dict:
    """테스트가 쓰는 Feature 기록 하나.

    Run A 이후 ProductSpec 은 문자열 scope 만으로는 Design Gate 의 intent 축을
    넘지 못한다. 사용자 과업과 완료 조건이 있어야 무엇을 위한 설계인지 알 수
    있기 때문이다.

    `journey_stage` 는 제품이 **자기 단계를 밝히는** 칸이다. 밝히지 않으면
    `journey.stage_of()` 는 추측하지 않고 `unknown` 을 돌려준다 (G0 실측
    F-05 — 어휘로 맞히던 판이 6개 feature 를 전부 intake 로 보냈다). 계약이
    아직 선언하지 않은 선택 칸이라 payload 에 직접 얹는다.
    """
    record = contracts.feature(
        feature_id, name, user_task, insight_ref,
        acceptance or [f"{name} 가 동작한다"])
    if journey_stage is not None:
        record["journey_stage"] = journey_stage
    return record


def insight_for(features: list[dict]) -> list[dict]:
    """features 가 참조하는 Insight. 테스트에서는 하나면 충분하다."""
    refs = sorted({str(item["insight_ref"]) for item in features})
    return [contracts.insight(ref, f"{ref} 관측 묶음", ["관측 1건"]) for ref in refs]


def product_body(features: list[dict], **overrides) -> dict:
    """features 와 어긋나지 않는 ProductSpec 본문."""
    body = dict(
        problem="p",
        scope=[str(item["name"]) for item in features],
        acceptance_criteria=[
            str(line) for item in features for line in item["acceptance"]
        ],
        non_goals=["범위 밖"],
        features=[dict(item) for item in features],
        insights=insight_for(features),
    )
    body.update(overrides)
    return body


def design_body(features: list,
                extra_constraints: list[str] | None = None) -> dict:
    """주어진 MVP Feature 들을 통과하는 DesignSpec 본문.

    `DesignLead.draft()` 와 **같은 생성 경로**(`design_lead.compose_body`)를
    그대로 부른다. 조각을 따로 조립하면 fixture 만 통과하고 실제 산출물은
    막히는 일이 생긴다 — 화면이 여정(journey) 기반으로 바뀐 뒤로는 조립
    순서가 아니라 함수 하나가 그 경로다.
    """
    body = design_lead.compose_body(
        list(features), references.interpret(None))
    body["constraints"] = body["constraints"] + list(extra_constraints or [])
    return body


def engineering_lineage(company, project_id: int) -> dict:
    """현재 ProductSpec / DesignSpec 을 가리키는 EngineeringResult lineage 칸.

    freshness 게이트가 붙은 뒤로 RELEASE_READY / LAUNCHED 를 정직하게
    통과하려면 fixture 결과도 어느 명세에서 나왔는지 밝혀야 한다. 지문은
    게이트와 같은 계산(`company.freshness.request_fingerprint`)으로 만든다 —
    fixture 만의 계산을 두면 게이트 규칙이 바뀔 때 fixture 가 조용히 낡는다.

    명세가 아직 없으면 빈 dict 를 돌려준다. 그런 결과는 출처 없는 결과이고,
    게이트가 그것을 막는지는 테스트가 따로 본다.
    """
    product = company.artifact(project_id, contracts.PRODUCT_SPEC)
    design = company.artifact(project_id, contracts.DESIGN_SPEC)
    if product is None or design is None:
        return {}
    sources = [product["artifact_id"], design["artifact_id"]]
    return {
        "source_artifacts": sources,
        "request_ref": freshness.request_fingerprint(sources),
    }
