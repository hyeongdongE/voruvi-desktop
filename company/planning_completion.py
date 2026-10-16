"""Exact ProductSpec Review provenance for a project-bound planning Task.

This is a read-only adapter.  It does not create a Review, a Harness run, or a
Task transition.  The Harness completion gate may reuse the existing governed
PRODUCT Review only when every canonical join still holds.
"""

from __future__ import annotations

import json
import hashlib
import sqlite3
import subprocess
from pathlib import Path


def _producer_capable(agent_id: str) -> bool:
    """Read an existing capability manifest without Registry's seed-sync write."""
    from registry.models import AgentManifest
    from registry.store import registry_home, seed_dir
    if not isinstance(agent_id, str) or not agent_id or "/" in agent_id:
        return False
    path = registry_home() / f"{agent_id}.json"
    if not path.is_file():
        path = seed_dir() / f"{agent_id}.json"
    if not path.is_file():
        return False
    try:
        return AgentManifest.from_dict(
            json.loads(path.read_text(encoding="utf-8"))).covers("product.plan")
    except (OSError, ValueError, TypeError, KeyError):
        return False


def revalidate_completed_product_plan(root: Path, project_id: int) -> dict:
    """Run the canonical test again for an unchanged, completed ProductSpec.

    A completed Task is not restarted or re-completed. This records only the
    actual current-source test result; the independent current Product Review
    remains a separate, required Planning Gate predicate.
    """
    from . import db as company_db
    from .delivery_spine import artifact_link
    from .adapters import engineering as seam

    root = Path(root).resolve()
    with company_db.connect(root) as company_conn, seam.harness_db.connect(root) as harness_conn:
        link = company_conn.execute(
            "SELECT * FROM project_artifact_links WHERE project_id=?"
            " AND logical_kind IN ('PRODUCT_SPEC','ProductSpec')"
            " ORDER BY version DESC LIMIT 1", (project_id,),
        ).fetchone()
        if link is None:
            raise ValueError("current ProductSpec link is missing")
        artifact_link(company_conn, root, link["link_id"])
        task = seam.harness_tasks.resolve_task(
            harness_conn, int(link["producer_task_id"]))
        binding = seam.harness_tasks.validation(task)
        work = company_conn.execute(
            "SELECT 1 FROM project_work_requests WHERE project_id=?"
            " AND task_id=? AND required_capability='product.plan'"
            " AND expected_artifact_kind IN ('PRODUCT_SPEC','ProductSpec')",
            (project_id, task["id"]),
        ).fetchone()
        completed = harness_conn.execute(
            "SELECT 1 FROM transitions WHERE task_id=? AND to_status='COMPLETED'"
            " AND actor='gate' LIMIT 1", (task["id"],),
        ).fetchone()
        if (work is None or completed is None or task["status"] != "COMPLETED" or
                binding.get("project_id") != project_id or
                seam.harness_source_root.for_task(harness_conn, root, task["id"]) != root):
            raise ValueError("completed ProductSpec producer binding is invalid")
        command = seam.harness_tasks.test_command(task)
        before = seam.harness_fingerprint.worktree_fingerprint(root)
        existing = harness_conn.execute(
            "SELECT id FROM runs WHERE task_id=? AND kind='test' AND result='pass'"
            " AND command=? AND fingerprint=? ORDER BY id DESC LIMIT 1",
            (task["id"], command, before),
        ).fetchone()
        if existing is not None:
            return {"ok": True, "run_id": existing["id"],
                    "fingerprint": before, "reused": True}
        try:
            execution = subprocess.run(command, shell=True, cwd=root,
                                       timeout=300, check=False)
            detail = f"exit={execution.returncode}"
            passed = execution.returncode == 0
        except subprocess.TimeoutExpired:
            detail = "timeout=300s"
            passed = False
        after = seam.harness_fingerprint.worktree_fingerprint(root)
        if after != before:
            passed = False
            detail += "; source changed during test"
        run_id = seam.harness_tasks.record_run(
            harness_conn, int(task["id"]), "test", "pass" if passed else "fail",
            root, command, f"completed ProductSpec current-source revalidation: {detail}")
        return {"ok": passed, "run_id": run_id,
                "fingerprint": after, "reused": False}


