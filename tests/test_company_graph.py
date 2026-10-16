"""G0 — Company Graph Snapshot.

그림(`company/graph/definition.py`)이 실제로 도는 것(`company/state.py`,
`company/gates.py`)과 같은지 본다.

## 두 방향으로 본다

1. **지금 그림이 맞는가** — `validate()` 가 통과해야 한다.
2. **틀리면 잡히는가** — 일부러 어긋나게 만든 그림이 **통과하면 안 된다.**

둘째가 없으면 첫째는 아무것도 증명하지 않는다. 검사를 전부 `return []` 로
바꿔도 1번은 통과하기 때문이다. 그래서 검사 이름마다 어긋난 그림을 하나씩
만들어 그 검사에서 걸리는지 확인한다.

## runtime 을 건드리지 않는다

G0 는 그림을 그리는 단계다. 상태 기계도, 게이트도, 오케스트레이터도 바뀌지
않는다. 마지막 절이 그것을 확인한다 — graph 패키지는 runtime 을 **읽기만**
하고, runtime 은 graph 를 아예 모른다.
"""

from __future__ import annotations

import dataclasses
import unittest
from pathlib import Path

from company import approvals, contracts, gates, state
from company.graph import COMPANY_GRAPH, validate
from company.graph import definition as d

ROOT = Path(__file__).resolve().parents[1]
GRAPH_DIR = ROOT / "company" / "graph"


def replace_node(graph: d.Graph, name: str, **changes) -> d.Graph:
    """노드 하나만 바꾼 그래프. 원본은 frozen 이라 그대로 남는다."""
    nodes = tuple(
        dataclasses.replace(node, **changes) if node.name == name else node
        for node in graph.nodes
    )
    return dataclasses.replace(graph, nodes=nodes)


def replace_edge(graph: d.Graph, pair: tuple[str, str], **changes) -> d.Graph:
    edges = tuple(
        dataclasses.replace(edge, **changes) if edge.pair == pair else edge
        for edge in graph.edges
    )
    return dataclasses.replace(graph, edges=edges)


def drop_edge(graph: d.Graph, pair: tuple[str, str]) -> d.Graph:
    return dataclasses.replace(
        graph, edges=tuple(e for e in graph.edges if e.pair != pair))


def add_edge(graph: d.Graph, edge: d.Edge) -> d.Graph:
    return dataclasses.replace(graph, edges=graph.edges + (edge,))


# ------------------------------------------------------- 1. 지금 그림


