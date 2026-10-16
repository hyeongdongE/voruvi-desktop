"""Shared Company Session observations."""
from __future__ import annotations

import json
from pathlib import Path

from ..contract import bounded, clipped, DIRECT
from ..read_only import connect_read_only, SourceReadError, has_table


class SessionSource:
    name = "session"

    def __init__(self, database: Path | str, session_id: str) -> None:
        self.database = Path(database)
        self.session_id = session_id

    def watermark(self) -> dict:
        with connect_read_only(self.database, self.name) as conn:
            row = conn.execute(
                "SELECT state_version FROM company_sessions WHERE company_session_id=?",
                (self.session_id,),
            ).fetchone()
            if row is None:
                raise SourceReadError(self.name, "configured session not found")
            return {"kind": "state_version", "value": int(row["state_version"])}

    def read(self, limits) -> dict:
        with connect_read_only(self.database, self.name) as conn:
            required = {"company_sessions", "company_session_events",
                        "company_evidence_provenance", "company_checkpoints",
                        "company_provider_runs", "company_provider_verification"}
            if not all(has_table(conn, name) for name in required):
                raise SourceReadError(self.name, "required session tables unavailable")
            session = conn.execute(
                "SELECT company_session_id,goal_id,goal,status,state_version,created_at,updated_at "
                "FROM company_sessions WHERE company_session_id=?", (self.session_id,)
            ).fetchone()
            if session is None:
                raise SourceReadError(self.name, "configured session not found")

            event_total = conn.execute(
                "SELECT COUNT(*) n FROM company_session_events WHERE company_session_id=?",
                (self.session_id,),
            ).fetchone()["n"]
            rows = conn.execute(
                "SELECT event_id,timestamp,actor,provider,event_type,entity_type,"
                "entity_id,summary,state_version FROM company_session_events "
                "WHERE company_session_id=? ORDER BY state_version DESC LIMIT ?",
                (self.session_id, limits.max_recent_events),
            ).fetchall()
            events = []
            for row in reversed(rows):
                summary, length, was_clipped = clipped(row["summary"], limits.max_summary_chars)
                events.append({
                    "event_id": row["event_id"], "timestamp": row["timestamp"],
                    "actor": row["actor"], "provider": row["provider"],
                    "event_type": row["event_type"], "entity_type": row["entity_type"],
                    "entity_id": row["entity_id"], "summary": summary,
                    "summary_length": length, "summary_truncated": was_clipped,
                    "state_version": int(row["state_version"]),
                    "source": "company_session.event", "confidence": DIRECT,
                })

            evidence_total = conn.execute(
                "SELECT COUNT(*) n FROM company_evidence_provenance "
                "WHERE company_session_id=?", (self.session_id,),
            ).fetchone()["n"]
            evidence_cap = max(limits.max_tasks * limits.max_evidence_refs_per_task,
                               limits.max_evidence_refs_per_task)
            evidence_rows = conn.execute(
                "SELECT evidence_id,task_id,run_id,provider,producer,artifact_id,"
                "artifact_hash,git_commit,created_at,validator,status "
                "FROM company_evidence_provenance WHERE company_session_id=? "
                "ORDER BY created_at DESC,evidence_id DESC LIMIT ?",
                (self.session_id, evidence_cap),
            ).fetchall()
            evidence = [{
                "evidence_id": r["evidence_id"], "task_id": r["task_id"],
                "run_id": r["run_id"], "provider": r["provider"],
                "producer": r["producer"], "artifact_id": r["artifact_id"],
                "artifact_hash": r["artifact_hash"], "git_commit": r["git_commit"],
                "created_at": r["created_at"], "validator": r["validator"],
                "status": r["status"], "detail_ref": f"evidence:{r['evidence_id']}",
                "source": "company_session.evidence", "confidence": DIRECT,
            } for r in evidence_rows]

            checkpoint = conn.execute(
                "SELECT checkpoint_id,provider,phase,state_version,created_at "
                "FROM company_checkpoints WHERE company_session_id=? "
                "ORDER BY state_version DESC,checkpoint_id DESC LIMIT 1",
                (self.session_id,),
            ).fetchone()
            run_total = conn.execute(
                "SELECT COUNT(*) n FROM company_provider_runs WHERE company_session_id=?",
                (self.session_id,),
            ).fetchone()["n"]
            run_rows = conn.execute(
                "SELECT provider_run_id,provider,model,status,started_at,finished_at,error_class "
                "FROM company_provider_runs WHERE company_session_id=? "
                "ORDER BY started_at DESC,provider_run_id DESC LIMIT ?",
                (self.session_id, limits.max_provider_runs),
            ).fetchall()
            provider_runs = [{
                "run_id": r["provider_run_id"], "provider": r["provider"],
                "model": r["model"], "status": r["status"],
                "started_at": r["started_at"], "finished_at": r["finished_at"],
                "error_class": r["error_class"],
                "task_join": None, "task_join_confidence": "UNKNOWN",
                "source": "company_session.provider_run", "confidence": DIRECT,
            } for r in run_rows]
            verification_total = conn.execute(
                "SELECT COUNT(*) n FROM company_provider_verification "
                "WHERE company_session_id=?", (self.session_id,),
            ).fetchone()["n"]
            verification_rows = conn.execute(
                "SELECT boundary,provider,status,evidence_refs_json,updated_at "
                "FROM company_provider_verification WHERE company_session_id=? "
                "ORDER BY updated_at DESC,boundary,provider LIMIT ?",
                (self.session_id, limits.max_review_items),
            ).fetchall()
            verifications = []
            for row in verification_rows:
                try:
                    refs = json.loads(row["evidence_refs_json"] or "[]")
                except (TypeError, ValueError):
                    refs = []
                verifications.append({
                    "review_type": "PROVIDER_VERIFICATION",
                    "boundary": row["boundary"], "provider": row["provider"],
                    "result": row["status"], "evidence_refs": refs[:limits.max_evidence_refs_per_task],
                    "updated_at": row["updated_at"],
                    "source": "company_session.provider_verification",
                    "confidence": DIRECT,
                })
            goal_preview, goal_length, goal_truncated = clipped(
                session["goal"], limits.max_summary_chars)
            session_view = dict(session)
            session_view.pop("goal", None)
            session_view.update({"goal_preview": goal_preview,
                                 "goal_length": goal_length,
                                 "goal_truncated": goal_truncated})
            return {
                "session": session_view,
                "events": bounded(events, total=event_total,
                                  limit=limits.max_recent_events,
                                  detail_ref="session-events"),
                "evidence": bounded(evidence, total=evidence_total,
                                    limit=evidence_cap, detail_ref="evidence-index"),
                "latest_checkpoint": (dict(checkpoint) if checkpoint else None),
                "provider_runs": bounded(provider_runs, total=run_total,
                                         limit=limits.max_provider_runs,
                                         detail_ref="provider-runs"),
                "verifications": bounded(verifications,
                    total=verification_total, limit=limits.max_review_items,
                    detail_ref="provider-verifications"),
                "watermark": {"kind": "state_version",
                              "value": int(session["state_version"])},
            }
