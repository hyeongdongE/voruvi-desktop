"""Company Graph Definition — 지금 도는 workflow 를 명시적으로 적은 것.

## 이것은 runtime 이 아니다

여기 있는 것은 **그림**이다. 상태를 바꾸지도, 게이트를 돌리지도, DB 를 읽지도
않는다. 실제로 도는 것은 그대로 `company/state.py` 와 `company/gates.py` 이고,
상태를 옮기는 통로도 그대로 `Orchestrator.transition()` 하나다.

    source of truth   company/state.py + company/gates.py + orchestrator
    이 파일           그것을 밖에서 본 그림 (G0 Snapshot)

## 왜 runtime 을 import 해서 조립하지 않았나

`state.ALLOWED` 를 읽어 그래프를 만들면 그래프는 **언제나** runtime 과 같다.
같다는 것이 보장되는 대신 그 사실이 아무것도 말해 주지 않는다 — 자기를 자기로
검사하는 것이기 때문이다. 그래서 노드 이름도, 전이도, 게이트 이름도 전부 여기
문자열로 다시 적었다. 이 파일과 runtime 이 갈라지면
`company/graph/validator.py` 가 그것을 잡는다. 그것이 이 중복의 값이다.

## 갈라졌을 때 어느 쪽을 고치나

**그래프 쪽을 고친다.** runtime 이 하는 일이 사실이고 이 파일은 그것을 적은
것이다. 그림이 맘에 들지 않는다고 runtime 을 고치는 순간 순서가 뒤집힌다.

## 담는 것

    Node    상태 하나. 누가 일하는가 / 무엇을 만드는가 / 들어가려면 무엇이 필요한가
    Edge    전이 하나. 어떤 종류의 길인가 / 품질 게이트 / 사람 승인
    Graph   위 둘의 묶음과 조회 도구

`Node.requires` 는 "그 상태로 **들어가기 위해** 있어야 하는 Artifact" 다
(`gates.REQUIRED` 와 같은 모양). `Node.produces` 는 "그 상태에 **머무는 동안**
부서가 만드는 Artifact" 이고 부서 코드에서 읽어 적었다 — 어느 상태에서 무엇이
만들어지는지는 게이트에 적혀 있지 않기 때문이다.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

# --------------------------------------------------------------- 어휘


class NodeKind(str, Enum):
    """노드의 성격. 그림을 읽는 사람이 구분해야 하는 것만 나눈다."""

    #: 프로젝트가 시작하는 자리. 그래프에 하나뿐이다.
    START = "start"
    #: 부서가 실제로 일하고 Artifact 가 나오는 자리.
    WORK = "work"
    #: 일이 끝났음을 표시하는 자리. 여기서는 아무것도 만들어지지 않는다.
    CHECKPOINT = "checkpoint"
    #: 측정·판정 뒤 갈라져 나온 자리. 되돌아가거나 계속 간다.
    ROUTE = "route"
    #: 나가는 길이 없는 자리.
    TERMINAL = "terminal"


class EdgeKind(str, Enum):
    """전이의 성격. 같은 화살표라도 나아가는 것과 되돌아가는 것은 다르다."""

    #: 다음 단계로 나아간다.
    ADVANCE = "advance"
    #: 만든 것을 다시 손본다 (측정 -> 다음 사이클).
    ITERATE = "iterate"
    #: 방향을 바꾼다. 검증을 건너뛰지 않는다.
    PIVOT = "pivot"
    #: 키운다. 키우는 동안에도 측정은 계속된다.
    SCALE = "scale"
    #: 접는다. 돌아오는 길이 없다.
    TERMINATE = "terminate"


#: 노드를 맡는 쪽. `-` 는 아무도 일하지 않고 상태만 서 있는 자리다.
PRODUCT = "product"
DESIGN = "design"
ENGINEERING = "engineering"
HUMAN = "human"
NOBODY = "-"

DEPARTMENTS = (PRODUCT, DESIGN, ENGINEERING, HUMAN, NOBODY)


# --------------------------------------------------------------- 구조


@dataclass(frozen=True)
class Node:
    """상태 하나를 그래프의 노드로 본 것."""

    name: str
    kind: NodeKind
    owner: str
    next_action: str
    #: 이 상태로 들어가기 위해 있어야 하는 Artifact (gates.REQUIRED)
    requires: tuple[str, ...] = ()
    #: 이 상태에 머무는 동안 부서가 만드는 Artifact
    produces: tuple[str, ...] = ()
    #: 내용까지 보는 검사 (artifact_type, 필드, 최소 건수) — gates.SUFFICIENCY
    evidence: tuple[tuple[str, str, int], ...] = ()
    #: 비어 있으면 안 되는 목록 필드 (artifact_type, 필드) — gates.NON_EMPTY
    non_empty: tuple[tuple[str, str], ...] = ()

    @property
    def is_terminal(self) -> bool:
        return self.kind is NodeKind.TERMINAL


@dataclass(frozen=True)
class Edge:
    """전이 하나를 그래프의 간선으로 본 것."""

    source: str
    target: str
    kind: EdgeKind
    #: 이 전이 고유의 품질 판정 함수 (module.qualname). 없으면 None.
    gate: str | None = None
    #: 그 판정 함수가 받는 Artifact 들. 순서가 곧 인자 순서다.
    gate_inputs: tuple[str, ...] = ()
    #: 이 전이에 필요한 사람 승인 사안. 없으면 None.
    approval: str | None = None
    note: str = ""

    @property
    def pair(self) -> tuple[str, str]:
        return (self.source, self.target)


@dataclass(frozen=True)
class Graph:
    """노드와 간선의 묶음. 판정은 하지 않는다 — 그것은 validator 의 일이다."""

    name: str
    nodes: tuple[Node, ...]
    edges: tuple[Edge, ...]

    # ------------------------------------------------------------ 조회

    def node(self, name: str) -> Node | None:
        for node in self.nodes:
            if node.name == name:
                return node
        return None

    @property
    def node_names(self) -> tuple[str, ...]:
        return tuple(node.name for node in self.nodes)

    @property
    def starts(self) -> tuple[Node, ...]:
        return tuple(n for n in self.nodes if n.kind is NodeKind.START)

    @property
    def terminals(self) -> tuple[Node, ...]:
        return tuple(n for n in self.nodes if n.is_terminal)

    def outgoing(self, name: str) -> tuple[Edge, ...]:
        return tuple(e for e in self.edges if e.source == name)

    def incoming(self, name: str) -> tuple[Edge, ...]:
        return tuple(e for e in self.edges if e.target == name)

    @property
    def gates(self) -> tuple[Edge, ...]:
        """품질 판정이 붙은 전이."""
        return tuple(e for e in self.edges if e.gate is not None)

    @property
    def approval_points(self) -> tuple[Edge, ...]:
        """사람 승인이 필요한 전이."""
        return tuple(e for e in self.edges if e.approval is not None)

    @property
    def artifacts(self) -> tuple[str, ...]:
        """그래프에 등장하는 Artifact 타입 전부. 나온 순서를 지킨다."""
        found: list[str] = []
        for node in self.nodes:
            for artifact_type in node.produces + node.requires:
                if artifact_type not in found:
                    found.append(artifact_type)
        for edge in self.edges:
            for artifact_type in edge.gate_inputs:
                if artifact_type not in found:
                    found.append(artifact_type)
        return tuple(found)

    def render(self) -> str:
        """사람이 읽을 한 장. 노드마다 나가는 길을 붙여 적는다."""
        lines = [f"[graph:{self.name}] nodes={len(self.nodes)} "
                 f"edges={len(self.edges)}"]
        for node in self.nodes:
            head = f"  {node.name} ({node.kind.value}, owner={node.owner})"
            if node.requires:
                head += f" requires={'+'.join(node.requires)}"
            if node.produces:
                head += f" produces={'+'.join(node.produces)}"
            lines.append(head)
            for edge in self.outgoing(node.name):
                mark = f"    -> {edge.target} [{edge.kind.value}]"
                if edge.gate:
                    mark += f" gate={edge.gate}"
                if edge.approval:
                    mark += f" approval={edge.approval!r}"
                lines.append(mark)
        return "\n".join(lines)


# ---------------------------------------------------- Company Graph v1
#
# 아래 문자열은 runtime 에서 **읽어 온 것이 아니라 적은 것**이다. 위 문서의
# 이유를 보라. 값의 출처는 필요한 곳에 주석으로 적었다.

NODES: tuple[Node, ...] = (
    Node(
        name="IDEA",
        kind=NodeKind.START,
        owner=PRODUCT,
        next_action="기회를 정리한다 (OpportunityBrief)",
    ),
    Node(
        name="DISCOVERY",
        kind=NodeKind.WORK,
        owner=PRODUCT,
        next_action="가설을 검증한다 (ValidationReport)",
        produces=("OpportunityBrief",),
    ),
    Node(
        name="VALIDATION",
        kind=NodeKind.WORK,
        owner=PRODUCT,
        next_action="판정한다 (DecisionRecord) — 제품화 / 피벗 / 중단",
        requires=("OpportunityBrief",),
        # ProductSpec 도 여기서 만들어진다 (product/lead.py `specify()`).
        # 상태 제약은 없지만 PRODUCT_READY 가 요구하므로 넘어가기 전에 있어야 한다.
        produces=("ValidationReport", "ProductSpec", "DecisionRecord",
                  "ExperimentCharter"),
    ),
    Node(
        name="PRODUCT_READY",
        kind=NodeKind.CHECKPOINT,
        owner=NOBODY,
        next_action="디자인 착수",
        requires=("ValidationReport", "ProductSpec"),
        evidence=(("ValidationReport", "evidence", 1),),
        non_empty=(("ProductSpec", "acceptance_criteria"),),
    ),
    Node(
        name="EXPERIMENT",
        kind=NodeKind.CHECKPOINT,
        owner=NOBODY,
        next_action="실험 제품 설계 착수 — 검증되지 않았음을 알고 만든다",
        #: **PRODUCT_READY 와 다른 자리다.** 검증되었다는 뜻이 아니라
        #: 검증되지 않았음을 알고 Founder 가 승인했다는 뜻이다.
        requires=("ValidationReport", "DecisionRecord", "ExperimentCharter"),
        non_empty=(("ExperimentCharter", "known_refutations"),
                   ("ExperimentCharter", "behavioural_metrics")),
    ),
    Node(
        name="DESIGNING",
        kind=NodeKind.WORK,
        owner=DESIGN,
        next_action="디자인 산출 (DesignSpec)",
        requires=("ProductSpec",),
        # DesignFeedback 은 Product 경계를 넘지 않기 위한 되돌림이다. 게이트가
        # 요구하지 않으므로 어느 노드의 requires 에도 나타나지 않는다.
        produces=("DesignSpec", "DesignFeedback"),
    ),
    Node(
        name="DESIGN_READY",
        kind=NodeKind.CHECKPOINT,
        owner=NOBODY,
        next_action="구현 착수",
        requires=("ProductSpec", "DesignSpec"),
    ),
    Node(
        name="BUILDING",
        kind=NodeKind.WORK,
        owner=ENGINEERING,
        next_action="구현 결과 기록 (EngineeringResult)",
        requires=("DesignSpec",),
        produces=("EngineeringResult",),
    ),
    Node(
        name="BUILD_READY",
        kind=NodeKind.CHECKPOINT,
        owner=NOBODY,
        next_action="릴리스 준비",
        requires=("EngineeringResult",),
    ),
    Node(
        name="RELEASE_READY",
        kind=NodeKind.CHECKPOINT,
        owner=NOBODY,
        next_action="출시",
        requires=("EngineeringResult",),
    ),
    Node(
        name="LAUNCHED",
        kind=NodeKind.CHECKPOINT,
        owner=NOBODY,
        next_action="측정 시작",
    ),
    Node(
        name="MEASURING",
        kind=NodeKind.WORK,
        owner=PRODUCT,
        next_action="측정 결과로 판정 (MetricsSnapshot + DecisionRecord)",
        produces=("MetricsSnapshot", "DecisionRecord"),
    ),
    Node(
        name="ITERATING",
        kind=NodeKind.ROUTE,
        owner=NOBODY,
        next_action="다음 제품 사이클",
        requires=("MetricsSnapshot", "DecisionRecord"),
        evidence=(("DecisionRecord", "evidence", 1),),
    ),
    Node(
        name="PIVOT",
        kind=NodeKind.ROUTE,
        owner=NOBODY,
        next_action="다시 알아본다",
        requires=("DecisionRecord",),
        evidence=(("DecisionRecord", "evidence", 1),),
    ),
    Node(
        name="SCALE",
        kind=NodeKind.ROUTE,
        owner=NOBODY,
        next_action="계속 측정한다",
        requires=("MetricsSnapshot", "DecisionRecord"),
        evidence=(("DecisionRecord", "evidence", 1),),
    ),
    Node(
        name="KILLED",
        kind=NodeKind.TERMINAL,
        owner=NOBODY,
        next_action="없음",
        requires=("DecisionRecord",),
        evidence=(("DecisionRecord", "evidence", 1),),
    ),
)

#: 품질 판정 함수 이름. 게이트가 실제로 부르는 것과 같아야 한다.
DESIGN_QUALITY = "company.gates._design_ready_problems"
REENTRY_QUALITY = "company.gates._more_research_reentry_problems"
EXPERIMENT_QUALITY = "company.gates._experiment_authority_problems"
LINEAGE_QUALITY = "company.product.lineage.gate_problems"
LAUNCH_QUALITY = "company.metrics.decision.launch_problems"
METRICS_QUALITY = "company.metrics.decision.problems"

#: 사람 승인 사안. 이름은 `company/approvals.py` 가 정의한 것이다.
PRODUCTION_RELEASE = "production release"
SCALE_INVESTMENT = "scale investment"
MAJOR_PIVOT = "major pivot"
SHUT_DOWN = "shut down"

#: 측정 뒤 네 갈래가 공유하는 판정 입력. 같은 함수를 부른다.
_METRICS_INPUTS = ("DecisionRecord", "MetricsSnapshot", "ProductSpec")

EDGES: tuple[Edge, ...] = (
    Edge("IDEA", "DISCOVERY", EdgeKind.ADVANCE,
         note="기회를 알아보기 시작한다"),
    Edge("DISCOVERY", "VALIDATION", EdgeKind.ADVANCE,
         note="OpportunityBrief 가 있어야 넘어간다"),

    # 검증 뒤 세 갈래. 피벗과 중단은 DecisionRecord 가 근거로 남아야 열린다.
    Edge("VALIDATION", "PRODUCT_READY", EdgeKind.ADVANCE,
         gate=LINEAGE_QUALITY,
         gate_inputs=("ProductSpec", "ValidationReport"),
         note="뒷받침되는 근거 위에서만 제품화한다. 그 근거는 지금 보고서여야 한다"),
    Edge("VALIDATION", "PIVOT", EdgeKind.PIVOT,
         note="근거가 가설을 받치지 못했다"),
    Edge("VALIDATION", "KILLED", EdgeKind.TERMINATE,
         note="접는다. 근거 없는 중단은 기록이 아니다"),
    Edge("VALIDATION", "DISCOVERY", EdgeKind.ITERATE,
         gate=REENTRY_QUALITY,
         gate_inputs=("DecisionRecord", "ValidationReport", "OpportunityBrief"),
         note="더 알아본다는 판정 위에서만 돌아간다. 그 판정은 지금 보고서의 "
              "것이어야 하고, 그 보고서는 지금 조사 위에 서 있어야 한다"),

    Edge("VALIDATION", "EXPERIMENT", EdgeKind.ADVANCE,
         gate=EXPERIMENT_QUALITY,
         gate_inputs=("ExperimentCharter", "ValidationReport", "DecisionRecord"),
         approval="product experiment",
         note="검증되지 않았음을 알고 만든다. Founder 승인이 있어야 하고, "
              "그 권한은 지금 보고서·판정에 묶이며 한 번만 쓰인다"),
    Edge("EXPERIMENT", "DESIGNING", EdgeKind.ADVANCE,
         note="실험 제품도 같은 제작 파이프라인을 탄다"),
    Edge("EXPERIMENT", "DISCOVERY", EdgeKind.ITERATE,
         note="실험이 끝나면 얻은 행동 근거를 들고 다시 조사한다"),

    Edge("PRODUCT_READY", "DESIGNING", EdgeKind.ADVANCE),
    Edge("DESIGNING", "DESIGN_READY", EdgeKind.ADVANCE,
         gate=DESIGN_QUALITY,
         gate_inputs=("DesignSpec", "ProductSpec"),
         note="UX 축과 Visual 축을 둘 다 넘어야 한다"),
    Edge("DESIGN_READY", "BUILDING", EdgeKind.ADVANCE),
    Edge("BUILDING", "BUILD_READY", EdgeKind.ADVANCE,
         note="끝나지 않은 실행에는 EngineeringResult 가 없다"),
    Edge("BUILD_READY", "RELEASE_READY", EdgeKind.ADVANCE),
    Edge("RELEASE_READY", "LAUNCHED", EdgeKind.ADVANCE,
         gate=LAUNCH_QUALITY,
         gate_inputs=("ProductSpec",),
         approval=PRODUCTION_RELEASE,
         note="성공 기준 없이 내보내지 않는다 + 사람 승인"),
    Edge("LAUNCHED", "MEASURING", EdgeKind.ADVANCE),

    # 측정 뒤 네 갈래. 판정은 숫자와 대조되고, 셋은 사람 승인까지 받는다.
    Edge("MEASURING", "ITERATING", EdgeKind.ITERATE,
         gate=METRICS_QUALITY, gate_inputs=_METRICS_INPUTS,
         note="기준에 못 미쳤다. 다시 만든다"),
    Edge("MEASURING", "SCALE", EdgeKind.SCALE,
         gate=METRICS_QUALITY, gate_inputs=_METRICS_INPUTS,
         approval=SCALE_INVESTMENT,
         note="키우는 것은 돈이 든다"),
    Edge("MEASURING", "PIVOT", EdgeKind.PIVOT,
         gate=METRICS_QUALITY, gate_inputs=_METRICS_INPUTS,
         approval=MAJOR_PIVOT),
    Edge("MEASURING", "KILLED", EdgeKind.TERMINATE,
         gate=METRICS_QUALITY, gate_inputs=_METRICS_INPUTS,
         approval=SHUT_DOWN),

    Edge("ITERATING", "PRODUCT_READY", EdgeKind.ITERATE,
         gate=LINEAGE_QUALITY,
         gate_inputs=("ProductSpec", "ValidationReport"),
         note="다음 제품 사이클로 되돌아간다. 되돌아올 때도 판정은 같다 — "
              "여기에 판정이 없으면 검증 없이 제품 상태로 들어오는 문이 된다"),
    Edge("PIVOT", "DISCOVERY", EdgeKind.PIVOT,
         note="피벗은 다시 알아보는 것이다. 검증을 건너뛰지 않는다"),
    Edge("SCALE", "MEASURING", EdgeKind.SCALE,
         note="키우는 중에도 측정은 계속된다"),
)

#: G0 이 찍은 그림. 지금 도는 Company workflow 다.
COMPANY_GRAPH = Graph(name="company-v1", nodes=NODES, edges=EDGES)
