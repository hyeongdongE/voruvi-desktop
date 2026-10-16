"""계정과 세션 — 가입·로그인·로그아웃, 그리고 "이 요청은 누구인가".

## 이 모듈이 답하는 질문 하나

`core` 의 모든 동작은 첫 줄에서 `require_user_id(conn, token)` 를 부른다.
답이 없으면(토큰이 없거나·모르는 것이거나·만료됐거나) 거기서 멈춘다. 그래서
**인증 없는 요청은 자료 한 줄에도 닿지 못한다.**

## 로그인 화면으로 보내는 것은 여기가 아니다

Task #30 의 "로그인 화면으로 보내진다" 중 도메인이 지는 몫은 "닿지 못한다"
까지다. 302 든 로그인 폼이든 그것은 HTTP 의 말이고, 웹 계층(task #34~#63)이
이 `CrmError` 를 잡아 리다이렉트로 옮긴다. 도메인이 응답 코드를 알면 같은
규칙을 CLI 나 배치에서 다시 쓸 수 없다.

## 비밀번호를 되돌릴 수 없게 두는 방법

`hashlib.pbkdf2_hmac` 다이제스트만 저장한다. salt 는 계정마다 새로 뽑으므로
같은 비밀번호를 쓴 두 계정의 저장값이 다르고, 미리 만든 표로 한꺼번에 깨지지
않는다. **반복 횟수와 salt 를 행에 함께 적는다** — 검증은 그 행에 적힌 값으로
하므로 나중에 `ITERATIONS` 를 올려도 옛 계정은 그대로 로그인된다.

비교는 `hmac.compare_digest` 로 한다. `==` 는 다른 바이트를 만나는 순간
돌아오기 때문에 걸린 시간이 "앞의 몇 글자가 맞았는지" 를 말해 준다.

## 왜 로그인 실패 메시지가 한 종류인가

"없는 이메일" 과 "틀린 비밀번호" 를 나눠 말하면 그 화면이 **가입 여부 조회
도구**가 된다. 어느 쪽이 틀렸는지 말하지 않는 대신, 말하지 않는다는 사실과
그 이유를 메시지에 적는다.

외부 의존성은 없다 (stdlib `hashlib`/`hmac`/`secrets`). 저장소 규칙과 같은
이유다 - 1인이 쓰는 도구에 설치 단계를 늘리지 않는다.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from datetime import date, datetime, timedelta, timezone

from . import db
from .errors import CrmError

#: 저장 형식의 이름. 행마다 적어 두면 나중에 다른 것으로 갈아탈 때 구별된다.
ALGORITHM = "pbkdf2_sha256"

#: 기본 반복 횟수. 올려도 옛 계정은 자기 행에 적힌 횟수로 검증된다.
ITERATIONS = 240_000

#: 다이제스트 길이(바이트). sha256 의 출력 그대로.
DKLEN = 32

#: 비밀번호 최소 길이. 짧은 것은 반복 횟수로도 못 막는다.
MIN_PASSWORD_LENGTH = 8

#: 세션이 살아 있는 시간. 로그인은 2주까지만 기억한다.
SESSION_TTL_HOURS = 24 * 14


# --------------------------------------------------------- 비밀번호

def hash_password(password: str, salt: str | None = None,
                  iterations: int = ITERATIONS) -> tuple[str, str, int]:
    """`(salt_hex, digest_hex, iterations)`. 원문은 어디에도 남지 않는다."""
    check_password(password)
    if isinstance(iterations, bool) or not isinstance(iterations, int) \
            or iterations < 1:
        raise CrmError(
            f"반복 횟수는 1 이상의 정수여야 한다. 들어온 값: {iterations!r}")
    salt_hex = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex),
        iterations, dklen=DKLEN)
    return salt_hex, digest.hex(), iterations


def verify_password(password: str, salt_hex: str, digest_hex: str,
                    iterations: int) -> bool:
    """저장된 값과 맞는지. 비교에 걸리는 시간이 정답을 흘리지 않게 한다."""
    if not isinstance(password, str) or not password:
        return False
    try:
        candidate = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex),
            int(iterations), dklen=DKLEN)
    except (TypeError, ValueError):
        return False
    return hmac.compare_digest(candidate.hex(), str(digest_hex))


# ------------------------------------------------------------- 검증

def check_email(email: str) -> str:
    """소문자로 다듬은 이메일. 형식이 아니면 무엇이 틀렸는지 말한다."""
    if not isinstance(email, str) or not email.strip():
        raise CrmError("이메일이 비어 있다. 로그인할 때 쓸 주소가 있어야 한다")
    value = email.strip().lower()
    if len(value) > 254:
        raise CrmError(
            f"이메일이 너무 길다 ({len(value)} 자). 254 자 이하여야 한다")
    if any(ch.isspace() for ch in value) or value.count("@") != 1:
        raise CrmError(
            f"이메일 형식이 아니다: {email!r}. name@example.com 처럼 "
            f"@ 하나로 적어라")
    local, _, domain = value.partition("@")
    if not local or "." not in domain or domain.startswith(".") \
            or domain.endswith("."):
        raise CrmError(
            f"이메일 형식이 아니다: {email!r}. name@example.com 처럼 "
            f"@ 앞과 도메인의 점이 모두 있어야 한다")
    return value


def check_password(password: str) -> str:
    """길이만 본다. **메시지에 비밀번호 자체는 절대 넣지 않는다.**"""
    if not isinstance(password, str):
        raise CrmError(
            f"비밀번호는 문자열이어야 한다. 들어온 형식: "
            f"{type(password).__name__}")
    if not password.strip():
        raise CrmError("비밀번호가 비어 있다. 공백만으로는 안 된다")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise CrmError(
            f"비밀번호가 짧다 ({len(password)} 자). "
            f"{MIN_PASSWORD_LENGTH} 자 이상이어야 한다")
    return password


# ------------------------------------------------------------- 가입

def register(conn: sqlite3.Connection, email: str, password: str,
             iterations: int = ITERATIONS) -> int:
    """계정을 만들고 사용자 id 를 돌려준다. 같은 이메일은 한 번만."""
    value = check_email(email)
    salt_hex, digest_hex, rounds = hash_password(
        password, iterations=iterations)
    if conn.execute("SELECT id FROM users WHERE email = ?",
                    (value,)).fetchone() is not None:
        raise CrmError(
            f"이미 가입된 이메일이다: {value!r}. 로그인하거나 다른 주소로 "
            f"가입해라")
    try:
        cur = conn.execute(
            "INSERT INTO users(email, algorithm, iterations, salt,"
            " password_hash, created_at) VALUES (?,?,?,?,?,?)",
            (value, ALGORITHM, rounds, salt_hex, digest_hex, db.now()),
        )
    except sqlite3.IntegrityError as exc:  # UNIQUE 가 마지막으로 한 번 더 막는다
        raise CrmError(
            f"이미 가입된 이메일이다: {value!r}. 로그인하거나 다른 주소로 "
            f"가입해라") from exc
    conn.commit()
    return int(cur.lastrowid)


def user(conn: sqlite3.Connection, user_id: int) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if row is None:
        raise CrmError(f"사용자 {user_id} 이 없다")
    return row


def user_by_email(conn: sqlite3.Connection, email: str) -> sqlite3.Row:
    value = check_email(email)
    row = conn.execute(
        "SELECT * FROM users WHERE email = ?", (value,)).fetchone()
    if row is None:
        raise CrmError(f"가입된 계정이 없다: {value!r}")
    return row


# ------------------------------------------------- 로그인 / 로그아웃

def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def login(conn: sqlite3.Connection, email: str, password: str,
          ttl_hours: int = SESSION_TTL_HOURS) -> str:
    """맞으면 세션 토큰을, 틀리면 `CrmError`. 토큰 원문은 이때만 나온다."""
    value = check_email(email)
    if isinstance(ttl_hours, bool) or not isinstance(ttl_hours, int) \
            or ttl_hours < 1:
        raise CrmError(
            f"세션 유효 시간은 1시간 이상의 정수여야 한다. 들어온 값: "
            f"{ttl_hours!r}")
    row = conn.execute(
        "SELECT * FROM users WHERE email = ?", (value,)).fetchone()
    refusal = CrmError(
        f"이메일 또는 비밀번호가 맞지 않다 (이메일: {value!r}). 어느 쪽이 "
        f"틀렸는지는 알려 주지 않는다 - 가입 여부가 새기 때문이다")
    if row is None:
        # 없는 계정이어도 같은 만큼 시간을 쓴다. 빨리 돌아오는 것 자체가
        # "그런 계정 없음" 이라는 답이 되기 때문이다.
        hash_password("x" * MIN_PASSWORD_LENGTH)
        raise refusal
    if not verify_password(password, row["salt"], row["password_hash"],
                           row["iterations"]):
        raise refusal

    token = secrets.token_urlsafe(32)
    issued = datetime.now(timezone.utc).replace(microsecond=0)
    conn.execute(
        "INSERT INTO sessions(token_hash, user_id, created_at, expires_at)"
        " VALUES (?,?,?,?)",
        (_token_hash(token), int(row["id"]), issued.isoformat(),
         (issued + timedelta(hours=ttl_hours)).isoformat()),
    )
    conn.commit()
    return token


def logout(conn: sqlite3.Connection, token: str) -> None:
    """세션 행을 지운다. 지운 토큰으로는 아무것도 열리지 않는다."""
    if not isinstance(token, str) or not token.strip():
        raise CrmError("로그아웃할 토큰이 비어 있다")
    cur = conn.execute("DELETE FROM sessions WHERE token_hash = ?",
                       (_token_hash(token),))
    conn.commit()
    if cur.rowcount == 0:
        raise CrmError("이미 로그아웃됐거나 없는 세션이다")


def sessions(conn: sqlite3.Connection, user_id: int) -> list[sqlite3.Row]:
    """그 사용자의 세션 행. 토큰 원문은 여기에도 없다 (다이제스트뿐이다)."""
    user(conn, user_id)
    return list(conn.execute(
        "SELECT * FROM sessions WHERE user_id = ? ORDER BY created_at,"
        " token_hash", (user_id,)))


# ------------------------------------------------- 이 요청은 누구인가

def current_user(conn: sqlite3.Connection, token: str) -> sqlite3.Row:
    """토큰이 가리키는 사용자 행. 아니면 **거절한다.**

    거절 사유를 셋으로 나눈 것은 고치는 방법이 다르기 때문이다: 안 보낸 것은
    로그인하면 되고, 만료는 다시 로그인하면 되고, 모르는 토큰은 이미
    로그아웃된 것이다. 셋 다 웹 계층에서는 로그인 화면으로 간다.
    """
    if not isinstance(token, str) or not token.strip():
        raise CrmError("로그인이 필요하다. 인증 없는 요청은 자료에 닿지 못한다")
    row = conn.execute(
        "SELECT u.*, s.expires_at AS expires_at FROM sessions s"
        " JOIN users u ON u.id = s.user_id WHERE s.token_hash = ?",
        (_token_hash(token),)).fetchone()
    if row is None:
        raise CrmError(
            "세션이 유효하지 않다. 로그아웃됐거나 없는 토큰이다. 다시 "
            "로그인해라")
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    if str(row["expires_at"]) <= now:
        raise CrmError(
            f"세션이 만료됐다 (만료: {row['expires_at']}, 지금: {now}). "
            f"다시 로그인해라")
    return row


def require_user_id(conn: sqlite3.Connection, token: str) -> int:
    """`core` 의 모든 동작이 첫 줄에서 부르는 문지기."""
    return int(current_user(conn, token)["id"])


# --------------------------------------------------------- 가입 시각

def signed_up_at(conn: sqlite3.Connection, token: str) -> str:
    """가입 시각 (UTC ISO). 계정이 생긴 순간이 그대로 남아 있다."""
    return str(current_user(conn, token)["created_at"])


def days_since_signup(conn: sqlite3.Connection, token: str,
                      today: str | None = None) -> int:
    """가입 이후 며칠 지났는가. 가입 당일은 0 이다.

    **기준일은 UTC 달력의 오늘(`db.utc_today()`)이다.** 시작점인 `created_at`
    이 `db.now()`, 즉 UTC 로 저장돼 있기 때문이다. 뺄셈의 두 끝은 같은 시계로
    읽어야 한다 — 여기에 로컬 오늘(`db.today()`)을 넣으면 UTC+9 에서 로컬
    00:00~09:00 에 가입한 사람은 가입 당일에 1 을 보고, UTC 오프셋이 음수인
    곳에서는 기준일이 가입일보다 앞서 아래 예외로 거절된다.

    납기(`core.overdue`/`due_soon`/`dashboard`)가 쓰는 시계는 여전히 로컬이다.
    납기는 사업자가 사는 곳의 달력으로 판단하는 것이라 바꾸면 안 된다. 시계가
    둘이라는 사실과 각각의 이유는 `crm.db` 모듈 설명에 적어 뒀다.

    나중에 지표(#31~#33)의 분모가 되는 값이라 기준일을 넣을 수 있게 열어 뒀다.
    넣지 않으면 UTC 의 오늘이다.
    """
    stamp = _as_date(today or db.utc_today(), "기준일")
    start = _as_date(str(current_user(conn, token)["created_at"])[:10],
                     "가입 시각")
    if stamp < start:
        raise CrmError(
            f"기준일({stamp.isoformat()})이 가입일({start.isoformat()}) 보다 "
            f"앞이다. 가입 전 기간은 셀 수 없다")
    return (stamp - start).days


def _as_date(value: str, label: str) -> date:
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError) as exc:
        raise CrmError(
            f"{label} 형식이 아니다: {value!r}. YYYY-MM-DD 로 적어라") from exc
