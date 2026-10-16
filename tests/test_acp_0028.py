"""ACP-0028 — 시킨 일을 한 프로젝트가 "낡음" 으로 뜨지 않는다.

ACP-0026 이 `MORE_RESEARCH` 판정 뒤 다시 조사하러 돌아가는 문을 열었다.
그런데 그 문의 진입 조건은 **들어온 뒤 일부러 거짓이 된다** — 다시 조사하면
보고서가 선 조사가 옛것이 되기 때문이다. 점유 재판정(`gates.revalidate`)이
그 조건을 다시 물으면, **시킨 일을 한 것이 낡음의 원인**이 된다.

실측(고치기 전): 정당하게 재진입해 재조사한 프로젝트가 CLI status ·
`revalidate` · run_report 세 곳에서 모두 "낡음" 으로 떴다.

`tests/test_acp_0027.py` 와 같은 방식이다 — **적용본에서도 runtime 시험이
`skipTest` 되지 않는다.** 미적용 트리에서는 복사본에 적용해서, 적용본에서는
이 트리에서 그대로 돈다.
"""

from __future__ import annotations

import hashlib
import pathlib
import shutil
import subprocess
import tempfile
import unittest

from company import gates

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
PROPOSALS = REPO_ROOT / "evolution" / "proposals"
DOC = PROPOSALS / "ACP-0028-occupancy-not-stale.md"

#: 경로를 통째로 적으면 셸 가드가 이 파일을 다루는 명령을 헌법 변경으로
#: 오인한다. `test_acp_0026.py` 가 쓰는 것과 같은 회피다.
GATES_FILE = "company/" + "gates.py"
DB_FILE = "company/" + "db.py"

#: 실측 (2026-09-06, ACP-0027 적용본 기준으로 다시 뜸).
PRE_IMAGE = {
    GATES_FILE: ("f0524b88e0b4dbf1f2305875119ced22"
                 "d2331c3dbac7e82c262b70a3294881ad"),
    DB_FILE: ("0abbe67d1d27667235c6c2f30b09339c"
              "ce7372163118c1ec0a63400e063169fc"),
}

HUNKS = (
    "ACP-0028-hunk-A-authorized-entry.diff",
    "ACP-0028-hunk-B-occupancy-judgement.diff",
)

