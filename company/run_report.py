"""Company Run 관찰 — 이미 기록된 것을 읽어서 정리한다.

## 새 표를 만들지 않는다

지표를 남기려고 저장소를 늘리지 않았다. 필요한 것이 **이미 전부 기록돼 있기
때문**이다.

    stage duration   project_transitions.created_at 사이의 간격
    gate result      gate_results.ok / reasons
    retry count      같은 목표 상태에서 막힌 횟수 (gate_results)
    artifact count   artifacts
    human approval   approvals
    engineering_run_id / decision   department_runs.external_ref / decisions
    failure point    마지막으로 막힌 게이트, 또는 실패한 부서 실행

같은 사실을 두 곳에 적으면 언젠가 둘이 어긋나고, 그때 어느 쪽이 맞는지
알 수 없게 된다. 그래서 이 모듈은 **읽기만 한다.** 쓰는 함수가 없다.

분석 시스템이 아니다. 한 프로젝트가 어디까지 갔고 어디서 막혔는지 한눈에
보려는 것뿐이다.

## 라벨이 지금도 사실인지만은 기록이 아니라 판정이다

상태 라벨은 전이 시점의 사실이라, 그 뒤 명세가 개정되면 라벨은 그대로인데
조건은 더 이상 만족되지 않는다. 그래서 `gates.revalidate()` 에게 한 번 묻고
그 답을 상태 줄에 함께 보인다. 판정도 문구도 여기 것이 아니다 - 규칙은
게이트, 문구는 `company/labels.py` 다. 재평가 역시 읽기만 하므로 이 모듈은
여전히 **쓰는 함수가 없다.**
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime

from . import db, gates, labels


def _parse(stamp: str) -> datetime | None:
    try:
        return datetime.fromisoformat(stamp)
    except (TypeError, ValueError):
        return None


def _seconds(start: str, end: str) -> int:
    first, second = _parse(start), _parse(end)
    if first is None or second is None:
        return 0
    return int((second - first).total_seconds())


@dataclass(frozen=True)
class Stage:
    """상태 하나에 머문 구간."""

    to_state: str
    from_state: str | None
    actor: str
    at: str
    seconds: int

    def line(self) -> str:
        origin = self.from_state or "(시작)"
        return f"{origin} -> {self.to_state}  {self.seconds}s  by {self.actor}"


@dataclass
class RunReport:
    project_id: int
    name: str
    state: str
    stages: list[Stage] = field(default_factory=list)
    #: 목표 상태 -> 게이트 판정 순서 (True 통과 / False 차단)
    gate_results: dict[str, list[bool]] = field(default_factory=dict)
    #: 목표 상태 -> 통과 전에 막힌 횟수
    retries: dict[str, int] = field(default_factory=dict)
    #: artifact_type -> 건수
    artifacts: dict[str, int] = field(default_factory=dict)
    #: department -> 실행 수
    department_runs: dict[str, int] = field(default_factory=dict)
    #: 사람이 승인한 사안 -> 판정 (approved / rejected)
    approvals: dict[str, str] = field(default_factory=dict)
    #: 바깥 시스템 실행 id (engineering_run_id 등)
    external_runs: list[str] = field(default_factory=list)
    #: 내려진 결정들
    decisions: list[str] = field(default_factory=list)
    #: 마지막으로 막힌 곳. 끝까지 갔으면 None
    failure_point: str | None = None
    duration_seconds: int = 0
    #: 지금 상태 라벨이 **아직도** 자기 진입 조건을 만족하는가
    #: (`gates.revalidate` 의 판정. 읽기만 하는 판정이라 여기 담아도 된다).
    #: 낡은 라벨은 `report()` 에서 상태 줄에 함께 보인다.
    label_check: gates.GateResult | None = None

    @property
    def artifact_count(self) -> int:
        return sum(self.artifacts.values())

    @property
    def retry_count(self) -> int:
        return sum(self.retries.values())

    def report(self) -> str:
        lines = [
            f"[run] project #{self.project_id} {self.name}",
            # 라벨이 낡았으면 그 사실이 라벨 옆에 붙는다. 만족하면 조용하다 -
            # 문구는 `company/labels.py` 한 곳에서만 정해진다.
            labels.annotate(f"  현재 상태 : {self.state}",
                            self.label_check, self.state),
            f"  총 소요   : {self.duration_seconds}s",
            f"  Artifact  : {self.artifact_count}건 {self.artifacts}",
            f"  재시도    : {self.retry_count}회 {self.retries or '{}'}",
            f"  부서 실행 : {self.department_runs or '{}'}",
            f"  사람 승인 : {self.approvals or '{}'}",
            f"  외부 실행 : {self.external_runs or '[]'}",
            f"  결정      : {self.decisions or '[]'}",
        ]
        lines.extend("  " + stage.line() for stage in self.stages)
        lines.append(f"  막힌 곳   : {self.failure_point or '없음'}")
        return "\n".join(lines)


def build(conn: sqlite3.Connection, project_id: int) -> RunReport:
    """한 프로젝트의 진행을 읽어 정리한다. 아무것도 쓰지 않는다."""
    project = db.get_project(conn, project_id)
    if project is None:
        raise ValueError(f"project {project_id} 없음")

    report = RunReport(
        project_id=project_id,
        name=project["name"],
        state=project["state"],
        # 라벨은 전이 시점의 사실이다. 지금도 사실인지는 게이트에게 묻는다 -
        # 여기서 판정하지 않는다. `revalidate()` 도 읽기만 한다.
        label_check=gates.revalidate(conn, project_id),
    )

    transitions = db.rows(conn, "project_transitions", project_id)
    for index, row in enumerate(transitions):
        previous = transitions[index - 1]["created_at"] if index else row["created_at"]
        report.stages.append(Stage(
            to_state=row["to_state"],
            from_state=row["from_state"],
            actor=row["actor"],
            at=row["created_at"],
            seconds=_seconds(previous, row["created_at"]),
        ))
    if transitions:
        report.duration_seconds = _seconds(
            transitions[0]["created_at"], transitions[-1]["created_at"])

    blocked: list[str] = []
    for row in db.rows(conn, "gate_results", project_id):
        ok = bool(row["ok"])
        report.gate_results.setdefault(row["to_state"], []).append(ok)
        if not ok:
            report.retries[row["to_state"]] = report.retries.get(row["to_state"], 0) + 1
            reasons = json.loads(row["reasons"]) or ["(사유 없음)"]
            blocked.append(f"gate {row['from_state']} -> {row['to_state']}: {reasons[0]}")

    for row in db.rows(conn, "artifacts", project_id):
        report.artifacts[row["artifact_type"]] = (
            report.artifacts.get(row["artifact_type"], 0) + 1)

    for row in db.rows(conn, "department_runs", project_id):
        report.department_runs[row["department"]] = (
            report.department_runs.get(row["department"], 0) + 1)
        if row["external_ref"] and row["external_ref"] not in report.external_runs:
            report.external_runs.append(row["external_ref"])
        if row["status"] == "failed":
            blocked.append(f"{row['department']} 실행 실패: {row['note']}")

    for row in db.rows(conn, "approvals", project_id):
        report.approvals[row["subject"]] = row["decision"]

    for row in db.rows(conn, "decisions", project_id):
        report.decisions.append(row["decision"])

    # 끝까지 갔으면 지금 막혀 있는 것이 아니다. 마지막으로 막힌 곳만 남긴다.
    report.failure_point = blocked[-1] if blocked else None
    return report
