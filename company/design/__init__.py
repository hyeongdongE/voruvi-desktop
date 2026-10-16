"""Design 부서.

상시로 서 있는 것은 `lead.DesignLead` 하나다. UX Researcher / UI Designer /
Interaction Designer 를 각각 세우지 않는다 — 필요성이 실제로 확인되기 전까지
Subagent 를 늘리지 않는다. 전문 능력은 `skills` 의 함수로 붙는다.

Design Gate 는 두 축을 본다: `quality.ux_verdict` 와 `quality.visual_verdict`.
**하나만 통과한 것을 통과라고 부르지 않는다.**

참고처는 `router` 가 작업 종류로 고른다. 모든 곳을 매번 뒤지지 않고, 가져온
것은 `ReferenceDigest` 로 압축해 원문을 버린다. `rules` 는 매번 찾지 않는
내부 기준(WCAG·플랫폼)이고, `implementation` 은 디자인 의도를 무엇으로
만들 수 있는지에 대한 후보다 - 스타일은 거기서 오지 않는다.

Product 쪽 결정에 문제가 보이면 고치지 않고 `DesignFeedback` 으로 되돌려
보낸다. 비즈니스 규칙은 Product 의 것이다.
"""

from __future__ import annotations

from . import (implementation, mcp, motion, quality, references, review,
               router, rules, skills, sources)
from .lead import DesignError, DesignLead

__all__ = [
    "DesignError", "DesignLead",
    "implementation", "mcp", "motion", "quality", "references", "review",
    "router", "rules", "skills", "sources",
]
