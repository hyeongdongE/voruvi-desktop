"""Company 상태 저장소 — Engineering 과 **다른 파일**을 쓴다.

    _workspace/company.db      회사 진행 상태 (이 파일)
    _workspace/harness.db      개발 루프 상태 (harness/db.py)

같은 SQLite 파일을 나눠 쓰면 한쪽 스키마 변경이 다른 쪽을 깨뜨리고, 결국
두 subsystem 이 하나가 된다. 분리는 편의가 아니라 경계다.

`harness` 를 import 하지 않는다. 프로젝트 루트를 찾는 방식과 시각 형식은
같은 규약을 따르되 코드는 공유하지 않는다 — 둘을 잇는 이음매는
`company/adapters/engineering.py` 하나뿐이다.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 7

DB_NAME = "company.db"

SCHEMA = """
-- 회사가 진행 중인 제품 하나.
CREATE TABLE IF NOT EXISTS projects (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT NOT NULL,
    state      TEXT NOT NULL,
    state_version INTEGER NOT NULL DEFAULT 0,
    si_delivery INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- SI delivery metadata. Project identity and request live in Company;
-- executable Goal/Task rows remain owned by Harness. The IDs below are
-- explicit cross-store references, never inferred from display names.
CREATE TABLE IF NOT EXISTS project_requests (
    project_id INTEGER PRIMARY KEY REFERENCES projects(id),
    request_id TEXT NOT NULL UNIQUE,
    planning_contract_version INTEGER NOT NULL DEFAULT 1,
    original_request TEXT NOT NULL,
    request_sha256 TEXT NOT NULL,
    contract_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

-- Exact customer source root. Company owns the binding; customer files stay
-- outside the control-plane repository. A Project may bind only once.
CREATE TABLE IF NOT EXISTS project_source_bindings (
    project_id INTEGER PRIMARY KEY REFERENCES projects(id),
    source_root TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);

-- Authenticated Web clarification answers. The question remains in the
-- versioned ProductSpec; this table records only exact human answers.
CREATE TABLE IF NOT EXISTS project_clarification_answers (
    answer_id TEXT PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    clarification_id TEXT NOT NULL,
    question_version INTEGER NOT NULL,
    question_sha256 TEXT NOT NULL,
    source_plan_artifact_id TEXT NOT NULL REFERENCES artifacts(artifact_id),
    answer TEXT NOT NULL,
    principal_id TEXT NOT NULL,
    web_receipt_id TEXT NOT NULL UNIQUE,
    answered_at TEXT NOT NULL,
    UNIQUE(project_id, clarification_id, question_version, question_sha256)
);

CREATE TABLE IF NOT EXISTS project_goals (
    goal_id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS project_work_requests (
    request_id TEXT PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    goal_id INTEGER NOT NULL,
    task_id INTEGER NOT NULL UNIQUE,
    parent_task_id INTEGER,
    requester_assignment_id TEXT,
    required_capability TEXT NOT NULL,
    expected_artifact_kind TEXT NOT NULL,
    artifact_refs_json TEXT NOT NULL,
    covers_json TEXT NOT NULL DEFAULT '[]',
    required_for_delivery INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    FOREIGN KEY(goal_id) REFERENCES project_goals(goal_id)
);
CREATE INDEX IF NOT EXISTS idx_project_work_requests_project
    ON project_work_requests(project_id, goal_id, task_id);

-- References to existing Company Artifacts or Supervisor Handoff Artifacts.
-- This table carries project/version ownership, not a third artifact body.
CREATE TABLE IF NOT EXISTS project_artifact_links (
    link_id TEXT PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    logical_kind TEXT NOT NULL,
    version INTEGER NOT NULL,
    origin TEXT NOT NULL CHECK(origin IN ('COMPANY', 'SUPERVISOR_HANDOFF')),
    artifact_id TEXT NOT NULL,
    artifact_sha256 TEXT NOT NULL,
    project_source_fingerprint TEXT,
    handoff_path TEXT,
    producer_task_id INTEGER NOT NULL,
    producer_assignment_id TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(project_id, logical_kind, version),
    UNIQUE(project_id, artifact_id)
);

CREATE TABLE IF NOT EXISTS project_artifact_consumptions (
    project_id INTEGER NOT NULL REFERENCES projects(id),
    task_id INTEGER NOT NULL,
    link_id TEXT NOT NULL REFERENCES project_artifact_links(link_id),
    created_at TEXT NOT NULL,
    PRIMARY KEY(task_id, link_id)
);

CREATE TABLE IF NOT EXISTS project_rework (
    finding_id INTEGER PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    original_task_id INTEGER NOT NULL,
    affected_link_id TEXT NOT NULL REFERENCES project_artifact_links(link_id),
    rework_task_id INTEGER NOT NULL,
    revised_link_id TEXT REFERENCES project_artifact_links(link_id),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS project_artifact_reviews (
    link_id TEXT NOT NULL REFERENCES project_artifact_links(link_id),
    review_task_id INTEGER NOT NULL,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    created_at TEXT NOT NULL,
    PRIMARY KEY(link_id, review_task_id)
);

-- 상태 전이 감사 로그. 어떤 경로로 여기까지 왔는지 되짚기 위한 것.
CREATE TABLE IF NOT EXISTS project_transitions (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    from_state TEXT,
    to_state   TEXT NOT NULL,
    actor      TEXT NOT NULL,   -- orchestrator | human | <department>
    note       TEXT,
    from_version INTEGER,
    to_version INTEGER,
    gate_result_id INTEGER REFERENCES gate_results(id),
    authority_receipt_id INTEGER REFERENCES authority_receipts(id),
    request_id TEXT,
    created_at TEXT NOT NULL
);

-- 부서 산출물. payload 는 계약을 통과한 JSON 이다.
CREATE TABLE IF NOT EXISTS artifacts (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id     INTEGER NOT NULL REFERENCES projects(id),
    artifact_id    TEXT NOT NULL UNIQUE,
    artifact_type  TEXT NOT NULL,
    schema_version INTEGER NOT NULL,
    payload        TEXT NOT NULL,   -- JSON
    created_at     TEXT NOT NULL
);

-- 권한을 썼다는 영수증. 같은 권한으로 두 번 지나가지 못하게 하는 근거다.
CREATE TABLE IF NOT EXISTS authority_receipts (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    from_state TEXT NOT NULL,
    to_state   TEXT NOT NULL,
    authority  TEXT NOT NULL,   -- 쓰인 artifact id 들, JSON 배열
    created_at TEXT NOT NULL
);

-- 게이트 판정 기록. **실패도 남긴다** - 무엇이 막혔는지가 통과보다 중요하다.
CREATE TABLE IF NOT EXISTS gate_results (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    from_state TEXT NOT NULL,
    to_state   TEXT NOT NULL,
    ok         INTEGER NOT NULL,
    reasons    TEXT NOT NULL,   -- JSON 배열
    basis      TEXT,            -- exact Artifact ids used by the Gate
    project_version INTEGER,
    created_at TEXT NOT NULL
);

-- 부서 실행 기록.
--
-- `external_ref` 는 그 부서 바깥 시스템의 실행 식별자다 (Stage C2 의
-- Engineering Adapter 가 여기에 engineering_run_id 를 남긴다). Company 는
-- 바깥 시스템의 id 체계를 알 필요가 없고, 이 한 칸으로만 이어 둔다.
CREATE TABLE IF NOT EXISTS department_runs (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id   INTEGER NOT NULL REFERENCES projects(id),
    department   TEXT NOT NULL,   -- product | design | engineering | ...
    state        TEXT NOT NULL,   -- 어느 상태에서 돌았나
    status       TEXT NOT NULL,   -- submitted | ok | failed | skipped
    note         TEXT,
    external_ref TEXT,            -- 바깥 시스템의 실행 id
    created_at   TEXT NOT NULL
);

-- 사람 승인. 자동으로 채워지지 않는다 - 사람이 결정한 것만 들어온다.
CREATE TABLE IF NOT EXISTS approvals (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    subject    TEXT NOT NULL,   -- 무엇에 대한 승인인가
    decided_by TEXT NOT NULL,   -- 사람 식별자
    decision   TEXT NOT NULL,   -- approved | rejected
    note       TEXT,
    created_at TEXT NOT NULL
);

-- 결정 색인. 원본은 DecisionRecord artifact 이고 이 표는 조회용 파생물이다.
CREATE TABLE IF NOT EXISTS decisions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id  INTEGER NOT NULL REFERENCES projects(id),
    artifact_id TEXT NOT NULL REFERENCES artifacts(artifact_id),
    question    TEXT NOT NULL,
    decision    TEXT NOT NULL,
    created_at  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_artifacts_project
    ON artifacts(project_id, artifact_type);
CREATE INDEX IF NOT EXISTS idx_transitions_project
    ON project_transitions(project_id);
CREATE INDEX IF NOT EXISTS idx_gate_results_project
    ON gate_results(project_id);
CREATE INDEX IF NOT EXISTS idx_department_runs_project
    ON department_runs(project_id);
CREATE INDEX IF NOT EXISTS idx_approvals_project ON approvals(project_id);
CREATE INDEX IF NOT EXISTS idx_decisions_project ON decisions(project_id);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def project_root(start: Path | None = None) -> Path:
    """.claude 디렉터리를 기준으로 저장소 루트를 찾는다."""
    cur = (start or Path.cwd()).resolve()
    for candidate in (cur, *cur.parents):
        if (candidate / ".claude").is_dir():
            return candidate
    return cur


def db_path(root: Path | None = None) -> Path:
    """저장소 루트에서 **만들어 낸다.** 어디에도 저장하지 않는다.

    문자열로 받아도 받아 준다. 다른 PC 나 다른 프로세스에서 경로를 넘겨
    이어 붙이는 일이 흔한데, 거기서 타입 때문에 깨지면 이식성이 아니다.
    """
    return Path(root) / "_workspace" / DB_NAME if root else (
        project_root() / "_workspace" / DB_NAME)


class _Connection(sqlite3.Connection):
    """Close an owned context after SQLite commits or rolls its transaction back."""
    def __exit__(self, *args):
        try:
            return super().__exit__(*args)
        finally:
            self.close()


def connect(root: Path | None = None) -> sqlite3.Connection:
    path = db_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, factory=_Connection)
    try:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
        conn.executescript(SCHEMA)
        _add_missing_columns(conn)
        # Older Phase 1 databases recorded SI identity only in project_requests.
        # Preserve that identity on migration so a later missing request fails
        # closed at the delivery Gate instead of making the Project look legacy.
        conn.execute("UPDATE projects SET si_delivery=1 WHERE id IN "
                     "(SELECT project_id FROM project_requests)")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_project_transition_request "
                     "ON project_transitions(project_id, request_id)")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_authority_receipt_once "
                     "ON authority_receipts(project_id, from_state, to_state, authority)")
        conn.execute(
            "INSERT OR REPLACE INTO meta(key, value) VALUES ('schema_version', ?)",
            (str(SCHEMA_VERSION),),
        )
        conn.commit()
        return conn
    except BaseException:
        conn.close()
        raise


#: 나중에 추가된 열. `CREATE TABLE IF NOT EXISTS` 는 이미 있는 표에 열을
#: 더해 주지 않으므로, 예전 판으로 만들어진 파일은 이 목록으로 따라잡는다.
ADDED_COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("project_artifact_links", "project_source_fingerprint", "TEXT"),
    ("project_requests", "planning_contract_version", "INTEGER NOT NULL DEFAULT 1"),
    ("department_runs", "external_ref", "TEXT"),
    ("projects", "state_version", "INTEGER NOT NULL DEFAULT 0"),
    ("projects", "si_delivery", "INTEGER NOT NULL DEFAULT 0"),
    ("project_transitions", "from_version", "INTEGER"),
    ("project_transitions", "to_version", "INTEGER"),
    ("project_transitions", "gate_result_id", "INTEGER"),
    ("project_transitions", "authority_receipt_id", "INTEGER"),
    ("project_transitions", "request_id", "TEXT"),
    ("gate_results", "basis", "TEXT"),
    ("gate_results", "project_version", "INTEGER"),
)


