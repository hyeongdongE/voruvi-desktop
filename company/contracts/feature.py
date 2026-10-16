"""Feature — 무엇을 만들기로 했는가.

Artifact 가 아니다. `ProductSpec.features` 안에 들어가는 부품이다.

## 왜 문자열이 아닌가

Run A 의 `scope` 는 문자열 목록이었고, 거기 들어간 것은 관측 문장이었다.
문자열은 무엇이든 담을 수 있어서 **관측과 결정을 구분하지 못한다.** 칸을
나눠 두면 빠진 것이 보인다 - 사용자가 무엇을 하려는지(`user_task`)가 없는
항목은 기능이 아니다.

    feature_id    Design 이 흐름을 여기에 건다 (flow.feature_ref)
    name          사람이 붙인 이름
    user_task     사용자가 이 기능으로 무엇을 하려는가. **의도가 여기 산다**
    insight_ref   어느 Insight 위에서 결정했나 (company/contracts/insight.py)
    acceptance    무엇이 되면 이 기능이 됐다고 부르는가. 비면 완료 판정이 없다
    ui            (선택) user_facing / supporting. **의미적 의도까지만** 적는다.
                  Page/Dialog/Sheet 같은 실제 surface 는 Product 가 정하지
                  않는다 — Design 이 사용자 여정을 보고 정한다
                  (company/design/journey.py). supporting 은 "사용자가 직접
                  마주하는 자리가 없어도 된다" 는 선언이고, 그 효과는 다른
                  화면에서 관측된다.

## 누가 채우나

**사람이 채운다.** 부서는 Insight 까지 만들고 멈춘다. 무엇을 만들지는 제품을
세우는 사람의 결정이고, 하네스가 대신 정하면 그 결정은 어디서 왔는지 알 수
없는 진리가 된다 - `SuccessCriterion` 과 같은 이유다.
"""

from __future__ import annotations

from .base import Field, RecordSpec

#: Product 가 UI 에 대해 말할 수 있는 전부. surface 명칭(screen/dialog/...)은
#: 여기 없다 — 그것은 Design 의 결정이다.
UI_CHOICES = ("user_facing", "supporting")

FEATURE = RecordSpec(
    name="Feature",
    fields=(
        Field("feature_id", str),
        Field("name", str),
        Field("user_task", str),
        Field("insight_ref", str),
        Field("acceptance", list),
        # 나중에 붙은 선택 필드 — ui 칸이 없는 예전 기록도 그대로 통과한다.
        Field("ui", str, choices=UI_CHOICES, required=False),
    ),
)


def feature(feature_id: str, name: str, user_task: str, insight_ref: str,
            acceptance: list[str], ui: str | None = None) -> dict:
    """기능 하나. 계약을 지키는 모양으로 만들어 준다."""
    record = {
        "feature_id": feature_id,
        "name": name,
        "user_task": user_task,
        "insight_ref": insight_ref,
        "acceptance": list(acceptance),
    }
    if ui is not None:
        record["ui"] = ui
    return record
