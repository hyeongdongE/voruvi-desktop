"""Read-only, explicitly defined metrics over Company and Harness records.

Missing source records are represented by None, never a fabricated zero.
These numbers have no Gate or Task-lifecycle authority.
"""
from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from contextlib import closing


def _connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _seconds(start: str, end: str | None) -> float | None:
    if not end:
        return None
    return max(0.0, (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds())


def project_metrics(root: Path, project_id: int) -> dict:
    """Derive a snapshot from current canonical rows, without side effects.

    A first-pass review is the earliest governed review *run* for a Task;
    manual runs without review_provenance do not enter its denominator.
    An absent run population is unavailable, not a 0% pass rate.
    Rework means project_rework rows, not infrastructure retries.
    """
    root = Path(root)
    with closing(_connect(root / "_workspace/company.db")) as company, company, closing(_connect(
            root / "_workspace/harness.db")) as harness, harness:
        project = company.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
        if project is None:
            raise ValueError("UNKNOWN_PROJECT")
        links = company.execute(
            "SELECT task_id,required_capability FROM project_work_requests WHERE project_id=?",
            (project_id,)).fetchall()
        tasks = {int(row["task_id"]): row["required_capability"] for row in links}
        states = Counter()
        quality_levels = Counter()
        profile_usage = Counter()
        complete_by_capability = Counter()
        for task_id in tasks:
            row = harness.execute("SELECT status,validation_requirements FROM tasks WHERE id=?",
                                  (task_id,)).fetchone()
            if row is not None:
                states[row["status"]] += 1
                if row["status"] == "COMPLETED":
                    complete_by_capability[tasks[task_id]] += 1
                try:
                    quality = json.loads(row["validation_requirements"]).get(
                        "engineering_quality")
                except (ValueError, TypeError):
                    quality = None
                if isinstance(quality, dict):
                    quality_levels[str(quality.get("quality_level") or "UNSET")] += 1
                    if quality.get("stack_profile"):
                        profile_usage[str(quality["stack_profile"])] += 1
        finding_rows = harness.execute(
            "SELECT task_id,severity,resolved,evidence FROM findings WHERE task_id IN ("
            + ",".join("?" for _ in tasks) + ")", tuple(tasks)
        ).fetchall() if tasks else []
        finding_by_capability = Counter(tasks[int(row["task_id"])] for row in finding_rows)
        rework_rows = company.execute(
            "SELECT original_task_id,rework_task_id FROM project_rework WHERE project_id=?",
            (project_id,)).fetchall()
        rework_by_capability = Counter(tasks.get(int(row["original_task_id"]), "UNKNOWN")
                                       for row in rework_rows)
        # Governed reviews only. One earliest run per target Task; subsequent
        # re-reviews cannot turn a failed first pass into first-pass success.
        review_rows = harness.execute(
            "SELECT r.task_id,r.result,r.created_at,p.review_type FROM runs r "
            "JOIN review_provenance p ON p.review_run_id=r.id "
            "WHERE r.task_id IN (" + ",".join("?" for _ in tasks) + ") "
            "ORDER BY r.task_id,r.created_at,r.id", tuple(tasks)
        ).fetchall() if tasks else []
        first = {}
        review_fail_by_capability = Counter()
        for row in review_rows:
            task_id = int(row["task_id"])
            first.setdefault(task_id, row["result"].lower())
            if row["result"].lower() == "fail":
                review_fail_by_capability[tasks[task_id]] += 1
        review_tasks = {task_id for task_id, capability in tasks.items()
                        if capability in ("quality.review", "security.review", "a11y.review")}
        complete_review_coverage = bool(review_tasks) and review_tasks <= first.keys()
        first_pass = (sum(result == "pass" for result in first.values()) / len(first)
                      if first and complete_review_coverage else None)
        test_rows = harness.execute(
            "SELECT task_id,result FROM runs WHERE kind='test' AND task_id IN ("
            + ",".join("?" for _ in tasks) + ") ORDER BY task_id,created_at,id",
            tuple(tasks)).fetchall() if tasks else []
        first_test = {}
        for row in test_rows:
            first_test.setdefault(int(row["task_id"]), row["result"].lower())
        transition = company.execute(
            "SELECT created_at FROM project_transitions WHERE project_id=? "
            "AND to_state='RELEASE_READY' ORDER BY id LIMIT 1", (project_id,)).fetchone()
        assignment_count = None
        provider_duration = None
        # RuntimeAssignment is an existing durable event store, not a Company
        # column. An unavailable store must not be misreported as zero calls.
        try:
            from harness import durable
            assignments = [a for a in durable.list_runtime_assignments(root=root)
                           if int(a.get("task_id", -1)) in tasks]
            assignment_count = len(assignments)
            durations = [_seconds(a["started_at"], a.get("ended_at"))
                         for a in assignments if a.get("started_at")]
            provider_duration = sum(value for value in durations if value is not None)
            if not durations or any(value is None for value in durations):
                provider_duration = None
        except (OSError, ValueError, KeyError, sqlite3.Error):
            pass
        dimensions = Counter()
        for row in finding_rows:
            try:
                value = json.loads(row["evidence"] or "{}")
            except (ValueError, TypeError):
                continue
            if isinstance(value, dict) and value.get("dimension"):
                dimensions[str(value["dimension"])] += 1
        return {
            "schema_version": 1, "project_id": project_id,
            "definitions": {
                "first_pass_review": "earliest governed review run per project Task",
                "rework": "project_rework rows; execution retries excluded",
                "blocked_tasks": "current Harness Task status BLOCKED",
                "lead_time": "Project created_at to first RELEASE_READY transition",
            },
            "project": {
                "state": project["state"],
                "lead_time_seconds": _seconds(project["created_at"], transition[0] if transition else None),
                "task_count": len(tasks), "blocked_task_count": states["BLOCKED"],
                "task_states": dict(states),
            },
            "quality": {
                "first_pass_governed_review_rate": first_pass,
                "first_pass_governed_review_count": len(first),
                "first_pass_review_coverage_complete": complete_review_coverage,
                "first_pass_test_rate": (
                    sum(value == "pass" for value in first_test.values()) / len(first_test)
                    if first_test else None),
                "functional_first_pass_rate": None,
                "finding_count": len(finding_rows),
                "blocking_finding_count": sum(not row["resolved"] and row["severity"] in
                                              ("blocker", "major") for row in finding_rows),
                "finding_dimensions": dict(dimensions),
                "visual_first_pass_rate": None,
                "ux_first_pass_rate": None,
                "escaped_defects": None,
            },
            "rework": {
                "count": len(rework_rows),
                "per_task": len(rework_rows) / len(tasks) if tasks else None,
                "by_capability": dict(rework_by_capability),
            },
            "roles": {
                "review_fail_count": dict(review_fail_by_capability),
                "finding_count": dict(finding_by_capability),
                "task_count": dict(Counter(tasks.values())),
                "completed_task_count": dict(complete_by_capability),
            },
            "execution": {
                "runtime_assignment_count": assignment_count,
                "runtime_assignment_duration_seconds": provider_duration,
                "provider_calls": None,
                "provider_duration_seconds": None,
                "tokens": None, "cost": None,
            },
            "engineering_quality": {
                "quality_level_distribution": dict(quality_levels),
                "profile_usage": dict(profile_usage),
            },
            "baseline": "BASELINE_NOT_AVAILABLE",
        }
