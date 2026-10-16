"""Bridge normalized checks into existing Harness Test and Finding rows."""
from __future__ import annotations

import json
from pathlib import Path

from harness import tasks
from harness.source_root import for_task


def record_check(harness_conn, root: Path, *, task_id: int, check_name: str,
                 result: dict, artifact_sha256: str, severity: str = "major") -> dict:
    status = result.get("status")
    if status not in ("PASS", "FAIL"):
        raise ValueError("NON_FINAL_CHECK_CANNOT_BE_RECORDED_AS_PASS_OR_FAIL")
    if not artifact_sha256 or len(artifact_sha256) != 64:
        raise ValueError("EXACT_ARTIFACT_HASH_REQUIRED")
    summary = json.dumps({"check": check_name, "status": status,
                          "artifact_sha256": artifact_sha256,
                          "target_relative_path": result.get("target_relative_path"),
                          "target_source_root": result.get("target_source_root"),
                          "target_source_sha256": result.get("target_source_sha256"),
                          "profile": result.get("profile"),
                          "profile_version": result.get("profile_version") or
                                             result.get("convention_version"),
                          "findings_count": result.get("findings_count",
                                                       len(result.get("findings", [])))},
                         sort_keys=True)
    source = for_task(harness_conn, Path(root), task_id)
    run_id = tasks.record_run(harness_conn, task_id, "test", status.lower(),
                              source, command=f"engineering-quality:{check_name}",
                              summary=summary)
    findings = []
    if status == "FAIL":
        items = result.get("findings") or [
            {"rule": "CHECK_FAILED", "detail": result.get("reason", "check failed")}]
        for item in items:
            category = "security" if check_name.startswith("security:") else "architecture"
            findings.append(tasks.add_finding(
                harness_conn, task_id, category, severity,
                f"{check_name}: {item.get('rule', 'CHECK_FAILED')} — {item.get('detail', 'failed')}",
                evidence=json.dumps({"artifact_sha256": artifact_sha256,
                                     "check_name": check_name,
                                     "rule": item.get("rule"), "run_id": run_id},
                                    sort_keys=True), run_id=run_id))
    return {"test_run_id": run_id, "finding_ids": findings, "status": status,
            "artifact_sha256": artifact_sha256}
