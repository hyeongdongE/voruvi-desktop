"""Exact Project question identity and canonical authenticated answer lookup.

Authentication, CSRF, scope and command idempotency remain Web Control Plane
responsibilities. Company stores the answer; it is not an Authority approval.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid

from . import db


class ClarificationError(ValueError):
    pass


def question_hash(question: dict) -> str:
    if (not isinstance(question, dict) or
            not isinstance(question.get("id"), str) or
            not question["id"].strip() or
            isinstance(question.get("version"), bool) or
            not isinstance(question.get("version"), int) or
            question["version"] < 1 or
            not isinstance(question.get("question"), str) or
            not question["question"].strip()):
        raise ClarificationError("invalid clarification identity")
    exact = {key: question[key] for key in ("id", "version", "question")}
    return hashlib.sha256(json.dumps(exact, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def current_question(conn: sqlite3.Connection, project_id: int,
                     clarification_id: str) -> tuple[dict, dict]:
    row = conn.execute(
        "SELECT artifact_id,payload FROM artifacts WHERE project_id=?"
        " AND artifact_type='ProductSpec' ORDER BY id DESC LIMIT 1",
        (project_id,),
    ).fetchone()
    if row is None:
        raise ClarificationError("current ProductSpec is absent")
    plan = json.loads(row["payload"])
    planning = plan.get("planning")
    questions = planning.get("questions") if isinstance(planning, dict) else None
    if not isinstance(questions, list):
        raise ClarificationError("current plan has no clarifications")
    matches = [item for item in questions if isinstance(item, dict) and
               item.get("id") == clarification_id]
    if len(matches) != 1:
        raise ClarificationError("clarification is absent or ambiguous")
    question = matches[0]
    question_hash(question)
    return {"artifact_id": row["artifact_id"]}, question


def answer_for(conn: sqlite3.Connection, project_id: int,
               question: dict, answer_id: str) -> dict | None:
    try:
        digest = question_hash(question)
    except ClarificationError:
        return None
    row = conn.execute(
        "SELECT * FROM project_clarification_answers WHERE answer_id=?"
        " AND project_id=? AND clarification_id=? AND question_version=?"
        " AND question_sha256=?",
        (answer_id, project_id, question["id"], question["version"], digest),
    ).fetchone()
    if row is None:
        return None
    source = conn.execute(
        "SELECT payload FROM artifacts WHERE project_id=? AND artifact_id=?"
        " AND artifact_type='ProductSpec'",
        (project_id, row["source_plan_artifact_id"]),
    ).fetchone()
    if source is None:
        return None
    try:
        questions = (json.loads(source["payload"]).get("planning") or {}).get(
            "questions", [])
        matches = [item for item in questions if isinstance(item, dict) and
                   item.get("id") == question["id"] and
                   question_hash(item) == digest]
    except (ValueError, TypeError, ClarificationError):
        return None
    return dict(row) if len(matches) == 1 else None


def record_answer(conn: sqlite3.Connection, *, project_id: int,
                  clarification_id: str, expected_plan_id: str,
                  expected_question_sha256: str, answer: str,
                  principal_id: str, web_receipt_id: str) -> dict:
    """Called only by the authenticated Web adapter inside a Company write txn."""
    if not conn.in_transaction:
        raise ClarificationError("clarification requires a Company transaction")
    if (not isinstance(answer, str) or not answer.strip() or len(answer) > 4000 or
            not principal_id.startswith("human-principal:") or
            not web_receipt_id.startswith("wcr_")):
        raise ClarificationError("invalid authenticated clarification")
    plan, question = current_question(conn, project_id, clarification_id)
    digest = question_hash(question)
    if (plan["artifact_id"] != expected_plan_id or
            digest != expected_question_sha256 or
            question.get("severity") != "BLOCKING" or
            question.get("status") != "OPEN"):
        raise ClarificationError("clarification target changed or is not open")
    existing = conn.execute(
        "SELECT answer_id FROM project_clarification_answers WHERE project_id=?"
        " AND clarification_id=? AND question_version=? AND question_sha256=?",
        (project_id, clarification_id, question["version"], digest),
    ).fetchone()
    if existing is not None:
        raise ClarificationError("clarification was already answered")
    answer_id = "pca_" + uuid.uuid4().hex
    conn.execute(
        "INSERT INTO project_clarification_answers"
        "(answer_id,project_id,clarification_id,question_version,"
        "question_sha256,source_plan_artifact_id,answer,principal_id,"
        "web_receipt_id,answered_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (answer_id, project_id, clarification_id, question["version"],
         digest, expected_plan_id, answer.strip(), principal_id,
         web_receipt_id, db.now()),
    )
    return {"answer_id": answer_id, "project_id": project_id,
            "clarification_id": clarification_id, "question_version": question["version"],
            "question_sha256": digest, "source_plan_artifact_id": expected_plan_id}
