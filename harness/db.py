"""SQLite 상태 저장소.

Claude Code 가 제공하지 않는 것 하나만 담당한다: 개발 루프의 영속 상태.
그 외(대화, 파일 편집, 에이전트 실행)는 전부 Claude Code 네이티브 기능에 맡긴다.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 10

SCHEMA = """
-- 사용자 Goal 하나가 여러 Task 로 분해된다.
CREATE TABLE IF NOT EXISTS goals (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    title      TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'active',   -- active | complete | abandoned
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    goal_id                 INTEGER NOT NULL REFERENCES goals(id),
    objective               TEXT NOT NULL,
    priority                INTEGER NOT NULL DEFAULT 3,   -- 1 이 가장 높다
    status                  TEXT NOT NULL DEFAULT 'PLANNED',
    attempts                INTEGER NOT NULL DEFAULT 0,
    max_attempts            INTEGER NOT NULL DEFAULT 3,
    acceptance_criteria     TEXT NOT NULL,   -- JSON 배열
    validation_requirements TEXT NOT NULL,   -- JSON 객체 {test_command, checks[]}
    blocked_reason          TEXT,
    created_at              TEXT NOT NULL,
    updated_at              TEXT NOT NULL
);

-- Immutable execution policy definitions and the version bound to each Task.
-- The binding is deliberately separate from the Task lifecycle: policy says
-- whether an execution may be claimed, never what state the Task is in.
CREATE TABLE IF NOT EXISTS execution_policies (
    policy_ref          TEXT NOT NULL,
    policy_version      INTEGER NOT NULL,
    project_id          INTEGER,
    automated_allowed   INTEGER NOT NULL CHECK (automated_allowed IN (0, 1)),
    approval_subject    TEXT,
    source              TEXT NOT NULL,
    created_at          TEXT NOT NULL,
    PRIMARY KEY (policy_ref, policy_version)
);

CREATE TABLE IF NOT EXISTS task_execution_policies (
    task_id             INTEGER PRIMARY KEY REFERENCES tasks(id),
    policy_ref          TEXT NOT NULL,
    policy_version      INTEGER NOT NULL,
    bound_at            TEXT NOT NULL,
    bound_by            TEXT NOT NULL,
    provenance          TEXT NOT NULL,
    FOREIGN KEY (policy_ref, policy_version)
        REFERENCES execution_policies(policy_ref, policy_version)
);

-- A Company Human Authority approval is imported by exact immutable row id.
-- This is evidence for policy evaluation, not a second approval mechanism.
CREATE TABLE IF NOT EXISTS execution_policy_approvals (
    task_id             INTEGER NOT NULL REFERENCES tasks(id),
    policy_ref          TEXT NOT NULL,
    policy_version      INTEGER NOT NULL,
    approval_ref        TEXT NOT NULL,
    approved_at         TEXT NOT NULL,
    imported_at         TEXT NOT NULL,
    PRIMARY KEY (task_id, policy_ref, policy_version),
    UNIQUE (approval_ref),
    FOREIGN KEY (policy_ref, policy_version)
        REFERENCES execution_policies(policy_ref, policy_version)
);

