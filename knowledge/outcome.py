"""Outcome-bound reuse of an exact Knowledge revision.

These are append-only ``knowledge_reuse`` events, not a second Knowledge store.
An application needs an included lesson and a canonical project Artifact; an
outcome is derived from an exact engineering check, never from a provider's
claim that its work was successful.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

from . import ledger
from . import schema
from .gateway import Gateway


class OutcomeRejected(ValueError):
    pass


def _company_read(root: Path):
    path = Path(root) / "_workspace" / "company.db"
    if not path.is_file():
        raise OutcomeRejected("APPLICATION_PROJECT_STORE_MISSING")
    conn = sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _details(row) -> dict:
    return ledger.loads(row["detail_json"], {})


def _identity(conn, note_id: str, candidate_id: str | None) -> dict:
    if candidate_id:
        row = conn.execute("SELECT * FROM knowledge_candidates WHERE candidate_id=? AND note_id=?",
                           (candidate_id, note_id)).fetchone()
        if row is None or row["status"] not in ("VALIDATED", "PROMOTED"):
            raise OutcomeRejected("KNOWLEDGE_REVISION_NOT_ELIGIBLE")
        return {"candidate_id": candidate_id,
                "revision_hash": hashlib.sha256(row["content"].encode()).hexdigest(),
                "revision_version": int(row["base_version"]) + 1}
    row = conn.execute("SELECT * FROM knowledge_notes WHERE note_id=? AND status='canonical'",
                       (note_id,)).fetchone()
    if row is None:
        raise OutcomeRejected("KNOWLEDGE_REVISION_NOT_ELIGIBLE")
    return {"candidate_id": None, "revision_hash": row["content_hash"],
            "revision_version": int(row["version"])}


def _task_project(conn, task_id: int) -> int:
    row = conn.execute("SELECT validation_requirements FROM tasks WHERE id=?", (task_id,)).fetchone()
    if row is None:
        raise OutcomeRejected("APPLICATION_TASK_MISSING")
    try:
        project_id = int(json.loads(row["validation_requirements"])["project_id"])
    except (KeyError, ValueError, TypeError):
        raise OutcomeRejected("APPLICATION_PROJECT_MISSING") from None
    return project_id


def _task_scope_matches(conn, task_id: int, tags: set[str]) -> bool:
    row = conn.execute("SELECT validation_requirements FROM tasks WHERE id=?",
                       (task_id,)).fetchone()
    validation = ledger.loads(row[0], {}) if row else {}
    if not isinstance(validation, dict):
        return False
    quality = validation.get("engineering_quality") or {}
    if not isinstance(quality, dict):
        return False
    roles = {tag.removeprefix("role:") for tag in tags if tag.startswith("role:")}
    stacks = {tag.removeprefix("stack:") for tag in tags if tag.startswith("stack:")}
    return (not roles or validation.get("required_capability") in roles) and (
        not stacks or quality.get("stack_profile") in stacks)


def record_application(gateway: Gateway, *, note_id: str, task_id: int,
                       artifact_link_id: str, expected_check: str,
                       expected_rule: str, action: str,
                       candidate_id: str | None = None) -> dict:
    """Bind usage to the exact included revision and project Artifact version.

    ``action`` is a description, not correctness evidence. The check outcome
    must be independently recorded before this application affects trust.
    """
    if not all(isinstance(x, str) and x.strip() for x in
               (note_id, artifact_link_id, expected_check, expected_rule, action)):
        raise OutcomeRejected("APPLICATION_CONTRACT_INCOMPLETE")
    with gateway.ledger.connect() as conn:
        identity = _identity(conn, note_id, candidate_id)
        if candidate_id:
            content = conn.execute("SELECT content FROM knowledge_candidates WHERE candidate_id=?",
                                   (candidate_id,)).fetchone()[0]
            note = schema.parse(content)
        else:
            note_row = conn.execute("SELECT path,content_hash FROM knowledge_notes WHERE note_id=?",
                                    (note_id,)).fetchone()
            if gateway.vault.digest(note_row["path"]) != note_row["content_hash"]:
                raise OutcomeRejected("KNOWLEDGE_VAULT_CONTENT_DIFFERS_FROM_REVISION")
            note = gateway.vault.read_note(note_row["path"])
        tags = set(note.meta.get("tags") or [])
        if (f"quality-check:{expected_check}" not in tags or
                f"quality-rule:{expected_rule}" not in tags):
            raise OutcomeRejected("KNOWLEDGE_OUTCOME_SCOPE_NOT_DECLARED")
        if not _task_scope_matches(conn, task_id, tags):
            raise OutcomeRejected("KNOWLEDGE_NOT_APPLICABLE_TO_TASK_ROLE_OR_STACK")
        included_rows = conn.execute(
            "SELECT reuse_id,detail_json FROM knowledge_reuse WHERE note_id=? AND "
            "IFNULL(candidate_id,'')=? AND task_id=? AND stage='INCLUDED' "
            "ORDER BY created_at DESC,reuse_id DESC",
            (note_id, candidate_id or "", task_id)).fetchall()
        included = next((row for row in included_rows
                         if _details(row).get("revision_hash") == identity["revision_hash"]
                         and _details(row).get("revision_version") ==
                         identity["revision_version"]), None)
        if included is None:
            raise OutcomeRejected("EXACT_KNOWLEDGE_REVISION_NOT_INCLUDED_FOR_TASK")
        project_id = _task_project(conn, task_id)
        with closing(_company_read(gateway.root)) as company:
            link = company.execute(
                "SELECT * FROM project_artifact_links WHERE link_id=?",
                (artifact_link_id,)).fetchone()
            consumed = company.execute(
                "SELECT 1 FROM project_artifact_consumptions WHERE task_id=? AND link_id=?",
                (task_id, artifact_link_id)).fetchone()
        if (link is None or int(link["project_id"]) != project_id or
                int(link["producer_task_id"]) != task_id and consumed is None):
            raise OutcomeRejected("APPLICATION_ARTIFACT_NOT_OWNED_BY_TASK_PROJECT")
        detail = {**identity, "project_id": project_id, "artifact_link_id": artifact_link_id,
                  "artifact_sha256": link["artifact_sha256"], "expected_check": expected_check,
                  "expected_rule": expected_rule, "action": action,
                  "included_reuse_id": included["reuse_id"]}
        for row in conn.execute(
            "SELECT * FROM knowledge_reuse WHERE note_id=? AND task_id=? AND stage='APPLIED'",
            (note_id, task_id)):
            if _details(row) == detail:
                return {"application_id": row["reuse_id"], "already_recorded": True,
                        "identity": identity}
        reuse_id = ledger.new_id("kru")
        conn.execute("INSERT INTO knowledge_reuse VALUES(?,?,?,?,?,?,?,?,?,?)",
                     (reuse_id, note_id, candidate_id, "APPLIED", "canonical-artifact",
                      gateway.company_session_id, task_id, action[:500],
                      ledger.dumps(detail), ledger.now()))
        conn.commit()
    return {"application_id": reuse_id, "already_recorded": False,
            "identity": identity}


def record_check_outcome(gateway: Gateway, *, application_id: str,
                         test_run_id: int) -> dict:
    """Interpret one exact artifact-bound check; unrelated FAIL is inconclusive."""
    with gateway.ledger.connect() as conn:
        app = conn.execute("SELECT * FROM knowledge_reuse WHERE reuse_id=? AND stage='APPLIED'",
                           (application_id,)).fetchone()
        if app is None:
            raise OutcomeRejected("APPLICATION_NOT_FOUND")
        detail = _details(app)
        note_row = conn.execute("SELECT path,content_hash FROM knowledge_notes WHERE note_id=?",
                                (app["note_id"],)).fetchone()
        if note_row is not None and gateway.vault.digest(note_row["path"]) != note_row[
                "content_hash"]:
            raise OutcomeRejected("KNOWLEDGE_VAULT_CONTENT_DIFFERS_FROM_REVISION")
        if _identity(conn, app["note_id"], app["candidate_id"]) != {
                key: detail.get(key) for key in
                ("candidate_id", "revision_hash", "revision_version")}:
            raise OutcomeRejected("KNOWLEDGE_REVISION_CHANGED")
        included = conn.execute(
            "SELECT detail_json FROM knowledge_reuse WHERE reuse_id=? AND "
            "stage='INCLUDED' AND note_id=? AND task_id=?",
            (detail.get("included_reuse_id"), app["note_id"], app["task_id"])).fetchone()
        if (included is None or
                _details(included).get("revision_hash") != detail["revision_hash"] or
                _details(included).get("revision_version") != detail["revision_version"]):
            raise OutcomeRejected("APPLICATION_INCLUSION_CHANGED_OR_MISSING")
        if _task_project(conn, int(app["task_id"])) != int(detail["project_id"]):
            raise OutcomeRejected("APPLICATION_TASK_PROJECT_CHANGED")
        if app["candidate_id"]:
            content = conn.execute("SELECT content FROM knowledge_candidates WHERE candidate_id=?",
                                   (app["candidate_id"],)).fetchone()[0]
            note = schema.parse(content)
        else:
            note = gateway.vault.read_note(note_row["path"])
        if not _task_scope_matches(conn, int(app["task_id"]), set(note.meta.get("tags") or [])):
            raise OutcomeRejected("APPLICATION_TASK_SCOPE_CHANGED")
        run = conn.execute("SELECT * FROM runs WHERE id=? AND kind='test'",
                           (test_run_id,)).fetchone()
        if run is None or int(run["task_id"]) != int(app["task_id"]):
            raise OutcomeRejected("OUTCOME_RUN_NOT_BOUND_TO_APPLICATION_TASK")
        if datetime.fromisoformat(run["created_at"]) < datetime.fromisoformat(app["created_at"]):
            raise OutcomeRejected("OUTCOME_PRECEDES_APPLICATION")
        if run["command"] != "engineering-quality:" + detail["expected_check"]:
            raise OutcomeRejected("OUTCOME_CHECK_DIFFERS_FROM_APPLICATION")
        summary = ledger.loads(run["summary"], {})
        if (summary.get("artifact_sha256") != detail["artifact_sha256"] or
                summary.get("check") != detail["expected_check"] or
                summary.get("status") != run["result"].upper()):
            raise OutcomeRejected("OUTCOME_ARTIFACT_OR_RESULT_MISMATCH")
        with closing(_company_read(gateway.root)) as company:
            current = company.execute(
                "SELECT artifact_sha256,producer_task_id FROM project_artifact_links "
                "WHERE link_id=? AND project_id=?",
                (detail["artifact_link_id"], detail["project_id"])).fetchone()
        if current is None or current["artifact_sha256"] != detail["artifact_sha256"]:
            raise OutcomeRejected("APPLICATION_ARTIFACT_CHANGED_OR_MISSING")
        if int(current["producer_task_id"]) != int(app["task_id"]):
            with closing(_company_read(gateway.root)) as company:
                consumed = company.execute(
                    "SELECT 1 FROM project_artifact_consumptions WHERE task_id=? AND link_id=?",
                    (app["task_id"], detail["artifact_link_id"])).fetchone()
            if consumed is None:
                raise OutcomeRejected("APPLICATION_ARTIFACT_CONSUMPTION_MISSING")
        rules = set()
        for finding in conn.execute("SELECT evidence FROM findings WHERE run_id=?",
                                    (test_run_id,)):
            rules.add(ledger.loads(finding["evidence"], {}).get("rule"))
        open_rules = {ledger.loads(f["evidence"], {}).get("rule") for f in conn.execute(
            "SELECT evidence FROM findings WHERE task_id=? AND resolved=0",
            (app["task_id"],))}
        if run["result"] == "pass":
            stage = ("INCONCLUSIVE" if detail["expected_rule"] in open_rules
                     else "SUPPORTED_BY_OUTCOME")
        elif run["result"] == "fail" and detail["expected_rule"] in rules:
            stage = "CONTRADICTED_BY_OUTCOME"
        else:
            stage = "INCONCLUSIVE"
        outcome_detail = {"application_id": application_id, "run_id": test_run_id,
                          "project_id": detail["project_id"],
                          "revision_hash": detail["revision_hash"],
                          "artifact_link_id": detail["artifact_link_id"],
                          "artifact_sha256": detail["artifact_sha256"],
                          "expected_rule": detail["expected_rule"]}
        for row in conn.execute(
            "SELECT * FROM knowledge_reuse WHERE note_id=? AND stage IN "
            "('SUPPORTED_BY_OUTCOME','CONTRADICTED_BY_OUTCOME','INCONCLUSIVE')",
            (app["note_id"],)):
            prior = _details(row)
            if prior.get("application_id") == application_id and prior.get("run_id") == test_run_id:
                if row["stage"] != stage:
                    raise OutcomeRejected("OUTCOME_EVIDENCE_CHANGED")
                return {"outcome_id": row["reuse_id"], "stage": stage,
                        "already_recorded": True}
        reuse_id = ledger.new_id("kru")
        conn.execute("INSERT INTO knowledge_reuse VALUES(?,?,?,?,?,?,?,?,?,?)",
                     (reuse_id, app["note_id"], app["candidate_id"], stage,
                      "canonical-engineering-check", gateway.company_session_id,
                      app["task_id"], detail["expected_check"],
                      ledger.dumps(outcome_detail), ledger.now()))
        conn.commit()
    return {"outcome_id": reuse_id, "stage": stage, "already_recorded": False}


def current_outcomes(gateway: Gateway, conn, trust_row: dict) -> list[dict]:
    """Only outcomes for the current revision and their recorded application."""
    note = conn.execute("SELECT path,content_hash FROM knowledge_notes WHERE note_id=? AND status='canonical'",
                        (trust_row["note_id"],)).fetchone()
    if note is None or gateway.vault.digest(note["path"]) != note["content_hash"]:
        return []
    try:
        tags = set(gateway.vault.read_note(note["path"]).meta.get("tags") or [])
    except (OSError, ValueError):
        return []
    apps = {r["reuse_id"]: r for r in conn.execute(
        "SELECT * FROM knowledge_reuse WHERE note_id=? AND stage='APPLIED'",
        (trust_row["note_id"],))}
    try:
        company = _company_read(gateway.root)
    except OutcomeRejected:
        return []
    out = []
    with closing(company):
      for row in conn.execute(
        "SELECT * FROM knowledge_reuse WHERE note_id=? AND stage IN "
        "('SUPPORTED_BY_OUTCOME','CONTRADICTED_BY_OUTCOME','INCONCLUSIVE')",
        (trust_row["note_id"],)):
        detail = _details(row)
        app = apps.get(detail.get("application_id"))
        if app is None:
            continue
        applied = _details(app)
        included = conn.execute(
            "SELECT detail_json FROM knowledge_reuse WHERE reuse_id=? AND "
            "stage='INCLUDED' AND note_id=? AND task_id=?",
            (applied.get("included_reuse_id"), app["note_id"], app["task_id"])).fetchone()
        if included is None or _details(included).get("revision_hash") != note["content_hash"]:
            continue
        try:
            if _task_project(conn, int(app["task_id"])) != int(applied["project_id"]):
                continue
        except (OutcomeRejected, TypeError, ValueError):
            continue
        if not _task_scope_matches(conn, int(app["task_id"]), tags):
            continue
        link = company.execute(
            "SELECT artifact_sha256,producer_task_id FROM project_artifact_links "
            "WHERE link_id=? AND project_id=?",
            (applied.get("artifact_link_id"), applied.get("project_id"))).fetchone()
        if link is None or link["artifact_sha256"] != applied.get("artifact_sha256"):
            continue
        if int(link["producer_task_id"]) != int(app["task_id"]):
            consumed = company.execute(
                "SELECT 1 FROM project_artifact_consumptions WHERE task_id=? AND link_id=?",
                (app["task_id"], applied.get("artifact_link_id"))).fetchone()
            if consumed is None:
                continue
        run = conn.execute("SELECT * FROM runs WHERE id=? AND task_id=? AND kind='test'",
                           (detail.get("run_id"), app["task_id"])).fetchone()
        if run is None or run["command"] != "engineering-quality:" + applied.get(
                "expected_check", ""):
            continue
        if datetime.fromisoformat(run["created_at"]) < datetime.fromisoformat(app["created_at"]):
            continue
        summary = ledger.loads(run["summary"], {})
        if (summary.get("artifact_sha256") != applied.get("artifact_sha256") or
                summary.get("check") != applied.get("expected_check") or
                summary.get("status") != run["result"].upper()):
            continue
        findings = {ledger.loads(f["evidence"], {}).get("rule") for f in conn.execute(
            "SELECT evidence FROM findings WHERE run_id=?", (run["id"],))}
        if row["stage"] == "SUPPORTED_BY_OUTCOME" and run["result"] != "pass":
            continue
        if row["stage"] == "SUPPORTED_BY_OUTCOME" and any(
                ledger.loads(f["evidence"], {}).get("rule") == applied.get("expected_rule")
                for f in conn.execute(
                    "SELECT evidence FROM findings WHERE task_id=? AND resolved=0",
                    (app["task_id"],))):
            continue
        if row["stage"] == "CONTRADICTED_BY_OUTCOME" and (
                run["result"] != "fail" or applied.get("expected_rule") not in findings):
            continue
        if (applied.get("revision_hash") != note["content_hash"] or
                detail.get("revision_hash") != note["content_hash"] or
                detail.get("artifact_sha256") != applied.get("artifact_sha256") or
                int(row["task_id"]) != int(app["task_id"])):
            continue
        out.append({"stage": row["stage"], "task_id": int(row["task_id"]),
                    "project_id": applied["project_id"],
                    "application_id": app["reuse_id"]})
    return out
