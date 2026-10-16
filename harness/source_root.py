"""Resolve the exact customer source of a canonical Project Task.

The Harness DB stays in the control-plane root. This module only selects the
source used for execution, test, Review, and freshness. A caller-provided
workspace is never accepted as an authority for Project work.
"""
from __future__ import annotations

import sqlite3
import subprocess
from pathlib import Path

from . import tasks


class SourceRootError(ValueError):
    pass


def _company_readonly(control: Path) -> sqlite3.Connection:
    path = control / "_workspace" / "company.db"
    if not path.is_file():
        raise SourceRootError("Company Project source store is unavailable")
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only=ON")
    return conn


def _bound_root(conn: sqlite3.Connection, control: Path,
                project_id: int) -> Path:
    row = conn.execute(
        "SELECT source_root FROM project_source_bindings WHERE project_id=?",
        (project_id,),
    ).fetchone()
    if row is None:
        raise SourceRootError("Project source binding is missing")
    source = Path(row["source_root"]).resolve()
    if (not source.is_dir() or source == control or
            source.is_relative_to(control) or control.is_relative_to(source)):
        raise SourceRootError("Project source root is invalid or unavailable")
    git = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"], cwd=source,
        capture_output=True, text=True, check=False,
    )
    if git.returncode or Path(git.stdout.strip()).resolve() != source:
        raise SourceRootError("Project source is not its exact Git root")
    return source


def for_task(harness_conn: sqlite3.Connection, control_root: Path,
             task_id: int) -> Path:
    control = Path(control_root).resolve()
    task = tasks.resolve_task(harness_conn, task_id)
    validation = tasks.validation(task)
    if not validation.get("project_source_bound"):
        return control
    project_id = validation.get("project_id")
    if not isinstance(project_id, int):
        raise SourceRootError("Project Task lacks canonical Project identity")
    company_conn = _company_readonly(control)
    try:
        work = company_conn.execute(
            "SELECT 1 FROM project_work_requests WHERE task_id=? AND project_id=?",
            (task_id, project_id),
        ).fetchone()
        goal = company_conn.execute(
            "SELECT 1 FROM project_goals WHERE goal_id=? AND project_id=?",
            (int(task["goal_id"]), project_id),
        ).fetchone()
        if work is None and goal is None:
            raise SourceRootError("Task/Project source ownership mismatch")
        return _bound_root(company_conn, control, project_id)
    finally:
        company_conn.close()


def require_dispatch_source(harness_conn: sqlite3.Connection,
                            control_root: Path, task_id: int) -> Path:
    """Do not dispatch customer implementation into the Company checkout."""
    control = Path(control_root).resolve()
    task = tasks.resolve_task(harness_conn, task_id)
    validation = tasks.validation(task)
    company_path = control / "_workspace" / "company.db"
    def customer_work(capability: object, kind: object) -> bool:
        return (isinstance(capability, str) and
                (capability.startswith(("frontend.", "backend.",
                                        "architecture.")) or
                 (capability == "test.run" and kind in {
                     "BrowserQAReport", "BROWSER_QA_REPORT"})))

    if not company_path.is_file():
        capability = validation.get("required_capability")
        if (validation.get("project_source_bound") or
                (isinstance(validation.get("project_id"), int) and
                 customer_work(capability, validation.get("expected_artifact_kind")))):
            raise SourceRootError("Company Project source store is unavailable")
        return control
    company_conn = _company_readonly(control)
    try:
        work = company_conn.execute(
            "SELECT project_id,required_capability,expected_artifact_kind"
            " FROM project_work_requests"
            " WHERE task_id=?", (task_id,),
        ).fetchone()
        if work is not None and customer_work(
                work["required_capability"], work["expected_artifact_kind"]):
            _bound_root(company_conn, control, int(work["project_id"]))
            task = tasks.resolve_task(harness_conn, task_id)
            if not tasks.validation(task).get("project_source_bound"):
                raise SourceRootError("Task predates Project source binding")
    finally:
        company_conn.close()
    return for_task(harness_conn, control, task_id)
