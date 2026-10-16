"""Company product lifecycle, gate and approval observations."""
from __future__ import annotations

import json
from pathlib import Path

from ..contract import bounded, clipped, DIRECT, JOINED
from ..read_only import connect_read_only, SourceReadError, has_table


class CompanySource:
    name = "company"

    def __init__(self, database: Path | str, project_id: int | None = None) -> None:
        self.database = Path(database)
        self.project_id = project_id

    def _selected(self, conn):
        if self.project_id is None:
            return conn.execute(
                "SELECT id,name,state,created_at,updated_at FROM projects "
                "ORDER BY id DESC LIMIT 1").fetchone()
        return conn.execute(
            "SELECT id,name,state,created_at,updated_at FROM projects WHERE id=?",
            (self.project_id,)).fetchone()

    @staticmethod
    def _watermark(conn) -> dict:
        value = {}
        for table, key in (("projects", "project_id"),
                           ("project_transitions", "transition_id"),
                           ("gate_results", "gate_result_id"),
                           ("approvals", "approval_id"),
                           ("authority_receipts", "authority_receipt_id"),
                           ("department_runs", "department_run_id")):
            value[key] = conn.execute(
                f"SELECT MAX(id) value FROM {table}").fetchone()["value"]
        value["project_updated_at"] = conn.execute(
            "SELECT MAX(updated_at) value FROM projects").fetchone()["value"]
        if has_table(conn, "project_work_requests"):
            value["si_work_count"] = conn.execute(
                "SELECT COUNT(*) FROM project_work_requests").fetchone()[0]
        if has_table(conn, "project_artifact_links"):
            value["si_artifact_count"] = conn.execute(
                "SELECT COUNT(*) FROM project_artifact_links").fetchone()[0]
        if has_table(conn, "project_rework"):
            value["si_rework"] = [tuple(row) for row in conn.execute(
                "SELECT finding_id,revised_link_id FROM project_rework"
                " ORDER BY finding_id")]
        return {"kind": "native_cursors", "value": value}

    def watermark(self) -> dict:
        with connect_read_only(self.database, self.name) as conn:
            return self._watermark(conn)

    def read(self, limits) -> dict:
        with connect_read_only(self.database, self.name) as conn:
            required = {"projects", "project_transitions", "gate_results",
                        "approvals", "authority_receipts", "department_runs"}
            if not all(has_table(conn, name) for name in required):
                raise SourceReadError(self.name, "required company tables unavailable")
            selected = self._selected(conn)
            if selected is None:
                raise SourceReadError(self.name, "configured project not found")
            total = conn.execute("SELECT COUNT(*) n FROM projects").fetchone()["n"]
            project_rows = conn.execute(
                "SELECT id,name,state,created_at,updated_at FROM projects "
                "ORDER BY id DESC LIMIT ?", (limits.max_projects,),
            ).fetchall()
            projects = [{
                "project_id": int(r["id"]),
                "name": clipped(r["name"], limits.max_summary_chars)[0],
                "state": r["state"],
                "created_at": r["created_at"], "updated_at": r["updated_at"],
                "state_source": "company.project", "state_confidence": DIRECT,
                "harness_join": None, "harness_join_confidence": "UNKNOWN",
            } for r in reversed(project_rows)]
            pid = int(selected["id"])
            delivery = None
            if all(has_table(conn, name) for name in (
                    "project_requests", "project_goals", "project_work_requests",
                    "project_artifact_links", "project_rework")):
                request = conn.execute(
                    "SELECT request_id,original_request,request_sha256,contract_json"
                    " FROM project_requests WHERE project_id=?", (pid,),
                ).fetchone()
                if request is not None:
                    work_rows = conn.execute(
                        "SELECT request_id,goal_id,task_id,parent_task_id,"
                        "required_capability,expected_artifact_kind,artifact_refs_json"
                        " FROM project_work_requests WHERE project_id=?"
                        " ORDER BY task_id LIMIT ?", (pid, limits.max_tasks),
                    ).fetchall()
                    artifact_rows = conn.execute(
                        "SELECT link_id,logical_kind,version,artifact_id,"
                        "producer_task_id FROM project_artifact_links WHERE project_id=?"
                        " ORDER BY logical_kind,version LIMIT ?",
                        (pid, limits.max_review_items),
                    ).fetchall()
                    rework_rows = conn.execute(
                        "SELECT finding_id,original_task_id,affected_link_id,"
                        "rework_task_id,revised_link_id FROM project_rework"
                        " WHERE project_id=? ORDER BY finding_id LIMIT ?",
                        (pid, limits.max_review_items),
                    ).fetchall()
                    delivery = {
                        "project_id": pid, "request_id": request["request_id"],
                        "original_request_preview": clipped(
                            request["original_request"], limits.max_instruction_chars)[0],
                        "request_sha256": request["request_sha256"],
                        "contract": json.loads(request["contract_json"]),
                        "goal_ids": [int(row["goal_id"]) for row in conn.execute(
                            "SELECT goal_id FROM project_goals WHERE project_id=?"
                            " ORDER BY goal_id", (pid,))],
                        "work": [dict(row) for row in work_rows],
                        "artifacts": [dict(row) for row in artifact_rows],
                        "rework": [dict(row) for row in rework_rows],
                        "authority": "READ_ONLY_PROJECTION",
                    }
                    current_plan = conn.execute(
                        "SELECT artifact_id,payload FROM artifacts"
                        " WHERE project_id=? AND artifact_type='ProductSpec'"
                        " ORDER BY id DESC LIMIT 1", (pid,),
                    ).fetchone()
                    if current_plan is not None:
                        try:
                            body = json.loads(current_plan["payload"])
                            planning = body.get("planning")
                            if isinstance(planning, dict):
                                questions = planning.get("questions")
                                flows = planning.get("user_flows")
                                delivery["planning"] = {
                                    "product_spec_artifact_id": current_plan["artifact_id"],
                                    "problem": clipped(str(body.get("problem") or ""),
                                                       limits.max_summary_chars)[0],
                                    "product_goal": clipped(str(planning.get("product_goal") or ""),
                                                            limits.max_summary_chars)[0],
                                    "scope": planning.get("scope", {}),
                                    "questions": (questions[:limits.max_review_items]
                                                  if isinstance(questions, list) else []),
                                    "user_flows": (flows[:limits.max_review_items]
                                                   if isinstance(flows, list) else []),
                                    "authority": "READ_ONLY_PROJECTION",
                                }
                        except (TypeError, ValueError):
                            delivery["planning"] = {"status": "INVALID_ARTIFACT"}
            gate_total = conn.execute(
                "SELECT COUNT(*) n FROM gate_results WHERE project_id=?", (pid,)
            ).fetchone()["n"]
            gate_rows = conn.execute(
                "SELECT id,from_state,to_state,ok,reasons,created_at FROM gate_results "
                "WHERE project_id=? ORDER BY id DESC LIMIT ?",
                (pid, limits.max_review_items),
            ).fetchall()
            gates = []
            for row in reversed(gate_rows):
                try:
                    reasons = json.loads(row["reasons"] or "[]")
                except (TypeError, ValueError):
                    reasons = []
                gates.append({
                    "gate_result_id": int(row["id"]), "project_id": pid,
                    "from_state": row["from_state"], "to_state": row["to_state"],
                    "ok": bool(row["ok"]),
                    "reasons": [clipped(reason, limits.max_summary_chars)[0]
                                for reason in reasons[:limits.max_review_items]],
                    "created_at": row["created_at"],
                    "source": "company.gate_result", "confidence": DIRECT,
                })
            approval_total = conn.execute(
                "SELECT COUNT(*) n FROM approvals WHERE project_id=?", (pid,)
            ).fetchone()["n"]
            approval_rows = conn.execute(
                "SELECT id,subject,decided_by,decision,note,created_at FROM approvals "
                "WHERE project_id=? ORDER BY id DESC LIMIT ?",
                (pid, limits.max_review_items),
            ).fetchall()
            approvals = [{
                "approval_id": int(r["id"]), "project_id": pid,
                "subject": r["subject"], "decision": r["decision"],
                "decided_by": r["decided_by"],
                "note": clipped(r["note"], limits.max_summary_chars)[0] if r["note"] else None,
                "created_at": r["created_at"],
                "authority_reference": f"approval:{int(r['id'])}",
                "source": "company.approval", "confidence": DIRECT,
            } for r in reversed(approval_rows)]
            department_total = conn.execute(
                "SELECT COUNT(*) n FROM department_runs WHERE project_id=?", (pid,)
            ).fetchone()["n"]
            department_rows = conn.execute(
                "SELECT id,department,state,status,note,external_ref,created_at "
                "FROM department_runs WHERE project_id=? ORDER BY id DESC LIMIT ?",
                (pid, limits.max_review_items),
            ).fetchall()
            department_runs = [{
                "department_run_id": int(r["id"]), "project_id": pid,
                "department": r["department"], "state": r["state"],
                "status": r["status"],
                "note": clipped(r["note"], limits.max_summary_chars)[0] if r["note"] else None,
                "external_ref": r["external_ref"], "created_at": r["created_at"],
                "source": "company.department_run", "confidence": DIRECT,
            } for r in reversed(department_rows)]
            selected_view = dict(selected)
            selected_view["name"] = clipped(
                selected_view["name"], limits.max_summary_chars)[0]
            return {
                "selected_project": selected_view,
                "delivery_spine": delivery,
                "projects": bounded(projects, total=total, limit=limits.max_projects,
                                    detail_ref="company-projects"),
                "gates": bounded(gates, total=gate_total,
                                 limit=limits.max_review_items, detail_ref=f"project:{pid}:gates"),
                "approvals": bounded(approvals, total=approval_total,
                                     limit=limits.max_review_items,
                                     detail_ref=f"project:{pid}:approvals"),
                "department_runs": bounded(department_runs, total=department_total,
                                           limit=limits.max_review_items,
                                           detail_ref=f"project:{pid}:department-runs"),
                "watermark": self._watermark(conn),
            }
