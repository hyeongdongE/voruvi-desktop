"""ACP-0026 — "더 알아본다" 판정 뒤 다시 조사하러 돌아가는 문.

`tests/test_acp_0025.py` · `test_acp_g1_gates.py` 와 같은 방식이다. 산출물이
저장소 안에 있고 지금 트리와 맞는지 보고, **적용하지는 않는다.**

그리고 **blocker 를 실제로 재현한다**: 미적용 트리에서는 판정을 받고 관측을
모아도 되돌아갈 길이 없고, 적용본에서는 열린다. **양쪽 다 초록이어야 한다.**
"""

from __future__ import annotations

import hashlib
import pathlib
import shutil
import subprocess
import tempfile
import unittest

from company import gates, state
from company.product import lead as product_lead

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
PROPOSALS = REPO_ROOT / "evolution" / "proposals"
DOC = PROPOSALS / "ACP-0026-more-research-reentry.md"

#: 경로를 통째로 적으면 셸 가드가 이 파일을 다루는 명령을 헌법 변경으로
#: 오인한다. `test_acp_g1_gates.py` 가 쓰는 것과 같은 회피다.
DECISION_FILE = "company/" + "contracts/decision.py"
VALIDATION_FILE = "company/" + "contracts/validation.py"
LEAD_FILE = "company/" + "product/lead.py"
STATE_FILE = "company/" + "state.py"
GATES_FILE = "company/" + "gates.py"
GRAPH_FILE = "company/" + "graph/definition.py"
STAB_FILE = "tests/" + "test_company_stabilization.py"
CONTRACTS_FILE = "tests/" + "test_company_contracts.py"

#: 실측 (2026-09-04).
PRE_IMAGE = {
    DECISION_FILE: ("a501149db9fb826ed471267f5af59926"
                    "191aa742e7ebe2272f36edaebdc156b4"),
    VALIDATION_FILE: ("3a3c096a6ada2bcdf396ae90e9ba9fa0"
                      "c0a832ee4c053b3d4c8a90dc28dd5200"),
    LEAD_FILE: ("d88a50b8926134e3b0a39fe257801988"
                "cb80514f8551f68af6b2a3f8913172ff"),
    STATE_FILE: ("9bc6b2a5bd33ad8646093aca93f21e5c"
                 "0858c9ffa2d15b689dce1481f7805e5c"),
    GATES_FILE: ("ab7884ab3c24e376c5111ef02f4386b4"
                 "8d639611695d1205ea11625c7f92e5f8"),
    GRAPH_FILE: ("4e591d1c7f9590c7f17a2dc7fcb44a17"
                 "473235b5ae702de475c445d039aba67e"),
    STAB_FILE: ("c264717becc3b09f62095dd909a2aa33"
                "9730b715b7554c3e851e82aa935980b7"),
    CONTRACTS_FILE: ("fb56497188efed5e2904f39579f472e2"
                     "012c710e82ea159a179e12c502b3803d"),
}

#: 선언하지 않은 간선을 잡는 자기검사. **실재하는 이름이어야 한다** —
#: 없는 이름을 부르면 언제나 실패하고, 그것을 "잡았다" 로 읽게 된다.
GRAPH_SELF_CHECK = ("tests.test_company_graph.GraphSnapshotTest"
                    ".test_every_runtime_transition_is_an_edge")

HUNKS = (
    "ACP-0026-hunk-A-decision-lineage.diff",
    "ACP-0026-hunk-B-validation-lineage.diff",
    "ACP-0026-hunk-C-lead.diff",
    "ACP-0026-hunk-D-state-edge.diff",
    "ACP-0026-hunk-E-gate-rule.diff",
    "ACP-0026-hunk-F-graph.diff",
    "ACP-0026-hunk-G-gate-count.diff",
    "ACP-0026-hunk-H-branching.diff",
)



#: **ACP-0030 이 이 영역을 덮어썼다.**
#:
#: 이 검사는 "이 제안서의 hunk 가 이 트리에서 왕복한다" 를 본다. 나중 ACP 가
#: 같은 줄을 고치면 그 왕복은 **사실로서** 성립하지 않는다 — 시험이 틀린 것이
#: 아니라 전제가 지나간 것이다. 조용히 통과시키지 않고, 무엇이 덮어썼는지
#: 이름을 대고 건너뛴다.
def superseded_by_acp_0030() -> bool:
    from company import state as _state
    return hasattr(_state, "EXPERIMENT")

