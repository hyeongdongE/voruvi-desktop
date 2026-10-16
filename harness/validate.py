"""완료 검증 — "완료했다는 말"과 "실제 완료"를 분리한다.

Task 를 COMPLETED 로 바꾸기 전에 바인딩된 evidence contract를 확인한다.
구현 Task의 네 검사는 그대로이며, 읽기 전용 Task는 acceptance/provenance/
freshness/integrity 네 검사를 사용한다. 하나라도 실패하면 완료가 아니다.

| 검사 | 무엇을 보는가 | 근거 |
|---|---|---|
| **acceptance** | reviewer 가 PASS 했고 미해결 blocker/major 지적이 없다 | `runs`, `findings` |
| **build** | 코드가 컴파일된다 (문법/임포트) | `runs` kind=build |
| **tests** | task 에 지정된 테스트 명령이 통과했다 | `runs` kind=test |
| **regression** | 전체 테스트 스위트가 통과했다 | `runs` kind=regression |

네 근거 모두 **현재 코드 지문에서** 나온 것이어야 한다. 코드를 고치면 지문이
바뀌어 이전 근거가 전부 무효가 되므로, 고친 뒤 재검증 없이 완료할 수 없다.

`evaluate()` 는 순수 조회다 — 아무것도 실행하지 않는다. 실제 실행은 `collect()`.
그래서 훅에서 빠르게 상태만 확인할 수 있다.

>>> 이 파일은 보호 대상이다. 검사를 완화하는 변경은 사람이 직접 해야 한다.
"""

from __future__ import annotations

import sqlite3
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import db, fingerprint, gate, tasks

#: 완료를 막는 지적사항 심각도
BLOCKING_SEVERITIES = ("blocker", "major")

CHECKS = ("acceptance", "build", "tests", "regression")

#: 검사 이름 → `runs.kind`. 둘이 다른 이유는 test 만 단수이기 때문이다
#: (`gate.py` 와 `harness test run` 이 이미 'test' 를 쓴다). 이 표가 없으면
#: 검사가 조용히 "기록 없음" 으로 떨어져 절대 통과하지 못한다.
CHECK_KIND = {"build": "build", "tests": "test", "regression": "regression"}


@dataclass
class Check:
    name: str
    ok: bool
    detail: str
    run_id: int | None = None


@dataclass
class Report:
    task_id: int
    fingerprint: str
    checks: list[Check] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(c.ok for c in self.checks)

    @property
    def failures(self) -> list[Check]:
        return [c for c in self.checks if not c.ok]

    def render(self) -> str:
        head = "PASS" if self.ok else "BLOCKED"
        lines = [
            f"[completion:{head}] task #{self.task_id} "
            f"fingerprint={self.fingerprint[:12]}"
        ]
        for check in self.checks:
            mark = "OK  " if check.ok else "FAIL"
            ref = f" (run#{check.run_id})" if check.run_id else ""
            lines.append(f"  {mark} {check.name:<11}{ref}  {check.detail}")
        return "\n".join(lines)


def _latest_pass(
    conn: sqlite3.Connection, task_id: int, kind: str, fp: str
) -> sqlite3.Row | None:
    """같은 지문의 **마지막 실행이 pass** 일 때만 그 행을 돌려준다.

    "pass 가 존재하는가" 로 조회하면 같은 지문에서 나중에 기록된 fail 을
    앞의 pass 가 가린다. 마지막으로 안 사실이 실패라면 근거는 없는 것이다.
    fail 뒤 pass(재검증 성공)는 지금과 같이 통과한다.
    """
    row = conn.execute(
        "SELECT * FROM runs WHERE task_id = ? AND kind = ?"
        " AND fingerprint = ? ORDER BY id DESC LIMIT 1",
        (task_id, kind, fp),
    ).fetchone()
    if row is None or row["result"] != "pass":
        return None
    return row


def _evidence_check(
    conn: sqlite3.Connection, task_id: int, name: str, fp: str, how: str
) -> Check:
    kind = CHECK_KIND[name]
    row = _latest_pass(conn, task_id, kind, fp)
    if row is None:
        stale = conn.execute(
            "SELECT COUNT(*) AS n FROM runs WHERE task_id = ? AND kind = ?"
            " AND result = 'pass'",
            (task_id, kind),
        ).fetchone()["n"]
        why = (
            "이전 통과 기록이 있으나 그 뒤 코드가 바뀌어 무효(STALE)"
            if stale
            else "통과 기록 없음"
        )
        return Check(name, False, f"{why} — {how}")
    return Check(name, True, row["summary"] or "통과", row["id"])


