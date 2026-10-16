"""ACP-0022 — 명세가 선 판정을 게이트가 보게 하는 제안이 준비돼 있는가.

`tests/test_acp_ghost_unit.py` · `test_acp_g1_contracts.py` 와 같은 방식이다.
산출물이 저장소 안에 있고 지금 트리와 맞는지 보고, **적용하지는 않는다.**

그리고 **F-03 을 실제로 재현한다.** `projects/focus-pilot` 의 추적된 파일로
1차(validated) 명세를 쓰고 2차(invalidated)로 보고서를 개정한 뒤, 게이트가 무엇을
하는지 본다 — 미적용이면 통과시키고 적용이면 막는다. **양쪽 다 초록이어야 한다.**
"""

from __future__ import annotations

import ast
import hashlib
import json
import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest

from company import contracts, db, gates, state
from company.orchestrator import Orchestrator
from company.product import inputs as project_inputs
from company.product import lineage, skills
from company.product.lead import ProductGTMLead
from tests.support import TempRepo

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
PROPOSALS = REPO_ROOT / "evolution" / "proposals"
DOC = PROPOSALS / "ACP-0022-g1-gates.md"
PILOT = REPO_ROOT / "projects" / "focus-pilot"

GATES_FILE = "company/" + "gates.py"
SETTINGS_FILE = ".claude/" + "settings.json"
GRAPH_FILE = "company/" + "graph/definition.py"
STAB_FILE = "tests/" + "test_company_stabilization.py"

#: 실측 (2026-08-28).
PRE_IMAGE = {
    GATES_FILE: ("a6381c4b3573957fcdb339912c00a5bc"
                 "248d395eb5f8d46e75e4c0ae9c108075"),
    SETTINGS_FILE: ("468158508f30977665af6ba129a130c8"
                    "3ee1fa8a4a04806eb12a0ecfc163c90a"),
    GRAPH_FILE: ("352bcee2ccffda9486da22f43720b9b7"
                 "890c1d8d35d7993eca5e85fb9b2006f4"),
    STAB_FILE: ("82554285213542d83df709bfc1b6c880"
                "81ec8454fce4bd14338bfcbd5e757c79"),
}

HUNKS = (
    "ACP-0022-hunk-A-gates-import.diff",
    "ACP-0022-hunk-B-gates-quality.diff",
    "ACP-0022-hunk-C-protect-judgement.diff",
    "ACP-0022-hunk-D1-graph-constant.diff",
    "ACP-0022-hunk-D2-graph-edge.diff",
    "ACP-0022-hunk-E-stabilization-count.diff",
)

#: G0 에서 이 자리의 관측 3건이 판정을 뒤집었다.
FLIPPING_TOPIC = "pricing"


