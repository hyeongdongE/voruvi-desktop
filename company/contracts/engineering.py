"""EngineeringResult — 구현이 실제로 어떤 상태로 끝났나.

Engineering Harness 의 결과를 Company 쪽에서 읽기 위한 **모양**만 정의한다.
실제로 하네스와 값을 주고받는 것은 Engineering Adapter(다음 단계)의 일이고,
여기서는 `harness` 를 import 하지 않는다.

`fingerprint` 를 담는 이유는 하네스와 같다 — 어떤 코드 상태에서 나온
결과인지 못박지 않으면 나중에 그 결과가 무엇을 뜻했는지 알 수 없다.

## lineage 필드 — source_artifacts / request_ref

`source_artifacts` 는 이 결과를 만들 때 **적재(submit) 시점에 실제로 쓴**
ProductSpec / DesignSpec 의 artifact_id 목록이고, `request_ref` 는 그 명세들의
지문(요청 지문)이다. 수집(collect) 시점에는 명세가 이미 개정됐을 수 있으므로,
"지금 최신 명세"가 아니라 적재 기록(`department_runs.note`)에 남은 것을 옮긴다.

## schema_version 을 1 로 유지하는 이유

두 필드는 `required=False` 인 선택 필드다. schema_version 을 2 로 올리면
이미 저장된 EngineeringResult-720de596cf2a(project 3, schema_version 1)가
게이트에서 **계약 위반으로 먼저** 막힌다 — 그러면 그 기록이 낡았다는
freshness 이유가 보이기 전에 스키마 불일치가 판정을 가려 버린다. 예전 기록은
계약을 그대로 통과하되 lineage 칸이 비어 있는 것으로 정직하게 남는다.
"""

from __future__ import annotations

from .base import Field, Spec, register

ARTIFACT_TYPE = "EngineeringResult"

SPEC = register(Spec(
    artifact_type=ARTIFACT_TYPE,
    schema_version=1,
    body=(
        Field("goal_ref", str),
        Field("tasks_completed", int),
        Field("tests_passed", bool),
        Field("fingerprint", str),
        # lineage — 어떤 명세로부터 나온 결과인가. 나중에 추가된 선택 필드라
        # 이미 저장된 예전 기록(칸이 없는 payload)도 그대로 통과해야 한다.
        Field("source_artifacts", list, required=False),
        Field("request_ref", str, required=False),
    ),
))
