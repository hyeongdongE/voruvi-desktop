"""Note-level ledger — version, hash, revision lineage, candidate, conflict.

## 왜 또 DB 를 만들지 않는가

§12 — single-host Ubuntu 다. 분산 lock infrastructure 를 처음부터 도입하지
않는다. 기존 persistence 로 충분하면 그것을 쓴다.

그래서 기존 상태 DB 를 **그대로** 쓴다. `company_session/store.py` 가 여는
같은 파일이고, 같은 방식(`CREATE TABLE IF NOT EXISTS`)으로 표만 더한다.
기존 표·인덱스·gate semantics 는 건드리지 않는다.

## 왜 `company_sessions.state_version` 으로는 안 되는가

그것은 **세션 단위** 카운터 하나다. Note 별 낙관적 동시성에는 note 마다
독립된 version 이 필요하다 — 그렇지 않으면 Codex 가 note A 를 쓰는 동안
Claude 는 note B 도 쓸 수 없다 (§10 이 금지하는 사실상의 global lock).

그래서 계층을 둘로 나눈다:

    company_sessions.state_version   Company 사실의 canonical 축 (그대로)
    knowledge_notes.version          Note 하나의 축 (여기서 추가)

Knowledge write 는 `state_version` 을 올리지 않는다. 지식 갱신이 Company
상태 version 을 움직이면 진행 중인 provider 의 `expected_version` 이 모두
stale 이 되어 **Knowledge 쓰기가 Company 작업을 깨뜨린다** (§53 위반).

## Global lock 을 쓰지 않는 방법

SQLite 의 `BEGIN IMMEDIATE` 는 write transaction 을 직렬화하지만 그 구간은
**수 밀리초**다. Vault 전체를 잠그는 것과는 다르다 — 서로 다른 note 에 대한
쓰기는 순서만 정해지고 둘 다 성공한다. 같은 note 에 대해서만 두 번째가
`WRITE_CONFLICT` 로 거부된다. 그것이 §10/§11 이 요구한 것이다.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from .errors import KnowledgeUnavailable

#: Knowledge 표만 만든다. 기존 표는 건드리지 않는다.
#:
#: `knowledge_notes.version` 은 1 부터 시작한다 (첫 commit 이후). 아직 없는
#: note 를 쓰려면 `base_version=0` 을 보낸다 — "없는 상태" 를 명시적인 값으로
#: 두면 "새 note" 와 "stale write" 를 구분할 수 있다.
SCHEMA = """
CREATE TABLE IF NOT EXISTS knowledge_notes (
    note_id TEXT PRIMARY KEY,
    path TEXT NOT NULL UNIQUE,
    type TEXT NOT NULL,
    status TEXT NOT NULL,
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    version INTEGER NOT NULL,
    content_hash TEXT NOT NULL,
    source_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS knowledge_revisions (
    revision_id TEXT PRIMARY KEY,
    note_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    previous_version INTEGER NOT NULL,
    previous_hash TEXT NOT NULL,
    new_hash TEXT NOT NULL,
    operation TEXT NOT NULL,
    writer TEXT NOT NULL,
    provider TEXT,
    provider_metadata_json TEXT NOT NULL,
    company_session_id TEXT,
    task_id INTEGER,
    attempt INTEGER,
    candidate_id TEXT,
    evidence_refs_json TEXT NOT NULL,
    summary TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS knowledge_revision_version
    ON knowledge_revisions(note_id, version);

CREATE TABLE IF NOT EXISTS knowledge_candidates (
    candidate_id TEXT PRIMARY KEY,
    note_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    type TEXT NOT NULL,
    status TEXT NOT NULL,
    writer TEXT NOT NULL,
    provider TEXT,
    company_session_id TEXT,
    task_id INTEGER,
    base_version INTEGER NOT NULL,
    base_hash TEXT NOT NULL,
    content TEXT NOT NULL,
    reason TEXT NOT NULL,
    evidence_refs_json TEXT NOT NULL,
    decision TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    decided_at TEXT
);

CREATE TABLE IF NOT EXISTS knowledge_conflicts (
    conflict_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    note_id TEXT,
    candidate_id TEXT,
    status TEXT NOT NULL,
    detail_json TEXT NOT NULL,
    detected_at TEXT NOT NULL,
    resolved_at TEXT,
    resolution TEXT
);

CREATE TABLE IF NOT EXISTS knowledge_sources (
    source_id TEXT PRIMARY KEY,
    original_name TEXT NOT NULL,
    path TEXT NOT NULL,
    source_type TEXT NOT NULL,
    content_hash TEXT NOT NULL UNIQUE,
    size_bytes INTEGER NOT NULL,
    origin TEXT,
    classification TEXT NOT NULL,
    company_session_id TEXT,
    task_id INTEGER,
    ingested_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS knowledge_links (
    note_id TEXT NOT NULL,
    target TEXT NOT NULL,
    PRIMARY KEY(note_id, target)
);

-- Knowledge Harvest 기록. 한 행 = 한 출처(source)의 한 판(fingerprint)을 한
-- schema 판으로 본 결과. harvest_id 가 그 셋의 결정론적 해시라서 같은 출처를
-- 다시 보면 같은 행에 닿는다 (재시작해도 중복 note 가 생기지 않는다).
-- **Harness 상태가 아니다** — Task 완료는 이 표를 보지 않는다.
CREATE TABLE IF NOT EXISTS knowledge_harvests (
    harvest_id TEXT PRIMARY KEY,
    source_kind TEXT NOT NULL,
    source_ref TEXT NOT NULL,
    source_fingerprint TEXT NOT NULL,
    schema_version INTEGER NOT NULL,
    status TEXT NOT NULL,
    signals_json TEXT NOT NULL,
    decisions_json TEXT NOT NULL,
    candidate_ids_json TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    lease_owner TEXT,
    lease_expires_at TEXT,
    error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS knowledge_harvest_source
    ON knowledge_harvests(source_kind, source_ref);

-- 저장된 지식이 나중 일에 **쓰였다는 사실**. 옳았다는 뜻이 아니다.
CREATE TABLE IF NOT EXISTS knowledge_reuse (
    reuse_id TEXT PRIMARY KEY,
    note_id TEXT,
    candidate_id TEXT,
    stage TEXT NOT NULL,
    consumer TEXT NOT NULL,
    company_session_id TEXT,
    task_id INTEGER,
    query TEXT NOT NULL,
    detail_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS knowledge_reuse_note ON knowledge_reuse(note_id);

-- 독립 검토. 한 행 = 한 후보의 한 내용(content_sha256)을 한 AI 가 본 판정.
-- 내용이 바뀌면 옛 판정은 그 내용에 대한 것이므로 다시 검토한다.
CREATE TABLE IF NOT EXISTS knowledge_reviews (
    review_id TEXT PRIMARY KEY,
    candidate_id TEXT NOT NULL,
    content_sha256 TEXT NOT NULL,
    author_provider TEXT NOT NULL,
    reviewer_provider TEXT NOT NULL,
    verdict TEXT NOT NULL,
    detail_json TEXT NOT NULL,
    prompt_sha256 TEXT NOT NULL,
    duration_ms INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS knowledge_review_candidate
    ON knowledge_reviews(candidate_id, content_sha256);

-- 자동 승격된 지식의 신뢰 단계. **lifecycle 이 아니다** — note 는 canonical 이고
-- 이 표는 그것이 실제 일에서 어떻게 쓰였는지에서 나온 파생 판단이다.
CREATE TABLE IF NOT EXISTS knowledge_trust (
    note_id TEXT PRIMARY KEY,
    candidate_id TEXT,
    trust TEXT NOT NULL,
    reason TEXT NOT NULL,
    promoted_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- 자율 루프가 내린 결정 (승격 · 거부 · 사람 필요 · 신뢰 변경). append-only.
CREATE TABLE IF NOT EXISTS knowledge_autonomy_log (
    event_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    candidate_id TEXT,
    note_id TEXT,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""

CANDIDATE_STATUSES = frozenset({"CANDIDATE", "VALIDATED", "PROMOTED",
                                "REJECTED", "SUPERSEDED"})
CONFLICT_KINDS = frozenset({"WRITE_CONFLICT", "KNOWLEDGE_CONFLICT",
                            "EXTERNAL_EDIT_DETECTED", "DUPLICATE_PAGE"})

#: Harvest 한 건의 결말. `NO_REUSABLE_KNOWLEDGE` 는 **정상 통과**다 — 배울 것이
#: 없는 일에서 지식을 지어내지 않는다.
HARVEST_STATUSES = frozenset({
    "PENDING",                  # 착수했고 아직 끝나지 않았다 (lease 로 보호)
    "CANDIDATE_CREATED",        # 교훈 후보를 하나 이상 Gateway 에 냈다
    "NO_REUSABLE_KNOWLEDGE",    # 보았고 배울 것이 없었다
    "NEEDS_SEMANTIC_EXTRACTION",  # 신호는 강한데 명시된 교훈이 없다 (추출기 없음)
    "FAILED",                   # 오류. 다음 실행이 다시 시도한다
})

#: 자동 승격된 지식의 신뢰 단계. `contested` 는 working set 에서 빠진다.
TRUST_LEVELS = frozenset({"provisional", "established", "contested"})

#: 재사용 단계. 앞의 것이 뒤의 것을 함의하지 않는다.
REUSE_STAGES = frozenset({"RETRIEVED", "INCLUDED", "REFERENCED", "CONTRADICTED",
                          "APPLIED", "SUPPORTED_BY_OUTCOME",
                          "CONTRADICTED_BY_OUTCOME", "INCONCLUSIVE"})


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex}"


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"))


def loads(value: str | None, default: Any) -> Any:
    try:
        return json.loads(value) if value else default
    except (TypeError, ValueError):
        return default


class _Connection(sqlite3.Connection):
    """A Ledger-owned transaction context also releases its file handle."""
    def __exit__(self, *args):
        try:
            return super().__exit__(*args)
        finally:
            self.close()


class Ledger:
    """Knowledge 표 접근. 기존 상태 DB 파일을 공유한다."""

    def __init__(self, repository: Path | str, db_path: Path | str | None = None) -> None:
        self.root = Path(repository).resolve()
        self.path = (Path(db_path) if db_path
                     else self.root / "_workspace" / "harness.db")

    def connect(self, *, read_only: bool = False) -> sqlite3.Connection:
        conn = None
        try:
            if read_only:
                conn = sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro",
                                       uri=True, timeout=5, factory=_Connection)
                conn.row_factory = sqlite3.Row
                conn.execute("PRAGMA query_only=ON")
                return conn
            self.path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(self.path, timeout=30, factory=_Connection)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(SCHEMA)
            conn.commit()
            return conn
        except sqlite3.Error as exc:
            if conn is not None:conn.close()
            raise KnowledgeUnavailable(f"knowledge ledger 를 열 수 없다: {exc}") from exc
        except BaseException:
            if conn is not None:conn.close()
            raise

    # -------------------------------------------------------------- 조회

    def note(self, conn: sqlite3.Connection, note_id: str) -> sqlite3.Row | None:
        return conn.execute("SELECT * FROM knowledge_notes WHERE note_id=?",
                            (note_id,)).fetchone()

    def notes(self, conn: sqlite3.Connection, *, status: str | None = None,
              type: str | None = None) -> list[dict]:
        sql = "SELECT * FROM knowledge_notes"
        clauses, params = [], []
        if status:
            clauses.append("status=?")
            params.append(status)
        if type:
            clauses.append("type=?")
            params.append(type)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY type, note_id"
        return [dict(row) for row in conn.execute(sql, params)]

    def revisions(self, conn: sqlite3.Connection, note_id: str) -> list[dict]:
        return [dict(row) for row in conn.execute(
            "SELECT * FROM knowledge_revisions WHERE note_id=? AND operation NOT LIKE 'managed-%' ORDER BY version",
            (note_id,))]

    def candidates(self, conn: sqlite3.Connection, *, status: str | None = None,
                   note_id: str | None = None) -> list[dict]:
        sql = "SELECT * FROM knowledge_candidates"
        clauses, params = [], []
        if status:
            clauses.append("status=?")
            params.append(status)
        if note_id:
            clauses.append("note_id=?")
            params.append(note_id)
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY created_at, candidate_id"
        return [dict(row) for row in conn.execute(sql, params)]

    def conflicts(self, conn: sqlite3.Connection, *,
                  status: str = "OPEN") -> list[dict]:
        rows = conn.execute(
            "SELECT * FROM knowledge_conflicts WHERE status=? "
            "ORDER BY detected_at, conflict_id", (status,)).fetchall()
        out = []
        for row in rows:
            record = dict(row)
            record["detail"] = loads(record.pop("detail_json"), {})
            out.append(record)
        return out

    def links(self, conn: sqlite3.Connection, note_id: str) -> list[str]:
        return [row["target"] for row in conn.execute(
            "SELECT target FROM knowledge_links WHERE note_id=? ORDER BY target",
            (note_id,))]

    def backlinks(self, conn: sqlite3.Connection, note_id: str) -> list[str]:
        return [row["note_id"] for row in conn.execute(
            "SELECT note_id FROM knowledge_links WHERE target=? ORDER BY note_id",
            (note_id,))]

    def source(self, conn: sqlite3.Connection, content_hash: str) -> sqlite3.Row | None:
        return conn.execute(
            "SELECT * FROM knowledge_sources WHERE content_hash=? AND classification<>'customer-managed-raw'",
            (content_hash,)).fetchone()

    def sources(self, conn: sqlite3.Connection) -> list[dict]:
        return [dict(row) for row in conn.execute(
            "SELECT * FROM knowledge_sources WHERE classification<>'customer-managed-raw' ORDER BY ingested_at, source_id")]

    # -------------------------------------------------------------- 기록

    @staticmethod
    def record_conflict(conn: sqlite3.Connection, *, kind: str,
                        note_id: str | None, candidate_id: str | None,
                        detail: dict) -> str:
        if kind not in CONFLICT_KINDS:
            raise ValueError(f"알 수 없는 conflict kind: {kind}")
        existing = conn.execute(
            "SELECT conflict_id FROM knowledge_conflicts WHERE kind=? AND "
            "IFNULL(note_id,'')=? AND IFNULL(candidate_id,'')=? AND status='OPEN'",
            (kind, note_id or "", candidate_id or "")).fetchone()
        if existing:
            conn.execute("UPDATE knowledge_conflicts SET detail_json=? "
                         "WHERE conflict_id=?",
                         (dumps(detail), existing["conflict_id"]))
            return str(existing["conflict_id"])
        conflict_id = new_id("kc")
        conn.execute("INSERT INTO knowledge_conflicts VALUES(?,?,?,?,?,?,?,?,?)",
                     (conflict_id, kind, note_id, candidate_id, "OPEN",
                      dumps(detail), now(), None, None))
        return conflict_id

    @staticmethod
    def resolve_conflict(conn: sqlite3.Connection, conflict_id: str,
                         resolution: str) -> None:
        conn.execute("UPDATE knowledge_conflicts SET status='RESOLVED',"
                     "resolved_at=?,resolution=? WHERE conflict_id=?",
                     (now(), resolution, conflict_id))

    @staticmethod
    def resolve_conflicts_for(conn: sqlite3.Connection, note_id: str,
                              kinds: Iterable[str], resolution: str) -> None:
        for kind in kinds:
            conn.execute("UPDATE knowledge_conflicts SET status='RESOLVED',"
                         "resolved_at=?,resolution=? WHERE note_id=? AND kind=? "
                         "AND status='OPEN'", (now(), resolution, note_id, kind))

    @staticmethod
    def replace_links(conn: sqlite3.Connection, note_id: str,
                      targets: Iterable[str]) -> None:
        conn.execute("DELETE FROM knowledge_links WHERE note_id=?", (note_id,))
        for target in sorted(set(targets)):
            conn.execute("INSERT OR IGNORE INTO knowledge_links VALUES(?,?)",
                         (note_id, target))
