"""Read-only product-planning checks over the existing ProductSpec artifact.

The original SI request remains in project_requests.  ``planning`` is an
optional ProductSpec extension for new SI projects, not a second artifact or
project lifecycle.  Historical non-SI ProductSpecs retain their old contract.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .adapters.engineering import harness_tasks as tasks
from .clarifications import ClarificationError, answer_for, question_hash


BLOCKING = "BLOCKING"
NON_BLOCKING = "NON_BLOCKING"
RESOLVED = "RESOLVED"


def content_problems(spec: dict, request: dict) -> list[str]:
    """Check traceability and explicit uncertainty without judging product taste."""
    reasons: list[str] = []
    plan = spec.get("planning")
    if not isinstance(plan, dict):
        return ["PRODUCT_PLAN_MISSING"]
    if plan.get("request_id") != request["request_id"]:
        reasons.append("PRODUCT_PLAN_REQUEST_MISMATCH")
    original = request["contract"]
    if not str(spec.get("problem") or "").strip():
        reasons.append("PROBLEM_MISSING")
    if not str(plan.get("product_goal") or "").strip():
        reasons.append("PRODUCT_GOAL_MISSING")
    users = plan.get("target_users")
    if not isinstance(users, list) or not users or not all(
            isinstance(user, str) and user.strip() for user in users):
        reasons.append("TARGET_USERS_MISSING")
    scope = plan.get("scope")
    if not isinstance(scope, dict) or not all(
            isinstance(scope.get(key), list) and all(
                isinstance(value, str) and value.strip()
                for value in scope.get(key, [])) for key in
            ("must", "should", "later", "out_of_scope")):
        reasons.append("SCOPE_UNSTRUCTURED")
        scope = {}
    if not scope.get("must") or not scope.get("out_of_scope"):
        reasons.append("SCOPE_BOUNDARY_MISSING")
    declared_scope = spec.get("scope")
    declared_non_goals = spec.get("non_goals")
    if (not isinstance(declared_scope, list) or
            not all(isinstance(item, str) for item in declared_scope) or
            not isinstance(declared_non_goals, list) or
            not all(isinstance(item, str) for item in declared_non_goals) or
            set(scope.get("must", [])) != set(declared_scope) or
            not set(scope.get("out_of_scope", [])) <= set(declared_non_goals)):
        reasons.append("PRODUCT_SCOPE_MISMATCH")
    if set(scope.get("must", [])) & set(scope.get("out_of_scope", [])):
        reasons.append("SCOPE_CONFLICT")
    requirements = plan.get("requirements")
    if not isinstance(requirements, list) or not requirements:
        return reasons + ["REQUIREMENTS_MISSING"]
    ids: set[str] = set()
    covered_criteria: set[str] = set()
    for item in requirements:
        if not isinstance(item, dict):
            reasons.append("REQUIREMENT_INVALID")
            continue
        ref = item.get("id")
        if not isinstance(ref, str) or not ref or ref in ids:
            reasons.append("REQUIREMENT_ID_INVALID")
            continue
        ids.add(ref)
        if not str(item.get("statement") or "").strip():
            reasons.append(f"REQUIREMENT_EMPTY:{ref}")
        if item.get("basis") not in {"CLIENT", "DERIVED", "ASSUMPTION"}:
            reasons.append(f"REQUIREMENT_BASIS_MISSING:{ref}")
        if item.get("priority") not in {"MUST", "SHOULD", "LATER"}:
            reasons.append(f"REQUIREMENT_PRIORITY_MISSING:{ref}")
        criteria = item.get("acceptance_criteria")
        if item.get("priority") == "MUST" and (not isinstance(criteria, list)
                or not criteria or not all(isinstance(c, str) and c.strip()
                                       for c in criteria)):
            reasons.append(f"ACCEPTANCE_CRITERIA_MISSING:{ref}")
        linked = item.get("project_criteria")
        if (not isinstance(linked, list) or
                not all(isinstance(value, str) for value in linked) or
                not set(linked) <= set(
                    original["project_acceptance_criteria"])):
            reasons.append(f"PROJECT_CRITERIA_INVALID:{ref}")
        else:
            covered_criteria.update(linked)
    if set(original["project_acceptance_criteria"]) - covered_criteria:
        reasons.append("PROJECT_CRITERIA_UNCOVERED")
    flows = plan.get("user_flows")
    if not isinstance(flows, list) or not flows:
        reasons.append("USER_FLOW_MISSING")
    else:
        flow_coverage: set[str] = set()
        for flow in flows:
            if (not isinstance(flow, dict) or
                    not all(str(flow.get(key) or "").strip() for key in
                            ("actor", "goal", "entry", "success", "recovery")) or
                    not isinstance(flow.get("steps"), list) or not flow["steps"]):
                reasons.append("USER_FLOW_INVALID")
                continue
            refs = flow.get("requirement_ids")
            if (not isinstance(refs, list) or
                    not all(isinstance(value, str) for value in refs) or
                    not set(refs) <= ids):
                reasons.append("USER_FLOW_REQUIREMENT_MISMATCH")
            else:
                flow_coverage.update(refs)
        if any(item.get("priority") == "MUST" and item.get("id") not in flow_coverage
               for item in requirements if isinstance(item, dict)):
            reasons.append("CORE_REQUIREMENT_FLOW_UNCOVERED")
    if not isinstance(plan.get("questions"), list):
        reasons.append("QUESTIONS_INVALID")
    question_ids: set[str] = set()
    for question in (plan.get("questions") if isinstance(
            plan.get("questions"), list) else []):
        if not isinstance(question, dict) or not str(question.get("question") or "").strip():
            reasons.append("QUESTION_INVALID")
            continue
        try:
            question_hash(question)
        except ClarificationError:
            reasons.append("QUESTION_IDENTITY_INVALID")
            continue
        if question["id"] in question_ids:
            reasons.append("QUESTION_ID_DUPLICATE")
        question_ids.add(question["id"])
        if question.get("severity") == BLOCKING:
            if question.get("status") != RESOLVED:
                reasons.append("BLOCKING_CLARIFICATION_OPEN")
            elif not isinstance(question.get("answer_id"), str):
                reasons.append("BLOCKING_CLARIFICATION_UNVERIFIED")
        elif question.get("severity") not in {BLOCKING, NON_BLOCKING}:
            reasons.append("QUESTION_SEVERITY_INVALID")
    if not isinstance(plan.get("assumptions"), list):
        reasons.append("ASSUMPTIONS_INVALID")
    for assumption in (plan.get("assumptions") if isinstance(
            plan.get("assumptions"), list) else []):
        if (not isinstance(assumption, dict) or
                not str(assumption.get("statement") or "").strip() or
                not str(assumption.get("reason") or "").strip()):
            reasons.append("ASSUMPTION_INVALID")
    if not isinstance(plan.get("risks"), list):
        reasons.append("RISK_ASSESSMENT_MISSING")
    if not isinstance(plan.get("dependencies"), list):
        reasons.append("DEPENDENCY_ASSESSMENT_MISSING")
    return list(dict.fromkeys(reasons))


def planning_conditions(conn: sqlite3.Connection, harness_conn: sqlite3.Connection,
                        root: Path, project_id: int) -> list[str]:
    """Evaluate current ProductSpec and its exact governed Artifact Review."""
    from . import contracts
    from .delivery_spine import (DeliverySpineError, _kind, _review_current,
                                 artifact_link, project_request)
    from .adapters.engineering import harness_gate
    try:
        request = project_request(conn, project_id)
    except DeliverySpineError as exc:
        return [f"PROJECT_REQUEST_INVALID:{exc}"]
    row = conn.execute(
        "SELECT payload FROM artifacts WHERE project_id=? AND artifact_type=?"
        " ORDER BY id DESC LIMIT 1", (project_id, contracts.PRODUCT_SPEC)
    ).fetchone()
    if row is None:
        return ["PRODUCT_PLAN_MISSING"]
    try:
        spec = json.loads(row["payload"])
    except (ValueError, TypeError):
        return ["PRODUCT_PLAN_INVALID"]
    reasons = content_problems(spec, request)
    plan = spec.get("planning") if isinstance(spec.get("planning"), dict) else {}
    for question in plan.get("questions", []) if isinstance(
            plan.get("questions"), list) else []:
        if (isinstance(question, dict) and question.get("severity") == BLOCKING
                and question.get("status") == RESOLVED and
                isinstance(question.get("answer_id"), str) and
                answer_for(conn, project_id, question, question["answer_id"]) is None):
            reasons.append("BLOCKING_CLARIFICATION_UNVERIFIED")
    link = next((item for item in conn.execute(
        "SELECT * FROM project_artifact_links WHERE project_id=?"
        " ORDER BY version DESC", (project_id,))
        if _kind(item["logical_kind"]) == _kind(contracts.PRODUCT_SPEC)), None)
    if link is None or link["artifact_id"] != spec.get("artifact_id"):
        reasons.append("CURRENT_PRODUCT_PLAN_UNLINKED")
        return reasons
    try:
        artifact_link(conn, root, link["link_id"])
    except DeliverySpineError:
        reasons.append("CURRENT_PRODUCT_PLAN_STALE")
        return reasons
    producer = harness_conn.execute("SELECT * FROM tasks WHERE id=?",
                                    (link["producer_task_id"],)).fetchone()
    # A ProductSpec is Company-owned output.  The producer's canonical
    # COMPLETED transition is historical evidence that its Task Gate ran;
    # re-evaluating the generic source-code Gate after unrelated repository
    # edits would invalidate that history.  Current readiness still requires
    # a fresh task-bound test and the exact independent Product Review below.
    completed = (harness_conn.execute(
        "SELECT created_at FROM transitions WHERE task_id=? AND"
        " to_status='COMPLETED' AND actor='gate' ORDER BY id DESC LIMIT 1",
        (link["producer_task_id"],)).fetchone()
        if producer is not None else None)
    from .planning_completion import product_review_run
    review_run_id = product_review_run(harness_conn, root,
                                       int(link["producer_task_id"]))
    test = harness_conn.execute(
        "SELECT * FROM runs WHERE task_id=? AND kind='test'"
        " AND fingerprint=? ORDER BY id DESC LIMIT 1",
        (link["producer_task_id"], harness_gate.fingerprint.worktree_fingerprint(root)),
    ).fetchone()
    ordinary_gate = (harness_gate.evaluate(
        harness_conn, link["producer_task_id"], root).ok
        if producer is not None else False)
    artifact_review_completion = (
        completed is not None and review_run_id is not None and
        test is not None and test["result"] == "pass" and
        test["command"] == tasks.test_command(producer))
    if (producer is None or producer["status"] != "COMPLETED" or
            not (ordinary_gate or artifact_review_completion)):
        reasons.append("PRODUCT_PLANNING_TASK_INCOMPLETE")
    planning_work = conn.execute(
        "SELECT task_id FROM project_work_requests WHERE project_id=?"
        " AND required_capability IN ('product.plan','quality.review')",
        (project_id,),
    ).fetchall()
    for work in planning_work:
        for finding in tasks.open_findings(harness_conn, work["task_id"]):
            if finding["severity"] in {"blocker", "major"}:
                reasons.append("PLANNING_FINDING_OPEN")
                break
        review_task = harness_conn.execute(
            "SELECT * FROM tasks WHERE id=?", (work["task_id"],)
        ).fetchone()
        if (review_task is None or
                (tasks.validation(review_task).get(
                    "engineering_review_perspective") or {}).get("name") != "PRODUCT"):
            continue
        stored = harness_conn.execute(
            "SELECT * FROM task_results WHERE task_id=?", (work["task_id"],)
        ).fetchone()
        if stored is None:
            continue
        from .adapters.engineering import harness_read_only_results as read_only_results
        try:
            package = json.loads(stored["fact_package_json"])
            result = json.loads(stored["result_payload_json"])
            review = json.loads(stored["review_payload_json"])
            read_only_results.validate_payloads(package, result, review)
            if read_only_results.digest({"package": package, "result": result,
                                         "review": review}) != stored["artifact_hash"]:
                raise ValueError("Product Review evidence hash differs")
            if review.get("product_verdict") != "FAIL":
                continue
            binding = package["facts"]["product_review"]["binding"]
            if binding["project_id"] != project_id:
                raise ValueError("Product Review Project differs")
            prior = conn.execute(
                "SELECT * FROM project_artifact_links WHERE project_id=? AND link_id=?",
                (project_id, binding["target_link_id"]),
            ).fetchone()
            if (prior is None or prior["artifact_sha256"] !=
                    binding["target_artifact_sha256"]):
                raise ValueError("Product Review Artifact differs")
            for detail in review["product_findings"]:
                evidence = json.dumps({
                    "kind": "PRODUCT_REVIEW_FAIL",
                    "link_id": binding["target_link_id"],
                    "review_task_id": work["task_id"],
                    "artifact_sha256": binding["target_artifact_sha256"],
                    "detail": detail,
                }, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                finding = harness_conn.execute(
                    "SELECT id,resolved FROM findings WHERE task_id=? AND evidence=?",
                    (prior["producer_task_id"], evidence),
                ).fetchone()
                if finding is None:
                    reasons.append("PRODUCT_REVIEW_FINDING_MISSING")
                elif not finding["resolved"]:
                    reasons.append("PLANNING_FINDING_OPEN")
        except (ValueError, TypeError, KeyError, read_only_results.ResultRejected):
            reasons.append("PRODUCT_REVIEW_EVIDENCE_INVALID")
    pending_rework = conn.execute(
        "SELECT 1 FROM project_rework AS r"
        " JOIN project_artifact_links AS a ON a.link_id=r.affected_link_id"
        " WHERE r.project_id=? AND a.logical_kind IN ('PRODUCT_SPEC','ProductSpec')"
        " AND r.revised_link_id IS NULL LIMIT 1", (project_id,),
    ).fetchone()
    if pending_rework is not None:
        reasons.append("PLANNING_REWORK_PENDING")
    reviews = conn.execute(
        "SELECT review_task_id FROM project_artifact_reviews WHERE link_id=?",
        (link["link_id"],),
    ).fetchall()
    from engineering_quality.perspectives import perspective
    product_perspective = perspective("PRODUCT")
    def eligible(item) -> bool:
        task = harness_conn.execute("SELECT * FROM tasks WHERE id=?",
                                    (item["review_task_id"],)).fetchone()
        if task is None:
            return False
        selected = tasks.validation(task).get("engineering_review_perspective") or {}
        return (selected.get("name") == "PRODUCT" and
                selected.get("version") == product_perspective.version and
                selected.get("criteria") == list(product_perspective.criteria) and
                _review_current(conn, harness_conn, harness_gate, root,
                                item["review_task_id"], link["link_id"]))
    if not any(eligible(item) for item in reviews):
        reasons.append("PRODUCT_REVIEW_MISSING_OR_STALE")
    return reasons


def planning_snapshot(conn: sqlite3.Connection, harness_conn: sqlite3.Connection,
                      project_id: int) -> dict:
    """Derived Phase 5 observations; never a Gate input or success claim."""
    from . import contracts
    from .delivery_spine import project_request

    request = project_request(conn, project_id)
    artifacts = [json.loads(row["payload"]) for row in conn.execute(
        "SELECT payload FROM artifacts WHERE project_id=? AND artifact_type=?"
        " ORDER BY id", (project_id, contracts.PRODUCT_SPEC))]
    current = artifacts[-1] if artifacts else {}
    plan = current.get("planning") if isinstance(current.get("planning"), dict) else {}
    work = conn.execute(
        "SELECT task_id,required_capability,artifact_refs_json FROM"
        " project_work_requests WHERE project_id=? ORDER BY task_id",
        (project_id,),
    ).fetchall()
    producer_ids = [int(row["task_id"]) for row in work
                    if row["required_capability"] == "product.plan"]
    review_ids = [int(row["task_id"]) for row in work
                  if row["required_capability"] == "quality.review" and
                  any(ref in {item["link_id"] for item in conn.execute(
                      "SELECT link_id FROM project_artifact_links WHERE project_id=?"
                      " AND logical_kind IN ('PRODUCT_SPEC','ProductSpec')",
                      (project_id,))} for ref in json.loads(row["artifact_refs_json"]))]
    finding_count = 0
    for task_id in producer_ids + review_ids:
        finding_count += int(harness_conn.execute(
            "SELECT COUNT(*) FROM findings WHERE task_id=?", (task_id,)
        ).fetchone()[0])
    rework_count = int(conn.execute(
        "SELECT COUNT(*) FROM project_rework AS r JOIN project_artifact_links AS a"
        " ON a.link_id=r.affected_link_id WHERE r.project_id=?"
        " AND a.logical_kind IN ('PRODUCT_SPEC','ProductSpec')", (project_id,)
    ).fetchone()[0])
    first_pass = "NOT_AVAILABLE"
    main = next((row[2] for row in conn.execute("PRAGMA database_list")
                 if row[1] == "main"), "")
    if main:
        from .delivery_spine import _governed_artifact_review_body
        root = Path(main).resolve().parent.parent
        for task_id in review_ids:
            review_task = harness_conn.execute(
                "SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
            if review_task is None or (tasks.validation(review_task).get(
                    "engineering_review_perspective") or {}).get("name") != "PRODUCT":
                continue
            target = tasks.validation(review_task).get("artifact_review_target") or {}
            if not isinstance(target, dict) or not target.get("link_id"):
                continue
            link = conn.execute(
                "SELECT * FROM project_artifact_links WHERE link_id=? AND project_id=?",
                (target["link_id"], project_id)).fetchone()
            if link is None:
                continue
            # Historical first-pass metrics must retain the original judgment
            # after a later Plan revision. This is observational only; the
            # authoritative Gate still requires the current fresh Review.
            from .adapters.engineering import harness_read_only_results as read_only_results
            stored = harness_conn.execute(
                "SELECT * FROM task_results WHERE task_id=?", (task_id,)
            ).fetchone()
            if stored is not None:
                try:
                    package = json.loads(stored["fact_package_json"])
                    result = json.loads(stored["result_payload_json"])
                    review = json.loads(stored["review_payload_json"])
                    read_only_results.validate_payloads(package, result, review)
                    binding = package["facts"]["product_review"]["binding"]
                    if (read_only_results.digest({"package": package,
                                                  "result": result,
                                                  "review": review}) ==
                            stored["artifact_hash"] and
                            binding["project_id"] == project_id and
                            binding["target_link_id"] == target["link_id"] and
                            binding["target_artifact_sha256"] ==
                            link["artifact_sha256"] and
                            review["product_verdict"] in {"PASS", "FAIL"}):
                        first_pass = review["product_verdict"]
                        break
                except (ValueError, TypeError, KeyError, read_only_results.ResultRejected):
                    pass
            body = _governed_artifact_review_body(harness_conn, root, dict(link),
                                                  task_id)
            if body is not None and body.get("verdict") in {"PASS", "FAIL"}:
                first_pass = body["verdict"]
                break
    return {
        "project_id": project_id, "request_id": request["request_id"],
        "current_product_spec_id": current.get("artifact_id"),
        "plan_versions": len(artifacts),
        "planning_tasks": len(producer_ids),
        "product_review_attempts": len(review_ids),
        "first_pass_product_review": first_pass,
        "planning_findings": finding_count,
        "planning_rework_tasks": rework_count,
        "assumptions": len(plan.get("assumptions", [])),
        "blocking_clarifications": sum(
            1 for question in plan.get("questions", [])
            if isinstance(question, dict) and question.get("severity") == BLOCKING
            and (question.get("status") != RESOLVED or
                 not isinstance(question.get("answer_id"), str) or
                 answer_for(conn, project_id, question,
                            question["answer_id"]) is None)),
        "requirements": len(plan.get("requirements", [])),
        "project_criteria_covered": len({criterion
            for requirement in plan.get("requirements", [])
            if isinstance(requirement, dict)
            for criterion in requirement.get("project_criteria", [])}),
    }
