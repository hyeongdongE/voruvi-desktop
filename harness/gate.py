"""완료 게이트 — 하네스의 유일한 강제 규칙.

원칙 1: 테스트를 통과하지 않은 작업은 완료 처리하지 않는다.

구현 Task 는 현재 코드 지문에서 `test`와 `review` PASS를 요구한다. 명시적으로
바인딩된 읽기 전용 Task 는 가짜 테스트를 만들지 않고 `report`와
`report_review` PASS를 요구한다. 어느 쪽도 Provider 성공 문장만으로는 생기지
않고 Harness outcome adapter의 exact-link 검증을 거쳐야 한다.

지문 대조가 핵심이다. 코드를 한 글자라도 고치면 지문이 바뀌고
이전 pass 기록은 자동으로 무효가 되므로, Fix 이후 Re-test 없이
Complete 로 넘어가는 경로가 존재하지 않는다.

>>> 이 파일은 .claude/settings.json 에서 보호된다. 게이트를 완화하는 변경은
>>> 사람이 직접 해야 하며 에이전트가 스스로 할 수 없다.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from . import fingerprint, tasks

REQUIRED_KINDS = ("test", "review")
READ_ONLY_REQUIRED_KINDS = ("report", "report_review")

# 각 단계를 어떻게 기록해야 하는지. test 는 반드시 실제 실행을 거쳐야 하므로
# `test run` 을 안내한다 (`test pass` 를 손으로 치는 것은 거짓 보고다).
HOWTO = {
    "test": "python -m harness test run",
    "review": "governed independent Supervisor review 필요 (manual PASS 불가)",
    "report": "evidence-checked Supervisor TaskResult 필요",
    "report_review": "evidence-checked Supervisor ResultReview 필요",
}


@dataclass
class GateResult:
    ok: bool
    fingerprint: str
    reasons: list[str] = field(default_factory=list)
    evidence: dict[str, int] = field(default_factory=dict)
    required_kinds: tuple[str, ...] = REQUIRED_KINDS

    def report(self) -> str:
        head = "PASS" if self.ok else "BLOCKED"
        lines = [f"[gate:{head}] fingerprint={self.fingerprint[:12]}"]
        for kind in self.required_kinds:
            run_id = self.evidence.get(kind)
            mark = f"run#{run_id}" if run_id else "없음"
            lines.append(f"  - {kind}: {mark}")
        lines.extend(f"  ! {r}" for r in self.reasons)
        return "\n".join(lines)


def review_eligible(conn: sqlite3.Connection, task, run, root: Path,
                    current_fingerprint: str) -> tuple[bool, str]:
    """Verify an exact governed review, not a human-looking PASS label."""
    provenance = conn.execute(
        "SELECT * FROM review_provenance WHERE review_run_id=?",
        (run["id"],),
    ).fetchone()
    if provenance is None:
        return False, "manual or legacy-unverified review is audit-only"
    if (provenance["review_type"] != "INDEPENDENT_AI_REVIEW"
            or provenance["task_id"] != task["id"]
            or provenance["attempt_number"] != task["attempts"]
            or run["attempt"] != task["attempts"]
            or provenance["target_fingerprint"] != current_fingerprint
            or provenance["before_fingerprint"] != current_fingerprint
            or provenance["after_fingerprint"] != current_fingerprint):
        return False, "review Task/attempt/target fingerprint is stale or invalid"
    if (provenance["producer_assignment_id"] ==
            provenance["reviewer_assignment_id"]
            or provenance["producer_agent_id"] == provenance["reviewer_agent_id"]
            or provenance["producer_session_ref"] ==
            provenance["reviewer_session_ref"]
            or not provenance["producer_session_ref"]
            or not provenance["reviewer_session_ref"]):
        return False, "reviewer execution is not independent of producer"
    required_cross_provider = bool(tasks.validation(task).get(
        "cross_provider_review_required"))
    if required_cross_provider and (
            provenance["producer_provider"] == provenance["reviewer_provider"]
            or provenance["review_policy"] != "cross-provider-v1"):
        return False, "Task requires cross-provider independent review"
    # The DB row was inserted by the trusted outcome adapter.  Recheck its
    # referenced RuntimeAssignments at completion so missing/replaced sidecars
    # cannot turn a stale or forged run into completion evidence.
    from . import durable
    source_path = None
    if tasks.validation(task).get("project_source_bound"):
        from .source_root import for_task
        source_path = for_task(conn, root, int(task["id"]))
    assignments = []
    for role, assignment_id in (
            ("producer", provenance["producer_assignment_id"]),
            ("reviewer", provenance["reviewer_assignment_id"])):
        try:
            path = durable.runtime_assignment_path(assignment_id, root=root)
            if path.stat().st_size > 65536:
                return False, f"{role} RuntimeAssignment is oversized"
            assignment = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError, durable.DurableError):
            return False, f"{role} RuntimeAssignment is missing or invalid"
        if any((
            assignment.get("assignment_id") != assignment_id,
            assignment.get("task_id") != task["id"],
            assignment.get("attempt_number") != task["attempts"],
            assignment.get("execution_unit_id") != provenance["execution_unit_id"],
            assignment.get("run_id") != provenance["supervisor_run_id"],
            assignment.get("agent_manifest_id") != provenance[f"{role}_agent_id"],
            assignment.get("provider") != provenance[f"{role}_provider"],
            assignment.get("provider_session_ref") !=
                provenance[f"{role}_session_ref"],
            assignment.get("lifecycle") != durable.RUNTIME_ENDED,
            assignment.get("terminal_status") != "COMPLETED",
        )):
            return False, f"{role} RuntimeAssignment provenance differs"
        if source_path is not None and (
                assignment.get("project_source_root") != str(source_path) or
                assignment.get("project_source_end_fingerprint") !=
                current_fingerprint):
            return False, f"{role} RuntimeAssignment Project source differs"
        assignments.append(assignment)
    if assignments[0].get("runtime_instance_id") == assignments[1].get(
            "runtime_instance_id"):
        return False, "reviewer and producer share a runtime instance"
    if assignments[1].get("role") not in {
            "INTERNAL_REVIEWER", "INDEPENDENT_REVIEWER"}:
        return False, "reviewer assignment has no reviewer role"
    if required_cross_provider and assignments[1].get("role") != "INDEPENDENT_REVIEWER":
        return False, "cross-provider review lacks independent reviewer role"
    return True, ""


def evaluate(conn: sqlite3.Connection, task_id: int, root: Path) -> GateResult:
    """task_id 를 완료 처리해도 되는지 판정한다. 부작용 없음."""
    task = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if task is None:
        # No target exists: do not resolve a workspace or invent its identity.
        return GateResult(ok=False, fingerprint="", reasons=[f"task {task_id} 없음"])
    from . import verification_contract as verification
    try:
        verification.require_current(conn, task_id, root)
    except verification.ContractError as exc:
        return GateResult(ok=False, fingerprint="", reasons=[str(exc)])
    from .source_root import for_task
    source = for_task(conn, root, task_id)
    current = fingerprint.worktree_fingerprint(
        source, project_source=source != Path(root).resolve())
    result = GateResult(ok=True, fingerprint=current)
    budget_reason = verification.completion_budget_reason(conn, task_id)
    if budget_reason:
        result.ok = False
        result.reasons.append(budget_reason)

    def evaluate_kind(kind: str) -> None:
        # 같은 지문의 **마지막 실행이 pass** 여야 근거다. "pass 가 존재하는가" 로
        # 조회하면 같은 지문에서 나중에 기록된 fail 을 앞의 pass 가 가린다 —
        # 완료 시점 재검증이 켜진 뒤로는 pass 뒤 fail 이 실제로 쌓일 수 있다.
        row = conn.execute(
            "SELECT * FROM runs"
            " WHERE task_id = ? AND kind = ? AND fingerprint = ?"
            " ORDER BY id DESC LIMIT 1",
            (task_id, kind, current),
        ).fetchone()
        if row is not None and row["result"] != "pass":
            result.ok = False
            result.reasons.append(
                f"현재 코드 상태의 마지막 {kind} 실행이 실패다 (run#{row['id']})."
                f" 통과할 때까지 완료할 수 없다"
            )
            return
        if row is None:
            result.ok = False
            result.reasons.append(
                f"현재 코드 상태에서 통과한 {kind} 기록이 없다"
                f" (`{HOWTO[kind]}` 필요)"
            )
        elif kind == "review":
            eligible, reason = review_eligible(conn, task, row, root, current)
            if not eligible:
                result.ok = False
                result.reasons.append(f"review run#{row['id']} is not completion-eligible: {reason}")
            else:
                result.evidence[kind] = row["id"]
        else:
            if kind == "test" and tasks.validation(task).get("verification_profile"):
                from .verification_execution import test_evidence_valid
                if not test_evidence_valid(conn, root, task_id, row):
                    result.ok = False
                    result.reasons.append("isolated test evidence is missing, stale or changed")
                    return
            result.evidence[kind] = row["id"]

    if tasks.execution_mode(task) == tasks.EXECUTION_MODE_READ_ONLY_REPORT:
        result.required_kinds = READ_ONLY_REQUIRED_KINDS
        for kind in READ_ONLY_REQUIRED_KINDS:
            evaluate_kind(kind)
        from . import read_only_results
        for check in read_only_results.evaluate_result(
                conn, root=root, task_id=task_id):
            if not check["ok"]:
                result.ok = False
                result.reasons.append(
                    f"read-only {check['name']} invalid: {check['detail']}")
                if check["name"] in {"provenance", "freshness", "integrity"}:
                    result.evidence.pop("report_review", None)
    else:
        result.required_kinds = REQUIRED_KINDS
        for kind in REQUIRED_KINDS:
            evaluate_kind(kind)
    return result
