"""로그에 남기기 전 비밀 정보를 지운다.

Trace 는 에이전트가 실행한 모든 명령을 기록한다. 그 안에 토큰이 섞여 들어가면
감사 로그 자체가 유출 경로가 된다. 기록 경로는 반드시 이 함수를 지난다.

원칙: **의심스러우면 지운다.** 감사 로그의 목적은 "무엇을 했는가"를 남기는 것이지
값을 보존하는 것이 아니다.
"""

from __future__ import annotations

import re

MAX_VALUE_LEN = 2000

#: (패턴, 표시할 종류). 값 전체를 [REDACTED:종류] 로 바꾼다.
PATTERNS: tuple[tuple[re.Pattern, str], ...] = (
    (re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}"), "anthropic-key"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{10,}"), "github-token"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "aws-key"),
    (re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{8,}"), "slack-token"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]*"), "jwt"),
    (
        re.compile(
            r"-----BEGIN[A-Z ]*PRIVATE KEY-----.*?-----END[A-Z ]*PRIVATE KEY-----",
            re.DOTALL,
        ),
        "private-key",
    ),
    (re.compile(r"-----BEGIN[A-Z ]*PRIVATE KEY-----"), "private-key"),
    # Authorization: Bearer <token>
    (re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._\-+/=]{12,}"), "auth-header"),
    # postgres://user:password@host
    (re.compile(r"(?i)\b[a-z][a-z0-9+.\-]*://[^\s:@/]+:[^\s@/]+@"), "url-credentials"),
)

#: 이름이 비밀스러운 변수/플래그의 **값만** 지운다. 이름은 남겨야 감사가 된다.
ASSIGNMENT = re.compile(
    # 접두사는 선택이어야 한다. 필수로 두면 `API_KEY=` 처럼 이름이 곧바로
    # 키워드로 시작하는 흔한 형태를 놓친다.
    r"(?i)\b((?:[A-Za-z_][A-Za-z0-9_\-]*)?"
    r"(?:secret|token|password|passwd|api[_\-]?key|access[_\-]?key|credential)"
    r"[A-Za-z0-9_\-]*)"
    # 구분자는 = 또는 : 여야 한다. 공백까지 허용하면
    # `git commit -m "fix(auth): token refresh"` 의 'refresh' 를 값으로 오인한다.
    r"(\s*[=:]\s*)"
    r"(\"[^\"]*\"|'[^']*'|[^\s;|&]+)"
)

FLAG = re.compile(
    r"(?i)(--(?:password|token|api-?key|secret|auth)(?:=|\s+))"
    r"(\"[^\"]*\"|'[^']*'|[^\s;|&]+)"
)


def redact(text: str | None) -> str | None:
    """문자열에서 비밀로 보이는 값을 [REDACTED:종류] 로 바꾼다."""
    if text is None:
        return None
    if not isinstance(text, str):
        text = str(text)

    for pattern, kind in PATTERNS:
        text = pattern.sub(f"[REDACTED:{kind}]", text)

    text = ASSIGNMENT.sub(r"\1\2[REDACTED:named-secret]", text)
    text = FLAG.sub(r"\1[REDACTED:named-secret]", text)

    if len(text) > MAX_VALUE_LEN:
        text = text[:MAX_VALUE_LEN] + f"...[{len(text)} chars truncated]"
    return text


def redact_value(value):
    """중첩된 구조를 재귀적으로 정리한다. 키 이름도 검사한다."""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {k: _redact_pair(k, v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_value(v) for v in value]
    return value


SECRET_KEY = re.compile(
    r"(?i)(secret|token|password|passwd|api[_\-]?key|access[_\-]?key|credential|auth)"
)


def _redact_pair(key, value):
    if isinstance(key, str) and SECRET_KEY.search(key):
        return "[REDACTED:named-secret]"
    return redact_value(value)
