"""Small, provably read-only access helpers for canonical stores."""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
import sqlite3
from typing import Iterator


class SourceReadError(RuntimeError):
    """A browser-safe source failure; paths, SQL and tracebacks are omitted."""

    def __init__(self, source: str, reason: str = "canonical source unavailable"):
        self.source = source
        self.reason = reason
        super().__init__(f"{source}: {reason}")


_DENIED = {
    sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE,
    sqlite3.SQLITE_CREATE_INDEX, sqlite3.SQLITE_CREATE_TABLE,
    sqlite3.SQLITE_CREATE_TEMP_INDEX, sqlite3.SQLITE_CREATE_TEMP_TABLE,
    sqlite3.SQLITE_CREATE_TEMP_TRIGGER, sqlite3.SQLITE_CREATE_TEMP_VIEW,
    sqlite3.SQLITE_CREATE_TRIGGER, sqlite3.SQLITE_CREATE_VIEW,
    sqlite3.SQLITE_DROP_INDEX, sqlite3.SQLITE_DROP_TABLE,
    sqlite3.SQLITE_DROP_TEMP_INDEX, sqlite3.SQLITE_DROP_TEMP_TABLE,
    sqlite3.SQLITE_DROP_TEMP_TRIGGER, sqlite3.SQLITE_DROP_TEMP_VIEW,
    sqlite3.SQLITE_DROP_TRIGGER, sqlite3.SQLITE_DROP_VIEW,
    sqlite3.SQLITE_ALTER_TABLE, sqlite3.SQLITE_REINDEX,
}


def _deny_mutation(action, _arg1, _arg2, _database, _trigger):
    return sqlite3.SQLITE_DENY if action in _DENIED else sqlite3.SQLITE_OK


@contextmanager
def connect_read_only(path: Path | str, source: str) -> Iterator[sqlite3.Connection]:
    """Open an existing SQLite database without creating or migrating it."""
    target = Path(path).resolve()
    if not target.is_file():
        raise SourceReadError(source)
    try:
        uri = target.as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=5)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        conn.set_authorizer(_deny_mutation)
    except sqlite3.Error as exc:
        raise SourceReadError(source) from exc
    try:
        yield conn
    except sqlite3.Error as exc:
        raise SourceReadError(source) from exc
    finally:
        conn.close()


def has_table(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone()
    return row is not None


def safe_error(source: str) -> dict:
    return {"source": source, "ok": False,
            "error_summary": "canonical source unavailable"}
