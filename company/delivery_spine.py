"""Project intake and explicit links to existing Harness work.

Company owns the immutable project request and project identity. Harness owns
the Goal and Tasks. These links are an index, not another Task lifecycle.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import uuid
from pathlib import Path

from registry.models import CAPABILITIES

from . import db
from .adapters.engineering import harness_tasks as tasks
from .adapters.engineering import harness_durable as durable


class DeliverySpineError(ValueError):
    pass


REQUEST_FIELDS = (
    "original_request", "business_goal", "target_users", "scope",
    "constraints", "references", "quality_expectations",
    "delivery_expectations", "project_acceptance_criteria",
    "required_artifacts",
)
LIST_FIELDS = frozenset(REQUEST_FIELDS) - {"original_request", "business_goal"}


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"))


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _canonical_runs_dir(source: Path) -> Path:
    """Read-only authority for the existing LEGACY Supervisor storage layout.

    Match workspace.open_workspace's path contract without delegating a
    provenance decision to that nonprotected convenience function. The
    source is resolved from canonical Task/Project binding by the caller;
    SUPERVISOR_HOME remains the existing operator/test configuration.
    This does not create directories or accept a Provider-supplied root.
    """
    source = Path(source).resolve()
    state_home = Path(os.environ["SUPERVISOR_HOME"]) if os.environ.get("SUPERVISOR_HOME") else Path.home() / ".supervisor"
    identity = hashlib.sha256(str(source).encode("utf-8")).hexdigest()[:12]
    return (state_home / "projects" / f"{source.name}-{identity}" / "runs").resolve()


def validate_request(raw: dict) -> dict:
    """Freeze the client's words and project-level success contract."""
    optional = {"required_quality_dimensions"}
    if (not isinstance(raw, dict) or
            not set(REQUEST_FIELDS) <= set(raw) or
            set(raw) - set(REQUEST_FIELDS) - optional):
        raise DeliverySpineError("project request fields do not match contract")
    result = {}
    for key in REQUEST_FIELDS:
        value = raw[key]
        if key in LIST_FIELDS:
            if not isinstance(value, list) or len(value) > 100 or not all(
                isinstance(item, str) and item.strip() and len(item) <= 500
                for item in value
            ):
                raise DeliverySpineError(f"invalid project request field: {key}")
            if key in {"target_users", "scope", "project_acceptance_criteria",
                       "required_artifacts"} and not value:
                raise DeliverySpineError(f"project request requires {key}")
            result[key] = [item.strip() for item in value]
            if len(set(result[key])) != len(result[key]):
                raise DeliverySpineError(f"duplicate project request field: {key}")
        elif not isinstance(value, str) or not value.strip() or len(value) > 20000:
            raise DeliverySpineError(f"invalid project request field: {key}")
        else:
            # Do not normalize original_request: it is the exact client input.
            result[key] = value if key == "original_request" else value.strip()
    dimensions = raw.get("required_quality_dimensions", [])
    if (not isinstance(dimensions, list) or
            not all(isinstance(item, str) for item in dimensions) or
            len(set(dimensions)) != len(dimensions)):
        raise DeliverySpineError("invalid required quality dimensions")
    from .browser_quality import DIMENSIONS
    if not set(dimensions) <= DIMENSIONS:
        raise DeliverySpineError("unknown required quality dimension")
    result["required_quality_dimensions"] = list(dimensions)
    return result


def store_project_request(conn: sqlite3.Connection, project_id: int,
                          raw: dict) -> str:
    """Called inside Orchestrator.create_project's existing transaction."""
    contract = validate_request(raw)
    request_id = "pwr_" + uuid.uuid4().hex
    conn.execute(
        "INSERT INTO project_requests(project_id,request_id,planning_contract_version,"
        "original_request,request_sha256,contract_json,created_at)"
        " VALUES(?,?,?,?,?,?,?)",
        (project_id, request_id, 2, contract["original_request"],
         _digest(contract["original_request"]), _json(contract), db.now()),
    )
    conn.execute("UPDATE projects SET si_delivery=1 WHERE id=?", (project_id,))
    return request_id


def project_request(conn: sqlite3.Connection, project_id: int) -> dict:
    row = conn.execute(
        "SELECT * FROM project_requests WHERE project_id=?", (project_id,)
    ).fetchone()
    if row is None:
        raise DeliverySpineError(f"project #{project_id} has no SI request")
    contract = json.loads(row["contract_json"])
    if (contract.get("original_request") != row["original_request"] or
            _digest(row["original_request"]) != row["request_sha256"]):
        raise DeliverySpineError("project request integrity mismatch")
    return {"project_id": project_id, "request_id": row["request_id"],
            "contract": contract}


def create_project(conn: sqlite3.Connection, name: str, raw: dict) -> int:
    from .orchestrator import Orchestrator
    return Orchestrator(conn).create_project(name, project_request=raw)


def bind_goal(conn: sqlite3.Connection, harness_conn: sqlite3.Connection,
              project_id: int, goal_id: int) -> None:
    project_request(conn, project_id)
    goal = harness_conn.execute("SELECT id FROM goals WHERE id=?", (goal_id,)).fetchone()
    if goal is None:
        raise DeliverySpineError(f"unknown Harness Goal #{goal_id}")
    owner = conn.execute("SELECT project_id FROM project_goals WHERE goal_id=?",
                         (goal_id,)).fetchone()
    if owner is not None and owner["project_id"] != project_id:
        raise DeliverySpineError("cross-project Goal binding")
    conn.execute("INSERT OR IGNORE INTO project_goals(goal_id,project_id,created_at)"
                 " VALUES(?,?,?)", (goal_id, project_id, db.now()))
    conn.commit()


def create_goal(conn: sqlite3.Connection, harness_conn: sqlite3.Connection,
                project_id: int, title: str) -> int:
    """Create one canonical Harness Goal, then explicitly index its owner."""
    project_request(conn, project_id)
    goal_id = tasks.create_goal(harness_conn, title)
    bind_goal(conn, harness_conn, project_id, goal_id)
    return goal_id


def plan_project(conn: sqlite3.Connection, harness_conn: sqlite3.Connection,
                 root: Path, project_id: int, steps: list[dict]) -> dict:
    """Apply a bounded PM-authored plan using existing Goal/Task primitives.

    A plan is data, not another scheduler. All structure and coverage are
    validated before the first Task is created. Retry of a partially applied
    plan remains visible as incomplete work; it is never called delivered.
    """
    request = project_request(conn, project_id)
    if not isinstance(steps, list) or not 1 <= len(steps) <= 30:
        raise DeliverySpineError("PM plan must contain 1–30 work steps")
    refs = set()
    covered = set()
    for step in steps:
        expected = {
            "ref", "objective", "required_capability", "expected_artifact_kind",
            "acceptance_criteria", "depends_on", "covers_project_criteria",
        }
        if (not isinstance(step, dict) or not expected <= set(step)
                or set(step) - expected - {"validation_commands", "quality_level",
                                         "quality_paths", "stack_profile"}):
            raise DeliverySpineError("PM step fields do not match contract")
        ref = step["ref"]
        if not isinstance(ref, str) or not ref.strip() or ref in refs:
            raise DeliverySpineError("PM step reference is empty or duplicate")
        if step["required_capability"] not in CAPABILITIES:
            raise DeliverySpineError("PM step requires unknown capability")
        if step["required_capability"].startswith(("frontend.", "backend.",
                                                    "architecture.")) and \
                step.get("quality_level", "AUTO") is None:
            raise DeliverySpineError("engineering PM step cannot omit quality level")
        if (not isinstance(step["objective"], str) or not step["objective"].strip()
                or not isinstance(step["expected_artifact_kind"], str)
                or not step["expected_artifact_kind"].strip()):
            raise DeliverySpineError("PM step objective/artifact is missing")
        if (not isinstance(step["acceptance_criteria"], list)
                or not step["acceptance_criteria"]
                or not all(isinstance(item, str) and item.strip()
                           for item in step["acceptance_criteria"])):
            raise DeliverySpineError("PM step acceptance criteria missing")
        dependencies = step["depends_on"]
        if not isinstance(dependencies, list) or not set(dependencies) <= refs:
            raise DeliverySpineError("PM dependency must name an earlier step")
        criteria = step["covers_project_criteria"]
        if (not isinstance(criteria, list) or not set(criteria) <= set(
                request["contract"]["project_acceptance_criteria"])):
            raise DeliverySpineError("PM step coverage does not match Project")
        covered.update(criteria)
        refs.add(ref)
    if covered != set(request["contract"]["project_acceptance_criteria"]):
        raise DeliverySpineError("PM plan leaves Project acceptance criteria uncovered")
    existing = conn.execute("SELECT goal_id FROM project_goals WHERE project_id=?",
                            (project_id,)).fetchall()
    if existing:
        raise DeliverySpineError("Project already has planned work; inspect before retry")
    goal_id = create_goal(conn, harness_conn, project_id,
                          f"[project #{project_id}] {request['contract']['business_goal']}")
    task_by_ref = {}
    for step in steps:
        capability = step["required_capability"]
        engineering = capability.startswith(("frontend.", "backend.",
                                             "architecture."))
        profile = step.get("stack_profile") or (
            "react-ts" if capability.startswith("frontend.") else
            "spring-java" if capability.startswith("backend.") else None)
        task_by_ref[step["ref"]] = request_work(
            conn, harness_conn, root, project_id=project_id, goal_id=goal_id,
            objective=step["objective"],
            acceptance_criteria=step["acceptance_criteria"],
            required_capability=step["required_capability"],
            expected_artifact_kind=step["expected_artifact_kind"],
            depends_on=[task_by_ref[ref] for ref in step["depends_on"]],
            covers_project_criteria=step["covers_project_criteria"],
            validation_commands=step.get("validation_commands"),
            quality_level=step.get("quality_level", "AUTO" if engineering else None),
            quality_paths=tuple(step.get("quality_paths") or ()),
            stack_profile=profile if engineering else step.get("stack_profile"),
        )
    tasks.refresh_ready(harness_conn, goal_id)
    return {"project_id": project_id, "goal_id": goal_id,
            "tasks": task_by_ref}


def _work_row(conn: sqlite3.Connection, task_id: int):
    return conn.execute("SELECT * FROM project_work_requests WHERE task_id=?",
                        (task_id,)).fetchone()


def _assignment(root: Path, task_id: int, assignment_id: str) -> dict:
    matches = [item for item in durable.list_runtime_assignments(root=root)
               if item["assignment_id"] == assignment_id]
    if len(matches) != 1 or int(matches[0]["task_id"]) != task_id or \
            matches[0]["lifecycle"] != durable.RUNTIME_ACTIVE:
        raise DeliverySpineError("requester lacks a current RuntimeAssignment")
    return matches[0]


def _completed_product_rework_requester(
    conn: sqlite3.Connection, harness_conn: sqlite3.Connection, root: Path,
    *, project_id: int, requester_task_id: int, assignment_id: str,
    finding_id: int, affected_link_id: str,
) -> dict:
    """Permit an ended Reviewer only for its exact governed Product FAIL.

    Findings are projected after the Review execution ends, so requiring a
    live Reviewer assignment here makes the real Finding -> Rework path
    impossible. This does not relax ordinary Agent-to-Agent requests.
    """
    matches = [item for item in durable.list_runtime_assignments(root=root)
               if item.get("assignment_id") == assignment_id]
    if (len(matches) != 1 or matches[0].get("task_id") != requester_task_id
            or matches[0].get("lifecycle") != durable.RUNTIME_ENDED
            or str(matches[0].get("role") or "").upper() != "INTERNAL_REVIEWER"):
        raise DeliverySpineError("requester lacks an exact completed Review assignment")
    assignment = matches[0]
    work = _work_row(conn, requester_task_id)
    review_task = harness_conn.execute(
        "SELECT * FROM tasks WHERE id=?", (requester_task_id,)).fetchone()
    finding = harness_conn.execute(
        "SELECT * FROM findings WHERE id=?", (finding_id,)).fetchone()
    link = artifact_link(conn, root, affected_link_id)
    if (work is None or work["project_id"] != project_id or
            work["required_capability"] != "quality.review" or
            review_task is None or review_task["status"] != "COMPLETED" or
            finding is None or finding["resolved"] or
            finding["task_id"] != link["producer_task_id"] or
            link["project_id"] != project_id or
            _kind(link["logical_kind"]) != _kind("PRODUCT_SPEC")):
        raise DeliverySpineError("completed Review is not the Finding's source")
    try:
        evidence = json.loads(finding["evidence"])
    except (TypeError, ValueError):
        raise DeliverySpineError("Finding lacks exact Review evidence") from None
    if (not isinstance(evidence, dict) or
            evidence.get("kind") != "PRODUCT_REVIEW_FAIL" or
            evidence.get("review_task_id") != requester_task_id or
            evidence.get("link_id") != affected_link_id or
            evidence.get("artifact_sha256") != link["artifact_sha256"] or
            evidence.get("detail") != finding["detail"]):
        raise DeliverySpineError("Finding differs from completed Review")
    # The Finding was accepted while the Review was current. A later Company
    # maintenance edit can stale that Review for Gate PASS purposes, but must
    # not erase the historical FAIL or prevent correction of its exact Plan.
    from .adapters.engineering import harness_read_only_results as read_only_results
    rows = harness_conn.execute(
        "SELECT * FROM task_results WHERE task_id=?", (requester_task_id,)
    ).fetchall()
    if len(rows) != 1:
        raise DeliverySpineError("completed Review has no unique TaskResult")
    try:
        package = json.loads(rows[0]["fact_package_json"])
        result = json.loads(rows[0]["result_payload_json"])
        review = json.loads(rows[0]["review_payload_json"])
        read_only_results.validate_payloads(package, result, review)
        intact = (read_only_results.digest({"package": package, "result": result,
                                            "review": review}) ==
                  rows[0]["artifact_hash"])
    except (ValueError, TypeError, KeyError, read_only_results.ResultRejected):
        intact = False
    if (not intact or package.get("facts", {}).get("product_review", {}).get(
            "binding") != {"kind": "PRODUCT_SPEC", "project_id": project_id,
                           "target_link_id": affected_link_id,
                           "target_artifact_sha256": link["artifact_sha256"]} or
            review.get("product_verdict") != "FAIL" or
            finding["detail"] not in review.get("product_findings", [])):
        raise DeliverySpineError("stored governed Product FAIL differs from Finding")
    from registry.store import Store
    manifest = Store().get(assignment["agent_manifest_id"])
    if manifest is None or not manifest.covers("quality.review"):
        raise DeliverySpineError("completed Reviewer capability is invalid")
    return assignment


