"""하네스 CLI — `python -m harness <command>`

에이전트가 개발 루프의 상태를 읽고 쓰는 유일한 통로.
Claude Code 가 이미 잘 하는 일(파일 편집, 검색, 대화)은 여기 없다.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

from . import (context, db, evolve, fingerprint, gate, isolate, manifest,
               memory, states, tasks, tools, validate)
from .tasks import TaskError


def relax_encoding_errors() -> None:
    """좁은 콘솔 인코딩에서 출력이 죽지 않게 한다.

    Windows 의 기본 텍스트 인코딩은 UTF-8 이 아니라 ANSI 코드페이지다
    (한국어 Windows = cp949). 이 코드베이스의 사람용 출력에는 cp949 가 담지
    못하는 U+2014(EM DASH) 가 곳곳에 있어서, `python -m harness board` 같은
    명령이 UnicodeEncodeError 로 죽는다. `PYTHONUTF8=1` 이 그동안 이것을
    가려 왔을 뿐이다 — 환경변수에 기대는 것은 이식성이 아니다.

    stdout 의 **인코딩은 그대로 두고** errors 만 backslashreplace 로 바꾼다.
    cp949 콘솔에서 한글은 여전히 한글로 보이고, 담을 수 없는 문자만 u2014
    형태의 이스케이프로 보인다. 인코딩을 UTF-8 로 갈아 끼우면 코드페이지가
    949 인 CMD 에서는 오히려 한글이 전부 깨진다.

    stderr 는 CPython 이 이미 backslashreplace 로 열어 주므로 손대지 않는다.
    reconfigure() 가 없는 스트림(테스트의 io.StringIO 등)은 조용히 건너뛴다 —
    그런 스트림에는 인코더가 없어서 애초에 이 문제가 없다.
    """
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is None:
        return
    try:
        reconfigure(errors="backslashreplace")
    except (ValueError, OSError):
        # 재설정이 불가능한 스트림이라도 CLI 를 세우지는 않는다.
        pass


def _root() -> Path:
    return db.project_root()


def _pick_task(conn, task_id: int | None):
    """--task 가 없으면 다음에 처리해야 할 task 를 자동으로 고른다.

    고른 task 에 열린 실행 단위가 있으면 **여기서 lease 를 다시 센다.**
    task 를 만지는 명령은 전부 이 함수를 지나므로, 갱신을 한 자리에 두면
    명령마다 흩어 놓지 않아도 된다.
    """
    if task_id is not None:
        task = tasks.resolve_task(conn, task_id)
    else:
        task = tasks.next_task(conn)
        if task is None:
            raise TaskError("처리할 task 가 없다. `python -m harness board` 로 확인하라.")
    _touch_unit(task["id"])
    return task


# --------------------------------------------------------------------- goal

def cmd_goal_new(args) -> int:
    conn = db.connect()
    goal_id = tasks.create_goal(conn, args.title)
    db.log_event(conn, "cli", "goal new", args.title)
    print(f"goal #{goal_id} 생성: {args.title}")
    print("다음: planner 서브에이전트로 task 분해 → `python -m harness plan load <파일>`")
    return 0


def cmd_goal_list(args) -> int:
    conn = db.connect()
    for g in conn.execute("SELECT * FROM goals ORDER BY id DESC LIMIT ?", (args.limit,)):
        counts = tasks.goal_progress(conn, g["id"])
        done = counts[states.COMPLETED]
        total = sum(counts.values())
        print(f"#{g['id']:>3}  {g['status']:<9} [{done}/{total}]  {g['title']}")
    return 0


def cmd_goal_abandon(args) -> int:
    """Goal 을 접는다. 완료가 아니라 '더 진행하지 않음' 이다.

    이것이 없으면 포기한 Goal 이 영원히 활성 상태로 남아 Stop hook 이 계속
    미완료를 알린다. 접는 것과 끝낸 것은 다르므로 status 를 구분해 남긴다.
    """
    conn = db.connect()
    goal = tasks.resolve_goal(conn, args.id)
    pending = [
        t for t in tasks.goal_tasks(conn, goal["id"])
        if t["status"] != states.COMPLETED
    ]
    # 접는 goal 의 task 를 그대로 두면, RUNNING 인 것이
    # `governor.occupancy()` 의 실행 자리를 영원히 차지한다. 그 자리는 goal 이
    # 접혔는지 묻지 않고 세어지므로 다음 실행이 `live_units` 한도에 걸려
    # 거부된다 (G0 파일럿 실측: goal #24 를 접은 뒤 task #119 가 104분간
    # RUNNING 으로 남았고, 접은 지 57분 만에 정상 task 셋이 5/4 로 막혔다).
    #
    # 새 장치는 만들지 않는다. 아래 두 걸음은 `cmd_task_block` 이 이미 쓰는
    # 것과 같다 — 접는 것은 task 하나를 막는 일이 goal 크기로 커진 것뿐이다.
    closed = []
    for task in pending:
        if task["status"] == states.BLOCKED:
            continue
        tasks.block(conn, task["id"],
                    f"goal #{goal['id']} 중단: {args.reason}",
                    actor="orchestrator")
        _release_unit(task["id"], f"goal #{goal['id']} 중단")
        closed.append(task["id"])
    conn.execute(
        "UPDATE goals SET status = 'abandoned', updated_at = ? WHERE id = ?",
        (db.now(), goal["id"]),
    )
    conn.commit()
    db.log_event(conn, "cli", "goal abandon", args.reason, task_id=None)
    print(f"goal #{goal['id']} 중단: {args.reason}")
    if pending:
        print(f"미완료로 남은 task {len(pending)}개: {[t['id'] for t in pending]}")
    if closed:
        print(f"실행 자리를 비우려고 BLOCKED 로 보낸 task: {closed}")
    return 0


# --------------------------------------------------------------------- plan

PLAN_HELP = """계획 JSON 형식:

{
  "goal_id": 1,
  "tasks": [
    {
      "ref": "t1",
      "objective": "커밋 메시지 파서 구현",
      "priority": 1,
      "depends_on": [],
      "acceptance_criteria": ["type/scope/subject 를 분리한다", "형식 위반 시 오류를 낸다"],
      "max_attempts": 3,
      "validation_requirements": {
        "test_command": "python -m unittest discover -s tests -q",
        "checks": ["새 테스트가 실패 케이스를 포함한다"]
      }
    }
  ]
}

