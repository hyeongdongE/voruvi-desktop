"""CRM 저장소 — SQLite 하나. 외부 의존성 없음.

## 왜 이력을 따로 두나

견적 금액과 상태는 **바뀐 사실 자체가 정보**다. 마지막 값만 남기면 "얼마에
합의했다가 얼마로 조정됐는지" 를 되짚을 수 없고, 1인 사업자가 가장 자주 겪는
분쟁이 그 자리에서 생긴다. 그래서 `quote_history` 와 `status_history` 를 두고
현재 값은 프로젝트 행에 캐시한다.

## 자료에는 주인이 있다

Project #3 부터 이 저장소는 여러 사용자가 쓰는 SaaS 다. `clients` 와
`projects` 는 `user_id` 를 들고 있고, 그 아래(`quote_history`,
`status_history`, `notes`)는 프로젝트를 거쳐 주인이 정해진다. 격리는 화면이
아니라 **질의 자체**에서 이뤄진다 - `crm.core` 의 모든 조회가 `user_id` 를
WHERE 절에 넣는다. 식별자를 직접 넣어도 남의 행은 애초에 결과에 들어오지 않는다.

## 왜 user_id 가 NOT NULL 이 아닌가

SQLite 는 기본값 없는 NOT NULL 열을 기존 표에 붙이지 못한다. Project #2 로
만들어진 `crm.db` 파일에는 주인 없는 행이 이미 들어 있고, 그것들에 붙일
그럴듯한 기본 주인도 없다. 새 파일과 기존 파일의 스키마가 갈리는 쪽보다
**열은 nullable 로 두고 "주인 없는 행은 아무에게도 보이지 않는다" 를 접근
계층에서 강제하는** 쪽을 골랐다. 잘못돼도 남에게 보이는 방향이 아니라 아무도
못 보는 방향으로 틀린다. 넘겨받을 방법은 `adopt_orphans` 하나뿐이다.

## 날짜는 문자열로 둔다

`YYYY-MM-DD` ISO 문자열이다. SQLite 에 날짜 타입이 없고, 이 제품이 다루는 것은
'납기일' 뿐이라 시각·시간대가 필요 없다. 필요해지면 그때 올린다.

## 시계가 둘이다 — 섞어 빼면 하루가 틀어진다

`today()` 는 **로컬** 달력이고 `utc_today()`/`now()` 는 **UTC** 달력이다.
둘은 이름이 비슷하지만 쓰는 자리가 다르고, 같은 뺄셈 안에서 만나면 안 된다.

- **납기(`overdue`/`due_soon`/`dashboard`)는 `today()`** — 납기는 사업자가 사는
  곳의 달력으로 판단한다. "오늘까지" 는 그 사람의 오늘이지 UTC 의 오늘이 아니다.
- **가입 경과 기간(`auth.days_since_signup`)은 `utc_today()`** — 시작점인
  `users.created_at` 이 `now()`, 즉 UTC 로 저장돼 있다. 뺄셈의 두 끝은 같은
  시계여야 한다.

섞으면 이렇게 틀어진다: UTC+9 에서 로컬 00:00~09:00 에 가입하면 UTC 날짜는
아직 어제라서 가입 당일이 1 로 나오고, UTC 오프셋이 음수인 곳에서는 로컬
날짜가 UTC 날짜보다 앞서 "가입 전 기간" 으로 거절된다.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timezone
from pathlib import Path

from .errors import CrmError

DB_NAME = "crm.db"

TABLES = """
-- 계정. created_at 은 가입 시각이고 '가입 이후 경과 기간' 의 기준이다.
-- 비밀번호는 원문이 아니라 pbkdf2 다이제스트만 남는다. salt 와 반복 횟수를
-- 함께 저장하는 것은 나중에 반복 횟수를 올려도 옛 계정이 그대로 로그인되게
-- 하기 위해서다 (검증은 그 행에 적힌 값으로 한다).
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    email         TEXT NOT NULL UNIQUE,
    algorithm     TEXT NOT NULL,
    iterations    INTEGER NOT NULL,
    salt          TEXT NOT NULL,     -- hex
    password_hash TEXT NOT NULL,     -- hex, pbkdf2 다이제스트
    created_at    TEXT NOT NULL      -- 가입 시각 (UTC ISO)
);

-- 로그인 상태. 토큰 원문이 아니라 sha256 다이제스트를 키로 둔다. DB 파일이
-- 새어도 그것만으로는 남의 세션을 흉내 낼 수 없다. 로그아웃은 행 삭제다.
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS clients (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER REFERENCES users(id),   -- 주인. NULL 은 아무도 못 본다
    name       TEXT NOT NULL,
    contact    TEXT NOT NULL,
    memo       TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER REFERENCES users(id),   -- 고객의 주인과 같아야 한다
    client_id  INTEGER NOT NULL REFERENCES clients(id),
    title      TEXT NOT NULL,
    status     TEXT NOT NULL,
    quote      INTEGER,              -- 현재 견적 금액 (원 단위 정수)
    due_date   TEXT,                 -- YYYY-MM-DD
    created_at TEXT NOT NULL
);

-- 견적은 바뀐 값이 전부 남는다. 마지막 값만으로는 되짚을 수 없다.
CREATE TABLE IF NOT EXISTS quote_history (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    amount     INTEGER NOT NULL,
    note       TEXT,
    created_at TEXT NOT NULL
);

-- 상태도 마찬가지다. 언제 어디서 어디로 갔는지가 남는다.
CREATE TABLE IF NOT EXISTS status_history (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id  INTEGER NOT NULL REFERENCES projects(id),
    from_status TEXT,
    to_status   TEXT NOT NULL,
    created_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS notes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL REFERENCES projects(id),
    body       TEXT NOT NULL,
    created_at TEXT NOT NULL
);