def _completed_supervisor_rework_requester(
    conn: sqlite3.Connection, harness_conn: sqlite3.Connection, root: Path,
    *, project_id: int, requester_task_id: int, assignment_id: str,
    finding_id: int, affected_link_id: str,
) -> dict:
    """Reuse an ended in-run Reviewer only for its exact failed input Artifact.

    Supervisor ends the RuntimeAssignment before Company can create the
    Finding/Rework Task.  An arbitrary ended assignment is not authority:
    the immutable handoff, telemetry hash, reviewed artifact and declared
    Project input must all still match the canonical Finding.
    """
    finding = harness_conn.execute(
        "SELECT * FROM findings WHERE id=?", (finding_id,)).fetchone()
    work = _work_row(conn, requester_task_id)
    link = artifact_link(conn, root, affected_link_id)
    if (finding is None or finding["resolved"] or work is None or
            work["project_id"] != project_id or link["project_id"] != project_id or
            finding["task_id"] != link["producer_task_id"] or
            affected_link_id not in json.loads(work["artifact_refs_json"])):
        raise DeliverySpineError("Supervisor Finding is not bound to the Project input")
    try:
        evidence = json.loads(finding["evidence"])
        path = Path(evidence["handoff_path"]).resolve(strict=True)
        expected_path = path.with_name(path.name.replace("-handoff.json", ".json"))
        telemetry = json.loads(expected_path.read_text(encoding="utf-8"))
        raw = path.read_bytes()
        handoff = json.loads(raw)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise DeliverySpineError("Supervisor Review evidence is unreadable") from exc
    if (not isinstance(evidence, dict) or evidence.get("kind") !=
            "SUPERVISOR_REVIEW_FAIL" or
            evidence.get("affected_link_id") != affected_link_id or
            not path.name.endswith("-handoff.json") or
            telemetry.get("run_id") != evidence.get("run_id") or
            telemetry.get("task_id") != requester_task_id or
            telemetry.get("handoff_sha256") != hashlib.sha256(raw).hexdigest() or
            evidence.get("handoff_sha256") != telemetry.get("handoff_sha256")):
        raise DeliverySpineError("Supervisor Review evidence differs from Finding")
    claim = harness_conn.execute(
        "SELECT task_id,execution_unit_id FROM execution_claims WHERE claim_id=?",
        (telemetry.get("claim_id"),)).fetchone()
    if (claim is None or claim["task_id"] != requester_task_id or
            not telemetry.get("execution_unit_id") or
            claim["execution_unit_id"] != telemetry["execution_unit_id"]):
        raise DeliverySpineError("Supervisor Review has no canonical execution claim")
    reviews = [item for item in handoff.get("artifacts", [])
               if isinstance(item, dict) and item.get("kind") == "CodeReview" and
               item.get("artifact_id") == evidence.get("review_artifact_id")]
    if len(reviews) != 1:
        raise DeliverySpineError("exact failed Supervisor Review is absent")
    review = reviews[0]["body"]
    execution = review.get("_execution") or {}
    binding = execution.get("runtime_assignment") or {}
    if (binding.get("assignment_id") != assignment_id or
            evidence.get("review_assignment_id") != assignment_id or
            binding.get("task_id") != requester_task_id or
            binding.get("run_id") != evidence.get("run_id") or
            not any(isinstance(item, dict) and
                    item.get("summary") == evidence.get("summary") and
                    finding["detail"] == item.get("summary", "") + ": " +
                    item.get("detail", "") and
                    item.get("severity") in {"major", "blocker"} and
                    _kind(item.get("against", "")) == _kind(link["logical_kind"])
                    for item in review.get("findings", []))):
        raise DeliverySpineError("Supervisor Review did not make this Finding")
    produced = [item for item in handoff.get("artifacts", [])
                if isinstance(item, dict) and
                item.get("artifact_id") == review.get("reviewed_artifact_id")]
    if len(produced) != 1 or hashlib.sha256(_json(produced[0]).encode("utf-8")).hexdigest() != \
            review.get("reviewed_artifact_sha256"):
        raise DeliverySpineError("Supervisor Review target is not exact")
    matches = [item for item in durable.list_runtime_assignments(root=root)
               if item.get("assignment_id") == assignment_id]
    if (len(matches) != 1 or matches[0].get("task_id") != requester_task_id or
            matches[0].get("run_id") != evidence.get("run_id") or
            matches[0].get("lifecycle") != durable.RUNTIME_ENDED or
            matches[0].get("terminal_status") != "COMPLETED" or
            matches[0].get("role") != "INTERNAL_REVIEWER" or
            matches[0].get("provider_failure")):
        raise DeliverySpineError("Supervisor Reviewer assignment is ineligible")
    from registry.store import Store
    manifest = Store().get(matches[0]["agent_manifest_id"])
    if manifest is None or not manifest.covers("quality.review"):
        raise DeliverySpineError("Supervisor Reviewer capability is invalid")
    return matches[0]


def _completed_artifact_rework_requester(
    conn: sqlite3.Connection, harness_conn: sqlite3.Connection, root: Path,
    *, project_id: int, requester_task_id: int, assignment_id: str,
    finding_id: int, affected_link_id: str,
) -> dict:
    """An ended governed Reviewer may request only its exact Artifact FAIL."""
    finding = harness_conn.execute(
        "SELECT * FROM findings WHERE id=?", (finding_id,)).fetchone()
    work = _work_row(conn, requester_task_id)
    link = artifact_link(conn, root, affected_link_id)
    if (finding is None or finding["resolved"] or work is None or
            work["project_id"] != project_id or link["project_id"] != project_id or
            finding["task_id"] != link["producer_task_id"] or
            affected_link_id not in json.loads(work["artifact_refs_json"])):
        raise DeliverySpineError("Artifact Finding is not bound to the reviewed input")
    try:
        evidence = json.loads(finding["evidence"])
    except (TypeError, ValueError):
        raise DeliverySpineError("Artifact Finding evidence is invalid")
    if (evidence != {"kind": "ARTIFACT_REVIEW_FAIL", "link_id": affected_link_id,
                     "review_task_id": requester_task_id,
                     "artifact_sha256": link["artifact_sha256"],
                     "detail": finding["detail"]}):
        raise DeliverySpineError("Artifact Finding differs from exact Review")
    from .adapters.engineering import harness_read_only_results as read_only_results
    rows = harness_conn.execute(
        "SELECT * FROM task_results WHERE task_id=?", (requester_task_id,)
    ).fetchall()
    if len(rows) != 1:
        raise DeliverySpineError("completed Artifact Review has no unique TaskResult")
    try:
        package = json.loads(rows[0]["fact_package_json"])
        result = json.loads(rows[0]["result_payload_json"])
        review = json.loads(rows[0]["review_payload_json"])
        read_only_results.validate_payloads(package, result, review)
        intact = (read_only_results.digest({"package": package, "result": result,
                                            "review": review}) ==
                  rows[0]["artifact_hash"])
    except (ValueError, TypeError, KeyError, read_only_results.ResultRejected):
        intact = False
    if (not intact or package.get("facts", {}).get("artifact_review", {}).get(
            "binding") != {"project_id": project_id,
                           "target_link_id": affected_link_id,
                           "target_artifact_sha256": link["artifact_sha256"],
                           "artifact_id": link["artifact_id"],
                           "logical_kind": link["logical_kind"],
                           "version": link["version"]} or
            review.get("artifact_verdict") != "FAIL" or
            finding["detail"] not in review.get("artifact_findings", [])):
        raise DeliverySpineError("stored governed Artifact FAIL differs from Finding")
    matches = [item for item in durable.list_runtime_assignments(root=root)
               if item.get("assignment_id") == assignment_id]
    reviewer_binding = (review.get("_execution") or {}).get("runtime_assignment") or {}
    if (len(matches) != 1 or matches[0].get("task_id") != requester_task_id or
            str(matches[0].get("role") or "").upper() != "INTERNAL_REVIEWER" or
            matches[0].get("lifecycle") != durable.RUNTIME_ENDED or
            matches[0].get("provider_failure") or
            reviewer_binding.get("assignment_id") != assignment_id or
            reviewer_binding.get("provider_session_ref") !=
            matches[0].get("provider_session_ref") or
            reviewer_binding.get("run_id") != matches[0].get("run_id")):
        raise DeliverySpineError("Artifact Reviewer assignment is ineligible")
    from registry.store import Store
    manifest = Store().get(matches[0]["agent_manifest_id"])
    if manifest is None or not manifest.covers("quality.review"):
        raise DeliverySpineError("Artifact Reviewer capability is invalid")
    return matches[0]