-- Short-lived reservation between READY and the existing ExecutionUnit.
-- released_at is the lifecycle marker; Task state and retry semantics remain
-- in their existing tables.  A partial unique index is the single-writer law.
CREATE TABLE IF NOT EXISTS execution_claims (
    claim_id             TEXT PRIMARY KEY,
    task_id              INTEGER NOT NULL REFERENCES tasks(id),
    attempt_number       INTEGER NOT NULL,
    claimed_at           TEXT NOT NULL,
    expires_at           TEXT NOT NULL,
    claim_owner_id       TEXT NOT NULL,
    owner_pid            INTEGER NOT NULL,
    owner_pid_key        TEXT NOT NULL,
    materialization_nonce TEXT,
    execution_unit_id    TEXT,
    released_at          TEXT,
    release_reason       TEXT,
    last_recovery_reason TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_execution_claims_one_active_task
    ON execution_claims(task_id) WHERE released_at IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS idx_execution_claims_execution_unit
    ON execution_claims(execution_unit_id) WHERE execution_unit_id IS NOT NULL;

-- Idempotency/provenance for Supervisor evidence promotion.  It does not own
-- completion; promoted Harness run ids are still evaluated by the old Gate.
CREATE TABLE IF NOT EXISTS supervisor_outcome_promotions (
    promotion_id        TEXT PRIMARY KEY,
    task_id             INTEGER NOT NULL REFERENCES tasks(id),
    claim_id            TEXT NOT NULL REFERENCES execution_claims(claim_id),
    execution_unit_id   TEXT NOT NULL,
    supervisor_run_id   TEXT NOT NULL,
    fingerprint         TEXT NOT NULL,
    test_run_id         INTEGER REFERENCES runs(id),
    review_run_id       INTEGER REFERENCES runs(id),
    promoted_at         TEXT NOT NULL,
    UNIQUE(task_id, claim_id, execution_unit_id, supervisor_run_id)
);

-- Immutable, evidence-checked user-facing result for a read-only Task.  It is
-- an outcome artifact/provenance record only; Task status remains in tasks.
CREATE TABLE IF NOT EXISTS task_results (
    result_id            TEXT PRIMARY KEY,
    task_id              INTEGER NOT NULL UNIQUE REFERENCES tasks(id),
    claim_id             TEXT NOT NULL REFERENCES execution_claims(claim_id),
    execution_unit_id    TEXT NOT NULL,
    supervisor_run_id    TEXT NOT NULL,
    result_kind          TEXT NOT NULL,
    fact_package_json    TEXT NOT NULL,
    result_payload_json  TEXT NOT NULL,
    review_payload_json  TEXT NOT NULL,
    fingerprint          TEXT NOT NULL,
    artifact_hash        TEXT NOT NULL,
    created_at           TEXT NOT NULL,
    UNIQUE(task_id, claim_id, execution_unit_id, supervisor_run_id)
);

-- Dependencies. task_id 는 depends_on 이 COMPLETED 되어야 READY 가 된다.
CREATE TABLE IF NOT EXISTS task_deps (
    task_id    INTEGER NOT NULL REFERENCES tasks(id),
    depends_on INTEGER NOT NULL REFERENCES tasks(id),
    PRIMARY KEY (task_id, depends_on)
);

-- 테스트 실행과 리뷰 판정. 둘 다 '어떤 코드 상태에서 나온 판정인가'가
-- 본질이므로 fingerprint 를 함께 저장한다.
CREATE TABLE IF NOT EXISTS runs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id     INTEGER NOT NULL REFERENCES tasks(id),
    attempt     INTEGER NOT NULL DEFAULT 0,
    kind        TEXT NOT NULL,            -- 'test' | 'review'
    result      TEXT NOT NULL,            -- 'pass' | 'fail'
    command     TEXT,
    summary     TEXT,
    fingerprint TEXT NOT NULL,
    head_ref    TEXT,
    created_at  TEXT NOT NULL
);

-- Additive provenance for completion-eligible governed reviews.  Historical
-- runs remain untouched; a review run without this row is audit-only.
CREATE TABLE IF NOT EXISTS review_provenance (
    review_run_id          INTEGER PRIMARY KEY REFERENCES runs(id),
    task_id                INTEGER NOT NULL REFERENCES tasks(id),
    attempt_number         INTEGER NOT NULL,
    review_type            TEXT NOT NULL,
    execution_unit_id      TEXT NOT NULL,
    supervisor_run_id      TEXT NOT NULL,
    producer_assignment_id TEXT NOT NULL,
    reviewer_assignment_id TEXT NOT NULL,
    producer_agent_id      TEXT NOT NULL,
    reviewer_agent_id      TEXT NOT NULL,
    producer_provider      TEXT NOT NULL,
    reviewer_provider      TEXT NOT NULL,
    producer_session_ref   TEXT NOT NULL,
    reviewer_session_ref   TEXT NOT NULL,
    target_fingerprint     TEXT NOT NULL,
    before_fingerprint     TEXT NOT NULL,
    after_fingerprint      TEXT NOT NULL,
    review_policy          TEXT NOT NULL,
    created_at             TEXT NOT NULL
);

