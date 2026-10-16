"""ExperimentCharter — **검증되지 않았음을 알고 만든다** 는 기록.

## 이것이 뜻하지 않는 것

"이 제품은 검증되었다" 가 아니다. `ValidationReport` 의 판정은 이 계약이
읽기만 하고 **바꾸지 않는다.** Charter 가 있다고 `invalidated` 가
`validated` 가 되지 않는다.

뜻하는 것은 하나다 —

    검증되지 않았음을 알지만, 실제 제품을 만들어 시장에서
    추가 근거를 얻는 것을 Founder 가 승인했다.

## 왜 근거가 아닌가

Charter 는 `company/evidence.py` 의 근거 충분성 계산에도, `_weigh` 의
저울에도 들어가지 않는다. 사람의 승인은 관측이 아니다. 승인 한 줄이
supports 를 늘리면 그때부터 승인은 검증을 대체하는 장치가 된다.

## 왜 이 칸들인가

    unvalidated_hypothesis  무엇이 아직 검증되지 않았는가
    known_refutations       알려진 반증. **지우지 않고 옮겨 적는다**
    behavioural_metrics     무엇을 실제 행동으로 잴 것인가. 의향이 아니라 행동
    distribution            어디로 내보내는가
    exit_conditions         언제 끝내고 무엇으로 재판정하는가
    source_artifacts        이 권한이 선 ValidationReport / DecisionRecord id

`source_artifacts` 가 이 계약의 핵심이다. 권한은 **지금 이 검증 주기**에
귀속된다 — 다음 주기의 보고서가 생기면 그 권한은 더 이상 이 Charter 의
것이 아니다 (`company/gates.py` 의 `CONSUMES` 가 그것을 집행한다).
"""

from __future__ import annotations

from .base import Field, RecordSpec, Spec, register

ARTIFACT_TYPE = "ExperimentCharter"

#: 반증 한 줄. 모양을 주어 `[""]` 을 막는다. 다만 모양만으로는
#: `[{"claim": ""}]` 을 막지 못한다 — **내용이 비었는지는 게이트가 본다**
#: (`company/gates.py` 의 `_experiment_authority_problems`).
REFUTATION = RecordSpec(
    name="known_refutation",
    fields=(Field("claim", str),),
)

#: 무엇을 행동으로 잴 것인가. `event` 는 기계가 세는 이름이고,
#: `success` 는 사람이 읽는 기준이다. 둘 다 없으면 측정 계획이 아니다.
METRIC = RecordSpec(
    name="behavioural_metric",
    fields=(
        Field("event", str),
        Field("what", str),
        Field("success", str),
    ),
)

SPEC = register(Spec(
    artifact_type=ARTIFACT_TYPE,
    schema_version=1,
    body=(
        Field("unvalidated_hypothesis", str),
        #: 반증을 **옮겨 적는다.** 비워 두는 것을 계약이 막는다.
        Field("known_refutations", list, items=REFUTATION),
        Field("behavioural_metrics", list, items=METRIC),
        Field("distribution", str),
        Field("exit_conditions", str),
        #: 이 권한이 선 자리. 게이트가 id 로만 판정한다.
        Field("source_artifacts", list),
    ),
))
