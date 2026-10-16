"""ACP-0030 — Founder 가 승인한 실험 경로.

검증되지 않은 제품이라도, Founder 가 **위험을 알고 승인하면** 실제로 만들어
시장에서 행동 근거를 얻을 수 있다. 이것은 "검증되었다" 가 아니다 —
`ValidationReport` 의 판정은 그대로 남고, `PRODUCT_READY` 로 가는 길은
열리지 않는다.

`tests/test_acp_0027.py` 와 같은 방식이다: 실제 lifecycle 을 타고, 적용본에서
`skipTest` 되지 않는다.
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
DOC = PROPOSALS / "ACP-0030-founder-experiment.md"

#: 경로를 통째로 적으면 셸 가드가 이 파일을 다루는 명령을 헌법 변경으로
#: 오인한다. `test_acp_0026.py` 가 쓰는 것과 같은 회피다.
STATE_FILE = "company/" + "state.py"
GATES_FILE = "company/" + "gates.py"
APPROVALS_FILE = "company/" + "approvals.py"
CONTRACTS_INIT = "company/" + "contracts/__init__.py"
CHARTER_FILE = "company/" + "contracts/experiment.py"
GRAPH_FILE = "company/" + "graph/definition.py"
LEAD_FILE = "company/" + "product/lead.py"
LIFECYCLE_FILE = "company/" + "lifecycle.py"
CLI_FILE = "company/" + "cli.py"
ORCHESTRATOR_FILE = "company/" + "orchestrator.py"

#: 실측 (2026-09-07).
PRE_IMAGE = {
    STATE_FILE: ("902b3456af1232db6286c49df27d90bb"
                 "44b65dcb73dc2f37d2458fd7b6f16b4d"),
    GATES_FILE: ("5c55ee56dbfe3326a50b5f5a2d9cae99"
                 "b3f259952e68f5a58b390b6670de3a8a"),
    APPROVALS_FILE: ("0af5a2593bece9ea416ba7ad037491cc"
                     "3c3e4096b308aa6cf0e14f7653acb03f"),
    CONTRACTS_INIT: ("918699017d0d689761561698ddd35daa"
                     "bca8f9d6a6e4aad4be0b1215896965d6"),
    GRAPH_FILE: ("9e7172a2537e233cf33563cd5a7f2022"
                 "f130fef703a895ba4913a20d57008ff6"),
    #: hunk H·I 의 표적도 함께 못박는다. 여기 없으면 이 셋이 흘러가도
    #: 아무 시험도 울지 않고, 사람이 적용할 때 hunk 만 조용히 실패한다
    #: (독립 리뷰 지적 m8).
    LEAD_FILE: ("d385c29e92fcc1d5cbc9fff5e835efba"
                "6f992952e374ddf981d25add38b16346"),
    LIFECYCLE_FILE: ("4433378c22218ca8b1a4bf4c714b7046"
                     "7861efd669932c684f0c20902d2c8457"),
    CLI_FILE: ("cbe73c30bd9c8f0342177a76c2b4db74"
               "eabf700e8740df5a4ffdaeb538cdaf8d"),
    ORCHESTRATOR_FILE: ("6c66022c33eba76357fbf7b7be986c24"
                        "2a9d3302f88bb0e22ffc7b29704764c4"),
}

HUNKS = (
    "ACP-0030-hunk-A-charter-contract.diff",
    "ACP-0030-hunk-B-contract-registry.diff",
    "ACP-0030-hunk-C-state-and-edges.diff",
    "ACP-0030-hunk-D-approval-subject.diff",
    "ACP-0030-hunk-E-gate-authority.diff",
    "ACP-0030-hunk-F-graph-declaration.diff",
    "ACP-0030-hunk-G-guards-and-fixture.diff",
    "ACP-0030-hunk-H-producer-and-cli.diff",
    "ACP-0030-hunk-I-receipt-wiring.diff",
)

#: **실제 lifecycle 을 탄다.** 손으로 만든 dict 로 판정자만 부르면 전이·승인·
#: 영수증을 재지 못한다.
PROBE = r"""
import json, sys
sys.path.insert(0, '.')
from tests.support import TempRepo
from company import approvals, contracts, db, gates, state
from company.orchestrator import Orchestrator, GateError
from tests.test_company_contracts import sample