class GraphSnapshotTest(unittest.TestCase):
    """찍은 그림이 실제와 같은가."""

    def test_current_graph_validates(self):
        report = validate(COMPANY_GRAPH)
        self.assertTrue(report.ok, report.render())

    def test_every_runtime_state_is_a_node(self):
        self.assertEqual(set(COMPANY_GRAPH.node_names), set(state.ALL))
        self.assertEqual(len(COMPANY_GRAPH.nodes), len(state.ALL))

    def test_every_runtime_transition_is_an_edge(self):
        drawn = {edge.pair for edge in COMPANY_GRAPH.edges}
        runtime = {
            (from_state, to_state)
            for from_state, targets in state.ALLOWED.items()
            for to_state in targets
        }
        self.assertEqual(drawn, runtime)
        self.assertEqual(len(COMPANY_GRAPH.edges), len(runtime))

    def test_terminal_state_matches_runtime(self):
        self.assertEqual(
            {node.name for node in COMPANY_GRAPH.terminals}, set(state.TERMINAL))
        for node in COMPANY_GRAPH.terminals:
            self.assertEqual(COMPANY_GRAPH.outgoing(node.name), ())

    def test_start_node_is_initial_state(self):
        starts = COMPANY_GRAPH.starts
        self.assertEqual(len(starts), 1)
        self.assertEqual(starts[0].name, state.INITIAL)

    def test_gates_match_runtime(self):
        drawn = {edge.pair: edge.gate for edge in COMPANY_GRAPH.gates}
        runtime = {
            pair: f"{judge.__module__}.{judge.__qualname__}"
            for pair, (_, judge) in gates.QUALITY.items()
        }
        self.assertEqual(drawn, runtime)

    def test_human_approval_points_match_runtime(self):
        drawn = {e.pair: e.approval for e in COMPANY_GRAPH.approval_points}
        self.assertEqual(drawn, dict(gates.APPROVAL_REQUIRED))
        for subject in drawn.values():
            self.assertIn(subject, approvals.SUBJECTS)

    def test_required_artifacts_match_runtime(self):
        for node in COMPANY_GRAPH.nodes:
            self.assertEqual(
                tuple(node.requires),
                tuple(gates.REQUIRED.get(node.name, ())),
                node.name,
            )

    def test_all_artifact_types_are_known_contracts(self):
        for artifact_type in COMPANY_GRAPH.artifacts:
            self.assertIn(artifact_type, contracts.ALL_TYPES)

    def test_failure_pivot_iterate_routes_are_drawn(self):
        """되돌아가고 접는 길이 그림에 남아 있어야 한다."""
        kinds = {edge.pair: edge.kind for edge in COMPANY_GRAPH.edges}
        self.assertEqual(kinds[("VALIDATION", "KILLED")], d.EdgeKind.TERMINATE)
        self.assertEqual(kinds[("MEASURING", "KILLED")], d.EdgeKind.TERMINATE)
        self.assertEqual(kinds[("VALIDATION", "PIVOT")], d.EdgeKind.PIVOT)
        self.assertEqual(kinds[("MEASURING", "PIVOT")], d.EdgeKind.PIVOT)
        self.assertEqual(kinds[("PIVOT", "DISCOVERY")], d.EdgeKind.PIVOT)
        self.assertEqual(kinds[("MEASURING", "ITERATING")], d.EdgeKind.ITERATE)
        self.assertEqual(kinds[("ITERATING", "PRODUCT_READY")],
                         d.EdgeKind.ITERATE)
        self.assertEqual(kinds[("MEASURING", "SCALE")], d.EdgeKind.SCALE)
        self.assertEqual(kinds[("SCALE", "MEASURING")], d.EdgeKind.SCALE)

    def test_render_lists_every_node(self):
        text = COMPANY_GRAPH.render()
        for node in COMPANY_GRAPH.nodes:
            self.assertIn(node.name, text)


# ------------------------------------------------ 2. 틀리면 잡히는가