def product_review_run(harness_conn: sqlite3.Connection, root: Path,
                       task_id: int) -> int | None:
    """Return an eligible current report-review run for an exact ProductSpec.

    ``None`` means that the ordinary implementation Review contract remains
    required.  In particular, a PASS label or a caller-supplied review Task ID
    cannot supply evidence here.
    """
    from . import db as company_db
    from .delivery_spine import (DeliverySpineError, _kind, _review_current,
                                 artifact_link)
    from .adapters import engineering as seam
    harness_gate = seam.harness_gate
    durable = seam.harness_durable
    tasks = seam.harness_tasks

    task = harness_conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
    if task is None:
        return None
    validation = tasks.validation(task)
    if (validation.get("required_capability") != "product.plan" or
            _kind(str(validation.get("expected_artifact_kind") or "")) !=
            _kind("PRODUCT_SPEC") or
            not isinstance(validation.get("project_id"), int)):
        return None
    project_id = validation["project_id"]
    path = company_db.db_path(root)
    if not path.is_file():
        return None
    try:
        with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as conn:
            conn.row_factory = sqlite3.Row
            work = conn.execute(
                "SELECT * FROM project_work_requests WHERE project_id=? AND task_id=?"
                " AND required_capability='product.plan'",
                (project_id, task_id),
            ).fetchone()
            if work is None:
                return None
            current = conn.execute(
                "SELECT * FROM project_artifact_links WHERE project_id=?"
                " AND logical_kind IN ('PRODUCT_SPEC','ProductSpec')"
                " ORDER BY version DESC LIMIT 1", (project_id,),
            ).fetchone()
            if current is None or current["producer_task_id"] != task_id:
                return None
            link = artifact_link(conn, root, current["link_id"])
            spec_row = conn.execute(
                "SELECT payload FROM artifacts WHERE project_id=? AND artifact_id=?",
                (project_id, link["artifact_id"]),
            ).fetchone()
            if spec_row is None:
                return None
            spec = json.loads(spec_row["payload"])
            if spec.get("artifact_id") != link["artifact_id"]:
                return None

            producers = []
            for assignment in durable.list_runtime_assignments(root=root):
                if (assignment.get("task_id") != task_id or
                        assignment.get("attempt_number") != task["attempts"] or
                        assignment.get("lifecycle") != durable.RUNTIME_ENDED or
                        assignment.get("terminal_status") != "COMPLETED" or
                        assignment.get("provider_failure")):
                    continue
                if _producer_capable(assignment.get("agent_manifest_id")):
                    producers.append(assignment)
            if not producers:
                return None

            for row in conn.execute(
                "SELECT review_task_id FROM project_artifact_reviews"
                " WHERE project_id=? AND link_id=? ORDER BY created_at DESC",
                (project_id, link["link_id"]),
            ):
                review_task_id = int(row["review_task_id"])
                if not _review_current(conn, harness_conn, harness_gate, root,
                                       review_task_id, link["link_id"]):
                    continue
                review_task = harness_conn.execute(
                    "SELECT * FROM tasks WHERE id=?", (review_task_id,),
                ).fetchone()
                perspective = tasks.validation(review_task).get(
                    "engineering_review_perspective") or {}
                if perspective.get("name") != "PRODUCT":
                    continue
                result = harness_conn.execute(
                    "SELECT * FROM task_results WHERE task_id=?", (review_task_id,),
                ).fetchone()
                if result is None:
                    continue
                package = json.loads(result["fact_package_json"])
                review = json.loads(result["review_payload_json"])
                reviewed = package.get("facts", {}).get("product_review", {})
                binding = reviewed.get("binding")
                content = reviewed.get("content") or {}
                from .product_review_bridge import governed_product_review_package
                current_input = governed_product_review_package(root, review_task)
                expected_content = current_input["content"]
                # A long-running Dispatcher may have loaded an older prompt
                # adapter.  Target hash equality alone does not prove that it
                # showed the Reviewer the authenticated answer or prior
                # Findings.  Resolution status may change after this Review;
                # immutable finding identity/content must not.
                def finding_facts(items):
                    return sorted((item.get("finding_id"), item.get("plan_version"),
                                   item.get("detail"), item.get("severity"))
                                  for item in items)
                if (binding != {"kind": "PRODUCT_SPEC", "project_id": project_id,
                                "target_link_id": link["link_id"],
                                "target_artifact_sha256": link["artifact_sha256"]} or
                        content.get("product_spec") != expected_content["product_spec"] or
                        content.get("original_request") != expected_content["original_request"] or
                        content.get("authenticated_clarification_answers") !=
                        expected_content["authenticated_clarification_answers"] or
                        finding_facts(content.get("prior_product_review_findings", [])) !=
                        finding_facts(expected_content["prior_product_review_findings"]) or
                        review.get("product_verdict") != "PASS" or
                        review.get("product_findings") != []):
                    continue
                reviewer = (review.get("_execution") or {}).get(
                    "runtime_assignment") or {}
                if any(reviewer.get("assignment_id") == producer["assignment_id"] or
                       reviewer.get("agent_manifest_id") == producer["agent_manifest_id"] or
                       reviewer.get("provider_session_ref") == producer["provider_session_ref"] or
                       reviewer.get("runtime_instance_id") == producer["runtime_instance_id"]
                       for producer in producers):
                    continue
                run = harness_conn.execute(
                    "SELECT id FROM runs WHERE task_id=? AND kind='report_review'"
                    " AND result='pass' ORDER BY id DESC LIMIT 1",
                    (review_task_id,),
                ).fetchone()
                if run is not None:
                    return int(run["id"])
    except (DeliverySpineError, OSError, sqlite3.Error, ValueError,
            TypeError, KeyError, AttributeError):
        return None
    return None