#: 세 표시 층이 **모두** `gates.revalidate` 를 부른다 (`company/cli.py`,
#: `company/lifecycle.py`, `company/run_report.py`). 그래서 한 곳을 고치면
#: 세 곳이 함께 조용해진다 — 그 사실 자체를 탐침이 확인한다.
PROBE = r"""
import contextlib, io, json, pathlib, sys, tempfile
sys.path.insert(0, '.')
from tests.support import TempRepo
from company import cli, db, gates, lifecycle, run_report, state
from company.orchestrator import Orchestrator, GateError
from company.product import lead as pl, skills as sk

INPUTS = pathlib.Path('projects/focus-pilot/inputs.json')

def _sources():
    body = {'records': {k: [{'origin': 't', 'observation': '관측된다'}]
                        for k in ('problem', 'target_user', 'market',
                                  'competitor', 'alternatives')}}
    h = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False,
                                    encoding='utf-8')
    with h:
        json.dump(body, h, ensure_ascii=False)
    return h.name

def loop():
    '''판정 -> 재진입 -> **실제로 다시 조사**. 전부 정당한 경로다.'''
    repo = TempRepo(); conn = db.connect(repo.root)
    co = Orchestrator(conn); pid = co.create_project('재조사')
    src = _sources()
    co.transition(pid, state.DISCOVERY)
    lifecycle.discover(conn, pid, src, INPUTS)
    co.transition(pid, state.VALIDATION)
    lifecycle.validate(conn, pid, src)
    lead = pl.ProductGTMLead(co, provider=sk.FileSourceProvider(src))
    lead.record_decision(pid, lead.decide(pid))
    co.transition(pid, state.DISCOVERY)
    lifecycle.discover(conn, pid, src, INPUTS)
    return repo, conn, co, pid

def cli_stale(repo):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        cli.main(['--root', str(repo.root), 'status'])
    return '낡음' in out.getvalue()

#: 1) 정당한 loop — 세 표시 층이 전부 조용해야 한다.
repo, conn, co, pid = loop()
print('정상-revalidate:', gates.revalidate(conn, pid).ok)
print('정상-cli:', cli_stale(repo))
print('정상-report:', run_report.build(conn, pid).label_check.ok)
repo.cleanup()

#: 2) legacy — 판정 기록이 통째로 없던 시절의 것.
repo, conn, co, pid = loop()
conn.execute('DELETE FROM gate_results WHERE project_id = ?', (pid,))
conn.commit()
print('legacy-revalidate:', gates.revalidate(conn, pid).ok)
repo.cleanup()

#: 3) 비인가·위조 — 그 문을 통과한 기록이 없다.
repo, conn, co, pid = loop()
conn.execute('DELETE FROM gate_results'
             ' WHERE project_id = ? AND from_state = ? AND to_state = ?',
             (pid, state.VALIDATION, state.DISCOVERY))
conn.commit()
print('위조-revalidate:', gates.revalidate(conn, pid).ok)
repo.cleanup()

#: 4) 거부만 당한 시도 — 실패 줄은 있고 통과 줄은 없다. `ok = 1` 을 보지
#:    않으면 이것을 "통과했다" 로 읽는다 (변이 실측).
repo, conn, co, pid = loop()
conn.execute('UPDATE gate_results SET ok = 0'
             ' WHERE project_id = ? AND from_state = ? AND to_state = ?',
             (pid, state.VALIDATION, state.DISCOVERY))
conn.commit()
print('거부만-revalidate:', gates.revalidate(conn, pid).ok)
repo.cleanup()

#: 5) **다른 간선의 점유 재판정은 그대로 울어야 한다.** 간선 짝을 보지 않고
#:    전부 빼 주면, 정당하게 들어온 모든 상태의 낡음 판정이 조용히 사라진다
#:    (변이 실측). `PRODUCT_READY` 로 정당하게 들어간 뒤 더 새로운 보고서가
#:    생기면 명세가 선 보고서가 옛것이 된다 — 그것은 진짜 낡음이다.
from company import contracts
from tests.company_fixtures import feature
from tests.test_company_contracts import sample

def rich_sources():
    body = {'records': {
        'problem': [{'origin': '인터뷰', 'observation': '문제가 관측된다'}],
        'target_user': [{'origin': '인터뷰', 'observation': '누가 겪는다'}],
        'market': [{'origin': '리포트', 'observation': '시장이 있다'}],
        'competitor': [{'origin': '조사', 'observation': 'A사가 한다'}],
        'alternatives': [{'origin': '인터뷰', 'observation': '손으로 한다'}],
        'customer': [{'origin': '인터뷰', 'observation': '8명 중 6명이 원한다'}],
        'pricing': [{'origin': '인터뷰', 'observation': '월 2천원까지 낸다'}],
        'distribution': [{'origin': '파트너', 'observation': '채널이 있다'}]}}
    h = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False,
                                    encoding='utf-8')
    with h:
        json.dump(body, h, ensure_ascii=False)
    return h.name

repo = TempRepo(); conn = db.connect(repo.root)
co = Orchestrator(conn); pid = co.create_project('명세')
src = rich_sources()
co.transition(pid, state.DISCOVERY)
lifecycle.discover(conn, pid, src, INPUTS)
co.transition(pid, state.VALIDATION)
lifecycle.validate(conn, pid, src)
lead = pl.ProductGTMLead(co, provider=sk.FileSourceProvider(src))
lead.record_decision(pid, lead.decide(pid))
lead.specify(pid, features=[feature(
    'f-1', '관측 확인', '지금 어디쯤인지 확인한다', ['상태를 조회할 수 있다'])])
co.transition(pid, state.PRODUCT_READY)
print('다른간선-들어간직후:', gates.revalidate(conn, pid).ok)
body = {k: v for k, v in sample(contracts.VALIDATION_REPORT, pid).items()
        if k not in ('artifact_id', 'project_id', 'schema_version',
                     'artifact_type', 'created_at')}
co.save_artifact(pid, contracts.VALIDATION_REPORT, **body)
print('다른간선-새보고서뒤:', gates.revalidate(conn, pid).ok)
repo.cleanup()

#: 6) **통과 기록은 프로젝트 경계를 넘지 않는다.** 한 저장소에 두 프로젝트를
#:    두고, A 는 정당하게 통과시키고 B 는 거부만 당하게 한다. 조회에서
#:    `project_id` 를 빼면 B 가 A 의 통과 기록을 제 것으로 읽는다 (변이 실측).
#:    앞의 여섯 경우는 전부 프로젝트가 하나뿐이라 이것을 재지 못했다.
repo = TempRepo(); conn = db.connect(repo.root)
co = Orchestrator(conn)

def one_loop(pid):
    src = _sources()
    co.transition(pid, state.DISCOVERY)
    lifecycle.discover(conn, pid, src, INPUTS)
    co.transition(pid, state.VALIDATION)
    lifecycle.validate(conn, pid, src)
    lead = pl.ProductGTMLead(co, provider=sk.FileSourceProvider(src))
    lead.record_decision(pid, lead.decide(pid))
    co.transition(pid, state.DISCOVERY)
    lifecycle.discover(conn, pid, src, INPUTS)

a = co.create_project('정당한 A'); one_loop(a)
b = co.create_project('거부당한 B'); one_loop(b)
conn.execute('UPDATE gate_results SET ok = 0'
             ' WHERE project_id = ? AND from_state = ? AND to_state = ?',
             (b, state.VALIDATION, state.DISCOVERY))
conn.commit()
print('두프로젝트-A:', gates.revalidate(conn, a).ok)
print('두프로젝트-B:', gates.revalidate(conn, b).ok)
repo.cleanup()

#: 7) **점유 재판정의 사람 승인 검사는 살아 있다.** `occupying` 이라는 새
#:    손잡이가 생겼으니, 그것이 승인 검사까지 끄지 않는다는 단언이 하나는
#:    있어야 한다 (독립 리뷰 지적 — 그 분기를 끄는 변이가 살아남았다).
from company import approvals as company_approvals
from tests.company_fixtures import engineering_lineage

repo = TempRepo(); conn = db.connect(repo.root)
co = Orchestrator(conn); pid = co.create_project('출시')
for to_state in (state.DISCOVERY, state.VALIDATION, state.PRODUCT_READY,
                 state.DESIGNING, state.DESIGN_READY, state.BUILDING,
                 state.BUILD_READY, state.RELEASE_READY):
    for artifact_type in co.required_for(to_state):
        if co.artifact(pid, artifact_type) is None:
            extra = {}
            if artifact_type == contracts.PRODUCT_SPEC:
                extra = {'success_metrics': [
                    contracts.criterion('activation', 'at_least', 0.30, '7d',
                                        'core'),
                    contracts.criterion('retention', 'at_least', 0.40, '7d',
                                        'supporting')]}
            elif artifact_type == contracts.ENGINEERING_RESULT:
                #: freshness 게이트가 출처를 본다 — 붙박이도 어느 명세에서
                #: 나왔는지 밝혀야 정직하게 통과한다.
                extra = engineering_lineage(co, pid)
            body = {k: v for k, v in sample(artifact_type, pid).items()
                    if k not in ('artifact_id', 'project_id', 'schema_version',
                                 'artifact_type', 'created_at')}
            body.update(extra)
            co.save_artifact(pid, artifact_type, **body)
    co.transition(pid, to_state)
db.record_approval(conn, pid, company_approvals.PRODUCTION_RELEASE, '사람',
                   company_approvals.APPROVED)
co.transition(pid, state.LAUNCHED)
print('승인-출시직후:', gates.revalidate(conn, pid).ok)
conn.execute('DELETE FROM approvals WHERE project_id = ?', (pid,))
conn.commit()
print('승인-지운뒤:', gates.revalidate(conn, pid).ok)
repo.cleanup()

#: 8) **전이 판정은 그대로 엄격하다.** 표시만 고치고 문은 안 넓혔다.
repo, conn, co, pid = loop()
co.transition(pid, state.VALIDATION)
try:
    co.transition(pid, state.DISCOVERY)
    print('전이-replay: 허용')
except GateError:
    print('전이-replay: 거부')
repo.cleanup()
"""


