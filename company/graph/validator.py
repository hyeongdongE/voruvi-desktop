"""Company Graph Validator — 그림이 실제와 같은지 본다.

## 무엇과 대조하나

`company/graph/definition.py` 는 손으로 적은 그림이다. 그것만 보면 예쁘게
그려진 틀린 그림도 통과한다. 그래서 여기서는 **runtime 을 직접 import 해서**
대조한다.

    company/state.py    노드 / 전이 / 시작 상태 / 종료 상태
    company/gates.py    요구 Artifact / 근거 검사 / 품질 게이트 / 사람 승인
    company/contracts   Artifact 타입 이름
    company/approvals   승인 사안 이름

## 판정만 한다

DB 를 열지 않고, 상태를 바꾸지 않고, 게이트를 실행하지 않는다. `gates.QUALITY`
에 담긴 함수도 **부르지 않는다** — 이름만 본다. 부르면 그것은 검증이 아니라
실행이다.

## 어느 쪽이 틀린 것인가

어긋나면 **그림이 틀린 것이다.** runtime 이 하는 일이 사실이다. 이 파일의
메시지는 전부 "그래프가 …" 로 적혀 있다 — 고칠 곳을 헷갈리지 않기 위해서다.

## 검사 목록

    node.known        그래프에만 있는 노드가 없다
    node.coverage     runtime 에 있는데 그래프에 없는 상태가 없다
    node.unique       같은 노드를 두 번 적지 않았다
    node.start        시작 노드가 하나이고 state.INITIAL 과 같다
    node.terminal     종료 노드가 state.TERMINAL 과 같다
    node.shape        노드 종류가 그 노드의 내용과 맞는다 (owner / produces)
    node.next_action  다음 할 일 안내가 runtime 과 같다
    edge.legal        그래프의 전이가 전부 state.ALLOWED 안에 있다
    edge.coverage     runtime 이 허용하는 전이가 전부 그려져 있다
    edge.unique       같은 전이를 두 번 적지 않았다
    edge.terminal     종료 노드에서 나가는 길이 없다
    graph.orphan      들어오는 길 / 나가는 길이 없는 노드가 없다
    graph.reachable   시작 노드에서 닿지 않는 노드가 없다
    gate.quality      품질 게이트가 붙은 자리와 함수가 runtime 과 같다
    gate.approval     사람 승인 지점이 runtime 과 같다
    artifact.known    모르는 Artifact 타입이 없다
    artifact.required 노드 진입 요구가 gates.REQUIRED 와 같다
    artifact.evidence 근거·비어있음 검사가 gates 와 같다
    artifact.depend   요구되는 Artifact 가 앞에서 반드시 만들어진다

마지막 하나만 그래프 자체의 성질이다. 나머지는 전부 대조다.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .. import approvals, contracts, gates, state
from .definition import COMPANY_GRAPH, DEPARTMENTS, Graph, NodeKind

#: 검사 이름. 보고서에 이 순서로 나온다.
CHECKS = (
    "node.known",
    "node.coverage",
    "node.unique",
    "node.start",
    "node.terminal",
    "node.shape",
    "node.next_action",
    "edge.legal",
    "edge.coverage",
    "edge.unique",
    "edge.terminal",
    "graph.orphan",
    "graph.reachable",
    "gate.quality",
    "gate.approval",
    "artifact.known",
    "artifact.required",
    "artifact.evidence",
    "artifact.depend",
)


@dataclass(frozen=True)
class Problem:
    """어긋난 것 하나. 어느 검사에서 걸렸는지 함께 남긴다."""

    check: str
    message: str

    def __str__(self) -> str:
        return f"[{self.check}] {self.message}"


@dataclass
class Report:
    graph: str
    problems: list[Problem] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems

    def of(self, check: str) -> list[Problem]:
        return [p for p in self.problems if p.check == check]

    def render(self) -> str:
        head = "PASS" if self.ok else "MISMATCH"
        lines = [f"[graph-validate:{head}] {self.graph} "
                 f"checks={len(CHECKS)} problems={len(self.problems)}"]
        lines.extend(f"  ! {problem}" for problem in self.problems)
        return "\n".join(lines)


def validate(graph: Graph = COMPANY_GRAPH) -> Report:
    """그림과 runtime 을 대조한다. 부작용 없음."""
    report = Report(graph=graph.name)

    def add(check: str, message: str) -> None:
        report.problems.append(Problem(check, message))

    names = list(graph.node_names)
    known = [name for name in names if state.is_valid(name)]

    # ------------------------------------------------------------ 노드

    for name in names:
        if not state.is_valid(name):
            add("node.known", f"그래프에 runtime 이 모르는 노드가 있다: {name!r}")
    for name in state.ALL:
        if name not in names:
            add("node.coverage", f"그래프에 빠진 상태가 있다: {name!r}")
    for name in sorted(set(names)):
        if names.count(name) > 1:
            add("node.unique", f"노드 {name!r} 가 {names.count(name)}번 적혀 있다")

    starts = graph.starts
    if len(starts) != 1:
        add("node.start",
            f"시작 노드는 하나여야 한다 (지금 {len(starts)}개: "
            f"{', '.join(n.name for n in starts) or '없음'})")
    for node in starts:
        if node.name != state.INITIAL:
            add("node.start",
                f"시작 노드가 다르다: 그래프 {node.name!r} / runtime "
                f"{state.INITIAL!r}")
    if starts and graph.incoming(starts[0].name):
        sources = ", ".join(e.source for e in graph.incoming(starts[0].name))
        add("node.start", f"시작 노드 {starts[0].name!r} 로 들어오는 길이 있다: {sources}")

    drawn_terminals = {node.name for node in graph.terminals}
    for name in sorted(drawn_terminals - set(state.TERMINAL)):
        add("node.terminal",
            f"그래프가 {name!r} 를 종료로 그렸지만 runtime 은 아니다")
    for name in sorted(set(state.TERMINAL) - drawn_terminals):
        add("node.terminal",
            f"runtime 의 종료 상태 {name!r} 가 그래프에서는 종료가 아니다")

    for node in graph.nodes:
        if node.owner not in DEPARTMENTS:
            add("node.shape", f"{node.name}: 모르는 담당 {node.owner!r}")
        if node.kind is NodeKind.WORK and not node.produces:
            add("node.shape",
                f"{node.name}: work 노드인데 만드는 Artifact 가 없다")
        if node.kind is not NodeKind.WORK and node.produces:
            add("node.shape",
                f"{node.name}: {node.kind.value} 노드인데 Artifact 를 만든다 "
                f"({'+'.join(node.produces)})")
        expected = state.NEXT_ACTION.get(node.name)
        if expected is not None and node.next_action != expected:
            add("node.next_action",
                f"{node.name}: 다음 할 일이 다르다 — 그래프 {node.next_action!r} "
                f"/ runtime {expected!r}")

    # ------------------------------------------------------------ 간선

    pairs = [edge.pair for edge in graph.edges]
    for edge in graph.edges:
        if edge.source not in names:
            add("edge.legal", f"{edge.source} -> {edge.target}: 없는 노드에서 출발한다")
            continue
        if edge.target not in names:
            add("edge.legal", f"{edge.source} -> {edge.target}: 없는 노드로 간다")
            continue
        if edge.source == edge.target:
            add("edge.legal", f"{edge.source}: 자기 자신으로 가는 전이는 없다")
            continue
        if not state.can(edge.source, edge.target):
            add("edge.legal",
                f"{edge.source} -> {edge.target} 는 runtime 이 허용하지 않는다")

    for from_state in known:
        for to_state in sorted(state.ALLOWED.get(from_state, ())):
            if (from_state, to_state) not in pairs:
                add("edge.coverage",
                    f"runtime 이 허용하는 {from_state} -> {to_state} 가 "
                    f"그래프에 없다")

    for pair in sorted(set(pairs)):
        if pairs.count(pair) > 1:
            add("edge.unique",
                f"{pair[0]} -> {pair[1]} 가 {pairs.count(pair)}번 적혀 있다")

    for node in graph.terminals:
        for edge in graph.outgoing(node.name):
            add("edge.terminal",
                f"종료 노드 {node.name!r} 에서 나가는 길이 있다: -> {edge.target}")

    # ------------------------------------------------ 고아 / 도달 가능성

    start_names = {node.name for node in starts}
    for node in graph.nodes:
        if node.name not in start_names and not graph.incoming(node.name):
            add("graph.orphan", f"{node.name}: 들어오는 길이 없다")
        if not node.is_terminal and not graph.outgoing(node.name):
            add("graph.orphan",
                f"{node.name}: 나가는 길이 없는데 종료 노드가 아니다")

    reached = _reachable(graph, start_names)
    for node in graph.nodes:
        if node.name not in reached:
            add("graph.reachable", f"{node.name}: 시작 노드에서 닿을 수 없다")

    # ------------------------------------------------------- 품질 게이트

    drawn_gates = {edge.pair: edge for edge in graph.gates}
    for pair, (needed, judge) in gates.QUALITY.items():
        edge = drawn_gates.get(pair)
        runtime_name = f"{judge.__module__}.{judge.__qualname__}"
        if edge is None:
            add("gate.quality",
                f"{pair[0]} -> {pair[1]}: runtime 은 품질 게이트를 돌리는데 "
                f"그래프에 없다 ({runtime_name})")
            continue
        if edge.gate != runtime_name:
            add("gate.quality",
                f"{pair[0]} -> {pair[1]}: 게이트 함수가 다르다 — 그래프 "
                f"{edge.gate!r} / runtime {runtime_name!r}")
        if tuple(edge.gate_inputs) != tuple(needed):
            add("gate.quality",
                f"{pair[0]} -> {pair[1]}: 게이트 입력이 다르다 — 그래프 "
                f"{edge.gate_inputs} / runtime {tuple(needed)}")
    for pair, edge in drawn_gates.items():
        if pair not in gates.QUALITY:
            add("gate.quality",
                f"{pair[0]} -> {pair[1]}: 그래프에만 있는 품질 게이트다 "
                f"({edge.gate})")

    # -------------------------------------------------------- 사람 승인

    drawn_approvals = {edge.pair: edge.approval for edge in graph.approval_points}
    for pair, subject in gates.APPROVAL_REQUIRED.items():
        drawn = drawn_approvals.get(pair)
        if drawn is None:
            add("gate.approval",
                f"{pair[0]} -> {pair[1]}: runtime 은 사람 승인({subject!r})을 "
                f"요구하는데 그래프에 없다")
        elif drawn != subject:
            add("gate.approval",
                f"{pair[0]} -> {pair[1]}: 승인 사안이 다르다 — 그래프 {drawn!r} "
                f"/ runtime {subject!r}")
    for pair, subject in drawn_approvals.items():
        if pair not in gates.APPROVAL_REQUIRED:
            add("gate.approval",
                f"{pair[0]} -> {pair[1]}: 그래프에만 있는 승인 지점이다 "
                f"({subject!r})")
        if subject not in approvals.SUBJECTS:
            add("gate.approval",
                f"{pair[0]} -> {pair[1]}: 모르는 승인 사안 {subject!r}")

    # ------------------------------------------------------- Artifact

    for artifact_type in graph.artifacts:
        if artifact_type not in contracts.ALL_TYPES:
            add("artifact.known",
                f"모르는 Artifact 타입이 그래프에 있다: {artifact_type!r}")

    for node in graph.nodes:
        expected = tuple(gates.REQUIRED.get(node.name, ()))
        if tuple(node.requires) != expected:
            add("artifact.required",
                f"{node.name}: 진입 요구 Artifact 가 다르다 — 그래프 "
                f"{tuple(node.requires)} / runtime {expected}")
        expected_evidence = tuple(gates.SUFFICIENCY.get(node.name, ()))
        if tuple(node.evidence) != expected_evidence:
            add("artifact.evidence",
                f"{node.name}: 근거 검사가 다르다 — 그래프 {tuple(node.evidence)} "
                f"/ runtime {expected_evidence}")
        expected_non_empty = tuple(gates.NON_EMPTY.get(node.name, ()))
        if tuple(node.non_empty) != expected_non_empty:
            add("artifact.evidence",
                f"{node.name}: 비어있음 검사가 다르다 — 그래프 "
                f"{tuple(node.non_empty)} / runtime {expected_non_empty}")

    guaranteed = _guaranteed(graph)
    for node in graph.nodes:
        for artifact_type in node.requires:
            if artifact_type not in guaranteed.get(node.name, frozenset()):
                add("artifact.depend",
                    f"{node.name}: 진입에 {artifact_type} 이 필요한데 여기까지 오는 "
                    f"길 중에 그것을 만드는 곳이 없는 경로가 있다")
        for artifact_type in _gate_inputs_of(graph, node.name):
            if artifact_type not in (guaranteed.get(node.name, frozenset())
                                     | set(node.produces)):
                add("artifact.depend",
                    f"{node.name}: 나가는 게이트가 {artifact_type} 을 보는데 "
                    f"여기서 그것이 있다고 보장할 수 없다")

    return report


# ----------------------------------------------------------------- 도구


def _reachable(graph: Graph, starts: set[str]) -> set[str]:
    """시작 노드에서 간선을 따라 닿는 노드."""
    seen = set(starts)
    frontier = list(starts)
    while frontier:
        name = frontier.pop()
        for edge in graph.outgoing(name):
            if edge.target not in seen:
                seen.add(edge.target)
                frontier.append(edge.target)
    return seen


def _guaranteed(graph: Graph) -> dict[str, frozenset[str]]:
    """각 노드에 도착했을 때 **반드시** 만들어져 있는 Artifact.

    "어떤 경로로든 만들어질 수 있다" 가 아니라 "모든 경로에서 만들어진다" 를
    본다. 한 경로에서만 만들어지는 것에 기대면, 다른 경로로 들어온 프로젝트는
    게이트에서 막힌다 — 그림에서는 이어져 보이는데 실제로는 막히는 자리가
    생긴다.

    모든 노드를 "전부 있다" 로 두고 시작해 교집합으로 줄여 나간다. 줄어들기만
    하므로 고정점에서 멈춘다 (순환이 있어도 마찬가지다).
    """
    universe = frozenset(graph.artifacts)
    produces = {node.name: frozenset(node.produces) for node in graph.nodes}
    starts = {node.name for node in graph.starts}

    guaranteed = {
        node.name: (frozenset() if node.name in starts else universe)
        for node in graph.nodes
    }

    changed = True
    while changed:
        changed = False
        for node in graph.nodes:
            if node.name in starts:
                continue
            incoming = graph.incoming(node.name)
            if not incoming:
                found: frozenset[str] = frozenset()
            else:
                found = universe
                for edge in incoming:
                    upstream = guaranteed.get(edge.source, frozenset())
                    found &= upstream | produces.get(edge.source, frozenset())
            if found != guaranteed[node.name]:
                guaranteed[node.name] = found
                changed = True
    return guaranteed


def _gate_inputs_of(graph: Graph, name: str) -> tuple[str, ...]:
    """이 노드에서 나가는 전이들이 보는 Artifact 전부."""
    found: list[str] = []
    for edge in graph.outgoing(name):
        for artifact_type in edge.gate_inputs:
            if artifact_type not in found:
                found.append(artifact_type)
    return tuple(found)