def _completed_browser_rework_requester(
    conn: sqlite3.Connection, harness_conn: sqlite3.Connection, root: Path,
    *, project_id: int, requester_task_id: int, assignment_id: str,
    finding_id: int, affected_link_id: str,
) -> dict:
    """Use an ended, exact-target governed image FAIL to request UI rework."""
    from .browser_quality import record_failed_browser_review

    finding = harness_conn.execute(
        "SELECT * FROM findings WHERE id=?", (finding_id,)).fetchone()
    work = _work_row(conn, requester_task_id)
    link = artifact_link(conn, root, affected_link_id,
                         require_current_source=True)
    if (finding is None or finding["resolved"] or
            finding["task_id"] != link["producer_task_id"] or
            work is None or work["project_id"] != project_id or
            work["required_capability"] != "quality.review"):
        raise DeliverySpineError("Browser Finding is not bound to UI producer")
    try:
        evidence = json.loads(finding["evidence"])
        telemetry_path = Path(evidence["telemetry_path"]).resolve(strict=True)
        handoff_path = Path(evidence["handoff_path"]).resolve(strict=True)
        from .adapters.engineering import harness_source_root
        review_source = harness_source_root.for_task(
            harness_conn, Path(root), requester_task_id)
        runs = _canonical_runs_dir(review_source)
        if (not telemetry_path.is_relative_to(runs) or
                not handoff_path.is_relative_to(runs) or
                telemetry_path.with_name(telemetry_path.stem + "-handoff.json") !=
                handoff_path):
            raise DeliverySpineError("Browser Review path is outside Supervisor runs")
        handoff = json.loads(handoff_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise DeliverySpineError("Browser Review evidence is unreadable") from exc
    if (evidence.get("kind") != "BROWSER_REVIEW_FAIL" or
            evidence.get("review_task_id") != requester_task_id or
            evidence.get("responsible_link_id") != affected_link_id or
            evidence.get("reason") != finding["detail"] or
            evidence.get("report_link_id") not in
            json.loads(work["artifact_refs_json"])):
        raise DeliverySpineError("Browser Review differs from Finding")
    # Re-run the existing exact image/telemetry/RuntimeAssignment verifier;
    # it is idempotent for this already-recorded Finding.
    if finding_id not in record_failed_browser_review(
            harness_conn, root, task_id=requester_task_id,
            telemetry_path=telemetry_path, handoff_path=handoff_path):
        raise DeliverySpineError("Browser Finding lacks governed FAIL evidence")
    reviews = [item for item in handoff.get("artifacts", [])
               if isinstance(item, dict) and item.get("kind") == "ResultReview"]
    if len(reviews) != 1:
        raise DeliverySpineError("Browser Review result is ambiguous")
    binding = (reviews[0].get("body", {}).get("_execution") or {}).get(
        "runtime_assignment") or {}
    matches = [item for item in durable.list_runtime_assignments(root=root)
               if item.get("assignment_id") == assignment_id]
    if (binding.get("assignment_id") != assignment_id or len(matches) != 1 or
            matches[0].get("task_id") != requester_task_id or
            matches[0].get("run_id") != evidence.get("supervisor_run_id") or
            matches[0].get("lifecycle") != durable.RUNTIME_ENDED or
            matches[0].get("terminal_status") != "COMPLETED" or
            str(matches[0].get("role") or "").upper() != "INTERNAL_REVIEWER" or
            matches[0].get("provider_failure")):
        raise DeliverySpineError("Browser Reviewer assignment is ineligible")
    from registry.store import Store
    manifest = Store().get(matches[0]["agent_manifest_id"])
    if manifest is None or not manifest.covers("quality.review"):
        raise DeliverySpineError("Browser Reviewer capability is invalid")
    return matches[0]


def request_work(
    conn: sqlite3.Connection, harness_conn: sqlite3.Connection, root: Path,
    *, project_id: int, goal_id: int, objective: str,
    acceptance_criteria: list[str], required_capability: str,
    expected_artifact_kind: str, parent_task_id: int | None = None,
    requester_assignment_id: str | None = None,
    artifact_refs: list[str] | None = None, priority: int = 3,
    depends_on: list[int] | None = None,
    covers_project_criteria: list[str] | None = None,
    required_for_delivery: bool = True,
    validation_commands: dict[str, str] | None = None,
    rework_finding_id: int | None = None,
    supersedes_task_id: int | None = None,
    quality_dimension: str | None = None,
    quality_level: str | None = None,
    quality_paths: tuple[str, ...] = (),
    stack_profile: str | None = None,
    review_perspective: str | None = None,
    read_only_artifact_review: bool = False,
) -> int:
    """Create a canonical Task; this table only records its project handoff."""
    from . import contracts
    request = project_request(conn, project_id)
    owner = conn.execute("SELECT project_id FROM project_goals WHERE goal_id=?",
                         (goal_id,)).fetchone()
    if owner is None or owner["project_id"] != project_id:
        raise DeliverySpineError("Goal is not bound to this Project")
    if required_capability not in CAPABILITIES:
        raise DeliverySpineError("unknown required capability")
    if not isinstance(expected_artifact_kind, str) or not expected_artifact_kind.strip():
        raise DeliverySpineError("expected artifact kind is required")
    if read_only_artifact_review and expected_artifact_kind != "ARTIFACT_REVIEW_REPORT":
        raise DeliverySpineError("Artifact report mode requires an Artifact Review")
    if artifact_refs is None:
        artifact_refs = []
    if not isinstance(artifact_refs, list) or not all(
            isinstance(ref, str) and ref.strip() for ref in artifact_refs):
        raise DeliverySpineError("invalid upstream artifact references")
    for ref in artifact_refs:
        linked = artifact_link(conn, Path(root), ref)
        if linked["project_id"] != project_id:
            raise DeliverySpineError("cross-project Artifact handoff")
    if depends_on is None:
        depends_on = []
    if covers_project_criteria is None:
        covers_project_criteria = []
    if (not isinstance(covers_project_criteria, list) or
            not set(covers_project_criteria) <= set(
                request["contract"]["project_acceptance_criteria"])):
        raise DeliverySpineError("Task coverage is outside Project acceptance criteria")
    if not isinstance(depends_on, list) or len(set(depends_on)) != len(depends_on):
        raise DeliverySpineError("invalid Task dependencies")
    if validation_commands is not None and (
            not isinstance(validation_commands, dict)
            or not set(validation_commands) <= {
                "build_command", "test_command", "regression_command"}
            or any(not isinstance(value, str) or not value.strip()
                   for value in validation_commands.values())):
        raise DeliverySpineError("invalid Task validation commands")
    for dependency in depends_on:
        linked_task = _work_row(conn, dependency)
        if linked_task is None or linked_task["project_id"] != project_id:
            raise DeliverySpineError("cross-project Task dependency")
    if supersedes_task_id is not None:
        old = _work_row(conn, supersedes_task_id)
        old_task = harness_conn.execute(
            "SELECT * FROM tasks WHERE id=?", (supersedes_task_id,)).fetchone()
        finding = harness_conn.execute(
            "SELECT task_id,resolved FROM findings WHERE id=?",
            (rework_finding_id,)).fetchone() if rework_finding_id else None
        if (old is None or old["project_id"] != project_id or old_task is None
                or old_task["status"] not in {"BLOCKED", "FAILED"}
                or finding is None or finding["task_id"] != supersedes_task_id
                or finding["resolved"] or
                old["expected_artifact_kind"] != expected_artifact_kind
                or old["required_capability"] != required_capability
                or not old["required_for_delivery"] or not required_for_delivery
                or conn.execute(
                    "SELECT 1 FROM project_artifact_links WHERE project_id=?"
                    " AND producer_task_id=?", (project_id, supersedes_task_id)
                ).fetchone() is not None):
            raise DeliverySpineError("replacement needs an exact failed unadopted Project Task")
        old_refs = json.loads(old["artifact_refs_json"])
        changed_inputs = []
        if len(old_refs) != len(artifact_refs) or not old_refs:
            raise DeliverySpineError("replacement must preserve exact upstream inputs")
        for previous_ref, current_ref in zip(old_refs, artifact_refs):
            if previous_ref == current_ref:
                continue
            previous = artifact_link(conn, Path(root), previous_ref)
            current = artifact_link(conn, Path(root), current_ref)
            if (previous["logical_kind"] != current["logical_kind"] or
                    current["version"] <= previous["version"]):
                raise DeliverySpineError("replacement must consume the corrected upstream version")
            changed_inputs.append(current_ref)
        if len(changed_inputs) != 1:
            raise DeliverySpineError("replacement needs one exact corrected upstream input")
        if artifact_link(conn, Path(root), changed_inputs[0])["logical_kind"] != \
                "DESIGN_SPEC":
            raise DeliverySpineError("technical Design replacement must update DesignSpec")
        old_validation = tasks.validation(old_task)
        for command in ("build_command", "test_command", "regression_command"):
            required = old_validation.get(command)
            if required and (validation_commands or {}).get(command) != required:
                raise DeliverySpineError("replacement cannot weaken original verification")
        if not set(json.loads(old["covers_json"])) <= set(covers_project_criteria):
            raise DeliverySpineError("replacement cannot lose Project acceptance coverage")
        original_criteria = json.loads(old_task["acceptance_criteria"])
        binding_criteria = [item for item in original_criteria
                            if re.fullmatch(
                                r"Bind ProductSpec-[A-Za-z0-9]+ and "
                                r"DesignSpec-[A-Za-z0-9]+", item)]
        if (len(binding_criteria) != 1 or
                not (set(original_criteria) - set(binding_criteria)) <=
                set(acceptance_criteria)):
            raise DeliverySpineError("replacement cannot drop original acceptance criteria")
        product_inputs = [artifact_link(conn, Path(root), ref)
                          for ref in old_refs if ref not in changed_inputs
                          and artifact_link(conn, Path(root), ref)["logical_kind"] ==
                          "PRODUCT_SPEC"]
        criteria_text = "\n".join(acceptance_criteria)
        if (len(product_inputs) != 1 or
                product_inputs[0]["artifact_id"] not in criteria_text or
                changed_inputs[0] not in criteria_text):
            raise DeliverySpineError("replacement criteria must bind exact Product and Design")
        from .adapters.engineering import harness_gate
        reviews = conn.execute(
            "SELECT review_task_id FROM project_artifact_reviews WHERE link_id=?",
            (changed_inputs[0],)).fetchall()
        if not any(_review_current(conn, harness_conn, harness_gate, Path(root),
                                   item["review_task_id"], changed_inputs[0])
                   for item in reviews):
            raise DeliverySpineError("replacement input needs a current independent Review")
    rework_quality = None
    rework_origin_id = None
    if parent_task_id is None:
        if requester_assignment_id is not None:
            raise DeliverySpineError("root PM work cannot claim an Agent requester")
    else:
        parent = _work_row(conn, parent_task_id)
        if parent is None or parent["project_id"] != project_id:
            raise DeliverySpineError("requester Task belongs to another Project")
        if requester_assignment_id is None:
            raise DeliverySpineError("Agent request requires RuntimeAssignment")
        reviewer_rework = False
        try:
            assignment = _assignment(Path(root), parent_task_id,
                                     requester_assignment_id)
        except DeliverySpineError:
            if rework_finding_id is None or len(artifact_refs) != 1:
                raise
            finding = harness_conn.execute(
                "SELECT evidence FROM findings WHERE id=?",
                (rework_finding_id,)).fetchone()
            try:
                evidence_kind = json.loads(finding["evidence"]).get("kind")
            except (TypeError, ValueError, KeyError, AttributeError):
                evidence_kind = None
            if evidence_kind == "SUPERVISOR_REVIEW_FAIL":
                assignment = _completed_supervisor_rework_requester(
                    conn, harness_conn, Path(root), project_id=project_id,
                    requester_task_id=parent_task_id,
                    assignment_id=requester_assignment_id,
                    finding_id=rework_finding_id,
                    affected_link_id=artifact_refs[0])
                reviewer_rework = True
            elif evidence_kind == "ARTIFACT_REVIEW_FAIL":
                assignment = _completed_artifact_rework_requester(
                    conn, harness_conn, Path(root), project_id=project_id,
                    requester_task_id=parent_task_id,
                    assignment_id=requester_assignment_id,
                    finding_id=rework_finding_id,
                    affected_link_id=artifact_refs[0])
                reviewer_rework = True
            elif evidence_kind == "BROWSER_REVIEW_FAIL":
                assignment = _completed_browser_rework_requester(
                    conn, harness_conn, Path(root), project_id=project_id,
                    requester_task_id=parent_task_id,
                    assignment_id=requester_assignment_id,
                    finding_id=rework_finding_id,
                    affected_link_id=artifact_refs[0])
                reviewer_rework = True
            else:
                assignment = _completed_product_rework_requester(
                    conn, harness_conn, Path(root), project_id=project_id,
                    requester_task_id=parent_task_id,
                    assignment_id=requester_assignment_id,
                    finding_id=rework_finding_id,
                    affected_link_id=artifact_refs[0])
        # A RuntimeAssignment alone is not proof that its manifest was chosen
        # for the parent capability. Check the existing Registry declaration.
        from registry.store import Store
        manifest = Store().get(assignment["agent_manifest_id"])
        if manifest is None:
            raise DeliverySpineError("requester manifest is unavailable")
        requester_capability = ("quality.review" if reviewer_rework else
                                parent["required_capability"])
        if not manifest.covers(requester_capability):
            raise DeliverySpineError("requester is not assigned the parent capability")
        # A fresh Task ID prevents literal graph cycles; additionally refuse
        # the obvious A->B->A capability loop. Explicit rework is separate.
        rework_origin = None
        if rework_finding_id is not None:
            if len(artifact_refs) != 1:
                raise DeliverySpineError("rework cycle needs one affected Artifact")
            affected = artifact_link(conn, Path(root), artifact_refs[0])
            finding = harness_conn.execute(
                "SELECT task_id,resolved FROM findings WHERE id=?",
                (rework_finding_id,),
            ).fetchone()
            if (finding is None or finding["resolved"]
                    or finding["task_id"] != affected["producer_task_id"]
                    or affected["project_id"] != project_id):
                raise DeliverySpineError("rework cycle lacks an open exact Finding")
            rework_origin = int(affected["producer_task_id"])
            rework_origin_id = rework_origin
            origin_task = harness_conn.execute(
                "SELECT validation_requirements FROM tasks WHERE id=?",
                (rework_origin,)).fetchone()
            if origin_task is not None:
                rework_quality = json.loads(origin_task[0]).get("engineering_quality")
        ancestor = parent
        while ancestor is not None:
            if ancestor["required_capability"] == required_capability:
                if rework_origin != ancestor["task_id"]:
                    raise DeliverySpineError("recursive capability request cycle")
                rework_origin = None  # one canonical Finding closes one cycle only
            ancestor = (_work_row(conn, ancestor["parent_task_id"])
                        if ancestor["parent_task_id"] is not None else None)
        duplicate = conn.execute(
            "SELECT task_id FROM project_work_requests WHERE project_id=?"
            " AND parent_task_id=? AND required_capability=?",
            (project_id, parent_task_id, required_capability),
        ).fetchall()
        for item in duplicate:
            task = harness_conn.execute(
                "SELECT objective,status,acceptance_criteria,validation_requirements"
                " FROM tasks WHERE id=?",
                                        (item["task_id"],)).fetchone()
            if task is not None and task["objective"] == objective and \
                    json.loads(task["acceptance_criteria"]) == acceptance_criteria and \
                    json.loads(task["validation_requirements"]).get(
                        "artifact_refs") == artifact_refs and \
                    task["status"] not in {"COMPLETED", "FAILED", "CANCELLED"}:
                return int(item["task_id"])

    validation = {
        "project_id": project_id,
        "project_request_id": request["request_id"],
        "required_capability": required_capability,
        "expected_artifact_kind": expected_artifact_kind,
        "artifact_refs": artifact_refs,
        "covers_project_criteria": covers_project_criteria,
    }
    if rework_finding_id is not None:
        validation["rework_finding_id"] = rework_finding_id
    if rework_origin_id is not None:
        validation["supersedes_task_id"] = rework_origin_id
    if supersedes_task_id is not None:
        validation["supersedes_task_id"] = supersedes_task_id
    # Customer implementation, its browser QA, and Reviews of source-bound
    # Artifacts use the customer repository. Historical planning/design
    # evidence remains bound to the control-plane source it actually reviewed.
    source_work = required_capability.startswith(("frontend.", "backend.",
                                                  "architecture.")) or (
        required_capability == "test.run" and
        _kind(expected_artifact_kind) in {_kind(contracts.BROWSER_QA_REPORT),
                                          _kind(contracts.ENGINEERING_RESULT)}) or (
        required_capability == "release.prepare" and
        _kind(expected_artifact_kind) == "DELIVERABLE")
    if expected_artifact_kind == "ARTIFACT_REVIEW_REPORT" and artifact_refs:
        target = artifact_link(conn, Path(root), artifact_refs[0])
        source_work = target["project_source_fingerprint"] is not None
    if source_work:
        # Legacy Project fixtures/work retain their historical source contract.
        # A Project with a customer source binding records that stronger
        # contract on each new engineering/review Task. Dispatch separately
        # refuses unbound new implementation work.
        bound = conn.execute(
            "SELECT 1 FROM project_source_bindings WHERE project_id=?",
            (project_id,),
        ).fetchone()
        if bound is not None:
            validation["project_source_bound"] = True
    if expected_artifact_kind == "ARTIFACT_REVIEW_REPORT":
        if required_capability != "quality.review" or len(artifact_refs) != 1:
            raise DeliverySpineError("Artifact Review needs one exact target")
        target = artifact_link(conn, Path(root), artifact_refs[0])
        validation["artifact_review_target"] = {
            "link_id": target["link_id"],
            "artifact_sha256": target["artifact_sha256"],
        }
        # A standalone Artifact Review is a read-only judgment of an existing
        # Company Artifact.  The ordinary implementation pipeline has no
        # Producer TestEvidence for that target and must not invent one.
        if read_only_artifact_review:
            if quality_dimension is not None or review_perspective == "PRODUCT":
                raise DeliverySpineError("Artifact report mode conflicts with specialized Review")
            validation["execution_mode"] = "READ_ONLY_REPORT"
        if quality_dimension is not None:
            from .browser_quality import DIMENSIONS, browser_report
            if (quality_dimension not in DIMENSIONS or
                    quality_dimension == "FUNCTIONAL" or
                    quality_dimension not in request["contract"].get(
                        "required_quality_dimensions", [])):
                raise DeliverySpineError("invalid required quality Review dimension")
            report = browser_report(conn, root, target["link_id"])
            captures = report["result"]["captures"]
            if not captures or any("screenshot_sha256" not in item
                                   for item in captures):
                raise DeliverySpineError("quality Review lacks actual screenshots")
            validation["quality_review_target"] = {
                "dimension": quality_dimension,
                "report_link_id": target["link_id"],
                "evidence_sha256": report["evidence_sha256"],
                "screenshots": [item["screenshot_sha256"] for item in captures],
                "implementation_link_id": report["payload"][
                    "implementation_link_id"],
            }
            validation["execution_mode"] = "READ_ONLY_REPORT"
    elif quality_dimension is not None:
        raise DeliverySpineError("quality perspective requires Artifact Review work")
    if isinstance(rework_quality, dict):
        if quality_level is None:
            quality_level = rework_quality["quality_level"]
        if stack_profile is None:
            # None inside an existing quality contract is the sanctioned
            # native-stack opt-out, not an invitation to infer React/Java
            # again from capability. Keep it explicit through defaulting.
            stack_profile = rework_quality.get("stack_profile") or "none"
    if required_capability.startswith(("frontend.", "backend.",
                                       "architecture.")):
        if quality_level is None:
            quality_level = "AUTO"
        if stack_profile is None:
            stack_profile = ("react-ts" if required_capability.startswith("frontend.")
                             else "spring-java" if required_capability.startswith(
                                 "backend.") else None)
    # Explicit opt-out for an approved stack without an EQK scaffold profile.
    # Capability alone does not turn vanilla JS into React or Python into Java.
    if stack_profile == "none":
        stack_profile = None
    if quality_level is not None:
        from engineering_quality.policy import LEVELS, decide_quality
        if quality_level not in ("AUTO",) + LEVELS:
            raise DeliverySpineError("unknown engineering quality level")
        if stack_profile is not None and stack_profile not in ("spring-java", "react-ts"):
            raise DeliverySpineError("unknown engineering stack profile")
        decision = decide_quality(
            objective=objective, paths=quality_paths,
            capability=required_capability,
            project_level=None if quality_level == "AUTO" else quality_level,
            quality_dimensions=tuple(request["contract"].get(
                "required_quality_dimensions") or ()))
        quality_contract = {
            **decision.as_dict(), "stack_profile": stack_profile,
            "profile_version": 1 if stack_profile else None,
            "required_security_tools": (
                ["npm-audit"] if stack_profile == "react-ts" else
                ["gradle-audit"] if stack_profile == "spring-java" else []
            ) if decision.level == "STRICT" else [],
        }
        if isinstance(rework_quality, dict):
            from engineering_quality.policy import LEVELS
            if LEVELS.index(quality_contract["quality_level"]) < LEVELS.index(
                    rework_quality["quality_level"]):
                raise DeliverySpineError("rework cannot lower engineering quality level")
            for key in ("required_checks", "required_perspectives",
                        "required_security_tools"):
                quality_contract[key] = list(dict.fromkeys(
                    list(rework_quality.get(key) or []) + quality_contract[key]))
        from engineering_quality.perspectives import perspective
        quality_contract["review_criteria"] = {
            name: {"version": perspective(name).version,
                   "criteria": list(perspective(name).criteria)}
            for name in quality_contract["required_perspectives"]}
        validation["engineering_quality"] = quality_contract
        if (decision.level == "STRICT" and not stack_profile and
                required_capability.startswith(("frontend.", "backend."))):
            raise DeliverySpineError("STRICT quality Task needs a stack profile")
    if review_perspective is not None:
        from engineering_quality.perspectives import perspective
        if required_capability != "quality.review" or len(artifact_refs) != 1:
            raise DeliverySpineError("engineering perspective needs exact Artifact Review")
        definition = perspective(review_perspective)
        if definition.name in ("VISUAL", "UX", "RESPONSIVE", "ACCESSIBILITY") and \
                quality_dimension != definition.name:
            raise DeliverySpineError("rendered perspective requires matching Browser QA Review")
        validation["engineering_review_perspective"] = {
            "name": definition.name, "version": definition.version,
            "criteria": list(definition.criteria),
        }
        if definition.name == "PRODUCT":
            validation["execution_mode"] = "READ_ONLY_REPORT"
        acceptance_criteria = list(acceptance_criteria) + [
            f"{definition.name} Review: {item}" for item in definition.criteria]
    validation.update(validation_commands or {})
    execution_policy = None
    automated_review = (quality_dimension is not None or
                        review_perspective == "PRODUCT" or
                        read_only_artifact_review)
    if automated_review:
        from .adapters.engineering import harness_execution_authority
        execution_policy = harness_execution_authority.define_policy(
            harness_conn, policy_ref=(
                f"company-project-{project_id}-browser-review-v1"
                if quality_dimension is not None else
                f"company-project-{project_id}-product-review-v1"),
            project_id=project_id, automated_allowed=True,
            source=("Company BrowserQAReview Task" if quality_dimension is not None
                    else "Company Product Review Task"))
    task_id = tasks.create_task(
        harness_conn, goal_id, objective, acceptance_criteria,
        priority=priority, depends_on=depends_on,
        validation=validation, execution_policy=execution_policy,
        policy_bound_by="company" if automated_review else "planner",
        policy_provenance=("project-bound BrowserQAReport review" if
                           quality_dimension is not None else
                           "project-bound Product Review" if automated_review
                           else "task creation"),
    )
    conn.execute(
        "INSERT INTO project_work_requests(request_id,project_id,goal_id,"
        "task_id,parent_task_id,requester_assignment_id,required_capability,"
        "expected_artifact_kind,artifact_refs_json,covers_json,"
        "required_for_delivery,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        ("awr_" + uuid.uuid4().hex, project_id, goal_id, task_id,
         parent_task_id, requester_assignment_id, required_capability,
         expected_artifact_kind, _json(artifact_refs),
         _json(covers_project_criteria),
         int(required_for_delivery), db.now()),
    )
    conn.commit()
    return task_id