def _add_missing_columns(conn: sqlite3.Connection) -> None:
    for table, column, decl in ADDED_COLUMNS:
        existing = {
            row["name"] for row in conn.execute(f"PRAGMA table_info({table})")
        }
        if column not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
    conn.commit()


# ------------------------------------------------------------------ 기록

def record_transition(
    conn: sqlite3.Connection,
    project_id: int,
    from_state: str | None,
    to_state: str,
    actor: str,
    note: str | None = None,
    *, from_version: int | None = None, to_version: int | None = None,
    gate_result_id: int | None = None,
    authority_receipt_id: int | None = None,
    request_id: str | None = None,
    commit: bool = True,
) -> int:
    cur = conn.execute(
        "INSERT INTO project_transitions"
        "(project_id, from_state, to_state, actor, note, from_version,"
        " to_version, gate_result_id, authority_receipt_id, request_id, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (project_id, from_state, to_state, actor, note, from_version,
         to_version, gate_result_id, authority_receipt_id, request_id, now()),
    )
    if commit:
        conn.commit()
    return int(cur.lastrowid)


def latest_artifact_id(conn, project_id: int, artifact_type: str):
    """이 종류의 **가장 최근** artifact id. 없으면 None."""
    row = conn.execute(
        "SELECT artifact_id FROM artifacts"
        " WHERE project_id = ? AND artifact_type = ?"
        " ORDER BY id DESC LIMIT 1",
        (project_id, artifact_type),
    ).fetchone()
    return row["artifact_id"] if row is not None else None


