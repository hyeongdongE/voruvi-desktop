"""CRM 핵심 동작 — 고객·프로젝트·견적·상태·납기·메모·대시보드.

## 무엇을 만들지 않았나

제안서·계약서·전자서명·청구서·결제는 없다 (`non_goals`). 이미 있는 올인원
도구가 그 무게 때문에 안 옮겨진다는 관측 위에서 정한 범위다.

## 왜 모든 동작이 토큰을 받나

Project #3 에서 이 제품은 SaaS 가 됐다. 한 저장소에 여러 사업자의 자료가
같이 들어 있으므로 **누가 부르는지 모르는 채로는 한 줄도 읽을 수 없다.**
그래서 모든 함수의 두 번째 인자가 세션 토큰이고, 첫 줄에서
`auth.require_user_id` 를 부른다. 토큰이 없거나 만료됐으면 거기서 끝난다
(task #30 의 도메인 쪽 몫이다. 로그인 화면으로 보내는 것은 웹 계층이
이 `CrmError` 를 잡아서 한다).

## 남의 것은 '없는 것' 과 같은 말로 거절한다

소유권은 화면이 아니라 **질의**에서 강제한다. 조회는 전부
`WHERE ... AND user_id = ?` 이고, 수정도 같은 조건을 달고 나간다. 그래서 남의
`project_id` 를 직접 넣어도 애초에 행이 잡히지 않는다.

이때 메시지는 없는 식별자일 때와 **같다** — "남의 것이다" 라고 답하면 그
자리가 "그 번호가 존재하는가" 를 묻는 조회 도구가 된다. 자기 자료에 대해서는
같은 메시지가 그대로 맞는 말이라 잃는 것이 없다.

## 왜 예외 메시지가 긴가

1인 사업자가 혼자 쓰는 도구다. 무엇이 틀렸는지 말해 주지 않으면 물어볼 사람이
없다. 그래서 예외에는 **들어온 값과 기대한 형식**을 함께 담는다.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, timedelta

from . import auth, db
from .errors import CrmError

#: 프로젝트가 지나는 단계. 이 밖의 값은 상태가 아니다.
INQUIRY = "문의"
QUOTED = "견적"
IN_PROGRESS = "진행"
DELIVERED = "납품"
CLOSED = "종료"
CANCELLED = "취소"

STATUSES = (INQUIRY, QUOTED, IN_PROGRESS, DELIVERED, CLOSED, CANCELLED)

#: 어디서 어디로 갈 수 있는가. 아무 데로나 갈 수 있으면 단계가 아니다.
#: 취소는 끝나기 전 어디서든 가능하고, 종료·취소에서 나가는 길은 없다.
ALLOWED: dict[str, tuple[str, ...]] = {
    INQUIRY: (QUOTED, CANCELLED),
    QUOTED: (IN_PROGRESS, CANCELLED),
    IN_PROGRESS: (DELIVERED, CANCELLED),
    DELIVERED: (CLOSED,),
    CLOSED: (),
    CANCELLED: (),
}

#: 대시보드에서 '진행 중' 으로 세는 단계.
ACTIVE = (INQUIRY, QUOTED, IN_PROGRESS, DELIVERED)

#: 납기가 이 날짜 안에 들어오면 임박으로 본다.
SOON_DAYS = 7


@dataclass(frozen=True)
class Dashboard:
    """한 화면에서 보는 것. 숫자를 만들어 내지 않고 저장된 것만 센다."""

    active_projects: int
    quoted_total: int
    overdue: int
    due_soon: int

    def render(self) -> str:
        return (f"진행 중 {self.active_projects}건 | 견적 합계 "
                f"{self.quoted_total:,}원 | 납기 지남 {self.overdue}건 | "
                f"임박 {self.due_soon}건")


# --------------------------------------------------------------- 고객

def add_client(conn: sqlite3.Connection, token: str, name: str,
               contact: str, memo: str = "") -> int:
    """이름과 연락처만 있으면 등록된다. 나머지는 나중에 채운다."""
    user_id = auth.require_user_id(conn, token)
    if not str(name).strip():
        raise CrmError("고객 이름이 비어 있다. 이름 없이는 다시 찾을 수 없다")
    if not str(contact).strip():
        raise CrmError(
            f"{name!r} 의 연락처가 비어 있다. 전화번호든 이메일이든 "
            f"연락할 수 있는 것 하나는 있어야 한다")
    cur = conn.execute(
        "INSERT INTO clients(user_id, name, contact, memo, created_at)"
        " VALUES (?,?,?,?,?)",
        (user_id, name.strip(), contact.strip(), memo.strip(), db.now()),
    )
    conn.commit()
    return int(cur.lastrowid)


def clients(conn: sqlite3.Connection, token: str,
            keyword: str = "") -> list[sqlite3.Row]:
    """내가 등록한 고객. 이름이나 연락처 일부로 좁힐 수 있다."""
    user_id = auth.require_user_id(conn, token)
    if keyword.strip():
        like = f"%{keyword.strip()}%"
        return list(conn.execute(
            "SELECT * FROM clients WHERE user_id = ?"
            " AND (name LIKE ? OR contact LIKE ?) ORDER BY id",
            (user_id, like, like),
        ))
    return list(conn.execute(
        "SELECT * FROM clients WHERE user_id = ? ORDER BY id", (user_id,)))


def client(conn: sqlite3.Connection, token: str,
           client_id: int) -> sqlite3.Row:
    """내 고객 하나. 남의 고객 번호는 없는 번호와 같은 답을 받는다."""
    user_id = auth.require_user_id(conn, token)
    row = conn.execute(
        "SELECT * FROM clients WHERE id = ? AND user_id = ?",
        (client_id, user_id)).fetchone()
    if row is None:
        raise CrmError(f"고객 {client_id} 이 없다")
    return row


# ----------------------------------------------------------- 프로젝트

def add_project(conn: sqlite3.Connection, token: str, client_id: int,
                title: str, due_date: str | None = None) -> int:
    """고객에 붙는 일 하나. 고객 없이 떠 있는 프로젝트는 만들지 않는다."""
    user_id = auth.require_user_id(conn, token)
    client(conn, token, client_id)  # 없거나 남의 고객이면 여기서 멈춘다
    if not str(title).strip():
        raise CrmError("프로젝트 제목이 비어 있다")
    if due_date is not None:
        check_date(due_date, "납기일")
    cur = conn.execute(
        "INSERT INTO projects(user_id, client_id, title, status, quote,"
        " due_date, created_at) VALUES (?,?,?,?,?,?,?)",
        (user_id, client_id, title.strip(), INQUIRY, None, due_date,
         db.now()),
    )
    project_id = int(cur.lastrowid)
    conn.execute(
        "INSERT INTO status_history(project_id, from_status, to_status,"
        " created_at) VALUES (?,?,?,?)",
        (project_id, None, INQUIRY, db.now()),
    )
    conn.commit()
    return project_id


def projects(conn: sqlite3.Connection, token: str,
             client_id: int | None = None) -> list[sqlite3.Row]:
    """내 전체 또는 내 고객 한 명의 프로젝트."""
    user_id = auth.require_user_id(conn, token)
    if client_id is None:
        return list(conn.execute(
            "SELECT * FROM projects WHERE user_id = ? ORDER BY id",
            (user_id,)))
    client(conn, token, client_id)
    return list(conn.execute(
        "SELECT * FROM projects WHERE client_id = ? AND user_id = ?"
        " ORDER BY id", (client_id, user_id)))


def project(conn: sqlite3.Connection, token: str,
            project_id: int) -> sqlite3.Row:
    """내 프로젝트 하나. 견적·상태·납기·메모가 전부 이 문을 지난다."""
    user_id = auth.require_user_id(conn, token)
    row = conn.execute(
        "SELECT * FROM projects WHERE id = ? AND user_id = ?",
        (project_id, user_id)).fetchone()
    if row is None:
        raise CrmError(f"프로젝트 {project_id} 이 없다")
    return row


# --------------------------------------------------------------- 견적

def set_quote(conn: sqlite3.Connection, token: str, project_id: int,
              amount: int, note: str = "") -> int:
    """견적 금액을 적는다. 고쳐도 **이전 값이 남는다.**"""
    user_id = auth.require_user_id(conn, token)
    project(conn, token, project_id)
    if isinstance(amount, bool) or not isinstance(amount, int):
        raise CrmError(
            f"견적 금액은 정수여야 한다 (원 단위). 들어온 값: {amount!r}")
    if amount < 0:
        raise CrmError(f"견적 금액이 음수다 ({amount}). 깎아 주더라도 0 이상이다")
    conn.execute(
        "UPDATE projects SET quote = ? WHERE id = ? AND user_id = ?",
        (amount, project_id, user_id))
    cur = conn.execute(
        "INSERT INTO quote_history(project_id, amount, note, created_at)"
        " VALUES (?,?,?,?)",
        (project_id, amount, note.strip(), db.now()),
    )
    conn.commit()
    return int(cur.lastrowid)


def quote_history(conn: sqlite3.Connection, token: str,
                  project_id: int) -> list[sqlite3.Row]:
    user_id = auth.require_user_id(conn, token)
    project(conn, token, project_id)
    return list(conn.execute(
        "SELECT q.* FROM quote_history q JOIN projects p"
        " ON p.id = q.project_id"
        " WHERE q.project_id = ? AND p.user_id = ? ORDER BY q.id",
        (project_id, user_id)))


# --------------------------------------------------------------- 상태

def set_status(conn: sqlite3.Connection, token: str, project_id: int,
               to_status: str) -> str:
    """정해진 단계 안에서만 옮긴다. 옮긴 사실은 이력에 남는다."""
    user_id = auth.require_user_id(conn, token)
    row = project(conn, token, project_id)
    current = row["status"]
    if to_status not in STATUSES:
        raise CrmError(
            f"알 수 없는 상태: {to_status!r}. 가능: {', '.join(STATUSES)}")
    if to_status == current:
        raise CrmError(f"이미 {current} 다. 같은 상태로 옮길 것이 없다")
    if to_status not in ALLOWED[current]:
        possible = ", ".join(ALLOWED[current]) or "(없음 - 끝난 상태다)"
        raise CrmError(
            f"{current} 에서 {to_status} 로 갈 수 없다. 가능: {possible}")

    conn.execute(
        "UPDATE projects SET status = ? WHERE id = ? AND user_id = ?",
        (to_status, project_id, user_id))
    conn.execute(
        "INSERT INTO status_history(project_id, from_status, to_status,"
        " created_at) VALUES (?,?,?,?)",
        (project_id, current, to_status, db.now()),
    )
    conn.commit()
    return to_status


def status_history(conn: sqlite3.Connection, token: str,
                   project_id: int) -> list[sqlite3.Row]:
    user_id = auth.require_user_id(conn, token)
    project(conn, token, project_id)
    return list(conn.execute(
        "SELECT h.* FROM status_history h JOIN projects p"
        " ON p.id = h.project_id"
        " WHERE h.project_id = ? AND p.user_id = ? ORDER BY h.id",
        (project_id, user_id)))


# --------------------------------------------------------------- 납기

def check_date(value: str, label: str) -> str:
    """`YYYY-MM-DD` 만 받는다. 형식을 넓히면 정렬과 비교가 흔들린다."""
    try:
        return date.fromisoformat(str(value)).isoformat()
    except (TypeError, ValueError) as exc:
        raise CrmError(
            f"{label} 형식이 아니다: {value!r}. YYYY-MM-DD 로 적어라") from exc


def set_due_date(conn: sqlite3.Connection, token: str, project_id: int,
                 due_date: str) -> str:
    user_id = auth.require_user_id(conn, token)
    project(conn, token, project_id)
    normalized = check_date(due_date, "납기일")
    conn.execute(
        "UPDATE projects SET due_date = ? WHERE id = ? AND user_id = ?",
        (normalized, project_id, user_id))
    conn.commit()
    return normalized


def overdue(conn: sqlite3.Connection, token: str,
            today: str | None = None) -> list[sqlite3.Row]:
    """오늘 기준으로 납기가 지난 **내** 것. 끝난 프로젝트는 세지 않는다."""
    stamp = check_date(today or db.today(), "기준일")
    return [
        row for row in projects(conn, token)
        if row["due_date"] and row["status"] in ACTIVE and row["due_date"] < stamp
    ]


def due_soon(conn: sqlite3.Connection, token: str, today: str | None = None,
             within_days: int = SOON_DAYS) -> list[sqlite3.Row]:
    """오늘부터 `within_days` 안에 납기가 오는 내 것. 지난 것은 빠진다."""
    if within_days < 0:
        raise CrmError(f"기간이 음수다 ({within_days})")
    stamp = check_date(today or db.today(), "기준일")
    limit = (date.fromisoformat(stamp) + timedelta(days=within_days)).isoformat()
    return [
        row for row in projects(conn, token)
        if row["due_date"] and row["status"] in ACTIVE
        and stamp <= row["due_date"] <= limit
    ]


# --------------------------------------------------------------- 메모

def add_note(conn: sqlite3.Connection, token: str, project_id: int,
             body: str) -> int:
    project(conn, token, project_id)
    if not str(body).strip():
        raise CrmError("메모가 비어 있다. 빈 메모는 남길 이유가 없다")
    cur = conn.execute(
        "INSERT INTO notes(project_id, body, created_at) VALUES (?,?,?)",
        (project_id, body.strip(), db.now()),
    )
    conn.commit()
    return int(cur.lastrowid)


def notes(conn: sqlite3.Connection, token: str,
          project_id: int) -> list[sqlite3.Row]:
    """남긴 순서대로. 시간순이 아니면 통화 기록으로 쓸 수 없다."""
    user_id = auth.require_user_id(conn, token)
    project(conn, token, project_id)
    return list(conn.execute(
        "SELECT n.* FROM notes n JOIN projects p ON p.id = n.project_id"
        " WHERE n.project_id = ? AND p.user_id = ? ORDER BY n.id",
        (project_id, user_id)))


# ----------------------------------------------------------- 대시보드

def dashboard(conn: sqlite3.Connection, token: str,
              today: str | None = None) -> Dashboard:
    """지금 무엇을 먼저 봐야 하는가. **내** 자료 중 저장된 것만 센다."""
    stamp = check_date(today or db.today(), "기준일")
    rows = projects(conn, token)
    active = [row for row in rows if row["status"] in ACTIVE]
    return Dashboard(
        active_projects=len(active),
        quoted_total=sum(row["quote"] or 0 for row in active),
        overdue=len(overdue(conn, token, stamp)),
        due_soon=len(due_soon(conn, token, stamp)),
    )