def _artifact_material(conn: sqlite3.Connection, root: Path,
                       project_id: int, origin: str, artifact_id: str,
                       handoff_path: str | None) -> tuple[str, str | None, str]:
    """Return actual kind, source path, and hash of an existing artifact."""
    if origin == "COMPANY":
        row = conn.execute(
            "SELECT artifact_type,payload FROM artifacts WHERE project_id=?"
            " AND artifact_id=?", (project_id, artifact_id),
        ).fetchone()
        if row is None:
            raise DeliverySpineError("Company Artifact is absent or cross-project")
        return row["artifact_type"], None, _digest(row["payload"])
    if origin != "SUPERVISOR_HANDOFF" or not handoff_path:
        raise DeliverySpineError("unknown artifact origin")
    runs = _canonical_runs_dir(root)
    path = Path(handoff_path).resolve()
    if not path.is_relative_to(runs) or not path.name.endswith("-handoff.json"):
        raise DeliverySpineError("artifact is not in a Supervisor handoff")
    try:
        handoff = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise DeliverySpineError("Supervisor handoff is unreadable") from exc
    matches = [item for item in handoff.get("artifacts", [])
               if isinstance(item, dict) and item.get("artifact_id") == artifact_id]
    if len(matches) != 1:
        raise DeliverySpineError("artifact ID is absent or ambiguous in handoff")
    return str(matches[0].get("kind") or ""), str(path), _digest(_json(matches[0]))


def _handoff_provenance(root: Path, harness_conn: sqlite3.Connection,
                        *, task_id: int, assignment_id: str,
                        handoff_path: str, artifact_id: str,
                        run_root: Path | None = None) -> None:
    """Bind a handoff item to its real Task run, including provisional work.

    An active Producer can hand work downstream before completion. Once its
    Task ends, that same handoff must be the one promoted with the Supervisor
    outcome; a separate later file cannot acquire canonical provenance.
    """
    matches = [item for item in durable.list_runtime_assignments(root=root)
               if item.get("assignment_id") == assignment_id]
    if len(matches) != 1 or int(matches[0].get("task_id", -1)) != task_id:
        raise DeliverySpineError("artifact Producer RuntimeAssignment mismatch")
    assignment = matches[0]
    run_id = assignment.get("run_id")
    runs_dir = _canonical_runs_dir(run_root or root)
    path = Path(handoff_path).resolve()
    if (not run_id or path.parent != runs_dir or
            not path.name.endswith(f"-{run_id}-handoff.json")):
        raise DeliverySpineError("artifact handoff does not belong to Producer run")
    try:
        handoff = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise DeliverySpineError("artifact Producer handoff is unreadable") from exc
    items = [item for item in handoff.get("artifacts", [])
             if isinstance(item, dict) and item.get("artifact_id") == artifact_id]
    if len(items) != 1 or not isinstance(items[0].get("body"), dict):
        raise DeliverySpineError("artifact is absent from Producer handoff")
    bound = (items[0]["body"].get("_execution") or {}).get("runtime_assignment") or {}
    if any(bound.get(key) != assignment.get(key) for key in (
            "assignment_id", "task_id", "run_id", "execution_unit_id")):
        raise DeliverySpineError("artifact bytes are not bound to Producer execution")
    task = harness_conn.execute("SELECT status FROM tasks WHERE id=?",
                                (task_id,)).fetchone()
    if task is None:
        raise DeliverySpineError("artifact Producer Task is missing")
    if task["status"] != "COMPLETED" and assignment.get("lifecycle") == "ACTIVE":
        return
    rows = harness_conn.execute(
        "SELECT supervisor_run_id FROM supervisor_outcome_promotions"
        " WHERE task_id=? AND supervisor_run_id=?",
        (task_id, run_id),
    ).fetchall()
    telemetry_paths = list(runs_dir.glob(f"*-{run_id}.json"))
    if len(rows) != 1 or len(telemetry_paths) != 1:
        raise DeliverySpineError("artifact handoff was not promoted for Producer")
    try:
        telemetry = json.loads(telemetry_paths[0].read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise DeliverySpineError("artifact Producer telemetry is unreadable") from exc
    if (telemetry.get("run_id") != run_id or telemetry.get("task_id") != task_id or
            hashlib.sha256(path.read_bytes()).hexdigest() !=
            telemetry.get("handoff_sha256")):
        raise DeliverySpineError("artifact handoff differs from promoted outcome")
    if run_root is not None and Path(run_root).resolve() != Path(root).resolve():
        if (assignment.get("project_source_root") != str(Path(run_root).resolve()) or
                telemetry.get("project_source_root") != str(Path(run_root).resolve()) or
                not isinstance(assignment.get("project_source_end_fingerprint"), str)):
            raise DeliverySpineError("artifact Project source provenance differs")


def _kind(value: str) -> str:
    return "".join(char for char in value.upper() if char.isalnum())


def _material_kind(logical_kind: str, origin: str) -> str:
    if (origin == "SUPERVISOR_HANDOFF" and
            logical_kind in {"BACKEND_IMPLEMENTATION", "FRONTEND_IMPLEMENTATION"}):
        return "Implementation"
    if origin == "SUPERVISOR_HANDOFF" and _kind(logical_kind) == "TESTRESULT":
        return "TestEvidence"
    if origin == "SUPERVISOR_HANDOFF" and _kind(logical_kind) == "DELIVERABLE":
        return "ReleaseEvidence"
    return logical_kind


def _material_kind_matches(actual_kind: str, logical_kind: str, origin: str) -> bool:
    if _kind(actual_kind) == _kind(_material_kind(logical_kind, origin)):
        return True
    # These two newly supported native projections extend, rather than
    # replace, the existing exact-kind legacy handoff contracts.
    return bool(origin == "SUPERVISOR_HANDOFF" and
                _kind(logical_kind) in {"TESTRESULT", "DELIVERABLE"} and
                _kind(actual_kind) == _kind(logical_kind))


def link_artifact(
    conn: sqlite3.Connection, harness_conn: sqlite3.Connection, root: Path,
    *, project_id: int, logical_kind: str, origin: str, artifact_id: str,
    producer_task_id: int, handoff_path: str | None = None,
    producer_assignment_id: str | None = None,
) -> dict:
    """Index an exact existing artifact version; never manufacture its body."""
    project_request(conn, project_id)
    work = _work_row(conn, producer_task_id)
    if work is None or work["project_id"] != project_id:
        raise DeliverySpineError("artifact producer Task belongs to another Project")
    secondary_test = (origin == "SUPERVISOR_HANDOFF" and
                      _kind(logical_kind) == "TESTRESULT" and
                      work["required_capability"] == "test.run" and
                      _kind(work["expected_artifact_kind"]) in {
                          "ENGINEERINGRESULT", "BROWSERQAREPORT"})
    if not secondary_test and _kind(logical_kind) != _kind(work["expected_artifact_kind"]):
        raise DeliverySpineError("artifact kind does not match producer work contract")
    task = harness_conn.execute("SELECT id FROM tasks WHERE id=?",
                                (producer_task_id,)).fetchone()
    if task is None:
        raise DeliverySpineError("artifact producer Task is missing")
    if secondary_test:
        from .adapters.engineering import harness_gate
        completed = harness_conn.execute("SELECT status FROM tasks WHERE id=?",
                                         (producer_task_id,)).fetchone()
        if (completed["status"] != "COMPLETED" or not
                harness_gate.evaluate(harness_conn, producer_task_id, Path(root)).ok):
            raise DeliverySpineError("secondary Test result requires eligible completed QA")
    from .adapters.engineering import harness_source_root, harness_fingerprint
    source_path = harness_source_root.for_task(harness_conn, Path(root),
                                               producer_task_id)
    actual_kind, stored_path, digest = _artifact_material(
        conn, source_path, project_id, origin, artifact_id, handoff_path)
    if not _material_kind_matches(actual_kind, logical_kind, origin):
        raise DeliverySpineError("artifact kind does not match existing artifact")
    if origin == "SUPERVISOR_HANDOFF":
        if not producer_assignment_id:
            raise DeliverySpineError("artifact Producer RuntimeAssignment is required")
        _handoff_provenance(Path(root), harness_conn, task_id=producer_task_id,
                            assignment_id=producer_assignment_id,
                            handoff_path=stored_path, artifact_id=artifact_id,
                            run_root=source_path)
    source_fp = None
    if source_path != Path(root).resolve():
        source_fp = harness_fingerprint.worktree_fingerprint(
            source_path, project_source=True)
        assignment = next((item for item in durable.list_runtime_assignments(root=root)
                           if item.get("assignment_id") == producer_assignment_id), None)
        if assignment is None or assignment.get("project_source_root") != str(source_path):
            raise DeliverySpineError("artifact Project source changed after Producer")
        if assignment.get("lifecycle") == durable.RUNTIME_ENDED:
            source_fp = assignment.get("project_source_end_fingerprint")
            if not isinstance(source_fp, str) or len(source_fp) != 64:
                raise DeliverySpineError("artifact Producer source fingerprint missing")
    previous = conn.execute(
        "SELECT * FROM project_artifact_links WHERE project_id=? AND artifact_id=?",
        (project_id, artifact_id),
    ).fetchone()
    if previous is not None:
        if (previous["logical_kind"] != logical_kind or previous["origin"] != origin
                or previous["artifact_sha256"] != digest
                or previous["producer_task_id"] != producer_task_id or
                previous["project_source_fingerprint"] != source_fp):
            raise DeliverySpineError("artifact ID was already linked differently")
        return dict(previous)
    last = conn.execute(
        "SELECT MAX(version) FROM project_artifact_links WHERE project_id=?"
        " AND logical_kind=?", (project_id, logical_kind),
    ).fetchone()[0]
    version = int(last or 0) + 1
    link_id = "pah_" + uuid.uuid4().hex
    conn.execute(
        "INSERT INTO project_artifact_links(link_id,project_id,logical_kind,"
        "version,origin,artifact_id,artifact_sha256,project_source_fingerprint,"
        "handoff_path,producer_task_id,producer_assignment_id,created_at)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (link_id, project_id, logical_kind, version, origin, artifact_id,
         digest, source_fp, stored_path, producer_task_id,
         producer_assignment_id, db.now()),
    )
    conn.commit()
    return dict(conn.execute("SELECT * FROM project_artifact_links WHERE link_id=?",
                             (link_id,)).fetchone())