def authority_pair(conn, project_id: int, used_for):
    """이 간선의 권한을 이루는 id 들. 하나라도 없으면 None."""
    pair = [latest_artifact_id(conn, project_id, name) for name in used_for]
    return pair if all(pair) else None


def record_authority(conn, project_id: int, from_state: str, to_state: str,
                     authority, *, commit: bool = True) -> int:
    """이 권한을 이 간선에 **썼다**는 사실을 남긴다. 한 번만 쓰게 하는 근거다."""
    cur = conn.execute(
        "INSERT INTO authority_receipts"
        "(project_id, from_state, to_state, authority, created_at)"
        " VALUES (?, ?, ?, ?, ?)",
        (project_id, from_state, to_state,
         json.dumps(list(authority), ensure_ascii=False), now()),
    )
    if commit:
        conn.commit()
    return int(cur.lastrowid)


def authority_used(conn, project_id: int, from_state: str, to_state: str,
                   authority) -> bool:
    """이 권한이 이 간선에 이미 쓰였는가.

    **id 로만 판정한다** — 시각도, 순서도, 문장도 보지 않는다. 같은 id 쌍이
    영수증에 있으면 이미 쓴 것이다.
    """
    want = json.dumps(list(authority), ensure_ascii=False)
    row = conn.execute(
        "SELECT 1 FROM authority_receipts"
        " WHERE project_id = ? AND from_state = ? AND to_state = ?"
        " AND authority = ? LIMIT 1",
        (project_id, from_state, to_state, want),
    ).fetchone()
    return row is not None