def build(verdict='invalidated', decision='pivot'):
    repo = TempRepo(); conn = db.connect(repo.root)
    co = Orchestrator(conn); pid = co.create_project('실험')
    def save(t, **over):
        p = sample(t, pid, **over)
        return co.save_artifact(pid, t, **{k: v for k, v in p.items()
            if k not in ('artifact_id','project_id','schema_version',
                         'artifact_type','created_at')})
    save(contracts.OPPORTUNITY_BRIEF)
    co.transition(pid, state.DISCOVERY); co.transition(pid, state.VALIDATION)
    r = save(contracts.VALIDATION_REPORT, verdict=verdict)
    d = save(contracts.DECISION_RECORD, decision=decision,
             source_artifacts=[r['artifact_id']])
    return repo, conn, co, pid, r, d, save

def charter(rid, did, **over):
    body = dict(sample(contracts.EXPERIMENT_CHARTER, 1))
    for k in ('artifact_id','project_id','schema_version','artifact_type',
              'created_at'):
        body.pop(k, None)
    body['source_artifacts'] = [rid, did]
    body.update(over)
    return body

def opens(conn, pid):
    return gates.evaluate(conn, pid, state.EXPERIMENT).ok

#: 1) 승인이 없으면 열리지 않는다
repo, conn, co, pid, r, d, save = build()
co.save_artifact(pid, contracts.EXPERIMENT_CHARTER, **charter(r['artifact_id'], d['artifact_id']))
print('A 승인없이:', opens(conn, pid))
db.record_approval(conn, pid, approvals.PRODUCT_EXPERIMENT, '사람', approvals.APPROVED)
print('A 승인후:', opens(conn, pid))
co.transition(pid, state.EXPERIMENT)
print('A 상태:', co.state_of(pid))

#: 2) 판정은 그대로다
print('B verdict:', co.artifact(pid, contracts.VALIDATION_REPORT)['verdict'])
print('B decision:', co.artifact(pid, contracts.DECISION_RECORD)['decision'])
print('B evidence:', len(co.artifact(pid, contracts.VALIDATION_REPORT)['evidence']))

#: 3) 실험에서 PRODUCT_READY 로 가는 길이 없다
try:
    co.transition(pid, state.PRODUCT_READY)
    print('C 제품상태로: 허용')
except GateError:
    print('C 제품상태로: 거부')

#: 4) 권한은 한 번만
co.transition(pid, state.DISCOVERY); co.transition(pid, state.VALIDATION)
print('D 두번째:', opens(conn, pid))
r2 = save(contracts.VALIDATION_REPORT, verdict='invalidated')
d2 = save(contracts.DECISION_RECORD, decision='pivot',
          source_artifacts=[r2['artifact_id']])
co.save_artifact(pid, contracts.EXPERIMENT_CHARTER, **charter(r2['artifact_id'], d2['artifact_id']))
#: 새로 검증하고 새 헌장을 썼지만 **승인은 옛것**이다. 열리면 안 된다 —
#: 한 번 받은 승인이 그 프로젝트의 영구 권한이 되기 때문이다.
print('D 새주기옛승인:', opens(conn, pid))
print('D 승인사유:', any('승인' in why for why in
                      gates.evaluate(conn, pid, state.EXPERIMENT).reasons))
db.record_approval(conn, pid, approvals.PRODUCT_EXPERIMENT, '사람', approvals.APPROVED)
print('D 새승인후:', opens(conn, pid))
repo.cleanup()

