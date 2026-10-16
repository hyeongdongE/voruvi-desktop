"""프로젝트 실행 명령 — 기존 부서와 오케스트레이터를 **부르기만** 한다.

## 왜 이 파일이 생겼나

Run A 를 돌릴 때 `python -m company` 에는 `status` 와 `snapshot` 밖에 없었다.
그래서 프로젝트를 만들고 부서를 돌리는 순서를 `_workspace/` 안의 스크립트에
적어 돌렸고, 그 자리는 git 이 무시한다 - **실행 절차가 저장소에 남지 않았다.**

여기 있는 것은 그 순서뿐이다.

## 판단하지 않는다

상태를 옮기는 것은 그대로 `Orchestrator.transition()` 이고, 게이트도 계약도
부서도 그대로다. 이 파일에는 게이트 규칙도, 상태 표도, 승인 판정도 없다.
있으면 규칙이 두 곳에 생기고 언젠가 갈라진다.

승인은 사람만 남긴다 (`approve`). 오케스트레이터가 스스로 승인하는 경로는
여기에도 없다 - `--by` 없이는 부를 수 없다.
"""

from __future__ import annotations

import json

import sqlite3
from pathlib import Path

from . import approvals, contracts, db, gates, labels, run_report, state
from .adapters import engineering as engineering_adapter
from .design import DesignLead
from .design import sources as design_sources
from .orchestrator import Orchestrator
from .product import ProductGTMLead, inputs as project_inputs
from .product import skills as product_skills
from . import research

#: 사람 교정을 남기는 자리. 새 표를 만들지 않는다 - 부서 실행과 같은 줄에
#: 시간순으로 남아야 무엇이 자동이고 무엇이 사람 손인지 한눈에 보인다.
HUMAN = "human"
CORRECTION = "correction"


class LifecycleError(RuntimeError):
    """실행 명령을 진행할 수 없다."""


def company(conn: sqlite3.Connection) -> Orchestrator:
    return Orchestrator(conn)


def lead(orchestrator: Orchestrator, sources: str | Path,
         research_plan: str | Path | None = None) -> ProductGTMLead:
    """관측은 추적되는 파일에서만 온다.

    `research_plan` 을 주면 조사하지 않기로 판정한 물음의 Skill 을 돌리지 않는다.
    주지 않으면 예전 그대로 전부 돈다 (`company/research/plan.py`).
    """
    plan = research.load_plan(research_plan) if research_plan else None
    return ProductGTMLead(
        orchestrator, product_skills.FileSourceProvider(sources),
        research_plan=plan)


def project_id(conn: sqlite3.Connection, name: str) -> int:
    row = conn.execute(
        "SELECT id FROM projects WHERE name = ? ORDER BY id DESC LIMIT 1",
        (name,),
    ).fetchone()
    if row is None:
        raise LifecycleError(f"프로젝트가 없다: {name!r}")
    return int(row["id"])


# ------------------------------------------------------------- 명령

def create(conn: sqlite3.Connection, name: str) -> int:
    return company(conn).create_project(name)


def discover(conn: sqlite3.Connection, pid: int, sources: str | Path,
             inputs_path: str | Path,
             research_plan: str | Path | None = None) -> dict:
    given = project_inputs.load(inputs_path)
    return lead(company(conn), sources, research_plan).discover(
        pid, given.founder_goal)


def validate(conn: sqlite3.Connection, pid: int, sources: str | Path,
             research_plan: str | Path | None = None) -> dict:
    return lead(company(conn), sources, research_plan).validate(pid)


def charter(conn: sqlite3.Connection, pid: int,
            plan_path: str | Path) -> dict:
    """실험 헌장을 만든다. **사람이 쓴 계획 파일**에서 읽는다.

    무엇을 모르는 채로 만드는지, 무엇을 행동으로 잴지는 사람이 정한다 —
    `specify()` 의 `features` 와 같은 규율이다. 반증만은 지어내지 않고
    지금 ValidationReport 에서 그대로 옮긴다.

    **관측 파일을 받지 않는다.** 헌장은 이미 저장된 보고서만 읽는다 — 읽지도
    않을 파일을 요구하면 Founder 의 명령이 상관없는 산출물에 묶인다
    (독립 리뷰 지적 m10).
    """
    raw = json.loads(Path(plan_path).read_text(encoding="utf-8"))
    #: 관측 제공자를 **비워서** 만든다 — 헌장은 이미 저장된 보고서만 읽는다.
    #: `lead()` 는 파일 제공자를 강제하므로 여기서는 부르지 않는다.
    product = ProductGTMLead(
        company(conn), product_skills.FixtureSourceProvider({}))
    return product.charter(
        pid,
        unvalidated_hypothesis=raw["unvalidated_hypothesis"],
        behavioural_metrics=raw["behavioural_metrics"],
        distribution=raw["distribution"],
        exit_conditions=raw["exit_conditions"],
        known_refutations=raw.get("known_refutations"),
    )