def authority_component_used(conn, project_id: int, from_state: str,
                            to_state: str, artifact_id: str) -> bool:
    """이 artifact 가 **이미 이 간선을 한 번 열었는가.**

    쌍 전체가 같은지만 보면, 판정 한 장을 다시 찍는 것만으로 새 권한이
    된다 (실측: 재검증 없이 8/8 통과). 소진되는 쪽 artifact 를 단독으로도
    막아야 "다시 가려면 새로 검증하고 새로 판정해야 한다" 가 참이 된다.

    문자열 비교가 아니라 **JSON 배열의 원소**로 본다.
    """
    rows = conn.execute(
        "SELECT authority FROM authority_receipts"
        " WHERE project_id = ? AND from_state = ? AND to_state = ?",
        (project_id, from_state, to_state),
    ).fetchall()
    return any(artifact_id in json.loads(row["authority"]) for row in rows)


def record_gate_result(
    conn: sqlite3.Connection,
    project_id: int,
    from_state: str,
    to_state: str,
    ok: bool,
    reasons: list[str],
    *, basis: dict[str, str] | None = None,
    project_version: int | None = None,
    commit: bool = True,
) -> int:
    cur = conn.execute(
        "INSERT INTO gate_results"
        "(project_id, from_state, to_state, ok, reasons, basis,"
        " project_version, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (project_id, from_state, to_state, int(ok),
         json.dumps(reasons, ensure_ascii=True),
         json.dumps(basis, ensure_ascii=True, sort_keys=True)
         if basis is not None else None, project_version, now()),
    )
    if commit:
        conn.commit()
    return int(cur.lastrowid)