depends_on 에는 같은 파일 안의 "ref" 문자열 또는 이미 존재하는 task id(정수)를 쓴다."""


def cmd_plan_load(args) -> int:
    conn = db.connect()
    payload = json.loads(Path(args.file).read_text(encoding="utf-8"))
    goal = tasks.resolve_goal(conn, payload.get("goal_id") or args.goal)

    entries = payload.get("tasks") or []
    if not entries:
        raise TaskError("계획에 task 가 없다.")

    ref_map: dict[str, int] = {}
    created: list[int] = []
    for entry in entries:
        deps = []
        for dep in entry.get("depends_on") or []:
            if isinstance(dep, int):
                deps.append(dep)
            elif dep in ref_map:
                deps.append(ref_map[dep])
            else:
                raise TaskError(f"알 수 없는 의존 참조: {dep!r} (앞선 task 의 ref 여야 한다)")
        task_id = tasks.create_task(
            conn,
            goal_id=goal["id"],
            objective=entry["objective"],
            acceptance_criteria=entry.get("acceptance_criteria") or [],
            priority=int(entry.get("priority", 3)),
            depends_on=deps,
            max_attempts=int(entry.get("max_attempts", db.DEFAULT_MAX_ATTEMPTS)),
            validation=entry.get("validation_requirements"),
        )
        created.append(task_id)
        if entry.get("ref"):
            ref_map[entry["ref"]] = task_id

    promoted = tasks.refresh_ready(conn, goal["id"])
    db.log_event(conn, "cli", "plan load", f"goal={goal['id']} tasks={created}")
    print(f"goal #{goal['id']} 에 task {len(created)}개 등록: {created}")
    print(f"의존성 충족으로 READY 전환: {promoted or '없음'}")
    return cmd_board(argparse.Namespace(goal=goal["id"]))


def cmd_plan_add(args) -> int:
    conn = db.connect()
    goal = tasks.resolve_goal(conn, args.goal)
    validation = {"test_command": args.test_command} if args.test_command else None
    task_id = tasks.create_task(
        conn,
        goal_id=goal["id"],
        objective=args.objective,
        acceptance_criteria=args.criteria,
        priority=args.priority,
        depends_on=args.depends or [],
        max_attempts=args.max_attempts,
        validation=validation,
    )
    tasks.refresh_ready(conn, goal["id"])
    print(f"task #{task_id} 등록 (goal #{goal['id']})")
    return 0


# --------------------------------------------------------------------- task

def _fmt_task_line(conn, task) -> str:
    deps = tasks.dependencies(conn, task["id"])
    dep_txt = f" deps={deps}" if deps else ""
    return (
        f"#{task['id']:>3}  P{task['priority']}  {task['status']:<10}"
        f" {task['attempts']}/{task['max_attempts']}{dep_txt}  {task['objective']}"
    )


def cmd_task_list(args) -> int:
    conn = db.connect()
    goal = tasks.resolve_goal(conn, args.goal, allow_inactive=True)
    for task in tasks.goal_tasks(conn, goal["id"]):
        print(_fmt_task_line(conn, task))
    return 0


def cmd_task_show(args) -> int:
    conn = db.connect()
    task = _pick_task(conn, args.id)
    root = _root()
    from .source_root import for_task
    source = for_task(conn, root, task["id"])
    current = fingerprint.worktree_fingerprint(
        source, project_source=source != Path(root).resolve())

    print(f"task #{task['id']}  {task['status']}  P{task['priority']}"
          f"  attempts={task['attempts']}/{task['max_attempts']}")
    print(f"objective: {task['objective']}")
    if task["blocked_reason"]:
        print(f"blocked: {task['blocked_reason']}")

    deps = tasks.dependencies(conn, task["id"])
    if deps:
        unmet = [t["id"] for t in tasks.unmet_dependencies(conn, task["id"])]
        print(f"dependencies: {deps}  (미충족: {unmet or '없음'})")

    print("acceptance criteria:")
    for i, c in enumerate(tasks.criteria(task), 1):
        print(f"  {i}. {c}")

    val = tasks.validation(task)
    print(f"validation: {val.get('test_command')}")
    for c in val.get("checks") or []:
        print(f"  - {c}")

    print(f"현재 코드 지문: {current[:12]}")
    runs = conn.execute(
        "SELECT * FROM runs WHERE task_id = ? ORDER BY id", (task["id"],)
    ).fetchall()
    if not runs:
        print("기록된 test/review 없음")
    for r in runs:
        stale = "" if r["fingerprint"] == current else "  (STALE: 코드가 이후 변경됨)"
        print(f"  run#{r['id']:>3} a{r['attempt']} {r['kind']:<7} {r['result']:<5}"
              f" {r['fingerprint'][:12]}{stale}  {r['summary'] or ''}")

    findings = tasks.open_findings(conn, task["id"])
    if findings:
        print("미해결 리뷰 지적사항:")
        for f in findings:
            print(f"  [{f['severity']}/{f['category']}] {f['detail']}")
            if f["evidence"]:
                print(f"      근거: {f['evidence']}")

    print(f"다음 할 일: {states.NEXT_ACTION[task['status']]}")
    return 0


def cmd_task_next(args) -> int:
    conn = db.connect()
    task = tasks.next_task(conn, args.goal)
    if task is None:
        print("처리할 task 가 없다.")
        return 1
    print(_fmt_task_line(conn, task))
    print(f"다음 할 일: {states.NEXT_ACTION[task['status']]}")
    return 0


def cmd_task_refresh(args) -> int:
    conn = db.connect()
    promoted = tasks.refresh_ready(conn, args.goal)
    print(f"READY 로 전환된 task: {promoted or '없음'}")
    return 0


def cmd_task_start(args) -> int:
    """착수는 **관문 넷을 순서대로** 지난다 (#19).

    회수 → 배타 → 시도 → (예산 + lease). 순서가 규율이다. 시도를 아끼려고
    예산을 앞으로 당기고 싶어지지만, 그러면 한도가 한 칸 헐거워진다 —
    이유는 (3) 에 적어 뒀다.
    """
    conn = db.connect()
    root = _root()
    durable, governor = _durable(), _governor()

    #: (1) 죽은 실행을 회수한다. 크래시로 갇힌 시도를 되돌리는 유일한 통로다.
    #:     쓸어 보지 못하면 착수하지 않는다 — 이 task 를 잡고 있는 죽은 자리가
    #:     있는지 없는지 모르는 채로 미는 것이 가장 나쁘다 (fail-closed).
    try:
        swept = durable.sweep(conn, root=root)
    except (durable.DurableError, OSError) as exc:
        return _refused(exc)
    for line in swept:
        if line["reclaimed"]:
            print(f"crash reclaim: {line['unit']} (task #{line['task_id']})"
                  f" — {line['reason']}")
        elif line["error"]:
            print(f"회수 실패: {line['unit']} — {line['error']}")
        elif line["verdict"] == durable.UNKNOWN:
            print(f"판정 불가: {line['unit']} — {line['reason']}")

    task = _pick_task(conn, args.id)

    #: (2) 회수 뒤에도 살아 있는 자리가 있으면 **시도를 쓰기 전에** 멈춘다.
    live = durable.unit_for_task(task["id"], root=root)
    if live is not None:
        print(f"task #{task['id']} 에 이미 살아 있는 실행 단위가 있다 — {live['id']}")
        print("  같은 task 를 둘이 동시에 밀지 않는 것이 lease 의 목적이다.")
        return 1

    updated = tasks.start(conn, task["id"])
    if updated["status"] == states.BLOCKED:
        print(f"task #{task['id']} BLOCKED — {updated['blocked_reason']}")
        return 1

    #: (3) 예산 + lease 를 `governed_acquire` **하나로** 부른다.
    #:
    #:     `admit()` 의 `live_units` 부등호가 `>` 인 것은 **묻는 task 가 이미
    #:     한 자리를 차지하고 있다**는 전제 위에 서 있다 (그 함수의 docstring).
    #:     그래서 예산을 `tasks.start()` **앞으로** 당기면 한도가 한 칸
    #:     헐거워진다 — 실측으로 자리 한도 4에서 다섯째 실행이 들어왔다.
    #:     시도를 아끼려고 순서를 바꾸면 한도가 헐거워진다: 여기서는 한도가 이긴다.
    #:
    #:     넘었으면 `enforce()` 안에서 `tasks.block()` 이 사람 앞에 세운다.
    #:     `BLOCKED` 해제는 `tasks.unblock()` 이고 그 함수가 전이 actor 를
    #:     `"human"` 으로 못박는다 — 새 어휘를 만들지 않는다.
    #:     lease 길이는 `durable.DEFAULT_LEASE_SECONDS` 를 그대로 쓴다.
    #:     닻(ACP-0013)이 생기기 전에는 갱신이 불가능해서 TTL 을 길게 잡는
    #:     수밖에 없었지만, 이제 `_pick_task()` 가 명령마다 갱신하고
    #:     `judge()` 는 **닻이 살아 있으면 회수하지 않는다.** 길게 잡을 이유가
    #:     사라졌고, 짧을수록 크래시를 빨리 잡는다.
    try:
        unit = governor.governed_acquire(conn, task["id"], root=root)
    except governor.BudgetExhausted as exc:
        print(str(exc))
        return 1
    except (governor.GovernorError, durable.DurableError, OSError) as exc:
        tasks.block(conn, task["id"], f"실행 단위를 열지 못했다: {exc}",
                    actor="orchestrator")
        print(f"task #{task['id']} BLOCKED — 실행 단위를 열지 못했다: {exc}")
        return 1

    #: 폭주는 **판정만** 한다. 신호를 보내는 것은 `exec supervise` 의 일이다.
    for signal in governor.detect(conn, root=root):
        print(f"폭주 신호 [{signal.axis}] {signal.subject} — {signal.reason}")

    print(f"task #{task['id']} → RUNNING"
          f" (attempt {updated['attempts']}/{updated['max_attempts']},"
          f" unit {unit['id']})")
    print(f"objective: {updated['objective']}")

    #: (4) 열린 채 끊긴 효과는 **다시 하지 않는다**. 적용됐는지 모르는 것을
    #:     모르는 채로 재개하면 그 효과가 두 번 일어난다.
    try:
        state = durable.journal_state(
            durable.run_id_for_task(task["id"]), root=root)
    except (durable.DurableError, OSError) as exc:
        state = {}
        print(f"  journal 을 읽지 못했다 — {exc}")
    for key in sorted(k for k, v in state.items()
                      if v["phase"] == durable.OPEN):
        print(f"  열린 효과 {key} — 적용됐는지 알 수 없다. 다시 하지 마라.")
        print(f"    관찰한 사람이 답을 적는다: python -m harness exec resolve"
              f" --task {task['id']} --key {key} --decision APPLIED|NOT_APPLIED")

    for f in tasks.open_findings(conn, task["id"]):
        print(f"  이번에 고쳐야 할 것 [{f['severity']}/{f['category']}] {f['detail']}")
    return 0


def cmd_task_verify(args) -> int:
    conn = db.connect()
    task = _pick_task(conn, args.id)
    tasks.transition(conn, task["id"], states.VERIFYING, "implementer", "구현 완료")
    _release_unit(task["id"], "구현 완료 — RUNNING 을 떠난다")
    print(f"task #{task['id']} → VERIFYING. `python -m harness test run` 으로 검증하라.")
    return 0


def cmd_task_retry(args) -> int:
    conn = db.connect()
    task = _pick_task(conn, args.id)
    updated = tasks.retry(conn, task["id"])
    if updated["status"] == states.BLOCKED:
        print(f"task #{task['id']} BLOCKED — {updated['blocked_reason']}")
        print("자동 재시도 한도에 도달했다. 사람이 `harness task unblock` 해야 진행된다.")
        return 1
    print(f"task #{task['id']} → READY (재시도 {updated['attempts']}/{updated['max_attempts']} 사용)")
    return 0


def cmd_task_block(args) -> int:
    conn = db.connect()
    task = _pick_task(conn, args.id)
    tasks.block(conn, task["id"], args.reason)
    _release_unit(task["id"], f"BLOCKED: {args.reason}")
    print(f"task #{task['id']} → BLOCKED: {args.reason}")
    return 0


def cmd_task_unblock(args) -> int:
    conn = db.connect()
    updated = tasks.unblock(conn, args.id, args.note)
    print(f"task #{updated['id']} → READY"
          f" (max_attempts={updated['max_attempts']})")
    return 0


# ---------------------------------------------------------------- test/review

def cmd_test_run(args) -> int:
    """테스트를 실제로 실행하고 종료 코드로 pass/fail 을 기록한다."""
    conn = db.connect()
    task = _pick_task(conn, args.task)
    if tasks.validation(task).get("verification_required"):
        raise TaskError("customer verification requires the approved isolated Dispatcher profile; host shell execution denied")
    if task["status"] != states.VERIFYING:
        raise TaskError(
            f"task #{task['id']} 는 {task['status']} 다. 테스트는 VERIFYING 에서 돌린다.\n"
            f"  다음 할 일: {states.NEXT_ACTION[task['status']]}"
        )

    # gate-valid test 근거는 task 소유 canonical command 에서만 나온다.
    command = tasks.test_command(task)
    from .source_root import for_task
    source_path = for_task(conn, _root(), task["id"])
    print(f"$ {command}")
    proc = subprocess.run(command, shell=True, cwd=source_path)
    result = "pass" if proc.returncode == 0 else "fail"
    run_id = tasks.record_run(
        conn, task["id"], "test", result, source_path,
        command, f"exit={proc.returncode}"
    )
    print(f"\ntest {result} 기록 (run#{run_id})")

    if result == "pass":
        tasks.transition(conn, task["id"], states.REVIEWING, "implementer", "테스트 통과")
        print(f"task #{task['id']} → REVIEWING. reviewer 서브에이전트를 띄워라.")
        return 0

    tasks.transition(conn, task["id"], states.FAILED, "implementer", "테스트 실패")
    print(f"task #{task['id']} → FAILED. 원인을 고치고 `harness task retry` 하라.")
    return 1


def cmd_review(args) -> int:
    conn = db.connect()
    task = _pick_task(conn, args.task)
    if task["status"] != states.REVIEWING:
        raise TaskError(
            f"task #{task['id']} 는 {task['status']} 다. 리뷰는 REVIEWING 에서 한다.\n"
            f"  다음 할 일: {states.NEXT_ACTION[task['status']]}"
        )

    from .source_root import for_task
    source_path = for_task(conn, _root(), task["id"])
    run_id = tasks.record_run(
        conn, task["id"], "review", args.result, source_path, None, args.summary
    )

    for raw in args.finding or []:
        if not 3 <= len(raw) <= 4:
            raise TaskError(
                "--finding 은 `category severity detail [evidence]` 형식이다."
            )
        tasks.add_finding(
            conn, task["id"], raw[0], raw[1], raw[2],
            raw[3] if len(raw) == 4 else None, run_id,
        )

    print(f"review {args.result} 기록 (run#{run_id})")
    if args.result == "pass":
        #: **PASS 는 판정만 기록한다.** 지적을 닫지 않는다.
        #:
        #: 앞서는 여기서 `resolve_findings(task_id)` 를 불러 그 task 의 미해결
        #: 지적을 통째로 닫았다. 그래서 "고쳤다" 와 "리뷰어가 막지 않기로 했다"
        #: 가 구분되지 않았고, `validate.py` 의 미해결 blocker 검사가 닿을 수
        #: 없는 코드가 됐다. 닫는 것은 `findings resolve` 로 하나씩 한다.
        remaining = tasks.open_findings(conn, task["id"])
        if remaining:
            print(f"미해결 지적사항 {len(remaining)}건 — PASS 가 닫지 않는다:")
            for f in remaining:
                print(f"  #{f['id']} [{f['severity']}/{f['category']}] {f['detail']}")
            print("  닫으려면: `python -m harness findings resolve --task "
                  f"{task['id']} --id <번호> --reason ... --evidence-run <run>`")
        print("수동 리뷰 PASS는 감사 기록이다. 독립된 governed Reviewer 실행과 "
              "provenance 검증 없이는 완료 게이트의 리뷰 요건을 충족하지 않는다.")
        return 0

    if not args.finding:
        raise TaskError(
            "FAIL 인데 --finding 이 없다. implementer 가 무엇을 고쳐야 할지 알 수 없다."
        )
    tasks.transition(conn, task["id"], states.FAILED, "reviewer", args.summary)
    print(f"task #{task['id']} → FAILED. 지적사항 {len(args.finding)}건:")
    for f in tasks.open_findings(conn, task["id"]):
        print(f"  [{f['severity']}/{f['category']}] {f['detail']}")
    return 1


def cmd_findings_resolve(args) -> int:
    """지적사항 하나를 닫는다. **통째로 닫는 길은 두지 않는다.**"""
    conn = db.connect()
    task = _pick_task(conn, args.task)
    tasks.resolve_finding(
        conn, task["id"], args.id,
        reason=args.reason, evidence_run=args.evidence_run,
        fingerprint=fingerprint.worktree_fingerprint(_root()),
    )
    print(f"지적사항 #{args.id} 해소 (run#{args.evidence_run} 근거)")
    left = tasks.open_findings(conn, task["id"])
    print(f"남은 미해결: {len(left)}건")
    for f in left:
        print(f"  #{f['id']} [{f['severity']}/{f['category']}] {f['detail']}")
    return 0


def cmd_findings(args) -> int:
    conn = db.connect()
    task = _pick_task(conn, args.task)
    rows = conn.execute(
        "SELECT * FROM findings WHERE task_id = ? ORDER BY id", (task["id"],)
    ).fetchall()
    if not rows:
        print("지적사항 없음")
    for f in rows:
        mark = "해소" if f["resolved"] else "미해결"
        print(f"#{f['id']} a{f['attempt']} [{mark}] {f['severity']}/{f['category']}")
        print(f"    {f['detail']}")
        if f["evidence"]:
            print(f"    근거: {f['evidence']}")
    return 0


# --------------------------------------------------------------------- gate

def cmd_gate(args) -> int:
    conn = db.connect()
    task = _pick_task(conn, args.task)
    result = gate.evaluate(conn, task["id"], _root())
    print(result.report())
    return 0 if result.ok else 1


def cmd_validate(args) -> int:
    """build 와 regression 을 실행하고 완료 검증 4항목을 보고한다."""
    conn = db.connect()
    task = _pick_task(conn, args.task)
    validate.collect(conn, task["id"], _root())
    report = validate.evaluate(conn, task["id"], _root())
    print(report.render())
    return 0 if report.ok else 1


def cmd_complete(args) -> int:
    # In-process Dispatcher calls can target a disposable Project root that
    # differs from the CLI process cwd. Keep the same completion Gate, but
    # evaluate and mutate the Task in that exact canonical root.
    root = Path(getattr(args, "root", None) or _root()).resolve()
    conn = db.connect(root)
    task = _pick_task(conn, args.task)
    if task["status"] != states.REVIEWING:
        raise TaskError(
            f"task #{task['id']} 는 {task['status']} 다. 완료는 REVIEWING 에서만 가능하다.\n"
            f"  다음 할 일: {states.NEXT_ACTION[task['status']]}"
        )

    report = validate.evaluate(conn, task["id"], root)
    if {c.name for c in report.failures} & {"build", "tests", "regression"}:
        # 근거가 없을 뿐인지 실제로 실패하는지는 실행해 봐야 안다.
        print("build/test/regression 근거가 없다. 지금 실행한다.\n")
        validate.collect(conn, task["id"], root)
        report = validate.evaluate(conn, task["id"], root)

    print(report.render())
    if not report.ok:
        db.log_event(
            conn, "cli", "complete:denied",
            "; ".join(f"{c.name}={c.detail}" for c in report.failures),
            task_id=task["id"],
        )
        print("\n완료 거부. 네 항목이 모두 통과할 때까지 이 작업은 미완료다.")
        return 1

    tasks.transition(conn, task["id"], states.COMPLETED, "gate", "게이트 통과")
    #: 완료도 지적을 닫지 않는다. 완료 게이트는 **미해결 blocker/major 가 없을
    #: 때만** 통과하므로(`validate.py`), 여기 남아 있는 것은 minor 뿐이고
    #: 그것은 닫힌 것이 아니라 **남기기로 한 것**이다. 지우면 그 사실이 사라진다.
    promoted = tasks.refresh_ready(conn, task["goal_id"])
    print(f"\ntask #{task['id']} COMPLETED.")
    if promoted:
        print(f"의존성이 풀려 READY 가 된 task: {promoted}")

    counts = tasks.goal_progress(conn, task["goal_id"])
    remaining = sum(n for s, n in counts.items() if s != states.COMPLETED)
    if remaining == 0:
        conn.execute(
            "UPDATE goals SET status = 'complete', updated_at = ? WHERE id = ?",
            (db.now(), task["goal_id"]),
        )
        conn.commit()
        print(f"goal #{task['goal_id']} 의 모든 task 가 완료됐다.")
    else:
        nxt = tasks.next_task(conn, task["goal_id"])
        if nxt:
            print(f"다음 task: #{nxt['id']} {nxt['objective']}")
    return 0


# --------------------------------------------------------------------- views

def cmd_board(args) -> int:
    conn = db.connect()
    goal = tasks.resolve_goal(conn, args.goal, allow_inactive=True)
    counts = tasks.goal_progress(conn, goal["id"])
    total = sum(counts.values())
    print(f"goal #{goal['id']}  [{goal['status']}]  {goal['title']}")
    print(f"  {counts[states.COMPLETED]}/{total} 완료  "
          + "  ".join(f"{s}={n}" for s, n in counts.items() if n))
    for task in tasks.goal_tasks(conn, goal["id"]):
        print("  " + _fmt_task_line(conn, task))
    nxt = tasks.next_task(conn, goal["id"])
    if nxt:
        print(f"\n다음: task #{nxt['id']} — {states.NEXT_ACTION[nxt['status']]}")
    return 0


def cmd_status(args) -> int:
    # Status is an observation, including inside a governed read-only Review.
    # db.connect() performs schema/bootstrap writes even for a SELECT-only
    # caller, so it is not an admissible read-only entrypoint.
    conn = db.connect_readonly() if db.db_path().is_file() else None
    root = _root()
    payload: dict = {
        "root": str(root),
        "fingerprint": fingerprint.worktree_fingerprint(root)[:12],
        "goal": None,
        "next_task": None,
    }
    try:
        if conn is None:
            payload.update(state="UNINITIALIZED", ready=False,
                           reason="HARNESS_STORE_ABSENT",
                           message="No Harness database exists. No state was created.",
                           next_step="Review docs/HARNESS.md before explicit operational initialization.")
            print(json.dumps(payload, ensure_ascii=True, indent=2))
            return EXIT_HUMAN
        if conn is not None and not conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='goals'").fetchone():
            payload.update(state="UNINITIALIZED", ready=False,
                           reason="HARNESS_SCHEMA_ABSENT",
                           message="Existing database has no Harness goals. No schema or goal was created.",
                           next_step="Review docs/HARNESS.md before explicit operational initialization.")
            print(json.dumps(payload, ensure_ascii=True, indent=2))
            return EXIT_HUMAN
        goal = (db.active_goal(conn) or db.latest_goal(conn)) if conn else None
        if goal:
            payload["goal"] = {
                "id": goal["id"],
                "title": goal["title"],
                "status": goal["status"],
                "progress": {s: n for s, n in tasks.goal_progress(conn, goal["id"]).items() if n},
            }
            task = tasks.next_task(conn, goal["id"])
            if task:
                g = gate.evaluate(conn, task["id"], root)
                payload["next_task"] = {
                    "id": task["id"],
                    "objective": task["objective"],
                    "status": task["status"],
                    "attempts": f"{task['attempts']}/{task['max_attempts']}",
                    "next_action": states.NEXT_ACTION[task["status"]],
                    "gate_ok": g.ok,
                    "blocked_by": g.reasons,
                    "open_findings": len(tasks.open_findings(conn, task["id"])),
                }
    except sqlite3.OperationalError as error:
        if not str(error).startswith(("no such table:", "no such column:")):
            raise
        payload.update(state="INCOMPATIBLE_SCHEMA", ready=False,
                       reason="HARNESS_SCHEMA_INCOMPLETE", goal=None, next_task=None,
                       message="Existing Harness tables cannot provide current status. No schema was changed.",
                       next_step="Inspect the schema through the documented migration/authority path.")
        print(json.dumps(payload, ensure_ascii=True, indent=2))
        return EXIT_FAIL
    finally:
        if conn is not None:
            conn.close()
    print(json.dumps(payload, ensure_ascii=True, indent=2))
    return 0


def cmd_transitions(args) -> int:
    conn = db.connect()
    task = _pick_task(conn, args.task)
    for t in conn.execute(
        "SELECT * FROM transitions WHERE task_id = ? ORDER BY id", (task["id"],)
    ):
        arrow = f"{t['from_status'] or '-'} → {t['to_status']}"
        print(f"{t['created_at']}  {arrow:<26} {t['actor']:<13} {t['note'] or ''}")
    return 0


# ------------------------------------------------------------------- memory

def cmd_memory_add(args) -> int:
    conn = db.connect()
    record = memory.remember(
        conn, _root(),
        kind=args.kind, slug=args.slug, claim=args.claim,
        evidence_type=args.evidence_type, evidence_ref=args.ref,
        evidence=args.evidence or "", scope=args.scope,
        source_task=args.task, source_goal=args.goal,
    )
    print(f"{record.kind} memory 저장: {record.slug}")
    print(f"  claim: {record.claim}")
    print(f"  confidence: {record.confidence} (근거에서 계산됨, 주장한 값이 아님)")
    print(f"  확인된 근거 {len(record.verified_refs)}건:")
    for ref in record.verified_refs:
        print(f"    - {ref}")
    print(f"  파일: {record.path(_root()).relative_to(_root())}")
    return 0


def cmd_memory_list(args) -> int:
    conn = db.connect()
    rows = memory.active(conn, args.kind) if not args.all else conn.execute(
        "SELECT * FROM memories ORDER BY kind, id"
    ).fetchall()
    if not rows:
        print("저장된 memory 없음")
    for r in rows:
        mark = "" if r["status"] == "active" else f" ({r['status']})"
        print(f"[{r['kind']:<10}] {r['slug']:<34} conf={r['confidence']:.2f}"
              f" {r['evidence_type']:<17} scope={r['scope']}{mark}")
        print(f"    {r['claim']}")
    return 0


def cmd_memory_show(args) -> int:
    conn = db.connect()
    row = conn.execute("SELECT * FROM memories WHERE slug = ?", (args.slug,)).fetchone()
    if row is None:
        raise TaskError(f"그런 memory 가 없다: {args.slug}")
    print(memory.render(memory.parse(
        (memory.memory_dir(_root()) / row["kind"] / f"{args.slug}.md")
        .read_text(encoding="utf-8")
    )))
    return 0


def cmd_memory_search(args) -> int:
    conn = db.connect()
    query = context.tokenize(args.query)
    candidates = []
    for kind in memory.KINDS:
        candidates.extend(context._memory_candidates(conn, kind))
    scorer = context.Scorer([tokens for tokens, _ in candidates])
    ranked = sorted(
        ((scorer.score(query, tokens), item) for tokens, item in candidates),
        key=lambda pair: -pair[0],
    )
    shown = 0
    for score, item in ranked:
        if score < context.MIN_SCORE or shown >= args.limit:
            break
        print(f"{score:.3f}  {item.body}")
        print(f"        {item.label}")
        shown += 1
    if not shown:
        print(f"관련 memory 없음 (임계값 {context.MIN_SCORE})")
    return 0


def cmd_memory_retire(args) -> int:
    conn = db.connect()
    record = memory.retire(conn, _root(), args.slug, args.superseded_by)
    print(f"{record.slug} 폐기 처리")
    return 0


def cmd_memory_reindex(args) -> int:
    conn = db.connect()
    count = memory.reindex(conn, _root())
    print(f"파일에서 memory {count}건 재색인 (파일이 원본, DB 는 파생물)")
    return 0


def cmd_memory_consolidate(args) -> int:
    conn = db.connect()
    result = memory.consolidate(conn, _root())
    print(f"유지 {len(result['kept'])}건, 폐기 {len(result['retired'])}건")
    for line in result["retired"]:
        print(f"  - {line}")
    return 0


# ----------------------------------------------------------------- evolution

def cmd_evolve_analyze(args) -> int:
    """Experience → Evidence → Pattern → Hypothesis. 여기까지는 제안일 뿐이다."""
    conn = db.connect()
    observations = evolve.collect_experience(conn)
    print(f"관찰 {len(observations)}건 (서로 다른 task 에서 {evolve.MIN_OCCURRENCES}회 이상):")
    for o in observations:
        print(f"  [{o.kind}] {o.key}  {o.occurrences}회  tasks={o.task_ids}")
    if not observations:
        print("  반복 패턴 없음 — 개선할 근거가 없다. 제안하지 않는다.")
        return 1

    proposals, skipped = evolve.analyze(conn, _root(), args.target)
    if skipped:
        print(f"\n후보 한도 (per-run {evolve.MAX_CANDIDATES_PER_RUN},"
              f" 미처리 {evolve.MAX_OPEN_PROPOSALS}):")
        for line in skipped:
            print(f"  {line}")
        print("  기록: evolution/archive/limit-*.json")

    print(f"\n제안 {len(proposals)}건:")
    for p in proposals:
        print(f"  {p.ref}  [{p.category}] {p.target}")
        print(f"    가설: {p.hypothesis}")
        print(f"    픽스처 {len(p.fixtures)}개, 확인된 근거 {len(p.evidence_verified)}건")
    if not proposals:
        print("  근거가 확인되지 않았거나 한도에 걸려 제안으로 올리지 않았다.")
        return 1
    return 0


def cmd_evolve_candidate(args) -> int:
    conn = db.connect()
    payload = json.loads(
        (evolve.evolution_dir(_root()) / "proposals" / f"{args.ref}.json")
        .read_text(encoding="utf-8")
    )
    proposal = evolve.Proposal(**payload)
    path = evolve.scaffold(_root(), proposal)
    evolve._index(conn, args.ref, "candidate", proposal.category, proposal.target,
                  None, None, str(path.relative_to(_root())))
    print(f"후보 생성: {path.relative_to(_root())}")
    print("이 뼈대를 다듬어도 되지만, 다듬은 결과도 그대로 실험을 거친다.")
    return 0


def cmd_evolve_experiment(args) -> int:
    conn = db.connect()
    record = evolve.experiment(
        conn, _root(), args.ref, run_tests=not args.skip_tests,
        candidate_file=Path(args.candidate) if args.candidate else None,
    )
    print(f"[{record.ref}] {record.metric}: baseline {record.baseline_score}"
          f" → candidate {record.candidate_score}")
    for fid, before in record.baseline_coverage.items():
        after = record.candidate_coverage[fid]
        mark = {(False, True): "개선", (True, False): "손실",
                (True, True): "유지", (False, False): "미해결"}[(before, after)]
        print(f"  {fid}  {before} → {after}  ({mark})")
    print()
    for g in record.gates:
        print(f"  {'PASS' if g['ok'] else 'FAIL'}  {g['name']:<12} {g['detail']}")
    print(f"\n판정: {record.verdict.upper()}")
    decision = evolve.decide(conn, _root(), record)
    print(f"기록: {decision.relative_to(_root())}")
    return 0 if record.verdict == "promote" else 1


def cmd_evolve_promote(args) -> int:
    conn = db.connect()
    try:
        result = evolve.apply_promotion(conn, _root(), args.ref)
    except PermissionError as exc:
        print(str(exc))
        return 1
    print(f"[{args.ref}] 승격 완료 — {result['target']} 교체")
    print(f"  이전 버전 보관: {result['archived_baseline']}")
    print(f"  근거: {result['baseline_score']} → {result['candidate_score']}")
    return 0


def cmd_evolve_rollback(args) -> int:
    conn = db.connect()
    record = evolve.rollback(conn, _root(), args.ref, args.reason)
    print(f"[{args.ref}] 되돌림 — {record['target']}")
    print(f"  복원 원본: {record['restored_from']}")
    print(f"  되돌린 이유: {record['reason']}")
    print(f"  되돌린 승격의 commit: {record['reverted_promotion']['commit_hash']}")
    return 0


def cmd_evolve_isolate(args) -> int:
    """하네스 코드 후보를 별도 worktree 에서 baseline 과 비교한다."""
    root = _root()
    try:
        iso = isolate.create(root, args.ref)
    except isolate.IsolationError as exc:
        print(f"[harness] {exc}")
        return 2

    patch = Path(args.patch).resolve() if args.patch else None

    def apply_candidate(worktree: Path) -> None:
        if patch is None:
            return
        proc = subprocess.run(
            ["git", "apply", str(patch)], cwd=str(worktree),
            capture_output=True, text=True,
        )
        if proc.returncode != 0:
            raise isolate.IsolationError(f"패치를 적용할 수 없다: {proc.stderr[:200]}")

    try:
        result = isolate.compare(
            root, iso, args.command or db.DEFAULT_REGRESSION_COMMAND, apply_candidate
        )
    finally:
        if not args.keep:
            isolate.remove(root, args.ref)

    print(f"격리 실험 [{args.ref}]  branch={result['branch']}")
    print(f"  base commit: {result['base_commit'][:12]}")
    for side in ("baseline", "candidate"):
        d = result[side]
        print(f"  {side:<9} ran={d['ran']} passed={d['passed']}"
              f" failures={d['failures']} errors={d['errors']}")
    if result["regressions"]:
        print("  회귀:")
        for line in result["regressions"]:
            print(f"    - {line}")
    print(f"  판정: {'개선' if result['improved'] else '회귀 있음' if result['regressions'] else '변화 없음'}")
    evolve._write_json(
        evolve.evolution_dir(root) / "experiments" / f"{args.ref}-isolated.json",
        {"ref": args.ref, "kind": "harness", "metric": "test_suite_outcome",
         "metric_definition": "격리된 worktree 에서 baseline 과 candidate 를 같은 명령으로"
                              " 돌린 결과. 통과 수가 줄거나 실패가 늘면 회귀다.",
         **result, "created_at": evolve.now()},
    )
    return 0 if not result["regressions"] else 1


# ------------------------------------------------------------------- tools

def cmd_tool_stage(args) -> int:
    conn = db.connect()
    directory = Path(args.dir)
    candidate = tools.stage(
        conn, _root(), args.ref, args.name, args.need,
        source=(directory / tools.ENTRY_NAME).read_text(encoding="utf-8"),
        capability_yaml=(directory / tools.MANIFEST_NAME).read_text(encoding="utf-8"),
        tests=(directory / tools.TEST_NAME).read_text(encoding="utf-8"),
    )
    capability = manifest.load(
        (directory / tools.MANIFEST_NAME).read_text(encoding="utf-8")
    )
    review = manifest.review(capability)
    print(f"[{args.ref}] 후보 도구 staging: {candidate.staging}")
    print(f"  선언: {capability.summary()}")
    print(f"  선언 검토: {review.render()}")
    return 0


def cmd_tool_experiment(args) -> int:
    conn = db.connect()
    record = tools.experiment(conn, _root(), args.ref, args.approve)
    for g in record.gates:
        print(f"  {'PASS' if g['ok'] else 'FAIL'}  {g['name']:<12} {g['detail'][:150]}")
    print(f"\n판정: {record.verdict.upper()}")
    evolve.decide(conn, _root(), record)
    return 0 if record.verdict == "promote" else 1


def cmd_tool_promote(args) -> int:
    conn = db.connect()
    result = tools.promote(conn, _root(), args.ref, args.approve)
    print(f"[{args.ref}] 도구 승격 — {result['target']}")
    print(f"  capability: {result['capability']}")
    print(f"  commit: {result['commit_hash']}")
    return 0


def cmd_tool_list(args) -> int:
    for name, capability in tools.installed(_root()):
        print(f"{name:<20} {capability.summary()}")
        print(f"    자동 승인 정책: {manifest.review(capability).render()}")
    if not tools.installed(_root()):
        print("설치된 도구 없음")
    return 0


def cmd_evolve_list(args) -> int:
    conn = db.connect()
    rows = conn.execute(
        "SELECT * FROM evolution ORDER BY ref, id"
    ).fetchall()
    if not rows:
        print("evolution 기록 없음")
    for r in rows:
        verdict = f" {r['verdict']}" if r["verdict"] else ""
        print(f"{r['ref']}  {r['stage']:<11}{verdict:<9} {r['category']:<9} {r['path']}")
        if r["reason"]:
            print(f"    {r['reason'][:150]}")
    return 0


# ------------------------------------------------------------------ context

def cmd_context(args) -> int:
    conn = db.connect()
    task = _pick_task(conn, args.task)
    brief = context.build(conn, task["id"], _root())
    text = brief.render()
    print(text)
    if args.out:
        path = Path(args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        print(f"\n(저장: {args.out}, {len(text)}자 / 상한 {context.MAX_CHARS})")
    return 0


def cmd_trace(args) -> int:
    """도구 실행 감사 로그. 원본 JSONL 은 _workspace/trace/<날짜>.jsonl."""
    conn = db.connect()
    sql, params, where = "SELECT * FROM tool_trace", [], []
    if args.task:
        where.append("task_id = ?"); params.append(args.task)
    if args.agent:
        where.append("agent = ?"); params.append(args.agent)
    if args.failed:
        where.append("success = 0")
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(args.limit)

    rows = conn.execute(sql, params).fetchall()
    if args.json:
        print(json.dumps([dict(r) for r in reversed(rows)],
                         ensure_ascii=True, indent=2))
        return 0
    if not rows:
        print("기록된 도구 실행 없음")
    for r in reversed(rows):
        mark = "ok " if r["success"] else "ERR"
        task = f"t{r['task_id']}" if r["task_id"] else "-"
        detail = json.loads(r["params"] or "{}")
        shown = detail.get("command") or detail.get("file_path") or ""
        print(f"{r['ts'][:19]}  {mark}  {r['agent']:<12} {r['tool']:<9} "
              f"{task:<4} {str(shown)[:70]}")
    return 0


def cmd_events(args) -> int:
    conn = db.connect()
    rows = conn.execute(
        "SELECT * FROM events ORDER BY id DESC LIMIT ?", (args.limit,)
    ).fetchall()
    for r in reversed(rows):
        print(f"{r['created_at']}  {r['source']:<10} {r['tool'] or '':<22} "
              f"{(r['detail'] or '')[:80]}")
    return 0


# ------------------------------------------ 승격 · 복구 (#96 · #97 배선, #98)

#: 새 명령의 종료 코드. **거부와 사람 판단을 같은 코드로 내지 않는다.**
#:
#:     0  성공        (승격됨 · 검증 통과 · 행동이 의도대로 끝났다)
#:     1  실패        (거부 · 오류 · 손상 — 자동화가 다시 시도할 자리)
#:     2  HUMAN_REQUIRED (사람 판단이 필요하다)
#:
#: 둘을 같은 코드로 내면 자동화가 "사람이 몇 번 불려 나왔는가" 를 셀 수 없다
#: (#99 시나리오 F). 그래서 아래 명령들은 예상 가능한 실패를 **자기 안에서**
#: 잡아 1 로 돌린다 — `main()` 의 공용 예외 처리(2)로 새지 않게 한다.
EXIT_OK = 0
EXIT_FAIL = 1
EXIT_HUMAN = 2

#: CLI 서브커맨드 -> Supervisor(#97) capability 이름과 넘길 인자. **고정 표다.**
#:
#: 사용자 입력이 곧 capability 이름이 되면(`invoke(args.action)`) 명령줄에서
#: Supervisor 의 능력을 이름으로 고르는 길이 열린다 — 관문은 있는데 그 앞이
#: 열려 있는 형태다. 고를 수 있는 것은 argparse 가 아는 다섯 이름뿐이고, 그
#: 이름이 어느 능력이 되는지는 여기서만 정해진다.
#:
#: `rollback_candidate` `create_disposable_replica` 는 여기 없다. 앞의 것은
#: 호출자가 고른 promotion id 로 `promotion.rollback()`(`UNGATED_FUNCTIONS`)
#: 에 닿고, 뒤의 것은 사본을 만들 뿐 복구 결정이 아니다. 끝나지 않은 반영을
#: 되돌리는 길은 `recover restore` 하나로 충분하다.
RECOVER_CAPABILITIES = {
    "verify": ("verify_control_plane", ()),
    "restore": ("restore_last_known_good", ()),
    "quarantine": ("quarantine_worker", ("worker", "reason")),
    "kill": ("kill_worker", ("worker", "sig")),
    "restart": ("restart_worker", ("worker",)),
}

#: `promotion.CLI_SURFACE` 밖인데 이 파일이 부르는 것. **읽기 전용만 적는다.**
#:
#: `candidate list/show` 가 딛는 자리다. `load_candidate()` 는 manifest 의
#: 해시를 다시 대조할 뿐 canonical 에 손대지 않는다. 직접 manifest 를 읽으면
#: 그 대조를 건너뛰게 되므로 지름길을 만들지 않고 이 함수를 쓴다.
#:
#: 조용한 누락과 선언된 예외는 다르다 — `tests/test_cli_plane.py` 가 이 파일이
#: 실제로 부르는 `promotion.*` 를 `CLI_SURFACE ∪ 이 목록` 과 대조하고,
#: `promotion.UNGATED_FUNCTIONS` 가 여기 들어오면 실패한다.
PROMOTION_READ_ONLY = ("load_candidate",)

#: `promotion.UNGATED_FUNCTIONS` · `recovery.CAPABILITIES` 와 **이름만 같은**
#: 이 파일의 호출. 선언된 것만 허용된다.
#:
#: 그 이름들을 지키는 그물(`tests/test_cli_plane.py`)은 수신자를 해석하지
#: 않는다 — **불리는 속성 이름 자체**를 본다. `pm = _promotion()` 처럼 한 번
#: 담아 부르든, 별칭으로 import 하든, `getattr(x, "rollback")` 로 계산하든
#: 같은 규칙 하나에 걸린다. 그 대가로 **무관한 객체의 같은 이름 메서드가
#: 오탐**이 된다. 오탐은 그물을 느슨하게 해서 없애는 것이 아니라 여기 적어서
#: 없앤다 — 목록이 이 파일 안에 있으므로 늘리는 candidate 는
#: `promotion.JUDGEMENT_MODULES` 에 걸려 HUMAN_REQUIRED 가 된다.
#:
#: `evolve.rollback()` 은 스킬·도구 실험본을 되돌리는 #4 의 함수이고
#: `promotion.rollback()` 과 아무 관계가 없다. 테스트가 매번 대조한다:
#: 수신자가 최상단 harness import 인가, 그것이 promotion·recovery 가 아닌가,
#: 실제 객체가 같은 이름의 승격·복구 함수와 다른가, 그리고 이 항목이 정말
#: 쓰이고 있는가.
NAME_COLLISIONS = ("evolve.rollback",)


def _promotion():
    """#96 승격 파이프라인. **명령이 불릴 때 부른다.**

    최상단 import 로 두지 않는 이유는 둘이다.

    1. `harness/recovery.py` 는 `promotion.JUDGEMENT_MODULES` 에 없다
       (hardening A1e). 이 파일은 그 목록 안이므로, 최상단에서 부르면 판정
       장치의 import 폐포가 목록 밖 모듈로 넓어진다 — `ImportClosureTest` 가
       막는 바로 그 형태다. 목록을 넓히는 것은 #100 과 사람의 일이다.
    2. 나머지 모든 명령의 시동 비용과 실패 지점이 늘지 않는다 (AC5).

    `promotion` 만 최상단에 두고 `recovery` 를 미루면 두 명령이 서로 다른
    규칙을 따르게 되므로, 배선 전체를 같은 자리에서 부른다.
    """
    from . import promotion
    return promotion


def _recovery():
    """#97 Recovery Supervisor. 부를 때 import 한다 (`_promotion` 참고)."""
    from . import recovery
    return recovery


def _durable():
    """#19 실행 단위·저널. 부를 때 import 한다 (`_recovery` 참고)."""
    from . import durable
    return durable


def _governor():
    """#19 예산·폭주·정지. 부를 때 import 한다 (`_recovery` 참고)."""
    from . import governor
    return governor


def _touch_unit(task_id: int) -> None:
    """열린 실행 단위가 있으면 lease 를 **지금부터 다시 센다.**

    닻(ACP-0013)이 살아 있는 동안에만 갱신된다. 갱신하지 못하는 것은 오류가
    아니라 판정이다 — 이미 죽었다고 본 단위이고, 마무리는 `sweep()` 의
    회수가 한다. 그래서 여기서 명령을 세우지 않는다.
    """
    durable = _durable()
    try:
        entry = durable.unit_for_task(task_id, root=_root())
        if entry is not None:
            durable.heartbeat(entry["id"], root=_root())
    except (durable.DurableError, OSError) as exc:
        print(f"[harness] lease 를 갱신하지 못했다 — {exc}", file=sys.stderr)


def _release_unit(task_id: int, note: str) -> None:
    """`RUNNING` 을 떠나는 자리에서 실행 단위를 놓는다.

    없으면 아무것도 하지 않는다 — 놓을 것이 없는 것은 오류가 아니다.
    """
    durable = _durable()
    entry = durable.unit_for_task(task_id, root=_root())
    if entry is None:
        return
    durable.release(entry["id"], root=_root(), note=note)
    print(f"  실행 단위 {entry['id']} 를 놓았다.")


def _refused(exc: Exception) -> int:
    """예상된 거부·오류 하나. **사람 판단(2)이 아니라 실패(1)다.**"""
    print(f"[harness] {exc}", file=sys.stderr)
    return EXIT_FAIL


def _promotion_exit(decision: str) -> int:
    """승격 결정 -> 종료 코드. 모르는 결정은 성공이 아니다 (fail-closed)."""
    promotion = _promotion()
    return {
        promotion.PROMOTED: EXIT_OK,
        promotion.REJECTED: EXIT_FAIL,
        promotion.ROLLED_BACK: EXIT_FAIL,
        promotion.RECOVERY_REQUIRED: EXIT_FAIL,
        promotion.HUMAN_REQUIRED: EXIT_HUMAN,
    }.get(decision, EXIT_FAIL)


def _print_human_required(what: str) -> None:
    print(f"{what}: 사람 판단이 필요하다 — 자동으로 진행하지 않는다.")


def cmd_candidate_new(args) -> int:
    """candidate 를 등록한다. **검사는 전부 `promotion.register()` 안에 있다.**

    `_workspace`·`.git` 금지, 경로 표기 접기, `review_task_id` 결속이 그
    함수의 일이다. 여기서 미리 걸러 주지 않는다 — 두 자리에서 검사하면 둘이
    어긋나는 날 CLI 쪽이 더 느슨한 쪽이 된다.
    """
    promotion = _promotion()
    items: dict = {}
    try:
        for target, source in args.add or []:
            if target in items:
                raise ValueError(f"거부: 같은 경로를 두 번 지정했다 — {target}")
            items[target] = Path(source).read_bytes()
        for target in args.delete or []:
            if target in items:
                raise ValueError(f"거부: 같은 경로를 두 번 지정했다 — {target}")
            items[target] = promotion.DELETED
        candidate = promotion.register(
            items, review_task_id=args.review_task, root=_root(),
            candidate_id=args.id, producer_outcome_id=args.producer_outcome,
            project_id=args.project_id)
        governed = promotion.bind_governed_review(candidate.candidate_id,
                                                   root=_root())
    except (promotion.PromotionError, promotion.semantics.CandidateKeyError,
            OSError, ValueError) as exc:
        return _refused(exc)
    print(f"candidate {candidate.candidate_id} 등록"
          f"  (producer task #{candidate.review_task_id},"
          f" 기록 경계 {candidate.run_floor})")
    print(f"독립 검토 task #{governed['task_id']} · content {governed['content_sha256']}")
    for key in candidate.paths():
        action = "delete" if candidate.items[key] is promotion.DELETED else "write"
        print(f"  {action:<6} {key}")
    print("다음: python -m harness promote --candidate"
          f" {candidate.candidate_id} --test-module tests.test_<모듈>")
    return EXIT_OK


def cmd_candidate_list(args) -> int:
    """등록된 candidate 를 훑는다. **읽히지 않는 것은 실패로 센다.**

    manifest 와 파일이 어긋난 candidate 는 그 자체가 사건이다. 조용히 건너뛰면
    누가 등록 뒤에 손댄 것이 목록에서 사라진다.
    """
    promotion = _promotion()
    root = _root()
    home = root / promotion.CANDIDATES_DIR
    names = sorted(p.name for p in home.iterdir() if p.is_dir()) \
        if home.is_dir() else []
    if not names:
        print("등록된 candidate 없음")
        return EXIT_OK
    broken = 0
    for name in names:
        try:
            candidate = promotion.load_candidate(name, root=root)
        except (promotion.PromotionError,
                promotion.semantics.CandidateKeyError, OSError) as exc:
            broken += 1
            print(f"{name}  읽을 수 없다 — {exc}")
            continue
        print(f"{name}  task #{candidate.review_task_id}"
              f"  항목 {len(candidate.items)}개  {candidate.registered_at}")
    return EXIT_FAIL if broken else EXIT_OK


def cmd_candidate_show(args) -> int:
    promotion = _promotion()
    try:
        candidate = promotion.load_candidate(args.id, root=_root())
    except (promotion.PromotionError, promotion.semantics.CandidateKeyError,
            OSError) as exc:
        return _refused(exc)
    print(f"candidate {candidate.candidate_id}")
    print(f"  리뷰 task   #{candidate.review_task_id}")
    print(f"  등록 시각   {candidate.registered_at}")
    print(f"  기록 경계   {candidate.run_floor}")
    print(f"  경로        {candidate.path}")
    for key in candidate.paths():
        value = candidate.items[key]
        if value is promotion.DELETED:
            print(f"  delete  {key}")
        else:
            print(f"  write   {key}  ({len(value)} bytes)")
    return EXIT_OK


def cmd_promote(args) -> int:
    """승격 파이프라인 전체를 돌리고 결정 하나를 낸다 (사람 개입 없이).

    판정은 하나도 여기서 하지 않는다. 이 함수가 하는 일은 결정을 종료 코드로
    옮기는 것뿐이다.
    """
    promotion = _promotion()
    try:
        record = promotion.promote(
            args.candidate, root=_root(), review_task_id=args.review_task,
            test_module=args.test_module)
    except (promotion.PromotionError, promotion.semantics.CandidateKeyError,
            OSError, ValueError) as exc:
        return _refused(exc)
    print(f"promotion {record.promotion_id}  candidate {record.candidate_id}")
    print(f"결정: {record.decision}")
    for reason in record.reasons:
        print(f"  - {reason}")
    if record.human_only:
        print(f"  Trust Boundary: {record.human_only}")
    if record.judgement:
        print(f"  판정 장치: {record.judgement}")
    code = _promotion_exit(record.decision)
    if code == EXIT_HUMAN:
        _print_human_required(record.decision)
    return code


def cmd_promotions_audit(args) -> int:
    promotion = _promotion()
    try:
        trail = promotion.audit_trail(_root())
    except (promotion.PromotionError, OSError) as exc:
        return _refused(exc)
    if not trail:
        print("승격 기록 없음")
        return EXIT_OK
    for entry in trail[-args.limit:]:
        print(f"{entry.get('started_at', ''):<20}"
              f"  {entry.get('decision', ''):<16}"
              f"  {entry.get('promotion_id', '')}"
              f"  candidate={entry.get('candidate_id', '')}")
        for reason in entry.get("reasons", [])[:4]:
            print(f"      - {reason}")
    return EXIT_OK


def cmd_promotions_unfinished(args) -> int:
    """끝나지 않은 반영. 남아 있으면 다음 승격이 거부된다 — 실패로 알린다."""
    promotion = _promotion()
    try:
        pending = promotion.unfinished_promotions(_root())
    except (promotion.PromotionError, OSError) as exc:
        return _refused(exc)
    if not pending:
        print("끝나지 않은 반영 없음")
        return EXIT_OK
    for name in pending:
        print(f"미완료 반영: {name}")
    print("새 승격은 거부된다. `python -m harness recover restore` 자리다.")
    return EXIT_FAIL


def cmd_recover(args) -> int:
    """Supervisor 의 능력 하나를 부른다. **이름은 고정 표에서만 나온다.**"""
    recovery = _recovery()
    capability, names = RECOVER_CAPABILITIES[args.recover_cmd]
    kwargs = {name: getattr(args, name) for name in names}
    try:
        report = recovery.invoke(capability, root=_root(), **kwargs)
    except (recovery.RecoveryError, OSError, ValueError) as exc:
        return _refused(exc)
    if hasattr(report, "checks"):                       # ControlPlaneReport
        print(report.report())
        return EXIT_OK if report.ok else EXIT_FAIL
    print(f"{report.action}: {report.decision}")
    for reason in report.reasons:
        print(f"  - {reason}")
    if report.worker:
        print(f"  worker: {report.worker.get('id')}"
              f"  state={report.worker.get('state')}")
    if report.decision == recovery.HUMAN_REQUIRED:
        _print_human_required(report.action)
        return EXIT_HUMAN
    return EXIT_OK if report.ok else EXIT_FAIL


# ------------------------------------------------------------ 실행 단위 (#19)

def cmd_exec_sweep(args) -> int:
    """죽은 실행 단위를 판정하고 회수한다. `task start` 와 **같은 통로**다."""
    conn = db.connect()
    durable = _durable()
    try:
        report = durable.sweep(conn, root=_root())
    except (durable.DurableError, OSError) as exc:
        return _refused(exc)
    if not report:
        print("실행 단위가 없다.")
        return EXIT_OK
    unjudged = 0
    for line in report:
        mark = "회수" if line["reclaimed"] else line["verdict"]
        print(f"  [{mark}] {line['unit']}  task #{line['task_id']}"
              f"  {line['reason']}")
        if line["error"]:
            print(f"      회수 실패: {line['error']}")
        if line["verdict"] == durable.UNKNOWN or line["error"]:
            unjudged += 1
    #: 판정하지 못한 자리가 남았으면 성공이라고 답하지 않는다.
    return EXIT_FAIL if unjudged else EXIT_OK


def cmd_exec_supervise(args) -> int:
    """한도·폭주선을 넘은 실행을 멈춘다 (`governor.supervise`).

    죽이는 것은 등록된 자손 pid 뿐이다 — 그 관문은 `recovery` 쪽에 있고
    여기서 더 약한 답을 새로 만들지 않는다.
    """
    conn = db.connect()
    governor = _governor()
    try:
        report = governor.supervise(conn, root=_root(), stop=not args.no_stop)
    except governor.GovernorError as exc:
        return _refused(exc)
    if not report:
        print("살아 있는 실행 단위가 없다.")
        return EXIT_OK
    acted = 0
    for line in report:
        bits = []
        if line["budget"]:
            bits.append(f"예산 {line['budget']}")
        if line["runaway"]:
            bits.append("폭주 " + ",".join(line["runaway"]))
        if line["stopped"]:
            bits.append("정지됨")
        print(f"  {line['unit']}  task #{line['task_id']}  "
              + (" / ".join(bits) if bits else "정상"))
        if line["error"]:
            print(f"      {line['error']}")
        if bits:
            acted += 1
    return EXIT_FAIL if acted else EXIT_OK


def cmd_exec_provider_failure(args) -> int:
    """외부 장애 한 건. **시도 예산을 먹지 않고** 다시 세운다.

    먼저 실행 단위를 놓는다. `provider_retry` 는 살아 있는 단위가 있으면
    거부하고(그 실행이 끝났다고 말할 근거가 그 함수에는 없다), 근거를 가진
    것은 장애를 **관찰한** 이 명령이다. 그 함수의 docstring 이 가리키는
    두 길("먼저 release 하거나 판정에 맡겨라") 중 앞의 것이다.
    """
    conn = db.connect()
    durable = _durable()
    _release_unit(args.task, f"provider 장애: {args.detail or args.status}")
    try:
        result = durable.provider_retry(
            conn, args.task, status=args.status, detail=args.detail,
            root=_root(), retry_after=args.retry_after)
    except (durable.DurableError, OSError) as exc:
        return _refused(exc)
    print(f"task #{args.task}: {result['outcome']} ({result['decision']})")
    print(f"  근거: {result['reason']}")
    print(f"  provider 예산: {result['used']}/{result['budget']}")
    if result["outcome"] == durable.ESCALATED:
        print(f"  BLOCKED — {result['blocked_reason']}")
        print("  해제는 사람의 일이다: python -m harness task unblock"
              f" {args.task}")
        return EXIT_FAIL
    print(f"  {result['wait_seconds']:.0f}초 뒤에 다시 세운다"
          f" (retry_at {result['retry_at']}). **이 명령은 잠들지 않는다.**")
    return EXIT_OK


def cmd_exec_resolve(args) -> int:
    """열린 채 끊긴 효과에 **관찰의 답**을 적는다.

    이 명령은 판정하지 않고 받아 적는다. `APPLIED`/`NOT_APPLIED` 밖의 값은
    `durable.resolve_open` 이 거부한다 — 어휘의 근거를 두 곳에 두지 않는다.
    """
    durable = _durable()
    run_id = durable.run_id_for_task(args.task)
    try:
        record = durable.resolve_open(
            run_id, args.key, args.decision, root=_root(),
            actor="human", reason=args.reason)
    except (durable.DurableError, OSError) as exc:
        return _refused(exc)
    print(f"{run_id} / {args.key} ← {args.decision} (seq {record['seq']})")
    print(f"  지금 상태: "
          f"{durable.effect_status(run_id, args.key, root=_root())}")
    return EXIT_OK


# --------------------------------------------------------------------- parse

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m harness")
    sub = p.add_subparsers(dest="cmd", required=True)

    goal = sub.add_parser("goal", help="Goal 관리").add_subparsers(
        dest="goal_cmd", required=True)
    g1 = goal.add_parser("new")
    g1.add_argument("title")
    g1.set_defaults(fn=cmd_goal_new)
    g2 = goal.add_parser("list")
    g2.add_argument("--limit", type=int, default=20)
    g2.set_defaults(fn=cmd_goal_list)
    g3 = goal.add_parser("abandon", help="Goal 을 접는다 (완료 아님)")
    g3.add_argument("--id", type=int)
    g3.add_argument("--reason", required=True)
    g3.set_defaults(fn=cmd_goal_abandon)

    plan = sub.add_parser(
        "plan", help="계획 등록", epilog=PLAN_HELP,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    ).add_subparsers(dest="plan_cmd", required=True)
    p1 = plan.add_parser("load", help="계획 JSON 파일로 task 일괄 등록")
    p1.add_argument("file")
    p1.add_argument("--goal", type=int)
    p1.set_defaults(fn=cmd_plan_load)
    p2 = plan.add_parser("add", help="task 하나 수동 등록")
    p2.add_argument("objective")
    p2.add_argument("--goal", type=int)
    p2.add_argument("--priority", type=int, default=3)
    p2.add_argument("--criteria", action="append", required=True)
    p2.add_argument("--depends", type=int, action="append")
    p2.add_argument("--max-attempts", type=int, default=db.DEFAULT_MAX_ATTEMPTS)
    p2.add_argument("--test-command")
    p2.set_defaults(fn=cmd_plan_add)

    task = sub.add_parser("task", help="Task 진행").add_subparsers(
        dest="task_cmd", required=True)
    t1 = task.add_parser("list")
    t1.add_argument("--goal", type=int)
    t1.set_defaults(fn=cmd_task_list)
    t2 = task.add_parser("show")
    t2.add_argument("id", type=int, nargs="?")
    t2.set_defaults(fn=cmd_task_show)
    t3 = task.add_parser("next")
    t3.add_argument("--goal", type=int)
    t3.set_defaults(fn=cmd_task_next)
    t4 = task.add_parser("refresh", help="의존성 충족된 PLANNED → READY")
    t4.add_argument("--goal", type=int)
    t4.set_defaults(fn=cmd_task_refresh)
    t5 = task.add_parser("start", help="READY → RUNNING (attempt +1)")
    t5.add_argument("id", type=int, nargs="?")
    t5.set_defaults(fn=cmd_task_start)
    t6 = task.add_parser("verify", help="RUNNING → VERIFYING")
    t6.add_argument("id", type=int, nargs="?")
    t6.set_defaults(fn=cmd_task_verify)
    t7 = task.add_parser("retry", help="FAILED → READY (한도 초과 시 BLOCKED)")
    t7.add_argument("id", type=int, nargs="?")
    t7.set_defaults(fn=cmd_task_retry)
    t8 = task.add_parser("block")
    t8.add_argument("id", type=int, nargs="?")
    t8.add_argument("--reason", required=True)
    t8.set_defaults(fn=cmd_task_block)
    t9 = task.add_parser("unblock", help="사람만 실행한다")
    t9.add_argument("id", type=int)
    t9.add_argument("--note")
    t9.set_defaults(fn=cmd_task_unblock)

    tr = sub.add_parser("test", help="테스트 실행").add_subparsers(
        dest="test_cmd", required=True)
    tr1 = tr.add_parser("run")
    tr1.add_argument("--task", type=int)
    tr1.set_defaults(fn=cmd_test_run)

    rv = sub.add_parser("review", help="리뷰 판정 기록")
    rv.add_argument("result", choices=["pass", "fail"])
    rv.add_argument("--task", type=int)
    rv.add_argument("--summary", required=True)
    rv.add_argument(
        "--finding", action="append", nargs="*", metavar="ARG",
        help="category severity detail [evidence]  (FAIL 시 1개 이상 필수)",
    )
    rv.set_defaults(fn=cmd_review)

    fd = sub.add_parser("findings")
    fd.add_argument("--task", type=int)
    fd.set_defaults(fn=cmd_findings)

    fr = fd_sub = fd.add_subparsers(dest="findings_cmd")
    fres = fr.add_parser("resolve", help="지적사항 하나를 근거와 함께 닫는다")
    fres.add_argument("--task", type=int)
    fres.add_argument("--id", type=int, required=True, help="닫을 지적사항 번호")
    fres.add_argument("--reason", required=True, help="왜 닫는가")
    fres.add_argument("--evidence-run", type=int, required=True,
                      help="그 판단을 받치는 통과 실행 (지금 지문의 것)")
    fres.set_defaults(fn=cmd_findings_resolve)

    ga = sub.add_parser("gate", help="완료 가능 여부만 확인")
    ga.add_argument("--task", type=int)
    ga.set_defaults(fn=cmd_gate)

    va = sub.add_parser("validate", help="build + regression 실행 후 완료 검증 보고")
    va.add_argument("--task", type=int)
    va.set_defaults(fn=cmd_validate)

    co = sub.add_parser("complete", help="REVIEWING → COMPLETED (4항목 검증 통과 시)")
    co.add_argument("--task", type=int)
    co.set_defaults(fn=cmd_complete)

    bo = sub.add_parser("board", help="Goal 진행 현황")
    bo.add_argument("--goal", type=int)
    bo.set_defaults(fn=cmd_board)

    st = sub.add_parser("status")
    st.set_defaults(fn=cmd_status)

    tx = sub.add_parser("transitions", help="상태 전이 이력")
    tx.add_argument("--task", type=int)
    tx.set_defaults(fn=cmd_transitions)

    tc = sub.add_parser("trace", help="도구 실행 감사 로그")
    tc.add_argument("--task", type=int)
    tc.add_argument("--agent")
    tc.add_argument("--failed", action="store_true")
    tc.add_argument("--json", action="store_true")
    tc.add_argument("--limit", type=int, default=30)
    tc.set_defaults(fn=cmd_trace)

    mem = sub.add_parser("memory", help="Long-Term Memory").add_subparsers(
        dest="memory_cmd", required=True)
    m1 = mem.add_parser("add", help="검증된 근거가 있을 때만 저장된다")
    m1.add_argument("kind", choices=memory.KINDS)
    m1.add_argument("slug")
    m1.add_argument("claim")
    m1.add_argument("--evidence-type", required=True, choices=memory.EVIDENCE_TYPES)
    m1.add_argument("--ref", required=True,
                    help="run:<id> trace:<id> file:<경로>[#문자열] task:<id>")
    m1.add_argument("--evidence")
    m1.add_argument("--scope", default="repo")
    m1.add_argument("--task", type=int)
    m1.add_argument("--goal", type=int)
    m1.set_defaults(fn=cmd_memory_add)
    m2 = mem.add_parser("list")
    m2.add_argument("--kind", choices=memory.KINDS)
    m2.add_argument("--all", action="store_true")
    m2.set_defaults(fn=cmd_memory_list)
    m3 = mem.add_parser("show")
    m3.add_argument("slug")
    m3.set_defaults(fn=cmd_memory_show)
    m4 = mem.add_parser("search")
    m4.add_argument("query")
    m4.add_argument("--limit", type=int, default=10)
    m4.set_defaults(fn=cmd_memory_search)
    m5 = mem.add_parser("retire")
    m5.add_argument("slug")
    m5.add_argument("--superseded-by")
    m5.set_defaults(fn=cmd_memory_retire)
    m6 = mem.add_parser("reindex", help="파일에서 SQLite 색인 재생성")
    m6.set_defaults(fn=cmd_memory_reindex)
    m7 = mem.add_parser("consolidate", help="오래되고 약한 episodic 정리")
    m7.set_defaults(fn=cmd_memory_consolidate)

    ev2 = sub.add_parser("evolve", help="Evolver — 반복 문제에서 개선 후보 도출").add_subparsers(
        dest="evolve_cmd", required=True)
    e1 = ev2.add_parser("analyze", help="Experience → Pattern → Hypothesis")
    e1.add_argument("--target", default=".claude/skills/harness-loop")
    e1.set_defaults(fn=cmd_evolve_analyze)
    e2 = ev2.add_parser("candidate", help="후보 산출물 생성")
    e2.add_argument("ref")
    e2.set_defaults(fn=cmd_evolve_candidate)
    e3 = ev2.add_parser("experiment", help="baseline 과 같은 척도로 측정 + 4개 게이트")
    e3.add_argument("ref")
    e3.add_argument("--candidate", help="다른 후보 파일로 실험")
    e3.add_argument("--skip-tests", action="store_true",
                    help="회귀 테스트 스위트 생략 (빠른 반복용, 승격에는 쓰지 마라)")
    e3.set_defaults(fn=cmd_evolve_experiment)
    e4 = ev2.add_parser("promote", help="활성 스킬 교체 (게이트 재확인 후에만)")
    e4.add_argument("ref")
    e4.set_defaults(fn=cmd_evolve_promote)
    e5 = ev2.add_parser("list")
    e5.set_defaults(fn=cmd_evolve_list)
    e6 = ev2.add_parser("rollback", help="승격을 되돌린다 (보관본에서 복원)")
    e6.add_argument("ref")
    e6.add_argument("--reason", required=True)
    e6.set_defaults(fn=cmd_evolve_rollback)
    e7 = ev2.add_parser("isolate", help="git worktree 에서 하네스 코드 후보 실험")
    e7.add_argument("ref")
    e7.add_argument("--patch", help="워크트리에 적용할 git 패치 파일")
    e7.add_argument("--command", help="비교에 쓸 명령 (기본: 전체 테스트)")
    e7.add_argument("--keep", action="store_true", help="워크트리를 지우지 않는다")
    e7.set_defaults(fn=cmd_evolve_isolate)

    tl = sub.add_parser("tool", help="Tool / MCP Evolution").add_subparsers(
        dest="tool_cmd", required=True)
    t1 = tl.add_parser("stage", help="후보 도구를 staging 에 놓는다")
    t1.add_argument("ref")
    t1.add_argument("name")
    t1.add_argument("--dir", required=True,
                    help=f"{tools.ENTRY_NAME} / {tools.MANIFEST_NAME} / {tools.TEST_NAME} 이 있는 디렉터리")
    t1.add_argument("--need", required=True, help="왜 이 도구가 필요한가")
    t1.set_defaults(fn=cmd_tool_stage)
    t2 = tl.add_parser("experiment", help="4개 게이트 (unit/security/capability/integration)")
    t2.add_argument("ref")
    t2.add_argument("--approve", action="store_true",
                    help="사람이 capability 를 승인함 (자동 승인 불가 항목에만 쓴다)")
    t2.set_defaults(fn=cmd_tool_experiment)
    t3 = tl.add_parser("promote", help="게이트 재확인 후 production 으로")
    t3.add_argument("ref")
    t3.add_argument("--approve", action="store_true")
    t3.set_defaults(fn=cmd_tool_promote)
    t4 = tl.add_parser("list")
    t4.set_defaults(fn=cmd_tool_list)

    cx = sub.add_parser("context", help="Task 별 컨텍스트 브리프 조립")
    cx.add_argument("--task", type=int)
    cx.add_argument("--out", help="파일로 저장")
    cx.set_defaults(fn=cmd_context)

    ev = sub.add_parser("events")
    ev.add_argument("--limit", type=int, default=30)
    ev.set_defaults(fn=cmd_events)

    #: 아래 넷은 #98 이 **더한** 것이다. 위의 파서 구조·인자·종료 코드는 한
    #: 줄도 바뀌지 않는다 (AC5) — 이 파일은 모든 harness 명령이 지나가는
    #: 자리이고, 여기 다섯 줄이면 게이트 상수가 비워진다(#95 표적 #3).
    cd = sub.add_parser("candidate", help="승격 candidate 등록·조회 (#96)"
                        ).add_subparsers(dest="candidate_cmd", required=True)
    cd1 = cd.add_parser("new", help="candidate 등록 (검사는 promotion.register)")
    cd1.add_argument("--review-task", required=True,
                     help="canonical Producer Task id (governed outcome과 같아야 함)")
    cd1.add_argument("--producer-outcome", required=True,
                     help="candidate bytes를 생성한 canonical Supervisor outcome promotion id")
    cd1.add_argument("--project-id", type=int,
                     help="Producer execution policy의 Project id (Project 작업일 때 필수)")
    cd1.add_argument("--add", nargs=2, action="append",
                     metavar=("REPO_PATH", "SOURCE_FILE"),
                     help="저장소 상대 경로 <- 내용을 읽어 올 파일")
    cd1.add_argument("--delete", action="append", metavar="REPO_PATH",
                     help="삭제를 선언한다")
    cd1.add_argument("--id", help="candidate id (기본: 자동 생성)")
    cd1.set_defaults(fn=cmd_candidate_new)
    cd2 = cd.add_parser("list")
    cd2.set_defaults(fn=cmd_candidate_list)
    cd3 = cd.add_parser("show")
    cd3.add_argument("id")
    cd3.set_defaults(fn=cmd_candidate_show)

    pr = sub.add_parser("promote", help="승격 파이프라인 전체 (#96)")
    pr.add_argument("--candidate", required=True)
    pr.add_argument("--test-module", required=True,
                    help="targeted 검증이 돌릴 모듈 (tests.test_*)")
    pr.add_argument("--review-task",
                    help="candidate 에 박힌 값과 대조만 한다 (바꿔 끼울 수 없다)")
    pr.set_defaults(fn=cmd_promote)

    pl = sub.add_parser("promotions", help="승격 기록 조회"
                        ).add_subparsers(dest="promotions_cmd", required=True)
    pl1 = pl.add_parser("audit", help="남은 결정 전부")
    pl1.add_argument("--limit", type=int, default=20)
    pl1.set_defaults(fn=cmd_promotions_audit)
    pl2 = pl.add_parser("unfinished", help="끝나지 않은 반영")
    pl2.set_defaults(fn=cmd_promotions_unfinished)

    rc = sub.add_parser("recover", help="Recovery Supervisor (#97)"
                        ).add_subparsers(dest="recover_cmd", required=True)
    rc1 = rc.add_parser("verify", help="통제 평면 자가검사")
    rc1.set_defaults(fn=cmd_recover)
    rc2 = rc.add_parser("restore", help="LKG 스냅샷에서 복원하고 재검사")
    rc2.set_defaults(fn=cmd_recover)
    rc3 = rc.add_parser("quarantine", help="worker 격리 (파일은 지우지 않는다)")
    rc3.add_argument("--worker", required=True)
    rc3.add_argument("--reason", default="")
    rc3.set_defaults(fn=cmd_recover)
    rc4 = rc.add_parser("kill", help="등록된 worker 프로세스에 신호")
    rc4.add_argument("--worker", required=True)
    rc4.add_argument("--sig", default="TERM",
                     help="recovery.ALLOWED_SIGNALS 가 검사한다")
    rc4.set_defaults(fn=cmd_recover)
    rc5 = rc.add_parser("restart", help="worker 를 새 폐기 사본에서 다시 등록")
    rc5.add_argument("--worker", required=True)
    rc5.set_defaults(fn=cmd_recover)

    ex = sub.add_parser("exec", help="실행 단위 — 회수·정지·재개 (#19)"
                        ).add_subparsers(dest="exec_cmd", required=True)
    ex1 = ex.add_parser("sweep", help="죽은 실행 단위를 판정하고 회수한다")
    ex1.set_defaults(fn=cmd_exec_sweep)
    ex2 = ex.add_parser("supervise", help="한도·폭주를 넘은 실행을 멈춘다")
    ex2.add_argument("--no-stop", action="store_true",
                     help="판정만 하고 신호는 보내지 않는다")
    ex2.set_defaults(fn=cmd_exec_supervise)
    ex3 = ex.add_parser(
        "provider-failure",
        help="외부 장애로 끊긴 실행을 시도 소비 없이 다시 세운다")
    ex3.add_argument("--task", type=int, required=True)
    ex3.add_argument("--status", type=int,
                     help="HTTP 상태 — durable.PROVIDER_STATUSES 가 판정한다")
    ex3.add_argument("--detail", default="")
    ex3.add_argument("--retry-after",
                     help="provider 가 말한 대기 (초 또는 HTTP-date)")
    ex3.set_defaults(fn=cmd_exec_provider_failure)
    ex4 = ex.add_parser("resolve", help="열린 채 끊긴 효과에 관찰의 답을 적는다")
    ex4.add_argument("--task", type=int, required=True)
    ex4.add_argument("--key", required=True)
    ex4.add_argument("--decision",
                     help="durable.OBSERVATIONS 가 검사한다 "
                          "(APPLIED / NOT_APPLIED)")
    ex4.add_argument("--reason", default="")
    ex4.set_defaults(fn=cmd_exec_resolve)
    return p


def main(argv: list[str] | None = None) -> int:
    relax_encoding_errors()
    args = build_parser().parse_args(argv)
    try:
        return args.fn(args)
    except (TaskError, states.TransitionError, memory.MemoryError,
            PermissionError, FileNotFoundError) as exc:
        print(f"[harness] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
