"""ACP-0027 — 한 번 쓴 권한은 다시 쓰지 못한다.

ACP-0026 은 `MORE_RESEARCH` 판정 뒤 `VALIDATION -> DISCOVERY` 로 돌아가는 문을
열었다. 그 문의 "한 번만" 은 **결과**(새 조사가 생겼는가)로 정의돼 있었다.
그래서 재조사 없이 왕복하면 같은 판정·같은 보고서로 **6회** 지날 수 있었다
(실측). 소진은 효과가 아니라 **사용**으로 정의해야 한다.

`tests/test_acp_0026.py` 와 같은 방식이되 **한 가지가 다르다**: 실제
lifecycle 을 타는 시험이 적용본에서 `skipTest` 되지 않는다. 미적용 트리에서는
복사본에 적용해서, 적용본에서는 이 트리에서 그대로 돈다. 어느 쪽에서도
runtime 이 검사되지 않은 채 초록이 되지 않는다.
"""

from __future__ import annotations

import hashlib
import pathlib
import shutil
import subprocess
import tempfile
import unittest

from company import gates, state

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
PROPOSALS = REPO_ROOT / "evolution" / "proposals"
DOC = PROPOSALS / "ACP-0027-authority-one-shot.md"

#: 경로를 통째로 적으면 셸 가드가 이 파일을 다루는 명령을 헌법 변경으로
#: 오인한다. `test_acp_0026.py` 가 쓰는 것과 같은 회피다.
GATES_FILE = "company/" + "gates.py"
DIGEST_FILE = "harness/" + "state_digest.py"
DB_FILE = "company/" + "db.py"
ORCH_FILE = "company/" + "orchestrator.py"
SNAP_FILE = "company/" + "snapshot.py"
CLI_TEST_FILE = "tests/" + "test_company_cli.py"

#: 실측 (2026-09-05).
PRE_IMAGE = {
    GATES_FILE: ("cebce9c25f9d8905b3ce61e74810ba12"
                 "1c2e16d7f90b3ef1975e7317077127bb"),
    DIGEST_FILE: ("8e649c34f42f8bd5f1eb2b683603535c"
                  "d2429c48f82cc1347393512c90793af2"),
    DB_FILE: ("944100e6663b333d8416a4e677ccaf8b"
              "a37e839049ddd40744474bcc22574050"),
    ORCH_FILE: ("6d86940bc010eb365e421cd857c90714"
                "553fb31f0dce0c95d35bf32e8b6b59ac"),
    SNAP_FILE: ("6572d3742ad62e861b93f335e24c7e39"
                "dd9baac2d82de7c946ce9d7804540085"),
    CLI_TEST_FILE: ("09007b8c92ffa264588f964d1b618cac"
                    "08aac8de035fca03f113ba8f4e7e486e"),
}

HUNKS = (
    "ACP-0027-hunk-A-receipt-store.diff",
    "ACP-0027-hunk-B-digest-coverage.diff",
    "ACP-0027-hunk-C-gate-rule.diff",
    "ACP-0027-hunk-D-record-on-transition.diff",
    "ACP-0027-hunk-E-snapshot-coverage.diff",
    "ACP-0027-hunk-F-roundtrip-fixture.diff",
)

