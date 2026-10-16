"""Constraint — Founder 가 못박은 조건.

Artifact 가 아니다. `ProductSpec.constraints` 안에 들어가는 부품이다.

## 왜 칸이 필요한가

G0 파일럿에서 Founder 는 "4~6화면 · 반응형 · empty/error/completed 상태 ·
특정 제품 복제 금지" 를 요구했다. 그것이 **어느 계약에도 담기지 않아**
`inputs.json` 의 `notes` 에만 남았고, 아무도 판정하지 않았다. 설계는 화면
3개를 냈고 게이트는 통과시켰다.

판정하려면 판정할 것이 **하나씩** 있어야 한다. 문장 하나를 여러 조건으로
뭉쳐 적으면 어느 것이 안 지켜졌는지 말할 수 없다.

    constraint_id   무엇을 가리키는가 (설계·구현이 이것을 참조한다)
    statement       무엇을 지켜야 하는가

## 누가 채우나

**사람이 채운다.** `Feature` 와 `SuccessCriterion` 이 그런 것과 같은 이유다 —
무엇을 못박을지는 제품을 세우는 사람의 결정이고, 하네스가 대신 정하면 그
결정은 어디서 왔는지 알 수 없는 진리가 된다.
"""

from __future__ import annotations

from .base import Field, RecordSpec

CONSTRAINT = RecordSpec(
    name="Constraint",
    fields=(
        Field("constraint_id", str),
        Field("statement", str),
    ),
)


def constraint(constraint_id: str, statement: str) -> dict:
    """조건 하나. 계약을 지키는 모양으로 만들어 준다."""
    return {"constraint_id": constraint_id, "statement": statement}