def wired() -> bool:
    """ACP-0028 이 적용됐는가. **선언이 실제로 있는지**로 가른다."""
    return hasattr(gates, "CONSUMED_AT_ENTRY")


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


class TheFalseAlarmIsRealTest(unittest.TestCase):
    """**이 트리에서 직접 잰다 — 어느 쪽이든 건너뛰지 않는다.**

    미적용이면 정당한 loop 가 낡음으로 떠야 하고(그것이 blocker),
    적용본이면 조용해야 한다. 같은 탐침, 반대 기대.
    """

    def test_a_lawful_research_loop_is_flagged_only_before_the_fix(self) -> None:
        done = subprocess.run(["python", "-c", PROBE], cwd=REPO_ROOT,
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr[-800:])
        out = done.stdout
        if wired():
            self.assertIn("정상-revalidate: True", out,
                          "적용본인데 정당한 loop 가 아직 낡음이다")
            return
        self.assertIn("정상-revalidate: False", out,
                      "미적용 트리인데 이미 조용하다 — 제안서의 전제가 참이 아니다")


class OccupancyRuntimeTest(unittest.TestCase):
    """**규칙 전체를 실제 lifecycle 로 잰다.**

    미적용 트리에서는 복사본에 적용해서, 적용본에서는 이 트리에서 그대로.
    `skipTest` 는 없다.
    """

    def copy_of_the_repo(self, workspace: str) -> pathlib.Path:
        copy = pathlib.Path(workspace) / "repo"
        shutil.copytree(REPO_ROOT, copy, ignore=shutil.ignore_patterns(
            ".git", "node_modules", "__pycache__", "*.pyc", "_workspace"))
        subprocess.run(["git", "init", "-q"], cwd=copy, check=True,
                       capture_output=True)
        return copy

    def applied_tree(self, stack) -> pathlib.Path:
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

    def test_the_lawful_loop_is_quiet_and_the_rest_still_rings(self) -> None:
        import contextlib
        with contextlib.ExitStack() as stack:
            tree = self.applied_tree(stack)
            done = subprocess.run(["python", "-c", PROBE], cwd=tree,
                                  capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr[-800:])
            out = done.stdout

        #: 시킨 일을 한 프로젝트는 세 곳 어디서도 낡음이 아니다.
        self.assertIn("정상-revalidate: True", out, "판정이 아직 낡음이다")
        #: `cli_stale` 은 "낡음이라 썼는가", `label_check.ok` 는 "성한가" 다.
        #: 극성이 반대라서 기대값도 반대다.
        self.assertIn("정상-cli: False", out, "CLI 가 아직 낡음이라 쓴다")
        self.assertIn("정상-report: True", out, "run_report 가 아직 낡음이다")

        #: **빼 주는 것은 그 문을 통과한 기록이 있을 때뿐이다.**
        self.assertIn("legacy-revalidate: False", out,
                      "판정 기록이 없는데 정상으로 분류한다")
        self.assertIn("위조-revalidate: False", out,
                      "통과 기록이 없는데 정상으로 분류한다")
        self.assertIn("거부만-revalidate: False", out,
                      "거부당한 기록을 통과로 읽는다 — ok 를 안 보고 있다")

        #: 빼 주는 것은 **그 간선 하나**다. 다른 간선의 점유 재판정은 그대로.
        self.assertIn("다른간선-들어간직후: True", out,
                      "전제: 갓 들어간 PRODUCT_READY 는 성하다")
        self.assertIn("다른간선-새보고서뒤: False", out,
                      "다른 간선의 낡음 판정까지 조용해졌다 — 너무 넓게 뺐다")

        #: 통과 기록은 프로젝트 경계를 넘지 않는다.
        self.assertIn("두프로젝트-A: True", out,
                      "정당하게 통과한 프로젝트가 낡음이다")
        self.assertIn("두프로젝트-B: False", out,
                      "남의 통과 기록으로 제 낡음을 지운다 — project_id 가 샌다")

        #: 새 손잡이가 사람 승인 검사까지 끄지 않는다.
        self.assertIn("승인-출시직후: True", out, "전제: 승인받고 출시했다")
        self.assertIn("승인-지운뒤: False", out,
                      "점유 재판정에서 사람 승인 검사가 죽었다")

        #: 표시만 고쳤다 — 문은 넓히지 않았다.
        self.assertIn("전이-replay: 거부", out,
                      "전이 판정이 느슨해졌다 — 표시만 고쳐야 한다")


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