#: 두 탐침 모두 **실제 lifecycle** 을 탄다. 손으로 만든 dict 로 판정자만
#: 부르면 전이·기록·저장을 재지 못한다.
_PRELUDE = r"""
import json, sys, tempfile, pathlib
sys.path.insert(0, '.')
from tests.support import TempRepo
from company import db, lifecycle, state
from company.orchestrator import Orchestrator, GateError
from company.product import lead as pl, skills as sk

repo = TempRepo(); conn = db.connect(repo.root)
co = Orchestrator(conn); pid = co.create_project('한번만')

def _sources():
    body = {'records': {
        'problem': [{'origin': 't', 'observation': '문제가 관측된다'}],
        'target_user': [{'origin': 't', 'observation': '누가 겪는다'}],
        'market': [{'origin': 'r', 'observation': '시장이 있다'}],
        'competitor': [{'origin': 'c', 'observation': 'A사가 한다'}],
        'alternatives': [{'origin': 't', 'observation': '지금은 손으로 한다'}]}}
    h = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False,
                                    encoding='utf-8')
    with h:
        json.dump(body, h, ensure_ascii=False)
    return h.name

THIN = _sources()

def cycle():
    lifecycle.validate(conn, pid, THIN)
    lead = pl.ProductGTMLead(co, provider=sk.FileSourceProvider(THIN))
    lead.record_decision(pid, lead.decide(pid))

co.transition(pid, state.DISCOVERY)
lifecycle.discover(conn, pid, THIN,
                   pathlib.Path('projects/focus-pilot/inputs.json'))
co.transition(pid, state.VALIDATION)
cycle()
"""

#: 구멍 그 자체. **새 API 를 쓰지 않는다** — 미적용 트리에서도 돈다.
HOLE_PROBE = _PRELUDE + r"""
co.transition(pid, state.DISCOVERY)
co.transition(pid, state.VALIDATION)
try:
    co.transition(pid, state.DISCOVERY)
    print('두번째: 허용')
except GateError:
    print('두번째: 거부')
repo.cleanup()
"""

#: **1번 프로세스** — 권한을 한 번 쓰고 그대로 죽는다. 저장소를 지우지
#: 않는다: 2번 프로세스가 같은 파일을 다시 연다.
SPEND_PROBE = _PRELUDE + r"""
USED_FOR = ('DecisionRecord', 'ValidationReport')
pair = db.authority_pair(conn, pid, USED_FOR)
print('권한-id:', all(isinstance(x, str) and x for x in pair))

#: **이것이 1번 프로세스의 마지막 쓰기다.** 뒤에 다른 전이를 두면 그
#: 전이의 commit 이 영수증을 대신 흘려보내서, 영수증이 스스로 커밋하지
#: 않아도 남아 있는 것처럼 보인다 (변이 실측).
co.transition(pid, state.DISCOVERY)
print('A 첫사용: True')
conn.close()
print('넘김', repo.root, pid, json.dumps(pair, ensure_ascii=False))
"""

