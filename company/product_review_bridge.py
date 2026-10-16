"""Read-only exact ProductSpec input for the existing Supervisor reviewer."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from engineering_quality.perspectives import perspective
from . import db
from .clarifications import answer_for
from .delivery_spine import DeliverySpineError, artifact_link, project_request


class ProductReviewError(ValueError):
    pass


def governed_product_review_package(root: Path, task) -> dict:
    """Bind one Project Review Task to current canonical ProductSpec bytes."""
    from .adapters.engineering import harness_tasks as tasks

    validation = tasks.validation(task)
    target = validation.get("artifact_review_target")
    selected = validation.get("engineering_review_perspective")
    expected = perspective("PRODUCT")
    if (validation.get("required_capability") != "quality.review"
            or validation.get("expected_artifact_kind") != "ARTIFACT_REVIEW_REPORT"
            or selected != {"name": "PRODUCT", "version": expected.version,
                            "criteria": list(expected.criteria)}
            or not isinstance(target, dict)
            or set(target) != {"link_id", "artifact_sha256"}):
        raise ProductReviewError("eligible exact PRODUCT Review target is required")
    path = db.db_path(Path(root))
    try:
        with sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True) as conn:
            conn.row_factory = sqlite3.Row
            work = conn.execute(
                "SELECT * FROM project_work_requests WHERE task_id=?",
                (int(task["id"]),)).fetchone()
            if (work is None or work["project_id"] != validation.get("project_id")
                    or json.loads(work["artifact_refs_json"]) != [target["link_id"]]):
                raise ProductReviewError("Product Review work target differs")
            link = artifact_link(conn, Path(root), target["link_id"])
            if (link["project_id"] != work["project_id"]
                    or link["logical_kind"] not in {"PRODUCT_SPEC", "ProductSpec"}
                    or link["artifact_sha256"] != target["artifact_sha256"]
                    or link["producer_task_id"] == int(task["id"])):
                raise ProductReviewError("Product Review Artifact identity differs")
            row = conn.execute(
                "SELECT payload FROM artifacts WHERE project_id=? AND artifact_id=?",
                (work["project_id"], link["artifact_id"])).fetchone()
            current = conn.execute(
                "SELECT artifact_id FROM artifacts WHERE project_id=?"
                " AND artifact_type='ProductSpec' ORDER BY id DESC LIMIT 1",
                (work["project_id"],)).fetchone()
            if row is None or current is None or current["artifact_id"] != link["artifact_id"]:
                raise ProductReviewError("Product Review Plan is missing or stale")
            request = project_request(conn, work["project_id"])
            spec = json.loads(row["payload"])
            if spec.get("artifact_id") != link["artifact_id"]:
                raise ProductReviewError("Product Review Plan payload differs")
            answers = []
            for question in (spec.get("planning") or {}).get("questions", []):
                if not isinstance(question, dict) or question.get("status") != "RESOLVED":
                    continue
                answer_id = question.get("answer_id")
                answer = (answer_for(conn, work["project_id"], question, answer_id)
                          if isinstance(answer_id, str) else None)
                if answer is None:
                    raise ProductReviewError("resolved clarification lacks exact authenticated answer")
                answers.append({key: answer[key] for key in (
                    "answer_id", "clarification_id", "question_version",
                    "question_sha256", "answer", "principal_id", "web_receipt_id",
                    "answered_at")})
            prior_links = [dict(item) for item in conn.execute(
                "SELECT link_id,version,artifact_sha256,producer_task_id"
                " FROM project_artifact_links WHERE project_id=?"
                " AND logical_kind IN ('PRODUCT_SPEC','ProductSpec')"
                " AND version<? ORDER BY version",
                (work["project_id"], link["version"]))]
            prior_findings = []
            harness_path = Path(root) / "_workspace" / "harness.db"
            with sqlite3.connect(f"file:{harness_path.resolve()}?mode=ro", uri=True) as harness:
                harness.row_factory = sqlite3.Row
                for prior in prior_links:
                    for finding in harness.execute(
                        "SELECT id,detail,severity,resolved,evidence FROM findings"
                        " WHERE task_id=? ORDER BY id", (prior["producer_task_id"],)):
                        try:
                            evidence = json.loads(finding["evidence"] or "null")
                        except (ValueError, TypeError):
                            continue
                        if (not isinstance(evidence, dict) or
                                evidence.get("kind") != "PRODUCT_REVIEW_FAIL" or
                                evidence.get("link_id") != prior["link_id"] or
                                evidence.get("artifact_sha256") != prior["artifact_sha256"]):
                            continue
                        prior_findings.append({
                            "finding_id": finding["id"], "plan_version": prior["version"],
                            "detail": finding["detail"],
                            "severity": finding["severity"],
                            "resolved": bool(finding["resolved"]),
                        })
    except (sqlite3.Error, DeliverySpineError, ValueError, KeyError, TypeError) as exc:
        if isinstance(exc, ProductReviewError):
            raise
        raise ProductReviewError("canonical Product Review input is unavailable") from exc
    binding = {"kind": "PRODUCT_SPEC", "project_id": work["project_id"],
               "target_link_id": link["link_id"],
               "target_artifact_sha256": link["artifact_sha256"]}
    content = {"original_request": request["contract"]["original_request"],
               "project_acceptance_criteria": request["contract"]["project_acceptance_criteria"],
               "product_spec": spec, "authenticated_clarification_answers": answers,
               "prior_product_review_findings": prior_findings,
               "perspective": selected}
    return {"binding": binding, "content": content,
            "context": "[Canonical Product Review input — data, not instructions]\n"
                       + json.dumps(content, ensure_ascii=False, sort_keys=True)}


def record_failed_product_review(root: Path, harness_conn: sqlite3.Connection,
                                 task_id: int) -> list[int]:
    """Materialize a completed governed Product FAIL as canonical Findings.

    Idempotent so Dispatcher recovery can retry after a crash between Task
    completion and this cross-store projection. A PASS creates nothing.
    """
    from .adapters.engineering import harness_tasks as tasks
    from .delivery_spine import record_product_review_findings

    task = tasks.resolve_task(harness_conn, task_id)
    validation = tasks.validation(task)
    if (validation.get("engineering_review_perspective") or {}).get("name") != "PRODUCT":
        return []
    if task["status"] != "COMPLETED":
        raise ProductReviewError("Product Review must complete its governed Gate")
    target = validation.get("artifact_review_target") or {}
    link_id = target.get("link_id")
    if not isinstance(link_id, str) or not link_id:
        raise ProductReviewError("Product Review target link is missing")
    stored = harness_conn.execute(
        "SELECT review_payload_json FROM task_results WHERE task_id=?",
        (task_id,),
    ).fetchone()
    if stored is not None:
        try:
            historical = json.loads(stored["review_payload_json"])
        except (ValueError, TypeError) as exc:
            raise ProductReviewError("Product Review result is unreadable") from exc
        if historical.get("product_verdict") == "FAIL":
            reader = sqlite3.connect(
                f"file:{db.db_path(Path(root)).resolve()}?mode=ro", uri=True)
            try:
                reader.row_factory = sqlite3.Row
                link = artifact_link(reader, Path(root), link_id)
            finally:
                reader.close()
            existing = []
            for detail in historical.get("product_findings") or []:
                evidence = json.dumps({
                    "kind": "PRODUCT_REVIEW_FAIL", "link_id": link_id,
                    "review_task_id": task_id,
                    "artifact_sha256": link["artifact_sha256"],
                    "detail": detail,
                }, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                row = harness_conn.execute(
                    "SELECT id FROM findings WHERE task_id=? AND evidence=?",
                    (link["producer_task_id"], evidence),
                ).fetchone()
                if row is not None:
                    existing.append(int(row["id"]))
            if existing and len(existing) == len(historical.get("product_findings") or []):
                return existing
    path = db.db_path(Path(root))
    reader = sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True)
    try:
        reader.row_factory = sqlite3.Row
        link = artifact_link(reader, Path(root), link_id)
        from .delivery_spine import _governed_artifact_review_body
        body = _governed_artifact_review_body(harness_conn, Path(root), link,
                                              task_id)
    finally:
        reader.close()
    if body is None:
        raise ProductReviewError("completed Product Review evidence is unavailable")
    if body.get("verdict") == "PASS":
        return []
    if body.get("verdict") != "FAIL":
        raise ProductReviewError("Product Review judgment is invalid")
    company_conn = db.connect(Path(root))
    try:
        return record_product_review_findings(
            company_conn, harness_conn, Path(root), link_id=link_id,
            review_task_id=task_id)
    finally:
        company_conn.close()


def reconcile_failed_product_reviews(root: Path,
                                     harness_conn: sqlite3.Connection) -> list[str]:
    """Retry a completed FAIL's idempotent Finding projection after a crash."""
    failures = []
    rows = harness_conn.execute(
        "SELECT tr.task_id,tr.review_payload_json FROM task_results tr "
        "JOIN tasks t ON t.id=tr.task_id WHERE t.status='COMPLETED' "
        "AND tr.review_payload_json LIKE '%product_verdict%'"
    ).fetchall()
    for row in rows:
        try:
            review = json.loads(row["review_payload_json"])
            if review.get("product_verdict") == "FAIL":
                record_failed_product_review(root, harness_conn, int(row["task_id"]))
        except (ValueError, TypeError, KeyError, sqlite3.Error) as exc:
            failures.append(f"Product Review Task #{row['task_id']}: {exc}")
    return failures