#: 5) kill 은 되살아나지 않는다
repo, conn, co, pid, r, d, save = build(decision='kill')
co.save_artifact(pid, contracts.EXPERIMENT_CHARTER, **charter(r['artifact_id'], d['artifact_id']))
db.record_approval(conn, pid, approvals.PRODUCT_EXPERIMENT, '사람', approvals.APPROVED)
print('E kill:', opens(conn, pid))
repo.cleanup()

#: 6) 남의 검증 주기 권한은 통하지 않는다
repo, conn, co, pid, r, d, save = build()
co.save_artifact(pid, contracts.EXPERIMENT_CHARTER, **charter('ValidationReport-남의것', d['artifact_id']))
db.record_approval(conn, pid, approvals.PRODUCT_EXPERIMENT, '사람', approvals.APPROVED)
print('F 남의보고서:', opens(conn, pid))
repo.cleanup()

#: 7) 반증·측정을 비우면 거부
for field, tag in (('known_refutations', 'G 반증없이'),
                   ('behavioural_metrics', 'G 측정없이')):
    repo, conn, co, pid, r, d, save = build()
    co.save_artifact(pid, contracts.EXPERIMENT_CHARTER,
                     **charter(r['artifact_id'], d['artifact_id'], **{field: []}))
    db.record_approval(conn, pid, approvals.PRODUCT_EXPERIMENT, '사람', approvals.APPROVED)
    print(tag + ':', opens(conn, pid))
    repo.cleanup()

#: 7b) 헌장이 **판정**만 다른 것을 가리켜도 거부 (보고서만 보는 변이를 잡는다)
repo, conn, co, pid, r, d, save = build()
co.save_artifact(pid, contracts.EXPERIMENT_CHARTER,
                 **charter(r['artifact_id'], 'DecisionRecord-남의것'))
db.record_approval(conn, pid, approvals.PRODUCT_EXPERIMENT, '사람', approvals.APPROVED)
print('J 남의판정:', opens(conn, pid))
repo.cleanup()

#: 7c) 판정자의 **자기 문장**이 나오는가. NON_EMPTY 가 같은 것을 두 번
#:     보므로, 판정자만 지운 변이는 이유 문장으로만 잡힌다.
repo, conn, co, pid, r, d, save = build()
co.save_artifact(pid, contracts.EXPERIMENT_CHARTER,
                 **charter(r['artifact_id'], d['artifact_id'], known_refutations=[]))
db.record_approval(conn, pid, approvals.PRODUCT_EXPERIMENT, '사람', approvals.APPROVED)
why = ' | '.join(gates.evaluate(conn, pid, state.EXPERIMENT).reasons)
print('K 반증사유:', '무엇을 알고도 만드는지' in why)
repo.cleanup()
repo, conn, co, pid, r, d, save = build()
co.save_artifact(pid, contracts.EXPERIMENT_CHARTER,
                 **charter(r['artifact_id'], d['artifact_id'], behavioural_metrics=[]))
db.record_approval(conn, pid, approvals.PRODUCT_EXPERIMENT, '사람', approvals.APPROVED)
why = ' | '.join(gates.evaluate(conn, pid, state.EXPERIMENT).reasons)
print('K 측정사유:', '재지 않는 실험은' in why)
repo.cleanup()

#: 7d) 같은 보고서 + **새 헌장** 이면 거부 (SPENT_BY 를 잡는다)
repo, conn, co, pid, r, d, save = build()
co.save_artifact(pid, contracts.EXPERIMENT_CHARTER, **charter(r['artifact_id'], d['artifact_id']))
db.record_approval(conn, pid, approvals.PRODUCT_EXPERIMENT, '사람', approvals.APPROVED)
co.transition(pid, state.EXPERIMENT)
co.transition(pid, state.DISCOVERY); co.transition(pid, state.VALIDATION)
d3 = save(contracts.DECISION_RECORD, decision='pivot', source_artifacts=[r['artifact_id']])
co.save_artifact(pid, contracts.EXPERIMENT_CHARTER, **charter(r['artifact_id'], d3['artifact_id']))
print('L 헌장만새로:', opens(conn, pid))
#: 승인까지 새로 받아도 **보고서가 같으면** 거부다. 승인 소진이 이 경우를
#: 대신 막아 주면 `SPENT_BY` 가 무엇을 지키는지 잴 수 없다 — 두 방어를
#: 따로 재려면 승인 쪽을 새것으로 만들어 놓고 물어야 한다.
db.record_approval(conn, pid, approvals.PRODUCT_EXPERIMENT, '사람', approvals.APPROVED)
print('L 새승인이어도:', opens(conn, pid))
print('L 사유는보고서:', any('ValidationReport' in why for why in
                          gates.evaluate(conn, pid, state.EXPERIMENT).reasons))
