"""Bounded read-only views, not a store, lifecycle or promotion path.

The caller supplies a trusted Project binding. Browser snapshots are transient,
untrusted source data, never canonical notes or executable context.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import stat
from contextlib import closing

from . import schema
from .errors import KnowledgeUnavailable

MAX_FILES = 80
MAX_FILE_BYTES = 24000
MAX_TOTAL_BYTES = 512000


def relative_markdown(value: str) -> str:
    if not isinstance(value, str) or not value or len(value) > 240:
        raise ValueError("Invalid relative Markdown path")
    if "\\" in value or any(ord(c) < 32 for c in value) or ":" in value:
        raise ValueError("Invalid relative Markdown path")
    parts = value.split("/")
    if any(p in {"", ".", ".."} or p.startswith(".") for p in parts):
        raise ValueError("Excluded or escaping path")
    path = PurePosixPath(value)
    if path.is_absolute() or path.suffix.lower() not in {".md", ".markdown"}:
        raise ValueError("Markdown only")
    if any(p.casefold() in {"node_modules", "credentials", "secrets", "private", "config"} or
           ".sync-conflict-" in p for p in parts):
        raise ValueError("Excluded sensitive or conflict file")
    return value


def read_markdown(root: Path, relative: str) -> str:
    """openat+O_NOFOLLOW for every component; no source write or shell command."""
    relative_markdown(relative)
    if (os.name != 'posix' or not all(hasattr(os, name) for name in ('O_NOFOLLOW','O_DIRECTORY','O_NONBLOCK'))
            or os.open not in os.supports_dir_fd):
        raise ValueError('POSIX descriptor isolation unavailable for bound Markdown reads')
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    if not root.is_absolute():
        raise ValueError("Absolute bound root required")
    directory = os.open(root.anchor, flags | os.O_DIRECTORY)
    try:
        for part in root.parts[1:]:
            child = os.open(part, flags | os.O_DIRECTORY, dir_fd=directory)
            os.close(directory)
            directory = child
        parts = relative.split("/")
        for part in parts[:-1]:
            child = os.open(part, flags | os.O_DIRECTORY, dir_fd=directory)
            os.close(directory)
            directory = child
        fd = os.open(parts[-1], flags, dir_fd=directory)
        try:
            before = os.fstat(fd)
            if not stat.S_ISREG(before.st_mode) or before.st_size > MAX_FILE_BYTES or before.st_nlink != 1:
                raise ValueError("Unsupported or oversized file")
            data = os.read(fd, MAX_FILE_BYTES + 1)
            after = os.fstat(fd)
            if len(data) > MAX_FILE_BYTES or (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                raise ValueError("File changed during read")
            return data.decode("utf-8")
        finally:
            os.close(fd)
    finally:
        os.close(directory)


def preview(files: list) -> dict:
    if not isinstance(files, list) or len(files) > MAX_FILES:
        raise ValueError("Too many files")
    notes, errors, seen, total = [], [], set(), 0
    for entry in files:
        if not isinstance(entry, dict) or set(entry) != {"path", "content"}:
            raise ValueError("Only relative path and content are accepted")
        path, text = entry["path"], entry["content"]
        relative_markdown(path)
        if path.casefold() in seen or not isinstance(text, str):
            raise ValueError("Duplicate path or invalid text")
        seen.add(path.casefold())
        size = len(text.encode("utf-8")); total += size
        if size > MAX_FILE_BYTES or total > MAX_TOTAL_BYTES:
            raise ValueError("Snapshot size limit exceeded")
        if schema.scan_secrets(text):
            errors.append({"path": path, "code": "SENSITIVE_CONTENT_EXCLUDED"})
            continue
        if text.startswith("---") and ("\n---" not in text[3:] or any(
                token in text.split("\n---", 1)[0] for token in ("!!", "&", "*", "{", "}"))):
            errors.append({"path": path, "code": "UNSUPPORTED_FRONTMATTER"})
            continue
        note = schema.parse(text)
        notes.append({"id": path, "title": note.title or PurePosixPath(path).stem,
                      "path": path, "content": note.body, "type": "source",
                      "status": "RAW_PREVIEW", "version": None,
                      "content_hash": hashlib.sha256(text.encode()).hexdigest(),
                      "declared_status": note.status or None, "links": note.links(),
                      "sources": [], "trust": "UNVALIDATED"})
    # Resolve exact path or unique stem only, never guess ambiguous links.
    targets = {}
    for n in notes:
        for alias in {n["path"], str(PurePosixPath(n["path"]).with_suffix("")), PurePosixPath(n["path"]).stem}:
            targets.setdefault(alias, set()).add(n["id"])
    edges = []
    for n in notes:
        for link in n.pop("links"):
            matches = targets.get(link, set())
            if len(matches) == 1:
                edges.append({"source": n["id"], "target": next(iter(matches)), "type": "WIKILINK"})
    return {"notes": notes, "edges": edges, "errors": errors,
            "mode": "TRANSIENT_BROWSER_SNAPSHOT", "persisted": False,
            "execution_cost_type": "DETERMINISTIC", "provider_invocations": 0,
            "evolution": {"improvement": "NOT_MEASURED", "applications": []}}


def project_view(gateway, note_ids: list[str], task_ids: list[int]) -> dict:
    """Only explicit note IDs, only current bytes, only scoped canonical refs."""
    if len(note_ids) > MAX_FILES:
        raise ValueError("Knowledge binding too large")
    notes, edges, errors, applications = [], [], [], []
    allowed, allowed_tasks, total = set(note_ids), set(task_ids), 0
    with closing(gateway.ledger.connect(read_only=True)) as conn:
        evidence = {}
        if allowed_tasks:
            placeholders = ",".join("?" for _ in allowed_tasks)
            if conn.execute("SELECT 1 FROM sqlite_master WHERE name='company_evidence_provenance'").fetchone():
                evidence = {r[0]: r[1] for r in conn.execute(
                    f"SELECT evidence_id,task_id FROM company_evidence_provenance WHERE task_id IN ({placeholders})", tuple(allowed_tasks))}
        for note_id in note_ids:
            row = gateway.ledger.note(conn, note_id)
            if not row:
                errors.append({"id": note_id, "code": "NOT_INDEXED"}); continue
            try:
                text = read_markdown(gateway.vault.root, row["path"])
                total += len(text.encode())
                if total > MAX_TOTAL_BYTES:
                    raise ValueError("Knowledge view too large")
                if hashlib.sha256(text.encode()).hexdigest() != row["content_hash"]:
                    raise ValueError("STALE_CONTENT")
                if schema.scan_secrets(text):
                    raise ValueError("SENSITIVE_CONTENT_EXCLUDED")
                parsed = schema.parse(text)
            except (ValueError, OSError, UnicodeError):
                errors.append({"id": note_id, "code": "STALE_OR_UNREADABLE"}); continue
            refs = [ref for ref in parsed.sources if
                    (ref.startswith("task:") and ref[5:].isdigit() and int(ref[5:]) in allowed_tasks) or
                    (ref.startswith("evidence:") and ref[9:] in evidence) or
                    (ref.startswith("wiki:") and ref[5:] in allowed)]
            trust = conn.execute("SELECT trust FROM knowledge_trust WHERE note_id=?", (note_id,)).fetchone()
            revisions = [dict(r) for r in conn.execute(
                "SELECT revision_id,version,new_hash,operation,created_at FROM knowledge_revisions "
                "WHERE note_id=? ORDER BY version DESC LIMIT 50", (note_id,))]
            notes.append({"id": note_id, "title": row["title"], "path": row["path"],
                          "content": parsed.body, "type": row["type"], "status": row["status"],
                          "version": row["version"], "content_hash": row["content_hash"],
                          "trust": trust[0] if trust else "NOT_ASSESSED", "sources": refs,
                          "revisions": revisions, "revision_history_limit": 50,
                          "candidates": [dict(c) for c in conn.execute(
                              "SELECT candidate_id,kind,status,created_at FROM knowledge_candidates "
                              "WHERE note_id=? ORDER BY created_at DESC LIMIT 20", (note_id,))],
                          "candidate_history_limit": 20})
            for target in gateway.ledger.links(conn, note_id):
                if target in allowed:
                    edges.append({"source": note_id, "target": target, "type": "KNOWLEDGE_LINK"})
            for old in parsed.meta.get("supersedes", []):
                if old in allowed:
                    edges.append({"source": old, "target": note_id, "type": "SUPERSEDED_BY"})
            for ref in refs:
                if ref.startswith("task:") and row["type"] == "experience":
                    edges.append({"source": ref, "target": note_id, "type": "TASK_EXPERIENCE"})
                elif ref.startswith("evidence:"):
                    edges.append({"source": note_id, "target": ref, "type": "SOURCE_EVIDENCE"})
            for reuse in conn.execute("SELECT reuse_id,task_id,stage,created_at,detail_json FROM knowledge_reuse WHERE note_id=? AND consumer NOT LIKE 'customer-context-v1:%' ORDER BY created_at DESC LIMIT 100", (note_id,)):
                if reuse["task_id"] in allowed_tasks:
                    item = {k: reuse[k] for k in ("reuse_id", "task_id", "stage", "created_at")}
                    detail = json.loads(reuse["detail_json"])
                    item.update({k: detail[k] for k in ("revision_hash", "revision_version") if k in detail})
                    item["historical_revision"] = (detail.get("revision_hash") != row["content_hash"]
                                                   if detail.get("revision_hash") else None)
                    applications.append(dict(item, note_id=note_id))
        visible = {n["id"] for n in notes}
        edges = [e for e in edges if (e["source"] in visible or e["source"].startswith("task:")) and
                 (e["target"] in visible or e["target"].startswith("evidence:"))]
    return {"notes": notes, "edges": edges, "errors": errors, "mode": "SCOPED_GATEWAY_READ_ONLY",
            "persisted": True, "execution_cost_type": "DETERMINISTIC", "provider_invocations": 0,
            "evolution": {"improvement": "NOT_MEASURED", "applications": applications}}