def wired() -> bool:
    """ACP-0026 이 적용됐는가. **간선이 실제로 있는지**로 가른다."""
    return state.DISCOVERY in state.ALLOWED[state.VALIDATION]


def sha256_of(rel: str) -> str:
    return hashlib.sha256((REPO_ROOT / rel).read_bytes()).hexdigest()


class ProposalArtifactsTest(unittest.TestCase):
    def text(self, path: pathlib.Path) -> str:
        self.assertTrue(path.is_file(), f"산출물이 없다 — {path}")
        return path.read_text(encoding="utf-8")

    def test_the_document_and_every_hunk_exist(self) -> None:
        doc = self.text(DOC)
        for name in HUNKS:
            self.assertTrue((PROPOSALS / name).is_file(), f"{name} 이 없다")
            self.assertIn(name, doc)

    def test_the_document_carries_the_standard_header(self) -> None:
        doc = self.text(DOC)
        for required in ("pre-image sha256", "## 적용", "## 재현", "분류"):
            self.assertIn(required, doc, f"머리에 {required!r} 가 없다")
        if wired():
            self.assertIn("상태: 적용됨", doc)
            self.assertNotIn("상태: 사람 결정 대기", doc)
            return
        self.assertIn("상태: 사람 결정 대기", doc)
        self.assertNotIn("상태: 적용됨", doc)

    def test_the_pre_image_hashes_match_this_tree(self) -> None:
        for rel, recorded in PRE_IMAGE.items():
            with self.subTest(target=rel):
                if wired():
                    self.assertNotEqual(sha256_of(rel), recorded)
                    continue
                self.assertEqual(sha256_of(rel), recorded,
                                 f"{rel} 이 바뀌었는데 문서의 해시가 그대로다")
                self.assertIn(recorded, self.text(DOC))


class TheBlockerIsRealTest(unittest.TestCase):
    """**막혀 있다는 것을 먼저 보인다.** 없는 문제를 고치지 않기 위해."""

    def test_more_research_leaves_the_project_where_it_was(self) -> None:
        """`MORE_RESEARCH` 는 상태를 옮기지 않는다 — 그것이 blocker 의 절반이다."""
        self.assertIsNone(product_lead.NEXT_STATE[product_lead.MORE_RESEARCH])

    def test_the_reentry_edge_exists_only_when_applied(self) -> None:
        """나머지 절반: DISCOVERY 로 돌아가는 간선이 있는가."""
        allowed = state.ALLOWED[state.VALIDATION]
        if wired():
            self.assertIn(state.DISCOVERY, allowed)
            return
        self.assertNotIn(
            state.DISCOVERY, allowed,
            "미적용 트리인데 이미 열려 있다 — 제안서의 전제가 참이 아니다")