def wired() -> bool:
    """ACP-0022 가 적용됐는가. **판정이 실제로 걸려 있는지**로 가른다."""
    return (state.VALIDATION, state.PRODUCT_READY) in gates.QUALITY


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
        #: **상태 문구는 트리를 따라간다.** 무조건 "사람 결정 대기" 를 요구하면,
        #: 적용된 뒤에도 문서가 거짓을 유지해야 통과한다 — 시험이 기록을
        #: 낡은 채로 붙들어 두는 셈이다. 위 pre-image 검사가 이미 같은 방식으로
        #: 갈라져 있고, 여기서도 같게 한다.
        if wired():
            self.assertIn("상태: 적용됨", doc,
                          "적용본인데 문서가 아직 미적용이라고 적고 있다")
            self.assertNotIn("상태: 사람 결정 대기", doc)
            return
        self.assertIn("상태: 사람 결정 대기", doc,
                      "미적용 트리인데 문서가 적용됐다고 적고 있다")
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

    def test_each_hunk_applies_cleanly_in_order(self) -> None:
        if wired():
            self.skipTest("적용본이다 — 순서 검사는 미적용 트리의 것이다")
        with tempfile.TemporaryDirectory() as workspace:
            copy = pathlib.Path(workspace) / "repo"
            shutil.copytree(REPO_ROOT, copy, ignore=shutil.ignore_patterns(
                ".git", "node_modules", "__pycache__", "*.pyc", "_workspace"))
            subprocess.run(["git", "init", "-q"], cwd=copy, check=True,
                           capture_output=True)
            for name in HUNKS:
                done = subprocess.run(
                    ["git", "apply", f"evolution/proposals/{name}"],
                    cwd=copy, capture_output=True, text=True)
                self.assertEqual(done.returncode, 0,
                                 f"{name} — {done.stderr.strip()}")

    def test_wiring_without_the_graph_hunk_breaks_the_self_check(self) -> None:
        """**B 만 적용하고 D2 를 빼면 저장소 자기검사가 운다.**

        이것이 task #154 첫 판의 반려 사유였다. 배선은 두 곳에 적혀야 하고
        한 곳만 고치면 대조 검사가 바로 잡는다 — 그 대조가 실제로 도는지를
        여기서 확인한다.
        """
        if wired():
            self.skipTest("적용본이다 — 이 시험은 미적용 트리의 것이다")
        partial = [name for name in HUNKS if "graph" not in name]
        with tempfile.TemporaryDirectory() as workspace:
            copy = pathlib.Path(workspace) / "repo"
            shutil.copytree(REPO_ROOT, copy, ignore=shutil.ignore_patterns(
                ".git", "node_modules", "__pycache__", "*.pyc", "_workspace"))
            subprocess.run(["git", "init", "-q"], cwd=copy, check=True,
                           capture_output=True)
            for name in partial:
                subprocess.run(["git", "apply", f"evolution/proposals/{name}"],
                               cwd=copy, check=True, capture_output=True)
            half = subprocess.run(
                ["python", "-m", "unittest", "tests.test_company_graph", "-q"],
                cwd=copy, capture_output=True, text=True)
            self.assertNotEqual(half.returncode, 0,
                                "그래프 hunk 없이도 조용하다면 대조 검사가 없는 것이다")
            self.assertIn("VALIDATION -> PRODUCT_READY", half.stderr)

            for name in HUNKS:
                if name in partial:
                    continue
                subprocess.run(["git", "apply", f"evolution/proposals/{name}"],
                               cwd=copy, check=True, capture_output=True)
            whole = subprocess.run(
                ["python", "-m", "unittest", "tests.test_company_graph", "-q"],
                cwd=copy, capture_output=True, text=True)
            self.assertEqual(whole.returncode, 0,
                             f"다 적용해도 운다:\n{whole.stderr[-2000:]}")

    def test_the_applied_tree_leaves_the_counting_test_counting(self) -> None:
        """**hunk E 는 세는 것을 그만두게 하지 않는다.**

        배선이 늘면 `len(QUALITY)` 를 세는 시험이 깨진다. 고치는 방법은 둘이고
        하나는 함정이다 — 수를 올리거나(정직), 세지 않게 바꾸거나(그 시험이
        지키던 것을 버린다). 어느 쪽을 골랐는지 시험이 확인한다.
        """
        diff = (PROPOSALS / "ACP-0022-hunk-E-stabilization-count.diff").read_text(
            encoding="utf-8")
        added = [line[1:] for line in diff.splitlines()
                 if line.startswith("+") and not line.startswith("+++")]
        removed = [line[1:] for line in diff.splitlines()
                   if line.startswith("-") and not line.startswith("---")]
        self.assertIn("self.assertEqual(len(gates.QUALITY), 7)",
                      [line.strip() for line in added])
        self.assertIn("self.assertEqual(len(gates.QUALITY), 6)",
                      [line.strip() for line in removed])
        for banned in ("assertGreater", "assertLess", "assertIn(", "skipTest"):
            self.assertNotIn(banned, "\n".join(added),
                             f"세는 대신 {banned} 로 바꿨다 — 지키던 것을 버린 것이다")

    def test_the_applied_tree_breaks_nothing_it_did_not_announce(self) -> None:
        """적용본에서 **문서가 이름을 댄 것 말고는** 깨지지 않는다.

        task #154 첫 판은 영향 범위 표의 적용 칸이 비어 있었다. 숫자를 적는 것과
        그 숫자가 진짜인 것은 다르므로, 문서가 댄 이름을 여기서 다시 돌린다.
        """
        if wired():
            self.skipTest("이미 적용본이다")
        with tempfile.TemporaryDirectory() as workspace:
            copy = pathlib.Path(workspace) / "repo"
            shutil.copytree(REPO_ROOT, copy, ignore=shutil.ignore_patterns(
                ".git", "node_modules", "__pycache__", "*.pyc",
                "*-journal", "*-wal", "*-shm"))
            subprocess.run(["git", "init", "-q"], cwd=copy, check=True,
                           capture_output=True)
            for name in HUNKS:
                subprocess.run(["git", "apply", f"evolution/proposals/{name}"],
                               cwd=copy, check=True, capture_output=True)
            done = subprocess.run(
                ["python", "-m", "unittest",
                 "tests.test_company_graph", "tests.test_company_stabilization",
                 "tests.test_company_lineage", "-q"],
                cwd=copy, capture_output=True, text=True)
            #: 사본은 진짜 git 저장소가 아니라 이 한 건은 대조군에서도 난다.
            noise = "test_the_project_inputs_are_tracked_by_git"
            broke = [line for line in done.stderr.splitlines()
                     if line.startswith(("FAIL:", "ERROR:")) and noise not in line]
            self.assertEqual(broke, [], "예고하지 않은 것이 깨졌다:\n"
                             + done.stderr[-2000:])

    def test_the_rules_are_classified_and_grounded(self) -> None:
        """규칙마다 종류와 실측이 적혀 있어야 한다."""
        doc = self.text(DOC)
        for word in ("정합성", "소산", "F-03"):
            self.assertIn(word, doc, f"{word!r} 이 문서에 없다")

    def test_the_document_says_it_adds_no_threshold(self) -> None:
        self.assertIn("count/coverage", self.text(DOC))

    def test_the_document_explains_the_dependency_on_acp0021(self) -> None:
        doc = self.text(DOC)
        self.assertIn("ACP-0021", doc)
        self.assertIn("독립", doc, "두 제안의 순서 관계가 없다")

    def test_the_document_records_why_sufficiency_is_untouched(self) -> None:
        """완료 조건이 요구한 변경을 **하지 않은** 이유가 있어야 한다.

        낱말이 아니라 **근거 수치**를 본다. "불필요하다" 는 주장이고,
        `assumption=2 -> 0` 은 관측이다. 주장만 재면 절을 지워도 남은 낱말에
        걸려 통과한다 (실측: 제목만 지운 변이가 살아남았다).
        """
        doc = self.text(DOC)
        self.assertIn("SUFFICIENCY", doc)
        for measured in ("assumption=2", "assumption=0"):
            self.assertIn(measured, doc,
                          f"SUFFICIENCY 를 고치지 않은 근거 {measured!r} 가 없다")

    def test_the_document_records_the_blast_radius_it_avoided(self) -> None:
        """넣지 않은 규칙의 근거도 수치여야 한다."""
        doc = self.text(DOC)
        for measured in ("2916", "226", "223"):
            self.assertIn(measured, doc,
                          f"영향 범위 실측 {measured!r} 가 문서에 없다")

    def test_the_proposal_is_not_applied_by_this_repository_itself(self) -> None:
        self.assertIn("에이전트는 적용하지 않았다", self.text(DOC))