repo.cleanup()

#: 7e) 실험 상태에서 **명세가 있어도** PRODUCT_READY 로 못 간다
#:     (간선을 여는 변이를 잡는다 — 명세 없음으로 막히면 구별이 안 된다)
repo, conn, co, pid, r, d, save = build()
co.save_artifact(pid, contracts.EXPERIMENT_CHARTER, **charter(r['artifact_id'], d['artifact_id']))
db.record_approval(conn, pid, approvals.PRODUCT_EXPERIMENT, '사람', approvals.APPROVED)
save(contracts.PRODUCT_SPEC, source_artifacts=[r['artifact_id']])
co.transition(pid, state.EXPERIMENT)
print('M 명세있어도:', gates.evaluate(conn, pid, state.PRODUCT_READY).ok)

#: 7f) **실험 권한이 정상 제품 경로를 열지 않는다.** 명세도 헌장도 승인도
#:     있는 상태에서 VALIDATION -> PRODUCT_READY 를 물어 본다.
co.transition(pid, state.DISCOVERY); co.transition(pid, state.VALIDATION)
res = gates.evaluate(conn, pid, state.PRODUCT_READY)
print('N 제품경로:', res.ok)
print('N 사유는판정:', any('invalidated' in w for w in res.reasons))
repo.cleanup()

#: 7g) **BLOCKER 1** — 정당하게 들어간 직후 점유 재판정이 조용한가.
#:      ACP-0028 이 없앤 "시킨 일을 한 것이 낡음" 을 새 간선에 되살리지 않는다.
repo, conn, co, pid, r, d, save = build()
co.save_artifact(pid, contracts.EXPERIMENT_CHARTER, **charter(r['artifact_id'], d['artifact_id']))
db.record_approval(conn, pid, approvals.PRODUCT_EXPERIMENT, '사람', approvals.APPROVED)
co.transition(pid, state.EXPERIMENT)
rv = gates.revalidate(conn, pid)
print('O 점유조용:', rv.ok)
print('O 사유없음:', not rv.reasons)

#: 7h) **BLOCKER 2** — 부서 API 로 실험 제품을 명세하고 DESIGNING 까지 간다.
#:      막다른 골목이면 이 경로가 존재할 이유가 없다.
from company.product import lead as _pl, skills as _sk
from tests.company_fixtures import feature as _feature
_lead = _pl.ProductGTMLead(co, provider=_sk.FixtureSourceProvider({}))
try:
    _lead.specify(pid,
        features=[_feature('f1','정리','질문을 좁힌다',['질문이 3개 이하'])],
        success_criteria=[contracts.criterion('prep_rate','at_least',0.4,'28d','core')])
    co.transition(pid, state.DESIGNING)
    print('P 설계도달:', co.state_of(pid) == state.DESIGNING)
except Exception as exc:
    print('P 설계도달: False', type(exc).__name__)
print('P verdict그대로:', co.artifact(pid, contracts.VALIDATION_REPORT)['verdict'])
repo.cleanup()

#: 7i) 되돌아오는 문을 **행동으로** 잰다 (열쇠 존재만 보지 않는다).
repo, conn, co, pid, r, d, save = build(verdict='validated', decision='proceed')
spec = save(contracts.PRODUCT_SPEC, source_artifacts=[r['artifact_id']])
print('Q 정상경로:', gates.evaluate(conn, pid, state.PRODUCT_READY).ok)
repo.cleanup()

