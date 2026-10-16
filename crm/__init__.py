"""1인 사업자 초간단 CRM — 계정·고객·프로젝트·견적·상태·납기·메모·대시보드.

Company Project #2 의 산출물에 Project #3 의 계정 기반을 얹은 것이다.
ProductSpec 의 Feature 일곱 개가 그대로 이 패키지의 일곱 가지 동작이고,
그 위에 "누구의 자료인가" 가 하나 더 붙었다.

    계정          register / login / logout / current_user
    고객 등록      add_client / clients
    프로젝트 등록  add_project / projects
    견적 금액      set_quote / quote_history
    상태 변경      set_status / status_history
    납기일        set_due_date / overdue / due_soon
    메모          add_note / notes
    대시보드       dashboard

**동작 함수는 모두 `(conn, token, ...)` 로 부른다.** 토큰이 없으면 자료에
닿지 못한다 (`crm.auth` 의 문서를 보라). 소유권은 화면이 아니라 질의에서
강제되므로 남의 식별자를 직접 넣어도 `CrmError` 다.

외부 의존성은 없다 (stdlib + SQLite). 저장소 규칙과 같은 이유다 - 1인이 쓰는
도구에 설치 단계를 늘리지 않는다. 계정도 마찬가지라서 비밀번호는 별도
라이브러리 없이 `hashlib.pbkdf2_hmac` 로 다룬다.
"""

from __future__ import annotations

from . import auth, db
from .auth import (ALGORITHM, ITERATIONS, MIN_PASSWORD_LENGTH,
                   SESSION_TTL_HOURS, current_user, days_since_signup, login,
                   logout, register, signed_up_at)
from .core import (ACTIVE, ALLOWED, CANCELLED, CLOSED, DELIVERED, INQUIRY,
                   IN_PROGRESS, QUOTED, STATUSES, CrmError, Dashboard,
                   add_client, add_note, add_project, client, clients,
                   dashboard, due_soon, notes, overdue, project, projects,
                   quote_history, set_due_date, set_quote, set_status,
                   status_history)

__all__ = [
    "ACTIVE", "ALGORITHM", "ALLOWED", "CANCELLED", "CLOSED", "DELIVERED",
    "INQUIRY", "ITERATIONS", "IN_PROGRESS", "MIN_PASSWORD_LENGTH", "QUOTED",
    "SESSION_TTL_HOURS", "STATUSES", "CrmError", "Dashboard", "add_client",
    "add_note", "add_project", "auth", "client", "clients", "current_user",
    "dashboard", "days_since_signup", "db", "due_soon", "login", "logout",
    "notes", "overdue", "project", "projects", "quote_history", "register",
    "set_due_date", "set_quote", "set_status", "signed_up_at",
    "status_history",
]