-- Reviewer 가 FAIL 을 낼 때 남기는 근거. Implementer 가 이것을 보고 고친다.
CREATE TABLE IF NOT EXISTS findings (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id     INTEGER REFERENCES runs(id),
    task_id    INTEGER NOT NULL REFERENCES tasks(id),
    attempt    INTEGER NOT NULL DEFAULT 0,
    category   TEXT NOT NULL,   -- acceptance|correctness|regression|architecture|
                                -- security|error_handling|test_quality
    severity   TEXT NOT NULL,   -- blocker | major | minor
    detail     TEXT NOT NULL,   -- 무엇이 왜 문제인가
    evidence   TEXT,            -- 파일:줄, 명령 출력 등 확인 가능한 근거
    resolved   INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

-- 지적사항 해소의 근거. **해소는 사건이므로 기록이 남는다.**
--
-- 앞서는 `review pass` 가 그 task 의 미해결 지적을 통째로 resolved=1 로
-- 바꿨다. 그러면 "고쳤다" 와 "리뷰어가 막지 않기로 했다" 가 같은 값이 되고,
-- 어느 쪽인지 되짚을 방법이 없다. 해소마다 **무엇을 근거로** 닫았는지 적는다.
CREATE TABLE IF NOT EXISTS finding_resolutions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    finding_id   INTEGER NOT NULL REFERENCES findings(id),
    task_id      INTEGER NOT NULL REFERENCES tasks(id),
    fingerprint  TEXT NOT NULL,   -- 닫을 때의 코드 지문
    reason       TEXT NOT NULL,   -- 왜 닫는가
    evidence_run INTEGER NOT NULL REFERENCES runs(id),  -- 그 판단을 받치는 실행
    resolved_at  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_resolutions_finding
    ON finding_resolutions(finding_id);

-- 상태 전이 감사 로그. 루프가 실제로 어떤 경로를 밟았는지 되짚기 위한 것.
CREATE TABLE IF NOT EXISTS transitions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id     INTEGER NOT NULL REFERENCES tasks(id),
    from_status TEXT,
    to_status   TEXT NOT NULL,
    actor       TEXT NOT NULL,   -- planner | implementer | reviewer | orchestrator | human
    note        TEXT,
    created_at  TEXT NOT NULL
);

-- 도구 실행 감사 로그 (PostToolUse / PostToolUseFailure hook 이 채운다).
-- 값은 전부 redact 를 거쳐 들어온다.
CREATE TABLE IF NOT EXISTS tool_trace (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    ts              TEXT NOT NULL,
    event           TEXT NOT NULL,   -- PostToolUse | PostToolUseFailure
    success         INTEGER NOT NULL,
    session_id      TEXT,
    agent           TEXT,            -- main | planner | implementer | reviewer | ...
    agent_id        TEXT,
    tool            TEXT NOT NULL,
    tool_use_id     TEXT,
    permission_mode TEXT,
    cwd             TEXT,
    goal_id         INTEGER,
    task_id         INTEGER,
    task_status     TEXT,
    attempt         INTEGER,
    params          TEXT,            -- JSON
    error           TEXT
);

-- Hook 이 남기는 도구 사용 로그.
CREATE TABLE IF NOT EXISTS events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id    INTEGER,
    source     TEXT NOT NULL,
    tool       TEXT,
    detail     TEXT,
    created_at TEXT NOT NULL
);

