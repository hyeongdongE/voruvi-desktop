"""Bounded source identity for customer-project checks, not Trust Root."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path


_IGNORE = frozenset((".git", ".gradle", "node_modules", "build", "dist",
                     "_workspace", "__pycache__"))


def artifact_source_target(company_conn, root: Path, link_id: str) -> Path:
    """Resolve the source declared by the exact, verified Project Artifact."""
    from company.delivery_spine import artifact_link

    root = Path(root).resolve()
    link = artifact_link(company_conn, root, link_id)
    if link["project_source_fingerprint"] is not None:
        # Cross-root Artifacts are bound by Company configuration, not a
        # Provider-declared entrypoint or the operator's current directory.
        from company.project_source import source_identity
        artifact_link(company_conn, root, link_id, require_current_source=True)
        identity = source_identity(company_conn, root, link["project_id"])
        return Path(identity["source_root"])
    if link["origin"] == "SUPERVISOR_HANDOFF":
        handoff = json.loads(Path(link["handoff_path"]).read_text(encoding="utf-8"))
        matches = [item for item in handoff.get("artifacts", [])
                   if item.get("artifact_id") == link["artifact_id"]]
        if len(matches) != 1:
            raise ValueError("ARTIFACT_SOURCE_AMBIGUOUS")
        body = matches[0].get("body")
    elif link["origin"] == "COMPANY":
        row = company_conn.execute(
            "SELECT payload FROM artifacts WHERE project_id=? AND artifact_id=?",
            (link["project_id"], link["artifact_id"])).fetchone()
        body = json.loads(row["payload"]) if row else None
    else:
        raise ValueError("ARTIFACT_SOURCE_UNSUPPORTED")
    entrypoint = body.get("entrypoint") if isinstance(body, dict) else None
    if not isinstance(entrypoint, str) or not entrypoint.strip():
        raise ValueError("ARTIFACT_SOURCE_ENTRYPOINT_REQUIRED")
    relative = Path(entrypoint)
    target = (root / relative).resolve()
    if relative.is_absolute() or not target.is_relative_to(root) or not target.is_dir():
        raise ValueError("ARTIFACT_SOURCE_ENTRYPOINT_INVALID")
    return target


def project_tree_sha256(root: Path) -> str:
    root = Path(root).resolve()
    if not root.is_dir():
        raise ValueError("PROJECT_SOURCE_MISSING")
    files = []
    for path in root.rglob("*"):
        relative = path.relative_to(root)
        if any(part in _IGNORE for part in relative.parts):
            continue
        if path.is_symlink():
            raise ValueError("PROJECT_SOURCE_SYMLINK_UNSUPPORTED")
        if path.is_file():
            if path.stat().st_size > 4_000_000:
                raise ValueError("PROJECT_SOURCE_FILE_TOO_LARGE")
            files.append(path)
        if len(files) > 5000:
            raise ValueError("PROJECT_SOURCE_TOO_LARGE")
    digest = hashlib.sha256()
    for path in sorted(files):
        relative = str(path.relative_to(root)).encode("utf-8")
        body = path.read_bytes()
        digest.update(len(relative).to_bytes(4, "big") + relative)
        digest.update(len(body).to_bytes(8, "big") + body)
    return digest.hexdigest()