def artifact_link(conn: sqlite3.Connection, root: Path, link_id: str,
                  *, require_current_source: bool = False) -> dict:
    row = conn.execute("SELECT * FROM project_artifact_links WHERE link_id=?",
                       (link_id,)).fetchone()
    if row is None:
        raise DeliverySpineError("unknown project artifact link")
    if require_current_source and row["project_source_fingerprint"] is not None:
        from .project_source import source_identity, ProjectSourceError
        try:
            current = source_identity(conn, root, int(row["project_id"]))
        except ProjectSourceError as exc:
            raise DeliverySpineError(str(exc)) from exc
        if current["source_fingerprint"] != row["project_source_fingerprint"]:
            raise DeliverySpineError("Project source changed after Artifact validation")
    from .adapters.engineering import canonical_harness_readonly, harness_source_root
    with canonical_harness_readonly(root) as harness_conn:
        source_path = harness_source_root.for_task(
            harness_conn, Path(root), row["producer_task_id"])
    kind, path, digest = _artifact_material(
        conn, source_path, row["project_id"], row["origin"],
        row["artifact_id"], row["handoff_path"])
    if (not _material_kind_matches(kind, row["logical_kind"], row["origin"]) or
            digest != row["artifact_sha256"] or
            path != row["handoff_path"]):
        raise DeliverySpineError("project artifact version is stale or changed")
    if row["origin"] == "SUPERVISOR_HANDOFF":
        harness_path = Path(root) / "_workspace" / "harness.db"
        try:
            with sqlite3.connect(f"file:{harness_path}?mode=ro", uri=True) as harness_conn:
                harness_conn.row_factory = sqlite3.Row
                _handoff_provenance(Path(root), harness_conn,
                                    task_id=row["producer_task_id"],
                                    assignment_id=row["producer_assignment_id"],
                                    handoff_path=path, artifact_id=row["artifact_id"],
                                    run_root=source_path)
        except sqlite3.Error as exc:
            raise DeliverySpineError("artifact Producer state is unavailable") from exc
    return dict(row)


def consume_artifact(conn: sqlite3.Connection, task_id: int,
                     link_id: str) -> None:
    task = _work_row(conn, task_id)
    if task is None:
        raise DeliverySpineError("consumer Task is not Project work")
    link = conn.execute("SELECT project_id FROM project_artifact_links WHERE link_id=?",
                        (link_id,)).fetchone()
    if link is None or link["project_id"] != task["project_id"]:
        raise DeliverySpineError("cross-project Artifact handoff")
    refs = json.loads(task["artifact_refs_json"])
    if link_id not in refs:
        raise DeliverySpineError("Artifact was not declared in Task request")
    conn.execute("INSERT OR IGNORE INTO project_artifact_consumptions"
                 "(project_id,task_id,link_id,created_at) VALUES(?,?,?,?)",
                 (task["project_id"], task_id, link_id, db.now()))
    conn.commit()


def create_rework(
    conn: sqlite3.Connection, harness_conn: sqlite3.Connection, root: Path,
    *, project_id: int, finding_id: int, affected_link_id: str,
    requester_task_id: int, requester_assignment_id: str,
    required_capability: str, correction: str,
    acceptance_criteria: list[str],
    validation_commands: dict[str, str] | None = None,
) -> int:
    """Route an existing canonical Finding to a new canonical Task."""
    link = artifact_link(conn, root, affected_link_id)
    if link["project_id"] != project_id:
        raise DeliverySpineError("cross-project rework Artifact")
    original_task_id = int(link["producer_task_id"])
    finding = harness_conn.execute(
        "SELECT * FROM findings WHERE id=?", (finding_id,)
    ).fetchone()
    if finding is None or finding["task_id"] != original_task_id:
        raise DeliverySpineError("Finding does not belong to affected producer Task")
    if finding["resolved"]:
        raise DeliverySpineError("resolved Finding needs no rework")
    existing = conn.execute(
        "SELECT rework_task_id FROM project_rework WHERE finding_id=?",
        (finding_id,),
    ).fetchone()
    if existing is not None:
        return int(existing["rework_task_id"])
    requester = _work_row(conn, requester_task_id)
    if requester is None or requester["project_id"] != project_id:
        raise DeliverySpineError("rework requester belongs to another Project")
    original_work = _work_row(conn, original_task_id)
    original_task = harness_conn.execute(
        "SELECT acceptance_criteria FROM tasks WHERE id=?", (original_task_id,)
    ).fetchone()
    if (original_work is None or original_work["project_id"] != project_id
            or original_task is None):
        raise DeliverySpineError("rework original Task belongs to another Project")
    inherited_criteria = json.loads(original_task["acceptance_criteria"])
    effective_criteria = list(dict.fromkeys(inherited_criteria + acceptance_criteria))
    task_id = request_work(
        conn, harness_conn, root, project_id=project_id,
        goal_id=int(requester["goal_id"]), objective=correction,
        acceptance_criteria=effective_criteria,
        required_capability=required_capability,
        expected_artifact_kind=link["logical_kind"],
        parent_task_id=requester_task_id,
        requester_assignment_id=requester_assignment_id,
        artifact_refs=[affected_link_id],
        covers_project_criteria=json.loads(original_work["covers_json"]),
        validation_commands=validation_commands,
        rework_finding_id=finding_id,
    )
    conn.execute(
        "INSERT INTO project_rework(finding_id,project_id,original_task_id,"
        "affected_link_id,rework_task_id,created_at) VALUES(?,?,?,?,?,?)",
        (finding_id, project_id, original_task_id, affected_link_id,
         task_id, db.now()),
    )
    conn.commit()
    return task_id


def attach_revised_artifact(conn: sqlite3.Connection, root: Path,
                            finding_id: int, link_id: str) -> None:
    rework = conn.execute("SELECT * FROM project_rework WHERE finding_id=?",
                          (finding_id,)).fetchone()
    if rework is None:
        raise DeliverySpineError("Finding has no rework Task")
    link = artifact_link(conn, root, link_id)
    prior = artifact_link(conn, root, rework["affected_link_id"])
    if (link["project_id"] != rework["project_id"] or
            link["producer_task_id"] != rework["rework_task_id"] or
            link["logical_kind"] != prior["logical_kind"] or
            link["version"] <= prior["version"]):
        raise DeliverySpineError("rework must produce a newer same-kind Artifact")
    if rework["revised_link_id"] not in (None, link_id):
        raise DeliverySpineError("rework Artifact already fixed to another version")
    conn.execute("UPDATE project_rework SET revised_link_id=? WHERE finding_id=?",
                 (link_id, finding_id))
    conn.commit()


def resolve_rework_finding(
    conn: sqlite3.Connection, harness_conn: sqlite3.Connection, root: Path,
    finding_id: int, *, reason: str, evidence_run: int, fingerprint: str,
    final_link_id: str | None = None,
) -> None:
    """Require completed rework before the existing Finding resolver runs."""
    rework = conn.execute("SELECT * FROM project_rework WHERE finding_id=?",
                          (finding_id,)).fetchone()
    if rework is None or rework["revised_link_id"] is None:
        raise DeliverySpineError("rework has no revised Artifact")
    current_link_id = rework["revised_link_id"]
    original_link = artifact_link(conn, root, rework["affected_link_id"])
    final_link_id = final_link_id or current_link_id
    seen = set()
    final_task_id = int(rework["rework_task_id"])
    for _ in range(16):
        if current_link_id == final_link_id:
            break
        if current_link_id in seen:
            raise DeliverySpineError("cyclic rework Artifact lineage")
        seen.add(current_link_id)
        children = conn.execute(
            "SELECT * FROM project_rework WHERE project_id=?"
            " AND affected_link_id=? AND revised_link_id IS NOT NULL",
            (rework["project_id"], current_link_id)).fetchall()
        if len(children) != 1:
            raise DeliverySpineError("serial rework Artifact lineage is ambiguous")
        child = children[0]
        finding = harness_conn.execute(
            "SELECT task_id,resolved FROM findings WHERE id=?",
            (child["finding_id"],)).fetchone()
        if (finding is None or not finding["resolved"] or
                finding["task_id"] != final_task_id or
                child["original_task_id"] != final_task_id):
            raise DeliverySpineError("intermediate Design Finding is unresolved")
        before = artifact_link(conn, root, current_link_id)
        after = artifact_link(conn, root, child["revised_link_id"])
        if (after["project_id"] != before["project_id"] or
                after["logical_kind"] != before["logical_kind"] or
                after["version"] <= before["version"] or
                after["producer_task_id"] != child["rework_task_id"]):
            raise DeliverySpineError("intermediate rework Artifact is not a newer version")
        current_link_id = child["revised_link_id"]
        final_task_id = int(child["rework_task_id"])
    else:
        raise DeliverySpineError("serial rework lineage exceeds bounded depth")
    if current_link_id != final_link_id:
        raise DeliverySpineError("final Artifact is outside rework lineage")
    revised = artifact_link(conn, root, final_link_id,
                            require_current_source=True)
    if (revised["project_id"] != original_link["project_id"] or
            revised["logical_kind"] != original_link["logical_kind"] or
            revised["version"] <= original_link["version"] or
            revised["producer_task_id"] != final_task_id):
        raise DeliverySpineError("serial rework changed Project or Artifact identity")
    work = harness_conn.execute("SELECT status FROM tasks WHERE id=?",
                                (final_task_id,)).fetchone()
    if work is None or work["status"] != "COMPLETED":
        raise DeliverySpineError("rework Task has not completed its Gate")
    run = harness_conn.execute("SELECT task_id FROM runs WHERE id=?",
                               (evidence_run,)).fetchone()
    from .adapters.engineering import harness_gate
    reviews = conn.execute(
        "SELECT review_task_id FROM project_artifact_reviews WHERE link_id=?",
        (revised["link_id"],)).fetchall()
    if not any(_review_current(conn, harness_conn, harness_gate, Path(root),
                               item["review_task_id"], revised["link_id"])
               for item in reviews):
        raise DeliverySpineError("corrected Artifact lacks current independent Review")
    tasks.resolve_finding(
        harness_conn, int(rework["original_task_id"]), finding_id,
        reason=reason, evidence_run=evidence_run, fingerprint=fingerprint,
        rework_task_id=(final_task_id
                        if run is not None and run["task_id"] == final_task_id
                        else None),
    )


def resolve_replacement_finding(
    conn: sqlite3.Connection, harness_conn: sqlite3.Connection, root: Path,
    finding_id: int, *, replacement_task_id: int, link_id: str,
    reason: str, evidence_run: int, fingerprint: str,
) -> None:
    """Resolve a failed, unadopted producer through its reviewed replacement."""
    finding = harness_conn.execute(
        "SELECT task_id,resolved FROM findings WHERE id=?", (finding_id,)
    ).fetchone()
    replacement = _work_row(conn, replacement_task_id)
    revised = artifact_link(conn, root, link_id, require_current_source=True)
    if (finding is None or finding["resolved"] or replacement is None
            or replacement["project_id"] != revised["project_id"]
            or revised["producer_task_id"] != replacement_task_id):
        raise DeliverySpineError("replacement Finding target mismatch")
    task = harness_conn.execute("SELECT * FROM tasks WHERE id=?",
                                (replacement_task_id,)).fetchone()
    if (task is None or task["status"] != "COMPLETED" or
            tasks.validation(task).get("supersedes_task_id") != finding["task_id"] or
            tasks.validation(task).get("rework_finding_id") != finding_id):
        raise DeliverySpineError("replacement has not completed the exact Finding")
    from .adapters.engineering import harness_gate
    reviews = conn.execute(
        "SELECT review_task_id FROM project_artifact_reviews WHERE link_id=?",
        (link_id,)).fetchall()
    if not any(_review_current(conn, harness_conn, harness_gate, Path(root),
                               item["review_task_id"], link_id)
               for item in reviews):
        raise DeliverySpineError("replacement Artifact lacks current independent Review")
    tasks.resolve_finding(
        harness_conn, int(finding["task_id"]), finding_id,
        reason=reason, evidence_run=evidence_run, fingerprint=fingerprint,
        rework_task_id=replacement_task_id)