-- Long-Term Memory 색인. 원본은 memory/<kind>/<slug>.md 이고 이 표는
-- `harness memory reindex` 로 언제든 다시 만들 수 있는 파생물이다.
CREATE TABLE IF NOT EXISTS memories (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    kind          TEXT NOT NULL,   -- episodic | semantic | procedural
    slug          TEXT NOT NULL UNIQUE,
    claim         TEXT NOT NULL,
    evidence_type TEXT NOT NULL,
    evidence_ref  TEXT NOT NULL,
    evidence      TEXT,
    scope         TEXT NOT NULL DEFAULT 'repo',
    confidence    REAL NOT NULL DEFAULT 0,
    source_task   INTEGER,
    source_goal   INTEGER,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'active',
    superseded_by TEXT
);

-- Evolution 산출물 색인. 원본은 evolution/**/*.json (machine-readable, git 추적).
CREATE TABLE IF NOT EXISTS evolution (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    ref        TEXT NOT NULL,     -- 제안 id (p-0001)
    stage      TEXT NOT NULL,     -- proposal | candidate | experiment | promoted | rejected
    category   TEXT NOT NULL,     -- MEMORY|SKILL|TOOL|PROMPT|WORKFLOW|HARNESS
    target     TEXT,              -- 대상 산출물 (예: .claude/skills/harness-loop)
    verdict    TEXT,              -- promote | reject | (없음)
    reason     TEXT,
    path       TEXT NOT NULL,     -- 원본 JSON 경로
    created_at TEXT NOT NULL,
    UNIQUE(ref, stage)
);

CREATE INDEX IF NOT EXISTS idx_evolution_ref ON evolution(ref, stage);
CREATE INDEX IF NOT EXISTS idx_memories_kind ON memories(kind, status);
CREATE INDEX IF NOT EXISTS idx_tasks_goal ON tasks(goal_id, status);
CREATE INDEX IF NOT EXISTS idx_runs_task ON runs(task_id, kind, result);
CREATE INDEX IF NOT EXISTS idx_findings_task ON findings(task_id, resolved);
CREATE INDEX IF NOT EXISTS idx_transitions_task ON transitions(task_id);
CREATE INDEX IF NOT EXISTS idx_events_task ON events(task_id);
CREATE INDEX IF NOT EXISTS idx_trace_task ON tool_trace(task_id, ts);
CREATE INDEX IF NOT EXISTS idx_trace_agent ON tool_trace(agent, ts);
CREATE INDEX IF NOT EXISTS idx_execution_claims_task
    ON execution_claims(task_id, claimed_at);