def decide(conn: sqlite3.Connection, pid: int, sources: str | Path) -> tuple[str, dict]:
    """판정하고 **그 판정을 기록한다.**

    Run A 에서는 `decide()` 만 불렀고 CONTINUE 는 아무 기록도 남기지 않았다.
    무엇을 계속하기로 했는지가 트레이스에 없으면 나중에 되짚을 수 없다.
    """
    product = lead(company(conn), sources)
    outcome = product.decide(pid)
    record = product.record_decision(pid, outcome)
    return outcome, record


def specify(conn: sqlite3.Connection, pid: int, sources: str | Path,
            inputs_path: str | Path,
            research_plan: str | Path | None = None) -> dict:
    given = project_inputs.load(inputs_path)
    return lead(company(conn), sources, research_plan).specify(
        pid,
        features=given.features,
        success_criteria=given.success_criteria,
        non_goals=given.non_goals,
        insights=given.insights,
        constraints=given.constraints,
        value_proposition=given.value_proposition,
        target_user=given.target_user,
        problem=given.problem,
    )


def revise(conn: sqlite3.Connection, pid: int, sources: str | Path,
           inputs_path: str | Path, resolves: list[str]) -> dict:
    given = project_inputs.load(inputs_path)
    return lead(company(conn), sources).revise(
        pid,
        features=given.features,
        resolves_feedback=resolves,
        success_criteria=given.success_criteria,
        non_goals=given.non_goals,
        insights=given.insights,
        constraints=given.constraints,
        value_proposition=given.value_proposition,
    )


def design(conn: sqlite3.Connection, pid: int,
           hints: list[str] | None = None,
           references: str | Path | None = None) -> dict:
    """레퍼런스 파일을 주면 **실제 참고처가 연결된 채로** 그린다.

    Run A/B 에서 외부 참고는 한 번도 설계에 도달하지 못했다 - 연결된 Provider 를
    넘길 자리가 없었기 때문이다. 이 인자가 그 자리다. 주지 않으면 예전처럼
    아무 참고처도 열리지 않고, 라우터가 그 사실을 `skipped` 에 남긴다.
    """
    providers = (design_sources.providers_from_file(references)
                 if references else None)
    return DesignLead(company(conn)).design(pid, hints, providers=providers)


def engineering(conn: sqlite3.Connection, verification: dict,
                root: str | Path | None = None):
    """기존 Engineering Harness 를 그대로 쓰는 Adapter.

    `verification` 은 호출자가 준다. Company 는 이 프로젝트를 무엇으로
    검증하는지 모르고, 기본값으로 넘어가면 남의 저장소를 검사하게 된다.
    """
    runner = engineering_adapter.HarnessRunner(
        Path(root) if root else db.project_root(), verification=verification)
    return engineering_adapter.EngineeringAdapter(company(conn), runner)


def submit(conn: sqlite3.Connection, pid: int, verification: dict,
           root: str | Path | None = None) -> str:
    """ProductSpec + DesignSpec 을 하네스에 적재한다. 구현은 하네스가 한다."""
    return engineering(conn, verification, root).submit(pid)


def submission_note(conn: sqlite3.Connection, pid: int,
                    engineering_run_id: str) -> str:
    """그 실행을 적재할 때 남긴 기록 한 줄 (request / tasks / screens / flows).

    사람에게 보여줄 숫자를 여기서 다시 세지 않는다. 다시 세면 화면이 빠진
    적재에도 그럴듯한 숫자를 보여줄 수 있게 되고, 화면 코드 없이 넘어갔던
    Project #3 가 정확히 그 모양이었다. 기록에 남은 것만 보여준다.
    """
    for row in reversed(db.rows(conn, "department_runs", pid)):
        if (row["department"] == engineering_adapter.DEPARTMENT
                and row["external_ref"] == engineering_run_id
                and row["status"] == engineering_adapter.SUBMITTED):
            return row["note"] or ""
    return ""