def resolve_product_finding(harness_conn: sqlite3.Connection, root: Path,
                            finding_id: int, *, correction_excerpt: str,
                            reason: str) -> int:
    """Resolve one old Plan Finding using a fresh, exact, independent Plan Review.

    The resolution run is a provenance record on the Finding's owning Task,
    not a synthetic implementation Review.  It never satisfies ``review`` or
    ``test`` in the Harness completion gate.
    """
    from . import db as company_db
    from .delivery_spine import DeliverySpineError, artifact_link
    from .adapters import engineering as seam
    fingerprint = seam.harness_fingerprint
    tasks = seam.harness_tasks

    finding = harness_conn.execute("SELECT * FROM findings WHERE id=?",
                                   (finding_id,)).fetchone()
    if finding is None or finding["resolved"]:
        raise ValueError("Finding is missing or already resolved")
    if not correction_excerpt or len(correction_excerpt.strip()) < 20 or not reason.strip():
        raise ValueError("Finding needs a specific correction excerpt and reason")
    try:
        original = json.loads(finding["evidence"] or "null")
    except (TypeError, ValueError) as exc:
        raise ValueError("Finding has no Product Review provenance") from exc
    if not isinstance(original, dict) or original.get("kind") != "PRODUCT_REVIEW_FAIL":
        raise ValueError("Finding is not a Product Review Finding")
    with sqlite3.connect(f"file:{company_db.db_path(root)}?mode=ro", uri=True) as conn:
        conn.row_factory = sqlite3.Row
        prior = conn.execute(
            "SELECT * FROM project_artifact_links WHERE link_id=?",
            (original.get("link_id"),),
        ).fetchone()
        if (prior is None or prior["producer_task_id"] != finding["task_id"] or
                prior["artifact_sha256"] != original.get("artifact_sha256")):
            raise ValueError("Finding target Artifact is not canonical")
        project_id = int(prior["project_id"])
        current = conn.execute(
            "SELECT * FROM project_artifact_links WHERE project_id=?"
            " AND logical_kind IN ('PRODUCT_SPEC','ProductSpec')"
            " ORDER BY version DESC LIMIT 1", (project_id,),
        ).fetchone()
        if current is None or current["version"] <= prior["version"]:
            raise ValueError("Finding has no newer Plan correction")
        # A later unrelated Plan is not automatically a correction.  Follow
        # the existing Finding -> rework -> revised Artifact chain, allowing
        # one rework to address several findings from the same old version.
        descendant = prior["link_id"]
        visited = set()
        while descendant != current["link_id"] and descendant not in visited:
            visited.add(descendant)
            next_row = conn.execute(
                "SELECT revised_link_id FROM project_rework WHERE project_id=?"
                " AND affected_link_id=? AND revised_link_id IS NOT NULL"
                " ORDER BY created_at LIMIT 1", (project_id, descendant),
            ).fetchone()
            descendant = next_row["revised_link_id"] if next_row else None
        if descendant != current["link_id"]:
            raise ValueError("corrected Plan is not in canonical rework lineage")
        try:
            link = artifact_link(conn, root, current["link_id"])
        except DeliverySpineError as exc:
            raise ValueError("corrected Plan Artifact is stale") from exc
        producer = harness_conn.execute(
            "SELECT status FROM tasks WHERE id=?", (link["producer_task_id"],)
        ).fetchone()
        if producer is None or producer["status"] != "COMPLETED":
            raise ValueError("final Planning Rework Task has not completed its Gate")
        review_run_id = product_review_run(
            harness_conn, root, int(link["producer_task_id"]))
        if review_run_id is None:
            raise ValueError("corrected Plan has no eligible current independent Review")
        review_run = harness_conn.execute("SELECT * FROM runs WHERE id=?",
                                          (review_run_id,)).fetchone()
        review_task_id = int(review_run["task_id"])
        stored = harness_conn.execute(
            "SELECT fact_package_json FROM task_results WHERE task_id=?",
            (review_task_id,),
        ).fetchone()
        package = json.loads(stored["fact_package_json"])
        reviewed_content = package["facts"]["product_review"]["content"]
        if not any(item.get("finding_id") == finding_id and
                   item.get("detail") == finding["detail"]
                   for item in reviewed_content.get("prior_product_review_findings", [])):
            raise ValueError("independent Reviewer did not receive this Finding")
        spec = reviewed_content["product_spec"]
        if correction_excerpt not in json.dumps(spec, ensure_ascii=False):
            raise ValueError("specific correction is absent from reviewed Plan")
        # The review package contains the same exact Artifact that was
        # independently judged.  Record a finding-specific evidence reference
        # on the original Task solely to satisfy its canonical resolver.
        summary = json.dumps({
            "kind": "PRODUCT_FINDING_CORRECTION", "finding_id": finding_id,
            "project_id": project_id, "old_link_id": prior["link_id"],
            "current_link_id": link["link_id"],
            "current_artifact_sha256": link["artifact_sha256"],
            "review_task_id": review_task_id, "review_run_id": review_run_id,
            "correction_sha256": hashlib.sha256(
                correction_excerpt.encode("utf-8")).hexdigest(),
        }, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    fp = fingerprint.worktree_fingerprint(root)
    if review_run["fingerprint"] != fp:
        raise ValueError("Product Review became stale before resolution")
    evidence_run = tasks.record_run(harness_conn, int(finding["task_id"]),
                                    "planning_resolution", "pass", root,
                                    summary=summary)
    tasks.resolve_finding(harness_conn, int(finding["task_id"]), finding_id,
                          reason=reason, evidence_run=evidence_run,
                          fingerprint=fp)
    return evidence_run