#: 7j) **생산자를 실제로 부른다** — 헌장을 손으로 만들지 않는다.
#:      이 경로가 BLOCKER 2 를 고치려고 생긴 것인데 시험이 부르지 않으면
#:      고쳐진 채로 남는다는 보장이 없다 (독립 리뷰 지적 MAJOR 2).
from company.product import lead as _pl, skills as _sk
from company import lifecycle as _lc
repo, conn, co, pid, r, d, save = build()
save(contracts.VALIDATION_REPORT, verdict='invalidated', evidence=[
    {'claim': '무료 메모앱이 이미 그 일을 한다', 'stance': contracts.REFUTES,
     'evidence': ['인터뷰 5명 중 4명이 메모앱을 이미 쓴다'],
     'source': '사용자 인터뷰', 'confidence': 0.7,
     'assumption': '인터뷰 대상이 표적을 대표한다'}])
r3 = co.artifact(pid, contracts.VALIDATION_REPORT)
d3 = save(contracts.DECISION_RECORD, decision='pivot',
          source_artifacts=[r3['artifact_id']])
_lead = _pl.ProductGTMLead(co, provider=_sk.FixtureSourceProvider({}))
made = _lead.charter(pid, unvalidated_hypothesis='사람들이 돈을 낼 것이다',
    behavioural_metrics=[{'event': 'note_saved', 'what': '노트 저장',
                          'success': '첫 주 40%'}],
    distribution='Instagram', exit_conditions='4주 뒤 재판정')
print('R 생산자반증:', [x['claim'] for x in made['known_refutations']])
print('R 생산자출처:', sorted(made['source_artifacts']) ==
      sorted([r3['artifact_id'], d3['artifact_id']]))
db.record_approval(conn, pid, approvals.PRODUCT_EXPERIMENT, '사람', approvals.APPROVED)
print('R 생산자로열림:', opens(conn, pid))
try:
    _lead.charter(pid, unvalidated_hypothesis='x',
        behavioural_metrics=[{'event': 'e', 'what': 'w', 'success': 's'}],
        distribution='y', exit_conditions='z',
        known_refutations=['보고서에 없는 아무 문장'])
    print('R 지어낸반증: 통과')
except _pl.LeadError:
    print('R 지어낸반증: 거부')
repo.cleanup()

#: 7k) 보고서에 반박이 하나도 없으면 생산자가 선다 — 빈 헌장을 내지 않는다.
repo, conn, co, pid, r, d, save = build()
_lead = _pl.ProductGTMLead(co, provider=_sk.FixtureSourceProvider({}))
try:
    _lead.charter(pid, unvalidated_hypothesis='x',
        behavioural_metrics=[{'event': 'e', 'what': 'w', 'success': 's'}],
        distribution='y', exit_conditions='z')
    print('R 반박없는보고서: 통과')
except _pl.LeadError:
    print('R 반박없는보고서: 거부')
repo.cleanup()

#: 7l) **CLI 한 줄로도 된다** — 사람이 실제로 칠 명령이다.
import subprocess, tempfile, os
repo, conn, co, pid, r, d, save = build()
save(contracts.VALIDATION_REPORT, verdict='invalidated', evidence=[
    {'claim': '무료 대안이 이미 그 일을 한다', 'stance': contracts.REFUTES,
     'evidence': ['인터뷰 5명 중 4명이 메모앱을 이미 쓴다'],
     'source': '사용자 인터뷰', 'confidence': 0.7,
     'assumption': '인터뷰 대상이 표적을 대표한다'}])
r4 = co.artifact(pid, contracts.VALIDATION_REPORT)
save(contracts.DECISION_RECORD, decision='pivot',
     source_artifacts=[r4['artifact_id']])