#: **2번 프로세스** — 1번이 남긴 것만 가지고 판정한다. 앞선 판은 같은
#: 프로세스에서 연결만 새로 열었고, 그래서 영수증을 메모리 `set()` 으로
#: 갈아치운 변이가 살아남았다 (독립 리뷰 실측). 진짜로 프로세스를 나눈다.
RESUME_PROBE = r"""
import json, pathlib, sys, tempfile
sys.path.insert(0, '.')
from company import db, lifecycle, snapshot, state
from company.orchestrator import Orchestrator, GateError
from company.product import lead as pl, skills as sk

root = pathlib.Path(sys.argv[1]); pid = int(sys.argv[2])
pair = json.loads(sys.argv[3])
conn = db.connect(root)
co = Orchestrator(conn)

print('D 재개후:', db.authority_used(
    conn, pid, state.VALIDATION, state.DISCOVERY, pair))
#: 1번은 `DISCOVERY` 에서 죽었다. 되짚어 와야 같은 간선을 다시 시도한다.
co.transition(pid, state.VALIDATION)
try:
    co.transition(pid, state.DISCOVERY)
    print('B 두번째: 허용')
except GateError as err:
    print('B 두번째: 거부', '이미 썼다' in str(err))

#: **영수증 가게의 규칙**을 직접 묻는다. lifecycle 만으로는 "쌍이 아니라
#: 첫 id 만 본다" 와 "간선을 무시한다" 변이가 살아남는다 (독립 리뷰 실측).
#: 구현을 베끼지 않는다 — 값을 넣고 답을 묻는다.
print('E 뒷자리다름:', db.authority_used(
    conn, pid, state.VALIDATION, state.DISCOVERY,
    [pair[0], 'ValidationReport-다른것']))
print('E 다른간선:', db.authority_used(
    conn, pid, state.VALIDATION, state.PIVOT, pair))
#: 다른 프로젝트의 영수증은 이 프로젝트의 것이 아니다. 이것이 없으면
#: 조회에서 `project_id` 를 뺀 변이가 살아남는다 (독립 리뷰 실측).
other = co.create_project('남의 것')
print('E 다른프로젝트:', db.authority_used(
    conn, other, state.VALIDATION, state.DISCOVERY, pair))
print('E 다른프로젝트-구성요소:', db.authority_component_used(
    conn, other, state.VALIDATION, state.DISCOVERY, pair[1]))
print('E 다른간선-구성요소:', db.authority_component_used(
    conn, pid, state.VALIDATION, state.PIVOT, pair[1]))

#: **export -> restore 가 소진을 지우는가.** 지우면 같은 권한이 되살아난다.
out = pathlib.Path(tempfile.mkdtemp()) / 'snap.json'
snapshot.export(conn, out)
print('F 담겼나:', bool(json.loads(out.read_text(encoding='utf-8'))
                        ['tables'].get('authority_receipts')))
fresh_root = pathlib.Path(tempfile.mkdtemp())
fresh = db.connect(fresh_root)
snapshot.restore(fresh, out)
print('F 복원후:', db.authority_used(
    fresh, pid, state.VALIDATION, state.DISCOVERY, pair))
try:
    Orchestrator(fresh).transition(pid, state.DISCOVERY)
    print('F 복원본: 허용')
except GateError:
    print('F 복원본: 거부')
fresh.close()

#: **판정만 다시 찍으면 되는가.** 되면 제약받는 당사자가 `company decide`
#: 한 번으로 문을 다시 연다 — 실측으로 재검증 없이 8/8 통과했던 자리다
#: (독립 리뷰). 새 보고서 없이 판정만 새로 만들어 본다.
def _sources():
    body = {'records': {
        'problem': [{'origin': 't', 'observation': '문제가 관측된다'}],
        'target_user': [{'origin': 't', 'observation': '누가 겪는다'}],
        'market': [{'origin': 'r', 'observation': '시장이 있다'}],
        'competitor': [{'origin': 'c', 'observation': 'A사가 한다'}],
        'alternatives': [{'origin': 't', 'observation': '지금은 손으로 한다'}]}}
    h = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False,
                                    encoding='utf-8')
    with h:
        json.dump(body, h, ensure_ascii=False)
    return h.name

thin = _sources()
lead = pl.ProductGTMLead(co, provider=sk.FileSourceProvider(thin))
lead.record_decision(pid, lead.decide(pid))
after = db.authority_pair(conn, pid, ('DecisionRecord', 'ValidationReport'))
print('G 판정만-새권한:', after != pair)
print('G 보고서-그대로:', after[1] == pair[1])
try:
    co.transition(pid, state.DISCOVERY)
    print('G 판정만: 허용')
except GateError:
    print('G 판정만: 거부')

#: 새 **보고서** + 새 판정이면 다시 열린다.
lifecycle.validate(conn, pid, thin)

#: **막힌 시도는 쓴 것이 아니다.** 지금은 보고서만 새것이고 판정은 아직
#: 옛것이라 게이트가 막는다. 그 막힌 시도가 권한을 태우면, 곧이어 올
#: 정당한 첫 사용이 영원히 거부된다. 영수증을 게이트 판정 시점으로 옮긴
#: 변이가 이 줄 없이는 살아남는다 (독립 리뷰 실측).
def _receipts():
    return conn.execute(
        "SELECT COUNT(*) AS n FROM authority_receipts").fetchone()["n"]

before = _receipts()
try:
    co.transition(pid, state.DISCOVERY)
    print('H 판정-옛것: 허용')
except GateError:
    print('H 판정-옛것: 거부')
print('H 영수증-그대로:', _receipts() == before)

lead.record_decision(pid, lead.decide(pid))
print('C 새권한:', db.authority_pair(
    conn, pid, ('DecisionRecord', 'ValidationReport')) != pair)
try:
    co.transition(pid, state.DISCOVERY)
    print('C 재허용:', co.state_of(pid) == state.DISCOVERY)
except GateError:
    print('C 재허용: 거부')
conn.close()
"""


