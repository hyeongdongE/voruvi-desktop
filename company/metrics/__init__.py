"""측정과 판정.

출시 뒤의 루프다.

    LAUNCHED -> MEASURING -> MetricsSnapshot -> Decision Gate
             -> ITERATE / PIVOT / SCALE / KILL

새 부서를 세우지 않았다. 측정을 읽고 판정하는 것은 Product + GTM 의 일이고
(`DecisionRecord` 도 원래 그쪽 산출물이다), 여기 있는 것은 그 판단에 쓰이는
**규칙**이다.

이 패키지에는 임계값이 없다. 무엇을 성공이라고 부를지는 제품이
`ProductSpec.success_metrics` 에 스스로 선언한다.
"""

from __future__ import annotations

from .decision import (DECISION_OF, ITERATE, KILL, NEEDS_APPROVAL, OUTCOMES,
                       PIVOT, SCALE, Assessment, Check, UndecidableError,
                       assess, criteria_of, problems)  # noqa: F401

__all__ = [
    "DECISION_OF", "ITERATE", "KILL", "NEEDS_APPROVAL", "OUTCOMES",
    "PIVOT", "SCALE", "Assessment", "Check", "UndecidableError",
    "assess", "criteria_of", "problems",
]
