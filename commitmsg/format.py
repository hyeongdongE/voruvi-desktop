"""Conventional Commits 헤더 조립."""

from __future__ import annotations

from .parse import Header, HeaderError, parse_header


def format_header(type: str, subject: str, scope: str | None = None) -> str:
    """'type(scope): subject' 문자열을 만든다.

    만들어진 문자열은 반드시 parse_header 로 다시 읽을 수 있다. 조립 단계에서
    형식을 검증하므로, 파싱 불가능한 헤더가 밖으로 나가지 않는다.
    """
    scope_part = f"({scope})" if scope else ""
    line = f"{type}{scope_part}: {subject}"

    # round-trip 검증: 여기서 걸리면 입력이 형식에 맞지 않는 것이다.
    parse_header(line)
    return line


def format_from(header: Header) -> str:
    return format_header(header.type, header.subject, header.scope)


__all__ = ["format_header", "format_from", "Header", "HeaderError"]
