"""Task 연산 — 생성, 의존성, 상태 전이, 시도 횟수, 리뷰 지적사항.

상태 변경은 전부 `transition()` 을 거친다. 여기서만 `tasks.status` 를 UPDATE 하고,
모든 변경은 `transitions` 표에 감사 기록으로 남는다.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from . import db, fingerprint, states

ACTORS = ("planner", "implementer", "reviewer", "orchestrator", "human", "gate")

FINDING_CATEGORIES = (
    "acceptance",
    "correctness",
    "regression",
    "architecture",
    "security",
    "error_handling",
    "test_quality",
)
SEVERITIES = ("blocker", "major", "minor")

EXECUTION_MODE_IMPLEMENTATION = "IMPLEMENTATION"
EXECUTION_MODE_READ_ONLY_REPORT = "READ_ONLY_REPORT"
EXECUTION_MODES = (
    EXECUTION_MODE_IMPLEMENTATION,
    EXECUTION_MODE_READ_ONLY_REPORT,
)


class TaskError(RuntimeError):
    """루프 규칙 위반. 메시지는 그대로 에이전트에게 보여준다."""


# ------------------------------------------------------------------- goals

def create_goal(conn: sqlite3.Connection, title: str) -> int:
    cur = conn.execute(
        "INSERT INTO goals(title, status, created_at, updated_at)"
        " VALUES (?, 'active', ?, ?)",
        (title, db.now(), db.now()),
    )
    conn.commit()
    return cur.lastrowid


def resolve_goal(
    conn: sqlite3.Connection, goal_id: int | None, allow_inactive: bool = False
) -> sqlite3.Row:
    """goal_id 가 없으면 활성 Goal 을 쓴다.

    allow_inactive 는 조회 전용 명령(board, task list)을 위한 것이다. Goal 이
    완료된 뒤에도 결과를 볼 수 있어야 한다. 새 task 를 만드는 쪽은 활성 Goal 을
    요구한다 — 끝난 Goal 에 작업을 덧붙이면 무엇이 완료된 것인지 흐려진다.
    """
    if goal_id:
        goal = db.get_goal(conn, goal_id)
    else:
        goal = db.active_goal(conn) or (db.latest_goal(conn) if allow_inactive else None)
    if goal is None:
        raise TaskError('활성 Goal 이 없다. `python -m harness goal new "<목표>"` 로 시작하라.')
    return goal


def resolve_task(conn: sqlite3.Connection, task_id: int) -> sqlite3.Row:
    task = db.get_task(conn, task_id)
    if task is None:
        raise TaskError(f"task #{task_id} 가 없다.")
    return task


# -------------------------------------------------------------------- tasks

def create_task(
    conn: sqlite3.Connection,
    goal_id: int,
    objective: str,
    acceptance_criteria: list[str],
    priority: int = 3,
    depends_on: list[int] | None = None,
    max_attempts: int = db.DEFAULT_MAX_ATTEMPTS,
    validation: dict | None = None,
    execution_policy: tuple[str, int] | None = None,
    policy_bound_by: str = "planner",
    policy_provenance: str = "task creation",
) -> int:
    if not objective.strip():
        raise TaskError("objective 는 비워 둘 수 없다.")
    if not acceptance_criteria:
        raise TaskError(
            "acceptance_criteria 가 비었다. 무엇을 만족해야 끝인지 적지 않으면 "
            "reviewer 가 판정할 근거가 없다."
        )
    if max_attempts < 1:
        raise TaskError("max_attempts 는 1 이상이어야 한다.")

    validation = validation or {}
    validation.setdefault("execution_mode", EXECUTION_MODE_IMPLEMENTATION)
    if validation["execution_mode"] not in EXECUTION_MODES:
        raise TaskError(
            f"unknown execution_mode: {validation['execution_mode']}")
    validation.setdefault("test_command", db.DEFAULT_TEST_COMMAND)
    validation.setdefault("checks", [])

    cur = conn.execute(
        "INSERT INTO tasks(goal_id, objective, priority, status, attempts,"
        " max_attempts, acceptance_criteria, validation_requirements,"
        " created_at, updated_at)"
        " VALUES (?, ?, ?, 'PLANNED', 0, ?, ?, ?, ?, ?)",
        (
            goal_id,
            objective,
            priority,
            max_attempts,
            json.dumps(acceptance_criteria, ensure_ascii=False),
            json.dumps(validation, ensure_ascii=False),
            db.now(),
            db.now(),
        ),
    )
    task_id = cur.lastrowid
    policy_ref, policy_version = execution_policy or (
        db.LEGACY_POLICY_REF, db.LEGACY_POLICY_VERSION)
    policy = conn.execute(
        "SELECT 1 FROM execution_policies WHERE policy_ref=? AND policy_version=?",
        (policy_ref, int(policy_version)),
    ).fetchone()
    if policy is None:
        conn.rollback()
        raise TaskError(
            f"execution policy 가 없다: {policy_ref}@{int(policy_version)}")
    conn.execute(
        "INSERT INTO task_execution_policies"
        "(task_id,policy_ref,policy_version,bound_at,bound_by,provenance)"
        " VALUES (?,?,?,?,?,?)",
        (task_id, policy_ref, int(policy_version), db.now(),
         str(policy_bound_by)[:120], str(policy_provenance)[:500]),
    )
    for dep in depends_on or []:
        add_dependency(conn, task_id, dep)
    _record_transition(conn, task_id, None, states.PLANNED, "planner", "task 생성")
    conn.commit()
    return task_id


def add_dependency(conn: sqlite3.Connection, task_id: int, depends_on: int) -> None:
    if task_id == depends_on:
        raise TaskError(f"task #{task_id} 가 자기 자신에 의존할 수 없다.")
    if db.get_task(conn, depends_on) is None:
        raise TaskError(f"의존 대상 task #{depends_on} 가 없다.")
    if _reaches(conn, depends_on, task_id):
        raise TaskError(
            f"순환 의존: #{task_id} → #{depends_on} 을 추가하면 사이클이 생긴다."
        )
    conn.execute(
        "INSERT OR IGNORE INTO task_deps(task_id, depends_on) VALUES (?, ?)",
        (task_id, depends_on),
    )
    conn.commit()


def _reaches(conn: sqlite3.Connection, start: int, target: int) -> bool:
    """start 에서 의존 간선을 따라가 target 에 닿는가 (사이클 탐지)."""
    seen: set[int] = set()
    stack = [start]
    while stack:
        node = stack.pop()
        if node == target:
            return True
        if node in seen:
            continue
        seen.add(node)
        stack.extend(
            r["depends_on"]
            for r in conn.execute(
                "SELECT depends_on FROM task_deps WHERE task_id = ?", (node,)
            )
        )
    return False


def dependencies(conn: sqlite3.Connection, task_id: int) -> list[int]:
    return [
        r["depends_on"]
        for r in conn.execute(
            "SELECT depends_on FROM task_deps WHERE task_id = ? ORDER BY depends_on",
            (task_id,),
        )
    ]


def unmet_dependencies(conn: sqlite3.Connection, task_id: int) -> list[sqlite3.Row]:
    """아직 COMPLETED 가 아닌 선행 task 들."""
    return conn.execute(
        "SELECT t.* FROM tasks t"
        " JOIN task_deps d ON d.depends_on = t.id"
        " WHERE d.task_id = ? AND t.status != ?"
        " ORDER BY t.id",
        (task_id, states.COMPLETED),
    ).fetchall()


# --------------------------------------------------------------- transitions

def _record_transition(
    conn: sqlite3.Connection,
    task_id: int,
    from_status: str | None,
    to_status: str,
    actor: str,
    note: str | None,
) -> None:
    conn.execute(
        "INSERT INTO transitions(task_id, from_status, to_status, actor, note,"
        " created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (task_id, from_status, to_status, actor, note, db.now()),
    )


def _transition(
    conn: sqlite3.Connection,
    task_id: int,
    to_status: str,
    actor: str = "orchestrator",
    note: str | None = None,
    *,
    commit: bool,
    **fields,
) -> sqlite3.Row:
    """상태를 바꾸는 유일한 통로. 허용되지 않은 전이는 TransitionError.

    **검사와 쓰기는 원자적이어야 한다.** 전에는 상태를 읽고(`resolve_task`),
    검사하고(`states.check`), 그 다음에 `WHERE id = ?` 로 썼다. 세 단계 사이에
    다른 실행이 끼어들 수 있어서, 두 호출이 같은 `REVIEWING` 을 읽고 **둘 다**
    성공했다.

    실측 (sandbox DB, 같은 task 에 동시 전이):

        complete + complete  -> 둘 다 SUCCESS, COMPLETED 전이 기록 2건
        complete + fail      -> 둘 다 SUCCESS, 최종 COMPLETED 인데
                                전이 기록에 REVIEWING->FAILED 가 남는다

    두 번째가 특히 나쁘다 - 리뷰어가 FAIL 한 task 가 COMPLETED 로 끝난다.
    "완료했다는 말"과 "실제 완료"를 갈라놓는 것이 이 함수의 존재 이유인데,
    경쟁 상태에서는 그 구분이 무너졌다.

    그래서 UPDATE 에 **우리가 읽은 상태**를 조건으로 건다 (compare-and-swap).
    그 사이에 누가 먼저 바꿨으면 `rowcount == 0` 이 되고, 진 쪽은 조용히
    덮어쓰는 대신 `TransitionError` 를 받는다. 전이 규칙(`states.check`)도
    상태 표도 그대로다 - 바뀌는 것은 **언제 판정이 확정되는가** 뿐이다.
    """
    task = resolve_task(conn, task_id)
    states.check(task["status"], to_status)

    assignments = {"status": to_status, **fields, "updated_at": db.now()}
    clause = ", ".join(f"{k} = ?" for k in assignments)
    cursor = conn.execute(
        f"UPDATE tasks SET {clause} WHERE id = ? AND status = ?",
        (*assignments.values(), task_id, task["status"]),
    )
    if cursor.rowcount == 0:
        # 우리가 읽은 뒤에 다른 실행이 먼저 전이시켰다. 되돌리고 사실을 알린다.
        conn.rollback()
        current = resolve_task(conn, task_id)
        raise states.TransitionError(
            f"task #{task_id} 의 상태가 그 사이에 바뀌었다: "
            f"{task['status']} → {current['status']}. "
            f"{task['status']} → {to_status} 를 적용하지 않았다.\n"
            f"  같은 task 에 두 명령이 동시에 걸렸을 때 일어난다. "
            f"현재 상태를 다시 보고 판단하라."
        )
    _record_transition(conn, task_id, task["status"], to_status, actor, note)
    if commit:
        conn.commit()
    return resolve_task(conn, task_id)


def transition(
    conn: sqlite3.Connection,
    task_id: int,
    to_status: str,
    actor: str = "orchestrator",
    note: str | None = None,
    **fields,
) -> sqlite3.Row:
    """Public canonical transition; commits exactly as before."""
    return _transition(
        conn, task_id, to_status, actor, note, commit=True, **fields)


#: goal_id 를 지정하지 않은 조회는 **활성 Goal 로 한정**해야 한다.
#: 이것이 없으면 완료했거나 접은 Goal 의 task 가 계속 "다음 할 일"로 올라온다.
ACTIVE_GOAL_ONLY = (
    " AND goal_id IN (SELECT id FROM goals WHERE status = 'active')"
)


def refresh_ready(conn: sqlite3.Connection, goal_id: int | None = None) -> list[int]:
    """선행 task 가 모두 COMPLETED 인 PLANNED task 를 READY 로 올린다."""
    sql = "SELECT * FROM tasks WHERE status = ?"
    params: list = [states.PLANNED]
    if goal_id is not None:
        sql += " AND goal_id = ?"
        params.append(goal_id)
    else:
        sql += ACTIVE_GOAL_ONLY

    promoted = []
    for task in conn.execute(sql + " ORDER BY id", params).fetchall():
        if not unmet_dependencies(conn, task["id"]):
            transition(
                conn, task["id"], states.READY, "orchestrator", "의존성 충족"
            )
            promoted.append(task["id"])
    return promoted


def next_task(conn: sqlite3.Connection, goal_id: int | None = None) -> sqlite3.Row | None:
    """다음에 착수할 task: 우선순위(작을수록 높음) → id 순."""
    refresh_ready(conn, goal_id)
    sql = "SELECT * FROM tasks WHERE status IN (?, ?, ?, ?, ?)"
    params: list = [
        states.RUNNING, states.VERIFYING, states.REVIEWING,
        states.FAILED, states.READY,
    ]
    if goal_id is not None:
        sql += " AND goal_id = ?"
        params.append(goal_id)
    else:
        sql += ACTIVE_GOAL_ONLY
    # 이미 진행 중인 것이 있으면 그것을 먼저 끝낸다.
    ordering = (
        " ORDER BY CASE status"
        f" WHEN '{states.RUNNING}' THEN 0"
        f" WHEN '{states.VERIFYING}' THEN 0"
        f" WHEN '{states.REVIEWING}' THEN 0"
        f" WHEN '{states.FAILED}' THEN 1"
        " ELSE 2 END, priority, id LIMIT 1"
    )
    return conn.execute(sql + ordering, params).fetchone()


def start(conn: sqlite3.Connection, task_id: int, actor: str = "implementer") -> sqlite3.Row:
    """READY → RUNNING. 시도 횟수를 하나 올린다."""
    task = resolve_task(conn, task_id)
    from . import verification_contract as verification
    if verification.contract(conn, task_id) or validation(task).get("verification_required"):
        raise TaskError("versioned verification requires the canonical claim/budget path")
    if task["status"] != states.READY:
        raise TaskError(
            f"task #{task_id} 는 {task['status']} 상태다. READY 여야 착수할 수 있다.\n"
            f"  다음 할 일: {states.NEXT_ACTION[task['status']]}"
        )
    if task["attempts"] >= task["max_attempts"]:
        return block(
            conn,
            task_id,
            f"시도 {task['attempts']}/{task['max_attempts']} 소진",
            actor="orchestrator",
        )
    return transition(
        conn,
        task_id,
        states.RUNNING,
        actor,
        f"attempt {task['attempts'] + 1}/{task['max_attempts']}",
        attempts=task["attempts"] + 1,
    )


def start_for_claim(
    conn: sqlite3.Connection, task_id: int, actor: str = "orchestrator"
) -> sqlite3.Row:
    """READY -> RUNNING inside a transaction owned by ExecutionClaim.

    This is intentionally not a second start rule.  It applies the same state,
    attempt-budget and transition-log semantics as :func:`start`, but leaves
    COMMIT to the caller so the claim row and transition become indivisible.
    """
    task = resolve_task(conn, task_id)
    if task["status"] != states.READY:
        raise TaskError(
            f"task #{task_id} 는 {task['status']} 상태다. READY 여야 claim 할 수 있다."
        )
    if task["attempts"] >= task["max_attempts"]:
        raise TaskError(
            f"task #{task_id} 의 시도 {task['attempts']}/{task['max_attempts']} 가 소진됐다"
        )
    return _transition(
        conn, task_id, states.RUNNING, actor,
        f"attempt {task['attempts'] + 1}/{task['max_attempts']} — ExecutionClaim",
        commit=False, attempts=task["attempts"] + 1)


def retry(conn: sqlite3.Connection, task_id: int, actor: str = "orchestrator") -> sqlite3.Row:
    """FAILED → READY. 시도가 소진됐으면 BLOCKED 로 보낸다 (무한 반복 방지)."""
    task = resolve_task(conn, task_id)
    if task["status"] != states.FAILED:
        raise TaskError(f"task #{task_id} 는 FAILED 가 아니다 ({task['status']}).")
    if task["attempts"] >= task["max_attempts"]:
        return block(
            conn,
            task_id,
            f"시도 {task['attempts']}/{task['max_attempts']} 소진 — 사람 개입 필요",
            actor=actor,
        )
    return transition(conn, task_id, states.READY, actor, "재시도")


def block(
    conn: sqlite3.Connection, task_id: int, reason: str, actor: str = "human"
) -> sqlite3.Row:
    return transition(
        conn, task_id, states.BLOCKED, actor, reason, blocked_reason=reason
    )


def unblock(conn: sqlite3.Connection, task_id: int, note: str | None = None) -> sqlite3.Row:
    """BLOCKED 해제는 사람의 결정이다. 시도 횟수도 함께 되돌려 준다."""
    task = resolve_task(conn, task_id)
    if task["status"] != states.BLOCKED:
        raise TaskError(f"task #{task_id} 는 BLOCKED 가 아니다 ({task['status']}).")
    extra = {"blocked_reason": None}
    if task["attempts"] >= task["max_attempts"]:
        extra["max_attempts"] = task["attempts"] + 1
    return transition(conn, task_id, states.READY, "human", note or "사람이 해제", **extra)


# ------------------------------------------------------------ runs & findings

def record_run(
    conn: sqlite3.Connection,
    task_id: int,
    kind: str,
    result: str,
    root: Path,
    command: str | None = None,
    summary: str | None = None,
) -> int:
    task = resolve_task(conn, task_id)
    cur = conn.execute(
        "INSERT INTO runs(task_id, attempt, kind, result, command, summary,"
        " fingerprint, head_ref, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            task_id,
            task["attempts"],
            kind,
            result,
            command,
            summary,
            fingerprint.worktree_fingerprint(
                root, project_source=bool(validation(task).get("project_source_bound"))),
            fingerprint.head_ref(root),
            db.now(),
        ),
    )
    conn.commit()
    return cur.lastrowid


def add_finding(
    conn: sqlite3.Connection,
    task_id: int,
    category: str,
    severity: str,
    detail: str,
    evidence: str | None = None,
    run_id: int | None = None,
) -> int:
    if category not in FINDING_CATEGORIES:
        raise TaskError(
            f"알 수 없는 category: {category}. 가능: {', '.join(FINDING_CATEGORIES)}"
        )
    if severity not in SEVERITIES:
        raise TaskError(f"알 수 없는 severity: {severity}. 가능: {', '.join(SEVERITIES)}")
    task = resolve_task(conn, task_id)
    cur = conn.execute(
        "INSERT INTO findings(run_id, task_id, attempt, category, severity, detail,"
        " evidence, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            run_id, task_id, task["attempts"], category, severity, detail,
            evidence, db.now(),
        ),
    )
    conn.commit()
    return cur.lastrowid


def open_findings(conn: sqlite3.Connection, task_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM findings WHERE task_id = ? AND resolved = 0 ORDER BY id",
        (task_id,),
    ).fetchall()


def resolve_finding(conn: sqlite3.Connection, task_id: int, finding_id: int,
                    *, reason: str, evidence_run: int, fingerprint: str,
                    rework_task_id: int | None = None) -> None:
    """지적 **하나**를 닫는다. 근거 없이는 닫히지 않는다.

    앞서는 `resolve_findings(task_id)` 가 그 task 의 미해결 지적을 **한 번에**
    resolved=1 로 바꿨고, `review pass` 가 그것을 무조건 불렀다. 그래서
    `validate.py` 의 "미해결 blocker/major 가 있으면 acceptance 실패" 가지가
    **닿을 수 없는 코드**가 됐다 — PASS 가 기록되는 순간 미해결이 0건이 되므로
    그 조건이 참이 될 수 없다. 판정을 무력화한 것은 코드가 아니라 데이터였다.

    그래서 넷을 요구한다.

    1. **어느 지적인가** — 하나씩 지목한다. 통째로 닫는 길은 없다.
    2. **어느 task 의 것인가** — 남의 task 의 지적을 닫지 못한다.
    3. **무엇을 근거로** — 지금 지문에서 통과한 실행을 가리켜야 한다.
       문장만으로는 닫히지 않는다.
    4. **언제·어느 지문에서** — 낡은 근거로 닫는 것을 막는다.
    """
    row = conn.execute(
        "SELECT * FROM findings WHERE id = ?", (finding_id,)
    ).fetchone()
    if row is None:
        raise TaskError(f"지적사항 #{finding_id} 이 없다")
    if row["task_id"] != task_id:
        raise TaskError(
            f"지적사항 #{finding_id} 은 task #{row['task_id']} 것이다. "
            f"task #{task_id} 에서 닫을 수 없다"
        )
    if row["resolved"]:
        raise TaskError(f"지적사항 #{finding_id} 은 이미 해소됐다")
    if not (reason or "").strip():
        raise TaskError("해소에는 이유가 필요하다")
    run = conn.execute(
        "SELECT * FROM runs WHERE id = ?", (evidence_run,)
    ).fetchone()
    if run is None:
        raise TaskError(f"근거 실행 run#{evidence_run} 이 없다")
    evidence_task_id = task_id if rework_task_id is None else rework_task_id
    if rework_task_id is not None:
        original = resolve_task(conn, task_id)
        rework = resolve_task(conn, rework_task_id)
        original_validation = validation(original)
        rework_validation = validation(rework)
        if (rework_task_id == task_id or rework["status"] != states.COMPLETED or
                rework_validation.get("rework_finding_id") != finding_id or
                original_validation.get("project_id") is None or
                rework_validation.get("project_id") !=
                original_validation.get("project_id") or
                rework_validation.get("supersedes_task_id") != task_id):
            raise TaskError("rework Task is not an exact completed Finding correction")
        promoted = conn.execute(
            "SELECT review_run_id FROM supervisor_outcome_promotions "
            "WHERE task_id=? AND fingerprint=? AND review_run_id IS NOT NULL",
            (rework_task_id, fingerprint)).fetchall()
        if not any(conn.execute(
                "SELECT 1 FROM runs WHERE id=? AND task_id=? AND kind='review' "
                "AND result='pass' AND fingerprint=?",
                (item["review_run_id"], rework_task_id, fingerprint)
        ).fetchone() is not None for item in promoted):
            raise TaskError("rework Finding needs current promoted independent Review")
    if run["task_id"] != evidence_task_id:
        raise TaskError(
            f"run#{evidence_run} 은 task #{run['task_id']} 것이다 — "
            f"task #{evidence_task_id} 의 실행만 근거로 쓸 수 있다"
        )
    if run["result"] != "pass":
        raise TaskError(f"run#{evidence_run} 은 통과 기록이 아니다 ({run['result']})")
    if run["fingerprint"] != fingerprint:
        raise TaskError(
            f"run#{evidence_run} 은 지문 {run['fingerprint']} 의 기록인데 "
            f"지금은 {fingerprint} 다 — 낡은 근거로 닫을 수 없다"
        )
    conn.execute("UPDATE findings SET resolved = 1 WHERE id = ?", (finding_id,))
    conn.execute(
        "INSERT INTO finding_resolutions(finding_id, task_id, fingerprint,"
        " reason, evidence_run, resolved_at) VALUES (?, ?, ?, ?, ?, ?)",
        (finding_id, task_id, fingerprint, reason.strip(), evidence_run, db.now()),
    )
    conn.commit()


def resolutions(conn: sqlite3.Connection, task_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM finding_resolutions WHERE task_id = ? ORDER BY id",
        (task_id,),
    ).fetchall()


# --------------------------------------------------------------------- views

def criteria(task: sqlite3.Row) -> list[str]:
    return json.loads(task["acceptance_criteria"])


def validation(task: sqlite3.Row) -> dict:
    return json.loads(task["validation_requirements"])


def execution_mode(task: sqlite3.Row) -> str:
    """Return the immutable presentation/execution contract bound at creation.

    Tasks created before the additive contract remain implementation Tasks.
    The mode does not add lifecycle states; it selects which evidence contract
    the existing completion gate evaluates.
    """
    value = validation(task).get("execution_mode", EXECUTION_MODE_IMPLEMENTATION)
    if value not in EXECUTION_MODES:
        raise TaskError(f"unknown execution_mode: {value}")
    return value


def test_command(task: sqlite3.Row) -> str:
    return validation(task).get("test_command") or db.DEFAULT_TEST_COMMAND


def goal_tasks(conn: sqlite3.Connection, goal_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM tasks WHERE goal_id = ? ORDER BY priority, id", (goal_id,)
    ).fetchall()


def goal_progress(conn: sqlite3.Connection, goal_id: int) -> dict[str, int]:
    counts = {s: 0 for s in states.ALL}
    for row in conn.execute(
        "SELECT status, COUNT(*) AS n FROM tasks WHERE goal_id = ? GROUP BY status",
        (goal_id,),
    ):
        counts[row["status"]] = row["n"]
    return counts