def record_artifact_review(
    conn: sqlite3.Connection, harness_conn: sqlite3.Connection, root: Path,
    *, link_id: str, review_task_id: int,
) -> None:
    """Index an actual governed Reviewer PASS for one exact artifact version."""
    link = artifact_link(conn, root, link_id)
    work = _work_row(conn, review_task_id)
    if work is None or work["project_id"] != link["project_id"]:
        raise DeliverySpineError("cross-project Artifact Review")
    if link_id not in json.loads(work["artifact_refs_json"]):
        raise DeliverySpineError("Review Task did not declare this Artifact version")
    if (work["required_capability"] != "quality.review"
            or work["expected_artifact_kind"] != "ARTIFACT_REVIEW_REPORT"
            or review_task_id == link["producer_task_id"]):
        raise DeliverySpineError("Artifact Review requires independent review work")
    review_task = harness_conn.execute("SELECT * FROM tasks WHERE id=?",
                                       (review_task_id,)).fetchone()
    if review_task is None or review_task["status"] != "COMPLETED":
        raise DeliverySpineError("Review Task is not complete")
    from .adapters.engineering import harness_gate
    if not harness_gate.evaluate(harness_conn, review_task_id, Path(root)).ok:
        raise DeliverySpineError("Review Task lacks current governed evidence")
    if tasks.validation(review_task).get("artifact_review_target") != {
            "link_id": link["link_id"],
            "artifact_sha256": link["artifact_sha256"]}:
        raise DeliverySpineError("Review Task target does not match exact Artifact")
    if not _artifact_review_verdict(harness_conn, Path(root), link,
                                    review_task_id):
        raise DeliverySpineError("Artifact Review lacks an exact governed PASS")
    conn.execute(
        "INSERT OR IGNORE INTO project_artifact_reviews"
        "(link_id,review_task_id,project_id,created_at) VALUES(?,?,?,?)",
        (link_id, review_task_id, link["project_id"], db.now()),
    )
    conn.commit()


def delivery_readiness(conn: sqlite3.Connection,
                       harness_conn: sqlite3.Connection, root: Path,
                       project_id: int) -> dict:
    """Read-only projection of the authoritative Company Gate decision.

    The SI predicates live in delivery_conditions and are also called by the
    Company Gate at the transition boundary. This function never mutates state.
    """
    from . import gates, state
    reasons = delivery_conditions(conn, harness_conn, root, project_id)
    project = db.get_project(conn, project_id)
    if project["state"] == state.BUILD_READY:
        company_gate = gates.evaluate(conn, project_id, state.RELEASE_READY)
    elif project["state"] in {state.RELEASE_READY, state.LAUNCHED}:
        company_gate = gates.revalidate(conn, project_id)
    else:
        company_gate = None
        reasons.append("Company Project has not reached BUILD_READY")
    if company_gate is not None and not company_gate.ok:
        reasons.extend(f"Company Gate: {item}" for item in company_gate.reasons
                       if item not in reasons)

    return {"project_id": project_id, "ready": not reasons,
            "status": "READY_FOR_DELIVERY" if not reasons else "NOT_READY",
            "reasons": reasons}


def _current_review_covers_criteria(conn, harness_conn, root: Path,
                                   link_id: str, required: set[str]) -> bool:
    """Reuse explicit governed acceptance checks, not inferred semantic similarity.

    A later independent exact-Artifact Review may verify historical obligations
    that a correction producer omitted from its Task metadata. The reviewed
    clauses must be literal canonical Review Task criteria; a broad PASS or an
    operator's assertion is insufficient. Historical producer inputs stay intact.
    """
    from .adapters.engineering import harness_gate
    if not required:
        return False
    reviews = conn.execute(
        "SELECT review_task_id FROM project_artifact_reviews WHERE link_id=?",
        (link_id,)).fetchall()
    for review in reviews:
        row = harness_conn.execute(
            "SELECT acceptance_criteria FROM tasks WHERE id=?",
            (review["review_task_id"],)).fetchone()
        try:
            checked = set(json.loads(row[0])) if row else set()
        except (TypeError, ValueError):
            continue
        if required <= checked and _review_current(
                conn, harness_conn, harness_gate, root,
                review["review_task_id"], link_id):
            return True
    return False


def _compatible_current_artifact_review(conn, harness_conn, root, task, link_id):
    """One exact governed report can fulfill identical Review work obligations.

    Failed/misconfigured request history is never marked complete or promoted.
    Target, perspective, image binding and every acceptance clause must match
    the completed independent replacement report, not just its PASS label.
    Open Findings on the original request still block delivery independently.
    """
    from .adapters.engineering import harness_gate
    original = tasks.validation(task)
    required = set(tasks.criteria(task))
    work = _work_row(conn, task["id"])
    if not required or work is None:
        return False
    for item in conn.execute("SELECT review_task_id FROM project_artifact_reviews "
                             "WHERE link_id=?", (link_id,)).fetchall():
        candidate = harness_conn.execute("SELECT * FROM tasks WHERE id=?",
                                        (item["review_task_id"],)).fetchone()
        other = _work_row(conn, item["review_task_id"])
        if candidate is None or other is None:
            continue
        validation = tasks.validation(candidate)
        if (other["project_id"] != work["project_id"] or
                other["required_capability"] != work["required_capability"] or
                other["expected_artifact_kind"] != "ARTIFACT_REVIEW_REPORT" or
                not required <= set(tasks.criteria(candidate)) or
                not set(json.loads(work["covers_json"])) <= set(json.loads(other["covers_json"])) or
                any(validation.get(key) != original.get(key) for key in (
                    "project_id", "artifact_review_target", "engineering_review_perspective",
                    "quality_review_target"))):
            continue
        if _review_current(conn, harness_conn, harness_gate, Path(root),
                           candidate["id"], link_id):
            return True
    return False


def _resolved_rework_successor(conn, harness_conn, root: Path, project_id: int,
                               task_id: int, logical_kind: str):
    """Read bounded canonical correction lineage, without completing old Tasks.

    Intermediate failed producers are historical. Every correction Finding
    must be resolved, every edge must bind exact newer Artifact versions, and
    the final producer remains required work evaluated by the normal Gate.
    """
    from .adapters.engineering import harness_gate
    current = conn.execute(
        "SELECT * FROM project_artifact_links WHERE project_id=? AND logical_kind=?"
        " ORDER BY version DESC LIMIT 1", (project_id, logical_kind)).fetchone()
    old = conn.execute(
        "SELECT * FROM project_artifact_links WHERE project_id=? AND logical_kind=?"
        " AND producer_task_id=? ORDER BY version DESC LIMIT 1",
        (project_id, logical_kind, task_id)).fetchone()
    if old is None or current is None or old["link_id"] == current["link_id"]:
        return None
    final_task = harness_conn.execute(
        "SELECT status,acceptance_criteria FROM tasks WHERE id=?",
        (current["producer_task_id"],)).fetchone()
    final_work = _work_row(conn, current["producer_task_id"])
    if (final_task is None or final_task["status"] != "COMPLETED"
            or final_work is None or not final_work["required_for_delivery"]):
        return None
    seen = set()
    required_criteria = set()
    required_coverage = set()
    try:
        final_criteria = set(json.loads(final_task["acceptance_criteria"]))
        final_coverage = set(json.loads(final_work["covers_json"]))
        for _ in range(16):
            if old["link_id"] in seen:
                return None
            seen.add(old["link_id"])
            before = artifact_link(conn, root, old["link_id"])
            prior_work = _work_row(conn, before["producer_task_id"])
            prior_task = harness_conn.execute(
                "SELECT acceptance_criteria FROM tasks WHERE id=?",
                (before["producer_task_id"],)).fetchone()
            if prior_work is None or prior_task is None:
                return None
            prior_criteria = set(json.loads(prior_task["acceptance_criteria"]))
            if not prior_criteria or any(
                    finding["severity"] in {"blocker", "major"}
                    for finding in tasks.open_findings(harness_conn, before["producer_task_id"])):
                return None
            required_criteria.update(prior_criteria)
            required_coverage.update(json.loads(prior_work["covers_json"]))
            if ((not required_criteria <= final_criteria and not
                    _current_review_covers_criteria(conn, harness_conn, root,
                                                   current["link_id"], required_criteria))
                    or not required_coverage <= final_coverage):
                return None
            if old["link_id"] == current["link_id"]:
                artifact_link(conn, root, old["link_id"], require_current_source=True)
                reviews = conn.execute(
                    "SELECT review_task_id FROM project_artifact_reviews WHERE link_id=?",
                    (old["link_id"],)).fetchall()
                return (before if any(_review_current(
                    conn, harness_conn, harness_gate, root,
                    item["review_task_id"], old["link_id"]) for item in reviews) else None)
            edges = conn.execute(
                "SELECT * FROM project_rework WHERE project_id=? AND affected_link_id=?",
                (project_id, old["link_id"])).fetchall()
            if len(edges) > 1:
                return None
            if edges:
                edge = edges[0]
                finding = harness_conn.execute(
                    "SELECT task_id,resolved FROM findings WHERE id=?",
                    (edge["finding_id"],)).fetchone()
                if (finding is None or not finding["resolved"]
                        or finding["task_id"] != old["producer_task_id"]
                        or edge["original_task_id"] != old["producer_task_id"]
                        or edge["revised_link_id"] is None):
                    return None
                after = artifact_link(conn, root, edge["revised_link_id"])
                next_producer = edge["rework_task_id"]
            else:
                # Source assurance is not another defect correction. Follow
                # only the immediate actual version that explicitly consumed
                # this exact Artifact; never manufacture a Rework edge.
                successor = conn.execute(
                    "SELECT * FROM project_artifact_links WHERE project_id=? AND logical_kind=?"
                    " AND version>? AND version<=? ORDER BY version LIMIT 1",
                    (project_id, logical_kind, old["version"], current["version"])).fetchone()
                if successor is None:
                    return None
                after = artifact_link(conn, root, successor["link_id"])
                assurance_work = _work_row(conn, after["producer_task_id"])
                if (assurance_work is None or old["link_id"] not in
                        json.loads(assurance_work["artifact_refs_json"])):
                    return None
                next_producer = after["producer_task_id"]
            next_work = _work_row(conn, after["producer_task_id"])
            next_task = harness_conn.execute(
                "SELECT acceptance_criteria FROM tasks WHERE id=?",
                (after["producer_task_id"],)).fetchone()
            if (after["project_id"] != project_id or after["logical_kind"] != logical_kind
                    or after["version"] <= before["version"]
                    or after["producer_task_id"] != next_producer
                    or prior_work is None or next_work is None
                    or next_work["project_id"] != project_id
                    or not next_work["required_for_delivery"]
                    or next_work["expected_artifact_kind"] != logical_kind
                    or next_work["required_capability"] != prior_work["required_capability"]
                    or next_task is None):
                return None
            old = after
    except (DeliverySpineError, ValueError, TypeError, KeyError):
        return None
    return None


def _required_artifact_candidates(conn, project_id: int, required_kind: str) -> list:
    """Project-facing names project existing outputs, never duplicate their truth.

    Exact logical types retain priority. Implementation is existing native
    frontend/backend material; QA_REPORT is the typed BrowserQAReport. Every
    candidate retains its own producer, freshness, Review and quality checks.
    """
    rows = conn.execute(
        "SELECT * FROM project_artifact_links WHERE project_id=?"
        " ORDER BY version DESC,created_at DESC", (project_id,)).fetchall()
    current = {}
    for row in rows:
        current.setdefault(row["logical_kind"], row)
    exact = [row for key, row in current.items() if _kind(key) == _kind(required_kind)]
    if exact:
        return exact
    if _kind(required_kind) == "IMPLEMENTATION":
        return [row for key, row in current.items() if
                key in {"FRONTEND_IMPLEMENTATION", "BACKEND_IMPLEMENTATION"} and
                _kind(_material_kind(key, row["origin"])) == "IMPLEMENTATION"]
    if _kind(required_kind) == "QAREPORT":
        return [row for key, row in current.items() if _kind(key) == "BROWSERQAREPORT"]
    return []


