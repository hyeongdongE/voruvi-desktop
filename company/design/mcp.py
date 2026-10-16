"""MCP 연결 상태 — 설정돼 있는지 **읽기만** 한다.

## 왜 읽기만 하나

`.mcp.json` 은 헌법 파일이다. Guard 가 에이전트의 수정을 막는다 (실측:
`Write(.mcp.json)` -> `constitution`). **그것이 설계다** - 에이전트가 자기가
쓸 도구를 스스로 붙일 수 있으면 경계가 없는 것과 같다.

그래서 이 모듈은 설정 파일을 읽어 상태만 말하고, 필요한 설정을 정확히
출력한다. 우회하지 않는다.

## 상태 세 가지를 구분한다

    NOT_CONFIGURED   `.mcp.json` 에 그 서버가 없다
    CONFIGURED       설정은 있다. 인증과 실제 호출은 아직 확인되지 않았다
    SMOKE_TESTED     에이전트가 실제로 한 번 불러 봤다 (이 파일이 아니라
                     그 실행이 증명한다)

**설정돼 있다는 것과 동작한다는 것은 다르다.** 파일만 보고 CONNECTED 라고
말하지 않는다.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

NOT_CONFIGURED = "NOT_CONFIGURED"
CONFIGURED = "CONFIGURED"
SMOKE_TESTED = "SMOKE_TESTED"

CONFIG_NAME = ".mcp.json"


@dataclass(frozen=True)
class Server:
    """붙일 수 있는 MCP 서버 하나와, 사람이 해야 할 일."""

    name: str
    role: str
    required: bool
    setup: str
    note: str = ""

    def instructions(self) -> str:
        mark = "필수" if self.required else "선택"
        lines = [f"[{self.name}] {self.role} ({mark})", f"  설정: {self.setup}"]
        if self.note:
            lines.append(f"  참고: {self.note}")
        return "\n".join(lines)


#: 이번 Stack 이 쓰는 MCP. 무료로 붙일 수 있는 것만 required 다.
SERVERS = (
    Server(
        name="shadcn",
        role="Frontend 컴포넌트 구현 참고",
        required=True,
        setup="npx shadcn@latest mcp init --client claude",
        note="공식 MCP. 무료. `.mcp.json` 을 쓰므로 사람이 실행해야 한다",
    ),
    Server(
        name="figma",
        role="선택적 시각 작업 공간 / 사람 검토",
        required=False,
        setup="Figma Desktop 의 Dev Mode MCP 를 켠 뒤 `.mcp.json` 에 등록",
        note="Starter 계정은 호출 한도가 작다. 없어도 파이프라인은 돈다",
    ),
)

BY_NAME = {server.name: server for server in SERVERS}


def config_path(root: Path) -> Path:
    return Path(root) / CONFIG_NAME


def configured(root: Path) -> dict[str, str]:
    """설정 파일에 무엇이 올라와 있는가. 없으면 전부 NOT_CONFIGURED."""
    path = config_path(root)
    servers: dict = {}
    if path.is_file():
        try:
            servers = json.loads(path.read_text(encoding="utf-8")).get(
                "mcpServers", {}) or {}
        except (json.JSONDecodeError, ValueError, OSError):
            servers = {}
    return {
        server.name: (CONFIGURED if server.name in servers else NOT_CONFIGURED)
        for server in SERVERS
    }


def missing(root: Path, required_only: bool = True) -> list[Server]:
    """아직 설정되지 않은 서버들."""
    state = configured(root)
    return [
        server for server in SERVERS
        if state[server.name] == NOT_CONFIGURED
        and (server.required or not required_only)
    ]


def setup_instructions(root: Path) -> str:
    """사람이 그대로 따라 할 수 있는 안내. 우회 방법은 적지 않는다."""
    pending = missing(root, required_only=False)
    if not pending:
        return "필요한 MCP 가 전부 설정돼 있다."
    lines = [
        "아래는 사람이 설정해야 한다. `.mcp.json` 은 헌법 파일이라",
        "에이전트가 쓸 수 없다 (Guard 가 막는다. 그것이 설계다).",
        "",
    ]
    lines.extend(server.instructions() for server in pending)
    lines.append("")
    lines.append("설정한 뒤 다시 실행하면 smoke test 부터 이어서 한다.")
    return "\n".join(lines)


def report(root: Path) -> str:
    state = configured(root)
    lines = ["[mcp] 설정 상태"]
    for server in SERVERS:
        mark = "필수" if server.required else "선택"
        lines.append(f"  {server.name:<8} {state[server.name]:<15} ({mark})")
    lines.append("  * CONFIGURED 는 '설정됨' 이지 '동작함' 이 아니다.")
    return "\n".join(lines)