"""

#: 색인은 표와 나눠 둔다. 옛 파일에는 `user_id` 가 아직 없어서, 열을 붙이기
#: 전에 색인을 만들려 들면 "no such column" 으로 죽는다. 순서는
#: 표 -> `migrate` -> 색인 이다.
INDEXES = """
CREATE INDEX IF NOT EXISTS idx_clients_user ON clients(user_id);
CREATE INDEX IF NOT EXISTS idx_projects_user ON projects(user_id);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_projects_client ON projects(client_id);
CREATE INDEX IF NOT EXISTS idx_notes_project ON notes(project_id);
CREATE INDEX IF NOT EXISTS idx_quote_project ON quote_history(project_id);
CREATE INDEX IF NOT EXISTS idx_status_project ON status_history(project_id);
"""

#: 전체 스키마 한 덩어리. 새 파일에는 이대로 써도 되지만, 여는 경로는
#: `_prepare` 를 지나므로 순서가 지켜진다.
SCHEMA = TABLES + INDEXES


def db_path(root: Path | str | None = None) -> Path:
    return (Path(root) if root else Path.cwd()) / DB_NAME


#: 소유권 때문에 나중에 붙은 열. (표, 열, 선언) — `migrate` 가 이것만 본다.
OWNERSHIP_COLUMNS = (
    ("clients", "user_id", "INTEGER REFERENCES users(id)"),
    ("projects", "user_id", "INTEGER REFERENCES users(id)"),
)


def migrate(conn: sqlite3.Connection) -> list[str]:
    """Project #2 때 만들어진 파일을 열어도 죽지 않게 한다.

    `CREATE TABLE IF NOT EXISTS` 는 이미 있는 표를 손대지 않는다. 그래서 옛
    파일의 `clients`/`projects` 에는 `user_id` 가 없고, 그대로 두면 조회가
    OperationalError 로 터진다. 없는 열만 골라 붙인다.

    옛 행의 `user_id` 는 NULL 로 남는다. **주인이 NULL 인 행은 어느 사용자의
    조회에도 걸리지 않는다** — 남의 것으로 보이느니 아무에게도 안 보이는 편이
    안전하다. 원래 쓰던 사람이 가입한 뒤 `adopt_orphans` 로 넘겨받는다.

    바꾼 것을 `"표.열"` 목록으로 돌려준다. 바꿀 것이 없으면 빈 목록이다.
    """
    changed: list[str] = []
    for table, column, decl in OWNERSHIP_COLUMNS:
        existing = {row["name"] for row in
                    conn.execute(f"PRAGMA table_info({table})")}
        if not existing or column in existing:
            continue
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
        changed.append(f"{table}.{column}")
    if changed:
        conn.commit()
    return changed


def adopt_orphans(conn: sqlite3.Connection, user_id: int) -> int:
    """주인 없는 옛 행(`user_id IS NULL`)을 한 사용자에게 넘긴다.

    Project #2 를 혼자 쓰던 사람이 가입했을 때의 유일한 통로다. 이미 주인이
    있는 행은 건드리지 않는다 — 남의 자료를 가져오는 문으로 쓰일 수 없다.
    넘겨받은 행 수를 돌려준다.
    """
    owner = conn.execute(
        "SELECT id FROM users WHERE id = ?", (user_id,)).fetchone()
    if owner is None:
        raise CrmError(
            f"사용자 {user_id} 이 없다. 주인 없는 자료는 가입한 계정에만 "
            f"넘길 수 있다")
    moved = 0
    for table in ("clients", "projects"):
        cur = conn.execute(
            f"UPDATE {table} SET user_id = ? WHERE user_id IS NULL",
            (user_id,))
        moved += cur.rowcount
    conn.commit()
    return moved


def _prepare(conn: sqlite3.Connection) -> sqlite3.Connection:
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(TABLES)
    migrate(conn)
    conn.executescript(INDEXES)
    conn.commit()
    return conn


def connect(root: Path | str | None = None) -> sqlite3.Connection:
    """저장소를 열고 없으면 만든다. 행은 이름으로 읽는다."""
    target = db_path(root)
    target.parent.mkdir(parents=True, exist_ok=True)
    return _prepare(sqlite3.connect(target))


def memory() -> sqlite3.Connection:
    """테스트용 메모리 저장소. 스키마는 파일과 같은 것을 쓴다."""
    return _prepare(sqlite3.connect(":memory:"))


def today() -> str:
    """**로컬** 달력의 오늘. 납기 판단의 기준이다.

    납기는 사업자가 사는 곳의 달력으로 센다. 저장된 시각과 빼는 용도로는 쓰지
    마라 — 그쪽은 UTC 로 저장돼 있어서 `utc_today()` 가 짝이다.
    """
    return date.today().isoformat()


def utc_today() -> str:
    """**UTC** 달력의 오늘. `now()` 로 저장된 시각과 짝이 맞는 유일한 오늘이다.

    `created_at` 은 전부 `now()`(UTC) 로 남는다. 거기서 경과 기간을 세려면
    기준일도 UTC 여야 한다. 로컬 오늘(`today()`)로 빼면 시간대에 따라 하루가
    더해지거나 기준일이 시작일보다 앞서 버린다.
    """
    return datetime.now(timezone.utc).date().isoformat()


def now() -> str:
    """지금 시각 (UTC ISO, 초 단위). 저장되는 모든 `created_at` 의 출처다."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()