def delivery_conditions(conn: sqlite3.Connection,
                        harness_conn: sqlite3.Connection, root: Path,
                        project_id: int) -> list[str]:
    """The single, read-only SI predicate set consumed by Company Gate.

    Harness owns Task/Review/Finding truth. Company owns the Project linkage.
    A missing or corrupt source fails closed instead of becoming a PM claim.
    """
    from .adapters.engineering import harness_gate

    reasons: list[str] = []
    try:
        request = project_request(conn, project_id)
    except DeliverySpineError as exc:
        return [str(exc)]
    source_bound = conn.execute(
        "SELECT 1 FROM project_source_bindings WHERE project_id=?",
        (project_id,),
    ).fetchone()
    if source_bound is not None:
        from .freshness import _project_source_problems
        from . import contracts
        engineering = conn.execute(
            "SELECT payload FROM artifacts WHERE project_id=? AND artifact_type=?"
            " ORDER BY created_at DESC,id DESC LIMIT 1",
            (project_id, contracts.ENGINEERING_RESULT),
        ).fetchone()
        if engineering is not None:
            try:
                source_result = json.loads(engineering["payload"])
            except (ValueError, TypeError):
                source_result = {}
            reasons.extend(_project_source_problems(
                conn, project_id, source_result))

    work = conn.execute(
        "SELECT * FROM project_work_requests WHERE project_id=?"
        " ORDER BY created_at,task_id", (project_id,),
    ).fetchall()
    if not work:
        reasons.append("Project has no traceable Harness work")
    covered = set()
    replacements: dict[int, list[int]] = {}
    for candidate in work:
        candidate_task = harness_conn.execute(
            "SELECT validation_requirements FROM tasks WHERE id=?",
            (candidate["task_id"],)).fetchone()
        if candidate_task is None:
            continue
        replaced = json.loads(candidate_task[0]).get("supersedes_task_id")
        if isinstance(replaced, int):
            replacements.setdefault(replaced, []).append(candidate["task_id"])
    for row in work:
        task = harness_conn.execute("SELECT * FROM tasks WHERE id=?",
                                    (row["task_id"],)).fetchone()
        if task is None:
            reasons.append(f"Task #{row['task_id']} is missing")
            continue
        for finding in tasks.open_findings(harness_conn, task["id"]):
            if finding["severity"] in {"blocker", "major"}:
                reasons.append(f"Finding #{finding['id']} remains unresolved")
        if not row["required_for_delivery"]:
            continue
        if row["expected_artifact_kind"] == "ARTIFACT_REVIEW_REPORT":
            # A governed read-only Review is evidence *about* its exact target;
            # it does not produce a second Project Artifact containing the
            # same verdict. Historical target versions remain auditable, while
            # only the current target can satisfy delivery.
            refs = tasks.validation(task).get("artifact_refs", [])
            if len(refs) != 1:
                reasons.append(f"Task #{task['id']} Review target is invalid")
                continue
            target = conn.execute(
                "SELECT * FROM project_artifact_links WHERE project_id=?"
                " AND link_id=?", (project_id, refs[0]),
            ).fetchone()
            if target is None:
                reasons.append(f"Task #{task['id']} Review target is missing")
                continue
            latest_target = conn.execute(
                "SELECT link_id FROM project_artifact_links WHERE project_id=?"
                " AND logical_kind=? ORDER BY version DESC LIMIT 1",
                (project_id, target["logical_kind"]),
            ).fetchone()
            if latest_target is not None and latest_target["link_id"] != target["link_id"]:
                continue
            covered.update(json.loads(row["covers_json"]))
            if not _review_current(conn, harness_conn, harness_gate, Path(root),
                                   task["id"], target["link_id"]):
                if not _compatible_current_artifact_review(
                        conn, harness_conn, root, task, target["link_id"]):
                    reasons.append(f"Task #{task['id']} current Artifact Review is ineligible")
            continue
        if _resolved_rework_successor(conn, harness_conn, Path(root), project_id,
                                      task["id"], row["expected_artifact_kind"]) is not None:
            covered.update(json.loads(row["covers_json"]))
            continue
        if conn.execute(
                "SELECT 1 FROM project_rework WHERE original_task_id=? OR affected_link_id IN "
                "(SELECT link_id FROM project_artifact_links WHERE project_id=? "
                "AND producer_task_id=? AND logical_kind=?) LIMIT 1",
                (task["id"], project_id, task["id"], row["expected_artifact_kind"])
        ).fetchone() is not None:
            # An explicit correction lineage must pass the exact chain check.
            # Generic version/Task succession must never bypass its rejection.
            reasons.append(f"Task #{task['id']} current Rework lineage is ineligible")
            continue
        latest_same_kind = conn.execute(
            "SELECT * FROM project_artifact_links WHERE project_id=?"
            " AND logical_kind=? ORDER BY version DESC LIMIT 1",
            (project_id, row["expected_artifact_kind"]),
        ).fetchone()
        if latest_same_kind is not None and latest_same_kind["producer_task_id"] != task["id"]:
            previous = conn.execute(
                "SELECT MAX(version) FROM project_artifact_links WHERE project_id=?"
                " AND logical_kind=? AND producer_task_id=?",
                (project_id, row["expected_artifact_kind"], task["id"]),
            ).fetchone()[0]
            successor_work = _work_row(conn, latest_same_kind["producer_task_id"])
            successor_task = harness_conn.execute(
                "SELECT status,acceptance_criteria FROM tasks WHERE id=?",
                (latest_same_kind["producer_task_id"],),
            ).fetchone()
            if (previous is not None and latest_same_kind["version"] > previous
                    and successor_work is not None
                    and successor_work["project_id"] == project_id
                    and successor_work["required_for_delivery"]
                    and successor_work["required_capability"] == row["required_capability"]
                    and successor_task is not None
                    and successor_task["status"] == "COMPLETED"
                    and (set(json.loads(task["acceptance_criteria"])) <= set(
                        json.loads(successor_task["acceptance_criteria"])) or
                        _current_review_covers_criteria(conn, harness_conn, root,
                            latest_same_kind["link_id"],
                            set(json.loads(task["acceptance_criteria"]))))
                    and set(json.loads(row["covers_json"])) <= set(
                        json.loads(successor_work["covers_json"]))):
                # Same-capability version succession retains all acceptance
                # coverage. The current producer is evaluated separately;
                # unresolved Findings on this historical Task were checked
                # above and are never hidden by succession.
                covered.update(json.loads(row["covers_json"]))
                continue
        successor_ids = replacements.get(task["id"], [])
        if len(successor_ids) == 1:
            successor = harness_conn.execute("SELECT * FROM tasks WHERE id=?",
                                             (successor_ids[0],)).fetchone()
            successor_validation = tasks.validation(successor) if successor else {}
            linked_finding = harness_conn.execute(
                "SELECT resolved FROM findings WHERE id=? AND task_id=?",
                (successor_validation.get("rework_finding_id"), task["id"])
            ).fetchone()
            successor_work = _work_row(conn, successor_ids[0])
            original_criteria = set(json.loads(task["acceptance_criteria"]))
            old_binding = {item for item in original_criteria if re.fullmatch(
                r"Bind ProductSpec-[A-Za-z0-9]+ and DesignSpec-[A-Za-z0-9]+",
                item)}
            successor_criteria = (set(json.loads(successor["acceptance_criteria"]))
                                  if successor is not None else set())
            successor_refs = successor_validation.get("artifact_refs", [])
            binding_links = ([conn.execute(
                "SELECT artifact_id,logical_kind FROM project_artifact_links"
                " WHERE project_id=? AND link_id=?", (project_id, ref)
            ).fetchone() for ref in successor_refs]
                             if len(successor_refs) == 2 else [])
            product_ids = [item["artifact_id"] for item in binding_links
                           if item is not None and item["logical_kind"] == "PRODUCT_SPEC"]
            design_refs = [ref for ref, item in zip(successor_refs, binding_links)
                           if item is not None and item["logical_kind"] == "DESIGN_SPEC"]
            updated_binding = (not old_binding or
                               (len(old_binding) == 1 and len(product_ids) == 1
                                and len(design_refs) == 1 and any(
                                    product_ids[0] in item and design_refs[0] in item
                                    for item in successor_criteria)))
            if (successor is not None and successor["status"] == "COMPLETED"
                    and successor_work is not None
                    and successor_work["project_id"] == project_id
                    and successor_work["required_for_delivery"]
                    and successor_work["expected_artifact_kind"] ==
                    row["expected_artifact_kind"]
                    and successor_work["required_capability"] ==
                    row["required_capability"]
                    and set(json.loads(row["covers_json"])) <= set(
                        json.loads(successor_work["covers_json"]))
                    and original_criteria - old_binding <= successor_criteria
                    and updated_binding
                    and linked_finding is not None and linked_finding["resolved"]):
                # The replacement is separately required and evaluated below.
                covered.update(json.loads(row["covers_json"]))
                continue
        covered.update(json.loads(row["covers_json"]))
        if task["status"] != "COMPLETED":
            reasons.append(f"Task #{task['id']} is {task['status']}")
            continue
        links = conn.execute(
            "SELECT * FROM project_artifact_links WHERE project_id=?"
            " AND logical_kind=? ORDER BY version DESC",
            (project_id, row["expected_artifact_kind"]),
        ).fetchall()
        if not links:
            result = harness_gate.evaluate(harness_conn, task["id"], Path(root))
            if not result.ok:
                reasons.append(f"Task #{task['id']} Gate: {'; '.join(result.reasons)}")
            reasons.append(f"Task #{task['id']} lacks required "
                           f"{row['expected_artifact_kind']} Artifact")
            continue
        latest = links[0]
        superseded_by_rework = latest["producer_task_id"] != task["id"]
        sanctioned_rework = (conn.execute(
            "SELECT 1 FROM project_rework WHERE project_id=?"
            " AND original_task_id=? AND rework_task_id=? AND revised_link_id=?",
            (project_id, task["id"], latest["producer_task_id"],
             latest["link_id"])).fetchone() is not None
            if superseded_by_rework else False)
        if superseded_by_rework and not sanctioned_rework:
            reasons.append(f"Task #{task['id']} latest Artifact is from unrelated work")
            continue
        # The old Task's completion is historical. Once an exact canonical
        # rework supersedes its Artifact, the rework producer (also required
        # work below) must pass the *current* Gate; the original v1 Review is
        # not a Review of v2 and need not be fresh against v2 source bytes.
        if not superseded_by_rework and latest["project_source_fingerprint"] is not None:
            result = harness_gate.evaluate(harness_conn, task["id"], Path(root))
            if not result.ok:
                reasons.append(f"Task #{task['id']} Gate: {'; '.join(result.reasons)}")
        try:
            artifact_link(conn, root, latest["link_id"],
                          require_current_source=True)
        except DeliverySpineError as exc:
            reasons.append(f"Artifact {latest['link_id']}: {exc}")
            continue
        reviews = conn.execute(
            "SELECT review_task_id FROM project_artifact_reviews"
            " WHERE link_id=?",
            (latest["link_id"],),
        ).fetchall()
        if not reviews:
            reasons.append(f"Artifact {latest['link_id']} v{latest['version']}"
                           " has no governed Review")
        elif not any(_review_current(conn, harness_conn, harness_gate, Path(root),
                                     review["review_task_id"], latest["link_id"])
                     for review in reviews):
            reasons.append(f"Artifact {latest['link_id']} Review is stale")
    missing = set(request["contract"]["project_acceptance_criteria"]) - covered
    if missing:
        reasons.append("Project acceptance criteria uncovered: "
                       + ", ".join(sorted(missing)))
    required_kinds = set(request["contract"]["required_artifacts"])
    candidates = {kind: _required_artifact_candidates(conn, project_id, kind)
                  for kind in required_kinds}
    for kind in sorted(required_kinds):
        if not candidates[kind]:
            reasons.append(f"required Project Artifact {kind} is missing")
    for kind, latest in [(kind, row) for kind in sorted(required_kinds)
                         for row in candidates[kind]]:
        try:
            artifact_link(conn, root, latest["link_id"])
        except DeliverySpineError as exc:
            reasons.append(f"required Project Artifact {kind} is stale: {exc}")
            continue
        producer_work = _work_row(conn, latest["producer_task_id"])
        producer = harness_conn.execute(
            "SELECT status FROM tasks WHERE id=?",
            (latest["producer_task_id"],)).fetchone()
        if (producer_work is None or producer_work["project_id"] != project_id
                or producer is None or producer["status"] != "COMPLETED"):
            reasons.append(f"required Project Artifact {kind} producer Task"
                           f" #{latest['producer_task_id']} is incomplete")
            continue
        if latest["project_source_fingerprint"] is not None:
            producer_gate = harness_gate.evaluate(
                harness_conn, latest["producer_task_id"], Path(root))
            if not producer_gate.ok:
                reasons.append(f"required Project Artifact {kind} producer Task"
                               f" #{latest['producer_task_id']} Gate: "
                               + "; ".join(producer_gate.reasons))
                continue
        reviews = conn.execute(
            "SELECT review_task_id FROM project_artifact_reviews"
            " WHERE link_id=?",
            (latest["link_id"],),
        ).fetchall()
        if not any(_review_current(conn, harness_conn, harness_gate, Path(root),
                                   item["review_task_id"], latest["link_id"])
                   for item in reviews):
            reasons.append(f"required Project Artifact {kind} v{latest['version']}"
                           " lacks a current governed Review")
    for rework in conn.execute(
        "SELECT * FROM project_rework WHERE project_id=?", (project_id,)
    ):
        finding = harness_conn.execute("SELECT resolved FROM findings WHERE id=?",
                                       (rework["finding_id"],)).fetchone()
        if finding is None or not finding["resolved"]:
            reasons.append(f"Rework Finding #{rework['finding_id']} is unresolved")
        if rework["revised_link_id"] is None:
            reasons.append(f"Rework Finding #{rework['finding_id']} lacks revised Artifact")
            continue
        try:
            revised = artifact_link(conn, root, rework["revised_link_id"])
        except DeliverySpineError as exc:
            reasons.append(f"Rework Finding #{rework['finding_id']} Artifact: {exc}")
            continue
        if (revised["project_id"] != project_id or
                revised["producer_task_id"] != rework["rework_task_id"]):
            reasons.append(f"Rework Finding #{rework['finding_id']} Artifact is not"
                           " from its rework Task")
        reviews = conn.execute(
            "SELECT review_task_id FROM project_artifact_reviews"
            " WHERE link_id=?",
            (rework["revised_link_id"],),
        ).fetchall()
        latest_revised = conn.execute(
            "SELECT link_id FROM project_artifact_links WHERE project_id=?"
            " AND logical_kind=? ORDER BY version DESC LIMIT 1",
            (project_id, revised["logical_kind"]),
        ).fetchone()
        if latest_revised is not None and latest_revised["link_id"] != revised["link_id"]:
            # The Finding remains resolved against its exact historical
            # correction. Current delivery is evaluated against the successor
            # version, never against a historical Review as if it covered it.
            continue
        if not any(_review_current(conn, harness_conn, harness_gate, Path(root),
                                   item["review_task_id"], rework["revised_link_id"])
                   for item in reviews):
            reasons.append(f"Rework Finding #{rework['finding_id']} revised Artifact"
                           " lacks a current governed Review")
    from .browser_quality import quality_delivery_reasons
    reasons.extend(quality_delivery_reasons(conn, harness_conn, Path(root),
                                            project_id))
    from engineering_quality.delivery import engineering_quality_reasons
    reasons.extend(engineering_quality_reasons(
        conn, harness_conn, Path(root), project_id,
        harness_gate=harness_gate,
        review_current=_review_current))
    return reasons


