"""Execute deterministic checks and register them with existing Harness Test."""
from __future__ import annotations

import json
from pathlib import Path

from .conventions import check_conventions
from .evidence import record_check
from .security import run_check
from .source import artifact_source_target, project_tree_sha256


def _artifact_hash(company_conn, harness_conn, root: Path, *, project_id: int, task_id: int,
                   artifact_link_id: str, project_root: Path,
                   stack_profile: str) -> str:
    from company.delivery_spine import artifact_link
    link = artifact_link(company_conn, Path(root), artifact_link_id)
    if link["project_id"] != project_id or link["producer_task_id"] != task_id:
        raise ValueError("CROSS_PROJECT_OR_PRODUCER_CHECK_TARGET")
    if artifact_source_target(company_conn, root, artifact_link_id) != Path(
            project_root).resolve():
        raise ValueError("CHECK_TARGET_DIFFERS_FROM_ARTIFACT_SOURCE")
    row = harness_conn.execute(
        "SELECT validation_requirements FROM tasks WHERE id=?", (task_id,)).fetchone()
    try:
        bound_profile = json.loads(row[0])["engineering_quality"]["stack_profile"]
    except (TypeError, ValueError, KeyError):
        raise ValueError("CHECK_TASK_PROFILE_MISSING") from None
    if bound_profile != stack_profile:
        raise ValueError("CHECK_PROFILE_DIFFERS_FROM_TASK")
    return link["artifact_sha256"]


def _bound_target(root: Path, project_root: Path, *, source_root: Path | None = None) -> tuple[Path, str, str]:
    root = Path(root).resolve()
    source = Path(source_root).resolve() if source_root is not None else root
    target = Path(project_root).resolve()
    if not target.is_relative_to(source):
        raise ValueError("CHECK_TARGET_OUTSIDE_CANONICAL_ROOT")
    return target, str(target.relative_to(source)), project_tree_sha256(target)


def run_conventions_for_task(company_conn, harness_conn, root: Path, *,
                             project_id: int, task_id: int,
                             artifact_link_id: str,
                             project_root: Path, profile: str) -> dict:
    artifact_sha256 = _artifact_hash(company_conn, harness_conn, root,
                                    project_id=project_id,
                                    task_id=task_id, artifact_link_id=artifact_link_id,
                                    project_root=project_root, stack_profile=profile)
    from harness.source_root import for_task
    source = for_task(harness_conn, root, task_id)
    target, relative, before = _bound_target(root, project_root, source_root=source)
    result = check_conventions(target, profile=profile)
    if project_tree_sha256(target) != before:
        raise ValueError("CHECK_TARGET_CHANGED_DURING_EXECUTION")
    result.update(target_relative_path=relative, target_source_sha256=before,
                  target_source_root=str(source.resolve()))
    receipt = record_check(harness_conn, root, task_id=task_id,
                           check_name="conventions", result=result,
                           artifact_sha256=artifact_sha256)
    return {"check": result, "canonical": receipt}


def run_security_for_task(company_conn, harness_conn, root: Path, *,
                          project_id: int, task_id: int, artifact_link_id: str,
                          project_root: Path, stack: str, tool: str,
                          required: bool,
                          assignment_id: str | None = None,
                          container_image: str | None = None) -> dict:
    artifact_sha256 = _artifact_hash(company_conn, harness_conn, root,
                                    project_id=project_id,
                                    task_id=task_id, artifact_link_id=artifact_link_id,
                                    project_root=project_root, stack_profile=stack)
    from harness.source_root import for_task
    source = for_task(harness_conn, root, task_id)
    target, relative, before = _bound_target(root, project_root, source_root=source)
    result = run_check(tool, target=target, stack=stack, required=required,
                       artifact_sha256=artifact_sha256,
                       assignment_id=assignment_id, container_image=container_image)
    original = result.as_dict()
    original.update(target_relative_path=relative, target_source_sha256=before,
                    target_source_root=str(source.resolve()))
    if project_tree_sha256(target) != before:
        original["status"] = "ERROR"
        original["reason"] = "check target changed during execution"
    if original["status"] == "NOT_AVAILABLE" and not required:
        return {"check": original, "canonical": None}
    payload = dict(original)
    if original["status"] == "ERROR":
        payload["status"] = "FAIL"
        payload["reason"] = "tool ERROR; required check fails closed"
        payload["original_status"] = "ERROR"
    receipt = record_check(harness_conn, root, task_id=task_id,
                           check_name=f"security:{tool}", result=payload,
                           artifact_sha256=artifact_sha256)
    return {"check": original, "canonical": receipt}
