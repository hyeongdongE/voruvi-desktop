"""Company Graph — 지금 도는 workflow 를 그림으로 적고, 실제와 같은지 본다.

    definition.py   그림 (Node / Edge / Graph / COMPANY_GRAPH)
    validator.py    그림과 runtime 의 대조 (validate -> Report)

## 이 패키지는 실행하지 않는다

Graph Runtime 이 아니다. 상태를 옮기는 것은 그대로 `Orchestrator.transition()`
이고, 막는 것은 그대로 `company/gates.py` 다. 여기 있는 것은 그 둘을 밖에서
본 그림과, 그림이 낡았는지 알려 주는 검사뿐이다.

    from company.graph import COMPANY_GRAPH, validate

    report = validate(COMPANY_GRAPH)
    print(report.render())

어긋나면 **그림을 고친다.** runtime 이 하는 일이 사실이다.
"""

from __future__ import annotations

from .definition import (COMPANY_GRAPH, DEPARTMENTS, EDGES, NODES, Edge,
                         EdgeKind, Graph, Node, NodeKind)
from .validator import CHECKS, Problem, Report, validate

__all__ = [
    "CHECKS", "COMPANY_GRAPH", "DEPARTMENTS", "EDGES", "NODES",
    "Edge", "EdgeKind", "Graph", "Node", "NodeKind",
    "Problem", "Report", "validate",
]