def collect(conn: sqlite3.Connection, pid: int, engineering_run_id: str,
            verification: dict, root: str | Path | None = None) -> dict:
    """하네스 결과를 읽어 EngineeringResult 로 남긴다.

    끝나지 않은 실행에는 EngineeringResult 가 없다 - Adapter 가 거부하고
    `department_runs` 에 실패로 남긴다. 여기서 예외를 삼키지 않는다.
    """
    return engineering(conn, verification, root).collect(pid, engineering_run_id)


def advance(conn: sqlite3.Connection, pid: int, to_state: str,
            actor: str = "orchestrator", note: str | None = None,
            *, expected_state: str | None = None,
            expected_version: int | None = None,
            request_id: str | None = None) -> str:
    if not state.is_valid(to_state):
        raise LifecycleError(
            f"알 수 없는 상태: {to_state!r}. 가능: {', '.join(state.ALL)}")
    return company(conn).transition(
        pid, to_state, actor=actor, note=note,
        expected_state=expected_state, expected_version=expected_version,
        request_id=request_id)


def approve(conn: sqlite3.Connection, pid: int, subject: str, by: str,
            decision: str = approvals.APPROVED, note: str | None = None) -> int:
    """사람이 내린 결정만 들어온다.

    Run A 감사에서 `db.record_approval()` 을 부르는 곳이 테스트뿐이었다.
    승인 축이 코드로는 서 있고 운영으로는 서 있지 않았다는 뜻이다.
    """
    if subject not in approvals.SUBJECTS:
        raise LifecycleError(
            f"알 수 없는 승인 사안: {subject!r}. "
            f"가능: {', '.join(approvals.SUBJECTS)}")
    if decision not in approvals.DECISIONS:
        raise LifecycleError(
            f"알 수 없는 결정: {decision!r}. "
            f"가능: {', '.join(approvals.DECISIONS)}")
    if not str(by).strip():
        raise LifecycleError("누가 결정했는지 없으면 사람 승인이 아니다 (--by)")
    return db.record_approval(conn, pid, subject, by.strip(), decision, note)


def correct(conn: sqlite3.Connection, pid: int, by: str, note: str,
            artifact_ref: str | None = None) -> int:
    """사람이 무엇을 고쳤는지 남긴다.

    고치는 것 자체는 부서 명령(`revise` 등)으로 한다. 여기서는 **사람 손이
    닿았다는 사실**을 남긴다 - Run A 에서는 그것을 적을 자리가 없었다.
    """
    if not str(by).strip():
        raise LifecycleError("누가 고쳤는지 없으면 기록이 아니다 (--by)")
    if not str(note).strip():
        raise LifecycleError("무엇을 왜 고쳤는지 없으면 기록이 아니다 (--note)")
    current = company(conn).state_of(pid)
    return db.record_department_run(
        conn, pid, HUMAN, current, CORRECTION,
        note=f"{by.strip()}: {note.strip()}", external_ref=artifact_ref)


def report(conn: sqlite3.Connection, pid: int) -> str:
    return run_report.build(conn, pid).report()


def show(conn: sqlite3.Connection, pid: int) -> str:
    """프로젝트 한 건의 지금 모습. 무엇이 있고 다음에 무엇을 해야 하는지."""
    orchestrator = company(conn)
    row = orchestrator.project(pid)
    current = row["state"]
    # 라벨이 **지금도** 사실인지 한 번 묻고, 그 답을 두 줄에 함께 쓴다.
    # 판정은 게이트가, 문구는 `company/labels.py` 가 한다 - 여기서 규칙도
    # 문구도 다시 적지 않는다.
    check = gates.revalidate(conn, pid)
    lines = [
        f"#{pid} {row['name']} [{current}]",
        f"  {labels.note(check, current)}",
        f"  다음 할 일: {labels.next_action(check, current)}",
        f"  갈 수 있는 곳: {', '.join(sorted(state.ALLOWED.get(current, ()))) or '(없음 - 종료)'}",
    ]
    for artifact_type in contracts.ALL_TYPES:
        payload = orchestrator.artifact(pid, artifact_type)
        if payload is not None:
            lines.append(f"  {artifact_type}: {payload['artifact_id']}")
    open_items = DesignLead(orchestrator).open_feedback(pid)
    if open_items:
        lines.append(f"  답을 기다리는 DesignFeedback: {len(open_items)}건")
    return "\n".join(lines)


def projects(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return list(conn.execute("SELECT * FROM projects ORDER BY id"))