def evaluate(conn: sqlite3.Connection, task_id: int, root: Path) -> Report:
    """완료 가능 여부를 판정한다. 명령을 실행하지 않는 순수 조회."""
    task = db.get_task(conn, task_id)
    if task is None:
        # Like Gate, an unknown target must deny without resolving a source.
        return Report(task_id=task_id, fingerprint="", checks=[
            Check(c, False, f"task #{task_id} 없음") for c in CHECKS])
    from .source_root import for_task
    source = for_task(conn, root, task_id)
    fp = fingerprint.worktree_fingerprint(
        source, project_source=source != Path(root).resolve())
    report = Report(task_id=task_id, fingerprint=fp)

    if tasks.execution_mode(task) == tasks.EXECUTION_MODE_READ_ONLY_REPORT:
        # Lazy import avoids the durable -> recovery -> promotion -> validate
        # initialization cycle while keeping this evaluation side-effect free.
        from . import read_only_results
        report.checks = [Check(item["name"], bool(item["ok"]), item["detail"])
                         for item in read_only_results.evaluate_result(
                             conn, root=root, task_id=task_id)]
        return report

    # 1. acceptance — reviewer 판정 + 미해결 지적사항
    gate_result = gate.evaluate(conn, task_id, root)
    review_run_id = gate_result.evidence.get("review")
    review = (conn.execute("SELECT * FROM runs WHERE id=?", (review_run_id,)).fetchone()
              if review_run_id else None)
    blocking = [
        f for f in tasks.open_findings(conn, task_id)
        if f["severity"] in BLOCKING_SEVERITIES
    ]
    if review is None:
        detail = "; ".join(reason for reason in gate_result.reasons
                           if "review" in reason or "리뷰" in reason) or \
            "현재 코드 상태의 completion-eligible reviewer PASS 없음"
        report.checks.append(Check("acceptance", False, detail))
    elif blocking:
        report.checks.append(
            Check(
                "acceptance",
                False,
                f"미해결 {'/'.join(BLOCKING_SEVERITIES)} 지적사항 {len(blocking)}건",
            )
        )
    else:
        criteria_count = len(tasks.criteria(task))
        report.checks.append(
            Check(
                "acceptance",
                True,
                f"reviewer PASS, 기준 {criteria_count}개, 미해결 지적 없음",
                review["id"],
            )
        )

    # 2~4. 실행 근거
    report.checks.append(
        _evidence_check(conn, task_id, "build", fp, "`harness validate` 필요")
    )
    report.checks.append(
        _evidence_check(conn, task_id, "tests", fp, "`harness test run` 필요")
    )
    report.checks.append(
        _evidence_check(conn, task_id, "regression", fp, "`harness validate` 필요")
    )
    return report


def _run(command: str, root: Path) -> tuple[str, int]:
    proc = subprocess.run(
        command, shell=True, cwd=str(root), capture_output=True, text=True
    )
    tail = (proc.stdout + proc.stderr).strip().splitlines()
    return ("\n".join(tail[-15:]), proc.returncode)


def collect(
    conn: sqlite3.Connection, task_id: int, root: Path, echo=print
) -> list[Check]:
    """build / test / regression 을 실제로 실행하고 결과를 기록한다.

    acceptance 는 reviewer 가 기록한다. 여기서 돌리는 것은 **명령으로 확인할 수
    있는 셋** 이다.

    ## test 가 여기 있는 이유

    예전에는 build 와 regression 만 돌렸다. test 는 `harness test run` 이
    만들고 그것은 VERIFYING 에서만 돈다는 것이 이유였다.

    그런데 지문은 ignore 되지 않은 추적 파일 전부의 내용 해시다. 문서를
    고치거나 같은 워크트리에서 다른 작업이 파일을 만들기만 해도 지문이 바뀌고,
    REVIEWING 중인 task 의 test 근거가 그 순간 STALE 이 된다. REVIEWING 에서
    VERIFYING 으로 돌아가는 길은 없으므로, 남는 수단은 **있지도 않은 결함으로
    반려하는 것** 뿐이었다. 근거 없는 반려는 CLI 가 거부하는 바로 그것이다.

    build 와 regression 은 이 함수가 다시 돌려서 스스로 치유되는데 test 만
    그러지 못한 것은 규칙이 아니라 비대칭이었다. 그래서 셋을 같게 만든다.

    **게이트는 넓어지지 않는다.** REVIEWING 에 들어오려면 `harness test run`
    이 실제로 통과해야 하고(그 전이의 유일한 경로다), 코드가 바뀌면 review
    근거도 함께 무효가 되어 `evaluate()` 의 acceptance 검사가 막는다. 즉
    "테스트를 통과한 적 없는 구현" 도, "고친 뒤 재리뷰하지 않은 구현" 도
    이 변경으로 완료되지 않는다.

    명령은 task 가 소유한 것만 쓴다 - `tasks.test_command()` 가 그 유일한
    출처다. 여기서 임의의 명령을 받지 않는다.
    """
    task = tasks.resolve_task(conn, task_id)
    validation = tasks.validation(task)
    if validation.get("verification_required"):
        raise tasks.TaskError("customer verification may only run through the approved isolated Dispatcher profile; host validation denied")
    results: list[Check] = []
    # Project design Tasks validate a specification, not the whole AI Company
    # repository.  When their contract supplies a focused test but no separate
    # regression command, rerun that same real command for regression evidence.
    # Final Core T4 remains an explicit, separately scheduled check.
    regression_fallback = db.DEFAULT_REGRESSION_COMMAND
    if (validation.get("project_id") is not None and
            validation.get("required_capability") in
            {"ux.design", "ui.design", "arch.design"} and
            validation.get("test_command")):
        regression_fallback = tasks.test_command(task)

    for kind, command in (
        ("build", validation.get("build_command") or db.DEFAULT_BUILD_COMMAND),
        ("test", tasks.test_command(task)),
        (
            "regression",
            validation.get("regression_command") or regression_fallback,
        ),
    ):
        echo(f"$ {command}")
        from .source_root import for_task
        source_path = for_task(conn, root, task_id)
        output, code = _run(command, source_path)
        result = "pass" if code == 0 else "fail"
        run_id = tasks.record_run(
            conn, task_id, kind, result, source_path, command, f"exit={code}"
        )
        if code != 0:
            echo(output)
        echo(f"{kind} {result} (run#{run_id})\n")
        results.append(Check(kind, code == 0, f"exit={code}", run_id))
    return results