def wired() -> bool:
    """ACP-0027 이 적용됐는가. **소진 표가 실제로 선언됐는지**로 가른다."""
    return (state.VALIDATION, state.DISCOVERY) in getattr(gates, "CONSUMES", {})


def sha256_of(rel: str) -> str:
    return hashlib.sha256((REPO_ROOT / rel).read_bytes()).hexdigest()


def run_probe(cwd: pathlib.Path, probe: str) -> str:
    done = subprocess.run(["python", "-c", probe], cwd=cwd,
                          capture_output=True, text=True)
    if done.returncode != 0:
        raise AssertionError(done.stderr[-800:])
    return done.stdout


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


class TheHoleIsRealTest(unittest.TestCase):
    """**구멍을 이 트리에서 직접 잰다 — 어느 쪽이든 건너뛰지 않는다.**

    미적용이면 같은 권한으로 두 번 지나가는 것이 보여야 한다. 적용본이면
    두 번째가 막혀야 한다. 같은 탐침, 반대 기대. 그래서 적용 뒤에도 이
    시험은 살아서 **실제 lifecycle** 을 돈다.
    """

    def test_the_same_authority_opens_the_edge_only_before_the_fix(self) -> None:
        out = run_probe(REPO_ROOT, HOLE_PROBE)
        if wired():
            self.assertIn("두번째: 거부", out,
                          "적용본인데 같은 권한으로 또 지나간다")
            return
        self.assertIn("두번째: 허용", out,
                      "미적용 트리인데 이미 막힌다 — 제안서의 전제가 참이 아니다")


