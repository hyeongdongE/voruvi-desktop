"""Derived EQK predicates consumed by the existing Company Gate only."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from harness import fingerprint
from harness.source_root import for_task as task_source_root
from .source import artifact_source_target, project_tree_sha256


def _latest_artifact(conn: sqlite3.Connection, project_id: int, task_id: int):
    rows = conn.execute(
        "SELECT * FROM project_artifact_links WHERE project_id=? AND producer_task_id=? "
        "ORDER BY created_at DESC,version DESC", (project_id, task_id)).fetchall()
    for row in rows:
        latest = conn.execute(
            "SELECT link_id FROM project_artifact_links WHERE project_id=? "
            "AND logical_kind=? ORDER BY version DESC LIMIT 1",
            (project_id, row["logical_kind"])).fetchone()
        if latest and latest["link_id"] == row["link_id"]:
            return row
    return None


def _current_check(company_conn: sqlite3.Connection, harness_conn: sqlite3.Connection,
                   root: Path, task_id: int, name: str, artifact_link_id: str,
                   artifact_sha: str, expected_profile: str) -> bool:
    source = task_source_root(harness_conn, root, task_id)
    current = fingerprint.worktree_fingerprint(
        source, project_source=source != Path(root).resolve())
    row = harness_conn.execute(
        "SELECT result,summary FROM runs WHERE task_id=? AND kind='test' "
        "AND command=? AND fingerprint=? ORDER BY id DESC LIMIT 1",
        (task_id, f"engineering-quality:{name}", current)).fetchone()
    if row is None or row["result"] != "pass":
        return False
    try:
        summary = json.loads(row["summary"])
    except (ValueError, TypeError):
        return False
    if not (summary.get("check") == name and summary.get("status") == "PASS"
            and summary.get("artifact_sha256") == artifact_sha
            and summary.get("profile") == expected_profile):
        return False
    relative = summary.get("target_relative_path")
    expected = summary.get("target_source_sha256")
    if not isinstance(relative, str) or not isinstance(expected, str):
        return False
    try:
        target = artifact_source_target(company_conn, root, artifact_link_id)
        declared_root = summary.get("target_source_root")
        if source != Path(root).resolve() and declared_root != str(source):
            return False
        if declared_root is not None and declared_root != str(source):
            return False
        if relative != str(target.relative_to(source)):
            return False
        return project_tree_sha256(target) == expected
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _current_required_test(harness_conn: sqlite3.Connection, root: Path,
                           task_id: int, command: str) -> bool:
    if not isinstance(command, str) or not command.strip():
        return False
    source = task_source_root(harness_conn, root, task_id)
    row = harness_conn.execute(
        "SELECT result FROM runs WHERE task_id=? AND kind='test' "
        "AND command=? AND fingerprint=? ORDER BY id DESC LIMIT 1",
        (task_id, command, fingerprint.worktree_fingerprint(
            source, project_source=source != Path(root).resolve()))).fetchone()
    return row is not None and row["result"] == "pass"


def _rendered_frontend_review_current(conn, harness_conn, root, frontend,
                                      name, harness_gate) -> bool:
    """Reuse Phase 2 judgments only across a proven exact rendered lineage.

    This does not create a Review or change its target. All current browser
    predicates, including the separate image perspectives, must still pass.
    CODE/SECURITY judgments and other artifact kinds never use this bridge.
    """
    if (name not in {"VISUAL", "UX", "RESPONSIVE", "ACCESSIBILITY"} or
            frontend["logical_kind"] != "FRONTEND_IMPLEMENTATION"):
        return False
    from company.browser_quality import browser_report, quality_delivery_reasons
    from company.delivery_spine import artifact_link
    try:
        project_id = frontend["project_id"]
        current = conn.execute(
            "SELECT link_id FROM project_artifact_links WHERE project_id=? "
            "AND logical_kind=? ORDER BY version DESC LIMIT 1",
            (project_id, frontend["logical_kind"])).fetchone()
        browser = conn.execute(
            "SELECT link_id FROM project_artifact_links WHERE project_id=? "
            "AND logical_kind='BrowserQAReport' ORDER BY version DESC LIMIT 1",
            (project_id,)).fetchone()
        if (not current or current[0] != frontend["link_id"] or not browser or
                not frontend["project_source_fingerprint"]):
            return False
        # Revalidate the exact frontend bytes, claim and source, not its label.
        checked = artifact_link(conn, root, frontend["link_id"],
                                require_current_source=True)
        report = browser_report(conn, root, browser[0], require_current_source=True)
        if (name not in report["plan"]["required_dimensions"] or
                report["link"]["project_id"] != project_id or
                report["evidence"]["app_source_fingerprint"] !=
                checked["project_source_fingerprint"]):
            return False
        engineering = artifact_link(conn, root,
            report["payload"]["implementation_link_id"], require_current_source=True)
        if (engineering["project_id"] != project_id or
                engineering["logical_kind"] != "EngineeringResult" or
                engineering["project_source_fingerprint"] !=
                checked["project_source_fingerprint"]):
            return False
        latest = conn.execute(
            "SELECT link_id FROM project_artifact_links WHERE project_id=? "
            "AND logical_kind=? ORDER BY version DESC LIMIT 1",
            (project_id, engineering["logical_kind"])).fetchone()
        row = conn.execute("SELECT payload FROM artifacts WHERE project_id=? "
                           "AND artifact_id=?",
                           (project_id, engineering["artifact_id"])).fetchone()
        work = conn.execute("SELECT artifact_refs_json FROM project_work_requests "
                            "WHERE task_id=?", (engineering["producer_task_id"],)).fetchone()
        if (not latest or latest[0] != engineering["link_id"] or not row or not work or
                checked["artifact_id"] not in json.loads(row[0]).get("source_artifacts", []) or
                checked["link_id"] not in json.loads(work[0])):
            return False
        for linked in (checked, engineering, report["link"]):
            task = harness_conn.execute("SELECT status FROM tasks WHERE id=?",
                                        (linked["producer_task_id"],)).fetchone()
            if (not task or task[0] != "COMPLETED" or not harness_gate.evaluate(
                    harness_conn, linked["producer_task_id"], Path(root)).ok):
                return False
        return not quality_delivery_reasons(conn, harness_conn, root, project_id)
    except (OSError, ValueError, TypeError, KeyError, IndexError, sqlite3.Error):
        return False


def engineering_quality_reasons(conn: sqlite3.Connection, harness_conn: sqlite3.Connection,
                                root: Path, project_id: int, *, harness_gate,
                                review_current) -> list[str]:
    """No second Gate: return reasons for the existing atomic transition Gate."""
    reasons = []
    work = conn.execute(
        "SELECT task_id FROM project_work_requests WHERE project_id=?",
        (project_id,)).fetchall()
    for entry in work:
        task_id = int(entry["task_id"])
        task = harness_conn.execute(
            "SELECT validation_requirements FROM tasks WHERE id=?", (task_id,)).fetchone()
        if task is None:
            continue  # existing delivery predicate reports missing Task
        try:
            validation = json.loads(task["validation_requirements"])
        except (ValueError, TypeError):
            reasons.append(f"ENGINEERING_QUALITY_CONTRACT_INVALID: Task #{task_id}")
            continue
        contract = validation.get("engineering_quality")
        if not isinstance(contract, dict):
            continue  # historical Tasks remain legacy/unset
        latest = _latest_artifact(conn, project_id, task_id)
        if latest is None:
            # A newer Artifact may supersede this Producer. The active
            # replacement must carry its own inherited quality contract.
            old = conn.execute("SELECT DISTINCT logical_kind FROM project_artifact_links "
                               "WHERE project_id=? AND producer_task_id=?",
                               (project_id, task_id)).fetchall()
            if not old:
                reasons.append(f"ENGINEERING_ARTIFACT_MISSING: Task #{task_id}")
            else:
                for item in old:
                    successor = conn.execute(
                        "SELECT producer_task_id FROM project_artifact_links "
                        "WHERE project_id=? AND logical_kind=? "
                        "ORDER BY version DESC LIMIT 1",
                        (project_id, item["logical_kind"])).fetchone()
                    row = harness_conn.execute(
                        "SELECT validation_requirements FROM tasks WHERE id=?",
                        (successor["producer_task_id"],)).fetchone() if successor else None
                    try:
                        successor_contract = json.loads(row[0]).get(
                            "engineering_quality") if row else None
                    except (ValueError, TypeError):
                        successor_contract = None
                    if (not isinstance(successor_contract, dict)
                            or not set(contract.get("required_checks") or []) <= set(
                                successor_contract.get("required_checks") or [])
                            or not set(contract.get("required_perspectives") or []) <= set(
                                successor_contract.get("required_perspectives") or [])
                            or not set(contract.get("required_security_tools") or []) <= set(
                                successor_contract.get("required_security_tools") or [])):
                        reasons.append(f"ENGINEERING_QUALITY_NOT_INHERITED: Task #{task_id} "
                                       f"{item['logical_kind']}")
            continue
        sha = latest["artifact_sha256"]
        link_id = latest["link_id"]
        checks = contract.get("required_checks") or []
        profile = contract.get("stack_profile")
        if "tests" in checks and not _current_required_test(
                harness_conn, root, task_id, validation.get("test_command")):
            reasons.append(f"REQUIRED_TEST_MISSING_OR_FAILED: Task #{task_id}")
        if "conventions" in checks and not _current_check(
                conn, harness_conn, root, task_id, "conventions", link_id, sha,
                profile):
            reasons.append(f"CONVENTION_CHECK_MISSING_OR_FAILED: Task #{task_id}")
        if "security" in checks:
            tools = contract.get("required_security_tools") or []
            if not tools:
                reasons.append(f"SECURITY_PROFILE_MISSING: Task #{task_id}")
            for tool in tools:
                if not _current_check(conn, harness_conn, root, task_id,
                                      f"security:{tool}", link_id, sha, profile):
                    reasons.append(f"SECURITY_CHECK_MISSING_OR_FAILED: Task #{task_id} {tool}")
        perspectives = contract.get("required_perspectives") or []
        for name in perspectives:
            reviews = conn.execute(
                "SELECT r.review_task_id FROM project_artifact_reviews r "
                "WHERE r.link_id=?", (latest["link_id"],)).fetchall()
            eligible = False
            for review in reviews:
                review_task = harness_conn.execute(
                    "SELECT validation_requirements FROM tasks WHERE id=?",
                    (review["review_task_id"],)).fetchone()
                try:
                    review_validation = json.loads(review_task[0]) if review_task else {}
                except (ValueError, TypeError):
                    continue
                perspective = review_validation.get("engineering_review_perspective") or {}
                if (perspective.get("name") == name and perspective.get("version") == 1
                        and review_current(conn, harness_conn, harness_gate, root,
                                           review["review_task_id"], latest["link_id"])):
                    eligible = True
                    break
            if not eligible:
                eligible = _rendered_frontend_review_current(
                    conn, harness_conn, root, latest, name, harness_gate)
            if not eligible:
                reasons.append(f"REVIEW_PERSPECTIVE_MISSING: Task #{task_id} {name}")
    return reasons