class TheHunksAddNoThresholdTest(unittest.TestCase):
    """새 count/coverage 임계값이 0개다 — diff 를 직접 읽어 확인한다.

    **규칙을 나르는 hunk와 세는 자리를 고치는 hunk를 가른다.** hunk E 는
    `tests/` 만 건드리고 `len(QUALITY)` 를 6 에서 7 로 올린다 — 그것은 판정
    임계값이 아니라 **이 변경이 세어 둔 자리를 함께 옮기는 것**이다. 가르지
    않으면 둘 중 하나를 포기해야 한다: E 를 넣지 못하거나(적용본이 빨갛다),
    검사를 통째로 끄거나(진짜 임계값이 들어와도 모른다).

    그래서 검사를 끄는 대신 **E 가 실제로 그것만 하는지**를 따로 못박는다.
    """

    #: 규칙을 나르는 hunk. 판정 코드가 여기서 나온다.
    RULE_HUNKS = tuple(name for name in HUNKS if "stabilization" not in name)
    COUNT_HUNK = "ACP-0022-hunk-E-stabilization-count.diff"

    def added_lines(self, names) -> list[str]:
        lines: list[str] = []
        for name in names:
            for line in (PROPOSALS / name).read_text(encoding="utf-8").splitlines():
                if line.startswith("+") and not line.startswith("+++"):
                    lines.append(line[1:])
        return lines

    #: 정수 · 소수 · 부호 붙은 수를 모두 잡는다. 앞선 판은 `\d+` 를 양쪽에서
    #: `[\w.\-]` 로 막아 **`0.75` 와 `-1` 을 통째로 놓쳤다** — 임계값이 가장
    #: 잘 쓰는 모양이 정확히 그 둘이다 (리뷰 실측: `MIN_COVERAGE = 0.75` 를
    #: 심어도 25건이 초록이었다). 식별자 안의 숫자(`x2`, `sha256`)만 뺀다 —
    #: 앞이 **글자·밑줄·숫자·점** 중 무엇이어도 식별자 안이다. 숫자를 빼면
    #: `sha256` 의 `56` 이 임계값으로 잡힌다 (자체 실측).
    NUMBER = re.compile(r"(?<![A-Za-z_0-9.])[-+]?(?:\d+(?:\.\d+)?|\.\d+)")

    def numerals(self, lines) -> list[str]:
        found = []
        for line in lines:
            body = line.split("#", 1)[0]          # 주석 안의 실측 숫자는 규칙이 아니다
            found.extend(self.NUMBER.findall(body))
        return found

    def test_no_numeric_literal_is_introduced_by_a_rule_hunk(self) -> None:
        found = self.numerals(self.added_lines(self.RULE_HUNKS))
        self.assertEqual(found, [], f"판정 hunk 의 추가된 줄에 숫자 상수가 있다: {found}")

    def test_every_hunk_is_either_a_rule_hunk_or_the_counting_one(self) -> None:
        """면제가 하나뿐이라는 것을 못박는다 — 늘어나면 여기서 걸린다."""
        self.assertEqual(set(HUNKS) - set(self.RULE_HUNKS), {self.COUNT_HUNK})

    def test_the_counting_hunk_touches_only_the_counting_test(self) -> None:
        """면제받은 hunk 가 면제 범위 밖으로 나가지 않는지 본다."""
        diff = (PROPOSALS / self.COUNT_HUNK).read_text(encoding="utf-8")
        targets = {line.split()[-1].lstrip("b/")
                   for line in diff.splitlines() if line.startswith("+++ ")}
        self.assertEqual(targets, {"tests/test_company_stabilization.py"})
        self.assertNotIn("company/", "\n".join(
            line for line in diff.splitlines() if line.startswith("+")
            and not line.startswith("+++")))

    def test_the_counting_hunk_only_moves_the_count(self) -> None:
        """숫자가 6 -> 7 하나뿐인지 본다. 다른 수를 끼워 넣으면 걸린다."""
        added = self.added_lines([self.COUNT_HUNK])
        code = [line for line in added if line.strip().startswith("self.assert")]
        self.assertEqual(self.numerals(code), ["7"], code)

    def test_the_applied_gate_module_actually_imports(self) -> None:
        """**적용본을 실제로 불러 본다.**

        전에는 `ast.parse(...) if False else None` 이라 한 번도 돌지 않았다 —
        hunk 의 닫는 괄호 하나를 지워도 18건이 전부 초록이었다 (task #154 리뷰
        실측). 문법이 성립하는지는 **파서에게 물어야** 알 수 있고, 파서에게
        물으려면 실제로 불러야 한다.
        """
        if wired():
            self.skipTest("이미 적용본이다 — 다른 시험이 그 사실을 확인한다")
        with tempfile.TemporaryDirectory() as workspace:
            copy = pathlib.Path(workspace) / "repo"
            shutil.copytree(REPO_ROOT, copy, ignore=shutil.ignore_patterns(
                ".git", "node_modules", "__pycache__", "*.pyc", "_workspace"))
            subprocess.run(["git", "init", "-q"], cwd=copy, check=True,
                           capture_output=True)
            for name in HUNKS:
                subprocess.run(["git", "apply", f"evolution/proposals/{name}"],
                               cwd=copy, check=True, capture_output=True)
            probe = copy / "probe_gate.py"
            probe.write_text(
                "import sys; sys.path.insert(0, '.')\n"
                "from company import gates, state\n"
                "key = (state.VALIDATION, state.PRODUCT_READY)\n"
                "print('wired' if key in gates.QUALITY else 'missing')\n"
                "print(gates.QUALITY[key][1].__name__)\n",
                encoding="utf-8")
            done = subprocess.run(["python", "probe_gate.py"], cwd=copy,
                                  capture_output=True, text=True)
            self.assertEqual(done.returncode, 0,
                             f"적용본에서 게이트 모듈을 불러올 수 없다:\n{done.stderr}")
            self.assertEqual(done.stdout.split(),
                             ["wired", "gate_problems"],
                             "배선이 이름부터 어긋난다")


