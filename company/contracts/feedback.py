"""DesignFeedback — Design 이 Product 에게 되돌려 보내는 것.

## 왜 필요한가

디자인을 하다 보면 Product 쪽 결정이 문제로 보일 때가 있다. 가입 절차가
너무 길다든가, 권한 정책이 화면을 불가능하게 만든다든가.

그때 **Design 이 ProductSpec 을 고쳐서는 안 된다.** 고칠 수 있으면 두 판단의
경계가 사라지고, 나중에 누가 무엇을 정했는지 알 수 없게 된다. 비즈니스 규칙은
Product 의 것이다.

그래서 Design 은 고치는 대신 이 Artifact 를 남긴다. 받아서 어떻게 할지는
Product + GTM Lead 가 정한다.

    design_issue           디자인에서 무엇이 문제로 보이는가
    reason                 왜 그렇게 보는가
    affected_requirement   어느 Product 요구사항에 걸리는가
    suggested_change       무엇을 어떻게 바꾸자는 제안인가
    severity               blocker | major | minor

`suggested_change` 는 **제안**이다. 적용은 Product 의 결정이다.
"""

from __future__ import annotations

from .base import Field, Spec, register

ARTIFACT_TYPE = "DesignFeedback"

SEVERITIES = ("blocker", "major", "minor")

SPEC = register(Spec(
    artifact_type=ARTIFACT_TYPE,
    schema_version=1,
    body=(
        Field("design_issue", str),
        Field("reason", str),
        Field("affected_requirement", str),
        Field("suggested_change", str),
        Field("severity", str, choices=SEVERITIES),
    ),
))
