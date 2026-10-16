"""도구 실행 추적 — machine-readable 감사 로그.

두 곳에 같은 레코드를 쓴다:
  - `_workspace/trace/<날짜>.jsonl` — 한 줄에 하나, 외부 도구로 파이프하기 좋다
  - SQLite `tool_trace` 표 — 질의하기 좋다

**절대 예외로 작업을 막지 않는다.** 로깅이 실패해도 에이전트의 작업은 계속되어야
한다. 다만 실패 사실은 JSONL 에 남긴다.

모든 값은 `redact` 를 지나간다. 감사 로그가 유출 경로가 되면 안 된다.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from . import db, redact

#: 기록할 도구. 읽기 전용 도구까지 남기면 잡음만 늘어난다.
TRACKED_TOOLS = frozenset(
    {"Bash", "PowerShell", "Edit", "Write", "MultiEdit", "NotebookEdit", "Task"}
)

#: 도구별로 무엇을 남길지. 전체 입력을 통째로 남기면 파일 내용까지 들어간다.
PARAM_FIELDS = {
    "Bash": ("command", "description", "timeout"),
    "PowerShell": ("command", "description"),
    "Edit": ("file_path", "replace_all"),
    "Write": ("file_path",),
    "MultiEdit": ("file_path",),
    "NotebookEdit": ("notebook_path", "cell_id"),
    "Task": ("subagent_type", "description"),
}


def trace_dir(root: Path) -> Path:
    return root / "_workspace" / "trace"


def _params(tool: str, tool_input: dict) -> dict:
    fields = PARAM_FIELDS.get(tool)
    if fields is None:
        return {}
    picked = {k: tool_input.get(k) for k in fields if tool_input.get(k) is not None}
    if tool in ("Write", "MultiEdit"):
        content = tool_input.get("content") or ""
        picked["content_bytes"] = len(str(content).encode("utf-8"))
    return redact.redact_value(picked)


def build_record(payload: dict, root: Path, conn: sqlite3.Connection | None) -> dict:
    """훅 입력 하나를 감사 레코드로 바꾼다."""
    tool = payload.get("tool_name", "")
    event = payload.get("hook_event_name", "")
    tool_input = payload.get("tool_input") or {}

    record = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "event": event,
        "success": event != "PostToolUseFailure",
        "session_id": payload.get("session_id"),
        # agent_type 은 서브에이전트에서만 온다. 없으면 메인 대화다.
        "agent": payload.get("agent_type") or "main",
        "agent_id": payload.get("agent_id"),
        "tool": tool,
        "tool_use_id": payload.get("tool_use_id"),
        "permission_mode": payload.get("permission_mode"),
        "cwd": payload.get("cwd"),
        "params": _params(tool, tool_input),
        "error": None,
        "goal_id": None,
        "task_id": None,
        "task_status": None,
        "attempt": None,
    }

    if not record["success"]:
        response = payload.get("tool_response")
        text = response if isinstance(response, str) else json.dumps(
            response, ensure_ascii=False, default=str
        ) if response is not None else None
        record["error"] = redact.redact(text)

    if conn is not None:
        _attach_task_context(record, conn)
    return record


def _attach_task_context(record: dict, conn: sqlite3.Connection) -> None:
    """지금 진행 중인 Goal/Task 를 레코드에 붙인다. 실패해도 무시한다."""
    try:
        from . import states, tasks

        goal = db.active_goal(conn)
        if goal is None:
            return
        record["goal_id"] = goal["id"]
        current = conn.execute(
            "SELECT * FROM tasks WHERE goal_id = ? AND status IN (?, ?, ?)"
            " ORDER BY updated_at DESC, id LIMIT 1",
            (goal["id"], states.RUNNING, states.VERIFYING, states.REVIEWING),
        ).fetchone() or tasks.next_task(conn, goal["id"])
        if current is not None:
            record["task_id"] = current["id"]
            record["task_status"] = current["status"]
            record["attempt"] = current["attempts"]
    except Exception:
        pass


def write_jsonl(record: dict, root: Path) -> None:
    directory = trace_dir(root)
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{record['ts'][:10]}.jsonl"
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")


def write_db(record: dict, conn: sqlite3.Connection) -> None:
    conn.execute(
        "INSERT INTO tool_trace(ts, event, success, session_id, agent, agent_id,"
        " tool, tool_use_id, permission_mode, cwd, goal_id, task_id, task_status,"
        " attempt, params, error) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            record["ts"], record["event"], int(record["success"]),
            record["session_id"], record["agent"], record["agent_id"],
            record["tool"], record["tool_use_id"], record["permission_mode"],
            record["cwd"], record["goal_id"], record["task_id"],
            record["task_status"], record["attempt"],
            json.dumps(record["params"], ensure_ascii=False, default=str),
            record["error"],
        ),
    )
    conn.commit()


def record_tool_use(payload: dict, root: Path) -> dict | None:
    """훅에서 부르는 진입점. 어떤 이유로도 예외를 밖으로 내보내지 않는다."""
    tool = payload.get("tool_name", "")
    if tool not in TRACKED_TOOLS:
        return None

    conn = None
    try:
        conn = db.connect(root)
    except Exception:
        conn = None

    try:
        record = build_record(payload, root, conn)
    except Exception as exc:
        record = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "event": payload.get("hook_event_name"),
            "tool": tool,
            "success": False,
            "error": f"trace build failed: {exc}",
        }

    try:
        write_jsonl(record, root)
    except Exception:
        pass
    if conn is not None:
        try:
            write_db(record, conn)
        except Exception:
            pass
    return record