"""

from .verification_contract import SCHEMA as VERIFICATION_SCHEMA
SCHEMA += VERIFICATION_SCHEMA

DEFAULT_TEST_COMMAND = "python -m unittest discover -s tests -q"
#: 완료 검증의 build 단계. 문법/임포트가 깨진 채 완료되는 것을 막는다.
DEFAULT_BUILD_COMMAND = "python -m compileall -q harness commitmsg tests"
#: 완료 검증의 regression 단계. task 별 테스트 명령과 별개로 전체를 돌린다.
DEFAULT_REGRESSION_COMMAND = "python -m unittest discover -s tests -q"
DEFAULT_MAX_ATTEMPTS = 3
LEGACY_POLICY_REF = "legacy-manual-v1"
LEGACY_POLICY_VERSION = 1


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def project_root(start: Path | None = None) -> Path:
    """.claude 디렉터리를 기준으로 프로젝트 루트를 찾는다."""
    cur = (start or Path.cwd()).resolve()
    for candidate in (cur, *cur.parents):
        if (candidate / ".claude").is_dir():
            return candidate
    return cur


def db_path(root: Path | None = None) -> Path:
    root = root or project_root()
    return root / "_workspace" / "harness.db"


def connect_readonly(root: Path | None = None) -> sqlite3.Connection:
    """Open existing canonical state for inspection without schema writes.

    Governed read-only Reviewers must be able to inspect status even when
    their filesystem sandbox denies all writes.  This does not bootstrap or
    migrate a missing store; callers handle that case explicitly.
    """
    path = db_path(root)
    conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    return conn


def _archive_v1(conn: sqlite3.Connection) -> None:
    """v1 스키마(goal/phase 기반)를 지우지 않고 legacy_ 접두사로 보존한다."""
    for index in ("idx_runs_task", "idx_events_task"):
        conn.execute(f"DROP INDEX IF EXISTS {index}")
    for table in ("tasks", "runs"):
        exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
        if exists:
            conn.execute(f"ALTER TABLE {table} RENAME TO legacy_v1_{table}")
    conn.commit()


def connect(root: Path | None = None) -> sqlite3.Connection:
    path = db_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute(
        "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
    )
    row = conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
    version = int(row["value"]) if row else 0
    if version == 1:
        _archive_v1(conn)
    conn.executescript(SCHEMA)
    # A development build of schema v7 briefly called this reservation a
    # "token".  It is a random local CAS nonce, not a usage/cost meter.  Rename
    # deterministically so existing v7 databases converge without data loss.
    claim_columns = {row[1] for row in
                     conn.execute("PRAGMA table_info(execution_claims)")}
    if "materialization_token" in claim_columns and \
            "materialization_nonce" not in claim_columns:
        conn.execute(
            "ALTER TABLE execution_claims RENAME COLUMN materialization_token"
            " TO materialization_nonce")
    # RuntimeAssignment is the sole provider-invocation truth. Two transient
    # development columns briefly duplicated that fact; remove them before v7
    # is considered converged. They were never authoritative or populated.
    claim_columns = {row[1] for row in
                     conn.execute("PRAGMA table_info(execution_claims)")}
    for duplicate in ("provider_started_at", "provider_completed_at"):
        if duplicate in claim_columns:
            conn.execute(f"ALTER TABLE execution_claims DROP COLUMN {duplicate}")
    # Existing Tasks predate automated dispatch.  They receive an explicit,
    # immutable compatibility policy that permits manual execution only.
    conn.execute(
        "INSERT OR IGNORE INTO execution_policies"
        "(policy_ref,policy_version,project_id,automated_allowed,"
        " approval_subject,source,created_at) VALUES (?,?,?,?,?,?,?)",
        (LEGACY_POLICY_REF, LEGACY_POLICY_VERSION, None, 0, None,
         "schema-v7 legacy compatibility: automated dispatch fail-closed", now()),
    )
    conn.execute(
        "INSERT OR IGNORE INTO task_execution_policies"
        "(task_id,policy_ref,policy_version,bound_at,bound_by,provenance)"
        " SELECT id,?,?,?,?,'schema-v7 deterministic legacy migration' FROM tasks",
        (LEGACY_POLICY_REF, LEGACY_POLICY_VERSION, now(), "migration"),
    )
    conn.execute(
        "INSERT OR REPLACE INTO meta(key, value) VALUES ('schema_version', ?)",
        (str(SCHEMA_VERSION),),
    )
    conn.commit()
    return conn


def active_goal(conn: sqlite3.Connection) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM goals WHERE status = 'active' ORDER BY id DESC LIMIT 1"
    ).fetchone()


def latest_goal(conn: sqlite3.Connection) -> sqlite3.Row | None:
    """상태와 무관하게 가장 최근 Goal. 완료된 Goal 도 조회는 되어야 한다."""
    return conn.execute("SELECT * FROM goals ORDER BY id DESC LIMIT 1").fetchone()


def get_goal(conn: sqlite3.Connection, goal_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM goals WHERE id = ?", (goal_id,)).fetchone()


def get_task(conn: sqlite3.Connection, task_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()


def log_event(
    conn: sqlite3.Connection,
    source: str,
    tool: str | None = None,
    detail: str | None = None,
    task_id: int | None = None,
) -> None:
    conn.execute(
        "INSERT INTO events(task_id, source, tool, detail, created_at)"
        " VALUES (?, ?, ?, ?, ?)",
        (task_id, source, tool, detail, now()),
    )
    conn.commit()
