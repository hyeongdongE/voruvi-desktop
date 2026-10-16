from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


@dataclass(frozen=True)
class CacheContext:
    git_head: str
    branch: str
    requirement_digest: str = ""
    task_scope_digest: str = ""
    contract_digest: str = ""
    dependency_digest: str = ""


@dataclass(frozen=True)
class FileReadRecord:
    task_id: int | None
    provider: str
    path: str
    content_hash: str
    scope: str
    symbols: tuple[str, ...]
    context: CacheContext
    content: str
    read_at_ns: int


@dataclass(frozen=True)
class CacheRead:
    content: str
    content_hash: str
    hit: bool
    invalidation_reason: str | None
    provider_bytes_saved: int


class ContextReadCache:
    """Task-aware provider read cache with content-hash validation.

    Hash validation may still touch the local file. A hit means the provider does
    not receive or reason over duplicate content; it never means an unchecked
    assertion that a file is unchanged.
    """

    def __init__(self, repository: str | Path,
                 event: Callable[[str, dict], None] | None = None) -> None:
        self.repository = Path(repository).resolve()
        self.records: dict[tuple, FileReadRecord] = {}
        self.event = event or (lambda _name, _data: None)

    def _path(self, relative: str) -> Path:
        path = (self.repository / relative).resolve()
        if self.repository not in path.parents and path != self.repository:
            raise ValueError("cached read escapes repository")
        return path

    @staticmethod
    def _key(task_id, provider, path, scope, symbols) -> tuple:
        return task_id, provider, path, scope, tuple(sorted(symbols))

    @staticmethod
    def _reason(old: FileReadRecord, digest: str, context: CacheContext) -> str | None:
        if old.content_hash != digest: return "FILE_HASH_CHANGED"
        if old.context.git_head != context.git_head: return "GIT_HEAD_CHANGED"
        if old.context.branch != context.branch: return "BRANCH_CHANGED"
        if old.context.requirement_digest != context.requirement_digest:
            return "REQUIREMENT_CHANGED"
        if old.context.task_scope_digest != context.task_scope_digest:
            return "TASK_SCOPE_CHANGED"
        if old.context.contract_digest != context.contract_digest:
            return "CONTRACT_CHANGED"
        if old.context.dependency_digest != context.dependency_digest:
            return "DEPENDENCY_CHANGED"
        return None

    def read(self, *, task_id: int | None, provider: str, path: str,
             context: CacheContext, scope: str = "full",
             symbols: tuple[str, ...] = ()) -> CacheRead:
        resolved = self._path(path)
        raw = resolved.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        key = self._key(task_id, provider, path, scope, symbols)
        existing = self.records.get(key)
        if existing:
            reason = self._reason(existing, digest, context)
            if reason is None:
                saved = len(existing.content.encode("utf-8"))
                self.event("cache_hit", {"path": path, "bytes_saved": saved})
                return CacheRead(existing.content, digest, True, None, saved)
        else:
            reason = "MISS"

        content = raw.decode("utf-8")
        record = FileReadRecord(task_id, provider, path, digest, scope,
                                tuple(sorted(symbols)), context, content,
                                resolved.stat().st_mtime_ns)
        self.records[key] = record
        self.event("cache_miss", {"path": path, "reason": reason})
        return CacheRead(content, digest, False, reason, 0)

    def trust_claim(self, *, path: str, claimed_hash: str | None) -> None:
        if not claimed_hash:
            raise ValueError(f"cache claim for {path} has no content hash")
        actual = hashlib.sha256(self._path(path).read_bytes()).hexdigest()
        if claimed_hash != actual:
            raise ValueError(f"cache claim for {path} is stale")

    def invalidate_task(self, task_id: int) -> int:
        doomed = [key for key, record in self.records.items()
                  if record.task_id == task_id]
        for key in doomed: del self.records[key]
        self.event("cache_invalidate", {"task_id": task_id, "count": len(doomed)})
        return len(doomed)
