"""Narrow, canonical customer Project source binding.

This is configuration of an existing Company Project, not a repository
management system. Execution always resolves this binding from Company state;
neither process cwd nor a Provider-supplied path is authoritative.
"""
from __future__ import annotations

import sqlite3
import subprocess
from pathlib import Path

class ProjectSourceError(ValueError):
    pass


def _git_root(path: Path) -> Path:
    if not path.is_dir():
        raise ProjectSourceError("Project source root is unavailable")
    result = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"], cwd=path,
        capture_output=True, text=True, check=False,
    )
    if result.returncode:
        raise ProjectSourceError("Project source root is not a Git repository")
    return Path(result.stdout.strip()).resolve()


def bind_source(conn: sqlite3.Connection, control_root: Path,
                project_id: int, source_root: Path) -> dict:
    """Bind an existing Project to one distinct, exact Git worktree."""
    control = Path(control_root).resolve()
    source = Path(source_root).resolve()
    if (_git_root(source) != source or source == control or
            source.is_relative_to(control) or control.is_relative_to(source)):
        raise ProjectSourceError("Project source must be a distinct Git root")
    if conn.execute("SELECT 1 FROM projects WHERE id=?", (project_id,)).fetchone() is None:
        raise ProjectSourceError("Project does not exist")
    existing = conn.execute(
        "SELECT source_root FROM project_source_bindings WHERE project_id=?",
        (project_id,),
    ).fetchone()
    if existing is not None:
        if existing["source_root"] != str(source):
            raise ProjectSourceError("Project source binding is immutable")
        return source_identity(conn, control, project_id)
    other = conn.execute(
        "SELECT project_id FROM project_source_bindings WHERE source_root=?",
        (str(source),),
    ).fetchone()
    if other is not None:
        raise ProjectSourceError("source root belongs to another Project")
    from .db import now
    conn.execute(
        "INSERT INTO project_source_bindings(project_id,source_root,created_at)"
        " VALUES(?,?,?)", (project_id, str(source), now()),
    )
    conn.commit()
    return source_identity(conn, control, project_id)


def source_identity(conn: sqlite3.Connection, control_root: Path,
                    project_id: int) -> dict:
    row = conn.execute(
        "SELECT source_root FROM project_source_bindings WHERE project_id=?",
        (project_id,),
    ).fetchone()
    if row is None:
        raise ProjectSourceError("Project source binding is missing")
    source = Path(row["source_root"]).resolve()
    control = Path(control_root).resolve()
    if (_git_root(source) != source or source == control or
            source.is_relative_to(control) or control.is_relative_to(source)):
        raise ProjectSourceError("Project source binding is invalid")
    from .adapters.engineering import harness_fingerprint
    return {"project_id": project_id, "source_root": str(source),
            "source_fingerprint": harness_fingerprint.worktree_fingerprint(
                source, project_source=True)}