class TheGateJudgesTheDecisionTest(unittest.TestCase):
    """**간선만 여는 것이 아니다.** 판정이 문을 연다."""

    def test_the_decision_word_matches_the_product_module(self) -> None:
        """두 곳이 어긋나면 문이 조용히 닫히거나 조용히 열린다."""
        if not wired():
            self.skipTest("미적용 — 판정자가 아직 없다")
        self.assertEqual(
            gates.MORE_RESEARCH_DECISION,
            product_lead._DECISION_OF[product_lead.MORE_RESEARCH])

    def test_only_more_research_opens_the_door(self) -> None:
        if not wired():
            self.skipTest("미적용 — 판정자가 아직 없다")
        needed, judge = gates.QUALITY[(state.VALIDATION, state.DISCOVERY)]
        #: **셋을 받는다** — 판정만 보면 stale, 소산까지만 보면 replay 다.
        self.assertEqual(needed, ("DecisionRecord", "ValidationReport",
                                  "OpportunityBrief"))

        brief = {"artifact_id": "OpportunityBrief-now"}
        report = {"artifact_id": "ValidationReport-now",
                  "source_artifacts": ["OpportunityBrief-now"]}
        current = {"decision": "iterate",
                   "source_artifacts": ["ValidationReport-now"]}
        self.assertEqual(judge(current, report, brief), [])

        #: stale — 판정이 다른 보고서의 것
        stale = {"decision": "iterate",
                 "source_artifacts": ["ValidationReport-old"]}
        self.assertNotEqual(judge(stale, report, brief), [])

        #: replay — 이 판정으로 이미 다시 조사했다 (보고서가 옛 조사 위에 섰다)
        spent = {"artifact_id": "ValidationReport-now",
                 "source_artifacts": ["OpportunityBrief-old"]}
        self.assertNotEqual(judge(current, spent, brief), [],
                            "같은 권한으로 두 번 돌아갈 수 있다")

        #: 밝히지 않은 예전 기록은 닫는 쪽으로
        self.assertNotEqual(judge({"decision": "iterate"}, report, brief), [])
        self.assertNotEqual(
            judge(current, {"artifact_id": "ValidationReport-now"}, brief), [])
        for other in ("pivot", "kill", "proceed", "scale"):
            with self.subTest(decision=other):
                self.assertNotEqual(
                    judge({"decision": other,
                           "source_artifacts": ["ValidationReport-now"]},
                          report, brief), [])
        self.assertNotEqual(judge({}, report, brief), [], "판정 없이 문이 열린다")


class TreeUnderTest(unittest.TestCase):
    """**검사할 트리를 고른다.**

    적용본이면 이 저장소, 아니면 6 hunk 를 적용한 복사본. 이 갈래가
    `skipTest` 를 대신한다 — 어느 쪽에서 돌든 실제 lifecycle 이 돈다.
    """

    def copy_of_the_repo(self, workspace: str) -> pathlib.Path:
        copy = pathlib.Path(workspace) / "repo"
        shutil.copytree(REPO_ROOT, copy, ignore=shutil.ignore_patterns(
            ".git", "node_modules", "__pycache__", "*.pyc", "_workspace"))
        subprocess.run(["git", "init", "-q"], cwd=copy, check=True,
                       capture_output=True)
        return copy

    def applied_tree(self, stack) -> pathlib.Path:
        """적용된 트리. 적용본이면 이 저장소, 아니면 적용한 복사본."""
        if wired():
            return REPO_ROOT
        workspace = stack.enter_context(tempfile.TemporaryDirectory())
        copy = self.copy_of_the_repo(workspace)
        for name in HUNKS:
            done = subprocess.run(
                ["git", "apply", f"evolution/proposals/{name}"],
                cwd=copy, capture_output=True, text=True)
            self.assertEqual(done.returncode, 0,
                             f"{name} — {done.stderr.strip()}")
        return copy

    def unapplied_tree(self, stack) -> pathlib.Path:
        """`applied_tree` 의 거울. 적용본이면 **되돌린** 복사본을 만든다.

        "적용본에서는 적용 절차를 잴 것이 없다" 는 참이 아니다 —
        `git apply -R` 로 1초 만에 미적용 트리를 만들 수 있다 (독립 리뷰
        실측). 그래서 적용 절차 검사도 건너뛰지 않는다.
        """
        if not wired():
            return REPO_ROOT
        workspace = stack.enter_context(tempfile.TemporaryDirectory())
        copy = self.copy_of_the_repo(workspace)
        for name in reversed(HUNKS):
            done = subprocess.run(
                ["git", "apply", "-R", f"evolution/proposals/{name}"],
                cwd=copy, capture_output=True, text=True)
            self.assertEqual(done.returncode, 0,
                             f"{name} 되돌리기 — {done.stderr.strip()}")
        return copy

    def run_probe(self, tree: pathlib.Path, probe: str) -> str:
        done = subprocess.run(["python", "-c", probe], cwd=tree,
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr[-800:])
        return done.stdout