class ValidatorCatchesDriftTest(unittest.TestCase):
    """어긋난 그림이 통과하면 검사는 장식이다."""

    def assertCaught(self, graph: d.Graph, check: str) -> None:
        report = validate(graph)
        self.assertFalse(report.ok, f"{check} 를 잡지 못했다")
        self.assertTrue(
            report.of(check),
            f"{check} 가 아니라 {[p.check for p in report.problems]} 로 걸렸다",
        )

    def test_unknown_node(self):
        graph = dataclasses.replace(
            COMPANY_GRAPH,
            nodes=COMPANY_GRAPH.nodes + (
                d.Node("SHIPPING_MAYBE", d.NodeKind.CHECKPOINT, d.NOBODY, "?"),
            ),
        )
        self.assertCaught(graph, "node.known")

    def test_missing_node(self):
        graph = dataclasses.replace(
            COMPANY_GRAPH,
            nodes=tuple(n for n in COMPANY_GRAPH.nodes if n.name != "SCALE"),
        )
        self.assertCaught(graph, "node.coverage")

    def test_duplicate_node(self):
        graph = dataclasses.replace(
            COMPANY_GRAPH,
            nodes=COMPANY_GRAPH.nodes + (COMPANY_GRAPH.node("MEASURING"),),
        )
        self.assertCaught(graph, "node.unique")

    def test_wrong_start_node(self):
        graph = replace_node(COMPANY_GRAPH, "IDEA", kind=d.NodeKind.CHECKPOINT)
        graph = replace_node(graph, "DISCOVERY", kind=d.NodeKind.START)
        self.assertCaught(graph, "node.start")

    def test_terminal_that_runtime_does_not_call_terminal(self):
        graph = replace_node(COMPANY_GRAPH, "SCALE", kind=d.NodeKind.TERMINAL)
        self.assertCaught(graph, "node.terminal")

    def test_terminal_with_outgoing_edge(self):
        graph = add_edge(
            COMPANY_GRAPH,
            d.Edge("KILLED", "DISCOVERY", d.EdgeKind.ITERATE),
        )
        self.assertCaught(graph, "edge.terminal")

    def test_illegal_transition(self):
        """runtime 이 막는 지름길을 그리면 잡혀야 한다."""
        graph = add_edge(
            COMPANY_GRAPH, d.Edge("IDEA", "BUILDING", d.EdgeKind.ADVANCE))
        self.assertCaught(graph, "edge.legal")

    def test_self_loop(self):
        graph = add_edge(
            COMPANY_GRAPH,
            d.Edge("MEASURING", "MEASURING", d.EdgeKind.ITERATE),
        )
        self.assertCaught(graph, "edge.legal")

    def test_missing_transition(self):
        graph = drop_edge(COMPANY_GRAPH, ("MEASURING", "KILLED"))
        self.assertCaught(graph, "edge.coverage")

    def test_duplicate_transition(self):
        graph = add_edge(
            COMPANY_GRAPH, d.Edge("LAUNCHED", "MEASURING", d.EdgeKind.ADVANCE))
        self.assertCaught(graph, "edge.unique")

    def test_orphan_node(self):
        """들어오는 길이 사라지면 고아다."""
        graph = drop_edge(COMPANY_GRAPH, ("MEASURING", "SCALE"))
        report = validate(graph)
        self.assertFalse(report.ok)
        self.assertTrue(report.of("graph.orphan"))
        self.assertTrue(report.of("graph.reachable"))

    def test_missing_quality_gate(self):
        graph = replace_edge(
            COMPANY_GRAPH, ("DESIGNING", "DESIGN_READY"),
            gate=None, gate_inputs=(),
        )
        self.assertCaught(graph, "gate.quality")

    def test_wrong_quality_gate_function(self):
        graph = replace_edge(
            COMPANY_GRAPH, ("RELEASE_READY", "LAUNCHED"),
            gate="company.design.quality.problems",
        )
        self.assertCaught(graph, "gate.quality")

    def test_wrong_quality_gate_inputs(self):
        graph = replace_edge(
            COMPANY_GRAPH, ("MEASURING", "SCALE"),
            gate_inputs=("MetricsSnapshot",),
        )
        self.assertCaught(graph, "gate.quality")

    def test_gate_that_runtime_does_not_have(self):
        graph = replace_edge(
            COMPANY_GRAPH, ("BUILDING", "BUILD_READY"),
            gate="company.design.quality.problems",
            gate_inputs=("DesignSpec", "ProductSpec"),
        )
        self.assertCaught(graph, "gate.quality")

    def test_missing_human_approval(self):
        graph = replace_edge(
            COMPANY_GRAPH, ("RELEASE_READY", "LAUNCHED"), approval=None)
        self.assertCaught(graph, "gate.approval")

    def test_wrong_approval_subject(self):
        graph = replace_edge(
            COMPANY_GRAPH, ("MEASURING", "KILLED"), approval="major pivot")
        self.assertCaught(graph, "gate.approval")

    def test_invented_approval_point(self):
        graph = replace_edge(
            COMPANY_GRAPH, ("PRODUCT_READY", "DESIGNING"),
            approval="production release")
        self.assertCaught(graph, "gate.approval")

    def test_unknown_artifact_type(self):
        graph = replace_node(
            COMPANY_GRAPH, "BUILDING", produces=("DeployReceipt",))
        report = validate(graph)
        self.assertFalse(report.ok)
        self.assertTrue(report.of("artifact.known"))

    def test_wrong_required_artifacts(self):
        graph = replace_node(COMPANY_GRAPH, "BUILD_READY", requires=())
        self.assertCaught(graph, "artifact.required")

    def test_wrong_evidence_check(self):
        graph = replace_node(COMPANY_GRAPH, "KILLED", evidence=())
        self.assertCaught(graph, "artifact.evidence")

    def test_wrong_non_empty_check(self):
        graph = replace_node(COMPANY_GRAPH, "PRODUCT_READY", non_empty=())
        self.assertCaught(graph, "artifact.evidence")

    def test_artifact_dependency_hole(self):
        """만드는 곳이 없어지면 요구는 채워질 수 없다."""
        graph = replace_node(
            COMPANY_GRAPH, "DISCOVERY", produces=("DesignFeedback",))
        self.assertCaught(graph, "artifact.depend")

    def test_gate_input_without_producer(self):
        """게이트가 보는 것이 그 자리에 없으면 그림이 이어져 보여도 막힌다.

        측정 뒤 네 갈래의 게이트는 MetricsSnapshot 을 본다. 그것을 만드는 곳이
        MEASURING 뿐이므로, 여기서 빠지면 그 게이트는 절대 통과할 수 없다.
        """
        graph = replace_node(
            COMPANY_GRAPH, "MEASURING", produces=("DecisionRecord",))
        self.assertCaught(graph, "artifact.depend")
        messages = [p.message for p in validate(graph).of("artifact.depend")]
        self.assertTrue(
            any("나가는 게이트가" in m and "MetricsSnapshot" in m
                for m in messages),
            messages,
        )

    def test_work_node_without_output(self):
        graph = replace_node(COMPANY_GRAPH, "DISCOVERY", produces=())
        report = validate(graph)
        self.assertFalse(report.ok)
        self.assertTrue(report.of("node.shape"))

    def test_unknown_owner(self):
        graph = replace_node(COMPANY_GRAPH, "BUILDING", owner="growth")
        self.assertCaught(graph, "node.shape")

    def test_next_action_drift(self):
        graph = replace_node(
            COMPANY_GRAPH, "MEASURING", next_action="알아서 한다")
        self.assertCaught(graph, "node.next_action")

    def test_report_names_the_check(self):
        graph = drop_edge(COMPANY_GRAPH, ("MEASURING", "KILLED"))
        text = validate(graph).render()
        self.assertIn("MISMATCH", text)
        self.assertIn("edge.coverage", text)


