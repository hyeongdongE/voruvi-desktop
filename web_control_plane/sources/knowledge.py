"""Small Knowledge ledger references; never loads Vault content."""
from __future__ import annotations

from pathlib import Path

from ..contract import bounded, clipped, DIRECT
from ..read_only import connect_read_only, SourceReadError, has_table


class KnowledgeSource:
    name = "knowledge"

    def __init__(self, database: Path | str) -> None:
        self.database = Path(database)

    @staticmethod
    def _watermark(conn) -> dict:
        revision = conn.execute(
            "SELECT revision_id,created_at FROM knowledge_revisions WHERE operation NOT LIKE 'managed-%' "
            "ORDER BY created_at DESC,revision_id DESC LIMIT 1").fetchone()
        return {"kind": "latest_revision", "value": (
            {"revision_id": revision["revision_id"], "created_at": revision["created_at"]}
            if revision else None)}

    def watermark(self) -> dict:
        with connect_read_only(self.database, self.name) as conn:
            if not has_table(conn, "knowledge_revisions"):
                raise SourceReadError(self.name, "knowledge ledger unavailable")
            return self._watermark(conn)

    def read(self, limits) -> dict:
        with connect_read_only(self.database, self.name) as conn:
            required = {"knowledge_notes", "knowledge_revisions",
                        "knowledge_candidates", "knowledge_conflicts", "knowledge_sources"}
            if not all(has_table(conn, name) for name in required):
                raise SourceReadError(self.name, "knowledge ledger unavailable")
            total = conn.execute("SELECT COUNT(*) n FROM knowledge_notes").fetchone()["n"]
            rows = conn.execute(
                "SELECT note_id,type,status,title,summary,version,content_hash,"
                "source_count,updated_at FROM knowledge_notes "
                "ORDER BY updated_at DESC,note_id LIMIT ?",
                (limits.max_knowledge_refs,),
            ).fetchall()
            refs = [{
                "note_id": r["note_id"], "type": r["type"], "status": r["status"],
                "title": clipped(r["title"], limits.max_summary_chars)[0],
                "summary": clipped(r["summary"], limits.max_summary_chars)[0],
                "version": int(r["version"]), "content_hash": r["content_hash"],
                "source_count": int(r["source_count"]), "updated_at": r["updated_at"],
                "detail_ref": f"knowledge-note:{r['note_id']}",
                "source": "knowledge.note", "confidence": DIRECT,
            } for r in rows]
            counts = {
                "notes": total,
                "canonical": conn.execute(
                    "SELECT COUNT(*) n FROM knowledge_notes WHERE status='canonical'").fetchone()["n"],
                "candidates": conn.execute(
                    "SELECT COUNT(*) n FROM knowledge_candidates WHERE status='CANDIDATE'").fetchone()["n"],
                "open_conflicts": conn.execute(
                    "SELECT COUNT(*) n FROM knowledge_conflicts WHERE status='OPEN'").fetchone()["n"],
                "sources": conn.execute("SELECT COUNT(*) n FROM knowledge_sources WHERE classification<>'customer-managed-raw'").fetchone()["n"],
            }
            return {
                "counts": counts,
                "refs": bounded(refs, total=total, limit=limits.max_knowledge_refs,
                                detail_ref="knowledge-index"),
                "watermark": self._watermark(conn),
            }
