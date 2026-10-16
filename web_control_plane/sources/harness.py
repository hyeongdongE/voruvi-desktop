"""Harness Goal/Task lifecycle observations."""
from __future__ import annotations

import json
import hashlib
from pathlib import Path

from harness import durable

from ..contract import bounded, clipped, DIRECT
from ..read_only import connect_read_only, SourceReadError, has_table


class HarnessSource:
    name = "harness"

    def __init__(self, database: Path | str, goal_id: int | None = None) -> None:
        self.database = Path(database)
        self.goal_id = goal_id

    @property
    def execution_directory(self) -> Path:
        return self.database.parent / "execution"

    def _execution_files(self) -> list[Path]:
        if not self.execution_directory.is_dir():
            return []
        return sorted(self.execution_directory.glob("*.json")) + sorted(
            (self.execution_directory / "runtime").glob("*.json"))

    def _execution_digest(self) -> dict:
        digest = hashlib.sha256()
        files = self._execution_files()
        try:
            for path in files:
                digest.update(path.name.encode("utf-8"))
                digest.update(b"\0")
                digest.update(path.read_bytes())
                digest.update(b"\0")
        except OSError as exc:
            raise SourceReadError(self.name, "execution ledger unavailable") from exc
        return {"sha256": digest.hexdigest(), "files": len(files)}

    @staticmethod
    def _goal(conn, goal_id):
        if goal_id is None:
            return conn.execute(
                "SELECT id,title,status,created_at,updated_at FROM goals "
                "WHERE status='active' ORDER BY id DESC LIMIT 1"
            ).fetchone()
        return conn.execute(
            "SELECT id,title,status,created_at,updated_at FROM goals WHERE id=?",
            (goal_id,),
        ).fetchone()

    def watermark(self) -> dict:
        with connect_read_only(self.database, self.name) as conn:
            goal = self._goal(conn, self.goal_id)
            if goal is None:
                raise SourceReadError(self.name, "configured goal not found")
            values = {"goal_id": int(goal["id"]), "goal_updated_at": goal["updated_at"]}
            for table, key in (("transitions", "transition_id"),
                               ("runs", "run_id"), ("events", "event_id")):
                row = conn.execute(f"SELECT MAX(id) value FROM {table}").fetchone()
                values[key] = row["value"]
            values["execution_ledger"] = self._execution_digest()
            return {"kind": "native_cursors", "value": values}

    def _active_assignments(self, goal_id: int, limits) -> dict:
        items = []
        try:
            units = {}
            for path in sorted(self.execution_directory.glob("*.json")):
                raw = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(raw, dict):
                    raise ValueError("execution unit is not an object")
                if raw.get("id"):
                    units[str(raw["id"])] = raw
            for record in durable.list_runtime_assignments(
                    root=self.database.parent.parent):
                unit = units.get(str(record.get("execution_unit_id") or ""))
                if (unit is None or unit.get("state") != durable.ACTIVE
                        or int(unit.get("goal_id", -1)) != goal_id):
                    continue
                if record.get("task_id") != unit.get("task_id"):
                    raise ValueError("runtime assignment task does not match owner unit")
                for key in ("assignment_id", "runtime_instance_id", "agent_manifest_id"):
                    if not isinstance(record.get(key), str) or not record[key]:
                        raise ValueError(f"runtime assignment missing {key}")
                if record.get("lifecycle") != durable.RUNTIME_ACTIVE:
                    continue
                live = durable.runtime_assignment_liveness(record)
                if live.verdict != durable.ALIVE:
                    continue
                run_id = record.get("run_id")
                items.append({
                    "assignment_id": record.get("assignment_id"),
                    "runtime_instance_id": record.get("runtime_instance_id"),
                    "agent_id": record.get("agent_manifest_id"),
                    "task_id": record.get("task_id"),
                    "attempt_number": record.get("attempt_number"),
                    "run_ref": f"supervisor-run:{run_id}" if run_id else None,
                    "role": record.get("role"),
                    "provider_provenance": ({"provider": record.get("provider")}
                                            if record.get("provider") else None),
                    "started_at": record.get("started_at"),
                    "source": "harness.execution_unit.runtime_assignment",
                    "confidence": DIRECT,
                    "active": True,
                })
        except (OSError, ValueError, TypeError, durable.DurableError) as exc:
            raise SourceReadError(self.name, "runtime assignment ledger unavailable") from exc
        items.sort(key=lambda item: (str(item.get("agent_id") or ""),
                                     str(item.get("assignment_id") or "")))
        total = len(items)
        return bounded(items, total=total, limit=limits.max_agent_catalog,
                       detail_ref="harness-runtime-assignments")

    def read(self, limits) -> dict:
        with connect_read_only(self.database, self.name) as conn:
            required = {"goals", "tasks", "runs", "findings", "transitions", "events"}
            if not all(has_table(conn, name) for name in required):
                raise SourceReadError(self.name, "required harness tables unavailable")
            goal = self._goal(conn, self.goal_id)
            if goal is None:
                raise SourceReadError(self.name, "configured goal not found")
            goal_id = int(goal["id"])
            total = conn.execute(
                "SELECT COUNT(*) n FROM tasks WHERE goal_id=?", (goal_id,)
            ).fetchone()["n"]
            rows = conn.execute(
                "SELECT id,goal_id,objective,priority,status,attempts,max_attempts,"
                "blocked_reason,created_at,updated_at FROM tasks WHERE goal_id=? "
                "ORDER BY id DESC LIMIT ?", (goal_id, limits.max_tasks),
            ).fetchall()
            rows = list(reversed(rows))
            task_ids = [int(row["id"]) for row in rows]
            evidence_by_task: dict[int, list] = {task_id: [] for task_id in task_ids}
            tasks = []
            for row in rows:
                preview, length, was_clipped = clipped(
                    row["objective"], limits.max_instruction_chars)
                tasks.append({
                    "task_id": int(row["id"]), "goal_id": int(row["goal_id"]),
                    "instruction_preview": preview, "instruction_length": length,
                    "instruction_truncated": was_clipped,
                    "instruction_ref": f"harness-task:{int(row['id'])}:instruction",
                    "priority": int(row["priority"]), "state": row["status"],
                    "attempt_number": int(row["attempts"]),
                    "max_attempts": int(row["max_attempts"]),
                    "blocked_reason": clipped(row["blocked_reason"], limits.max_summary_chars)[0]
                    if row["blocked_reason"] else None,
                    "created_at": row["created_at"], "updated_at": row["updated_at"],
                    "state_source": "harness.task", "state_confidence": DIRECT,
                    "session_join": None, "session_join_confidence": "UNKNOWN",
                    "presentation_activity": None,
                    "presentation_activity_confidence": "UNKNOWN",
                    "evidence_refs": [], "provider_provenance": [],
                })

            runs = []
            reviews = []
            if task_ids:
                marks = ",".join("?" for _ in task_ids)
                run_rows = conn.execute(
                    f"SELECT id,task_id,attempt,kind,result,summary,fingerprint,head_ref,created_at "
                    f"FROM runs WHERE task_id IN ({marks}) ORDER BY id",
                    task_ids,
                ).fetchall()
                for row in run_rows:
                    summary = clipped(row["summary"], limits.max_summary_chars)[0]
                    item = {
                        "run_id": int(row["id"]), "task_id": int(row["task_id"]),
                        "attempt_number": int(row["attempt"]), "kind": row["kind"],
                        "result": row["result"], "summary": summary,
                        "fingerprint": row["fingerprint"], "head_ref": row["head_ref"],
                        "created_at": row["created_at"],
                        "source": "harness.run", "confidence": DIRECT,
                    }
                    runs.append(item)
                    if row["kind"] == "review":
                        reviews.append({**item, "review_type": "HARNESS_REVIEW"})

            event_total = conn.execute(
                "SELECT COUNT(*) n FROM events WHERE task_id IN "
                "(SELECT id FROM tasks WHERE goal_id=?)", (goal_id,),
            ).fetchone()["n"]
            event_rows = conn.execute(
                "SELECT id,task_id,source,tool,detail,created_at FROM events "
                "WHERE task_id IN (SELECT id FROM tasks WHERE goal_id=?) "
                "ORDER BY id DESC LIMIT ?", (goal_id, limits.max_recent_events),
            ).fetchall()
            events = [{
                "event_id": int(r["id"]), "task_id": r["task_id"],
                "event_type": "HARNESS_EVENT", "actor": r["source"],
                "tool": r["tool"],
                "summary": clipped(r["detail"], limits.max_summary_chars)[0],
                "timestamp": r["created_at"], "source": "harness.event",
                "confidence": DIRECT,
            } for r in reversed(event_rows)]
            watermark = {"goal_id": goal_id, "goal_updated_at": goal["updated_at"]}
            for table, key in (("transitions", "transition_id"),
                               ("runs", "run_id"), ("events", "event_id")):
                row = conn.execute(f"SELECT MAX(id) value FROM {table}").fetchone()
                watermark[key] = row["value"]
            watermark["execution_ledger"] = self._execution_digest()
            goal_view = dict(goal)
            title, title_length, title_truncated = clipped(
                goal_view.pop("title"), limits.max_summary_chars)
            goal_view.update({"title_preview": title, "title_length": title_length,
                              "title_truncated": title_truncated})
            return {
                "goal": goal_view,
                "tasks": bounded(tasks, total=total, limit=limits.max_tasks,
                                 detail_ref=f"harness-goal:{goal_id}:tasks"),
                "runs": bounded(runs[-limits.max_review_items:], total=len(runs),
                                limit=limits.max_review_items, detail_ref="harness-runs"),
                "reviews": bounded(reviews[-limits.max_review_items:], total=len(reviews),
                                   limit=limits.max_review_items,
                                   detail_ref="harness-reviews"),
                "events": bounded(events, total=event_total,
                                  limit=limits.max_recent_events,
                                  detail_ref="harness-events"),
                "active_assignments": self._active_assignments(goal_id, limits),
                "watermark": {"kind": "native_cursors", "value": watermark},
            }