# ------------------------------------------------- 3. runtime 불변


class GraphDoesNotTouchRuntimeTest(unittest.TestCase):
    """G0 는 그리기만 한다."""

    def test_definition_does_not_import_runtime(self):
        """그림이 runtime 을 읽어 조립하면 대조가 자기 자신과의 대조가 된다."""
        source = (GRAPH_DIR / "definition.py").read_text(encoding="utf-8")
        for banned in ("from .. import", "from company import", "import harness"):
            self.assertNotIn(banned, source)

    def test_graph_package_does_not_import_harness(self):
        for path in sorted(GRAPH_DIR.glob("*.py")):
            source = path.read_text(encoding="utf-8")
            self.assertNotIn("import harness", source, path.name)

    def test_runtime_does_not_import_graph(self):
        """반대 방향으로는 아무것도 흐르지 않는다."""
        for name in ("state.py", "gates.py", "orchestrator.py", "db.py",
                     "approvals.py", "cli.py"):
            source = (ROOT / "company" / name).read_text(encoding="utf-8")
            self.assertNotIn("graph", source, name)

    def test_validate_has_no_side_effects(self):
        """같은 입력이면 언제 몇 번을 돌려도 같은 결과다."""
        first = validate(COMPANY_GRAPH)
        second = validate(COMPANY_GRAPH)
        self.assertEqual(first.problems, second.problems)
        self.assertEqual(COMPANY_GRAPH.nodes, d.NODES)
        self.assertEqual(COMPANY_GRAPH.edges, d.EDGES)


if __name__ == "__main__":
    unittest.main()