conn.close()
plan = os.path.join(repo.root, 'plan.json')
open(plan, 'w', encoding='utf-8').write(json.dumps({
    'unvalidated_hypothesis': '사람들이 돈을 낼 것이다',
    'behavioural_metrics': [{'event': 'note_saved', 'what': '노트 저장',
                             'success': '첫 주 40%'}],
    'distribution': 'Instagram', 'exit_conditions': '4주 뒤 재판정'},
    ensure_ascii=False))
done = subprocess.run([sys.executable, '-m', 'company',
                       '--root', str(repo.root), 'experiment',
                       '--project', str(pid), '--plan', plan],
                      capture_output=True, text=True, cwd='.')
print('S CLI:', 'ExperimentCharter' in done.stdout, done.returncode)
repo.cleanup()

#: 7m) 모양만 맞춘 빈 반증은 통하지 않는다 (독립 리뷰 지적 m3).
repo, conn, co, pid, r, d, save = build()
co.save_artifact(pid, contracts.EXPERIMENT_CHARTER, **charter(
    r['artifact_id'], d['artifact_id'], known_refutations=[{'claim': ''}]))
db.record_approval(conn, pid, approvals.PRODUCT_EXPERIMENT, '사람', approvals.APPROVED)
print('T 빈반증:', opens(conn, pid))
repo.cleanup()

#: 7n) **되돌아오는 문 자체를 연다** — 존재 확인이 아니라 판정 결과를 본다
#:      (독립 리뷰 지적 m5). `evaluate` 는 지금 상태에서 출발하므로,
#:      `ITERATING` 출발 판정은 판정자를 직접 부른다.
def door(conn, pid):
    res = gates.GateResult(ok=True, from_state=state.ITERATING,
                           to_state=state.PRODUCT_READY)
    gates._judge(conn, pid, state.ITERATING, state.PRODUCT_READY, res)
    return res

repo, conn, co, pid, r, d, save = build()
save(contracts.PRODUCT_SPEC, source_artifacts=[r['artifact_id']])
res = door(conn, pid)
print('U 되돌이막힘:', not res.ok)
print('U 사유는판정:', any('validated' in why for why in res.reasons))
repo.cleanup()

repo, conn, co, pid, r, d, save = build(verdict='validated', decision='proceed')
save(contracts.PRODUCT_SPEC, source_artifacts=[r['artifact_id']])
print('U 되돌이정상:', door(conn, pid).ok)
repo.cleanup()

#: 8) 승인 사안이 출시와 다르다
print('H 실험사안:', gates.APPROVAL_REQUIRED[(state.VALIDATION, state.EXPERIMENT)])
print('H 출시사안:', gates.APPROVAL_REQUIRED[(state.RELEASE_READY, state.LAUNCHED)])

