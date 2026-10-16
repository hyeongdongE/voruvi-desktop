"""ProductSpec — 무엇을 만들 것인가.

`non_goals` 가 필수인 것은 의도다. 만들지 않을 것을 적지 않은 명세는 범위가
없는 명세이고, 범위가 없으면 완료 판정도 없다.

schema_version 2 에서 GTM 쪽 칸이 **선택 필드로** 붙었다. 선택으로 둔 이유는
Engineering 이 쓰는 부분(problem, acceptance_criteria)과 GTM 이 쓰는 부분이
서로를 막지 않게 하기 위해서다. Product + GTM Lead 는 전부 채운다.

`acceptance_criteria` 가 비어 있어도 계약은 통과한다 — 타입은 맞기 때문이다.
비어 있으면 안 된다는 것은 내용에 대한 판단이므로 `company/evidence.py` 와
Gate 가 본다.

Run A 감사 뒤 `features` / `insights` / `resolves_feedback` 가 **선택 필드로**
붙었다. `scope` 문자열만으로는 관측과 결정을 구분할 수 없다는 것이 실측으로
드러났기 때문이다 (`company/contracts/feature.py` 의 설명).

**이때 schema_version 을 올리지 않았다.** 계약 검사는 판번호가 다르면 거부하는데
(`base.py`), 올리면 Run A 에 저장된 v3 ProductSpec 이 그 순간 계약 위반이 되고
게이트가 지난 기록을 읽지 못하게 된다. 칸이 **넓어지기만** 했으므로 예전 기록은
그대로 유효하다 - `required=False` 가 있는 이유가 이것이다. 칸의 뜻이 바뀌는
변경이라면 그때는 올려야 한다.

schema_version 3 에서 `success_metrics` 가 문자열 목록에서 **SuccessCriterion
기록**으로 바뀌었다. 출시 뒤 판정(ITERATE / PIVOT / SCALE / KILL)이 이 기준
위에서만 이뤄지기 때문이다. 판정 코드는 숫자를 갖지 않는다 — 무엇을 성공이라고
부를지는 제품이 스스로 정하고, 그 선언은 **측정하기 전에** 여기 적힌다.
"""

from __future__ import annotations

from .base import Field, Spec, register
from .constraint import CONSTRAINT
from .criterion import CRITERION
from .feature import FEATURE
from .insight import INSIGHT

ARTIFACT_TYPE = "ProductSpec"

SPEC = register(Spec(
    artifact_type=ARTIFACT_TYPE,
    schema_version=3,
    body=(
        Field("problem", str),
        Field("scope", list),
        Field("acceptance_criteria", list),
        Field("non_goals", list),
        Field("target_user", str, required=False),
        Field("value_proposition", str, required=False),
        Field("success_metrics", list, required=False, items=CRITERION),
        Field("gtm_plan", dict, required=False),
        # 관측 -> 해석 -> 결정 -> 명세. 아래 둘이 마지막 두 칸이다.
        Field("insights", list, required=False, items=INSIGHT),
        Field("features", list, required=False, items=FEATURE),
        # 이 판이 어떤 DesignFeedback 을 받아 고친 것인지 (artifact_id 목록).
        Field("resolves_feedback", list, required=False),
        # **이 명세가 어느 Artifact 에서 나왔는가.**
        #
        # G0 실측 F-03: `invalidated` 판정과 `pivot` 결정을 가진 프로젝트가
        # PRODUCT_READY 를 통과했다. 통과한 명세는 개정 **전**(validated)
        # 보고서로 쓴 것인데, 어느 보고서에서 나왔는지 적을 칸이 없어 아무도
        # 그 사실을 말할 수 없었다. §6-2 의 신선도 검사는 EngineeringResult
        # 에만 걸려 있고 **명세가 태어나는 자리에는 없었다.**
        Field("source_artifacts", list, required=False),
        # Founder 가 못박은 조건. 담을 자리가 없어 inputs.json 의 notes 에만
        # 있었고 아무도 판정하지 않았다 (F-03 부속).
        Field("constraints", list, required=False, items=CONSTRAINT),
        # New SI Projects carry bounded planning decisions in the existing
        # versioned ProductSpec. Historical ProductSpecs remain readable.
        Field("planning", dict, required=False),
    ),
))