class TheF03ScenarioTest(unittest.TestCase):
    """**F-03 을 실제로 만들고** 게이트가 무엇을 하는지 본다.

    fixture 를 손으로 적지 않는다 — `projects/focus-pilot` 의 추적된 파일이
    시나리오의 입력이다.
    """

    def setUp(self) -> None:
        self.repo = TempRepo()
        self.addCleanup(self.repo.cleanup)
        self.conn = db.connect(self.repo.root)
        self.addCleanup(self.conn.close)
        self.company = Orchestrator(self.conn)
        self.project_id = self.company.create_project("집중 세션 웹앱")
        self.company.transition(self.project_id, state.DISCOVERY)
        self.given = project_inputs.load(PILOT / "inputs.json")
        self.records = json.loads(
            (PILOT / "sources.json").read_text(encoding="utf-8"))["records"]

    def provider(self, rows: dict) -> skills.FileSourceProvider:
        handle = tempfile.NamedTemporaryFile(
            "w", suffix=".json", delete=False, encoding="utf-8")
        with handle:
            json.dump({"records": rows}, handle, ensure_ascii=False)
        path = pathlib.Path(handle.name)
        self.addCleanup(path.unlink)
        return skills.FileSourceProvider(path)

    def reach_the_stale_state(self):
        """1차(validated)로 명세를 쓰고, 2차(invalidated)로 보고서를 개정한다."""
        first = {topic: rows for topic, rows in self.records.items()
                 if topic != FLIPPING_TOPIC}
        lead = ProductGTMLead(self.company, self.provider(first))
        lead.discover(self.project_id, self.given.founder_goal)
        self.company.transition(self.project_id, state.VALIDATION)
        report = lead.validate(self.project_id)
        self.assertEqual(report["verdict"], "validated", "전제가 성립하지 않는다")
        spec = lead.specify(
            self.project_id, features=self.given.features,
            success_criteria=self.given.success_criteria,
            non_goals=self.given.non_goals, insights=self.given.insights,
            constraints=self.given.constraints)

        second = ProductGTMLead(
            self.company, self.provider(self.records)).validate(self.project_id)
        self.assertEqual(second["verdict"], "invalidated", "전제가 성립하지 않는다")
        return spec, second

    def test_the_judgement_function_always_sees_two_problems(self) -> None:
        """판정 함수는 적용 여부와 무관하게 안다. 모르는 것은 게이트다."""
        spec, second = self.reach_the_stale_state()
        self.assertEqual(len(lineage.problems(spec, second)), 2)

    def test_the_gate_blocks_only_when_the_proposal_is_applied(self) -> None:
        """**F-03 이 뒤집히는 자리다.**"""
        _spec, second = self.reach_the_stale_state()
        result = gates.evaluate(self.conn, self.project_id, state.PRODUCT_READY)

        if not wired():
            self.assertTrue(result.ok,
                            "배선하지 않았는데 막는다 — 전제가 바뀌었다")
            return

        self.assertFalse(result.ok, "적용본인데 통과시킨다")
        joined = " ".join(result.reasons)
        self.assertIn("invalidated", joined, "막은 이유에 판정 값이 없다")
        self.assertIn(second["artifact_id"], joined,
                      "막은 이유에 지금 보고서 id 가 없다")

    def test_the_gate_rule_itself_sees_both_problems(self) -> None:
        """**소산 분기를 못박는다.**

        앞의 시험들이 `spec={}` 만 쓰면 `gate_problems` 가 소산 규칙을 통째로
        버려도 통과한다 (task #154 리뷰 실측 — 그 변이가 살아남았다). 소산을
        **밝힌** 명세로 재야 그 분기가 재진다.
        """
        spec, second = self.reach_the_stale_state()
        self.assertNotEqual(lineage.sources_of(spec), [],
                            "전제가 성립하지 않는다 — 명세가 출처를 안 밝혔다")
        found = lineage.gate_problems(spec, second)
        self.assertEqual(len(found), 2, f"{found}")
        self.assertTrue(any("invalidated" in why for why in found))
        #: **두 artifact_id 가 다 나와야 한다.** 하나만 보면 "명세의 출처는
        #: [...] 인데" 절을 통째로 지워도 통과한다 (리뷰 F-4).
        self.assertTrue(any(second["artifact_id"] in why for why in found),
                        f"지금 보고서를 가리키지 않는다: {found}")
        stated = lineage.sources_of(spec)[0]
        self.assertTrue(any(stated in why for why in found),
                        f"명세가 밝힌 출처가 이유에 없다: {found}")

    def test_a_spec_without_lineage_is_not_blocked_by_lineage(self) -> None:
        """**넣지 않은 규칙** — 밝히지 않은 소산은 막지 않는다.

        막으면 G1 이전 기록 전부가 소급해 무효가 된다 (실측: 전체 회귀에서
        §영향 범위 참고). 그리고 "밝히지 않았다" 는 G0 이 증명한 것이 아니다.
        """
        report = {"artifact_id": "R-1", "verdict": "validated"}
        self.assertEqual(lineage.gate_problems({}, report), [])
        self.assertNotEqual(lineage.problems({}, report), [],
                            "쓰는 시점 검사까지 느슨해졌다")

    def test_a_bad_verdict_is_blocked_even_without_lineage(self) -> None:
        """느슨해진 것은 소산뿐이다. 판정은 여전히 본다."""
        report = {"artifact_id": "R-1", "verdict": "invalidated"}
        found = lineage.gate_problems({}, report)
        self.assertEqual(len(found), 1)
        self.assertIn("invalidated", found[0])


class TheConstitutionIsUntouchedTest(unittest.TestCase):
    """저장소 자신은 제안을 적용하지 않았다."""

    def test_the_target_files_are_unchanged(self) -> None:
        if wired():
            self.skipTest("사람이 적용했다 — 그때는 해시가 달라지는 것이 맞다")
        for rel, recorded in PRE_IMAGE.items():
            with self.subTest(target=rel):
                self.assertEqual(sha256_of(rel), recorded)

    def test_the_judgement_module_is_not_protected_yet(self) -> None:
        """hunk C 가 적용되면 이 사실이 뒤집힌다."""
        settings = (REPO_ROOT / SETTINGS_FILE).read_text(encoding="utf-8")
        protected = "company/product/lineage.py" in settings
        self.assertEqual(protected, wired(),
                         "배선과 쓰기 잠금이 따로 논다 — 판정을 고칠 수 있으면 "
                         "게이트를 우회할 수 있다")


if __name__ == "__main__":
    unittest.main()