def record_department_run(
    conn: sqlite3.Connection,
    project_id: int,
    department: str,
    state: str,
    status: str,
    note: str | None = None,
    external_ref: str | None = None,
) -> int:
    cur = conn.execute(
        "INSERT INTO department_runs"
        "(project_id, department, state, status, note, external_ref, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (project_id, department, state, status, note, external_ref, now()),
    )
    conn.commit()
    return int(cur.lastrowid)


def record_approval(
    conn: sqlite3.Connection,
    project_id: int,
    subject: str,
    decided_by: str,
    decision: str,
    note: str | None = None,
) -> int:
    """사람이 내린 승인만 들어온다. 오케스트레이터는 스스로 승인하지 않는다."""
    cur = conn.execute(
        "INSERT INTO approvals"
        "(project_id, subject, decided_by, decision, note, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (project_id, subject, decided_by, decision, note, now()),
    )
    conn.commit()
    return int(cur.lastrowid)


def record_decision(
    conn: sqlite3.Connection,
    project_id: int,
    artifact_id: str,
    question: str,
    decision: str,
) -> int:
    cur = conn.execute(
        "INSERT INTO decisions"
        "(project_id, artifact_id, question, decision, created_at)"
        " VALUES (?, ?, ?, ?, ?)",
        (project_id, artifact_id, question, decision, now()),
    )
    conn.commit()
    return int(cur.lastrowid)


def entry_was_authorized(conn: sqlite3.Connection, project_id: int,
                         from_state: str, to_state: str) -> bool:
    """이 간선을 **게이트를 통과해서** 지난 적이 있는가.

    `gate_results` 는 통과도 실패도 남긴다. 통과한 줄이 하나도 없으면 그
    상태를 그 길로 정당하게 얻은 것이 아니다 — 기록이 없던 시절의 것이거나
    (legacy), 판정을 거치지 않고 얻은 것이다.
    """
    row = conn.execute(
        "SELECT 1 FROM gate_results"
        " WHERE project_id = ? AND from_state = ? AND to_state = ?"
        " AND ok = 1 LIMIT 1",
        (project_id, from_state, to_state),
    ).fetchone()
    return row is not None


# ------------------------------------------------------------------ 조회

def get_project(conn: sqlite3.Connection, project_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM projects WHERE id = ?", (project_id,)
    ).fetchone()


def rows(conn: sqlite3.Connection, table: str, project_id: int) -> list[sqlite3.Row]:
    """한 프로젝트의 기록을 시간순으로 읽는다.

    `table` 은 아래 허용 목록 안에서만 받는다. 문자열을 그대로 SQL 에 넣는
    자리이므로, 호출자가 무엇을 넘기든 상관없게 두면 그것이 주입 경로가 된다.
    """
    allowed = {
        "project_transitions", "artifacts", "gate_results",
        "authority_receipts",
        "department_runs", "approvals", "decisions",
    }
    if table not in allowed:
        raise ValueError(f"조회할 수 없는 표: {table}")
    return list(conn.execute(
        f"SELECT * FROM {table} WHERE project_id = ? ORDER BY id",  # noqa: S608
        (project_id,),
    ))