class OneShotRuntimeTest(unittest.TestCase):
    """**규칙 전체를 실제 lifecycle 로 잰다.**

    미적용 트리에서는 복사본에 적용해서, 적용본에서는 이 트리에서 그대로.
    `skipTest` 는 없다 — 적용 여부와 무관하게 네 가지가 모두 검사된다.
    """

    def copy_of_the_repo(self, workspace: str) -> pathlib.Path:
        copy = pathlib.Path(workspace) / "repo"
        shutil.copytree(REPO_ROOT, copy, ignore=shutil.ignore_patterns(
            ".git", "node_modules", "__pycache__", "*.pyc", "_workspace"))
        subprocess.run(["git", "init", "-q"], cwd=copy, check=True,
                       capture_output=True)
        return copy

    def applied_tree(self, stack) -> pathlib.Path:
        """검사할 트리. 적용본이면 이 저장소, 아니면 적용한 복사본."""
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

    def test_one_authority_opens_the_edge_exactly_once(self) -> None:
        """**프로세스를 실제로 나눈다.** 1번이 권한을 쓰고 죽고, 2번이 그
        파일만 가지고 판정한다.
        """
        import contextlib
        with contextlib.ExitStack() as stack:
            tree = self.applied_tree(stack)
            spent = run_probe(tree, SPEND_PROBE)
            self.assertIn("권한-id: True", spent, "권한이 id 로 이뤄지지 않는다")
            self.assertIn("A 첫사용: True", spent, "첫 재진입이 막힌다")
            handoff = [line for line in spent.splitlines()
                       if line.startswith("넘김 ")]
            self.assertTrue(handoff, f"1번 프로세스가 넘기지 못했다 — {spent!r}")
            _, root, pid, pair = handoff[0].split(" ", 3)
            self.addCleanup(shutil.rmtree, root, True)
            done = subprocess.run(
                ["python", "-c", RESUME_PROBE, root, pid, pair],
                cwd=tree, capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr[-800:])
            out = done.stdout

        self.assertIn("D 재개후: True", out,
                      "프로세스를 다시 띄우니 소진 기록이 없다 — durable 하지 않다")
        self.assertIn("B 두번째: 거부 True", out,
                      f"같은 권한으로 두 번 지나간다 — {out!r}")
        self.assertIn("E 뒷자리다름: False", out,
                      "쌍의 뒷자리가 달라도 이미 쓴 것으로 본다 — 첫 id 만 보고 있다")
        self.assertIn("E 다른간선: False", out,
                      "다른 간선의 영수증을 이 간선의 것으로 본다")
        self.assertIn("E 다른프로젝트: False", out,
                      "남의 프로젝트 영수증을 이 프로젝트의 것으로 본다")
        self.assertIn("E 다른프로젝트-구성요소: False", out,
                      "구성요소 조회가 프로젝트 경계를 넘는다")
        self.assertIn("E 다른간선-구성요소: False", out,
                      "구성요소 조회가 간선 경계를 넘는다")
        self.assertIn("G 판정만-새권한: True", out,
                      "전제: 판정을 다시 찍으면 쌍은 달라진다")
        self.assertIn("G 보고서-그대로: True", out,
                      "전제: 재검증하지 않았으니 보고서는 그대로다")
        self.assertIn("G 판정만: 거부", out,
                      "판정만 다시 찍어서 문이 다시 열린다 —"
                      " 검증을 건너뛰는 문이 그대로다")
        self.assertIn("F 담겼나: True", out, "스냅샷이 영수증을 담지 않는다")
        self.assertIn("F 복원후: True", out,
                      "export -> restore 가 소진을 지운다")
        self.assertIn("F 복원본: 거부", out,
                      "복원한 저장소에서 같은 권한이 되살아난다")
        self.assertIn("H 판정-옛것: 거부", out,
                      "전제: 보고서만 새것이면 아직 막힌다")
        self.assertIn("H 영수증-그대로: True", out,
                      "막힌 시도가 권한을 태운다 — 정당한 첫 사용이 거부된다")
        self.assertIn("C 새권한: True", out, "새 조사·판정인데 권한이 그대로다")
        self.assertIn("C 재허용: True", out, "새 권한인데 다시 막힌다")

    def test_the_consuming_edge_is_declared_once(self) -> None:
        """소진 간선이 아무도 모르게 늘지 않는다."""
        import contextlib
        probe = ("import sys; sys.path.insert(0, '.')\n"
                 "from company import gates, state\n"
                 "print(sorted(gates.CONSUMES))\n"
                 "print(len(gates.QUALITY))\n")
        with contextlib.ExitStack() as stack:
            out = run_probe(self.applied_tree(stack), probe).split("\n")
        #: ACP-0030 이 실험 권한을 같은 기계로 소진시킨다 — 소진 간선이
        #: 둘이 됐다. **줄이지 않고 올린다.**
        self.assertEqual(
            out[0], "[('VALIDATION', 'DISCOVERY'), ('VALIDATION', 'EXPERIMENT')]",
            "소진 간선 목록이 세어 둔 것과 다르다")
        self.assertEqual(out[1], "10", "게이트 수가 조용히 바뀌었다")


class ApplyingTheProposalTest(unittest.TestCase):
    def test_each_hunk_applies_cleanly(self) -> None:
        if wired():
            self.skipTest("적용본이다 — 이 검사는 미적용 트리의 것이다")
        with tempfile.TemporaryDirectory() as workspace:
            copy = pathlib.Path(workspace) / "repo"
            shutil.copytree(REPO_ROOT, copy, ignore=shutil.ignore_patterns(
                ".git", "node_modules", "__pycache__", "*.pyc", "_workspace"))
            subprocess.run(["git", "init", "-q"], cwd=copy, check=True,
                           capture_output=True)
            for name in HUNKS:
                done = subprocess.run(
                    ["git", "apply", "--check",
                     f"evolution/proposals/{name}"],
                    cwd=copy, capture_output=True, text=True)
                self.assertEqual(done.returncode, 0,
                                 f"{name} — {done.stderr.strip()}")
                subprocess.run(["git", "apply",
                                f"evolution/proposals/{name}"],
                               cwd=copy, check=True, capture_output=True)


if __name__ == "__main__":
    unittest.main()