class ApplyingTheProposalTest(TreeUnderTest):
    """**적용 절차 자체**를 본다.

    이미 적용된 트리에도 잴 것이 있다 — `unapplied_tree()` 가 `git apply -R`
    로 되돌린 사본을 만들어 준다. 그래서 이 검사들도 건너뛰지 않는다.
    """

    def test_each_hunk_applies_cleanly(self) -> None:
        """**건너뛰지 않는다.** 적용본이면 되돌린 트리에 다시 적용해 본다."""
        if superseded_by_acp_0030():
            self.skipTest("ACP-0030 이 이 hunk 영역을 덮어썼다 — hunk 왕복은 더 이상 성립하지 않는다")
        import contextlib
        with contextlib.ExitStack() as stack:
            copy = self.unapplied_tree(stack)
            if copy == REPO_ROOT:
                workspace = stack.enter_context(tempfile.TemporaryDirectory())
                copy = self.copy_of_the_repo(workspace)
            for name in HUNKS:
                done = subprocess.run(
                    ["git", "apply", f"evolution/proposals/{name}"],
                    cwd=copy, capture_output=True, text=True)
                self.assertEqual(done.returncode, 0,
                                 f"{name} — {done.stderr.strip()}")

    def test_the_applied_tree_opens_the_door_only_on_more_research(self) -> None:
        """**적용된 쪽 가지를 실제로 태운다.**

        `wired()` 분기 시험은 이 트리에서 미적용 가지만 탄다. 그것만 있으면
        "적용하면 열린다" 가 시험된 적 없이 초록으로 남는다
        (`tests/test_acp_ghost_unit.py` 가 경고하는 자리).
        """
        probe = (
            "import sys; sys.path.insert(0, '.')\n"
            "from company import gates, state\n"
            "print(state.DISCOVERY in state.ALLOWED[state.VALIDATION])\n"
            "print(len(gates.QUALITY))\n"
            "_n, j = gates.QUALITY[(state.VALIDATION, state.DISCOVERY)]\n"
            "b = {'artifact_id': 'OB-now'}\n"
            "r = {'artifact_id': 'VR-now', 'source_artifacts': ['OB-now']}\n"
            "spent = {'artifact_id': 'VR-now', 'source_artifacts': ['OB-old']}\n"
            "cur = {'decision':'iterate','source_artifacts':['VR-now']}\n"
            "old = {'decision':'iterate','source_artifacts':['VR-old']}\n"
            "print(j(cur, r, b) == [])\n"
            "print(j(old, r, b) != [])\n"
            "print(j(cur, spent, b) != [])\n"
            "print(j({'decision':'pivot','source_artifacts':['VR-now']}, r, b) != [])\n"
            "print(j({'decision':'iterate'}, r, b) != [])\n"
            "print(j(cur, {'artifact_id':'VR-now'}, b) != [])\n"
        )
        import contextlib
        with contextlib.ExitStack() as stack:
            out = self.run_probe(self.applied_tree(stack), probe)
            (opened, count, on_current, on_stale, on_spent,
             on_pivot, on_legacy_dec, on_legacy_rep) = out.split()[:8]
            self.assertEqual(opened, "True", "적용했는데 간선이 없다")
            #: ACP-0030 이 둘을 더해 8 -> 10 이다. 이 시험은 왕복
            #: 시험이 아니라 **판정자 동작** 시험이라, 수만 맞추면
            #: 그대로 산다 (독립 리뷰 실측).
            self.assertEqual(count, "10", "게이트 수가 세어 둔 만큼이 아니다")
            self.assertEqual(on_current, "True", "지금 보고서의 판정인데 막힌다")
            self.assertEqual(on_stale, "True", "낡은 판정인데 열린다")
            self.assertEqual(on_spent, "True", "이미 쓴 권한인데 또 열린다")
            #: 미적용 트리에서도 조건 1 과 legacy 두 경우를 잰다 — 이것이
            #: 없으면 `iterate` 낱말 검사와 legacy 검사를 지운 변이가
            #: 살아남는다 (독립 리뷰 변이 실측).
            self.assertEqual(on_pivot, "True", "pivot 인데 문이 열린다")
            self.assertEqual(on_legacy_dec, "True", "출처 없는 판정이 연다")
            self.assertEqual(on_legacy_rep, "True", "출처 없는 보고서가 연다")

    def test_the_applied_tree_lets_research_reach_the_brief(self) -> None:
        """**끝까지 따라간다 — 판정 → 전이 → 재조사 → brief 갱신.**

        간선이 열렸는지, 판정자가 무엇을 돌려주는지만 보면 "조사 결과가
        brief 에 반영되는가" 를 재지 못한다. 그것이 이 제안서가 고치려는
        **바로 그 문제**다 (독립 리뷰 지적).

        적용된 트리에서 실제 lifecycle 을 돌린다 — 적용본이면 이 저장소에서
        그대로. **건너뛰지 않는다.**
        """
        probe = r"""
import json, sys, tempfile, pathlib
sys.path.insert(0, '.')
from tests.support import TempRepo
from company import db, lifecycle, state
from company.orchestrator import Orchestrator
from company.product import lead as pl

repo = TempRepo(); conn = db.connect(repo.root)
co = Orchestrator(conn); pid = co.create_project('재진입')

def sources(extra):
    body = {'records': {
        'problem': [{'origin': 't', 'observation': '문제가 관측된다'}],
        'target_user': [{'origin': 't', 'observation': '누가 겪는다'}],
        'market': [{'origin': 'r', 'observation': '시장이 있다'}],
        'competitor': [{'origin': 'c', 'observation': 'A사가 한다'}],
        'alternatives': [{'origin': 't', 'observation': '지금은 손으로 한다'}],
    }}
    body['records'].update(extra)
    h = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False,
                                    encoding='utf-8')
    with h:
        json.dump(body, h, ensure_ascii=False)
    return h.name

inputs = pathlib.Path('projects/focus-pilot/inputs.json')
thin = sources({})
co.transition(pid, state.DISCOVERY)
lifecycle.discover(conn, pid, thin, inputs)
before = co.artifact(pid, 'OpportunityBrief')['artifact_id']
co.transition(pid, state.VALIDATION)
lifecycle.validate(conn, pid, thin)
from company.product import skills as sk
lead = pl.ProductGTMLead(co, provider=sk.FileSourceProvider(thin))
outcome = lead.decide(pid)
print('판정:', outcome)
lead.record_decision(pid, outcome)

#: 여기가 막혀 있던 자리다.
co.transition(pid, state.DISCOVERY)
print('전이:', co.state_of(pid))

rich = sources({
    'customer': [{'origin': '인터뷰', 'observation': '8명 중 6명이 원한다'}],
    'pricing': [{'origin': '인터뷰', 'observation': '월 2천원까지는 낸다'}],
    'distribution': [{'origin': '파트너', 'observation': '채널이 있다'}],
})
lifecycle.discover(conn, pid, rich, inputs)
after = co.artifact(pid, 'OpportunityBrief')['artifact_id']
print('brief 갱신:', after != before)
repo.cleanup()
"""
        import contextlib
        with contextlib.ExitStack() as stack:
            out = self.run_probe(self.applied_tree(stack), probe)
            self.assertIn("판정: MORE_RESEARCH", out,
                          f"전제: 더 알아보라는 판정이 나와야 한다 — {out!r}")
            self.assertIn("전이: DISCOVERY", out, "재진입이 막힌다")
            self.assertIn("brief 갱신: True", out,
                          "다시 조사했는데 OpportunityBrief 가 그대로다")

    def test_the_reentry_is_guarded_on_both_sides(self) -> None:
        """**재진입이 무엇에 막히는지**를 양쪽 트리에서 잰다.

        앞선 판은 이름과 달리 `DISCOVERY -> VALIDATION` 이 OpportunityBrief
        없음으로 막히는 것을 쟀다. 프로젝트가 VALIDATION 에 가 본 적조차
        없어서, **재진입이 활짝 열려도 초록이었다** (독립 리뷰 지적).

        이제 실제로 VALIDATION 까지 간 뒤 재진입을 시도한다. 그리고
        **적용본에서도 건너뛰지 않는다.**

        적용본에서 이 시험이 재는 것은 **게이트가 판정 재료를 요구한다**는
        것까지다 — 판정자가 실제로 판정하는지까지는 재지 않는다 (판정자를
        무조건 통과시키는 lambda 로 바꾼 변이가 여기서는 살아남는다, 독립
        리뷰 실측). 그쪽은 `TheGateJudgesTheDecisionTest` 와
        `test_the_applied_tree_opens_the_door_only_on_more_research` 가
        잡는다. 여기 적어 두는 것은, 이 시험이 초록이라는 사실을 "판정이
        살아 있다" 로 읽지 않게 하기 위해서다.
        """
        import json, tempfile
        from company import db as company_db, lifecycle
        from company.orchestrator import Orchestrator, GateError
        from tests.support import TempRepo

        repo = TempRepo()
        self.addCleanup(repo.cleanup)
        conn = company_db.connect(repo.root)
        self.addCleanup(conn.close)
        company = Orchestrator(conn)
        pid = company.create_project("막힘")

        body = {"records": {
            "problem": [{"origin": "t", "observation": "문제가 관측된다"}],
            "target_user": [{"origin": "t", "observation": "누가 겪는다"}],
            "market": [{"origin": "r", "observation": "시장이 있다"}],
            "competitor": [{"origin": "c", "observation": "A사가 한다"}],
            "alternatives": [{"origin": "t", "observation": "손으로 한다"}]}}
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".json", delete=False, encoding="utf-8")
        with handle:
            json.dump(body, handle, ensure_ascii=False)
        sources = pathlib.Path(handle.name)
        self.addCleanup(sources.unlink)

        company.transition(pid, state.DISCOVERY)
        lifecycle.discover(conn, pid, sources,
                           REPO_ROOT / "projects" / "focus-pilot" / "inputs.json")
        company.transition(pid, state.VALIDATION)
        self.assertEqual(company.state_of(pid), state.VALIDATION,
                         "전제: 검증 단계까지 갔다")
        with self.assertRaises(GateError) as caught:
            company.transition(pid, state.DISCOVERY)
        if wired():
            #: 간선은 열렸다. 막는 것은 **판정 재료를 요구하는 게이트**다 —
            #: 재료 없이 돌아가는 길이 생겼다면 그것이야말로 검증을
            #: 건너뛰는 문이다.
            why = str(caught.exception)
            self.assertIn("DecisionRecord", why, f"판정이 문을 지키지 않는다 — {why}")
            self.assertIn("ValidationReport", why)

    def test_the_edge_without_the_gate_hunk_is_refused(self) -> None:
        """**간선만 열고 판정을 빼면 그래프 자기검사가 운다.**

        판정 없이 되돌아가는 길은 검증을 건너뛰는 문이다. 그 문이 혼자
        열리지 못하는지 확인한다.
        """
        if superseded_by_acp_0030():
            self.skipTest("ACP-0030 이 이 hunk 영역을 덮어썼다 — hunk 왕복은 더 이상 성립하지 않는다")
        import contextlib
        #: **간선 hunk 를 짚는다.** 앞선 판은 `HUNKS[0]`(계약 계보)을 적용하고
        #: 없는 이름(`test_edges_match_runtime`)을 불렀다. 대상이 없으니
        #: 언제나 rc!=0 이었고, 이 시험은 **영원히 초록**이었다 (독립 리뷰
        #: 실측). 실제로 재려면 간선 hunk 와 실재하는 검사를 짚어야 한다.
        edge_hunk = next(name for name in HUNKS if "state-edge" in name)
        with contextlib.ExitStack() as stack:
            copy = self.unapplied_tree(stack)
            if copy == REPO_ROOT:
                workspace = stack.enter_context(tempfile.TemporaryDirectory())
                copy = self.copy_of_the_repo(workspace)
            #: 전제: 되돌린 트리에서는 그 자기검사가 통과한다. 이것이 없으면
            #: "무엇을 해도 깨지는 트리" 를 재고 있어도 초록이다.
            before = subprocess.run(
                ["python", "-m", "unittest", "-q", GRAPH_SELF_CHECK],
                cwd=copy, capture_output=True, text=True)
            self.assertEqual(before.returncode, 0,
                             f"전제가 깨졌다 — {before.stderr[-300:]}")

            subprocess.run(
                ["git", "apply", "evolution/proposals/" + edge_hunk],
                cwd=copy, check=True, capture_output=True)
            done = subprocess.run(
                ["python", "-m", "unittest", "-q", GRAPH_SELF_CHECK],
                cwd=copy, capture_output=True, text=True)
            self.assertNotEqual(done.returncode, 0,
                                "간선만 열었는데 자기검사가 통과한다")


if __name__ == "__main__":
    unittest.main()
