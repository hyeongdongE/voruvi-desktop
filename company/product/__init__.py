"""Product + GTM 부서.

상시로 서 있는 것은 `lead.ProductGTMLead` 하나다. 시장·경쟁·고객·가격·유통
같은 전문 기능은 Agent 가 아니라 `skills.ResearchSkill` 로 붙였다 뗀다.

밖으로 나가는 일(고객 연락·게시·지출)은 `proposals` 로 제안만 만든다.
이 패키지에 실행 함수는 없다.
"""

from __future__ import annotations

from . import proposals, skills
from .lead import (CONTINUE, KILL, MORE_RESEARCH, OUTCOMES, PIVOT,
                   LeadError, ProductGTMLead)

__all__ = [
    "CONTINUE", "KILL", "MORE_RESEARCH", "OUTCOMES", "PIVOT",
    "LeadError", "ProductGTMLead", "proposals", "skills",
]