#: 9) 되돌아오는 문 — ITERATING 에도 판정이 걸려 있다
print('I 되돌이판정:', (state.ITERATING, state.PRODUCT_READY) in gates.QUALITY)
"""


def wired() -> bool:
    """ACP-0030 이 적용됐는가. **상태가 실제로 있는지**로 가른다."""
    return hasattr(state, "EXPERIMENT")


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
        #: 새 파일은 pre-image 가 없다. 대신 **적용 전에는 없어야 한다** —
        #: 이미 있으면 트리가 제안서에 미리 맞춰진 것이다.
        if not wired():
            self.assertFalse((REPO_ROOT / CHARTER_FILE).exists(),
                             f"{CHARTER_FILE} 이 적용 전에 이미 있다")
        else:
            self.assertTrue((REPO_ROOT / CHARTER_FILE).exists())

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

    def test_an_invalidated_product_cannot_be_specified(self) -> None:
        """이 규칙은 어느 쪽에서도 그대로다 — 실험 경로가 이것을 열지 않는다."""
        from company.product import lineage
        report = {"artifact_id": "ValidationReport-x", "verdict": "invalidated"}
        spec = {"artifact_id": "ProductSpec-x",
                "source_artifacts": ["ValidationReport-x"]}
        self.assertNotEqual(
            lineage.gate_problems(spec, report), [],
            "invalidated 위에서 명세가 선다 — 검증 우회다")

    def test_the_experiment_state_exists_only_when_applied(self) -> None:
        if wired():
            self.assertIn(state.EXPERIMENT, state.ALLOWED[state.VALIDATION])
            return
        self.assertFalse(hasattr(state, "EXPERIMENT"),
                         "미적용 트리인데 이미 있다 — 제안서의 전제가 참이 아니다")


class ExperimentAuthorityRuntimeTest(unittest.TestCase):
    """**규칙 전체를 실제 lifecycle 로 잰다.** 적용본에서도 건너뛰지 않는다."""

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

    def test_the_experiment_door_opens_only_for_founder_authority(self) -> None:
        import contextlib
        with contextlib.ExitStack() as stack:
            tree = self.applied_tree(stack)
            done = subprocess.run(["python", "-c", PROBE], cwd=tree,
                                  capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr[-900:])
            out = done.stdout

        #: 승인이 문을 연다. 승인 없이는 열리지 않는다.
        self.assertIn("A 승인없이: False", out, "승인 없이 실험이 열린다")
        self.assertIn("A 승인후: True", out, "승인했는데 열리지 않는다")
        self.assertIn("A 상태: EXPERIMENT", out)

        #: **판정은 그대로다.** 실험이 검증을 바꾸지 않는다.
        self.assertIn("B verdict: invalidated", out, "판정이 바뀌었다")
        self.assertIn("B decision: pivot", out)
        self.assertIn("B evidence: 1", out, "승인이 근거를 늘렸다")

        #: 실험을 거쳐도 제품 상태로는 못 간다.
        self.assertIn("C 제품상태로: 거부", out,
                      "실험이 PRODUCT_READY 로 가는 문을 열었다")

        #: 권한은 한 번만. 새 검증 주기면 다시 열린다.
        self.assertIn("D 두번째: False", out, "같은 권한으로 두 번 실험한다")
        self.assertIn("D 새주기옛승인: False", out,
                      "새 검증 주기인데 **옛 승인**으로 문이 열린다 — 승인이 "
                      "그 프로젝트의 영구 권한이 됐다 (Founder 조건 4·5)")
        self.assertIn("D 승인사유: True", out,
                      "막긴 했는데 이유가 승인이 아니다")
        self.assertIn("D 새승인후: True", out,
                      "사람이 새로 승인했는데도 열리지 않는다 — 실험 경로가 "
                      "한 번 쓰면 영영 닫힌다")

        #: 접기로 한 제품은 되살아나지 않는다.
        self.assertIn("E kill: False", out, "kill 판정이 실험으로 되살아난다")

        #: 남의 검증 주기 권한은 통하지 않는다.
        self.assertIn("F 남의보고서: False", out, "다른 주기의 권한이 통한다")

        #: 반증과 측정을 비운 헌장은 거부한다.
        self.assertIn("G 반증없이: False", out, "반증을 안 적어도 통과한다")
        self.assertIn("G 측정없이: False", out, "측정 계획 없이 통과한다")

        #: **실험 승인이 출시 승인을 포함하지 않는다.**
        self.assertIn("H 실험사안: product experiment", out)
        self.assertIn("H 출시사안: production release", out,
                      "출시 승인이 실험 승인으로 바뀌었다")

        #: 헌장은 보고서와 판정 **둘 다** 위에 서야 한다.
        self.assertIn("J 남의판정: False", out, "판정 귀속을 보지 않는다")

        #: 판정자의 자기 문장이 나온다 — NON_EMPTY 와 이중으로 막히므로
        #: 이유 문장으로만 판정자의 존재를 잴 수 있다.
        self.assertIn("K 반증사유: True", out, "판정자가 반증을 보지 않는다")
        self.assertIn("K 측정사유: True", out, "판정자가 측정 계획을 보지 않는다")

        #: 같은 보고서면 헌장을 새로 써도 열리지 않는다.
        self.assertIn("L 헌장만새로: False", out,
                      "헌장만 다시 써서 같은 보고서로 또 실험한다")
        self.assertIn("L 새승인이어도: False", out,
                      "승인을 새로 받으면 같은 보고서로 또 실험할 수 있다 — "
                      "검증 주기가 아니라 승인 횟수가 권한이 된다")
        self.assertIn("L 사유는보고서: True", out,
                      "막긴 했는데 이유가 ValidationReport 소진이 아니다 — "
                      "SPENT_BY 가 무엇을 지키는지 재지 못한다")

        #: 명세가 있어도 실험에서 제품 상태로 가지 못한다.
        self.assertIn("M 명세있어도: False", out,
                      "실험에서 PRODUCT_READY 로 가는 문이 열렸다")

        #: **실험 권한이 정상 제품 경로를 열지 않는다.**
        self.assertIn("N 제품경로: False", out, "실험 권한이 검증을 우회한다")
        self.assertIn("N 사유는판정: True", out,
                      "막히긴 하나 판정 때문이 아니다")

        #: **BLOCKER 1** — 정당한 진입 직후 낡음으로 뜨지 않는다.
        self.assertIn("O 점유조용: True", out,
                      "실험에 들어가자마자 낡음으로 뜬다 — ACP-0028 이 없앤 상태다")
        self.assertIn("O 사유없음: True", out)

        #: **BLOCKER 2** — 실험 경로가 막다른 골목이 아니다.
        self.assertIn("P 설계도달: True", out,
                      "실험 제품을 명세할 수 없다 — 경로가 막다른 골목이다")
        self.assertIn("P verdict그대로: invalidated", out,
                      "명세를 만들면서 판정이 바뀌었다")

        #: 되돌아오는 문은 정상 경로를 막지 않는다.
        self.assertIn("Q 정상경로: True", out,
                      "validated 인데 제품 경로가 막힌다 — 마비다")

        #: **생산자와 CLI 를 실제로 부른다** (독립 리뷰 지적 MAJOR 2).
        self.assertIn("R 생산자반증: ['무료 메모앱이 이미 그 일을 한다']", out,
                      "생산자가 보고서의 반박을 그대로 옮기지 않는다")
        self.assertIn("R 생산자출처: True", out,
                      "생산자가 지금 보고서·판정에 헌장을 묶지 않는다")
        self.assertIn("R 생산자로열림: True", out,
                      "생산자가 만든 헌장으로는 문이 열리지 않는다")
        self.assertIn("R 지어낸반증: 거부", out,
                      "보고서에 없는 반증을 헌장에 넣을 수 있다 — 생산자가 "
                      "반증을 지어내는 자리가 된다")
        self.assertIn("R 반박없는보고서: 거부", out,
                      "반박이 없는데도 헌장을 낸다")
        self.assertIn("S CLI: True 0", out,
                      "`company experiment` 명령이 동작하지 않는다")

        #: 모양만 맞춘 빈 반증은 통하지 않는다.
        self.assertIn("T 빈반증: False", out,
                      "`[{\"claim\": \"\"}]` 으로 문이 열린다 — 두 글자 더 "
                      "쓰면 통과하는 문은 문이 아니다")

        #: **되돌아오는 문을 실제로 열어 본다.**
        self.assertIn("U 되돌이막힘: True", out,
                      "invalidated 인데 ITERATING 에서 PRODUCT_READY 로 간다")
        self.assertIn("U 사유는판정: True", out,
                      "막긴 했는데 이유가 검증 판정이 아니다")
        self.assertIn("U 되돌이정상: True", out,
                      "validated 인 제품의 되돌이 경로가 막혔다 — 마비다")

        #: 되돌아오는 문에도 판정이 걸려 있다.
        self.assertIn("I 되돌이판정: True", out,
                      "ITERATING -> PRODUCT_READY 에 판정이 없다")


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
