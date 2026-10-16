"""Conventional Commits 헤더 파서."""

from __future__ import annotations

import re
from dataclasses import dataclass

# \Z 를 쓴다. $ 는 문자열 끝의 개행 앞에서도 매치하므로 후행 개행이 붙은 헤더가
# 통과해 버리고, 그러면 format → parse round-trip 이 깨진다.
HEADER = re.compile(r"^(?P<type>[a-z]+)(?:\((?P<scope>[^()]+)\))?: (?P<subject>.+)\Z")

FORM = "type(scope): subject  또는  type: subject"


class HeaderError(ValueError):
    """헤더 형식 위반. 무엇이 왜 틀렸는지 메시지에 담는다."""


@dataclass(frozen=True)
class Header:
    type: str
    scope: str | None
    subject: str


def _diagnose(line: str) -> str:
    """가장 그럴듯한 위반 사유 하나를 고른다. 메시지가 구체적이어야 고칠 수 있다."""
    if ": " not in line:
        return "'type: subject' 를 구분하는 ': ' (콜론+공백) 이 없다"
    prefix, _, subject = line.partition(": ")
    if not subject.strip():
        return "subject 가 비어 있다"
    if not re.fullmatch(r"[a-z]+(?:\([^()]+\))?", prefix):
        return f"type/scope 부분 {prefix!r} 이 소문자 type 또는 type(scope) 형식이 아니다"
    return "헤더 형식과 맞지 않는다"


def parse_header(line: str) -> Header:
    """Conventional Commits 헤더 한 줄을 분해한다.

    형식 위반이면 HeaderError 를 던진다. 메시지에는 입력, 기대 형식,
    구체적인 위반 사유가 모두 들어간다.
    """
    if not line or not line.strip():
        raise HeaderError(f"헤더가 비어 있다. 기대 형식: {FORM}")

    match = HEADER.match(line)
    if not match:
        raise HeaderError(f"{line!r} 를 파싱할 수 없다: {_diagnose(line)}. 기대 형식: {FORM}")

    return Header(match["type"], match["scope"], match["subject"])