def _governed_artifact_review_body(harness_conn: sqlite3.Connection, root: Path,
                                   target: dict, review_task_id: int) -> dict | None:
    """Read the exact promoted independent CodeReview, never a later handoff."""
    try:
        review_task = harness_conn.execute(
            "SELECT * FROM tasks WHERE id=?", (review_task_id,)).fetchone()
        if (review_task is not None and
                tasks.execution_mode(review_task) == "READ_ONLY_REPORT"):
            from .adapters.engineering import harness_read_only_results as read_only_results
            rows = harness_conn.execute(
                "SELECT * FROM task_results WHERE task_id=?", (review_task_id,)
            ).fetchall()
            if (len(rows) != 1 or not all(item["ok"] for item in
                    read_only_results.evaluate_result(
                        harness_conn, root=root, task_id=review_task_id,
                        historical_semantic_target=(
                            target["project_source_fingerprint"] is None)))):
                return None
            package = json.loads(rows[0]["fact_package_json"])
            review = json.loads(rows[0]["review_payload_json"])
            facts = package.get("facts", {})
            product = facts.get("product_review")
            artifact = facts.get("artifact_review")
            binding = (product or artifact or {}).get("binding")
            if (not isinstance(binding, dict) or
                    binding.get("project_id") != target["project_id"] or
                    binding.get("target_link_id") != target["link_id"] or
                    binding.get("target_artifact_sha256") != target["artifact_sha256"]):
                return None
            if product is not None:
                return {"verdict": review.get("product_verdict"),
                        "findings": review.get("product_findings")}
            return {"verdict": review.get("artifact_verdict"),
                    "findings": review.get("artifact_findings")}
        promotions = harness_conn.execute(
            "SELECT supervisor_run_id,review_run_id FROM"
            " supervisor_outcome_promotions WHERE task_id=?",
            (review_task_id,),
        ).fetchall()
        if len(promotions) != 1 or promotions[0]["review_run_id"] is None:
            return None
        review_run = harness_conn.execute(
            "SELECT kind,result,task_id FROM runs WHERE id=?",
            (promotions[0]["review_run_id"],),
        ).fetchone()
        if (review_run is None or review_run["kind"] != "review" or
                review_run["result"] != "pass" or
                review_run["task_id"] != review_task_id):
            return None
        run_id = promotions[0]["supervisor_run_id"]
        from .adapters.engineering import harness_source_root
        runs_dir = _canonical_runs_dir(harness_source_root.for_task(
            harness_conn, root, review_task_id))
        telemetry_paths = list(runs_dir.glob(f"*-{run_id}.json"))
        handoff_paths = list(runs_dir.glob(f"*-{run_id}-handoff.json"))
        if len(telemetry_paths) != 1 or len(handoff_paths) != 1:
            return None
        telemetry = json.loads(telemetry_paths[0].read_text(encoding="utf-8"))
        raw_handoff = handoff_paths[0].read_bytes()
        if (telemetry.get("run_id") != run_id or
                telemetry.get("task_id") != review_task_id or
                hashlib.sha256(raw_handoff).hexdigest() !=
                telemetry.get("handoff_sha256")):
            return None
        handoff = json.loads(raw_handoff)
        items = [item for item in handoff.get("artifacts", [])
                 if isinstance(item, dict) and item.get("kind") == "CodeReview"]
        if len(items) != 1 or not isinstance(items[0].get("body"), dict):
            return None
        body = items[0]["body"]
        execution = body.get("_execution") or {}
        assignment = execution.get("runtime_assignment") or {}
        matches = [item for item in durable.list_runtime_assignments(root=root)
                   if item.get("assignment_id") == assignment.get("assignment_id")]
        if (len(matches) != 1 or matches[0].get("task_id") != review_task_id or
                matches[0].get("run_id") != run_id or
                matches[0].get("role") != "INTERNAL_REVIEWER" or
                matches[0].get("provider_session_ref") !=
                assignment.get("provider_session_ref")):
            return None
        if (body.get("target_link_id") != target["link_id"] or
                body.get("target_artifact_sha256") != target["artifact_sha256"]):
            return None
        return body
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
        return None


def _governed_artifact_verdict(harness_conn: sqlite3.Connection, root: Path,
                               target: dict, review_task_id: int) -> bool:
    body = _governed_artifact_review_body(harness_conn, root, target,
                                          review_task_id)
    return body is not None and body.get("verdict") == "PASS"


def record_product_review_findings(
    conn: sqlite3.Connection, harness_conn: sqlite3.Connection, root: Path,
    *, link_id: str, review_task_id: int,
) -> list[int]:
    """Turn an exact governed PRODUCT FAIL into Findings on the Plan producer."""
    link = artifact_link(conn, root, link_id)
    if _kind(link["logical_kind"]) != _kind("PRODUCT_SPEC"):
        raise DeliverySpineError("Product Review must target ProductSpec")
    work = _work_row(conn, review_task_id)
    task = harness_conn.execute("SELECT * FROM tasks WHERE id=?",
                                (review_task_id,)).fetchone()
    from .adapters.engineering import harness_gate
    from engineering_quality.perspectives import perspective
    selected = tasks.validation(task).get("engineering_review_perspective") if task else None
    product = perspective("PRODUCT")
    if (work is None or work["project_id"] != link["project_id"] or
            work["required_capability"] != "quality.review" or
            work["expected_artifact_kind"] != "ARTIFACT_REVIEW_REPORT" or
            link_id not in json.loads(work["artifact_refs_json"]) or
            review_task_id == link["producer_task_id"] or
            task is None or task["status"] != "COMPLETED" or
            tasks.validation(task).get("artifact_review_target") != {
                "link_id": link["link_id"],
                "artifact_sha256": link["artifact_sha256"]} or
            selected != {"name": "PRODUCT", "version": product.version,
                         "criteria": list(product.criteria)} or
            not harness_gate.evaluate(harness_conn, review_task_id, root).ok):
        raise DeliverySpineError("eligible independent Product Review is required")
    body = _governed_artifact_review_body(harness_conn, Path(root), link,
                                          review_task_id)
    findings = body.get("findings") if body else None
    if (body is None or body.get("verdict") != "FAIL" or
            not isinstance(findings, list) or not findings or
            any(not isinstance(item, str) or not item.strip() for item in findings)):
        raise DeliverySpineError("exact governed Product Review FAIL is required")
    created: list[int] = []
    for detail in findings:
        evidence = json.dumps({"kind": "PRODUCT_REVIEW_FAIL",
                               "link_id": link_id, "review_task_id": review_task_id,
                               "artifact_sha256": link["artifact_sha256"],
                               "detail": detail}, ensure_ascii=False,
                              sort_keys=True, separators=(",", ":"))
        existing = harness_conn.execute(
            "SELECT id FROM findings WHERE task_id=? AND evidence=?",
            (link["producer_task_id"], evidence)).fetchone()
        created.append(int(existing["id"]) if existing else tasks.add_finding(
            harness_conn, int(link["producer_task_id"]), "acceptance", "major",
            detail, evidence=evidence))
    return created


def _governed_browser_verdict(harness_conn: sqlite3.Connection, root: Path,
                              target: dict, review_task_id: int) -> bool:
    """Reuse the Stage C read-only TaskResult/ResultReview, never a label."""
    try:
        from .adapters.engineering import harness_read_only_results as read_only_results
        from . import db as company_db
        from .browser_quality import browser_report

        task = harness_conn.execute("SELECT * FROM tasks WHERE id=?",
                                    (review_task_id,)).fetchone()
        if task is None or tasks.execution_mode(task) != "READ_ONLY_REPORT":
            return False
        expected = tasks.validation(task).get("quality_review_target")
        if not isinstance(expected, dict):
            return False
        rows = harness_conn.execute("SELECT * FROM task_results WHERE task_id=?",
                                    (review_task_id,)).fetchall()
        if len(rows) != 1 or not all(item["ok"] for item in
                                     read_only_results.evaluate_result(
                                         harness_conn, root=root,
                                         task_id=review_task_id)):
            return False
        package = json.loads(rows[0]["fact_package_json"])
        review = json.loads(rows[0]["review_payload_json"])
        execution = review.get("_execution") or {}
        attached = execution.get("attached_images")
        if (package.get("facts", {}).get("browser_quality", {}).get("target") !=
                expected or review.get("verdict") != "PASS" or
                review.get("quality_dimension") != expected["dimension"] or
                review.get("report_link_id") != target["link_id"] or
                review.get("evidence_sha256") != expected["evidence_sha256"] or
                review.get("screenshot_sha256s") != expected["screenshots"] or
                review.get("blocking_reasons") != [] or
                not isinstance(attached, list) or
                [item.get("sha256") for item in attached] !=
                expected["screenshots"]):
            return False
        with sqlite3.connect(
                f"file:{company_db.db_path(root)}?mode=ro", uri=True) as company_conn:
            company_conn.row_factory = sqlite3.Row
            report = browser_report(company_conn, root, target["link_id"])
        paths = [str((Path(report["payload"]["evidence_path"]).parent /
                      item["screenshot"]).resolve().relative_to(root.resolve()))
                 for item in report["result"]["captures"]]
        # Early cross-root Codex attachment metadata used the browser-runs
        # directory as its relative base. Both encodings identify the exact
        # same verified screenshots; hashes and report binding above still
        # have to match before either is accepted.
        browser_runs = (Path(root).resolve() / "_workspace" /
                        "browser-qa" / "runs")
        legacy_paths = [str((Path(report["payload"]["evidence_path"]).parent /
                             item["screenshot"]).resolve().relative_to(browser_runs))
                        for item in report["result"]["captures"]]
        attached_paths = [item.get("repo_path") for item in attached]
        return (attached_paths in (paths, legacy_paths) and
                report["evidence_sha256"] == expected["evidence_sha256"] and
                target["artifact_sha256"] ==
                tasks.validation(task)["artifact_review_target"]["artifact_sha256"])
    except (OSError, ValueError, TypeError, KeyError, sqlite3.Error):
        return False


def _artifact_review_verdict(harness_conn: sqlite3.Connection, root: Path,
                             target: dict, review_task_id: int) -> bool:
    task = harness_conn.execute("SELECT * FROM tasks WHERE id=?",
                                (review_task_id,)).fetchone()
    if task is None:
        return False
    if tasks.validation(task).get("quality_review_target") is not None:
        return _governed_browser_verdict(harness_conn, root, target,
                                         review_task_id)
    return _governed_artifact_verdict(harness_conn, root, target,
                                      review_task_id)


def record_artifact_review_findings(
    conn: sqlite3.Connection, harness_conn: sqlite3.Connection, root: Path,
    *, link_id: str, review_task_id: int,
) -> list[int]:
    """Turn a governed exact Artifact Review FAIL into canonical Findings."""
    link = artifact_link(conn, root, link_id, require_current_source=True)
    work = _work_row(conn, review_task_id)
    task = harness_conn.execute(
        "SELECT * FROM tasks WHERE id=?", (review_task_id,)).fetchone()
    from .adapters.engineering import harness_gate
    if (work is None or work["project_id"] != link["project_id"] or
            work["required_capability"] != "quality.review" or
            work["expected_artifact_kind"] != "ARTIFACT_REVIEW_REPORT" or
            json.loads(work["artifact_refs_json"]) != [link_id] or
            review_task_id == link["producer_task_id"] or task is None or
            task["status"] != "COMPLETED" or
            tasks.execution_mode(task) != "READ_ONLY_REPORT" or
            tasks.validation(task).get("quality_review_target") is not None or
            tasks.validation(task).get("artifact_review_target") != {
                "link_id": link_id, "artifact_sha256": link["artifact_sha256"]} or
            not harness_gate.evaluate(harness_conn, review_task_id, Path(root)).ok):
        raise DeliverySpineError("eligible independent Artifact Review is required")
    body = _governed_artifact_review_body(harness_conn, Path(root), link,
                                          review_task_id)
    findings = body.get("findings") if body else None
    if (body is None or body.get("verdict") != "FAIL" or
            not isinstance(findings, list) or not findings or
            any(not isinstance(item, str) or not item.strip() for item in findings)):
        raise DeliverySpineError("exact governed Artifact Review FAIL is required")
    created = []
    for detail in findings:
        evidence = json.dumps({"kind": "ARTIFACT_REVIEW_FAIL",
                               "link_id": link_id, "review_task_id": review_task_id,
                               "artifact_sha256": link["artifact_sha256"],
                               "detail": detail}, ensure_ascii=False,
                              sort_keys=True, separators=(",", ":"))
        existing = harness_conn.execute(
            "SELECT id FROM findings WHERE task_id=? AND evidence=?",
            (link["producer_task_id"], evidence)).fetchone()
        created.append(int(existing["id"]) if existing else tasks.add_finding(
            harness_conn, int(link["producer_task_id"]), "acceptance", "major",
            detail, evidence=evidence))
    return created


def current_reviewed_project_design_id(conn: sqlite3.Connection, root: Path,
                                       project_id: int) -> str | None:
    """Latest exact Project Design identity, only with an eligible governed Review.

    This Project Artifact owner already evaluates the delivery Review contract.
    Legacy Company freshness can ask for that identity without opening Harness
    state itself or reimplementing Review eligibility.
    """
    link = conn.execute(
        "SELECT link_id,artifact_id FROM project_artifact_links WHERE"
        " project_id=? AND logical_kind='DESIGN_SPEC'"
        " ORDER BY version DESC LIMIT 1", (project_id,),
    ).fetchone()
    if link is None:
        return None
    reviews = conn.execute(
        "SELECT review_task_id FROM project_artifact_reviews WHERE project_id=?"
        " AND link_id=?", (project_id, link["link_id"]),
    ).fetchall()
    if not reviews:
        return None
    from .adapters.engineering import harness_gate
    try:
        with sqlite3.connect(
                f"file:{(Path(root) / '_workspace/harness.db').resolve()}?mode=ro",
                uri=True) as harness_conn:
            harness_conn.row_factory = sqlite3.Row
            harness_conn.execute("PRAGMA query_only=ON")
            if any(_review_current(conn, harness_conn, harness_gate, Path(root),
                                   review["review_task_id"], link["link_id"])
                   for review in reviews):
                return str(link["artifact_id"])
    except (OSError, sqlite3.Error, ValueError, DeliverySpineError):
        pass
    return None


def _review_current(conn, harness_conn, harness_gate, root: Path,
                    review_task_id: int, link_id: str) -> bool:
    row = harness_conn.execute("SELECT * FROM tasks WHERE id=?",
                               (review_task_id,)).fetchone()
    work = _work_row(conn, review_task_id)
    link = conn.execute("SELECT * FROM project_artifact_links"
                        " WHERE link_id=?", (link_id,)).fetchone()
    if link is not None and link["project_source_fingerprint"] is not None:
        try:
            artifact_link(conn, root, link_id, require_current_source=True)
        except DeliverySpineError:
            return False
    return bool(row is not None and work is not None and link is not None and
                work["project_id"] == link["project_id"] and
                work["required_capability"] == "quality.review" and
                work["expected_artifact_kind"] == "ARTIFACT_REVIEW_REPORT" and
                review_task_id != link["producer_task_id"] and
                row["status"] == "COMPLETED" and
                link_id in tasks.validation(row).get("artifact_refs", []) and
                tasks.validation(row).get("artifact_review_target") == {
                    "link_id": link["link_id"],
                    "artifact_sha256": link["artifact_sha256"]} and
                (link["project_source_fingerprint"] is None or
                 harness_gate.evaluate(harness_conn, review_task_id, root).ok) and
                _artifact_review_verdict(harness_conn, root, link,
                                          review_task_id))
