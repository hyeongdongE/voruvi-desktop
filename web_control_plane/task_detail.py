"""Bounded read-only Task Detail v1 projection from canonical stores."""
from __future__ import annotations

import json
from pathlib import Path

from .contract import DIRECT, JOINED, clipped, redact
from .read_only import connect_read_only, SourceReadError


SCHEMA_VERSION = 1


def _json(value, fallback):
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return fallback
    return parsed


class TaskDetailBuilder:
    """Project one scoped Harness Task without owning or changing its state."""

    def __init__(self, root: Path | str, *, company_session_id: str,
                 goal_id: int | None) -> None:
        self.root = Path(root).resolve()
        self.company_session_id = company_session_id
        self.goal_id = goal_id
        self.database = self.root / "_workspace" / "harness.db"

    def build(self, task_id: int) -> dict:
        with connect_read_only(self.database, "harness") as conn:
            task = conn.execute(
                "SELECT * FROM tasks WHERE id=?", (task_id,)
            ).fetchone()
            if task is None or (self.goal_id is not None
                                and int(task["goal_id"]) != self.goal_id):
                raise SourceReadError("harness", "configured Task not found")
            transitions = [dict(row) for row in conn.execute(
                "SELECT id,from_status,to_status,actor,note,created_at "
                "FROM transitions WHERE task_id=? ORDER BY id", (task_id,)
            ).fetchall()]
            runs = [dict(row) for row in conn.execute(
                "SELECT id,attempt,kind,result,summary,fingerprint,head_ref,created_at "
                "FROM runs WHERE task_id=? ORDER BY id", (task_id,)
            ).fetchall()]
            findings = [dict(row) for row in conn.execute(
                "SELECT id,run_id,attempt,category,severity,detail,evidence,resolved,created_at "
                "FROM findings WHERE task_id=? ORDER BY id", (task_id,)
            ).fetchall()]
            events = [dict(row) for row in conn.execute(
                "SELECT id,source,tool,detail,created_at FROM events "
                "WHERE task_id=? ORDER BY id DESC LIMIT 50", (task_id,)
            ).fetchall()]
            has_results = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='task_results'"
            ).fetchone()
            task_result = (conn.execute(
                "SELECT result_id,result_kind,result_payload_json,review_payload_json,"
                "artifact_hash,created_at FROM task_results WHERE task_id=?",
                (task_id,),
            ).fetchone() if has_results else None)
        with connect_read_only(self.database, "session") as conn:
            evidence_rows = conn.execute(
                "SELECT e.evidence_id,e.run_id,e.provider,e.producer,e.artifact_hash,"
                "e.git_commit,e.created_at,e.validator,e.status,a.path,a.kind "
                "FROM company_evidence_provenance e "
                "LEFT JOIN company_artifacts a ON a.artifact_id=e.artifact_id "
                "WHERE e.company_session_id=? AND e.task_id=? "
                "ORDER BY e.created_at,e.evidence_id",
                (self.company_session_id, task_id),
            ).fetchall()
        safe_runs = [{
            "run_id": int(row["id"]), "attempt_number": int(row["attempt"]),
            "kind": row["kind"], "result": row["result"],
            "summary": clipped(row["summary"], 2000)[0],
            "fingerprint": row["fingerprint"], "head_ref": row["head_ref"],
            "created_at": row["created_at"], "source": "harness.run",
            "confidence": DIRECT,
        } for row in runs]
        reviews = [row for row in safe_runs if row["kind"] == "review"]
        successful_review = next((row for row in reversed(reviews)
                                  if row["result"] == "pass" and row["summary"]), None)
        evidence = [{
            "evidence_id": row["evidence_id"], "run_id": row["run_id"],
            "provider": row["provider"], "producer": row["producer"],
            "artifact_hash": row["artifact_hash"], "git_commit": row["git_commit"],
            "created_at": row["created_at"], "validator": row["validator"],
            "status": row["status"], "artifact_ref": row["path"],
            "artifact_kind": row["kind"], "source": "company_session.evidence",
            "confidence": JOINED,
        } for row in evidence_rows]
        completed_at = next((row["created_at"] for row in reversed(transitions)
                             if row["to_status"] == "COMPLETED"), None)
        result_payload = (_json(task_result["result_payload_json"], {})
                          if task_result is not None else {})
        canonical_summary = (result_payload.get("summary")
                             if task_result is not None else
                             (successful_review["summary"]
                              if successful_review else None))
        result = {
            "available": task["status"] == "COMPLETED",
            "summary": canonical_summary,
            "summary_source": (f"harness.task_result:{task_result['result_id']}"
                               if task_result is not None else
                               (f"harness.run:{successful_review['run_id']}"
                                if successful_review else None)),
            "completed_at": completed_at,
            "recorded_at": task_result["created_at"] if task_result else None,
            "evidence_backed": bool(task_result or successful_review or evidence),
            "result_id": task_result["result_id"] if task_result else None,
            "result_kind": task_result["result_kind"] if task_result else None,
            "sections": result_payload.get("sections", []),
            "limitations": result_payload.get("limitations", []),
            "next_actions": result_payload.get("next_actions", []),
            "fact_refs": result_payload.get("fact_refs", []),
            "artifact_hash": task_result["artifact_hash"] if task_result else None,
            "artifact_refs": [item["artifact_ref"] for item in evidence
                              if item["artifact_ref"]],
        }
        return redact({
            "schema_version": SCHEMA_VERSION,
            "task": {
                "task_id": int(task["id"]), "goal_id": int(task["goal_id"]),
                "original_request": task["objective"], "canonical_state": task["status"],
                "priority": int(task["priority"]),
                "attempt_number": int(task["attempts"]),
                "max_attempts": int(task["max_attempts"]),
                "acceptance_criteria": _json(task["acceptance_criteria"], []),
                "validation_requirements": _json(task["validation_requirements"], {}),
                "blocked_reason": task["blocked_reason"],
                "created_at": task["created_at"], "updated_at": task["updated_at"],
                "source": "harness.task", "confidence": DIRECT,
            },
            "timeline": [{
                "transition_id": int(row["id"]), "from_state": row["from_status"],
                "to_state": row["to_status"], "actor": row["actor"],
                "summary": clipped(row["note"], 1000)[0],
                "timestamp": row["created_at"], "source": "harness.transition",
                "confidence": DIRECT,
            } for row in transitions],
            "runs": safe_runs,
            "findings": [{
                "finding_id": int(row["id"]), "run_id": row["run_id"],
                "attempt_number": int(row["attempt"]), "category": row["category"],
                "severity": row["severity"], "detail": clipped(row["detail"], 2000)[0],
                "evidence": clipped(row["evidence"], 1000)[0],
                "resolved": bool(row["resolved"]), "created_at": row["created_at"],
            } for row in findings],
            "recent_events": [{
                "event_id": int(row["id"]), "actor": row["source"],
                "event_type": row["tool"] or "HARNESS_EVENT",
                "summary": clipped(row["detail"], 1000)[0],
                "timestamp": row["created_at"], "source": "harness.event",
                "confidence": DIRECT,
            } for row in reversed(events)],
            "evidence_refs": evidence,
            "result": result,
        })
