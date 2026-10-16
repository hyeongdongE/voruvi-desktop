"""Evidence-checked immutable results for canonical read-only Tasks.

This module adds no Task state.  It builds a bounded fact package from the
canonical stores, validates a Supervisor report and independent report review,
and records one immutable TaskResult.  The existing Task lifecycle and
completion command remain authoritative.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
import sqlite3
import uuid

from . import db, durable, execution_authority, fingerprint, states, tasks


RESULT_KIND = "READ_ONLY_REPORT"
FACT_PACKAGE_KIND = "CanonicalFactPackage"
TASK_RESULT_KIND = "TaskResult"


def _sealed_context_link(conn, company, root: Path, link_id: str,
                         *, require_current_source: bool = False) -> dict:
    """Verify existing Company projection with protected Harness provenance.

    This read-only context check owns no Company state or adoption decision.
    Reuse the existing claim, source-root and artifact-assignment validators;
    never delegate Review-fact integrity to a nonprotected context function.
    """
    from .source_root import for_task
    try:
        row = company.execute("SELECT * FROM project_artifact_links WHERE link_id=?",
                              (link_id,)).fetchone()
        if row is None:
            raise ResultRejected("Context Artifact link is missing")
        link = dict(row)
        task = tasks.resolve_task(conn, link["producer_task_id"])
        if tasks.validation(task).get("project_id") != link["project_id"]:
            raise ResultRejected("Context Artifact producer is cross-Project")
        source = for_task(conn, root, task["id"])
        if require_current_source and link["project_source_fingerprint"] is not None:
            current = fingerprint.worktree_fingerprint(
                source, project_source=source != Path(root).resolve())
            if current != link["project_source_fingerprint"]:
                raise ResultRejected("Context Artifact Project source is stale")
        if link["origin"] == "COMPANY":
            material = company.execute("SELECT artifact_type,payload FROM artifacts"
                " WHERE project_id=? AND artifact_id=?",
                (link["project_id"], link["artifact_id"])).fetchone()
            if (material is None or link["handoff_path"] is not None or
                    hashlib.sha256(material["payload"].encode()).hexdigest() !=
                    link["artifact_sha256"]):
                raise ResultRejected("Context Company Artifact bytes changed")
            kind = material["artifact_type"]
        elif link["origin"] == "SUPERVISOR_HANDOFF":
            path = Path(link["handoff_path"]).resolve()
            home = Path(os.environ["SUPERVISOR_HOME"]) if os.environ.get("SUPERVISOR_HOME") else Path.home() / ".supervisor"
            identity = hashlib.sha256(str(source.resolve()).encode()).hexdigest()[:12]
            runs_dir = (home / "projects" / f"{source.name}-{identity}" / "runs").resolve()
            if path.parent != runs_dir:
                raise ResultRejected("Context handoff is outside canonical source runs")
            raw = path.read_bytes()
            handoff = json.loads(raw)
            artifacts = [a for a in handoff.get("artifacts", []) if
                         a.get("artifact_id") == link["artifact_id"]]
            if len(artifacts) != 1 or digest(artifacts[0]) != link["artifact_sha256"]:
                raise ResultRejected("Context handoff Artifact bytes changed")
            artifact = artifacts[0]
            assignments = execution_authority.runtime_assignments(root=root)
            actual = [a for a in assignments if
                      a.get("assignment_id") == link["producer_assignment_id"]]
            if len(actual) != 1:
                raise ResultRejected("Context producer assignment is missing")
            assignment = actual[0]
            run_id = assignment.get("run_id")
            execution_authority._artifact_assignment(artifact, assignments,
                task_id=task["id"], attempt=assignment["attempt_number"],
                unit_id=assignment["execution_unit_id"], run_id=run_id)
            promotions = conn.execute("SELECT * FROM supervisor_outcome_promotions"
                " WHERE task_id=? AND supervisor_run_id=?", (task["id"], run_id)).fetchall()
            telemetry_paths = list(runs_dir.glob(f"*-{run_id}.json"))
            if (len(promotions) != 1 or len(telemetry_paths) != 1 or
                    not path.name.endswith(f"-{run_id}-handoff.json")):
                raise ResultRejected("Context handoff lacks exact promoted outcome")
            promotion = promotions[0]
            claim = execution_authority.claim(conn, promotion["claim_id"])
            unit = durable.load_unit(promotion["execution_unit_id"], root=root)
            telemetry = json.loads(telemetry_paths[0].read_bytes())
            if (claim["task_id"] != task["id"] or
                    claim["execution_unit_id"] != assignment["execution_unit_id"] or
                    unit.get("claim_id") != claim["claim_id"] or unit.get("task_id") != task["id"] or
                    telemetry.get("task_id") != task["id"] or telemetry.get("run_id") != run_id or
                    telemetry.get("claim_id") != claim["claim_id"] or
                    telemetry.get("execution_unit_id") != assignment["execution_unit_id"] or
                    telemetry.get("handoff_sha256") != hashlib.sha256(raw).hexdigest()):
                raise ResultRejected("Context promoted claim/unit/handoff differs")
            if source != Path(root).resolve() and (
                    assignment.get("project_source_root") != str(source) or
                    telemetry.get("project_source_root") != str(source) or
                    not assignment.get("project_source_end_fingerprint")):
                raise ResultRejected("Context handoff Project source root differs")
            if link["project_source_fingerprint"] is not None and (
                    promotion["fingerprint"] != link["project_source_fingerprint"] or
                    telemetry.get("repository_fingerprint") != link["project_source_fingerprint"] or
                    (source != Path(root).resolve() and assignment.get(
                        "project_source_end_fingerprint") != link["project_source_fingerprint"])):
                raise ResultRejected("Context handoff promoted source lineage differs")
            kind = artifact["kind"]
        else:
            raise ResultRejected("Context Artifact origin is unsupported")
        normalize = lambda value: re.sub(r"[^A-Z0-9]", "", value.upper())
        expected = {"TEST_RESULT": "TestEvidence", "BACKEND_IMPLEMENTATION": "Implementation",
                    "FRONTEND_IMPLEMENTATION": "Implementation"}.get(link["logical_kind"], link["logical_kind"])
        if normalize(kind) not in {normalize(expected), normalize(link["logical_kind"])}:
            raise ResultRejected("Context Artifact kind differs")
        return link
    except (KeyError, TypeError, ValueError, OSError, sqlite3.Error,
            execution_authority.OutcomeRejected) as exc:
        raise ResultRejected("Context Artifact provenance is unavailable") from exc


def _test_result_producer_context(conn, root: Path, item: dict) -> dict:
    """Expose existing sealed QA lineage, not a new Test/Review verdict.

    Only secondary TEST_RESULT targets need this: their bytes are TestEvidence,
    not the producer's complete implementation contract or CodeReview. Other
    Artifact fact packages stay unchanged, so this cannot invalidate unrelated
    completed Artifact reviews merely by adding this projection.
    """
    from . import gate
    path = root / "_workspace" / "company.db"
    with sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True) as company:
        company.row_factory = sqlite3.Row
        link = _sealed_context_link(conn, company, root, item["link_id"], require_current_source=True)
        task = tasks.resolve_task(conn, link["producer_task_id"])
        validation = tasks.validation(task)
        if (link["project_id"] != item["project_id"] or
                link["artifact_id"] != item["artifact_id"] or
                link["artifact_sha256"] != item["sha256"] or
                link["origin"] != "SUPERVISOR_HANDOFF" or
                validation.get("project_id") != item["project_id"] or
                validation.get("required_capability") != "test.run" or
                task["status"] != states.COMPLETED or not
                gate.evaluate(conn, task["id"], root).ok):
            raise ResultRejected("Test result producer contract is ineligible")
        work = company.execute("SELECT artifact_refs_json FROM project_work_requests "
                               "WHERE project_id=? AND task_id=?",
                               (item["project_id"], task["id"])).fetchone()
        if not work or json.loads(work[0]) != validation.get("artifact_refs"):
            raise ResultRejected("Test result producer inputs changed")
        inputs = []
        for ref in json.loads(work[0]):
            upstream = _sealed_context_link(conn, company, root, ref)
            if upstream["project_id"] != item["project_id"]:
                raise ResultRejected("Test result producer input is cross-Project")
            latest = company.execute("SELECT link_id FROM project_artifact_links "
                "WHERE project_id=? AND logical_kind=? ORDER BY version DESC LIMIT 1",
                (item["project_id"], upstream["logical_kind"])).fetchone()
            inputs.append({key: upstream[key] for key in (
                "link_id", "artifact_id", "logical_kind", "version", "artifact_sha256",
                "project_source_fingerprint")})
            inputs[-1]["is_current_version"] = bool(latest and latest[0] == ref)
    # artifact_link above verifies the promoted handoff's immutable digest and
    # exact claim/assignment. Do not read a caller-supplied standalone review.
    handoff = json.loads(Path(link["handoff_path"]).read_bytes())
    native = [a for a in handoff.get("artifacts", [])
              if a.get("kind") == "CodeReview" and
              item["artifact_id"] in a.get("stands_on", [])]
    reviews = []
    source = link["project_source_fingerprint"]
    for artifact in native:
        binding = artifact.get("body", {}).get("_execution", {}).get("runtime_assignment", {})
        rows = conn.execute("SELECT p.*,r.summary FROM review_provenance p JOIN runs r "
            "ON r.id=p.review_run_id WHERE p.task_id=? AND r.result='pass' "
            "AND r.fingerprint=? AND p.target_fingerprint=? AND p.before_fingerprint=? "
            "AND p.after_fingerprint=? AND p.review_type='INDEPENDENT_AI_REVIEW'",
            (task["id"], source, source, source, source)).fetchall()
        for row in rows:
            if (f"CodeReview:{artifact['artifact_id']}" not in row["summary"] or
                    binding.get("assignment_id") != row["reviewer_assignment_id"] or
                    binding.get("task_id") != task["id"] or
                    binding.get("run_id") != row["supervisor_run_id"] or
                    binding.get("execution_unit_id") != row["execution_unit_id"] or
                    row["producer_assignment_id"] == row["reviewer_assignment_id"]):
                continue
            reviews.append({"review_run_id": row["review_run_id"],
                "review_type": row["review_type"], "source_fingerprint": source,
                "producer_assignment_id": row["producer_assignment_id"],
                "reviewer_assignment_id": row["reviewer_assignment_id"],
                "artifact": artifact})
    if not reviews:
        raise ResultRejected("Test result exact independent review context is missing")
    context = {"task_id": task["id"], "task_objective": task["objective"],
               "acceptance_criteria": tasks.criteria(task), "declared_inputs": inputs,
               "independent_reviews": reviews,
               "meaning": "Canonical recorded producer contract and sealed existing Review; not a new verdict"}
    if len(json.dumps(context, ensure_ascii=False).encode("utf-8")) > 24576:
        raise ResultRejected("Test result producer context exceeds bounded package budget")
    return context
RESULT_REVIEW_KIND = "ResultReview"
SUPPORTED = {"supported", "ok", "pass", "verified"}


class ResultRejected(RuntimeError):
    """The report could not be joined to exact current canonical evidence."""


def _canonical(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"))


def digest(value) -> str:
    return hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


def _verified_recapture_proof(conn, root: Path, row, proof: dict, original: dict) -> bool:
    """Revalidate real current report bytes, PNG and independent Review."""
    from . import gate
    from .source_root import for_task
    try:
        path = root / "_workspace" / "company.db"
        with sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True) as company:
            company.row_factory = sqlite3.Row
            current = _sealed_context_link(conn, company, root,
                proof["current_report"], require_current_source=True)
            latest = company.execute("SELECT link_id FROM project_artifact_links WHERE"
                " project_id=? AND logical_kind='BrowserQAReport' ORDER BY version DESC LIMIT 1",
                (current["project_id"],)).fetchone()
            if (current["origin"] != "COMPANY" or current["logical_kind"] != "BrowserQAReport" or
                    latest is None or latest[0] != current["link_id"]):
                return False
            body = json.loads(company.execute("SELECT payload FROM artifacts WHERE project_id=?"
                " AND artifact_id=?", (current["project_id"], current["artifact_id"])).fetchone()[0])
        review = tasks.resolve_task(conn, proof["independent_review_task_id"])
        qa = tasks.resolve_task(conn, current["producer_task_id"])
        validation = tasks.validation(review)
        if (review["status"] != states.COMPLETED or qa["status"] != states.COMPLETED or
                validation.get("project_id") != current["project_id"] or
                validation.get("artifact_refs") != [current["link_id"]] or
                validation.get("artifact_review_target") != {"link_id": current["link_id"],
                    "artifact_sha256": current["artifact_sha256"]}):
            return False
        if proof["dimension"] == "FUNCTIONAL":
            if (validation.get("engineering_review_perspective") or {}).get("name") != "CODE":
                return False
        else:
            target = validation.get("quality_review_target") or {}
            if (target.get("dimension") != proof["dimension"] or
                    target.get("report_link_id") != current["link_id"] or
                    target.get("evidence_sha256") != proof["current_evidence_sha256"] or
                    proof["corrected_screenshot_sha256"] not in target.get("screenshots", [])):
                return False
        evidence_path = Path(body["evidence_path"]).resolve()
        if not evidence_path.is_relative_to((root / "_workspace/browser-qa/runs").resolve()):
            return False
        raw = evidence_path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != proof["current_evidence_sha256"] or \
                body["evidence_sha256"] != proof["current_evidence_sha256"]:
            return False
        header = json.loads(raw)
        source = for_task(conn, root, qa["id"])
        if (header["project_id"] != current["project_id"] or header["qa_task_id"] != qa["id"] or
                header["producer_assignment_id"] != current["producer_assignment_id"] or
                header["app_source_root"] != str(source) or
                header["app_source_fingerprint"] != row["fingerprint"] or
                current["project_source_fingerprint"] != row["fingerprint"] or
                header["run_id"] != evidence_path.parent.name or
                body["implementation_link_id"] != original["implementation_link_id"] or
                header["implementation_link_id"] != body["implementation_link_id"]):
            return False
        result_raw = (evidence_path.parent / "browser-result.json").read_bytes()
        if hashlib.sha256(result_raw).hexdigest() != header["result_sha256"]:
            return False
        captures = [c for c in json.loads(result_raw)["captures"] if
                    c["screen"] == original["screen"] and c["state"] == original["state"] and
                    c["viewport"] == original["viewport"] and
                    c["screenshot_sha256"] == proof["corrected_screenshot_sha256"]]
        if len(captures) != 1 or captures[0].get("errors") or not captures[0].get(
                proof["dimension"].lower() + "_pass"):
            return False
        screenshot = (evidence_path.parent / captures[0]["screenshot"]).resolve()
        if not screenshot.is_relative_to(evidence_path.parent) or \
                hashlib.sha256(screenshot.read_bytes()).hexdigest() != proof["corrected_screenshot_sha256"]:
            return False
        return bool(gate.evaluate(conn, qa["id"], root).ok and
                    gate.evaluate(conn, review["id"], root).ok)
    except (ResultRejected, tasks.TaskError, KeyError, ValueError, TypeError, OSError, sqlite3.Error):
        return False


def _recapture_resolution_telemetry(conn, row, *, root: Path | None = None) -> bool:
    """Exclude only a sealed resolution of an unobserved browser capture failure.

    Unknown/provenance runs, tests, unresolved or malformed recaptures remain
    Review facts. This exception never suppresses actual observed product QA.
    """
    if (row["kind"] != "browser_finding_resolution" or
            row["command"] != "verify-exact-same-source-recapture"):
        return False
    try:
        proof = json.loads(row["summary"])
        if set(proof) != {"finding_id", "dimension", "original_report", "current_report",
                          "current_evidence_sha256", "corrected_screenshot_sha256",
                          "independent_review_task_id"}:
            return False
        if (proof["dimension"] not in {"FUNCTIONAL", "RESPONSIVE", "ACCESSIBILITY"} or
                proof["original_report"] == proof["current_report"] or
                not all(isinstance(proof[k], str) and re.fullmatch(r"[0-9a-f]{64}", proof[k])
                        for k in ("current_evidence_sha256", "corrected_screenshot_sha256"))):
            return False
        finding = conn.execute("SELECT * FROM findings WHERE id=?",
                               (proof["finding_id"],)).fetchone()
        if finding is None or not finding["resolved"] or finding["task_id"] != row["task_id"]:
            return False
        original = json.loads(finding["evidence"])
        return bool(root is not None and original.get("kind") == "BROWSER_DETERMINISTIC_QA_FAIL" and
                    original.get("dimension") == proof["dimension"] and
                    original.get("report_link_id") == proof["original_report"] and
                    original.get("observed") == [] and not original.get("screenshot_sha256") and
                    conn.execute("SELECT 1 FROM finding_resolutions WHERE finding_id=?"
                        " AND task_id=? AND evidence_run=? AND fingerprint=?",
                        (finding["id"], row["task_id"], row["id"], row["fingerprint"])).fetchone() and
                    _verified_recapture_proof(conn, Path(root).resolve(), row, proof, original))
    except (ValueError, TypeError, KeyError, sqlite3.Error):
        return False


def _project_fact(root: Path, project_id: int | None) -> dict | None:
    path = root / "_workspace" / "company.db"
    if project_id is None or not path.is_file():
        return None
    uri = f"file:{path.resolve()}?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True)
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT id,name,state,created_at,updated_at FROM projects WHERE id=?",
            (int(project_id),),
        ).fetchone()
    except sqlite3.Error:
        return None
    finally:
        if "conn" in locals():
            conn.close()
    return dict(row) if row is not None else None


def _adoption_baseline_paths(root: Path, targets: list[dict]) -> dict[str, str | None]:
    """Give the Reviewer the actual prior bytes, or an explicit new-file marker."""
    from . import trust_root_adoption
    subjects = set(trust_root_adoption.self_integrity.subjects())
    lkg = trust_root_adoption.recovery.latest_lkg(root)
    paths: dict[str, str | None] = {}
    for item in targets:
        rel = item["path"]
        expected = item["baseline_sha256"]
        if expected is None:
            paths[rel] = None
            continue
        home = (trust_root_adoption.self_integrity.baseline_path(root)
                if rel in subjects else lkg)
        if home is None:
            raise ResultRejected(f"baseline for {rel} is unavailable")
        path = home / "files" / rel
        try:
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError as exc:
            raise ResultRejected(f"baseline bytes for {rel} are unavailable") from exc
        if actual != expected:
            raise ResultRejected(f"baseline bytes for {rel} changed")
        paths[rel] = str(path)
    return paths


def _scope_exact_review_telemetry(root: Path, facts: dict, target: dict,
                                  *, harness_conn=None) -> None:
    """Project Artifact Reviews read their actual producer lineage, not all jobs.

    This scopes the package BEFORE Provider execution. Existing packages,
    referenced-fact freshness, Authority and generic status reports are never
    rewritten or relaxed. Relevant producer state changes still invalidate it.
    """
    if ({"trust_root_adoption", "promotion_candidate"} & set(facts) or
            not {"artifact_review", "product_review", "browser_quality"} & set(facts)):
        return
    path = Path(root) / "_workspace" / "company.db"
    with sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True) as company:
        company.row_factory = sqlite3.Row
        link = company.execute(
            "SELECT project_id,logical_kind,version FROM project_artifact_links"
            " WHERE link_id=?", (target.get("link_id"),)).fetchone()
        if link is None or link["project_id"] != facts["scope"]["project_id"]:
            raise ResultRejected("Review telemetry target Project mismatch")
        producers = {int(row[0]) for row in company.execute(
            "SELECT producer_task_id FROM project_artifact_links WHERE project_id=?"
            " AND logical_kind=? AND version<=?",
            (link["project_id"], link["logical_kind"], link["version"]))}
    items = [item for item in facts["tasks"]["items"]
             if item["task_id"] in producers]
    if harness_conn is not None:
        # A legitimate correction can belong to a different Goal in the same
        # Project. The exact canonical Artifact bindings, not the executing
        # Review's Goal, select the producer rows. No caller-supplied IDs.
        placeholders = ",".join("?" for _ in producers)
        rows = harness_conn.execute(
            "SELECT id,status,attempts,max_attempts,blocked_reason,created_at,updated_at"
            f" FROM tasks WHERE id IN ({placeholders}) ORDER BY id", tuple(producers))
        items = [{"task_id": int(row["id"]), "state": row["status"],
                  "attempts": int(row["attempts"]),
                  "max_attempts": int(row["max_attempts"]),
                  "blocked_reason": row["blocked_reason"],
                  "created_at": row["created_at"], "updated_at": row["updated_at"]}
                 for row in rows]
    if {item["task_id"] for item in items} != producers:
        raise ResultRejected("Review telemetry producer Task missing")
    counts = {}
    for item in items:
        counts[item["state"]] = counts.get(item["state"], 0) + 1
    facts["tasks"] = {"total": len(items), "counts": counts, "items": items,
                      "scope": {"project_id": link["project_id"],
                                "artifact_link_id": target["link_id"],
                                "meaning": "exact Artifact producer versions"}}
    facts.pop("runtime", None)  # unrelated concurrent worker counts are not input


def build_fact_package(conn: sqlite3.Connection, *, root: Path,
                       task_id: int) -> dict:
    """Build deterministic facts; volatile timestamps and secrets are absent."""
    root = Path(root).resolve()
    task = tasks.resolve_task(conn, task_id)
    if tasks.execution_mode(task) != tasks.EXECUTION_MODE_READ_ONLY_REPORT:
        raise ResultRejected("Task is not bound to READ_ONLY_REPORT")
    validation = tasks.validation(task)
    if validation.get("goal_id") not in (None, int(task["goal_id"])):
        raise ResultRejected("Task Goal binding differs from validation contract")
    goal = db.get_goal(conn, int(task["goal_id"]))
    if goal is None:
        raise ResultRejected("Task Goal is missing")
    policy = conn.execute(
        "SELECT p.project_id,b.policy_ref,b.policy_version,b.provenance "
        "FROM task_execution_policies b JOIN execution_policies p "
        "ON p.policy_ref=b.policy_ref AND p.policy_version=b.policy_version "
        "WHERE b.task_id=?", (task_id,),
    ).fetchone()
    if policy is None:
        raise ResultRejected("Task execution policy binding is missing")
    bound_project = policy["project_id"]
    requested_project = validation.get("project_id")
    if requested_project is not None and bound_project != int(requested_project):
        raise ResultRejected("Task Project binding differs from execution policy")

    task_rows = conn.execute(
        "SELECT id,status,attempts,max_attempts,blocked_reason,created_at,updated_at "
        "FROM tasks WHERE goal_id=? ORDER BY id", (int(task["goal_id"]),),
    ).fetchall()
    counts: dict[str, int] = {}
    items = []
    for row in task_rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
        items.append({
            "task_id": int(row["id"]), "state": row["status"],
            "attempts": int(row["attempts"]),
            "max_attempts": int(row["max_attempts"]),
            "blocked_reason": row["blocked_reason"],
            "created_at": row["created_at"], "updated_at": row["updated_at"],
        })
    active = [item for item in execution_authority.runtime_assignments(root=root)
              if item.get("lifecycle") ==
              execution_authority.RUNTIME_ASSIGNMENT_ACTIVE]
    project = _project_fact(root, bound_project)
    facts = {
        "goal": {
            "goal_id": int(goal["id"]), "title": goal["title"],
            "state": goal["status"], "updated_at": goal["updated_at"],
        },
        "project": project,
        "tasks": {"total": len(items), "counts": counts, "items": items},
        "runtime": {
            "active_assignment_count": len(active),
            "active_assignments": [{
                "task_id": item.get("task_id"),
                "employee_ref": item.get("employee_id") or
                                item.get("agent_manifest_id"),
                "run_id": item.get("run_id"),
            } for item in active],
        },
        "scope": {
            "company_session_id": validation.get("company_session_id"),
            "goal_id": int(task["goal_id"]), "project_id": bound_project,
            "policy_ref": policy["policy_ref"],
            "policy_version": int(policy["policy_version"]),
        },
    }
    candidate_id = validation.get("trust_root_candidate_id")
    if candidate_id is not None:
        from . import trust_root_adoption
        candidate = trust_root_adoption.load_candidate(root, candidate_id)
        trust_root_adoption.require_current(root, candidate)
        manifest = candidate["manifest"]
        facts["trust_root_adoption"] = {
            "candidate_id": candidate_id,
            "candidate_path": str(trust_root_adoption.candidate_path(root, candidate_id)),
            "manifest_hash": candidate["manifest_hash"],
            "source": manifest["source"],
            "targets": manifest["targets"],
            "focused_test_evidence": manifest["focused_test_evidence"],
            "founder_decision_context": manifest["founder_decision_context"],
            "review_question": manifest["review_question"],
            "security_repair": manifest["security_repair"],
            "stage_d_repair": manifest.get("stage_d_repair"),
            "legacy_boundary": manifest["legacy_boundary"],
            "threat_model": manifest["threat_model"],
            "worker_isolation": manifest["worker_isolation"],
            "baseline_paths": _adoption_baseline_paths(root, manifest["targets"]),
        }
    promotion_id = validation.get("promotion_candidate_id")
    if promotion_id is not None:
        from . import promotion
        from deploy.authority.source_snapshot import source_identity
        candidate = promotion.load_candidate(promotion_id, root=root)
        binding = candidate.governed_review
        manifest = promotion._read_json(candidate.path / promotion.MANIFEST_NAME)
        content_sha = promotion._candidate_content_sha256(
            candidate.candidate_id, manifest["entries"])
        source_sha = source_identity(root)["source_sha256"]
        if (binding.get("task_id") != task_id
                or binding.get("candidate_id") != promotion_id
                or binding.get("content_sha256") != content_sha
                or binding.get("source_sha256") != source_sha
                or validation.get("promotion_content_sha256") != content_sha
                or validation.get("promotion_source_sha256") != source_sha):
            raise ResultRejected("promotion candidate Review target is stale or mismatched")
        facts["promotion_candidate"] = {
            "candidate_id": promotion_id, "content_sha256": content_sha,
            "source_sha256": source_sha,
            "manifest_path": str(candidate.path / promotion.MANIFEST_NAME),
            "files_path": str(candidate.path / promotion.FILES_NAME),
            "entries": manifest["entries"],
            "producer_task_id": candidate.review_task_id,
        }
    quality_target = validation.get("quality_review_target")
    if quality_target is not None:
        from supervisor.browser_quality_bridge import governed_image_review_package
        try:
            quality = governed_image_review_package(root, task)
        except ValueError as exc:
            raise ResultRejected(f"browser quality target is stale: {exc}") from exc
        facts["browser_quality"] = {
            "target": quality["binding"],
            "observations": json.loads(quality["context"].split("\n", 1)[1]),
        }
    product_target = validation.get("artifact_review_target")
    if (product_target is not None and
            (validation.get("engineering_review_perspective") or {}).get("name") == "PRODUCT"):
        from supervisor.product_review_bridge import (ProductReviewError,
                                                      governed_product_review_package)
        try:
            product = governed_product_review_package(root, task)
        except ProductReviewError as exc:
            raise ResultRejected(f"Product Review target is stale: {exc}") from exc
        facts["product_review"] = {"binding": product["binding"],
                                   "content": product["content"]}
    elif product_target is not None and quality_target is None:
        from context_efficiency.execution import _project_artifact_inputs
        try:
            inputs = _project_artifact_inputs(root, task_id, validation)
        except Exception as exc:
            raise ResultRejected("Artifact Review target is unavailable") from exc
        if (len(inputs) != 1 or
                inputs[0]["link_id"] != product_target.get("link_id") or
                inputs[0]["sha256"] != product_target.get("artifact_sha256")):
            raise ResultRejected("Artifact Review target differs from exact Project input")
        item = inputs[0]
        # A read-only Artifact Review may verify the Producer's actual Test
        # evidence, but only from the exact producer Task and source revision.
        # The handoff's self-reported test summary is not that evidence.
        producer_evidence = []
        company_path = root / "_workspace" / "company.db"
        with sqlite3.connect(f"file:{company_path.resolve()}?mode=ro",
                             uri=True) as company_conn:
            company_conn.row_factory = sqlite3.Row
            producer = company_conn.execute(
                "SELECT producer_task_id,project_source_fingerprint FROM"
                " project_artifact_links WHERE project_id=? AND link_id=?",
                (item["project_id"], item["link_id"]),
            ).fetchone()
        if producer is None:
            raise ResultRejected("Artifact Review producer lineage is missing")
        source_revision = producer["project_source_fingerprint"] or fingerprint.worktree_fingerprint(root)
        # A TestResult's producer proof consists of the actual measured test,
        # build/regression and independent review records. Later provenance-
        # only Finding resolution checks do not change that sealed result.
        # Keep other Artifact review packages' existing scope unchanged.
        producer_evidence = []
        for row in conn.execute(
                "SELECT id,task_id,kind,command,summary,fingerprint FROM runs"
                " WHERE task_id=? AND result='pass' AND fingerprint=? ORDER BY id DESC",
                (producer["producer_task_id"], source_revision)):
            if item["kind"] == "TEST_RESULT" and _recapture_resolution_telemetry(conn, row, root=root):
                continue
            producer_evidence.append({"run_id": row["id"], "kind": row["kind"],
                "command": row["command"], "summary": row["summary"],
                "fingerprint": row["fingerprint"]})
            if len(producer_evidence) == 12:
                break
        facts["artifact_review"] = {
            "binding": {"project_id": item["project_id"],
                        "target_link_id": item["link_id"],
                        "target_artifact_sha256": item["sha256"],
                        "artifact_id": item["artifact_id"],
                        "logical_kind": item["kind"],
                        "version": item["version"]},
            "content": item["content"],
            "producer_evidence": producer_evidence,
        }
        if item["kind"] == "TEST_RESULT":
            facts["artifact_review"]["producer_context"] = _test_result_producer_context(
                conn, root, item)
    if product_target is not None:
        _scope_exact_review_telemetry(root, facts, product_target, harness_conn=conn)
    package = {
        "schema_version": 1,
        "task_id": task_id,
        "request": task["objective"],
        "fact_ids": sorted(facts),
        "facts": facts,
        "sources": {
            "goal": "harness.db:goals",
            "tasks": "harness.db:tasks",
            "runtime": "Harness RuntimeAssignment sidecars",
            "project": "company.db:projects",
            "scope": "harness.db:task_execution_policies",
            **({"trust_root_adoption": "content-addressed trust-root candidate"}
               if candidate_id is not None else {}),
            **({"promotion_candidate": "content-addressed promotion candidate"}
               if promotion_id is not None else {}),
            **({"browser_quality": "exact Company BrowserQAReport and verified PNG bytes"}
               if quality_target is not None else {}),
            **({"product_review": "current Company ProductSpec and Project Request"}
               if "product_review" in facts else {}),
            **({"artifact_review": "exact current Company Project Artifact"}
               if "artifact_review" in facts else {}),
        },
    }
    package["package_hash"] = digest(package)
    return package


def fact_package_is_current(package: dict, current: dict,
                            result: dict, review: dict) -> bool:
    """Exact-target Reviews do not depend on explicitly unused telemetry.

    The immutable reviewed package is never rewritten. Target content,
    screenshots, Project/Goal/policy identity and every referenced fact still
    require equality. Generic status, Product and Authority reports keep the
    original whole-package freshness contract.
    """
    if package.get("package_hash") == current.get("package_hash"):
        return True
    facts = package.get("facts") or {}
    if (not ({"browser_quality", "artifact_review"} & set(facts)) or
            {"product_review", "trust_root_adoption", "promotion_candidate"} & set(facts)):
        return False
    refs = set(result.get("fact_refs") or [])
    for section in result.get("sections") or []:
        refs.update(section.get("fact_refs") or [])
    ignored = set()
    coverage = review.get("fact_coverage") or {}
    current_facts = current.get("facts") or {}
    for name in ("tasks", "runtime"):
        if facts.get(name) != current_facts.get(name):
            if name in refs or coverage.get(name) != "not_applicable":
                return False
            ignored.add(name)
    def relevant(value):
        return {**{key: item for key, item in value.items()
                   if key not in ("package_hash", "facts")},
                "facts": {key: item for key, item in value.get("facts", {}).items()
                          if key not in ignored}}
    return relevant(package) == relevant(current)


def validate_payloads(package: dict, result: dict, review: dict) -> None:
    if digest({k: v for k, v in package.items() if k != "package_hash"}) != \
            package.get("package_hash"):
        raise ResultRejected("canonical fact package integrity check failed")
    known = set(package.get("fact_ids") or [])
    refs = result.get("fact_refs")
    if not isinstance(refs, list) or not refs or any(ref not in known for ref in refs):
        raise ResultRejected("TaskResult contains missing or unknown fact references")
    summary = result.get("summary")
    if not isinstance(summary, str) or not summary.strip() or len(summary) > 6000:
        raise ResultRejected("TaskResult summary is missing or too large")
    sections = result.get("sections")
    if not isinstance(sections, list) or not sections:
        raise ResultRejected("TaskResult sections are missing")
    for section in sections:
        if not isinstance(section, dict) or not str(section.get("title") or "").strip():
            raise ResultRejected("TaskResult section is invalid")
        section_refs = section.get("fact_refs")
        if not isinstance(section_refs, list) or not section_refs:
            raise ResultRejected("TaskResult section has no evidence references")
        if any(ref not in known for ref in section_refs):
            raise ResultRejected("TaskResult section references unknown evidence")
    if str(review.get("verdict") or "").upper() != "PASS":
        raise ResultRejected("ResultReview did not pass")
    if review.get("unsupported_claims") not in ([], None):
        raise ResultRejected("ResultReview found unsupported claims")
    checked = review.get("checked")
    if not isinstance(checked, list) or not checked:
        raise ResultRejected("ResultReview checked nothing")
    coverage = review.get("fact_coverage")
    if not isinstance(coverage, dict) or set(refs) - set(coverage):
        raise ResultRejected("ResultReview omitted referenced facts")
    if any(str(coverage[ref]).lower() not in SUPPORTED for ref in refs):
        raise ResultRejected("ResultReview rejected referenced facts")
    if "trust_root_adoption" in package.get("facts", {}):
        from .trust_root_adoption import ADOPTION_CHECKS, AdoptionRejected, validate_review_contract
        try:
            validate_review_contract(package["facts"]["trust_root_adoption"], review)
        except AdoptionRejected as exc:
            raise ResultRejected(str(exc)) from exc
        if "trust_root_adoption" not in refs:
            raise ResultRejected("adoption report did not reference the exact candidate")
        checks = review.get("adoption_checks")
        if not isinstance(checks, dict) or any(
                checks.get(name) is not True for name in ADOPTION_CHECKS):
            raise ResultRejected("ResultReview did not pass all trust-root adoption checks")
    candidate = package.get("facts", {}).get("promotion_candidate")
    if candidate is not None:
        if ("promotion_candidate" not in refs
                or review.get("candidate_id") != candidate["candidate_id"]
                or review.get("content_sha256") != candidate["content_sha256"]
                or review.get("source_sha256") != candidate["source_sha256"]
                or review.get("candidate_checks") != {
                    "exact_content": True, "source_current": True,
                    "critical_bypass_absent": True}):
            raise ResultRejected("ResultReview did not pass the exact promotion candidate")
    quality = package.get("facts", {}).get("browser_quality")
    if quality is not None:
        target = quality["target"]
        execution = review.get("_execution") or {}
        attached = execution.get("attached_images")
        if ("browser_quality" not in refs or
                review.get("quality_dimension") != target["dimension"] or
                review.get("report_link_id") != target["report_link_id"] or
                review.get("evidence_sha256") != target["evidence_sha256"] or
                review.get("screenshot_sha256s") != target["screenshots"] or
                review.get("blocking_reasons") != [] or
                not isinstance(attached, list) or
                [item.get("sha256") for item in attached] !=
                target["screenshots"]):
            raise ResultRejected("browser quality Review lacks exact image target PASS")
    product = package.get("facts", {}).get("product_review")
    if product is not None:
        binding = product["binding"]
        verdict = review.get("product_verdict")
        findings = review.get("product_findings")
        if ("product_review" not in refs or
                review.get("target_link_id") != binding["target_link_id"] or
                review.get("target_artifact_sha256") !=
                binding["target_artifact_sha256"] or
                verdict not in ("PASS", "FAIL") or
                not isinstance(findings, list) or
                any(not isinstance(item, str) or not item.strip() for item in findings) or
                (verdict == "PASS" and findings) or
                (verdict == "FAIL" and not findings)):
            raise ResultRejected("Product Review lacks exact Plan target or judgment")
    artifact = package.get("facts", {}).get("artifact_review")
    if artifact is not None:
        binding = artifact["binding"]
        verdict = review.get("artifact_verdict")
        findings = review.get("artifact_findings")
        if ("artifact_review" not in refs or
                review.get("target_link_id") != binding["target_link_id"] or
                review.get("target_artifact_sha256") !=
                binding["target_artifact_sha256"] or
                verdict not in ("PASS", "FAIL") or
                not isinstance(findings, list) or
                any(not isinstance(item, str) or not item.strip() for item in findings) or
                (verdict == "PASS" and findings) or
                (verdict == "FAIL" and not findings)):
            raise ResultRejected("Artifact Review lacks exact target or judgment")


def _artifact(handoff: dict, kind: str) -> dict:
    found = [item for item in handoff.get("artifacts", [])
             if isinstance(item, dict) and item.get("kind") == kind]
    if len(found) != 1:
        raise ResultRejected(f"Supervisor {kind} artifact count is not exactly one")
    item = found[0]
    if not item.get("artifact_id") or not item.get("producer"):
        raise ResultRejected(f"Supervisor {kind} provenance is incomplete")
    if not isinstance(item.get("body"), dict):
        raise ResultRejected(f"Supervisor {kind} body is invalid")
    return item


def _verify_review_lineage(*, root: Path, task, unit_id: str, run_id: str,
                           current_fingerprint: str, result: dict,
                           review: dict) -> None:
    """Require exact, separate Provider executions for a read-only review."""
    project_source = None
    if tasks.validation(task).get("project_source_bound"):
        from .source_root import for_task
        with db.connect_readonly(root) as conn:
            project_source = for_task(conn, root, int(task["id"]))
    assignments = []
    for label, body, agent_id, role in (
            ("reporter", result, "repo-analyst", "root"),
            ("reviewer", review, "code-reviewer", "internal_reviewer")):
        execution = body.get("_execution")
        binding = execution.get("runtime_assignment") if isinstance(execution, dict) else None
        if not isinstance(binding, dict) or not binding.get("assignment_id"):
            raise ResultRejected(f"{label} RuntimeAssignment binding is missing")
        try:
            path = durable.runtime_assignment_path(binding["assignment_id"], root=root)
            if path.stat().st_size > 65536:
                raise ResultRejected(f"{label} RuntimeAssignment is oversized")
            actual = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError, durable.DurableError) as exc:
            raise ResultRejected(f"{label} RuntimeAssignment is missing or invalid") from exc
        for key in ("assignment_id", "runtime_instance_id", "task_id",
                    "attempt_number", "execution_unit_id", "run_id",
                    "agent_manifest_id", "provider", "role",
                    "provider_session_ref"):
            if binding.get(key) != actual.get(key):
                raise ResultRejected(f"{label} RuntimeAssignment {key} differs")
        if any((
                actual.get("task_id") != task["id"],
                actual.get("attempt_number") != task["attempts"],
                actual.get("execution_unit_id") != unit_id,
                actual.get("run_id") != run_id,
                actual.get("agent_manifest_id") != agent_id,
                actual.get("role") != role,
                actual.get("lifecycle") != durable.RUNTIME_ENDED,
                actual.get("terminal_status") != "COMPLETED",
                not actual.get("provider_session_ref"),
        )):
            raise ResultRejected(f"{label} RuntimeAssignment provenance is invalid")
        if project_source is not None and (
                actual.get("project_source_root") != str(project_source) or
                actual.get("project_source_end_fingerprint") !=
                current_fingerprint):
            raise ResultRejected(f"{label} Project source provenance differs")
        assignments.append(actual)
    reporter, reviewer = assignments
    if (reporter["assignment_id"] == reviewer["assignment_id"]
            or reporter["runtime_instance_id"] == reviewer["runtime_instance_id"]
            or reporter["provider_session_ref"] == reviewer["provider_session_ref"]):
        raise ResultRejected("reporter and reviewer are not independent executions")
    target = review.get("_execution", {}).get("review_target")
    if (not isinstance(target, dict)
            or target.get("before_fingerprint") != current_fingerprint
            or target.get("after_fingerprint") != current_fingerprint):
        raise ResultRejected("REVIEW_TARGET_MUTATED_DURING_REVIEW or stale target")


def _producer_sessions_root() -> Path:
    return Path.home() / ".codex" / "sessions"


def _verify_producer_trace(package: dict, result: dict) -> None:
    """Recheck the exact external Producer record at each acceptance boundary.

    The persisted path/hash is a reference, not a copy of immutable evidence.
    Thus a missing or changed trace must invalidate both initial acceptance
    and later adoption eligibility.
    """
    if "trust_root_adoption" not in package.get("facts", {}):
        return
    execution = result.get("_execution")
    binding = execution.get("runtime_assignment") if isinstance(execution, dict) else None
    trace = execution.get("producer_trace") if isinstance(execution, dict) else None
    if not isinstance(binding, dict) or not isinstance(trace, dict):
        raise ResultRejected("PRODUCER_TRACE_MISSING_OR_CHANGED")
    session = binding.get("provider_session_ref")
    if (not isinstance(session, str)
            or not re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", session)
            or trace.get("provider_session_ref") != session
            or not isinstance(trace.get("sha256"), str)
            or not re.fullmatch(r"[0-9a-f]{64}", trace["sha256"])):
        raise ResultRejected("PRODUCER_TRACE_MISSING_OR_CHANGED")
    try:
        path = Path(trace["path"])
        sessions_root = _producer_sessions_root().resolve(strict=True)
        resolved = path.resolve(strict=True)
        resolved.relative_to(sessions_root)
        if (not path.is_absolute() or path.is_symlink()
                or not path.name.endswith(f"-{session}.jsonl")
                or not resolved.is_file()):
            raise ValueError("unsafe Producer trace path")
        actual = hashlib.sha256(resolved.read_bytes()).hexdigest()
        if actual != trace["sha256"]:
            raise ValueError("Producer trace hash changed")
    except (KeyError, OSError, TypeError, ValueError):
        raise ResultRejected("PRODUCER_TRACE_MISSING_OR_CHANGED") from None


def _finalize(conn: sqlite3.Connection, *, root: Path, row) -> None:
    """Finish the existing lifecycle idempotently after durable result insert."""
    task_id = int(row["task_id"])
    from .source_root import for_task
    source_path = for_task(conn, root, task_id)
    result_id = row["result_id"]
    for kind, label in (("report", "TaskResult"),
                        ("report_review", "ResultReview")):
        summary = f"evidence-checked {label} {result_id}"
        exists = conn.execute(
            "SELECT id FROM runs WHERE task_id=? AND kind=? AND summary=?",
            (task_id, kind, summary),
        ).fetchone()
        if exists is None:
            tasks.record_run(conn, task_id, kind, "pass", source_path,
                             None, summary)
    task = tasks.resolve_task(conn, task_id)
    if task["status"] == states.RUNNING:
        tasks.transition(conn, task_id, states.VERIFYING, "implementer",
                         f"read-only TaskResult {result_id} validated")
        task = tasks.resolve_task(conn, task_id)
    if task["status"] == states.VERIFYING:
        tasks.transition(conn, task_id, states.REVIEWING, "reviewer",
                         f"read-only ResultReview {result_id} passed")
    execution_unit_id = row["execution_unit_id"]
    if execution_authority.execution_unit(
            execution_unit_id, root=root).get("state") == \
            execution_authority.EXECUTION_UNIT_ACTIVE:
        execution_authority.release_execution_unit(
            execution_unit_id, root=root,
            note=f"read-only TaskResult {result_id} promoted")
    claim = execution_authority.claim(conn, row["claim_id"])
    if claim["released_at"] is None:
        execution_authority.release_claim(
            conn, row["claim_id"],
            reason=f"read-only TaskResult {result_id} promoted")


def resume_stored_result(conn: sqlite3.Connection, *, root: Path,
                         claim_id: str) -> dict | None:
    """Resume the idempotent tail of an already durable promotion.

    The result row is committed before lifecycle finalization so a process
    crash cannot lose the evidence-checked user result.  A replacement
    Dispatcher uses this entry point to finish the existing transitions and
    releases; it never invokes a Provider again.
    """
    row = conn.execute(
        "SELECT * FROM task_results WHERE claim_id=?", (claim_id,),
    ).fetchone()
    if row is None:
        return None
    _verify_producer_trace(json.loads(row["fact_package_json"]),
                           json.loads(row["result_payload_json"]))
    _finalize(conn, root=root, row=row)
    return dict(row)


def promote(conn: sqlite3.Connection, *, root: Path, claim_id: str,
            execution_unit_id: str, run_id: str, telemetry_path: Path,
            handoff_path: Path) -> dict:
    existing = conn.execute(
        "SELECT * FROM task_results WHERE claim_id=? AND execution_unit_id=? "
        "AND supervisor_run_id=?", (claim_id, execution_unit_id, run_id),
    ).fetchone()
    if existing is not None:
        _verify_producer_trace(json.loads(existing["fact_package_json"]),
                               json.loads(existing["result_payload_json"]))
        _finalize(conn, root=root, row=existing)
        return dict(existing)
    claim = execution_authority.claim(conn, claim_id)
    task_id = int(claim["task_id"])
    task = tasks.resolve_task(conn, task_id)
    if tasks.execution_mode(task) != tasks.EXECUTION_MODE_READ_ONLY_REPORT:
        raise ResultRejected("implementation Task cannot promote a read-only result")
    if claim["released_at"] is not None or claim["execution_unit_id"] != execution_unit_id:
        raise ResultRejected("ExecutionClaim is inactive or linked to another unit")
    unit = execution_authority.execution_unit(execution_unit_id, root=root)
    if unit.get("claim_id") != claim_id or int(unit.get("task_id", -1)) != task_id:
        raise ResultRejected("ExecutionUnit provenance does not match claim/Task")

    try:
        telemetry_raw = Path(telemetry_path).read_bytes()
        handoff_raw = Path(handoff_path).read_bytes()
        telemetry = json.loads(telemetry_raw)
        handoff = json.loads(handoff_raw)
    except (OSError, ValueError, TypeError) as exc:
        raise ResultRejected("Supervisor outcome is unreadable") from exc
    if telemetry.get("run_id") != run_id or telemetry.get("task_id") != task_id:
        raise ResultRejected("wrong Supervisor run or Task")
    if telemetry.get("claim_id") != claim_id or \
            telemetry.get("execution_unit_id") != execution_unit_id:
        raise ResultRejected("Supervisor execution linkage mismatch")
    if telemetry.get("final_result") != "complete":
        raise ResultRejected("Supervisor result is not complete")
    from .source_root import for_task
    source_path = for_task(conn, root, task_id)
    current_fp = fingerprint.worktree_fingerprint(
        source_path, project_source=source_path != Path(root).resolve())
    if telemetry.get("repository_fingerprint") != current_fp:
        raise ResultRejected("Supervisor evidence fingerprint is stale")
    if source_path != Path(root).resolve() and (
            telemetry.get("project_source_root") != str(source_path)):
        raise ResultRejected("Supervisor Project source root mismatch")
    if hashlib.sha256(handoff_raw).hexdigest() != telemetry.get("handoff_sha256"):
        raise ResultRejected("Supervisor handoff integrity check failed")

    assignments = execution_authority.runtime_assignments(
        root=root, task_id=task_id, execution_unit_id=execution_unit_id,
        run_id=run_id)
    if len(assignments) < 2:
        raise ResultRejected("report and review Provider RuntimeAssignments are required")
    assignment_roles = {str(item.get("role") or "") for item in assignments}
    if not {"root", "internal_reviewer"}.issubset(assignment_roles):
        raise ResultRejected(
            "reporter and independent reviewer RuntimeAssignments are required")
    if any(item.get("lifecycle") !=
           execution_authority.RUNTIME_ASSIGNMENT_ENDED
           for item in assignments):
        raise ResultRejected("Provider RuntimeAssignment is still active")
    forbidden = {"TIMEOUT", "USAGE_LIMIT", "INTERRUPTED", "NOT_RUN", "CANCELLED",
                 "FAILED", "HUMAN_REQUIRED", "UNSUPPORTED"}
    if any(item.get("provider_failure") or
           str(item.get("terminal_status") or "").upper() in forbidden
           for item in assignments):
        raise ResultRejected("non-success Provider outcome cannot promote a result")
    if source_path != Path(root).resolve() and any(
            item.get("project_source_root") != str(source_path) or
            item.get("project_source_end_fingerprint") != current_fp
            for item in assignments):
        raise ResultRejected("reporter/reviewer Project source provenance differs")

    package_artifact = _artifact(handoff, FACT_PACKAGE_KIND)
    result_artifact = _artifact(handoff, TASK_RESULT_KIND)
    review_artifact = _artifact(handoff, RESULT_REVIEW_KIND)
    package = package_artifact["body"]
    result = result_artifact["body"]
    review = review_artifact["body"]
    if package_artifact["artifact_id"] not in result_artifact.get("stands_on", []):
        raise ResultRejected("TaskResult is not linked to its canonical fact package")
    if result_artifact["artifact_id"] not in review_artifact.get("stands_on", []):
        raise ResultRejected("ResultReview is not linked to the TaskResult")
    current_package = build_fact_package(conn, root=root, task_id=task_id)
    validate_payloads(package, result, review)
    if not fact_package_is_current(package, current_package, result, review):
        raise ResultRejected("canonical fact package became stale")
    _verify_review_lineage(
        root=root, task=task, unit_id=execution_unit_id, run_id=run_id,
        current_fingerprint=current_fp, result=result, review=review)
    _verify_producer_trace(package, result)

    combined_hash = digest({"package": package, "result": result, "review": review})
    result_id = "tr_" + uuid.uuid4().hex
    try:
        conn.execute(
            "INSERT INTO task_results(result_id,task_id,claim_id,execution_unit_id,"
            "supervisor_run_id,result_kind,fact_package_json,result_payload_json,"
            "review_payload_json,fingerprint,artifact_hash,created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (result_id, task_id, claim_id, execution_unit_id, run_id, RESULT_KIND,
             _canonical(package), _canonical(result), _canonical(review), current_fp,
             combined_hash, db.now()),
        )
        _verify_producer_trace(package, result)
        conn.commit()
    except sqlite3.IntegrityError:
        conn.execute("ROLLBACK")
        raced = conn.execute(
            "SELECT * FROM task_results WHERE task_id=? AND claim_id=? "
            "AND execution_unit_id=? AND supervisor_run_id=?",
            (task_id, claim_id, execution_unit_id, run_id),
        ).fetchone()
        if raced is None:
            raise
        _verify_producer_trace(json.loads(raced["fact_package_json"]),
                               json.loads(raced["result_payload_json"]))
        _finalize(conn, root=root, row=raced)
        return dict(raced)
    except Exception:
        conn.execute("ROLLBACK")
        raise
    stored = conn.execute(
        "SELECT * FROM task_results WHERE result_id=?", (result_id,),
    ).fetchone()
    _finalize(conn, root=root, row=stored)
    return dict(stored)


def evaluate_result(conn: sqlite3.Connection, *, root: Path, task_id: int,
                    historical_semantic_target: bool = False) -> list[dict]:
    """Pure completion checks; optional at-time proof for immutable semantic targets.

    Only the Company exact-artifact Review adapter uses the historical mode.
    Harness completion keeps the default current-source requirement. A
    project-source-bound Review can never enter historical mode.
    """
    from .source_root import for_task
    task = tasks.resolve_task(conn, task_id)
    if historical_semantic_target and tasks.validation(task).get("project_source_bound"):
        return [{"name": name, "ok": False,
                 "detail": "source-bound Review cannot use semantic history"}
                for name in ("acceptance", "provenance", "freshness", "integrity")]
    source_path = for_task(conn, root, task_id)
    row = conn.execute(
        "SELECT * FROM task_results WHERE task_id=?", (task_id,),
    ).fetchone()
    if row is None:
        return [{"name": name, "ok": False, "detail": "TaskResult 없음"}
                for name in ("acceptance", "provenance", "freshness", "integrity")]
    current_fp = (row["fingerprint"] if historical_semantic_target else
                  fingerprint.worktree_fingerprint(
                      source_path, project_source=source_path != Path(root).resolve()))
    package = result = review = {}
    lineage = False
    lineage_detail = "reporter/reviewer execution provenance is unavailable"
    try:
        package = json.loads(row["fact_package_json"])
        result = json.loads(row["result_payload_json"])
        review = json.loads(row["review_payload_json"])
        validate_payloads(package, result, review)
        integrity = digest({"package": package, "result": result, "review": review}) == \
            row["artifact_hash"]
    except (ValueError, TypeError, ResultRejected):
        integrity = False
    if integrity:
        try:
            _verify_review_lineage(
                root=root, task=tasks.resolve_task(conn, task_id),
                unit_id=row["execution_unit_id"], run_id=row["supervisor_run_id"],
                current_fingerprint=current_fp, result=result, review=review)
            _verify_producer_trace(package, result)
            lineage = True
            lineage_detail = "distinct current reporter/reviewer RuntimeAssignments"
        except ResultRejected as exc:
            lineage_detail = str(exc)
    exact = bool(row["claim_id"] and row["execution_unit_id"] and
                 row["supervisor_run_id"])
    return [
        {"name": "acceptance", "ok": bool(review.get("verdict") == "PASS")
         if integrity else False,
         "detail": "evidence-checked ResultReview PASS" if integrity else
                   "ResultReview 검증 실패"},
        {"name": "provenance", "ok": exact and lineage,
         "detail": lineage_detail if exact else "실행 provenance 누락"},
        {"name": "freshness", "ok": row["fingerprint"] == current_fp,
         "detail": "현재 저장소 지문과 일치" if row["fingerprint"] == current_fp else
                   "TaskResult 지문이 현재 저장소와 다름"},
        {"name": "integrity", "ok": integrity,
         "detail": "TaskResult artifact hash 일치" if integrity else
                   "TaskResult artifact hash 불일치"},
    ]
