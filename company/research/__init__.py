"""Research — **무엇을 알아볼지 정하는 것**도 결정이고, 결정은 기록된다.

## 왜 이 패키지가 생겼나

G0 파일럿에서 `pricing` 과 `distribution` 을 조사하지 않기로 판정했다. 근거는
Founder 필수조건이 "결제 없음" 이고 파일럿이 시장 출시가 아니라는 것이었다.
`sources.json` 의 두 자리를 비웠고 `ResearchSkill` 은 설계대로 출처가
`assumption` 인 Claim 을 남겼다. 그리고 게이트가 막았다 (실측 F-01):

    [company-gate:BLOCKED] VALIDATION -> PRODUCT_READY
      ! ValidationReport.evidence[4] '얼마를 낼 의사가 있는가: 아직 관측된 것이
        없다': 근거가 비어 있다

**게이트는 "조사 안 함(게으름)" 과 "조사 불필요(판단)" 를 구분하지 못했다.**
조사 깊이를 스스로 판단하라는 요구와 정면으로 충돌한다.

빠진 것은 게이트의 규칙이 아니라 **판단이 남을 자리**였다. 그래서 이 패키지는
게이트를 건드리지 않는다 — topic 마다 무엇을 하기로 했는지를 계산하고 기록할 뿐이고,
그 판정을 실제로 소비하는 것은 부서(`company/product/`)다.

## 판정에 제품 지식을 두지 않는다

`company/metrics/decision.py` 에 숫자가 하나도 없는 것과 같은 원칙이다. 여기에
`"pricing"` 같은 topic 이름이 박히면, 그것은 이 저장소의 모든 제품에 적용되는
보편적 진리가 된다. 그런 진리는 없다 — 결제가 핵심인 제품에게 가격 조사는
`kill` 급이고, 결제가 없는 제품에게는 관련이 없다.

그래서 판정은 **두 입력**만 본다.

    impact              이 불확실성이 틀리면 무엇이 무너지는가
    internal_evidence   이미 가진 것으로 답할 수 있는가

topic 이 무엇이고 그것이 어느 impact 인지는 **제품이 말한다**
(`projects/<slug>/research-plan.json`). 이 모듈은 그 선언을 판정으로 옮긴다.
"""

from __future__ import annotations

from .necessity import (
    ASSUME,
    DECISIONS,
    IMPACTS,
    IMPACT_COSMETIC,
    IMPACT_KILL,
    IMPACT_SCOPE,
    RESEARCH,
    SKIP,
    decide,
)
from .plan import (
    PLAN_FIELDS,
    ResearchPlan,
    ResearchPlanError,
    Uncertainty,
    load_plan,
)

__all__ = [
    "ASSUME", "DECISIONS", "IMPACTS", "IMPACT_COSMETIC", "IMPACT_KILL",
    "IMPACT_SCOPE", "RESEARCH", "SKIP", "decide",
    "PLAN_FIELDS", "ResearchPlan", "ResearchPlanError", "Uncertainty",
    "load_plan",
]
